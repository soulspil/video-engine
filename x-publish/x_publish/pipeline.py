from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .article import assert_articles_allowed, parse_article
from .config import AppConfig
from .content_state import (
    build_content_state,
    cover_media_payload,
    detect_article_format,
    parse_article_document,
)
from .dedup import DedupDecision, decide_platforms
from .handoff import VERSION, build_handoff, verify_handoff_hashes, write_handoff
from .hashutil import sha256_file
from .litterbox import LitterboxUploader, MediaUploader
from .lock import FileLock
from .logstore import PlatformResult, PublishLog, load_log, log_path, save_log
from .slot import Slot, find_nearest_slot
from .video_meta import parse_video
from .x_articles import (
    HttpXArticlesClient,
    XArticlesClient,
    resolve_bearer_token,
    upload_images_deduped,
    work_url_for_post,
)
from .x_oauth import refresh_user_token_if_stale


@dataclass
class BufferPostSpec:
    platform: str
    channel_id: str
    scheduling_type: str
    mode: str
    text: str
    assets: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ArticlePublishResult:
    article_id: str
    post_id: str
    work_url: str
    title: str


@dataclass
class VideoPublishResult:
    post_id: str | None
    work_url: str | None
    status: str
    error: str | None = None


@dataclass
class PrepareResult:
    dry_run: bool
    slot: Slot
    handoff_path: Path
    log_path: Path
    outbox_path: Path
    decisions: list[DedupDecision]
    posts: list[BufferPostSpec]
    skipped_all: bool
    message: str
    article_publish: ArticlePublishResult | None = None
    video_publish: VideoPublishResult | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_article_source(path: Path) -> Path:
    """
    Resolve an article file (.md / .html) or a directory containing one.
    Directory preference: article-*.md → article-*.html → single other md/html.
    """
    path = path.expanduser().resolve()
    if path.is_file():
        suf = path.suffix.lower()
        if suf in {".md", ".markdown", ".html", ".htm"}:
            return path
        # extensionless / odd suffix: allow if content sniffs as article
        detect_article_format(path)
        return path
    if path.is_dir():
        md_arts = sorted(path.glob("article-*.md"))
        if len(md_arts) == 1:
            return md_arts[0]
        if len(md_arts) > 1:
            return md_arts[-1]  # latest HHMM by name
        html_arts = sorted(
            list(path.glob("article-*.html")) + list(path.glob("article-*.htm"))
        )
        if len(html_arts) == 1:
            return html_arts[0]
        if len(html_arts) > 1:
            return html_arts[-1]
        others = sorted(
            p
            for p in list(path.glob("*.md"))
            + list(path.glob("*.html"))
            + list(path.glob("*.htm"))
            if not p.name.startswith(("topic-", "handoff-"))
        )
        if len(others) == 1:
            return others[0]
        if len(others) > 1:
            raise RuntimeError(
                f"multiple article files in {path}; pass a specific .md/.html path"
            )
        raise RuntimeError(f"no article markdown/html found in {path}")
    raise RuntimeError(f"path not found: {path}")


# backwards-compatible alias
resolve_article_md = resolve_article_source


def publish_article_adhoc(
    cfg: AppConfig,
    source_or_dir: Path,
    *,
    subscription_type: str | None = "PremiumPlus",
    x_client: XArticlesClient | None = None,
) -> ArticlePublishResult:
    """
    One-off X Articles publish. No slot pick, no log, no handoff, no outbox.
    Accepts .md or .html (auto-detected).
    """
    source = resolve_article_source(source_or_dir)
    if x_client is None:
        refresh_user_token_if_stale()
    token = resolve_bearer_token(cfg.x_api.bearer_token)
    assert_articles_allowed(
        subscription_type,
        cfg.x_long_form.required_subscription,
        live=True,
        bearer_token=token,
    )
    doc = parse_article_document(source)
    client = x_client or HttpXArticlesClient(
        bearer_token=token or "",
        timeout=cfg.x_api.timeout_seconds,
    )
    try:
        media_ids = upload_images_deduped(client, doc.image_paths)
        content_state = build_content_state(doc, media_ids)
        cover = cover_media_payload(doc, media_ids)
        article_id = client.create_draft(doc.title, content_state, cover)
        post_id = client.publish(article_id)
    finally:
        # release TemporaryDirectory for HTML data: URI assets after upload
        doc._asset_tmpdir = None
    return ArticlePublishResult(
        article_id=article_id,
        post_id=post_id,
        work_url=work_url_for_post(post_id),
        title=doc.title,
    )


