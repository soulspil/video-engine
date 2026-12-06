#!/usr/bin/env python3
"""Upload a finished publish-tech-video MP4 to Baidu Baijiahao using social-auto-upload (`sau`)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SAU_DIR = Path(__file__).resolve().parent / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
DEFAULT_ACCOUNT = "default"
DEFAULT_COLLECTION = "科技观察哨"
DEFAULT_DECLARATION = "含AI生成内容"


def _strip_md_links(text: str) -> str:
    """Convert Markdown links [label](url) into plain label text for captions."""
    return re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)


def _extract_tags_for_platform(lines: list[str], platform_keywords: tuple[str, ...]) -> list[str]:
    """Extract backticked tags under a matching platform bullet in section 二."""
    in_tags_section = False
    found_line = False
    for line in lines:
        if re.match(r"^##\s+二、", line):
            in_tags_section = True
            continue
        if in_tags_section and re.match(r"^##\s+", line):
            break
        if not in_tags_section:
            continue

        if any(kw in line for kw in platform_keywords):
            found_line = True
            m = re.search(r"`([^`]+)`", line)
            raw = m.group(1) if m else ""
        elif found_line:
            m = re.search(r"`([^`]+)`", line)
            found_line = False
            raw = m.group(1) if m else ""
        else:
            continue

        if not raw:
            continue

        tags: list[str] = []
        seen: set[str] = set()
        for part in re.split(r"[,，\s]+", raw):
            tag = part.lstrip("#").strip()
            if tag and tag not in seen:
                seen.add(tag)
                tags.append(tag)
        if tags:
            return tags
    return []


def parse_video_md(md_path: Path) -> dict:
    """Extract Baijiahao-adapted title (<=30 chars), description, and tags (<=5) from video-{HHMM}.md."""
    content = md_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    # 1. Extract main title: line immediately after "主标题" bullet
    title = ""
    for i, line in enumerate(lines):
        if "主标题" in line and i + 1 < len(lines):
            candidate = lines[i + 1].strip()
            if candidate and not candidate.startswith("-"):
                title = re.sub(r"^\*\*|\*\*$", "", candidate).strip()
                break
    if not title:
        title = md_path.stem

    # 2. Extract tags: prefer Baijiahao, fall back to Douyin or Bilibili
    tags = _extract_tags_for_platform(lines, ("百家号",))
    if not tags:
        tags = _extract_tags_for_platform(lines, ("抖音",))
    if not tags:
        tags = _extract_tags_for_platform(lines, ("B站",))

    # 3. Extract main summary from "## 三、发布简介与评论区互动文案"
    desc_lines: list[str] = []
    in_desc_section = False
    skip_refs = False
    for line in lines:
        if re.match(r"^##\s+三、", line):
            in_desc_section = True
            continue
        if in_desc_section and re.match(r"^##\s+", line):
            break
        if in_desc_section and line.lstrip().startswith(">"):
            cleaned = re.sub(r"^>\s?", "", line.lstrip())
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned).strip()
            cleaned = _strip_md_links(cleaned)
            if cleaned.startswith(("参考来源", "参考依据", "评论区置顶互动")):
                skip_refs = True
                continue
            if skip_refs:
                if not cleaned:
                    skip_refs = False
                continue
            if cleaned:
                desc_lines.append(cleaned)

    description = "\n".join(desc_lines).strip()

    # Baijiahao video uploader caps title at 30 chars (minimum 9 chars handled in sau)
    return {
        "title": title[:30],
        "full_title": title,
        "description": description[:500],
        "tags": tags[:5],
    }


def extract_session_id(video_path: Path) -> str:
    """Return HHMM suffix from video-{HHMM}.mp4, or full stem if unmatched."""
    parts = video_path.stem.split("-")
    return parts[-1] if len(parts) > 1 else video_path.stem


def generate_landscape_thumbnail(video_path: Path, out_path: Path, seek_sec: float = 1.5) -> Path:
    """Extract a frame from the video and compose a 1280x720 16:9 blurred-pillarbox cover for Baijiahao."""
    filter_complex = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,boxblur=20:5,eq=brightness=-0.12[b];"
        "[fg]scale=-2:720[f];"
        "[b][f]overlay=(W-w)/2:(H-h)/2"
    )
    for sec in (seek_sec, 0.2):
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            str(sec),
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-filter_complex",
            filter_complex,
            "-q:v",
            "2",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0:
            return out_path
    raise RuntimeError(f"Failed to generate Baijiahao 16:9 thumbnail from {video_path}")


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau baijiahao check --account <account>` and return (is_valid, output)."""
    cookie_file = SAU_DIR / "cookies" / f"baijiahao_{account}.json"
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    proc = subprocess.run(
        [str(SAU_BIN), "baijiahao", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload finished video to Baidu Baijiahao via social-auto-upload (`sau`).")
    parser.add_argument("--video", required=True, type=Path, help="Path to the finished MP4 file.")
    parser.add_argument("--md", type=Path, default=None, help="Path to video-{HHMM}.md (defaults to <video>.md).")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Baijiahao account name in sau (default: {DEFAULT_ACCOUNT}).")
    parser.add_argument(
        "--thumbnail",
        type=Path,
        default=None,
        help="Optional 16:9 landscape cover image path (auto-generated from video if omitted).",
    )
    parser.add_argument(
        "--collection",
        default=DEFAULT_COLLECTION,
        help=f"Existing Baijiahao collection name (default: {DEFAULT_COLLECTION}; pass empty string to skip).",
    )
    parser.add_argument("--headed", action="store_true", help="Run browser in headed mode instead of headless.")
    parser.add_argument("--debug", action="store_true", help="Enable sau debug mode.")
    parser.add_argument("--timeout", type=int, default=360, help="Max seconds to wait for sau upload before aborting (default: 360).")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-upload `sau baijiahao check`.")
    parser.add_argument("--dry-run", action="store_true", help="Parse metadata and print sau command without uploading.")
    args = parser.parse_args()

    if not SAU_BIN.is_file():
        print(f"ERROR: sau binary not found: {SAU_BIN}", file=sys.stderr)
        return 1

    video_path = args.video.expanduser().resolve()
    if not video_path.is_file():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1

    md_path = (args.md or video_path.with_suffix(".md")).expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Metadata markdown not found: {md_path}", file=sys.stderr)
        return 1

    session_id = extract_session_id(video_path)
    meta = parse_video_md(md_path)
    meta["account"] = args.account
    meta["declaration"] = DEFAULT_DECLARATION
    if args.collection:
        meta["collection"] = args.collection

    if args.thumbnail:
        thumb_path = args.thumbnail.expanduser().resolve()
        if not thumb_path.is_file():
            print(f"ERROR: Thumbnail file not found: {thumb_path}", file=sys.stderr)
            return 1
        meta["thumbnail_source"] = "explicit"
    else:
        thumb_path = video_path.parent / f"baijiahao-thumb-{session_id}.jpg"
        if not args.dry_run:
            generate_landscape_thumbnail(video_path, thumb_path)
        meta["thumbnail_source"] = "auto_16x9_from_video"
    meta["thumbnail"] = str(thumb_path)

    cmd = [
        str(SAU_BIN),
        "baijiahao",
        "upload-video",
        "--account",
        args.account,
        "--file",
        str(video_path),
        "--title",
        meta["title"],
        "--thumbnail",
        str(thumb_path),
    ]
    if meta["description"]:
        cmd.extend(["--desc", meta["description"]])
    if meta["tags"]:
        cmd.extend(["--tags", ",".join(meta["tags"])])
    if args.collection:
        cmd.extend(["--collection", args.collection])
    cmd.append("--headed" if args.headed else "--headless")
    if args.debug:
        cmd.append("--debug")

    meta_json_path = video_path.parent / f"baijiahao-meta-{session_id}.json"
    out_json_path = video_path.parent / f"baijiahao-uploaded-{session_id}.json"

    if args.dry_run:
        print("=== Parsed Baijiahao Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("=== Command ===")
        print(" ".join(cmd))
        return 0

    if not args.skip_check:
        is_valid, check_out = check_account_cookie(args.account)
        if not is_valid:
            print(
                f"SKIPPED: Baijiahao account '{args.account}' is not logged in or cookie expired ({check_out}).\n"
                f"Run once to scan QR code:\n  {SAU_BIN} baijiahao login --account {args.account} --headed",
                file=sys.stderr,
            )
            return 2

    meta_json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    try:
        proc = subprocess.run(cmd, cwd=str(SAU_DIR), text=True, timeout=args.timeout if args.timeout > 0 else None)
    except subprocess.TimeoutExpired:
        print(f"ERROR: Baijiahao upload timed out after {args.timeout}s.", file=sys.stderr)
        return 124
    if proc.returncode != 0:
        return proc.returncode

    result = {
        "platform": "baijiahao",
        "status": "SUCCESS",
        "account": args.account,
        "video": str(video_path),
        "title": meta["title"],
        "tags": meta["tags"],
        "thumbnail": str(thumb_path),
        "declaration": DEFAULT_DECLARATION,
        "collection": args.collection,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }
    out_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SUCCESS: Baijiahao upload submitted. Metadata: {meta_json_path}, Result: {out_json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
