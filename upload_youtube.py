#!/usr/bin/env python3
"""Upload a finished publish-tech-video MP4 to YouTube using porjo/youtubeuploader."""

from __future__ import annotations

import argparse
import json
import os
import re
import selectors
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_SECRETS = Path.home() / ".config" / "youtubeuploader" / "client_secrets.json"
DEFAULT_CACHE = Path.home() / ".config" / "youtubeuploader" / "request.token"
DEFAULT_PLAYLIST_ID = "PLdpM0Nqjzy8w3ODP00Kc2OTTbZSu0Ray2"  # 科技观察哨
YOUTUBE_UPLOADER_BIN = "/opt/homebrew/bin/youtubeuploader"
DEFAULT_CHUNK_SIZE = 16777216  # 16 MiB (matches youtubeuploader's native default)
PROGRESS_RE = re.compile(r"Progress:.*?,\s*(\d+)k\s*/\s*(\d+)k\s*\(([\d.]+)%\)")


def _strip_md_links(text: str) -> str:
    """Convert Markdown links [label](url) into 'label (url)' for plain-text YouTube descriptions."""
    return re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)


def _sanitize_youtube_text(text: str) -> str:
    """Replace '<' and '>' which YouTube Data API v3 rejects with invalidDescription/invalidTitle."""
    text = text.replace("<=", "≤").replace(">=", "≥")
    text = re.sub(r"\s>\s", " → ", text)
    return text.replace("<", "＜").replace(">", "＞")


def parse_video_md(md_path: Path, add_shorts_tag: bool = True) -> dict:
    """Extract title, description, and tags from a video-{HHMM}.md publish manifest."""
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

    # 2. Extract description from section "## 三、发布简介与评论区互动文案"
    desc_lines: list[str] = []
    in_desc_section = False
    for line in lines:
        if re.match(r"^##\s+三、", line):
            in_desc_section = True
            continue
        if in_desc_section and re.match(r"^##\s+", line):
            break
        if in_desc_section and line.lstrip().startswith(">"):
            cleaned = re.sub(r"^>\s?", "", line.lstrip())
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
            cleaned = _strip_md_links(cleaned)
            # Skip pinned-comment-only prompt in YouTube description
            if cleaned.startswith("评论区置顶互动"):
                continue
            desc_lines.append(cleaned)

    description = "\n".join(desc_lines).strip()
    if add_shorts_tag and "#Shorts" not in description:
        description = f"{description}\n\n#Shorts #科技科普".strip()

    # 3. Extract tags from section "## 二、分平台直接复制标签"
    tags: list[str] = []
    seen: set[str] = set()
    in_tags_section = False
    for line in lines:
        if re.match(r"^##\s+二、", line):
            in_tags_section = True
            continue
        if in_tags_section and re.match(r"^##\s+", line):
            break
        if in_tags_section:
            # Prefer backtick-wrapped tag lists
            m = re.search(r"`([^`]+)`", line)
            if m:
                raw = m.group(1)
                parts = re.split(r"[,，\s]+", raw)
                for p in parts:
                    tag = p.lstrip("#").strip()
                    if tag and tag not in seen:
                        seen.add(tag)
                        tags.append(tag)

    if add_shorts_tag and "Shorts" not in seen:
        tags.append("Shorts")

    # YouTube title limit is 100 chars; tags total limit is 500 chars; '<' and '>' are forbidden by API v3
    return {
        "title": _sanitize_youtube_text(title)[:100],
        "description": _sanitize_youtube_text(description)[:5000],
        "tags": tags[:15],
    }