def _uploader_for(cfg: AppConfig, dry_run: bool, fake: bool) -> MediaUploader:
    if fake or dry_run:
        return LitterboxUploader(
            cfg.image_host, dry_run=True, video_host=cfg.video_host
        )
    return LitterboxUploader(
        cfg.image_host, dry_run=False, video_host=cfg.video_host
    )


def prepare(
    cfg: AppConfig,
    kind: str,
    live: bool = False,
    now: datetime | None = None,
    subscription_type: str | None = "PremiumPlus",
    uploader: MediaUploader | None = None,
    video_duration: float | None = None,
    x_client: XArticlesClient | None = None,
) -> PrepareResult:
    dry_run = not live
    slot = find_nearest_slot(cfg.media_root, kind, now=now)

    platforms = ["x"]
    existing = load_log(log_path(cfg.log_dir, slot.date, slot.kind, slot.hhmm))
    decisions = decide_platforms(cfg.log_dir, slot, platforms, existing)

    handoff = build_handoff(slot, publish_authorized=live)
    h_path = write_handoff(slot, handoff)

    lock = FileLock(cfg.outbox_dir / f".lock-{slot.slot_key.replace(':', '_')}")
    lock.acquire({"slot": slot.slot_key, "phase": "prepare"})

    try:
        verify_handoff_hashes(handoff)

        log = existing or PublishLog(
            kind=slot.kind,
            date=slot.date,
            hhmm=slot.hhmm,
            version=VERSION,
            content_sha256=handoff.content_sha256,
            media_sha256=dict(handoff.media_sha256),
            handoff_path=str(h_path),
        )
        log.version = VERSION
        log.content_sha256 = handoff.content_sha256
        log.handoff_path = str(h_path)

        active = [d for d in decisions if not d.skip]
        if not active:
            lp = save_log(cfg.log_dir, log)
            outbox = _write_outbox(cfg, slot, dry_run, [], decisions)
            return PrepareResult(
                dry_run=dry_run,
                slot=slot,
                handoff_path=h_path,
                log_path=lp,
                outbox_path=outbox,
                decisions=decisions,
                posts=[],
                skipped_all=True,
                message=f"all platforms skipped for {slot.slot_key} (date+HHMM dedup)",
            )

        if kind == "article":
            return _run_article(
                cfg,
                slot,
                log,
                h_path,
                dry_run,
                live,
                subscription_type,
                decisions,
                active,
                x_client=x_client,
            )

        # Videos publish to X only. TikTok is disabled.
        _ = uploader  # kept for call-site compatibility / tests
        video_publish = _publish_x_video_if_needed(
            cfg, slot, log, dry_run, active, video_duration, x_client
        )
        lp = save_log(cfg.log_dir, log)
        outbox = _write_outbox(
            cfg, slot, dry_run, [], decisions, x_publish=video_publish
        )
        if video_publish and video_publish.status == "SUCCESS":
            message = f"published X video for {slot.slot_key}"
            # Handoff is only needed during publish; drop it after success.
            try:
                h_path.unlink(missing_ok=True)
            except OSError:
                pass
        elif video_publish and video_publish.status == "DRY_RUN":
            message = f"prepared X video dry-run for {slot.slot_key}"
        else:
            message = f"prepared video for {slot.slot_key}"
        return PrepareResult(
            dry_run=dry_run,
            slot=slot,
            handoff_path=h_path,
            log_path=lp,
            outbox_path=outbox,
            decisions=decisions,
            posts=[],
            skipped_all=False,
            message=message,
            video_publish=video_publish,
        )
    finally:
        lock.release()


