from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import VideoConfig

TITLE_RE = re.compile(
    r"\*\*主标题[^*]*\*\*[：:]\s*\n\s*(.+)",
    re.MULTILINE,
)
ALT_TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
DOUYIN_TAGS_RE = re.compile(
    r"\*\*抖音[^*]*\*\*[：:]\s*\n\s*`([^`]+)`",
    re.MULTILINE,
)
SECTION3_RE = re.compile(r"^## 三、发布简介[^\n]*\n", re.MULTILINE)
# Compact handoff: "## 简介" or "## 视频简介"
COMPACT_INTRO_RE = re.compile(r"^##\s+(?:视频)?简介\b[^\n]*\n", re.MULTILINE)
TAGS_SECTION_RE = re.compile(r"^##\s+标签\b[^\n]*\n", re.MULTILINE)
STOP_IN_INTRO_RE = re.compile(r"\*\*参考(依据|来源)\*\*|\*\*评论区")
HASHTAG_RE = re.compile(r"#([^\s#`]+)")


@dataclass
class VideoPayload:
    title: str
    caption: str
    tags: list[str]
    duration_seconds: float
    video_path: Path


def probe_duration(video_path: Path) -> float:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return float(out)
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError) as e:
        raise RuntimeError(f"cannot probe duration for {video_path}: {e}") from e


def _extract_title(text: str) -> str:
    m = TITLE_RE.search(text)
    if m:
        return m.group(1).strip()
    m = ALT_TITLE_RE.search(text)
    if m:
        return m.group(1).strip()
    return "科技观察哨"


def _strip_md_inline(s: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return s.strip()


def _section_body(text: str, match: re.Match[str]) -> str:
    rest = text[match.end() :]
    next_sec = re.search(r"\n## ", rest)
    if next_sec:
        rest = rest[: next_sec.start()]
    return rest


def _extract_description(text: str) -> str:
    """Legacy checklist (blockquote under 三、发布简介) or compact ## 简介|视频简介."""
    m = SECTION3_RE.search(text)
    if m:
        rest = _section_body(text, m)
        lines_out: list[str] = []
        for line in rest.splitlines():
            if STOP_IN_INTRO_RE.search(line):
                break
            stripped = line.lstrip()
            if not stripped.startswith(">"):
                continue
            content = _strip_md_inline(stripped[1:].lstrip())
            if content:
                lines_out.append(content)
        return "\n".join(lines_out).strip()

    m = COMPACT_INTRO_RE.search(text)
    if not m:
        return ""
    rest = _section_body(text, m)
    lines_out = []
    for line in rest.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--"):
            continue
        if STOP_IN_INTRO_RE.search(stripped):
            break
        content = _strip_md_inline(stripped)
        if content:
            lines_out.append(content)
    return "\n".join(lines_out).strip()


def _tags_from_tokens(raw: str) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for m in HASHTAG_RE.finditer(raw):
        tag = "#" + m.group(1).strip()
        if tag == "#" or tag in seen:
            continue
        seen.add(tag)
        tags.append(tag)
    return tags


def _extract_tags(text: str, count: int) -> list[str]:
    tags: list[str] = []
    m = DOUYIN_TAGS_RE.search(text)
    if m:
        tags = _tags_from_tokens(m.group(1))

    if not tags:
        m = TAGS_SECTION_RE.search(text)
        if m:
            tags = _tags_from_tokens(_section_body(text, m))

    if not tags:
        tags = ["#数码科普", "#实用技巧", "#科技观察哨"]
    return tags[:count]


def _build_caption(title: str, desc: str, tags: list[str], max_c: int) -> str:
    """title + blank line + 发布简介 + blank line + tags."""
    parts = [title.strip()]
    if desc.strip():
        parts.append(desc.strip())
    tag_str = " ".join(tags).strip()
    if tag_str:
        parts.append(tag_str)
    caption = "\n\n".join(parts)
    if max_c > 0 and len(caption) > max_c:
        return caption[: max_c - 1] + "…"
    return caption


def parse_video(
    md_path: Path,
    video_path: Path,
    cfg: VideoConfig,
    duration: float | None = None,
) -> VideoPayload:
    text = md_path.read_text(encoding="utf-8")
    title = _extract_title(text)
    desc = _extract_description(text)
    tags = _extract_tags(text, cfg.tag_count)
    dur = duration if duration is not None else probe_duration(video_path)
    if dur > cfg.max_seconds:
        raise RuntimeError(
            f"video duration {dur:.2f}s exceeds max {cfg.max_seconds}s"
        )
    caption = _build_caption(title, desc, tags, cfg.caption_max_chars)
    return VideoPayload(
        title=title,
        caption=caption,
        tags=tags,
        duration_seconds=dur,
        video_path=video_path,
    )
