#!/usr/bin/env python3
"""Render a finished Markdown tech article into 3:4 (1242x1656) Xiaohongshu carousel PNG cards."""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import mimetypes
import re
import sys
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import sync_playwright

CARD_VIEWPORT_W = 621
CARD_VIEWPORT_H = 828
CARD_DPR = 2  # 621x828 @ 2x => 1242x1656 px (standard 3:4 Xiaohongshu high-res)
DEFAULT_MAX_CARDS = 12
FONT_STACK = "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif"
MONO_STACK = "'SF Mono', 'Menlo', 'Monaco', 'Consolas', monospace"

THEMES: dict[str, dict[str, str]] = {
    "warm": {
        "bg": "#FAF8F3",
        "bg_grid": "rgba(17, 24, 39, 0.035)",
        "card_bg": "#FFFFFF",
        "card_border": "rgba(17, 24, 39, 0.10)",
        "cover_bg": "#111827",
        "cover_text": "#F9FAFB",
        "cover_muted": "#CBD5E1",
        "text": "#111827",
        "muted": "#4B5563",
        "accent": "#E11D48",
        "accent_soft": "#FFE4E6",
        "brand": "#0284C7",
        "brand_soft": "#E0F2FE",
        "quote_bg": "#F8FAFC",
        "quote_border": "#0284C7",
        "code_bg": "#0F172A",
        "code_text": "#F1F5F9",
    },
    "dark": {
        "bg": "#0B1120",
        "bg_grid": "rgba(148, 163, 184, 0.06)",
        "card_bg": "#151F32",
        "card_border": "rgba(148, 163, 184, 0.18)",
        "cover_bg": "#0F172A",
        "cover_text": "#F8FAFC",
        "cover_muted": "#94A3B8",
        "text": "#F8FAFC",
        "muted": "#CBD5E1",
        "accent": "#FB7185",
        "accent_soft": "rgba(251, 113, 133, 0.16)",
        "brand": "#38BDF8",
        "brand_soft": "rgba(56, 189, 248, 0.14)",
        "quote_bg": "#1E293B",
        "quote_border": "#38BDF8",
        "code_bg": "#020617",
        "code_text": "#E2E8F0",
    },
}


def _strip_inline_plain(text: str) -> str:
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned.strip()


def _format_inline_html(text: str) -> str:
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    escaped = html.escape(cleaned)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


MAX_XHS_TAGS = 10
FIGURE_MAX_HEIGHT_PX = 420
_AI_TAG_FALLBACKS = ("AI工具", "效率工具", "科技科普", "办公效率", "人工智能应用")
_DIGIT_TAG_FALLBACKS = ("数码技巧", "实用技巧", "生活技巧", "科技科普", "办公效率")
_GENERIC_TAG_FALLBACKS = ("实用技巧", "干货分享", "效率提升", "避坑指南")


def _compact_tag_token(text: str) -> str:
    cleaned = _strip_inline_plain(text)
    cleaned = re.sub(r"[#＃]", "", cleaned)
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "", cleaned)
    return cleaned.strip()


def _tag_candidates_from_text(text: str) -> list[str]:
    raw = _strip_inline_plain(text)
    parts = re.split(r"[，。？?！!：:、/]+", raw)
    out: list[str] = []
    for part in parts:
        token = _compact_tag_token(part)
        if 2 <= len(token) <= 8:
            out.append(token)
    whole = _compact_tag_token(raw)
    if 2 <= len(whole) <= 8:
        out.append(whole)
    return out


def expand_xhs_tags(
    base_tags: list[str],
    title: str = "",
    headings: list[str] | None = None,
    limit: int = MAX_XHS_TAGS,
) -> list[str]:
    """Keep article tags first, then pad to Xiaohongshu's 10-tag cap with relevant extras."""
    seen: set[str] = set()
    tags: list[str] = []

    def _add(candidate: str) -> None:
        token = _compact_tag_token(candidate)
        if not token or token in seen or len(tags) >= limit:
            return
        seen.add(token)
        tags.append(token)

    for tag in base_tags:
        _add(tag)
    for heading in headings or []:
        for candidate in _tag_candidates_from_text(heading):
            _add(candidate)
    for candidate in _tag_candidates_from_text(title):
        _add(candidate)

    joined = "".join(tags) + title
    fallbacks = _AI_TAG_FALLBACKS if any(k in joined for k in ("AI", "提示词", "大模型", "效率")) else _DIGIT_TAG_FALLBACKS
    for candidate in (*fallbacks, *_GENERIC_TAG_FALLBACKS):
        _add(candidate)
    return tags


