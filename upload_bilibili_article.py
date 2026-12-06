#!/usr/bin/env python3
"""Publish a finished article Markdown as a Bilibili column (专栏)."""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import mimetypes
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
HASHTAG_LINE_RE = re.compile(r"^(#[^\s#].*)$")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
INLINE_CODE_RE = re.compile(r"`([^`]+)`")
ARTICLE_ID_RE = re.compile(r"/read/(?:preview/)?cv?(\d+)|/(\d{6,})$")
ARTICLE_STEM_RE = re.compile(r"article-(\d{4})")
TAG_RE = re.compile(r"<\s*([a-z0-9]+)", re.I)

ENGINE_DIR = Path(__file__).resolve().parent
MEDIA_ROOT = ENGINE_DIR.parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
DEFAULT_ACCOUNT = "default"
# 科技 → 数码 (二级分类；发布必须用二级 id)
DEFAULT_CATEGORY = 26
CREATIVE_BASE = "https://api.bilibili.com/x/article/creative"
ALLOWED_TAGS = frozenset(
    {
        "p",
        "span",
        "br",
        "h1",
        "figure",
        "img",
        "figcaption",
        "a",
        "strong",
        "blockquote",
        "ul",
        "ol",
        "li",
    }
)

if str(MEDIA_ROOT) not in sys.path:
    sys.path.insert(0, str(MEDIA_ROOT))
from bilibili_receipts import bilibili_receipt_path, receipt_day_from_slot_or_path  # noqa: E402
from media_slots import find_nearest_slot, parse_now  # noqa: E402


def load_cookie_map(cookie_path: Path) -> dict[str, str]:
    data = json.loads(cookie_path.read_text(encoding="utf-8"))
    cookies = data.get("cookie_info", {}).get("cookies")
    if not isinstance(cookies, list):
        raise ValueError(f"unexpected cookie format: {cookie_path}")
    out: dict[str, str] = {}
    for item in cookies:
        name = item.get("name")
        value = item.get("value")
        if name and value is not None:
            out[str(name)] = str(value)
    if "SESSDATA" not in out or "bili_jct" not in out:
        raise ValueError(f"cookie missing SESSDATA/bili_jct: {cookie_path}")
    return out


def credential_from_cookie_file(cookie_path: Path):
    from bilibili_api import Credential

    m = load_cookie_map(cookie_path)
    return Credential(
        sessdata=m.get("SESSDATA"),
        bili_jct=m.get("bili_jct"),
        dedeuserid=m.get("DedeUserID"),
        buvid3=m.get("buvid3") or m.get("buvid3".upper()) or m.get("BUVID3"),
        buvid4=m.get("buvid4") or m.get("BUVID4"),
    )


def resolve_article_slot(
    *,
    md: Path | None,
    now: datetime | None,
    media_root: Path = MEDIA_ROOT,
) -> tuple[Path, str | None]:
    if md is not None:
        return md.expanduser().resolve(), None
    slot = find_nearest_slot(media_root, "article", now=now)
    return slot.md_path, slot.slot_key


