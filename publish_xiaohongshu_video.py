#!/usr/bin/env python3
"""Parse video-{HHMM}.md and save a Xiaohongshu video draft (no publish)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import publish_xiaohongshu_article as xhs

ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = xhs.DEFAULT_ACCOUNT
DEFAULT_PROFILE_DIR = xhs.DEFAULT_PROFILE_DIR
MAX_TITLE_CHARS = 20
MAX_DESC_CHARS = 950
MAX_TAGS = 10
VIDEO_PUBLISH_URL = "https://creator.xiaohongshu.com/publish/publish?from=homepage&target=video"
CREATOR_HOME_URL = xhs.CREATOR_HOME_URL


def _next_content_line(lines: list[str], start: int) -> str:
    for idx in range(start + 1, len(lines)):
        candidate = lines[idx].strip()
        if not candidate:
            continue
        if candidate.startswith("-") or candidate.startswith("#"):
            return ""
        return re.sub(r"^\*\*|\*\*$", "", candidate).strip()
    return ""


def parse_video_md_for_xhs(
    md_path: Path,
    title_override: str = "",
    desc_override: str = "",
) -> dict[str, Any]:
    """Extract Xiaohongshu video title (<=20), description (<=950), and tags (<=10)."""
    lines = md_path.read_text(encoding="utf-8").splitlines()

    xhs_title = ""
    main_title = ""
    for idx, line in enumerate(lines):
        if "小红书短标题" in line and not xhs_title:
            xhs_title = _next_content_line(lines, idx)
        elif "主标题" in line and not main_title:
            main_title = _next_content_line(lines, idx)

    raw_title = title_override or xhs_title or main_title or md_path.stem
    title = xhs.trim_xhs_title(raw_title, MAX_TITLE_CHARS)

    tags: list[str] = []
    in_tags_section = False
    found_xhs_line = False
    for line in lines:
        if re.match(r"^##\s+二、", line):
            in_tags_section = True
            continue
        if in_tags_section and re.match(r"^##\s+", line):
            break
        if not in_tags_section:
            continue
        if "小红书" in line:
            found_xhs_line = True
            match = re.search(r"`([^`]+)`", line)
            if not match:
                continue
            raw = match.group(1)
        elif found_xhs_line:
            match = re.search(r"`([^`]+)`", line)
            found_xhs_line = False
            if not match:
                continue
            raw = match.group(1)
        else:
            continue
        for part in re.split(r"[,，\s]+", raw):
            tag = part.lstrip("#").strip()
            if tag and tag not in tags:
                tags.append(tag)
        if tags:
            break

    desc_lines: list[str] = []
    in_desc_section = False
    skip_refs = False
    for line in lines:
        if re.match(r"^##\s+三、", line):
            in_desc_section = True
            continue
        if in_desc_section and re.match(r"^##\s+", line):
            break
        if not in_desc_section:
            continue
        cleaned = line.strip()
        if cleaned.startswith(">"):
            cleaned = re.sub(r"^>\s?", "", cleaned)
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned).strip()
        cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", cleaned)
        if cleaned.startswith(("参考来源", "参考依据", "参考资料", "参考文献", "参考链接", "评论区置顶互动", "评论区互动")):
            skip_refs = True
            continue
        if skip_refs:
            if not cleaned:
                skip_refs = False
            continue
        if cleaned:
            desc_lines.append(cleaned)

    desc = desc_override.strip() if desc_override else "\n".join(desc_lines).strip()
    headings = [raw_title, *tags]
    from render_xhs_cards import expand_xhs_tags

    return {
        "title": title,
        "full_title": raw_title,
        "desc": desc[:MAX_DESC_CHARS],
        "tags": expand_xhs_tags(tags, title=raw_title, headings=headings, limit=MAX_TAGS),
    }


def resolve_video_and_md(md: Path | None, video: Path | None) -> tuple[Path, Path]:
    if md is None and video is None:
        raise FileNotFoundError("need --md or --video")
    if md is not None:
        md_path = md.expanduser().resolve()
        video_path = (video.expanduser().resolve() if video else md_path.with_suffix(".mp4"))
    else:
        video_path = video.expanduser().resolve()
        md_path = video_path.with_suffix(".md")
    if not md_path.is_file():
        raise FileNotFoundError(f"Markdown file not found: {md_path}")
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    return md_path, video_path


def resolve_cover(md_path: Path, cover: Path | None) -> Path | None:
    if cover is not None:
        cover_path = cover.expanduser().resolve()
        return cover_path if cover_path.is_file() else None
    sibling = md_path.parent / "video-cover-3x4.png"
    return sibling if sibling.is_file() else None


def _needs_patchright_delegation() -> bool:
    return xhs._needs_patchright_delegation()


def _delegate_to_sau_worker(payload: dict[str, Any], timeout: int | None) -> int:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf, ensure_ascii=False)
        payload_path = tf.name
    try:
        proc = subprocess.run(
            [str(SAU_PYTHON), str(Path(__file__).resolve()), "--worker-json", payload_path],
            cwd=str(ENGINE_DIR),
            timeout=timeout if timeout and timeout > 0 else None,
        )
        return proc.returncode
    except subprocess.TimeoutExpired:
        print(f"ERROR: Xiaohongshu video draft worker timed out after {timeout}s.", file=sys.stderr)
        return 124
    finally:
        try:
            os.unlink(payload_path)
        except OSError:
            pass


async def _wait_video_ready(page: Any, timeout_ms: int = 180000) -> None:
    deadline = asyncio.get_event_loop().time() + timeout_ms / 1000
    while asyncio.get_event_loop().time() < deadline:
        title_box = page.locator('input[placeholder*="填写标题"]').first
        try:
            if await title_box.count() and await title_box.is_visible():
                return
        except Exception:
            pass
        await page.wait_for_timeout(1500)
    raise TimeoutError("视频上传后未出现标题输入框")


async def save_video_draft(payload: dict[str, Any]) -> int:
    xhs._ensure_sau_on_path()
    from patchright.async_api import async_playwright
    from uploader.xiaohongshu_uploader.main import XiaoHongShuVideo

    cookie_file = Path(payload["cookie_file"])
    profile_dir = Path(payload["profile_dir"])
    video_path = payload["video"]
    title = payload["title"]
    desc = payload["desc"]
    tags = list(payload.get("tags") or [])
    cover = payload.get("cover") or ""
    headless = bool(payload.get("headless", True))
    debug = bool(payload.get("debug", False))

    uploader = XiaoHongShuVideo(
        title=title,
        file_path=video_path,
        tags=tags,
        publish_date=0,
        account_file=str(cookie_file),
        thumbnail_path=cover or None,
        desc=desc,
        debug=debug,
        headless=headless,
    )

    async with async_playwright() as playwright:
        context = await xhs._launch_persistent_context(playwright, profile_dir, headless=headless)
        try:
            await xhs._inject_cookies(context, cookie_file)
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(VIDEO_PUBLISH_URL, wait_until="domcontentloaded")
            await page.wait_for_timeout(2500)
            if await xhs._page_needs_login(page):
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "kind": "video",
                    "status": "LOGIN_REQUIRED",
                    "account": payload.get("account"),
                    "message": "Xiaohongshu creator session expired in the persistent draft profile.",
                }, ensure_ascii=False))
                return 2

            before_count = await xhs._read_draft_box_count(page)
            upload_input = page.locator('input[type="file"][accept*=".mp4"]').first
            if not await upload_input.count():
                upload_input = page.locator("div[class^='upload-content'] input[class='upload-input']").first
            if not await upload_input.count():
                upload_input = page.locator("input.upload-input").first
            await upload_input.wait_for(state="attached", timeout=30000)
            await upload_input.set_input_files(video_path)
            await _wait_video_ready(page)
            await xhs._dismiss_editor_overlays(page)
            await uploader.fill_meta(page)
            if cover:
                await uploader.set_thumbnail(page, cover)

            save_result = await xhs._click_save_draft(page)
            if not save_result.get("ok"):
                if debug:
                    shot = Path(payload.get("debug_screenshot") or (ENGINE_DIR / "xiaohongshu-video-draft-fail.png"))
                    await page.screenshot(path=str(shot), full_page=True)
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "kind": "video",
                    "status": "FAILED",
                    "message": f"未能点击「暂存离开」: {save_result}",
                }, ensure_ascii=False))
                return 1

            verify = await xhs._verify_draft_saved(page, title, before_count)
            await context.storage_state(path=str(cookie_file))
            result = {
                "platform": "xiaohongshu",
                "kind": "video",
                "status": "DRAFT_SAVED" if verify["verified"] else "DRAFT_SAVE_UNCONFIRMED",
                "account": payload.get("account"),
                "md": payload.get("md"),
                "video": video_path,
                "cover": cover,
                "title": title,
                "tags": tags,
                "profile_dir": str(profile_dir),
                "save_method": save_result.get("method"),
                "verify": verify,
                "url": CREATOR_HOME_URL,
                "draft_saved_at": datetime.now(timezone.utc).isoformat(),
                "note": "草稿保存在本机自动化浏览器配置中，请用 --open-drafts 打开同一配置，到草稿箱「视频笔记」核对后手动发布。",
            }
            snap_path = Path(payload["snapshot_path"])
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False))
            return 0 if verify["verified"] else 1
        finally:
            await context.close()


def run_worker(payload: dict[str, Any]) -> int:
    action = payload.get("action")
    if action == "open_drafts":
        return asyncio.run(xhs.open_drafts_browser(payload))
    return asyncio.run(save_video_draft(payload))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Save a Xiaohongshu video draft from video-{HHMM}.md (does not publish)."
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to finished video-{HHMM}.md")
    parser.add_argument("--video", type=Path, default=None, help="Path to video-{HHMM}.mp4")
    parser.add_argument("--cover", type=Path, default=None, help="Optional 3:4 cover image")
    parser.add_argument("--login", action="store_true", help="Run Xiaohongshu QR login flow via `sau`")
    parser.add_argument("--check", action="store_true", help="Check Xiaohongshu cookie validity (0=valid, 2=login required)")
    parser.add_argument("--open-drafts", action="store_true", help="Open the persistent draft browser for manual review/publish")
    parser.add_argument("--delete-receipt", action="store_true", help="Delete xiaohongshu-*.json receipt after the video has been published")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Xiaohongshu account alias (default: {DEFAULT_ACCOUNT})")
    parser.add_argument("--title", default="", help="Override Xiaohongshu video title (<=20 chars)")
    parser.add_argument("--desc", default="", help="Override Xiaohongshu video description")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR, help="Persistent Chromium profile that stores local drafts")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browser headlessly (default: True)")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browser")
    parser.add_argument("--debug", action="store_true", help="Save a screenshot if draft save fails")
    parser.add_argument("--timeout", type=int, default=600, help="Draft-save timeout seconds (default: 600)")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-save cookie check")
    parser.add_argument("--dry-run", action="store_true", help="Parse metadata without opening the creator editor")
    parser.add_argument("--worker-json", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker_json:
        payload = json.loads(args.worker_json.read_text(encoding="utf-8"))
        return run_worker(payload)

    if not SAU_BIN.is_file() or not SAU_PYTHON.is_file():
        print(f"ERROR: sau runtime not found under {SAU_DIR / '.venv'}", file=sys.stderr)
        return 1

    if args.login:
        return xhs._run_login(args.account, headless=False)

    if args.delete_receipt:
        try:
            md_path, _video_path = resolve_video_and_md(args.md, args.video)
        except FileNotFoundError:
            if not args.md:
                print("ERROR: --md or --video is required with --delete-receipt.", file=sys.stderr)
                return 1
            md_path = args.md.expanduser().resolve()
        snap_path = xhs.delete_receipt(md_path)
        print(json.dumps({
            "platform": "xiaohongshu",
            "kind": "video",
            "status": "RECEIPT_DELETED",
            "md": str(md_path),
            "receipt": str(snap_path),
        }, ensure_ascii=False))
        return 0

    if args.check:
        ok, out = xhs.check_account_cookie(args.account)
        print(json.dumps({
            "platform": "xiaohongshu",
            "kind": "video",
            "account": args.account,
            "status": "VALID" if ok else "LOGIN_REQUIRED",
            "detail": out,
        }, ensure_ascii=False))
        return 0 if ok else 2

    cookie_file = xhs.cookie_file_for(args.account)
    profile_dir = args.profile_dir.expanduser().resolve()

    if args.open_drafts:
        if not args.skip_check:
            is_valid, check_out = xhs.check_account_cookie(args.account)
            if not is_valid:
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "kind": "video",
                    "status": "LOGIN_REQUIRED",
                    "account": args.account,
                    "message": f"Xiaohongshu cookie missing or expired ({check_out}).",
                }, ensure_ascii=False))
                return 2
        worker_payload = {
            "action": "open_drafts",
            "account": args.account,
            "cookie_file": str(cookie_file),
            "profile_dir": str(profile_dir),
        }
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker(worker_payload, timeout=None)
        return run_worker(worker_payload)

    try:
        md_path, video_path = resolve_video_and_md(args.md, args.video)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    meta = parse_video_md_for_xhs(md_path, title_override=args.title, desc_override=args.desc)
    cover_path = resolve_cover(md_path, args.cover)
    snap_path = md_path.parent / f"xiaohongshu-{md_path.stem}.json"

    if args.dry_run:
        print(json.dumps({
            "platform": "xiaohongshu",
            "kind": "video",
            "dry_run": True,
            "mode": "draft_only",
            "md": str(md_path),
            "video": str(video_path),
            "cover": str(cover_path) if cover_path else "",
            "account": args.account,
            "title": meta["title"],
            "title_len": len(meta["title"]),
            "full_title": meta["full_title"],
            "desc_len": len(meta["desc"]),
            "desc_preview": meta["desc"][:180],
            "tags": meta["tags"],
            "profile_dir": str(profile_dir),
            "snapshot_path": str(snap_path),
        }, ensure_ascii=False, indent=2))
        return 0

    if not args.skip_check:
        is_valid, check_out = xhs.check_account_cookie(args.account)
        if not is_valid:
            print(json.dumps({
                "platform": "xiaohongshu",
                "kind": "video",
                "status": "LOGIN_REQUIRED",
                "account": args.account,
                "message": f"Xiaohongshu cookie missing or expired ({check_out}).",
                "login_cmd": f"{SAU_BIN} xiaohongshu login --account {args.account} --headed",
            }, ensure_ascii=False))
            return 2

    worker_payload = {
        "action": "save_draft",
        "account": args.account,
        "md": str(md_path),
        "video": str(video_path),
        "cover": str(cover_path) if cover_path else "",
        "cookie_file": str(cookie_file),
        "profile_dir": str(profile_dir),
        "title": meta["title"],
        "desc": meta["desc"],
        "tags": meta["tags"],
        "headless": args.headless,
        "debug": args.debug,
        "snapshot_path": str(snap_path),
    }
    if _needs_patchright_delegation():
        return _delegate_to_sau_worker(worker_payload, timeout=args.timeout)
    return run_worker(worker_payload)


if __name__ == "__main__":
    raise SystemExit(main())