def _run_article(
    cfg: AppConfig,
    slot: Slot,
    log: PublishLog,
    h_path: Path,
    dry_run: bool,
    live: bool,
    subscription_type: str | None,
    decisions: list[DedupDecision],
    active: list[DedupDecision],
    x_client: XArticlesClient | None = None,
) -> PrepareResult:
    if not any(d.platform == "x" for d in active):
        lp = save_log(cfg.log_dir, log)
        outbox = _write_article_outbox(
            cfg, slot, dry_run, decisions, title="", content_state={}, cover=None
        )
        return PrepareResult(
            dry_run=dry_run,
            slot=slot,
            handoff_path=h_path,
            log_path=lp,
            outbox_path=outbox,
            decisions=decisions,
            posts=[],
            skipped_all=True,
            message=f"all platforms skipped for {slot.slot_key}",
        )

    token = resolve_bearer_token(cfg.x_api.bearer_token)
    assert_articles_allowed(
        subscription_type,
        cfg.x_long_form.required_subscription,
        live=live,
        bearer_token=token,
    )

    doc = parse_article_document(slot.md_path)
    # keep legacy parse for handoff media list consistency
    legacy = parse_article(slot.md_path)
    media_sha = {p.name: sha256_file(p) for p in doc.image_paths}
    log.media_sha256.update(media_sha)
    handoff = build_handoff(slot, publish_authorized=not dry_run)
    handoff.media_sha256.update(media_sha)
    handoff.media_paths = [str(p) for p in doc.image_paths]
    write_handoff(slot, handoff)

    prev = log.platforms.get("x")
    submit_count = (prev.submit_count if prev else 0) + (0 if dry_run else 1)

    if dry_run:
        content_state = build_content_state(doc, placeholder=True)
        cover = cover_media_payload(doc, placeholder=True)
        log.platforms["x"] = PlatformResult(
            platform="x",
            status="DRY_RUN",
            post_id=prev.post_id if prev else None,
            work_url=prev.work_url if prev else None,
            submit_count=submit_count,
            error=None,
            updated_at=_now_iso(),
        )
        lp = save_log(cfg.log_dir, log)
        outbox = _write_article_outbox(
            cfg,
            slot,
            dry_run=True,
            decisions=decisions,
            title=doc.title,
            content_state=content_state,
            cover=cover,
            image_paths=doc.image_paths,
            char_count=legacy.char_count,
        )
        return PrepareResult(
            dry_run=True,
            slot=slot,
            handoff_path=h_path,
            log_path=lp,
            outbox_path=outbox,
            decisions=decisions,
            posts=[],
            skipped_all=False,
            message=f"prepared X Article draft payload for {slot.slot_key}",
        )

    if x_client is None:
        refresh_user_token_if_stale()
        token = resolve_bearer_token(cfg.x_api.bearer_token)
    client = x_client or HttpXArticlesClient(
        bearer_token=token or "",
        timeout=cfg.x_api.timeout_seconds,
    )
    media_ids = upload_images_deduped(client, doc.image_paths)
    content_state = build_content_state(doc, media_ids)
    cover = cover_media_payload(doc, media_ids)

    log.platforms["x"] = PlatformResult(
        platform="x",
        status="SUBMITTING",
        post_id=None,
        work_url=None,
        submit_count=submit_count,
        error=None,
        updated_at=_now_iso(),
    )
    save_log(cfg.log_dir, log)

    try:
        article_id = client.create_draft(doc.title, content_state, cover)
        post_id = client.publish(article_id)
        work_url = work_url_for_post(post_id)
    except Exception as e:
        log.platforms["x"] = PlatformResult(
            platform="x",
            status="ERROR",
            post_id=None,
            work_url=None,
            submit_count=submit_count,
            error=str(e),
            updated_at=_now_iso(),
        )
        lp = save_log(cfg.log_dir, log)
        outbox = _write_article_outbox(
            cfg,
            slot,
            dry_run=False,
            decisions=decisions,
            title=doc.title,
            content_state=content_state,
            cover=cover,
            image_paths=doc.image_paths,
            error=str(e),
        )
        raise RuntimeError(f"X Articles publish failed for {slot.slot_key}: {e}") from e

    log.platforms["x"] = PlatformResult(
        platform="x",
        status="SUCCESS",
        post_id=post_id,
        work_url=work_url,
        submit_count=submit_count,
        error=None,
        updated_at=_now_iso(),
    )
    lp = save_log(cfg.log_dir, log)
    outbox = _write_article_outbox(
        cfg,
        slot,
        dry_run=False,
        decisions=decisions,
        title=doc.title,
        content_state=content_state,
        cover=cover,
        image_paths=doc.image_paths,
        article_id=article_id,
        post_id=post_id,
        work_url=work_url,
    )
    # Handoff is only needed during publish; drop it after success.
    try:
        h_path.unlink(missing_ok=True)
    except OSError:
        pass
    return PrepareResult(
        dry_run=False,
        slot=slot,
        handoff_path=h_path,
        log_path=lp,
        outbox_path=outbox,
        decisions=decisions,
        posts=[],
        skipped_all=False,
        message=f"published X Article for {slot.slot_key}",
        article_publish=ArticlePublishResult(
            article_id=article_id,
            post_id=post_id,
            work_url=work_url,
            title=doc.title,
        ),
    )