def check_account_cookie(account: str) -> tuple[bool, str]:
    cookie_file = SAU_DIR / "cookies" / f"bilibili_{account}.json"
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    if not SAU_BIN.is_file():
        return False, f"sau runtime not found: {SAU_BIN}"
    proc = subprocess.run(
        [str(SAU_BIN), "bilibili", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def _hhmm_from_slot_or_md(slot_key: str | None, source_path: Path) -> str:
    if slot_key:
        parts = slot_key.split(":")
        if len(parts) >= 3:
            return parts[-1]
    m = ARTICLE_STEM_RE.match(source_path.stem)
    if m:
        return m.group(1)
    # Non-slot sources (e.g. index.html): use local clock HHMM for receipt name.
    return datetime.now().strftime("%H%M")


def data_uri_for_image(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise ValueError(f"not an image: {path}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def figure_html(url: str, caption: str = "") -> str:
    cap = html.escape(caption or "")
    return (
        f'<figure class="img-box" contenteditable="false">'
        f'<img src="{html.escape(url, quote=True)}">'
        f'<figcaption class="caption" contenteditable="">{cap}</figcaption>'
        f"</figure>"
    )


def _inline_to_html(text: str) -> str:
    """Convert bold/code markdown; escape the rest. Returns HTML fragments."""

    parts: list[str] = []
    pos = 0
    # Process **bold** and `code` left-to-right without nesting support.
    token_re = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
    for m in token_re.finditer(text):
        if m.start() > pos:
            parts.append(html.escape(text[pos : m.start()]))
        if m.group(1) is not None:
            parts.append(f"<strong>{html.escape(m.group(1))}</strong>")
        else:
            parts.append(html.escape(m.group(2)))
        pos = m.end()
    if pos < len(text):
        parts.append(html.escape(text[pos:]))
    return "".join(parts)


def _p(inner: str) -> str:
    return f"<p>{inner}</p>"


def dropped_tags(html_body: str) -> list[str]:
    found = {m.group(1).lower() for m in TAG_RE.finditer(html_body)}
    return sorted(found - ALLOWED_TAGS)


DATA_IMG_MARKER_RE = re.compile(r"<!--BILI_IMG_DATA:(\d+)\|((?:(?!-->).)*)-->")


def parse_html_for_column(html_path: Path) -> dict[str, Any]:
    """Parse a local HTML article for column publish (no markdown round-trip).

    Images may be ``data:`` URIs or relative files. ``data:`` images become
    ``<!--BILI_IMG_DATA:i|caption-->`` markers; relative files use path markers.
    Non-whitelisted tags (h2/h3/header/…) are demoted or unwrapped.
    """
    from bs4 import BeautifulSoup, Comment, Tag

    raw = html_path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(raw, "html.parser")
    root = soup.find("article") or soup.find("main") or soup.body
    if root is None:
        raise ValueError(f"no article/main/body in {html_path}")

    title = ""
    h1 = root.find("h1")
    if h1 and h1.get_text(strip=True):
        title = h1.get_text(" ", strip=True)
    elif soup.title and soup.title.string:
        title = soup.title.string.strip()
    if not title:
        title = html_path.stem

    image_paths: list[Path] = []
    data_uris: list[str] = []
    missing_images: list[str] = []
    seen_paths: set[Path] = set()

    # Demote headings not in whitelist; unwrap chrome wrappers.
    for tag_name in ("h2", "h3", "h4", "h5", "h6"):
        for el in list(root.find_all(tag_name)):
            strong = soup.new_tag("strong")
            strong.extend(list(el.contents))
            p = soup.new_tag("p")
            p.append(strong)
            el.replace_with(p)
    for tag_name in ("header", "section", "div", "main", "article", "footer"):
        for el in list(root.find_all(tag_name)):
            el.unwrap()

    # Drop remaining h1 in body (title field carries it).
    for el in list(root.find_all("h1")):
        el.decompose()

    for img in list(root.find_all("img")):
        src = (img.get("src") or "").strip()
        caption = ""
        parent = img.parent
        if parent and getattr(parent, "name", None) == "figure":
            figcaption = parent.find("figcaption")
            if figcaption:
                caption = figcaption.get_text(" ", strip=True)
        if not caption:
            caption = (img.get("alt") or "").strip()
        caption = caption.replace("--", "—")

        marker_body: str | None = None
        if src.startswith("data:image/"):
            idx = len(data_uris)
            data_uris.append(src)
            marker_body = f"BILI_IMG_DATA:{idx}|{caption}"
        elif src.startswith(("http://", "https://")):
            frag = BeautifulSoup(figure_html(src, caption), "html.parser")
            target = parent if parent and parent.name == "figure" else img
            target.replace_with(frag)
            continue
        elif src:
            resolved = (html_path.parent / src).resolve()
            if resolved.is_file():
                if resolved not in seen_paths:
                    seen_paths.add(resolved)
                    image_paths.append(resolved)
                marker_body = f"BILI_IMG:{resolved}|{caption}"
            else:
                missing_images.append(src)
        else:
            missing_images.append("(empty img src)")

        target = parent if parent and parent.name == "figure" else img
        if marker_body:
            target.replace_with(Comment(marker_body))
        else:
            target.decompose()

    # Strip disallowed attributes / tags left behind.
    for el in list(root.find_all(True)):
        if not isinstance(el, Tag):
            continue
        name = el.name.lower()
        if name not in ALLOWED_TAGS and name not in {"html", "body"}:
            el.unwrap()
            continue
        if name == "img":
            src_attr = el.get("src")
            el.attrs = {"src": src_attr} if src_attr else {}
        elif name == "a":
            href = el.get("href")
            el.attrs = {"href": href} if href else {}
        elif name in {"figure", "figcaption"}:
            el.attrs = {
                k: v
                for k, v in {
                    "class": el.get("class"),
                    "contenteditable": el.get("contenteditable"),
                }.items()
                if v is not None
            }
        else:
            el.attrs = {}

    # bs4 Comment.__str__ returns bare text without <!-- -->; wrap explicitly.
    parts: list[str] = []
    for child in root.contents:
        if isinstance(child, Comment):
            parts.append(f"<!--{child}-->")
        else:
            parts.append(str(child))
    content_html = "".join(parts)
    return {
        "title": title,
        "content_html": content_html,
        "hashtags": [],
        "image_paths": image_paths,
        "data_uris": data_uris,
        "missing_images": missing_images,
        "dropped_tags": dropped_tags(content_html),
        "char_count": len(re.sub(r"<[^>]+>", "", content_html)),
        "source": str(html_path.resolve()),
    }


def parse_article_for_column(md_path: Path) -> dict[str, Any]:
    """Parse markdown into title + HTML body with local image placeholders.

    Image markdown becomes ``<!--BILI_IMG:path|caption-->`` markers so the
    live path can upload and substitute CDN URLs. Dry-run keeps markers.
    """
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    title = ""
    h1_line_idx = -1
    for idx, line in enumerate(lines):
        if line.startswith("# "):
            title = BOLD_RE.sub(r"\1", INLINE_CODE_RE.sub(r"\1", line[2:].strip()))
            h1_line_idx = idx
            break
    if not title:
        title = md_path.stem

    while lines and not lines[-1].strip():
        lines.pop()
    hashtags: list[str] = []
    hashtag_lines: list[str] = []
    while lines and HASHTAG_LINE_RE.match(lines[-1].strip()):
        tag_line = lines.pop().strip()
        hashtag_lines.insert(0, tag_line)
        hashtags = tag_line.split() + hashtags

    image_paths: list[Path] = []
    missing_images: list[str] = []
    seen_images: set[Path] = set()
    blocks: list[str] = []

    i = 0
    n = len(lines)
    while i < n:
        if i == h1_line_idx:
            i += 1
            continue

        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("▲"):
            i += 1
            continue

        img_m = IMAGE_MD_RE.fullmatch(stripped)
        if img_m:
            ref = img_m.group(2).strip()
            caption = ""
            if i + 1 < n and lines[i + 1].strip().startswith("▲"):
                caption = lines[i + 1].strip().lstrip("▲").strip()
                i += 1
            if ref.startswith(("http://", "https://", "data:")):
                blocks.append(figure_html(ref, caption))
            else:
                resolved = (md_path.parent / ref).resolve()
                if resolved.is_file():
                    if resolved not in seen_images:
                        seen_images.add(resolved)
                        image_paths.append(resolved)
                    marker = (
                        f"<!--BILI_IMG:{resolved}|{caption.replace('--', '—')}-->"
                    )
                    blocks.append(marker)
                else:
                    missing_images.append(ref)
            i += 1
            continue

        hm = HEADING_RE.match(stripped)
        if hm:
            level = len(hm.group(1))
            heading_text = _inline_to_html(hm.group(2).strip())
            if heading_text:
                if level == 1:
                    blocks.append(f"<h1>{heading_text}</h1>")
                else:
                    blocks.append(_p(f"<strong>{heading_text}</strong>"))
            i += 1
            continue

        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q = lines[i].strip()
                q = re.sub(r"^>\s?", "", q)
                if q:
                    quote_lines.append(_inline_to_html(q))
                i += 1
            if quote_lines:
                blocks.append(f"<blockquote><p>{'<br/>'.join(quote_lines)}</p></blockquote>")
            continue

        if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+\.\s+", stripped):
            ordered = bool(re.match(r"^\d+\.\s+", stripped))
            items: list[str] = []
            while i < n:
                s = lines[i].strip()
                if ordered:
                    m = re.match(r"^\d+\.\s+(.*)$", s)
                else:
                    m = re.match(r"^[-*]\s+(.*)$", s)
                if not m:
                    break
                items.append(f"<li>{_inline_to_html(m.group(1))}</li>")
                i += 1
            tag = "ol" if ordered else "ul"
            blocks.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue

        # Paragraph: gather consecutive non-empty non-special lines
        para_bits: list[str] = []
        while i < n:
            s = lines[i].strip()
            if not s:
                break
            if (
                s.startswith("▲")
                or IMAGE_MD_RE.fullmatch(s)
                or HEADING_RE.match(s)
                or s.startswith(">")
                or re.match(r"^[-*]\s+", s)
                or re.match(r"^\d+\.\s+", s)
                or (i == h1_line_idx)
            ):
                break
            para_bits.append(_inline_to_html(s))
            i += 1
        if para_bits:
            blocks.append(_p("<br/>".join(para_bits)))

    if hashtag_lines:
        blocks.append(_p(html.escape(" ".join(hashtag_lines))))

    content_html = "".join(blocks)
    return {
        "title": title,
        "content_html": content_html,
        "hashtags": hashtags,
        "image_paths": image_paths,
        "missing_images": missing_images,
        "dropped_tags": dropped_tags(content_html),
        "char_count": len(re.sub(r"<[^>]+>", "", content_html)),
    }


def substitute_image_markers(
    content_html: str,
    url_by_path: dict[Path, str],
    url_by_data_index: dict[int, str] | None = None,
) -> str:
    marker_re = re.compile(r"<!--BILI_IMG:(.+?)\|((?:(?!-->).)*)-->")

    def repl_path(m: re.Match[str]) -> str:
        path = Path(m.group(1))
        caption = m.group(2)
        url = url_by_path.get(path)
        if not url:
            raise ValueError(f"missing uploaded url for {path}")
        return figure_html(url, caption)

    out = marker_re.sub(repl_path, content_html)

    def repl_data(m: re.Match[str]) -> str:
        idx = int(m.group(1))
        caption = m.group(2)
        if not url_by_data_index or idx not in url_by_data_index:
            raise ValueError(f"missing uploaded url for data image {idx}")
        return figure_html(url_by_data_index[idx], caption)

    return DATA_IMG_MARKER_RE.sub(repl_data, out)


async def _creative_post(path: str, credential, **data: Any) -> Any:
    from bilibili_api.utils.network import Api

    api = Api(
        url=f"{CREATIVE_BASE}/{path}",
        method="POST",
        verify=True,
        credential=credential,
    )
    return await api.update_data(**data).result


async def upload_article_cover(credential, cover_data_uri: str) -> str:
    if not cover_data_uri.startswith("data:image/"):
        raise ValueError("cover must be a data:image URI")
    data = await _creative_post(
        "article/upcover", credential, cover=cover_data_uri
    )
    url = str((data or {}).get("url") or (data or {}).get("image_url") or "")
    if not url:
        raise RuntimeError(f"image upload returned no url: {data!r}")
    return url.replace("http://", "https://")


async def upload_article_image(credential, path: Path) -> str:
    return await upload_article_cover(credential, data_uri_for_image(path))


async def save_article_draft(
    credential,
    *,
    title: str,
    content: str,
    category: int,
    banner_url: str | None = None,
) -> int:
    payload: dict[str, Any] = {
        "title": title,
        "content": content,
        "original": 1,
        "category": category,
    }
    if banner_url:
        payload["banner_url"] = banner_url
    data = await _creative_post("draft/addupdate", credential, **payload)
    aid = int((data or {}).get("aid") or 0)
    if not aid:
        raise RuntimeError(f"draft save missing aid: {data!r}")
    return aid


async def submit_article(
    credential,
    *,
    aid: int,
    title: str,
    content: str,
    category: int,
    banner_url: str | None = None,
    reprint: int = 0,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "aid": aid,
        "title": title,
        "content": content,
        "category": category,
        "reprint": reprint,
        "original": 1,
    }
    if banner_url:
        payload["banner_url"] = banner_url
    data = await _creative_post("article/submit", credential, **payload)
    return data if isinstance(data, dict) else {}


def cvid_from_submit_result(result: dict[str, Any], draft_aid: int) -> int:
    view_url = str(result.get("view_url") or "")
    m = ARTICLE_ID_RE.search(view_url)
    if m:
        real = m.group(1) or m.group(2)
        if real:
            return int(real)
    # Fallback: some responses return id directly
    for key in ("id", "aid", "cvid"):
        if result.get(key):
            return int(result[key])
    return draft_aid


async def publish_column(
    *,
    title: str,
    content_html: str,
    image_paths: list[Path],
    category: int,
    credential,
    data_uris: list[str] | None = None,
) -> dict[str, Any]:
    url_by_path: dict[Path, str] = {}
    url_by_data_index: dict[int, str] = {}
    image_urls: list[str] = []
    for path in image_paths:
        url = await upload_article_image(credential, path)
        url_by_path[path] = url
        image_urls.append(url)
    for idx, uri in enumerate(data_uris or []):
        url = await upload_article_cover(credential, uri)
        url_by_data_index[idx] = url
        image_urls.append(url)

    body = substitute_image_markers(
        content_html, url_by_path, url_by_data_index=url_by_data_index
    )
    banner = image_urls[0] if image_urls else None
    aid = await save_article_draft(
        credential,
        title=title,
        content=body,
        category=category,
        banner_url=banner,
    )
    submit_result = await submit_article(
        credential,
        aid=aid,
        title=title,
        content=body,
        category=category,
        banner_url=banner,
    )
    cvid = cvid_from_submit_result(submit_result, aid)
    return {
        "draft_aid": aid,
        "cvid": cvid,
        "url": f"https://www.bilibili.com/read/cv{cvid}",
        "image_urls": image_urls,
        "banner_url": banner,
        "content_html": body,
        "submit_result": submit_result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish article as Bilibili column.")
    parser.add_argument("--md", type=Path, default=None)
    parser.add_argument("--html", type=Path, default=None, help="Publish from HTML directly")
    parser.add_argument("--now", type=str, default=None)
    parser.add_argument("--account", default=DEFAULT_ACCOUNT)
    parser.add_argument("--category", type=int, default=DEFAULT_CATEGORY)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-check", action="store_true")
    args = parser.parse_args()

    if args.md and args.html:
        print("ERROR: use only one of --md or --html", file=sys.stderr)
        return 1

    slot_key: str | None = None
    source_path: Path
    if args.html is not None:
        source_path = args.html.expanduser().resolve()
        if not source_path.is_file():
            print(f"ERROR: html not found: {source_path}", file=sys.stderr)
            return 1
        try:
            parsed = parse_html_for_column(source_path)
        except Exception as exc:
            print(f"ERROR: html parse failed: {exc}", file=sys.stderr)
            return 1
    else:
        try:
            source_path, slot_key = resolve_article_slot(
                md=args.md,
                now=parse_now(args.now) if args.now else None,
            )
        except FileNotFoundError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not source_path.is_file():
            print(f"ERROR: markdown not found: {source_path}", file=sys.stderr)
            return 1
        parsed = parse_article_for_column(source_path)
        parsed.setdefault("data_uris", [])
        parsed["source"] = str(source_path)

    meta = {
        "account": args.account,
        "source": parsed.get("source", str(source_path)),
        "slot_key": slot_key,
        "title": parsed["title"],
        "category": args.category,
        "image_paths": [str(p) for p in parsed["image_paths"]],
        "data_image_count": len(parsed.get("data_uris") or []),
        "missing_images": parsed["missing_images"],
        "hashtags": parsed["hashtags"],
        "char_count": parsed["char_count"],
        "dropped_tags": parsed["dropped_tags"],
    }
    if args.dry_run:
        print("=== Parsed Bilibili Column Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("=== Content HTML (image markers not uploaded) ===")
        print(parsed["content_html"])
        return 0

    if parsed["missing_images"]:
        print(
            f"ERROR: missing local images: {', '.join(parsed['missing_images'])}",
            file=sys.stderr,
        )
        return 1
    if not parsed["content_html"].strip():
        print("ERROR: empty article body", file=sys.stderr)
        return 1
    if parsed["dropped_tags"]:
        print(
            f"ERROR: content has non-whitelisted tags: {parsed['dropped_tags']}",
            file=sys.stderr,
        )
        return 1

    cookie_path = SAU_DIR / "cookies" / f"bilibili_{args.account}.json"
    if not cookie_path.is_file():
        print(
            f"SKIPPED: Bilibili cookie not found: {cookie_path}\n"
            f"Run once in a local terminal to scan QR:\n"
            f"  {SAU_BIN} bilibili login --account {args.account}",
            file=sys.stderr,
        )
        return 2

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
        credential = credential_from_cookie_file(cookie_path)
        result = asyncio.run(
            publish_column(
                title=parsed["title"],
                content_html=parsed["content_html"],
                image_paths=parsed["image_paths"],
                data_uris=parsed.get("data_uris") or [],
                category=args.category,
                credential=credential,
            )
        )
    except Exception as exc:
        print(f"ERROR: Bilibili column publish failed: {exc}", file=sys.stderr)
        return 1

    cvid = result["cvid"]
    hhmm = _hhmm_from_slot_or_md(slot_key, source_path)
    day = receipt_day_from_slot_or_path(slot_key, source_path)
    receipt_path = bilibili_receipt_path(
        MEDIA_ROOT, day=day, kind="article", hhmm=hhmm
    )
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt = {
        "platform": "bilibili",
        "kind": "article",
        "status": "SUCCESS",
        "account": args.account,
        "slot_key": slot_key,
        "source": str(source_path),
        "title": parsed["title"],
        "category": args.category,
        "cvid": cvid,
        "url": result["url"],
        "image_urls": result["image_urls"],
        "banner_url": result.get("banner_url"),
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "uploader": "bilibili-creative-api",
    }
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"SUCCESS: cvid={cvid} url={result['url']} receipt={receipt_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
