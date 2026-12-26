#!/usr/bin/env python3
"""Unified Stage 6+7 runner: parallel video upload, finalize_video_md writeback, and slot-isolated cleanup."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
PYTHON_BIN = sys.executable

if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import finalize_video_md  # noqa: E402

PLATFORM_SPECS: list[tuple[str, Path, str, str]] = [
    ("youtube", ENGINE_DIR / "upload_youtube.py", "youtube-meta-{sid}.json", "youtube-uploaded-{sid}.json"),
    ("douyin", ENGINE_DIR / "upload_douyin.py", "douyin-meta-{sid}.json", "douyin-uploaded-{sid}.json"),
    ("baijiahao", ENGINE_DIR / "upload_baijiahao.py", "baijiahao-meta-{sid}.json", "baijiahao-uploaded-{sid}.json"),
    ("kuaishou", ENGINE_DIR / "upload_kuaishou.py", "kuaishou-meta-{sid}.json", "kuaishou-uploaded-{sid}.json"),
]

ALERT_MARKERS = ("[ALERT]", "选择封面", "回退系统", "COVER_TIMEOUT", "封面超时")


def extract_session_id(video_path: Path) -> str:
    m = re.search(r"-(\d{4})$", video_path.stem)
    return m.group(1) if m else video_path.stem


def _resolve_en_srt(video_path: Path) -> Path | None:
    stem_srt = video_path.parent / f"{video_path.stem}.en.srt"
    if stem_srt.is_file():
        return stem_srt
    legacy = video_path.parent / "en.srt"
    if legacy.is_file():
        other_mp4s = [p for p in video_path.parent.glob("video-*.mp4") if p.resolve() != video_path.resolve()]
        if not other_mp4s:
            shutil.copy2(legacy, stem_srt)
            return stem_srt
    return None


def _read_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _detect_alerts(platform: str, combined: str, receipt: dict[str, Any] | None) -> list[str]:
    alerts: list[str] = []
    if platform == "baijiahao":
        for line in combined.splitlines():
            s = line.strip()
            if s and any(marker in s for marker in ALERT_MARKERS):
                alerts.append(s)
        if isinstance(receipt, dict):
            raw_alert = receipt.get("alert") or receipt.get("alerts")
            if isinstance(raw_alert, str) and raw_alert.strip():
                alerts.append(raw_alert.strip())
            elif isinstance(raw_alert, list):
                alerts.extend(str(a).strip() for a in raw_alert if str(a).strip())
            if receipt.get("cover_fallback") or receipt.get("cover_timeout"):
                alerts.append("自定义封面超时，已自动回退系统生成封面")
    else:
        for line in combined.splitlines():
            s = line.strip()
            if "[ALERT]" in s:
                alerts.append(s)
    # Deduplicate preserving order
    deduped: list[str] = []
    for a in alerts:
        if a not in deduped:
            deduped.append(a)
    return deduped


def _run_platform(
    platform: str,
    script_path: Path,
    meta_tpl: str,
    out_tpl: str,
    video_path: Path,
    md_path: Path,
    session_id: str,
    caption_path: Path | None,
    privacy: str,
    headless: bool,
    timeout: int,
    dry_run: bool,
) -> dict[str, Any]:
    if not script_path.is_file():
        return {
            "platform": platform,
            "status": "FAILED",
            "exit_code": 1,
            "error": f"script not found: {script_path}",
            "alerts": [],
        }

    cmd = [PYTHON_BIN, str(script_path), "--video", str(video_path), "--md", str(md_path)]
    if platform == "youtube":
        cmd.extend(["--privacy", privacy])
        if caption_path is not None:
            cmd.extend(["--captions", str(caption_path)])
    else:
        if not headless:
            cmd.append("--headed")
    if dry_run:
        cmd.append("--dry-run")

    meta_path = video_path.parent / meta_tpl.format(sid=session_id)
    receipt_path = video_path.parent / out_tpl.format(sid=session_id)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout if timeout > 0 else None,
        )
    except subprocess.TimeoutExpired:
        return {
            "platform": platform,
            "status": "FAILED",
            "exit_code": 124,
            "error": f"timed out after {timeout}s",
            "alerts": [],
            "meta_path": str(meta_path) if meta_path.is_file() else None,
            "receipt_path": str(receipt_path) if receipt_path.is_file() else None,
        }
    except Exception as exc:
        return {
            "platform": platform,
            "status": "FAILED",
            "exit_code": 1,
            "error": str(exc),
            "alerts": [],
        }

    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
    receipt = None if dry_run else _read_json_safe(receipt_path)
    alerts = _detect_alerts(platform, combined, receipt)

    if dry_run:
        status = "DRY_RUN" if proc.returncode == 0 else ("SKIPPED" if proc.returncode == 2 else "FAILED")
    elif proc.returncode == 0:
        status = "SUCCESS"
    elif proc.returncode == 2:
        status = "SKIPPED"
    else:
        status = "FAILED"

    out: dict[str, Any] = {
        "platform": platform,
        "status": status,
        "exit_code": proc.returncode,
        "alerts": alerts,
    }
    if meta_path.is_file():
        out["meta_path"] = str(meta_path)
    if receipt_path.is_file():
        out["receipt_path"] = str(receipt_path)

    if platform == "youtube":
        vid = receipt.get("id") if isinstance(receipt, dict) else None
        if isinstance(receipt, dict):
            out["captions_mounted"] = bool(receipt.get("captions_mounted"))
        if vid:
            out["video_id"] = str(vid)
            out["url"] = f"https://youtube.com/shorts/{vid}"
        else:
            m_url = re.search(r"https://youtube\.com/shorts/[A-Za-z0-9_-]+", combined)
            if m_url:
                out["url"] = m_url.group(0)
                out["video_id"] = m_url.group(0).rsplit("/", 1)[-1]
    elif isinstance(receipt, dict):
        if receipt.get("url"):
            out["url"] = str(receipt["url"])
        if receipt.get("title"):
            out["title"] = str(receipt["title"])
        if receipt.get("schedule"):
            out["schedule"] = str(receipt["schedule"])

    if proc.returncode == 2:
        m_login = re.search(r"(?:Run once[^\n]*\n\s*)([^\n]+login[^\n]*)", combined)
        if m_login:
            out["login_cmd"] = m_login.group(1).strip()
        tail = "\n".join(combined.splitlines()[-4:])
        if tail:
            out["tail"] = tail
    elif proc.returncode != 0:
        tail = "\n".join(combined.splitlines()[-8:])
        if tail:
            out["tail"] = tail

    return out


def _format_publish_record_section(
    en_srt_path: Path | None,
    results: dict[str, dict[str, Any]],
    selected_names: list[str],
) -> str:
    lines = ["## 五、多平台发布记录", ""]
    if en_srt_path is not None and en_srt_path.is_file():
        lines.append(f"- **外挂英文字幕（`{en_srt_path.name}`）**：`{en_srt_path}`")
    else:
        lines.append("- **外挂英文字幕**：无")

    label_map = {
        "youtube": "YouTube Shorts",
        "douyin": "抖音",
        "baijiahao": "百家号",
        "kuaishou": "快手",
    }
    for name in selected_names:
        res = results.get(name)
        if not res:
            continue
        label = label_map.get(name, name)
        status = res.get("status", "UNKNOWN")
        alerts = res.get("alerts") or []
        alert_tag = " `[ALERT]`" if alerts else ""
        detail_parts: list[str] = []
        if res.get("url"):
            detail_parts.append(str(res["url"]))
        if name == "youtube":
            if status == "SUCCESS":
                cap_str = (
                    f"已挂载 `{en_srt_path.name}` 字幕"
                    if res.get("captions_mounted") and en_srt_path is not None
                    else "未挂载外挂字幕"
                )
                detail_parts.append(cap_str)
        elif status == "SUCCESS":
            sched = res.get("schedule") or "immediate"
            detail_parts.append("立即发布" if sched == "immediate" else f"定时：{sched}")
        elif status == "SKIPPED":
            detail_parts.append("未登录或 Cookie 失效，已跳过")
        if alerts:
            detail_parts.append("；".join(alerts))
        detail = f" — {'（' + '；'.join(detail_parts) + '）' if detail_parts else ''}"
        if name == "youtube" and res.get("url") and status == "SUCCESS":
            rest = [p for p in detail_parts if p != res["url"]]
            detail = f" — {res['url']}" + (f"（{'；'.join(rest)}）" if rest else "")
        lines.append(f"- **{label}**：`{status}`{alert_tag}{detail}")
    return "\n".join(lines).rstrip() + "\n"


def update_publish_section(
    md_path: Path,
    en_srt_path: Path | None,
    results: dict[str, dict[str, Any]],
    selected_names: list[str],
) -> None:
    text = md_path.read_text(encoding="utf-8")
    new_section = _format_publish_record_section(en_srt_path, results, selected_names)
    pattern = re.compile(r"^##\s*五、多平台发布记录.*$", flags=re.MULTILINE | re.DOTALL)
    if pattern.search(text):
        updated = pattern.sub(new_section, text, count=1)
    else:
        updated = text.rstrip() + "\n\n---\n\n" + new_section
    md_path.write_text(updated, encoding="utf-8")


def _has_other_slot_artifacts(video_dir: Path, session_id: str) -> bool:
    for pat in ("topic-*.md", "script-*.md", "storyboard-*.json", "video-*.mp4"):
        for p in video_dir.glob(pat):
            m = re.search(r"-(\d{4})\.[^.]+$", p.name)
            if m and m.group(1) != session_id:
                return True
    return False


def cleanup_slot_intermediates(
    video_path: Path,
    session_id: str,
    results: dict[str, dict[str, Any]],
    keep_receipts: bool = False,
    engine_dir: Path = ENGINE_DIR,
) -> list[str]:
    video_dir = video_path.parent
    cleaned: list[str] = []

    def _rm(target: Path) -> None:
        if not target.exists() and not target.is_symlink():
            return
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
        cleaned.append(str(target))

    # Slot-scoped intermediate dirs & files in video/YYYY-MM-DD/
    for rel in (
        f"assets-{session_id}",
        f"qc_frames-{session_id}",
        f"preview-{session_id}",
        f"audio-{session_id}",
        f"topic-{session_id}.md",
        f"script-{session_id}.md",
        f"storyboard-{session_id}.json",
        f"voice_meta-{session_id}.json",
        f"baijiahao-thumb-{session_id}.jpg",
    ):
        _rm(video_dir / rel)

    # Platform receipt cleanup: drop receipts only for SUCCESS platforms unless --keep-receipts
    if not keep_receipts:
        for name, _, meta_tpl, out_tpl in PLATFORM_SPECS:
            res = results.get(name)
            if res and res.get("status") == "SUCCESS":
                _rm(video_dir / meta_tpl.format(sid=session_id))
                _rm(video_dir / out_tpl.format(sid=session_id))

    # Un-suffixed legacy intermediates ONLY if no other slot exists in the same day directory
    if not _has_other_slot_artifacts(video_dir, session_id):
        for rel in ("assets", "qc_frames", "preview", "audio", "en.srt"):
            _rm(video_dir / rel)

    # Slot-scoped temp artifacts in video-engine/
    for rel in (
        f"src-{session_id}",
        f"public-{session_id}",
        f"gen_voice_{session_id}.py",
    ):
        _rm(engine_dir / rel)

    return cleaned


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run parallel Stage 6 video uploads, finalize_video_md writeback, and Stage 7 slot-isolated cleanup."
    )
    parser.add_argument("--video", required=True, type=Path, help="Finished video-{HHMM}.mp4 path.")
    parser.add_argument("--md", type=Path, default=None, help="video-{HHMM}.md path (defaults to <video>.md).")
    parser.add_argument(
        "--platforms",
        default="youtube,douyin,baijiahao",
        help="Comma-separated platforms (default: youtube,douyin,baijiahao; supports kuaishou).",
    )
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    parser.add_argument("--stage5b", default="PASS", help="Stage 5B verdict written into video-{HHMM}.md.")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browsers headlessly (default).")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browsers.")
    parser.add_argument("--timeout", type=int, default=420, help="Per-platform timeout seconds (default: 420).")
    parser.add_argument("--no-cleanup", action="store_true", help="Skip Stage 7 cleanup of intermediates.")
    parser.add_argument("--keep-receipts", action="store_true", help="Keep platform meta/uploaded receipt JSONs.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and print commands without uploading/cleaning.")
    args = parser.parse_args()

    video_path = args.video.expanduser().resolve()
    md_path = (args.md or video_path.with_suffix(".md")).expanduser().resolve()
    if not video_path.is_file():
        print(json.dumps({"status": "ERROR", "error": f"video not found: {video_path}"}, ensure_ascii=False))
        return 1
    if not md_path.is_file():
        print(json.dumps({"status": "ERROR", "error": f"md not found: {md_path}"}, ensure_ascii=False))
        return 1

    session_id = extract_session_id(video_path)
    en_srt_path = _resolve_en_srt(video_path)
    wanted = {p.strip().lower() for p in args.platforms.split(",") if p.strip()}
    selected = [spec for spec in PLATFORM_SPECS if spec[0] in wanted]
    selected_names = [s[0] for s in selected]

    results: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
        futures = {
            pool.submit(
                _run_platform,
                name,
                script,
                meta_tpl,
                out_tpl,
                video_path,
                md_path,
                session_id,
                en_srt_path,
                args.privacy,
                args.headless,
                args.timeout,
                args.dry_run,
            ): name
            for name, script, meta_tpl, out_tpl in selected
        }
        for fut in concurrent.futures.as_completed(futures):
            res = fut.result()
            results[res["platform"]] = res

    ordered_results = {name: results[name] for name in selected_names if name in results}
    all_alerts: list[dict[str, str]] = []
    for name in selected_names:
        for alert in (ordered_results.get(name) or {}).get("alerts") or []:
            all_alerts.append({"platform": name, "message": alert})

    metrics: dict[str, Any] = {}
    cleaned: list[str] = []
    if not args.dry_run:
        yt_res = ordered_results.get("youtube") or {}
        captions_mounted = bool(yt_res.get("captions_mounted")) if yt_res else None
        metrics = finalize_video_md.probe_video_metrics(video_path)
        finalize_video_md.update_video_md(
            md_path,
            video_path,
            metrics,
            stage5b_status=args.stage5b,
            captions_mounted=captions_mounted,
        )
        update_publish_section(md_path, en_srt_path, ordered_results, selected_names)
        if not args.no_cleanup:
            cleaned = cleanup_slot_intermediates(
                video_path,
                session_id,
                ordered_results,
                keep_receipts=args.keep_receipts,
            )

    statuses = [r.get("status") for r in ordered_results.values()]
    has_failed = any(s == "FAILED" for s in statuses)
    has_skipped = any(s == "SKIPPED" for s in statuses)
    if args.dry_run and not has_failed:
        overall = "DRY_RUN"
        rc = 0
    elif has_failed:
        overall = "PARTIAL" if any(s == "SUCCESS" for s in statuses) else "FAILED"
        rc = 1
    elif has_skipped:
        overall = "PARTIAL_SKIPPED"
        rc = 2
    else:
        overall = "SUCCESS"
        rc = 0

    summary = {
        "status": overall,
        "video": str(video_path),
        "md": str(md_path),
        "en_srt": str(en_srt_path) if en_srt_path else None,
        "session_id": session_id,
        "metrics": metrics,
        "platforms": ordered_results,
        "alerts": all_alerts,
        "cleaned": cleaned,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