def _video_payload(cfg: AppConfig, slot: Slot, video_duration: float | None):
    assert slot.media_path is not None
    return parse_video(
        slot.md_path, slot.media_path, cfg.video, duration=video_duration
    )


def _publish_x_video_if_needed(
    cfg: AppConfig,
    slot: Slot,
    log: PublishLog,
    dry_run: bool,
    active: list[DedupDecision],
    video_duration: float | None,
    x_client: XArticlesClient | None,
) -> VideoPublishResult | None:
    """Post the mp4 to X directly. Buffer is not used for X video."""
    if "x" not in {d.platform for d in active}:
        return None
    payload = _video_payload(cfg, slot, video_duration)
    log.media_sha256[payload.video_path.name] = sha256_file(payload.video_path)
    prev = log.platforms.get("x")
    if dry_run:
        log.platforms["x"] = PlatformResult(
            platform="x",
            status="DRY_RUN",
            post_id=prev.post_id if prev else None,
            work_url=prev.work_url if prev else None,
            submit_count=prev.submit_count if prev else 0,
            error=None,
            updated_at=_now_iso(),
        )
        return VideoPublishResult(post_id=None, work_url=None, status="DRY_RUN")

    try:
        post_id = _post_x_video(cfg, payload.video_path, payload.caption, x_client)
    except Exception as e:
        log.platforms["x"] = PlatformResult(
            platform="x",
            status="FAILED",
            post_id=prev.post_id if prev else None,
            work_url=prev.work_url if prev else None,
            submit_count=(prev.submit_count if prev else 0) + 1,
            error=str(e),
            updated_at=_now_iso(),
        )
        save_log(cfg.log_dir, log)
        raise
    work_url = work_url_for_post(post_id)
    log.platforms["x"] = PlatformResult(
        platform="x",
        status="SUCCESS",
        post_id=post_id,
        work_url=work_url,
        submit_count=(prev.submit_count if prev else 0) + 1,
        error=None,
        updated_at=_now_iso(),
    )
    return VideoPublishResult(post_id=post_id, work_url=work_url, status="SUCCESS")


def _post_x_video(
    cfg: AppConfig,
    path: Path,
    text: str,
    x_client: XArticlesClient | None,
) -> str:
    if x_client is not None and hasattr(x_client, "post_video"):
        return x_client.post_video(path, text)  # type: ignore[attr-defined]
    refresh_user_token_if_stale()
    token = resolve_bearer_token(cfg.x_api.bearer_token)
    if not token:
        raise RuntimeError(
            "Missing X user token. Run python -m x_publish x-auth "
            "or refresh .x_oauth_tokens.json"
        )
    client = HttpXArticlesClient(
        bearer_token=token,
        timeout=max(cfg.x_api.timeout_seconds, 180),
    )
    return client.post_video(path, text)


def _prepare_video(
    cfg: AppConfig,
    slot: Slot,
    log: PublishLog,
    up: MediaUploader,
    active: list[DedupDecision],
    video_duration: float | None,
) -> list[BufferPostSpec]:
    """TikTok only. X video is posted by _publish_x_video_if_needed."""
    active_names = {d.platform for d in active}
    if "tiktok" not in active_names:
        return []
    payload = _video_payload(cfg, slot, video_duration)
    url = up.upload(payload.video_path)
    log.media_sha256[payload.video_path.name] = sha256_file(payload.video_path)
    return [
        BufferPostSpec(
            platform="tiktok",
            channel_id=cfg.tiktok_channel_id,
            scheduling_type="automatic",
            mode="shareNow",
            text=payload.caption,
            assets=[{"video": {"url": url}}],
            metadata={
                "tiktok": {
                    "title": payload.title,
                    "isAiGenerated": True,
                }
            },
        )
    ]


