from __future__ import annotations

import base64
import hashlib
import html as html_lib
import re
import tempfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
UL_RE = re.compile(r"^[-*]\s+(.*)$")
OL_RE = re.compile(r"^(\d+)\.\s+(.*)$")
BQ_RE = re.compile(r"^>\s?(.*)$")
# HTML comments in md (e.g. <!-- 抖音短标题：... -->) must never enter X body.
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# bold before italic so ** wins over *
INLINE_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
INLINE_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
INLINE_CODE_RE = re.compile(r"`([^`]+)`")
HASHTAG_RE = re.compile(r"(?<!\w)#([^\s#]+)")


def strip_html_comments(text: str) -> str:
    return HTML_COMMENT_RE.sub("", text)


def is_douyin_short_title(text: str) -> bool:
    """Publish metadata: `抖音短标题：...` must never enter the X Article body."""
    t = (text or "").strip()
    while t.startswith(">"):
        t = t[1:].lstrip()
    return t.startswith("抖音短标题")

_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _base36(n: int) -> str:
    chars = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n <= 0:
        return "0"
    out: list[str] = []
    while n:
        n, r = divmod(n, 36)
        out.append(chars[r])
    return "".join(reversed(out))


@dataclass
class ParsedImage:
    path: Path
    alt: str
    caption: str = ""


@dataclass
class ArticleDocument:
    title: str
    image_paths: list[Path]  # cover first
    # body image refs in order of appearance (may include cover)
    body_images: list[ParsedImage] = field(default_factory=list)
    # intermediate blocks before media_id substitution: type + fields
    # image blocks: {"type":"image","path":Path,"caption":str,"alt":str}
    raw_blocks: list[dict[str, Any]] = field(default_factory=list)
    # keep TemporaryDirectory alive until images are uploaded (HTML data: URIs)
    _asset_tmpdir: Any = field(default=None, repr=False, compare=False)


def _resolve_image(md_path: Path, ref: str) -> Path | None:
    ref = ref.strip()
    if ref.startswith("http://") or ref.startswith("https://"):
        return None
    candidate = (md_path.parent / ref).resolve()
    if candidate.is_file():
        return candidate
    return None


def _strip_inline_code(text: str) -> str:
    return INLINE_CODE_RE.sub(r"\1", text)


