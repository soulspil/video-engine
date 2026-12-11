#!/usr/bin/env python3
"""Upload a finished publish-tech-video MP4 to Bilibili via official biliup (through `sau`)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
MEDIA_ROOT = ENGINE_DIR.parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
DEFAULT_ACCOUNT = "default"
# 科技 → 计算机技术（见 video-*.md 分区建议）
DEFAULT_TID = 231
BILIUP_BIN = ENGINE_DIR / "bin" / "biliup"

# Shared medias/ slot picker (also used by x-publish).
if str(MEDIA_ROOT) not in sys.path:
    sys.path.insert(0, str(MEDIA_ROOT))
from media_slots import find_nearest_slot, parse_now  # noqa: E402


def resolve_video_slot(
    *,
    video: Path | None,
    md: Path | None,
    now: datetime | None,
    media_root: Path = MEDIA_ROOT,
) -> tuple[Path, Path, str | None]:
    """Resolve mp4 + md.

    With --video: explicit path (md defaults to sibling .md).
    Without --video: shared media_slots upward HHMM pick.
    """
    if video is not None:
        video_path = video.expanduser().resolve()
        md_path = (md or video_path.with_suffix(".md")).expanduser().resolve()
        return video_path, md_path, None

    slot = find_nearest_slot(media_root, "video", now=now)
    video_path = slot.media_path
    if video_path is None or not video_path.is_file():
        raise FileNotFoundError(f"video file missing for slot {slot.slot_key}")
    md_path = md.expanduser().resolve() if md else slot.md_path
    return video_path, md_path, slot.slot_key


def _strip_md_links(text: str) -> str:
    """Convert Markdown links [label](url) into 'label (url)' for Bilibili descriptions."""
    return re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)


def _is_ref_or_comment_line(cleaned: str) -> bool:
    return cleaned.startswith(
        ("参考依据", "参考来源", "参考资料", "评论区互动", "评论区置顶互动")
    )


def _parse_tags_from_backticks(raw: str, *, seen: set[str], tags: list[str]) -> None:
    for part in re.split(r"[,，\s]+", raw):
        tag = part.strip().lstrip("#`")
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)


def parse_video_md(md_path: Path) -> dict:
    """Extract Bilibili title, description, and tags from video-{HHMM}.md.

    Supports legacy publish checklist (主标题 / B站 / 三、引用块) and the
    compact handoff format (# title / ## 简介|视频简介 / ## 标签).
    """
    content = md_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    title = ""
    for i, line in enumerate(lines):
        if "主标题" in line and i + 1 < len(lines):
            candidate = lines[i + 1].strip()
            if candidate and not candidate.startswith("-"):
                title = re.sub(r"^\*\*|\*\*$", "", candidate).strip()
                break
    if not title:
        for line in lines:
            m = re.match(r"^#\s+(.+)$", line.strip())
            if m:
                title = m.group(1).strip()
                break
    if not title:
        title = md_path.stem

    tags: list[str] = []
    seen: set[str] = set()
    in_legacy_tags = False
    in_compact_tags = False
    found_bili_line = False
    for line in lines:
        if re.match(r"^##\s+二、", line):
            in_legacy_tags = True
            in_compact_tags = False
            continue
        if re.match(r"^##\s+标签\b", line):
            in_compact_tags = True
            in_legacy_tags = False
            continue
        if (in_legacy_tags or in_compact_tags) and re.match(r"^##\s+", line):
            break

        if in_compact_tags:
            for m in re.finditer(r"`([^`]+)`", line):
                _parse_tags_from_backticks(m.group(1), seen=seen, tags=tags)
            if not tags:
                for m in re.finditer(r"#([^\s#`]+)", line):
                    tag = m.group(1).strip()
                    if tag and tag not in seen:
                        seen.add(tag)
                        tags.append(tag)
            if tags:
                break
            continue

        if not in_legacy_tags:
            continue

        if "B站" in line or "哔哩" in line:
            found_bili_line = True
            m = re.search(r"`([^`]+)`", line)
            if not m:
                continue
            _parse_tags_from_backticks(m.group(1), seen=seen, tags=tags)
            if tags:
                break
            continue

        if found_bili_line:
            m = re.search(r"`([^`]+)`", line)
            found_bili_line = False
            if not m:
                continue
            _parse_tags_from_backticks(m.group(1), seen=seen, tags=tags)
            if tags:
                break

    desc_lines: list[str] = []
    in_desc_section = False
    compact_desc = False
    for line in lines:
        if re.match(r"^##\s+三、", line):
            in_desc_section = True
            compact_desc = False
            continue
        # Compact handoff uses either "## 简介" or "## 视频简介".
        if re.match(r"^##\s+(?:视频)?简介\b", line):
            in_desc_section = True
            compact_desc = True
            continue
        if in_desc_section and re.match(r"^##\s+", line):
            break
        if not in_desc_section:
            continue

        raw = line.lstrip()
        if compact_desc:
            if not raw or raw.startswith("<!--"):
                continue
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw).strip()
            cleaned = _strip_md_links(cleaned)
            if _is_ref_or_comment_line(cleaned):
                break
            if cleaned:
                desc_lines.append(cleaned)
            continue

        if raw.startswith(">"):
            cleaned = re.sub(r"^>\s?", "", raw)
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned).strip()
            cleaned = _strip_md_links(cleaned)
            if _is_ref_or_comment_line(cleaned):
                break
            if cleaned:
                desc_lines.append(cleaned)

    description = "\n".join(desc_lines).strip()
    # B 站标题上限 80 字；标签通常建议不超过 12 个
    return {
        "title": title[:80],
        "full_title": title,
        "description": description[:2000],
        "tags": tags[:12],
    }


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau bilibili check --account <account>` and return (is_valid, output)."""
    cookie_file = SAU_DIR / "cookies" / f"bilibili_{account}.json"
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    proc = subprocess.run(
        [str(SAU_BIN), "bilibili", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upload finished video to Bilibili via official biliup (wrapped by sau)."
    )
    parser.add_argument(
        "--video",
        type=Path,
        default=None,
        help="Path to the finished MP4. Omit to auto-pick like X (same-day video-HHMM <= now).",
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to video-{HHMM}.md (defaults to slot md / <video>.md).")
    parser.add_argument(
        "--now",
        type=str,
        default=None,
        help="Override local time for slot pick, e.g. 19:00 or 2026-11-19T19:00 (same as x_publish).",
    )
    parser.add_argument(
        "--account",
        default=DEFAULT_ACCOUNT,
        help=f"Bilibili account name in sau cookies/bilibili_<name>.json (default: {DEFAULT_ACCOUNT}).",
    )
    parser.add_argument(
        "--tid",
        type=int,
        default=DEFAULT_TID,
        help=f"Bilibili category tid (default: {DEFAULT_TID} = 科技/计算机技术).",
    )
    parser.add_argument("--schedule", default="", help="Optional schedule time in 'YYYY-MM-DD HH:MM' format.")
    parser.add_argument("--thumbnail", type=Path, default=None, help="Optional cover image path.")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-upload `sau bilibili check`.")
    parser.add_argument("--dry-run", action="store_true", help="Parse metadata and print sau command without uploading.")
    parser.add_argument("--timeout", type=int, default=600, help="Max seconds to wait for upload (default: 600).")
    args = parser.parse_args()

    if not SAU_BIN.is_file():
        print(f"ERROR: sau runtime not found: {SAU_BIN}", file=sys.stderr)
        return 1

    try:
        video_path, md_path, slot_key = resolve_video_slot(
            video=args.video,
            md=args.md,
            now=parse_now(args.now) if args.now else None,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not video_path.is_file():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1
    if not md_path.is_file():
        print(f"ERROR: Metadata markdown not found: {md_path}", file=sys.stderr)
        return 1

    meta = parse_video_md(md_path)
    meta["account"] = args.account
    meta["tid"] = args.tid
    meta["video"] = str(video_path)
    meta["md"] = str(md_path)
    if slot_key:
        meta["slot_key"] = slot_key
    if args.schedule:
        meta["schedule"] = args.schedule

    sau_args = [
        "bilibili",
        "upload-video",
        "--account",
        args.account,
        "--file",
        str(video_path),
        "--title",
        meta["title"],
        "--desc",
        meta["description"],
        "--tid",
        str(args.tid),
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

    cmd = [str(SAU_BIN), *sau_args]

    if args.dry_run:
        print("=== Parsed Bilibili Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("=== biliup binary ===")
        print(BILIUP_BIN if BILIUP_BIN.is_file() else "(symlink missing; sau will auto-download)")
        print("=== Command ===")
        print(" ".join(cmd))
        return 0

    if not args.skip_check:
        is_valid, check_out = check_account_cookie(args.account)
        if not is_valid:
            print(
                f"SKIPPED: Bilibili account '{args.account}' is not logged in or cookie expired ({check_out}).\n"
                f"Run once in a local terminal to scan QR:\n"
                f"  {SAU_BIN} bilibili login --account {args.account}",
                file=sys.stderr,
            )
            return 2

    try:
        proc = subprocess.run(cmd, cwd=str(SAU_DIR), text=True, timeout=args.timeout if args.timeout > 0 else None)
    except subprocess.TimeoutExpired:
        print(f"ERROR: Bilibili upload timed out after {args.timeout}s.", file=sys.stderr)
        return 124
    if proc.returncode != 0:
        return proc.returncode

    # 视频回执对槽位选择无用，成功后不落盘
    print(
        f"SUCCESS: Bilibili upload submitted. "
        f"slot_key={slot_key or '(manual)'} title={meta['title']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
