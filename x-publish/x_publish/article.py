from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .content_state import ARTICLE_MAX_IMAGES, is_douyin_short_title

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


@dataclass
class ArticlePayload:
    title: str
    text: str
    image_paths: list[Path]  # cover first, max ARTICLE_MAX_IMAGES
    char_count: int


def _resolve_image(md_path: Path, ref: str) -> Path | None:
    ref = ref.strip()
    if ref.startswith("http://") or ref.startswith("https://"):
        return None
    candidate = (md_path.parent / ref).resolve()
    if candidate.is_file():
        return candidate
    return None


def parse_article(
    md_path: Path, max_images: int = ARTICLE_MAX_IMAGES
) -> ArticlePayload:
    raw = HTML_COMMENT_RE.sub("", md_path.read_text(encoding="utf-8"))
    lines = raw.splitlines()
    title = ""
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break
    if not title:
        title = md_path.stem

    image_paths: list[Path] = []
    text_lines: list[str] = []

    for line in lines:
        # skip caption lines under images (▲ ...)
        if line.strip().startswith("▲"):
            continue
        if is_douyin_short_title(line):
            continue
        imgs = list(IMAGE_MD_RE.finditer(line))
        if imgs:
            for m in imgs:
                if len(image_paths) >= max_images:
                    break
                path = _resolve_image(md_path, m.group(2))
                if path and path not in image_paths:
                    image_paths.append(path)
            # drop image markdown from body; keep any leftover text
            stripped = IMAGE_MD_RE.sub("", line).strip()
            if stripped:
                text_lines.append(stripped)
            continue

        hm = HEADING_RE.match(line)
        if hm:
            text_lines.append(hm.group(2).strip())
            continue

        text_lines.append(line)

    while text_lines and not text_lines[-1].strip():
        text_lines.pop()

    body = "\n".join(text_lines).strip()
    # ensure title leads the post
    if not body.startswith(title):
        text = f"{title}\n\n{body}".strip()
    else:
        text = body

    return ArticlePayload(
        title=title,
        text=text,
        image_paths=image_paths[:max_images],
        char_count=len(text),
    )


def assert_longform_allowed(
    text: str,
    subscription_type: str | None,
    required: list[str],
    max_chars: int,
) -> None:
    """Legacy Buffer long-post gate (kept for tests / optional checks)."""
    if subscription_type not in required:
        raise RuntimeError(
            f"X long-form not available: subscriptionType={subscription_type!r}, "
            f"need one of {required}. Refusing to truncate or switch channel."
        )
    if len(text) > max_chars:
        raise RuntimeError(
            f"article text length {len(text)} exceeds maxChars={max_chars}; "
            "refusing to truncate or split thread."
        )


def assert_articles_allowed(
    subscription_type: str | None,
    required: list[str],
    *,
    live: bool,
    bearer_token: str | None,
) -> None:
    if subscription_type not in required:
        raise RuntimeError(
            f"X Articles not available: subscriptionType={subscription_type!r}, "
            f"need one of {required}."
        )
    if live and not bearer_token:
        raise RuntimeError(
            "X Articles live publish requires a user-context Bearer token "
            "(env X_BEARER_TOKEN or config xApi.bearerToken)."
        )