def _inline_styles(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Flatten **bold** / *italic* / `code` into plain text + style ranges (UTF-16)."""
    text = _strip_inline_code(text)
    styles: list[dict[str, Any]] = []
    # Process bold first, then italic on the result (simple left-to-right)
    out_parts: list[str] = []
    pos = 0
    # Combined scan for **...** then remaining *...*
    pattern = re.compile(r"\*\*(.+?)\*\*|\*(.+?)\*")
    for m in pattern.finditer(text):
        before = text[pos : m.start()]
        out_parts.append(before)
        if m.group(1) is not None:
            content = m.group(1)
            style = "bold"
        else:
            content = m.group(2)
            style = "italic"
        start = utf16_len("".join(out_parts))
        out_parts.append(content)
        styles.append(
            {"offset": start, "length": utf16_len(content), "style": style}
        )
        pos = m.end()
    out_parts.append(text[pos:])
    plain = "".join(out_parts)
    return plain, styles


def _hashtag_spans(text: str) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    for m in HASHTAG_RE.finditer(text):
        # include leading #
        full = m.group(0)
        start = utf16_len(text[: m.start()])
        spans.append(
            {
                "from_index": start,
                "to_index": start + utf16_len(full),
                "text": m.group(1),
            }
        )
    return spans


def detect_article_format(path: Path, sample: str | None = None) -> str:
    """Return 'html' or 'md' from suffix or content sniff."""
    suf = path.suffix.lower()
    if suf in {".html", ".htm"}:
        return "html"
    if suf in {".md", ".markdown"}:
        return "md"
    text = sample
    if text is None:
        text = path.read_text(encoding="utf-8", errors="replace")[:8000]
    low = text.lstrip().lower()
    if (
        low.startswith("<!doctype html")
        or low.startswith("<html")
        or 'id="article-content"' in text
        or "<article" in low[:2000]
    ):
        return "html"
    return "md"


# X Articles allow up to 25 inline images; tweet posts are capped at 4.
ARTICLE_MAX_IMAGES = 25


def parse_article_document(
    path: Path, max_images: int = ARTICLE_MAX_IMAGES
) -> ArticleDocument:
    """Parse markdown or HTML article into ArticleDocument."""
    path = path.expanduser().resolve()
    if detect_article_format(path) == "html":
        return parse_html_document(path, max_images=max_images)
    return parse_markdown_document(path, max_images=max_images)


def _materialize_image_src(
    src: str, base_dir: Path, assets_dir: Path
) -> Path | None:
    src = (src or "").strip()
    if not src:
        return None
    if src.startswith("data:"):
        header, _, data = src.partition(",")
        if not data:
            return None
        mime = header[5:].split(";")[0].strip().lower() or "image/png"
        if "base64" in header.lower():
            raw = base64.b64decode(data)
        else:
            raw = unquote(data).encode("utf-8")
        ext = _MIME_EXT.get(mime, ".bin")
        name = hashlib.sha256(raw).hexdigest()[:16] + ext
        out = assets_dir / name
        if not out.exists():
            out.write_bytes(raw)
        return out
    if src.startswith("http://") or src.startswith("https://"):
        return None
    candidate = (base_dir / src).resolve()
    if candidate.is_file():
        return candidate
    return None


def _fenced_markdown(code: str, lang: str = "") -> str:
    body = (code or "").strip("\n")
    fence = "```"
    while fence in body:
        fence += "`"
    opener = f"{fence}{lang}" if lang else fence
    return f"{opener}\n{body}\n{fence}"


def _escape_md_cell(text: str) -> str:
    return (text or "").replace("\n", " ").replace("|", "\\|").strip()


def _table_to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    norm = [list(row) + [""] * (width - len(row)) for row in rows]
    header = [_escape_md_cell(c) for c in norm[0]]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in norm[1:]:
        lines.append("| " + " | ".join(_escape_md_cell(c) for c in row) + " |")
    return "\n".join(lines)


def _is_md_table_line(line: str) -> bool:
    s = (line or "").strip()
    return s.startswith("|") and s.count("|") >= 2


def _merge_image_captions(raw_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach following ▲ caption paragraphs to the preceding image block."""
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(raw_blocks):
        block = raw_blocks[i]
        if block.get("kind") == "image" and i + 1 < len(raw_blocks):
            nxt = raw_blocks[i + 1]
            if (
                nxt.get("kind") == "text"
                and nxt.get("type") == "unstyled"
                and (nxt.get("text") or "").lstrip().startswith("▲")
            ):
                caption = (nxt.get("text") or "").lstrip().lstrip("▲").strip()
                block = {**block, "caption": caption or block.get("caption") or ""}
                out.append(block)
                i += 2
                continue
        if (
            block.get("kind") == "text"
            and (block.get("text") or "").lstrip().startswith("▲")
        ):
            # orphan caption leftover
            i += 1
            continue
        out.append(block)
        i += 1
    return out


class _ArticleHTMLParser(HTMLParser):
    """Extract title/blocks from #article-content (or <body> fallback)."""

    SKIP = {"script", "style", "noscript", "button", "svg", "head"}

    def __init__(self, base_dir: Path, assets_dir: Path, max_images: int) -> None:
        super().__init__(convert_charrefs=True)
        self.base_dir = base_dir
        self.assets_dir = assets_dir
        self.max_images = max_images
        self.in_scope = False
        self.saw_article_content = False
        self.scope_depth = 0
        self.skip_depth = 0
        self.title = ""
        self.image_paths: list[Path] = []
        self.body_images: list[ParsedImage] = []
        self.raw_blocks: list[dict[str, Any]] = []
        self._block_tag: str | None = None
        self._list_type: str | None = None  # ul / ol
        self._text_parts: list[str] = []
        self._styles: list[dict[str, Any]] = []
        self._style_stack: list[str] = []
        self._img_in_block: dict[str, Any] | None = None
        self.allow_body_fallback = False
        self._tags_depth = 0
        self._tag_items: list[str] = []
        self._in_tag_item = False
        self._tag_item_parts: list[str] = []
        self._in_pre = False
        self._pre_parts: list[str] = []
        self._in_table = False
        self._table_rows: list[list[str]] = []
        self._table_row: list[str] | None = None
        self._table_cell_parts: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {k: (v or "") for k, v in attrs}
        tag = tag.lower()

        if tag == "article" and ad.get("id") == "article-content":
            self.saw_article_content = True
            self.in_scope = True
            self.scope_depth = 1
            return
        if tag == "div" and ad.get("id") == "article-content":
            self.saw_article_content = True
            self.in_scope = True
            self.scope_depth = 1
            return
        if (
            self.allow_body_fallback
            and not self.saw_article_content
            and tag == "body"
        ):
            self.in_scope = True
            self.scope_depth = 1
            return

        if not self.in_scope:
            return

        if tag in ("div", "section", "article", "main"):
            self.scope_depth += 1

        if self.skip_depth or tag in self.SKIP:
            self.skip_depth += 1
            return

        classes = set((ad.get("class") or "").split())
        if tag == "div" and "tags" in classes:
            self._flush_block()
            self._tags_depth = 1
            self._tag_items = []
            self._in_tag_item = False
            self._tag_item_parts = []
            return
        if self._tags_depth:
            if tag in ("div", "section"):
                self._tags_depth += 1
            if tag in ("span", "a", "li") and "tag" in classes:
                self._in_tag_item = True
                self._tag_item_parts = []
            return

        if tag == "div" and "prompt-label" in classes:
            self._flush_block()
            self._block_tag = "prompt-label"
            self._text_parts = []
            self._styles = []
            self._style_stack = []
            self._img_in_block = None
            return
        if tag == "pre":
            self._flush_block()
            self._in_pre = True
            self._pre_parts = []
            return
        if tag == "table":
            self._flush_block()
            self._in_table = True
            self._table_rows = []
            self._table_row = None
            self._table_cell_parts = None
            return
        if self._in_table:
            if tag == "tr":
                self._finish_table_cell()
                self._table_row = []
            elif tag in ("td", "th"):
                self._finish_table_cell()
                self._table_cell_parts = []
            elif tag == "br" and self._table_cell_parts is not None:
                self._table_cell_parts.append(" ")
            return
        if tag == "figcaption":
            if self._block_tag is not None:
                self._flush_block()
            self._block_tag = "figcaption"
            self._text_parts = []
            self._styles = []
            self._style_stack = []
            return

        if tag in ("strong", "b"):
            self._style_stack.append("Bold")
            return
        if tag in ("em", "i"):
            self._style_stack.append("Italic")
            return
        if tag == "br":
            if self._in_pre:
                self._pre_parts.append("\n")
            else:
                self._text_parts.append("\n")
            return
        if tag == "img":
            self._handle_img(ad)
            return
        if tag in ("h1", "h2", "h3", "p", "blockquote", "li"):
            self._flush_block()
            self._block_tag = tag
            self._text_parts = []
            self._styles = []
            self._style_stack = []
            self._img_in_block = None
            return
        if tag in ("ul", "ol"):
            self._flush_block()
            self._list_type = tag
            return

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if not self.in_scope:
            return

        if self.skip_depth:
            self.skip_depth -= 1
            return

        if self._tags_depth:
            if self._in_tag_item and tag in ("span", "a", "li"):
                text = html_lib.unescape("".join(self._tag_item_parts)).strip()
                if text:
                    self._tag_items.append(text)
                self._in_tag_item = False
                self._tag_item_parts = []
            if tag in ("div", "section"):
                self._tags_depth -= 1
                if self._tags_depth <= 0:
                    self._flush_tag_line()
                    self._tags_depth = 0
                    # Opening <div class="tags"> incremented scope_depth.
                    self.scope_depth -= 1
                    if self.scope_depth <= 0:
                        self._flush_block()
                        self.in_scope = False
            return

        if self._in_pre:
            if tag == "pre":
                self._flush_pre()
            return

        if self._in_table:
            if tag in ("td", "th"):
                self._finish_table_cell()
            elif tag == "tr":
                self._finish_table_cell()
                if self._table_row is not None:
                    self._table_rows.append(self._table_row)
                    self._table_row = None
            elif tag == "table":
                self._finish_table_cell()
                if self._table_row is not None:
                    self._table_rows.append(self._table_row)
                    self._table_row = None
                self._flush_table()
            return

        if tag == "figcaption" and self._block_tag == "figcaption":
            self._flush_figcaption()
            return

        if tag in ("strong", "b", "em", "i"):
            if self._style_stack:
                self._style_stack.pop()
            return

        if tag in ("h1", "h2", "h3", "p", "blockquote", "li"):
            if self._block_tag == tag:
                self._flush_block()
            return

        if tag in ("ul", "ol"):
            if self._list_type == tag:
                self._list_type = None
            return

        if tag == "div" and self._block_tag == "prompt-label":
            self._flush_block()

        if tag in ("div", "section", "article", "main", "body"):
            self.scope_depth -= 1
            if self.scope_depth <= 0:
                self._flush_block()
                self.in_scope = False

    def handle_data(self, data: str) -> None:
        if self._tags_depth and self._in_tag_item:
            if data:
                self._tag_item_parts.append(data)
            return
        if not self.in_scope or self.skip_depth:
            return
        if self._in_pre:
            if data:
                self._pre_parts.append(data)
            return
        if self._in_table and self._table_cell_parts is not None:
            if data:
                self._table_cell_parts.append(data)
            return
        if self._block_tag is None:
            return
        if not data:
            return
        start = utf16_len("".join(self._text_parts))
        self._text_parts.append(data)
        if self._style_stack:
            # nested styles: apply innermost only (Draft-like single style)
            style = self._style_stack[-1]
            self._styles.append(
                {"offset": start, "length": utf16_len(data), "style": style}
            )

    def _handle_img(self, ad: dict[str, str]) -> None:
        if self._img_in_block is not None:
            self._flush_block()
        path = _materialize_image_src(ad.get("src", ""), self.base_dir, self.assets_dir)
        if not path:
            return
        alt = html_lib.unescape(ad.get("alt", "")).strip()
        self._img_in_block = {"path": path, "alt": alt, "caption": ""}

    def _flush_block(self) -> None:
        if self._block_tag is None and self._img_in_block is None:
            return
        text = html_lib.unescape("".join(self._text_parts)).strip()
        img = self._img_in_block

        # image-only (or image + negligible text) paragraph
        if img is not None and (not text or text == img.get("alt")):
            path: Path = img["path"]
            alt = img["alt"]
            if len(self.image_paths) < self.max_images:
                if path not in self.image_paths:
                    self.image_paths.append(path)
                self.body_images.append(
                    ParsedImage(
                        path=path, alt=alt, caption=img.get("caption") or ""
                    )
                )
                self.raw_blocks.append(
                    {
                        "kind": "image",
                        "path": path,
                        "alt": alt,
                        "caption": img.get("caption") or "",
                    }
                )
            self._block_tag = None
            self._text_parts = []
            self._styles = []
            self._style_stack = []
            self._img_in_block = None
            return

        if img is not None and text:
            # mixed: emit image then text
            path = img["path"]
            alt = img["alt"]
            caption = img.get("caption") or ""
            if len(self.image_paths) < self.max_images:
                if path not in self.image_paths:
                    self.image_paths.append(path)
                self.body_images.append(ParsedImage(path=path, alt=alt, caption=caption))
                self.raw_blocks.append(
                    {"kind": "image", "path": path, "alt": alt, "caption": caption}
                )

        tag = self._block_tag
        self._block_tag = None
        self._text_parts = []
        styles = self._styles
        self._styles = []
        self._style_stack = []
        self._img_in_block = None

        if not tag or not text:
            return
        if is_douyin_short_title(text):
            return

        if tag == "h1":
            if not self.title:
                self.title = text
            block_type = "header-one"
        elif tag == "h2":
            block_type = "header-two"
        elif tag == "h3":
            # X Articles supports headings up to header-two only.
            block_type = "header-two"
        elif tag == "blockquote":
            block_type = "blockquote"
        elif tag == "li":
            block_type = (
                "ordered-list-item"
                if self._list_type == "ol"
                else "unordered-list-item"
            )
        else:
            block_type = "unstyled"

        if tag == "prompt-label" and text and not styles:
            styles = [{"offset": 0, "length": utf16_len(text), "style": "Bold"}]

        # markdown parser uses lowercase "bold"/"italic"
        norm_styles = [
            {
                "offset": s["offset"],
                "length": s["length"],
                "style": "bold" if s["style"] == "Bold" else "italic",
            }
            for s in styles
        ]
        block: dict[str, Any] = {
            "kind": "text",
            "type": block_type,
            "text": text,
            "styles": norm_styles,
        }
        if block_type == "unstyled":
            tags = _hashtag_spans(text)
            if tags:
                block["hashtags"] = tags
        self.raw_blocks.append(block)

    def _flush_pre(self) -> None:
        text = html_lib.unescape("".join(self._pre_parts)).strip("\n")
        self._in_pre = False
        self._pre_parts = []
        if not text.strip() or is_douyin_short_title(text):
            return
        self.raw_blocks.append(
            {"kind": "markdown", "markdown": _fenced_markdown(text)}
        )

    def _finish_table_cell(self) -> None:
        if self._table_cell_parts is None:
            return
        cell = html_lib.unescape("".join(self._table_cell_parts))
        cell = re.sub(r"\s+", " ", cell).strip()
        if self._table_row is None:
            self._table_row = []
        self._table_row.append(cell)
        self._table_cell_parts = None

    def _flush_table(self) -> None:
        rows = [row for row in self._table_rows if any(cell.strip() for cell in row)]
        self._in_table = False
        self._table_rows = []
        self._table_row = None
        self._table_cell_parts = None
        markdown = _table_to_markdown(rows)
        if not markdown:
            return
        self.raw_blocks.append({"kind": "markdown", "markdown": markdown})

    def _flush_figcaption(self) -> None:
        text = html_lib.unescape("".join(self._text_parts)).strip()
        self._block_tag = None
        self._text_parts = []
        self._styles = []
        self._style_stack = []
        if not text or is_douyin_short_title(text):
            return
        if self._img_in_block is not None:
            self._img_in_block["caption"] = text
            return
        if self.raw_blocks and self.raw_blocks[-1].get("kind") == "image":
            if not self.raw_blocks[-1].get("caption"):
                self.raw_blocks[-1]["caption"] = text
            return
        self.raw_blocks.append(
            {"kind": "text", "type": "unstyled", "text": text, "styles": []}
        )

    def _flush_tag_line(self) -> None:
        text = " ".join(self._tag_items).strip()
        self._tag_items = []
        self._in_tag_item = False
        self._tag_item_parts = []
        if not text or is_douyin_short_title(text):
            return
        block: dict[str, Any] = {
            "kind": "text",
            "type": "unstyled",
            "text": text,
            "styles": [],
        }
        tags = _hashtag_spans(text)
        if tags:
            block["hashtags"] = tags
        self.raw_blocks.append(block)


def parse_html_document(
    html_path: Path, max_images: int = ARTICLE_MAX_IMAGES
) -> ArticleDocument:
    raw = html_path.read_text(encoding="utf-8")
    tmp = tempfile.TemporaryDirectory(prefix="x-article-assets-")
    assets_dir = Path(tmp.name)
    parser = _ArticleHTMLParser(html_path.parent, assets_dir, max_images)
    parser.feed(raw)
    parser.close()
    if not parser.saw_article_content and not parser.raw_blocks:
        parser = _ArticleHTMLParser(html_path.parent, assets_dir, max_images)
        parser.allow_body_fallback = True
        parser.feed(raw)
        parser.close()

    title = parser.title or html_path.stem
    raw_blocks = _merge_image_captions(parser.raw_blocks)

    # drop duplicate title heading (first h1 matching title)
    cleaned: list[dict[str, Any]] = []
    title_consumed = False
    for block in raw_blocks:
        if (
            not title_consumed
            and block.get("kind") == "text"
            and block.get("type") == "header-one"
            and block.get("text") == title
        ):
            title_consumed = True
            continue
        cleaned.append(block)

    # sync body_images captions from merged blocks
    body_images: list[ParsedImage] = []
    for block in cleaned:
        if block.get("kind") == "image":
            body_images.append(
                ParsedImage(
                    path=block["path"],
                    alt=block.get("alt") or "",
                    caption=block.get("caption") or "",
                )
            )

    return ArticleDocument(
        title=title,
        image_paths=list(parser.image_paths[:max_images]),
        body_images=body_images,
        raw_blocks=cleaned,
        _asset_tmpdir=tmp,
    )


def parse_markdown_document(
    md_path: Path, max_images: int = ARTICLE_MAX_IMAGES
) -> ArticleDocument:
    raw = strip_html_comments(md_path.read_text(encoding="utf-8"))
    lines = raw.splitlines()

    title = ""
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break
    if not title:
        title = md_path.stem

    image_paths: list[Path] = []
    body_images: list[ParsedImage] = []
    raw_blocks: list[dict[str, Any]] = []
    title_consumed = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # skip empty
        if not stripped:
            i += 1
            continue
        if is_douyin_short_title(stripped):
            i += 1
            continue

        # image + optional caption
        img_m = IMAGE_MD_RE.fullmatch(stripped) or (
            IMAGE_MD_RE.search(stripped) if stripped.startswith("![") else None
        )
        if img_m and IMAGE_MD_RE.fullmatch(stripped):
            alt = img_m.group(1).strip()
            path = _resolve_image(md_path, img_m.group(2))
            caption = ""
            if i + 1 < len(lines) and lines[i + 1].strip().startswith("▲"):
                caption = lines[i + 1].strip().lstrip("▲").strip()
                i += 1
            if path and len(image_paths) < max_images:
                if path not in image_paths:
                    image_paths.append(path)
                body_images.append(ParsedImage(path=path, alt=alt, caption=caption))
                raw_blocks.append(
                    {
                        "kind": "image",
                        "path": path,
                        "alt": alt,
                        "caption": caption,
                    }
                )
            i += 1
            continue

        # skip lone caption leftovers
        if stripped.startswith("▲"):
            i += 1
            continue

        hm = HEADING_RE.match(line)
        if hm:
            level = len(hm.group(1))
            heading_text = hm.group(2).strip()
            if level == 1 and not title_consumed and heading_text == title:
                title_consumed = True
                i += 1
                continue
            if level == 1:
                block_type = "header-one"
            elif level == 2:
                block_type = "header-two"
            else:
                # X Articles supports headings up to header-two only.
                block_type = "header-two"
            plain, styles = _inline_styles(heading_text)
            raw_blocks.append(
                {"kind": "text", "type": block_type, "text": plain, "styles": styles}
            )
            i += 1
            continue

        bq = BQ_RE.match(line)
        if bq:
            plain, styles = _inline_styles(bq.group(1))
            raw_blocks.append(
                {
                    "kind": "text",
                    "type": "blockquote",
                    "text": plain,
                    "styles": styles,
                }
            )
            i += 1
            continue

        ul = UL_RE.match(line)
        if ul:
            plain, styles = _inline_styles(ul.group(1))
            raw_blocks.append(
                {
                    "kind": "text",
                    "type": "unordered-list-item",
                    "text": plain,
                    "styles": styles,
                }
            )
            i += 1
            continue

        ol = OL_RE.match(line)
        if ol:
            plain, styles = _inline_styles(ol.group(2))
            raw_blocks.append(
                {
                    "kind": "text",
                    "type": "ordered-list-item",
                    "text": plain,
                    "styles": styles,
                }
            )
            i += 1
            continue

        # fenced code → markdown entity (X Articles code blocks)
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            i += 1
            code_lines: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            plain = "\n".join(code_lines)
            if plain.strip():
                raw_blocks.append(
                    {"kind": "markdown", "markdown": _fenced_markdown(plain, lang)}
                )
            continue

        if _is_md_table_line(stripped):
            table_lines = [stripped]
            i += 1
            while i < len(lines) and _is_md_table_line(lines[i]):
                table_lines.append(lines[i].strip())
                i += 1
            raw_blocks.append(
                {"kind": "markdown", "markdown": "\n".join(table_lines)}
            )
            continue

        plain, styles = _inline_styles(stripped)
        tags = _hashtag_spans(plain)
        block: dict[str, Any] = {
            "kind": "text",
            "type": "unstyled",
            "text": plain,
            "styles": styles,
        }
        if tags:
            block["hashtags"] = tags
        raw_blocks.append(block)
        i += 1

    return ArticleDocument(
        title=title,
        image_paths=image_paths[:max_images],
        body_images=body_images,
        raw_blocks=raw_blocks,
    )


def build_content_state(
    doc: ArticleDocument,
    media_ids: dict[Path, str] | None = None,
    *,
    placeholder: bool = False,
) -> dict[str, Any]:
    """
    Build snake_case content_state.
    media_ids maps local Path -> X media_id.
    If placeholder=True (dry-run), use path.name as media_id stand-in.
    """
    blocks: list[dict[str, Any]] = []
    entities: list[dict[str, Any]] = []
    entity_key_n = 0
    block_key_n = 1

    def next_block_key() -> str:
        nonlocal block_key_n
        k = _base36(block_key_n)
        block_key_n += 1
        return k

    for raw in doc.raw_blocks:
        if raw["kind"] == "image":
            path: Path = raw["path"]
            if placeholder:
                media_id = f"dry-run:{path.name}"
            else:
                assert media_ids is not None
                if path not in media_ids:
                    continue
                media_id = media_ids[path]
            ek = entity_key_n
            entity_key_n += 1
            entities.append(
                {
                    "key": str(ek),
                    "value": {
                        "type": "image",
                        "mutability": "immutable",
                        "data": {
                            "caption": raw.get("caption") or raw.get("alt") or "",
                            "media_items": [
                                {
                                    "media_category": "tweet_image",
                                    "media_id": media_id,
                                }
                            ],
                        },
                    },
                }
            )
            blocks.append(
                {
                    "key": next_block_key(),
                    "text": " ",
                    "type": "atomic",
                    "entity_ranges": [
                        {"offset": 0, "length": 1, "key": ek}
                    ],
                }
            )
            continue

        if raw["kind"] == "markdown":
            markdown = (raw.get("markdown") or "").strip()
            if not markdown:
                continue
            ek = entity_key_n
            entity_key_n += 1
            entities.append(
                {
                    "key": str(ek),
                    "value": {
                        "type": "markdown",
                        "mutability": "mutable",
                        "data": {"markdown": markdown},
                    },
                }
            )
            blocks.append(
                {
                    "key": next_block_key(),
                    "text": " ",
                    "type": "atomic",
                    "entity_ranges": [
                        {"offset": 0, "length": 1, "key": ek}
                    ],
                }
            )
            continue

        block: dict[str, Any] = {
            "key": next_block_key(),
            "text": raw["text"],
            "type": raw["type"],
        }
        styles = raw.get("styles") or []
        if styles:
            block["inline_style_ranges"] = styles
        hashtags = raw.get("hashtags") or []
        if hashtags:
            block["data"] = {"hashtags": hashtags}
        blocks.append(block)

    return {"blocks": blocks, "entities": entities}


def cover_media_payload(
    doc: ArticleDocument,
    media_ids: dict[Path, str] | None = None,
    *,
    placeholder: bool = False,
) -> dict[str, str] | None:
    if not doc.image_paths:
        return None
    cover = doc.image_paths[0]
    if placeholder:
        media_id = f"dry-run:{cover.name}"
    else:
        assert media_ids is not None
        media_id = media_ids[cover]
    return {"media_category": "tweet_image", "media_id": media_id}