def _write_outbox(
    cfg: AppConfig,
    slot: Slot,
    dry_run: bool,
    posts: list[BufferPostSpec],
    decisions: list[DedupDecision],
    x_publish: VideoPublishResult | None = None,
) -> Path:
    cfg.outbox_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.outbox_dir / f"{slot.kind}-{slot.date}-{slot.hhmm}.json"
    payload = {
        "organizationId": cfg.organization_id,
        "dryRun": dry_run,
        "slot": {
            "kind": slot.kind,
            "date": slot.date,
            "hhmm": slot.hhmm,
            "slotKey": slot.slot_key,
            "mdPath": str(slot.md_path),
        },
        "dedup": [asdict(d) for d in decisions],
        "bufferCreatePosts": [
            {
                "platform": p.platform,
                "channelId": p.channel_id,
                "schedulingType": p.scheduling_type,
                "mode": p.mode,
                "text": p.text,
                "assets": p.assets,
                "metadata": p.metadata,
            }
            for p in posts
        ],
        "xPublish": (
            {
                "platform": "x",
                "status": x_publish.status,
                "postId": x_publish.post_id,
                "workUrl": x_publish.work_url,
                "error": x_publish.error,
            }
            if x_publish is not None
            else None
        ),
        "instructions": (
            "X video is published inside `python -m x_publish video --live` "
            "via the X API (chunked upload + POST /2/tweets). "
            "TikTok publishing is disabled. Do not call Buffer create_post. "
            "Do not finalize again when xPublish.status is SUCCESS."
        ),
        "createdAt": _now_iso(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_article_outbox(
    cfg: AppConfig,
    slot: Slot,
    dry_run: bool,
    decisions: list[DedupDecision],
    *,
    title: str,
    content_state: dict[str, Any],
    cover: dict[str, str] | None,
    image_paths: list[Path] | None = None,
    char_count: int | None = None,
    article_id: str | None = None,
    post_id: str | None = None,
    work_url: str | None = None,
    error: str | None = None,
) -> Path:
    cfg.outbox_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.outbox_dir / f"{slot.kind}-{slot.date}-{slot.hhmm}.json"
    payload: dict[str, Any] = {
        "kind": "xArticle",
        "dryRun": dry_run,
        "slot": {
            "kind": slot.kind,
            "date": slot.date,
            "hhmm": slot.hhmm,
            "slotKey": slot.slot_key,
            "mdPath": str(slot.md_path),
        },
        "dedup": [asdict(d) for d in decisions],
        "title": title,
        "coverMedia": cover,
        "contentState": content_state,
        "imagePaths": [str(p) for p in (image_paths or [])],
        "instructions": (
            "Article publishes via X Articles API inside "
            "`python -m x_publish article --live`. "
            "Do not use Buffer create_post for articles."
        ),
        "createdAt": _now_iso(),
    }
    if char_count is not None:
        payload["charCount"] = char_count
    if article_id:
        payload["articleId"] = article_id
    if post_id:
        payload["postId"] = post_id
    if work_url:
        payload["workUrl"] = work_url
    if error:
        payload["error"] = error
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def apply_results(
    cfg: AppConfig,
    kind: str,
    date: str,
    hhmm: str,
    results: list[dict[str, Any]],
) -> Path:
    """Persist postIds / status from Buffer after create_post or get_post."""
    path = log_path(cfg.log_dir, date, kind, hhmm)
    log = load_log(path)
    if log is None:
        raise FileNotFoundError(f"log missing: {path}")

    for item in results:
        platform = item["platform"]
        status = item.get("status", "UNKNOWN")
        prev = log.platforms.get(platform)
        log.platforms[platform] = PlatformResult(
            platform=platform,
            status=status,
            post_id=item.get("postId") or (prev.post_id if prev else None),
            work_url=item.get("workUrl") or (prev.work_url if prev else None),
            submit_count=prev.submit_count if prev else 0,
            error=item.get("error"),
            updated_at=_now_iso(),
        )
    return save_log(cfg.log_dir, log)


def mark_success(
    cfg: AppConfig,
    kind: str,
    date: str,
    hhmm: str,
    platform: str,
    post_id: str,
    work_url: str,
) -> Path:
    return apply_results(
        cfg,
        kind,
        date,
        hhmm,
        [
            {
                "platform": platform,
                "status": "SUCCESS",
                "postId": post_id,
                "workUrl": work_url,
            }
        ],
    )
