#!/usr/bin/env python3
"""Upload a finished publish-tech-video MP4 to Douyin using dreammis/social-auto-upload (`sau`)."""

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
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = "default"
DEFAULT_DECLARATION = "内容由AI生成"
DEFAULT_COLLECTION = "科技观察哨"

# Patchright already provides native stealth; legacy stealth.min.js interferes with
# Douyin's blob Web Worker chunk uploader and stalls video uploads after phase=init.
SAU_NO_STEALTH_RUNNER = (
    "import sys, uploader.douyin_uploader.main as dm, sau_cli\n"
    "async def _noop(ctx): return ctx\n"
    "dm.set_init_script = _noop\n"
    "sys.argv = ['sau'] + sys.argv[1:]\n"
    "raise SystemExit(sau_cli.main())"
)


def _strip_md_links(text: str) -> str:
    """Convert Markdown links [label](url) into plain label text for Douyin captions."""
    return re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)


def parse_video_md(md_path: Path) -> dict:
    """Extract Douyin-adapted title, description, and tags (<=5) from video-{HHMM}.md."""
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

    # 2. Extract Douyin tags from "## 二、分平台直接复制标签" -> "- **抖音..."
    tags: list[str] = []
    seen: set[str] = set()
    in_tags_section = False
    found_douyin_line = False
    for line in lines:
        if re.match(r"^##\s+二、", line):
            in_tags_section = True
            continue
        if in_tags_section and re.match(r"^##\s+", line):
            break
        if not in_tags_section:
            continue

        if "抖音" in line:
            found_douyin_line = True
            m = re.search(r"`([^`]+)`", line)
            if not m:
                continue
            raw = m.group(1)
        elif found_douyin_line:
            m = re.search(r"`([^`]+)`", line)
            found_douyin_line = False
            if not m:
                continue
            raw = m.group(1)
        else:
            continue

        for part in re.split(r"[,，\s]+", raw):
            tag = part.lstrip("#").strip()
            if tag and tag not in seen:
                seen.add(tag)
                tags.append(tag)
        if tags:
            break

    # 3. Extract main summary from "## 三、发布简介与评论区互动文案" (exclude reference links & pinned comment)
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
            if cleaned.startswith(("参考来源", "参考依据", "参考资料", "参考文献", "参考链接", "评论区置顶互动", "评论区互动")):
                skip_refs = True
                continue
            if skip_refs:
                if not cleaned:
                    skip_refs = False
                continue
            if cleaned:
                desc_lines.append(cleaned)

    description = "\n".join(desc_lines).strip()

    # Douyin creator studio caps title at 30 chars and recommends <= 5 hashtags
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


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau douyin check --account <account>` and return (is_valid, output)."""
    cookie_file = SAU_DIR / "cookies" / f"douyin_{account}.json"
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    proc = subprocess.run(
        [str(SAU_BIN), "douyin", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload finished video to Douyin via social-auto-upload (`sau`).")
    parser.add_argument("--video", required=True, type=Path, help="Path to the finished MP4 file.")
    parser.add_argument("--md", type=Path, default=None, help="Path to video-{HHMM}.md (defaults to <video>.md).")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Douyin account name in sau (default: {DEFAULT_ACCOUNT}).")
    parser.add_argument("--schedule", default="", help="Optional schedule time in 'YYYY-MM-DD HH:MM' format.")
    parser.add_argument("--thumbnail", type=Path, default=None, help="Optional 3:4 portrait thumbnail path.")
    parser.add_argument(
        "--collection",
        default=DEFAULT_COLLECTION,
        help=f"Existing Douyin collection name (default: {DEFAULT_COLLECTION}; pass empty string to skip).",
    )
    parser.add_argument(
        "--declaration",
        default=DEFAULT_DECLARATION,
        help=f"Douyin self-declaration text (default: {DEFAULT_DECLARATION}; pass empty string to omit).",
    )
    parser.add_argument("--headed", action="store_true", help="Run browser in headed mode instead of headless.")
    parser.add_argument("--debug", action="store_true", help="Enable sau debug mode.")
    parser.add_argument("--timeout", type=int, default=300, help="Max seconds to wait for sau upload before aborting (default: 300).")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-upload `sau douyin check`.")
    parser.add_argument("--dry-run", action="store_true", help="Parse metadata and print sau command without uploading.")
    args = parser.parse_args()

    if not SAU_BIN.is_file() or not SAU_PYTHON.is_file():
        print(f"ERROR: sau runtime not found under: {SAU_DIR / '.venv'}", file=sys.stderr)
        return 1

    video_path = args.video.expanduser().resolve()
    if not video_path.is_file():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1

    md_path = (args.md or video_path.with_suffix(".md")).expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Metadata markdown not found: {md_path}", file=sys.stderr)
        return 1

    meta = parse_video_md(md_path)
    meta["account"] = args.account
    meta["declaration"] = args.declaration
    if args.schedule:
        meta["schedule"] = args.schedule
    if args.collection:
        meta["collection"] = args.collection

    sau_args = [
        "douyin",
        "upload-video",
        "--account",
        args.account,
        "--file",
        str(video_path),
        "--title",
        meta["title"],
        "--desc",
        meta["description"],
    ]
    if meta["tags"]:
        sau_args.extend(["--tags", ",".join(meta["tags"])])
    if args.schedule:
        sau_args.extend(["--schedule", args.schedule])
    if args.thumbnail:
        thumb_path = args.thumbnail.expanduser().resolve()
        if not thumb_path.is_file():
            print(f"ERROR: Thumbnail file not found: {thumb_path}", file=sys.stderr)
            return 1
        sau_args.extend(["--thumbnail", str(thumb_path)])
        meta["thumbnail"] = str(thumb_path)
    if args.declaration:
        sau_args.extend(["--declaration", args.declaration])
    if args.collection:
        sau_args.extend(["--collection", args.collection])
    sau_args.append("--headed" if args.headed else "--headless")
    if args.debug:
        sau_args.append("--debug")

    cmd = [str(SAU_PYTHON), "-c", SAU_NO_STEALTH_RUNNER, *sau_args]

    session_id = extract_session_id(video_path)
    meta_json_path = video_path.parent / f"douyin-meta-{session_id}.json"
    out_json_path = video_path.parent / f"douyin-uploaded-{session_id}.json"

    if args.dry_run:
        print("=== Parsed Douyin Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("=== Command ===")
        print(" ".join(cmd))
        return 0

    if not args.skip_check:
        is_valid, check_out = check_account_cookie(args.account)
        if not is_valid:
            print(
                f"SKIPPED: Douyin account '{args.account}' is not logged in or cookie expired ({check_out}).\n"
                f"Run once to scan QR code:\n  {SAU_BIN} douyin login --account {args.account} --headed",
                file=sys.stderr,
            )
            return 2

    meta_json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    try:
        proc = subprocess.run(cmd, cwd=str(SAU_DIR), text=True, timeout=args.timeout if args.timeout > 0 else None)
    except subprocess.TimeoutExpired:
        print(f"ERROR: Douyin upload timed out after {args.timeout}s.", file=sys.stderr)
        return 124
    if proc.returncode != 0:
        return proc.returncode

    result = {
        "platform": "douyin",
        "status": "SUCCESS",
        "account": args.account,
        "video": str(video_path),
        "title": meta["title"],
        "tags": meta["tags"],
        "declaration": args.declaration,
        "collection": args.collection,
        "schedule": args.schedule or "immediate",
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }
    out_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SUCCESS: Douyin upload submitted. Metadata: {meta_json_path}, Result: {out_json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