def _terminate_process(proc: subprocess.Popen) -> None:
    """Gracefully terminate a subprocess, falling back to kill."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _run_attempt_with_watchdog(
    cmd: list[str],
    stall_timeout: float,
    finalize_timeout: float,
    attempt: int,
    max_attempts: int,
) -> tuple[int, bool]:
    """Run youtubeuploader once while monitoring byte progress for stalls.

    Returns (returncode, stalled).
    """
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    assert proc.stdout is not None
    fd = proc.stdout.fileno()
    sel = selectors.DefaultSelector()
    sel.register(fd, selectors.EVENT_READ)

    last_progress_at = time.monotonic()
    last_uploaded_kb = -1
    reached_100 = False
    buf = ""
    stalled = False

    try:
        while True:
            events = sel.select(timeout=1.0)
            now = time.monotonic()
            if events:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
                buf += chunk.decode("utf-8", errors="replace")
                parts = re.split(r"[\r\n]+", buf)
                buf = parts.pop()
                for line in parts:
                    m = PROGRESS_RE.search(line)
                    if not m:
                        continue
                    uploaded_kb = int(m.group(1))
                    total_kb = int(m.group(2))
                    pct = float(m.group(3))
                    if uploaded_kb > last_uploaded_kb:
                        last_uploaded_kb = uploaded_kb
                        last_progress_at = now
                    if not reached_100 and (pct >= 100.0 or (total_kb > 0 and uploaded_kb >= total_kb)):
                        reached_100 = True
                        last_progress_at = now

            limit = finalize_timeout if reached_100 else stall_timeout
            if limit > 0 and (now - last_progress_at) > limit:
                phase = "finalizing at 100%" if reached_100 else f"at {max(last_uploaded_kb, 0)}k"
                print(
                    f"\nWARNING: YouTube upload stalled ({phase}) for >{int(limit)}s "
                    f"(attempt {attempt}/{max_attempts}); terminating.",
                    file=sys.stderr,
                )
                stalled = True
                _terminate_process(proc)
                break

            if proc.poll() is not None and not events:
                break
    except KeyboardInterrupt:
        _terminate_process(proc)
        raise
    finally:
        sel.close()
        proc.stdout.close()

    returncode = proc.wait()
    return returncode, stalled


def run_upload_with_retries(
    cmd: list[str],
    stall_timeout: float,
    finalize_timeout: float,
    max_retries: int,
) -> int:
    """Run youtubeuploader with stall watchdog and automatic retries."""
    max_attempts = max(1, max_retries + 1)
    last_rc = 1
    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            print(f"Retrying YouTube upload (attempt {attempt}/{max_attempts})...", file=sys.stderr)
            time.sleep(3)
        rc, stalled = _run_attempt_with_watchdog(
            cmd,
            stall_timeout=stall_timeout,
            finalize_timeout=finalize_timeout,
            attempt=attempt,
            max_attempts=max_attempts,
        )
        last_rc = rc
        if rc == 0 and not stalled:
            return 0
        if attempt < max_attempts:
            reason = "stall detected" if stalled else f"exit code {rc}"
            print(f"Attempt {attempt} failed ({reason}); preparing retry.", file=sys.stderr)
    return last_rc


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload finished video to YouTube via youtubeuploader.")
    parser.add_argument("--video", required=True, type=Path, help="Path to the finished MP4 file.")
    parser.add_argument("--md", type=Path, default=None, help="Path to video-{HHMM}.md (defaults to <video>.md).")
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"], help="YouTube privacy status (default: public).")
    parser.add_argument("--category-id", default="28", help="YouTube category ID (default: 28 = Science & Technology).")
    parser.add_argument("--language", default="zh-Hans", help="Video language (default: zh-Hans).")
    parser.add_argument("--secrets", type=Path, default=DEFAULT_SECRETS, help="Path to client_secrets.json.")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="Path to request.token cache.")
    parser.add_argument("--no-shorts", action="store_true", help="Do not append #Shorts tag.")
    parser.add_argument("--no-notify", action="store_true", help="Disable subscriber notifications.")
    parser.add_argument("--playlist-id", default=DEFAULT_PLAYLIST_ID, help=f"YouTube playlist ID to add video to (default: {DEFAULT_PLAYLIST_ID}; pass empty string to skip).")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE, help=f"Upload chunk size in bytes (default: {DEFAULT_CHUNK_SIZE} = 16 MiB).")
    parser.add_argument("--stall-timeout", type=float, default=90.0, help="Seconds without byte progress before aborting an attempt (default: 90; 0 disables).")
    parser.add_argument("--finalize-timeout", type=float, default=240.0, help="Seconds to wait for API response after 100%% upload (default: 240; 0 disables).")
    parser.add_argument("--max-retries", type=int, default=2, help="Max retries after a stall or failed attempt (default: 2).")
    parser.add_argument("--dry-run", action="store_true", help="Print parsed metadata and command without uploading.")
    args = parser.parse_args()

    video_path = args.video.expanduser().resolve()
    if not video_path.is_file():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1

    md_path = (args.md or video_path.with_suffix(".md")).expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Metadata markdown not found: {md_path}", file=sys.stderr)
        return 1

    secrets_path = args.secrets.expanduser().resolve()
    if not secrets_path.is_file():
        print(f"ERROR: client_secrets.json not found: {secrets_path}", file=sys.stderr)
        return 1

    cache_path = args.cache.expanduser().resolve()
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    meta = parse_video_md(md_path, add_shorts_tag=not args.no_shorts)
    meta["privacyStatus"] = args.privacy
    meta["categoryId"] = args.category_id
    meta["language"] = args.language

    meta_json_path = video_path.parent / f"youtube-meta-{video_path.stem.split('-')[-1]}.json"
    out_json_path = video_path.parent / f"youtube-uploaded-{video_path.stem.split('-')[-1]}.json"

    uploader_bin = YOUTUBE_UPLOADER_BIN if Path(YOUTUBE_UPLOADER_BIN).exists() else "youtubeuploader"
    cmd = [
        uploader_bin,
        "-secrets", str(secrets_path),
        "-cache", str(cache_path),
        "-filename", str(video_path),
        "-metaJSON", str(meta_json_path),
        "-metaJSONout", str(out_json_path),
        "-privacy", args.privacy,
        "-categoryId", args.category_id,
        "-language", args.language,
        "-chunksize", str(args.chunk_size),
    ]
    if args.no_notify:
        cmd.append("-notify=false")
    if args.playlist_id:
        for pid in args.playlist_id.split(","):
            pid = pid.strip()
            if pid:
                cmd.extend(["-playlistID", pid])

    if args.dry_run:
        print("=== Parsed Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("\n=== Command ===")
        print(" ".join(cmd))
        return 0

    meta_json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    returncode = run_upload_with_retries(
        cmd,
        stall_timeout=args.stall_timeout,
        finalize_timeout=args.finalize_timeout,
        max_retries=args.max_retries,
    )
    if returncode != 0:
        return returncode

    if out_json_path.is_file():
        try:
            uploaded = json.loads(out_json_path.read_text(encoding="utf-8"))
            vid = uploaded.get("id")
            if vid:
                print(f"YouTube URL: https://youtube.com/shorts/{vid}")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