def _crop_uniform_border(img_path: Path, pad: int = 16, threshold: int = 18) -> bytes:
    """Crop large near-uniform margins so infographic content fills the card."""
    try:
        with Image.open(img_path) as src:
            image = src.convert("RGBA").copy()
    except Exception:
        return img_path.read_bytes()
    width, height = image.size
    pixels = image.load()
    corners = (
        pixels[0, 0],
        pixels[width - 1, 0],
        pixels[0, height - 1],
        pixels[width - 1, height - 1],
    )
    bg = tuple(sum(channel[i] for channel in corners) // 4 for i in range(4))

    def _is_fg(x: int, y: int) -> bool:
        px = pixels[x, y]
        return any(abs(px[i] - bg[i]) > threshold for i in range(3)) or px[3] < 250

    min_x, min_y, max_x, max_y = width, height, -1, -1
    step = 2 if width * height > 400_000 else 1
    for y in range(0, height, step):
        for x in range(0, width, step):
            if _is_fg(x, y):
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x < 0:
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()

    left = max(0, min_x - pad)
    top = max(0, min_y - pad)
    right = min(width, max_x + pad + 1)
    bottom = min(height, max_y + pad + 1)
    cropped_w = right - left
    cropped_h = bottom - top
    # Keep original if margins are already tight.
    if cropped_w >= width * 0.92 and cropped_h >= height * 0.92:
        return img_path.read_bytes()

    cropped = image.crop((left, top, right, bottom))
    buf = io.BytesIO()
    cropped.save(buf, format="PNG")
    return buf.getvalue()


def _image_to_data_uri(img_path: Path) -> str:
    raw = _crop_uniform_border(img_path)
    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else (mimetypes.guess_type(str(img_path))[0] or "image/png")
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def parse_markdown_blocks(md_path: Path) -> dict[str, Any]:
    """Parse article Markdown into title, lead hook, category badge, tags, and ordered HTML blocks."""
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    md_dir = md_path.parent

    title = ""
    h1_idx = -1
    for idx, line in enumerate(lines):
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            title = _strip_inline_plain(m.group(1))
            h1_idx = idx
            break
    if not title:
        title = md_path.stem

    tags: list[str] = []
    headings: list[str] = []
    tags_line_idx = -1
    for idx in range(len(lines) - 1, -1, -1):
        stripped = lines[idx].strip()
        if not stripped:
            continue
        if re.fullmatch(r"(?:#[^\s#]+(?:\s+|$))+", stripped):
            tags_line_idx = idx
            seen: set[str] = set()
            for tok in re.findall(r"#([^\s#]+)", stripped):
                if tok not in seen:
                    seen.add(tok)
                    tags.append(tok)
        break

    blocks: list[dict[str, Any]] = []
    para_buf: list[str] = []
    list_buf: list[str] = []
    quote_buf: list[str] = []
    code_buf: list[str] = []
    in_code_fence = False
    first_para = ""
    first_image_uri = ""
    img_re = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")

    def _flush_para() -> None:
        nonlocal first_para
        if para_buf:
            joined = " ".join(para_buf).strip()
            if not first_para and len(joined) >= 10:
                first_para = _strip_inline_plain(joined)
            blocks.append({"kind": "para", "html": f'<p class="blk-para">{_format_inline_html(joined)}</p>'})
            para_buf.clear()

    def _flush_list() -> None:
        if list_buf:
            items_html = "".join(f"<li>{_format_inline_html(item)}</li>" for item in list_buf)
            blocks.append({"kind": "list", "html": f'<ul class="blk-list">{items_html}</ul>'})
            list_buf.clear()

    def _flush_quote() -> None:
        if quote_buf:
            inner = "".join(f"<p>{_format_inline_html(q)}</p>" for q in quote_buf)
            blocks.append({"kind": "quote", "html": f'<blockquote class="blk-quote">{inner}</blockquote>'})
            quote_buf.clear()

    def _flush_code() -> None:
        if code_buf:
            code_txt = html.escape("\n".join(code_buf))
            blocks.append({"kind": "code", "html": f'<pre class="blk-code"><code>{code_txt}</code></pre>'})
            code_buf.clear()

    for idx, raw_line in enumerate(lines):
        if idx == h1_idx or idx == tags_line_idx:
            continue
        s = raw_line.strip()

        if s.startswith("```"):
            _flush_para()
            _flush_list()
            _flush_quote()
            if in_code_fence:
                _flush_code()
                in_code_fence = False
            else:
                in_code_fence = True
            continue

        if in_code_fence:
            code_buf.append(raw_line.rstrip())
            continue

        if not s or (s.startswith("<!--") and s.endswith("-->")) or re.match(r"^(?:[-*_]\s*){3,}$", s):
            _flush_para()
            _flush_list()
            _flush_quote()
            continue

        img_m = img_re.match(s)
        if img_m:
            _flush_para()
            _flush_list()
            _flush_quote()
            ref = img_m.group(2).strip()
            if not ref.startswith(("http://", "https://", "data:")):
                resolved = (md_dir / ref).resolve()
                if resolved.is_file():
                    uri = _image_to_data_uri(resolved)
                    if not first_image_uri:
                        first_image_uri = uri
                    # Check next non-empty line for ▲ caption
                    caption = ""
                    nxt = idx + 1
                    while nxt < len(lines) and not lines[nxt].strip():
                        nxt += 1
                    if nxt < len(lines) and lines[nxt].strip().startswith("▲"):
                        caption = _strip_inline_plain(lines[nxt].strip().lstrip("▲").strip())
                    cap_html = f'<div class="blk-caption">▲ {html.escape(caption)}</div>' if caption else ""
                    blocks.append(
                        {
                            "kind": "image",
                            "html": f'<figure class="blk-figure"><img src="{uri}" alt="{html.escape(img_m.group(1))}" />{cap_html}</figure>',
                        }
                    )
            continue

        if s.startswith("▲"):
            # Handled directly when paired under an image
            continue

        hm = re.match(r"^(#{2,4})\s+(.+)$", s)
        if hm:
            _flush_para()
            _flush_list()
            _flush_quote()
            heading_txt = _strip_inline_plain(hm.group(2))
            headings.append(heading_txt)
            blocks.append({"kind": "heading", "html": f'<h2 class="blk-h2">{html.escape(heading_txt)}</h2>'})
            continue

        if s.startswith(">"):
            _flush_para()
            _flush_list()
            q_body = re.sub(r"^>\s*", "", s)
            if q_body:
                quote_buf.append(q_body)
            continue

        _flush_quote()
        lm = re.match(r"^[-*]\s+(.+)$", s)
        if lm:
            _flush_para()
            list_buf.append(lm.group(1).strip())
            continue

        _flush_list()
        para_buf.append(s)

    _flush_para()
    _flush_list()
    _flush_quote()
    _flush_code()

    tags = expand_xhs_tags(tags, title=title, headings=headings)
    badge = "AI 实用派" if any(k in "".join(tags) + title for k in ("AI", "提示词", "大模型", "效率")) else "数码避坑 · 冷知识"
    if tags:
        badge = tags[0]

    return {
        "title": title,
        "subtitle": first_para[:64] + ("…" if len(first_para) > 64 else ""),
        "badge": badge,
        "tags": tags,
        "hero_image_uri": first_image_uri,
        "blocks": blocks,
    }


def _build_layout_html(parsed: dict[str, Any], theme: str, max_cards: int) -> str:
    c = THEMES[theme]
    cover_hero = (
        f'<div class="cover-hero"><img src="{parsed["hero_image_uri"]}" alt="cover" /></div>'
        if parsed["hero_image_uri"]
        else '<div class="cover-spacer"></div>'
    )
    subtitle_html = f'<p class="cover-sub">{html.escape(parsed["subtitle"])}</p>' if parsed["subtitle"] else ""
    blocks_json = json.dumps(parsed["blocks"], ensure_ascii=False)
    tags_preview = " ".join(f"#{t}" for t in parsed["tags"][:MAX_XHS_TAGS])

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  html, body {{
    width: {CARD_VIEWPORT_W}px;
    background: transparent;
    font-family: {FONT_STACK};
    color: {c["text"]};
    -webkit-font-smoothing: antialiased;
  }}
  .card {{
    width: {CARD_VIEWPORT_W}px;
    height: {CARD_VIEWPORT_H}px;
    padding: 34px 32px 26px;
    background-color: {c["bg"]};
    background-image:
      linear-gradient({c["bg_grid"]} 1px, transparent 1px),
      linear-gradient(90deg, {c["bg_grid"]} 1px, transparent 1px);
    background-size: 24px 24px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    overflow: hidden;
    position: relative;
  }}
  .cover-card {{
    background: {c["cover_bg"]};
    background-image: radial-gradient(circle at 85% 15%, rgba(56, 189, 248, 0.22), transparent 48%),
                      radial-gradient(circle at 12% 88%, rgba(225, 29, 72, 0.20), transparent 45%);
    color: {c["cover_text"]};
    padding: 42px 36px 30px;
  }}
  .cover-badge {{
    align-self: flex-start;
    background: {c["accent"]};
    color: #FFFFFF;
    font-size: 16px;
    font-weight: 800;
    padding: 6px 16px;
    border-radius: 999px;
    letter-spacing: 0.03em;
  }}
  .cover-main {{
    display: flex;
    flex-direction: column;
    gap: 18px;
    margin-top: 22px;
  }}
  .cover-title {{
    font-size: 40px;
    font-weight: 900;
    line-height: 1.24;
    letter-spacing: -0.01em;
    color: {c["cover_text"]};
    word-break: break-word;
  }}
  .cover-sub {{
    font-size: 20px;
    line-height: 1.5;
    color: {c["cover_muted"]};
    font-weight: 500;
  }}
  .cover-hero {{
    margin-top: 18px;
    border-radius: 18px;
    overflow: hidden;
    border: 2px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.04);
    height: 270px;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .cover-hero img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .cover-spacer {{
    flex: 1;
  }}
  .card-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 12px;
    border-bottom: 2px solid {c["card_border"]};
    margin-bottom: 14px;
    flex-shrink: 0;
  }}
  .header-title {{
    font-size: 15px;
    font-weight: 700;
    color: {c["muted"]};
    max-width: 430px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .header-tag {{
    font-size: 13px;
    font-weight: 800;
    color: {c["brand"]};
    background: {c["brand_soft"]};
    padding: 3px 10px;
    border-radius: 999px;
  }}
  .card-body {{
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 12px;
    overflow: hidden;
  }}
  .blk-h2 {{
    font-size: 23px;
    font-weight: 800;
    line-height: 1.32;
    color: {c["text"]};
    border-left: 5px solid {c["accent"]};
    padding-left: 12px;
    margin-top: 4px;
  }}
  .blk-para {{
    font-size: 18.5px;
    line-height: 1.56;
    color: {c["text"]};
    word-break: break-word;
  }}
  .blk-para strong, .blk-list strong, .blk-quote strong {{
    color: {c["accent"]};
    font-weight: 800;
  }}
  .blk-para code, .blk-list code, .blk-quote code {{
    font-family: {MONO_STACK};
    font-size: 15.5px;
    background: {c["brand_soft"]};
    color: {c["brand"]};
    padding: 2px 6px;
    border-radius: 6px;
  }}
  .blk-list {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 9px;
    background: {c["card_bg"]};
    border: 1.5px solid {c["card_border"]};
    border-radius: 14px;
    padding: 14px 16px;
  }}
  .blk-list li {{
    font-size: 17px;
    line-height: 1.48;
    padding-left: 16px;
    position: relative;
    color: {c["text"]};
  }}
  .blk-list li::before {{
    content: "•";
    position: absolute;
    left: 0;
    color: {c["brand"]};
    font-weight: 900;
  }}
  .blk-quote {{
    background: {c["quote_bg"]};
    border: 1.5px solid {c["card_border"]};
    border-left: 5px solid {c["quote_border"]};
    border-radius: 12px;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .blk-quote p {{
    font-size: 17px;
    line-height: 1.5;
    color: {c["text"]};
    font-weight: 500;
  }}
  .blk-code {{
    background: {c["code_bg"]};
    color: {c["code_text"]};
    font-family: {MONO_STACK};
    font-size: 14.5px;
    line-height: 1.5;
    padding: 14px 16px;
    border-radius: 12px;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  .blk-figure {{
    background: {c["card_bg"]};
    border: 1.5px solid {c["card_border"]};
    border-radius: 14px;
    padding: 8px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .blk-figure img {{
    width: 100%;
    max-height: {FIGURE_MAX_HEIGHT_PX}px;
    object-fit: contain;
    border-radius: 10px;
    display: block;
    background: {c["bg"]};
  }}
  .blk-caption {{
    font-size: 14px;
    color: {c["muted"]};
    text-align: center;
    font-weight: 600;
    padding-bottom: 2px;
  }}
  .card-footer {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-top: 12px;
    margin-top: 10px;
    border-top: 1.5px solid {c["card_border"]};
    font-size: 13px;
    font-weight: 700;
    color: {c["muted"]};
    flex-shrink: 0;
    gap: 10px;
  }}
  .card-footer span:first-child {{
    flex: 1;
    min-width: 0;
    white-space: normal;
    line-height: 1.35;
    padding-right: 8px;
  }}
  .card-footer span:last-child {{
    flex-shrink: 0;
    white-space: nowrap;
  }}
  .cover-card .card-footer {{
    border-top: 1.5px solid rgba(255, 255, 255, 0.14);
    color: {c["cover_muted"]};
  }}
  #measure-box {{
    position: absolute;
    left: -9999px;
    top: 0;
    width: {CARD_VIEWPORT_W - 64}px;
    display: flex;
    flex-direction: column;
    gap: 12px;
    visibility: hidden;
  }}
</style>
</head>
<body>
  <div id="measure-box"></div>
  <div id="cards-root"></div>
<script>
window.__xhs_layout_done = false;
(async function() {{
  const blocks = {blocks_json};
  const maxContentH = 600; // Leave room for a wrapping tag footer on the last card
  const maxContentCards = Math.max(1, {max_cards} - 1);
  const measureBox = document.getElementById("measure-box");
  const root = document.getElementById("cards-root");

  // Append all blocks into measureBox first and await all image decodes before measuring
  const nodes = blocks.map((b) => {{
    const wrap = document.createElement("div");
    wrap.innerHTML = b.html;
    const el = wrap.firstElementChild;
    measureBox.appendChild(el);
    return {{ kind: b.kind, html: b.html, el }};
  }});

  const imgs = Array.from(document.querySelectorAll("img"));
  await Promise.all(imgs.map((img) => (
    img.complete
      ? Promise.resolve()
      : new Promise((resolve) => {{ img.onload = resolve; img.onerror = resolve; }})
  )));

  const measured = nodes.map((n) => ({{
    kind: n.kind,
    html: n.html,
    height: Math.ceil(n.el.getBoundingClientRect().height),
  }}));

  const pages = [];
  let cur = [];
  let curH = 0;

  for (let i = 0; i < measured.length; i++) {{
    const item = measured[i];
    const gap = cur.length > 0 ? 12 : 0;
    // Keep heading glued to its following block so a heading never strands at the bottom
    const nextItem = measured[i + 1];
    const extraForHeading = (item.kind === "heading" && nextItem) ? (12 + nextItem.height) : 0;

    if (cur.length > 0 && (curH + gap + item.height + extraForHeading > maxContentH)) {{
      if (pages.length + 1 >= maxContentCards) {{
        if (curH + gap + item.height <= maxContentH) {{
          cur.push(item.html);
          curH += gap + item.height;
        }}
        continue;
      }}
      pages.push(cur);
      cur = [item.html];
      curH = item.height;
    }} else {{
      cur.push(item.html);
      curH += gap + item.height;
    }}
  }}
  if (cur.length > 0 && pages.length < maxContentCards) {{
    pages.push(cur);
  }}

  const totalCards = 1 + pages.length;

  // Build Cover Card (01)
  const coverEl = document.createElement("section");
  coverEl.className = "card cover-card";
  coverEl.innerHTML = `
    <div>
      <div class="cover-badge">{html.escape(parsed["badge"])}</div>
      <div class="cover-main">
        <h1 class="cover-title">{html.escape(parsed["title"])}</h1>
        {subtitle_html}
      </div>
    </div>
    {cover_hero}
    <div class="card-footer">
      <span>向左滑看完整拆解 ➔</span>
      <span>01 / ${{String(totalCards).padStart(2, "0")}}</span>
    </div>
  `;
  root.appendChild(coverEl);

  // Build Content Cards (02..N)
  pages.forEach((htmlList, idx) => {{
    const pageNo = String(idx + 2).padStart(2, "0");
    const totalStr = String(totalCards).padStart(2, "0");
    const cardEl = document.createElement("section");
    cardEl.className = "card";
    const footerLeft = (idx === pages.length - 1 && "{html.escape(tags_preview)}")
      ? "{html.escape(tags_preview)}"
      : "实用干货 · 建议收藏";
    cardEl.innerHTML = `
      <div class="card-header">
        <div class="header-title">{html.escape(parsed["title"])}</div>
        <div class="header-tag">{html.escape(parsed["badge"])}</div>
      </div>
      <div class="card-body">${{htmlList.join("")}}</div>
      <div class="card-footer">
        <span>${{footerLeft}}</span>
        <span>${{pageNo}} / ${{totalStr}}</span>
      </div>
    `;
    root.appendChild(cardEl);
  }});
  window.__xhs_card_count = totalCards;
  window.__xhs_layout_done = true;
}})();
</script>
</body>
</html>"""


def render_article_to_xhs_cards(
    md_path: Path,
    out_dir: Path | None = None,
    theme: str = "warm",
    max_cards: int = DEFAULT_MAX_CARDS,
) -> dict[str, Any]:
    """Render article Markdown into 3:4 PNG cards and return metadata + ordered card Paths."""
    if theme not in THEMES:
        raise ValueError(f"Unsupported theme '{theme}'. Must be one of: {', '.join(THEMES)}")

    md_path = md_path.expanduser().resolve()
    if out_dir is None:
        stem_suffix = md_path.stem.split("-")[-1] if "-" in md_path.stem else md_path.stem
        out_dir = md_path.parent / f"xhs-cards-{stem_suffix}"
    else:
        out_dir = out_dir.expanduser().resolve()

    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale PNGs in target dir so card count stays exact
    for old_png in out_dir.glob("*.png"):
        old_png.unlink(missing_ok=True)

    parsed = parse_markdown_blocks(md_path)
    layout_html = _build_layout_html(parsed, theme=theme, max_cards=max_cards)

    card_paths: list[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": CARD_VIEWPORT_W, "height": CARD_VIEWPORT_H},
                device_scale_factor=CARD_DPR,
            )
            page.set_content(layout_html, wait_until="load")
            page.wait_for_function("() => window.__xhs_layout_done === true", timeout=15000)
            page.evaluate(
                """async () => {
                    const imgs = Array.from(document.querySelectorAll('img'));
                    await Promise.all(imgs.map(img => img.complete ? Promise.resolve() : new Promise(r => { img.onload = r; img.onerror = r; })));
                }"""
            )
            cards = page.locator("#cards-root .card")
            count = cards.count()
            for idx in range(count):
                name = "01-cover.png" if idx == 0 else f"{idx + 1:02d}-card.png"
                out_file = out_dir / name
                cards.nth(idx).screenshot(path=str(out_file), type="png")
                card_paths.append(out_file)
        finally:
            browser.close()

    return {
        "md": str(md_path),
        "theme": theme,
        "out_dir": str(out_dir),
        "card_count": len(card_paths),
        "cards": [str(p) for p in card_paths],
        "dimensions": f"{CARD_VIEWPORT_W * CARD_DPR}x{CARD_VIEWPORT_H * CARD_DPR}",
    }


def extract_storyboard_cover_meta(storyboard_path: Path) -> dict[str, Any]:
    """Extract high-CTR 3:4 video cover metadata from storyboard-{HHMM}.json."""
    sb_path = storyboard_path.expanduser().resolve()
    data = json.loads(sb_path.read_text(encoding="utf-8"))
    title = str(data.get("title") or data.get("episodeId") or sb_path.stem).strip()
    scenes = data.get("scenes") if isinstance(data.get("scenes"), list) else []
    vc = data.get("videoConfig") if isinstance(data.get("videoConfig"), dict) else {}
    chapters = data.get("chapters") or vc.get("chapters") or []

    badge = "硬核科技拆解"
    if isinstance(chapters, list) and chapters and isinstance(chapters[0], dict) and chapters[0].get("label"):
        badge = str(chapters[0]["label"]).strip()

    subtitle = ""
    bg_image: Path | None = None
    if scenes and isinstance(scenes[0], dict):
        s0 = scenes[0]
        on_screen = s0.get("onScreenText")
        if isinstance(on_screen, list) and on_screen:
            subtitle = " · ".join(str(x).strip() for x in on_screen[:2] if str(x).strip())
        if not subtitle and s0.get("narration"):
            raw_n = re.sub(r"\{([^|{}]+)\|[^{}]+\}", r"\1", str(s0["narration"])).strip()
            subtitle = raw_n[:34] + ("…" if len(raw_n) > 34 else "")
        for key in ("mediaPath", "bgImage", "imagePath"):
            cand = str(s0.get(key) or "").strip()
            if cand:
                p = Path(cand)
                if not p.is_absolute():
                    p = (sb_path.parent / p).resolve()
                if p.is_file():
                    bg_image = p
                    break

    return {
        "title": title,
        "subtitle": subtitle,
        "badge": badge,
        "bg_image": bg_image,
        "default_out": sb_path.parent / "video-cover-3x4.png",
    }


def render_video_cover_card(
    title: str,
    subtitle: str,
    badge: str,
    out_path: Path,
    theme: str = "dark",
    bg_image: Path | None = None,
) -> dict[str, Any]:
    """Render a standalone 3:4 (1242x1656) high-CTR vertical video cover PNG."""
    if theme not in THEMES:
        raise ValueError(f"Unsupported theme '{theme}'. Must be one of: {', '.join(THEMES)}")
    c = THEMES[theme]
    out_file = out_path.expanduser().resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    hero_html = ""
    if bg_image is not None and bg_image.expanduser().is_file():
        uri = _image_to_data_uri(bg_image.expanduser().resolve())
        hero_html = f'<div class="vc-hero"><img src="{uri}" alt="cover" /></div>'
    else:
        hero_html = '<div class="vc-accent-bar"></div>'

    sub_html = f'<p class="vc-sub">{html.escape(subtitle)}</p>' if subtitle.strip() else ""
    cover_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {CARD_VIEWPORT_W}px;
    height: {CARD_VIEWPORT_H}px;
    background: {c["cover_bg"]};
    font-family: {FONT_STACK};
    color: {c["cover_text"]};
    -webkit-font-smoothing: antialiased;
  }}
  .vc-card {{
    width: {CARD_VIEWPORT_W}px;
    height: {CARD_VIEWPORT_H}px;
    padding: 46px 38px 34px;
    background: {c["cover_bg"]};
    background-image:
      radial-gradient(circle at 86% 12%, rgba(56, 189, 248, 0.28), transparent 46%),
      radial-gradient(circle at 14% 86%, rgba(244, 63, 94, 0.26), transparent 44%),
      linear-gradient(rgba(255, 255, 255, 0.03) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.03) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 28px 28px, 28px 28px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    overflow: hidden;
  }}
  .vc-badge {{
    display: inline-block;
    background: {c["accent"]};
    color: #FFFFFF;
    font-size: 18px;
    font-weight: 900;
    padding: 8px 20px;
    border-radius: 999px;
    letter-spacing: 0.04em;
    box-shadow: 0 8px 24px rgba(225, 29, 72, 0.35);
  }}
  .vc-title {{
    margin-top: 24px;
    font-size: 48px;
    font-weight: 900;
    line-height: 1.18;
    letter-spacing: -0.02em;
    color: #FFFFFF;
    text-shadow: 0 4px 20px rgba(0, 0, 0, 0.45);
    word-break: break-word;
  }}
  .vc-sub {{
    margin-top: 18px;
    font-size: 22px;
    line-height: 1.45;
    color: #FACC15;
    font-weight: 700;
  }}
  .vc-hero {{
    margin-top: 22px;
    border-radius: 20px;
    overflow: hidden;
    border: 2px solid rgba(255, 255, 255, 0.18);
    height: 310px;
    background: rgba(15, 23, 42, 0.6);
  }}
  .vc-hero img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .vc-accent-bar {{
    height: 6px;
    width: 140px;
    border-radius: 999px;
    background: linear-gradient(90deg, {c["brand"]}, {c["accent"]});
    margin-top: 24px;
  }}
  .vc-footer {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-top: 16px;
    border-top: 1.5px solid rgba(255, 255, 255, 0.16);
    font-size: 16px;
    font-weight: 700;
    color: {c["cover_muted"]};
  }}
</style>
</head>
<body>
  <section class="vc-card">
    <div>
      <div class="vc-badge">{html.escape(badge)}</div>
      <h1 class="vc-title">{html.escape(title)}</h1>
      {sub_html}
    </div>
    {hero_html}
    <div class="vc-footer">
      <span>45 秒硬核拆解 · 看完直接用</span>
      <span>▶ 点击观看</span>
    </div>
  </section>
</body>
</html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": CARD_VIEWPORT_W, "height": CARD_VIEWPORT_H},
                device_scale_factor=CARD_DPR,
            )
            page.set_content(cover_html, wait_until="load")
            page.locator(".vc-card").screenshot(path=str(out_file), type="png")
        finally:
            browser.close()

    return {
        "mode": "video_cover",
        "theme": theme,
        "title": title,
        "subtitle": subtitle,
        "badge": badge,
        "out_path": str(out_file),
        "dimensions": f"{CARD_VIEWPORT_W * CARD_DPR}x{CARD_VIEWPORT_H * CARD_DPR}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render a Markdown article into 3:4 XHS carousel PNGs, or render a standalone 3:4 high-CTR video cover."
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md")
    parser.add_argument("--storyboard", type=Path, default=None, help="Path to storyboard-{HHMM}.json for 3:4 video cover")
    parser.add_argument("--video-cover", action="store_true", help="Render standalone 3:4 (1242x1656) video cover PNG")
    parser.add_argument("--title", type=str, default=None, help="Video cover headline override")
    parser.add_argument("--subtitle", type=str, default=None, help="Video cover subtitle override")
    parser.add_argument("--badge", type=str, default=None, help="Video cover top badge override")
    parser.add_argument("--bg-image", type=Path, default=None, help="Optional hero image for video cover")
    parser.add_argument("--out", type=Path, default=None, help="Output PNG path for --video-cover / --storyboard")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for XHS carousel PNG cards")
    parser.add_argument("--theme", choices=tuple(THEMES.keys()), default=None, help="Visual theme (warm or dark)")
    parser.add_argument("--max-cards", type=int, default=DEFAULT_MAX_CARDS, help="Max cards to render (default: 12)")
    args = parser.parse_args()

    if args.video_cover or args.storyboard is not None:
        meta: dict[str, Any] = {
            "title": "",
            "subtitle": "",
            "badge": "硬核科技拆解",
            "bg_image": None,
            "default_out": Path("video-cover-3x4.png"),
        }
        if args.storyboard is not None:
            if not args.storyboard.expanduser().is_file():
                print(f"ERROR: Storyboard file not found: {args.storyboard}", file=sys.stderr)
                return 1
            meta = extract_storyboard_cover_meta(args.storyboard)

        title = (args.title or meta["title"] or "").strip()
        if not title:
            print("ERROR: --title or --storyboard with a title is required for video cover.", file=sys.stderr)
            return 1
        subtitle = args.subtitle if args.subtitle is not None else meta["subtitle"]
        badge = args.badge or meta["badge"]
        bg_image = args.bg_image if args.bg_image is not None else meta["bg_image"]
        out_path = args.out or meta["default_out"]
        res = render_video_cover_card(
            title=title,
            subtitle=subtitle,
            badge=badge,
            out_path=out_path,
            theme=args.theme or "dark",
            bg_image=bg_image,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.md is None:
        parser.error("Provide --md for XHS carousel cards, or --storyboard / --video-cover for a 3:4 video cover.")

    if not args.md.expanduser().is_file():
        print(f"ERROR: Markdown file not found: {args.md}", file=sys.stderr)
        return 1

    res = render_article_to_xhs_cards(
        md_path=args.md,
        out_dir=args.out_dir,
        theme=args.theme or "warm",
        max_cards=args.max_cards,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
