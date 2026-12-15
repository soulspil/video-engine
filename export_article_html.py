#!/usr/bin/env python3
"""Export a finished publish-tech-article Markdown file into a self-contained HTML file.

All local `images/...` assets are embedded as base64 data URIs so opening the HTML in a browser
and copying (`Cmd+A -> Cmd+C` or the one-click copy button) preserves images when pasting into
rich-text editors (WeChat Official Account, Zhihu, Toutiao, etc.).
"""

from __future__ import annotations

import argparse
import base64
import html
import mimetypes
import re
import sys
from pathlib import Path

IMG_LINE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$")
AI_DISCLOSURE_RE = re.compile(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容")


def _detect_mime(path: Path, data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "image/png"


def _format_inline(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(
        r"`([^`]+)`",
        r'<code style="background:#f3f4f6;padding:2px 6px;border-radius:4px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:0.92em;color:#111827;">\1</code>',
        escaped,
    )
    escaped = re.sub(r"\*\*(.+?)\*\*", r'<strong style="font-weight:700;color:#111827;">\1</strong>', escaped)
    escaped = re.sub(r"(?<![0-9])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![0-9])", r"<em>\1</em>", escaped)
    return escaped


def _image_to_data_uri(img_path: Path) -> str:
    raw = img_path.read_bytes()
    mime = _detect_mime(img_path, raw)
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def markdown_to_rich_html(md_text: str, base_dir: Path) -> tuple[str, str, int, list[str]]:
    """Convert article Markdown into inline-styled HTML suitable for clipboard copy-paste."""
    lines = md_text.splitlines()
    title = ""
    body_parts: list[str] = []
    list_items: list[str] = []
    quote_lines: list[str] = []
    code_lines: list[str] = []
    in_code = False
    embedded_images = 0
    missing_images: list[str] = []

    def _flush_list() -> None:
        if list_items:
            body_parts.append(
                '<ul style="margin:14px 0 18px;padding-left:22px;color:#1f2937;line-height:1.8;">'
                + "".join(list_items)
                + "</ul>"
            )
            list_items.clear()

    def _flush_quote() -> None:
        if quote_lines:
            inner = "".join(
                f'<p style="margin:6px 0;font-size:15px;line-height:1.75;color:#1f2937;">{q}</p>'
                for q in quote_lines
            )
            body_parts.append(
                '<blockquote style="margin:18px 0;padding:12px 16px;background:#f3f6f9;border-left:4px solid #0369a1;border-radius:4px;">'
                + inner
                + "</blockquote>"
            )
            quote_lines.clear()

    def _flush_code() -> None:
        if code_lines:
            joined = html.escape("\n".join(code_lines))
            body_parts.append(
                '<pre style="margin:16px 0;padding:14px 16px;background:#0f172a;color:#f8fafc;border-radius:8px;overflow-x:auto;font-size:13px;line-height:1.6;">'
                f"<code>{joined}</code></pre>"
            )
            code_lines.clear()

    non_empty_indices = [idx for idx, ln in enumerate(lines) if ln.strip()]
    last_non_empty_idx = non_empty_indices[-1] if non_empty_indices else -1

    for idx, raw in enumerate(lines):
        s = raw.strip()

        if s.startswith(chr(96) * 3):
            _flush_list()
            _flush_quote()
            if in_code:
                _flush_code()
                in_code = False
            else:
                in_code = True
            continue

        if in_code:
            code_lines.append(raw)
            continue

        if not s:
            _flush_list()
            _flush_quote()
            continue

        if s.startswith("<!--") and s.endswith("-->"):
            continue

        if re.match(r"^(?:[-*_]\s*){3,}$", s):
            _flush_list()
            _flush_quote()
            body_parts.append('<hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0;" />')
            continue

        img_m = IMG_LINE_RE.match(s)
        if img_m:
            _flush_list()
            _flush_quote()
            alt = html.escape(img_m.group(1).strip())
            ref = img_m.group(2).strip()
            img_file = (base_dir / ref).resolve()
            if img_file.is_file():
                data_uri = _image_to_data_uri(img_file)
                embedded_images += 1
                body_parts.append(
                    '<p style="text-align:center;margin:22px 0 8px;">'
                    f'<img src="{data_uri}" alt="{alt}" style="max-width:100%;height:auto;border-radius:8px;display:block;margin:0 auto;" />'
                    "</p>"
                )
            else:
                missing_images.append(ref)
            continue

        if s.startswith("▲"):
            _flush_list()
            _flush_quote()
            body_parts.append(
                f'<p style="text-align:center;font-size:13px;color:#6b7280;margin:0 0 22px;line-height:1.5;">{_format_inline(s)}</p>'
            )
            continue

        if s.startswith("# ") and not s.startswith("##"):
            _flush_list()
            _flush_quote()
            h1_text = s[2:].strip()
            if not title:
                title = h1_text
            body_parts.append(
                f'<h1 style="font-size:24px;font-weight:800;line-height:1.35;color:#111827;margin:0 0 20px;">{_format_inline(h1_text)}</h1>'
            )
            continue

        hm = re.match(r"^(#{2,6})\s+(.+)$", s)
        if hm:
            _flush_list()
            _flush_quote()
            body_parts.append(
                f'<h2 style="font-size:19px;font-weight:700;line-height:1.4;color:#111827;margin:28px 0 12px;padding-left:10px;border-left:4px solid #0369a1;">{_format_inline(hm.group(2).strip())}</h2>'
            )
            continue

        if s.startswith(">"):
            _flush_list()
            q_body = re.sub(r"^>\s*", "", s)
            if q_body:
                quote_lines.append(_format_inline(q_body))
            continue

        _flush_quote()
        bullet_m = re.match(r"^[-*]\s+(.+)$", s)
        if bullet_m:
            list_items.append(
                f'<li style="margin:8px 0;font-size:16px;line-height:1.8;color:#1f2937;">{_format_inline(bullet_m.group(1).strip())}</li>'
            )
            continue

        _flush_list()
        if AI_DISCLOSURE_RE.match(s):
            body_parts.append(
                f'<p style="margin:26px 0 6px;font-size:12px;color:#9ca3af;line-height:1.6;">{html.escape(s)}</p>'
            )
        elif idx == last_non_empty_idx and all(tok.startswith("#") and len(tok) > 1 for tok in s.split()):
            body_parts.append(
                f'<p style="margin:18px 0 0;font-size:14px;color:#0369a1;line-height:1.7;">{html.escape(s)}</p>'
            )
        else:
            body_parts.append(
                f'<p style="margin:0 0 16px;font-size:16px;line-height:1.85;color:#1f2937;">{_format_inline(s)}</p>'
            )

    _flush_list()
    _flush_quote()
    if in_code:
        _flush_code()

    return title or "文章成稿", "\n".join(body_parts), embedded_images, missing_images


def build_html_document(title: str, article_inner_html: str) -> str:
    safe_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{safe_title}</title>
<style>
  body {{
    margin: 0;
    padding: 0;
    background: #f5f6f8;
    font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
    color: #1f2937;
    -webkit-user-select: none;
    user-select: none;
  }}
  .toolbar {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid #e5e7eb;
    padding: 12px 20px;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 14px;
    flex-wrap: wrap;
  }}
  .copy-btn {{
    appearance: none;
    border: none;
    background: #0369a1;
    color: #ffffff;
    font-size: 14px;
    font-weight: 600;
    padding: 9px 18px;
    border-radius: 8px;
    cursor: pointer;
  }}
  .copy-btn:hover {{
    background: #075985;
  }}
  .tip {{
    font-size: 13px;
    color: #4b5563;
  }}
  .page {{
    max-width: 740px;
    margin: 24px auto 48px;
    background: #ffffff;
    border-radius: 12px;
    box-shadow: 0 4px 20px rgba(15, 23, 42, 0.06);
    padding: 36px 40px;
  }}
  #article-content {{
    -webkit-user-select: text;
    user-select: text;
  }}
  @media (max-width: 640px) {{
    .page {{
      margin: 0;
      border-radius: 0;
      padding: 24px 18px;
    }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <button class="copy-btn" type="button" onclick="copyArticle()">一键复制全文（含内嵌图片）</button>
    <span id="copy-status" class="tip">也可在下方正文区直接按 Cmd+A → Cmd+C 复制，粘贴到公众号 / 知乎 / 头条编辑器</span>
  </div>
  <main class="page">
    <article id="article-content">
{article_inner_html}
    </article>
  </main>
<script>
async function copyArticle() {{
  const el = document.getElementById('article-content');
  const status = document.getElementById('copy-status');
  try {{
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    selection.removeAllRanges();
    selection.addRange(range);
    const ok = document.execCommand('copy');
    if (ok) {{
      status.textContent = '已复制富文本与全部内嵌图片，可直接 Cmd+V 粘贴到平台编辑器';
      status.style.color = '#047857';
      return;
    }}
  }} catch (e) {{}}

  try {{
    if (navigator.clipboard && window.ClipboardItem) {{
      const htmlBlob = new Blob([el.innerHTML], {{ type: 'text/html' }});
      const textBlob = new Blob([el.innerText], {{ type: 'text/plain' }});
      await navigator.clipboard.write([
        new ClipboardItem({{ 'text/html': htmlBlob, 'text/plain': textBlob }})
      ]);
      status.textContent = '已通过 Clipboard API 复制全文（含图片）';
      status.style.color = '#047857';
      return;
    }}
  }} catch (e) {{}}

  status.textContent = '自动复制受限，请点击正文后按 Cmd+A → Cmd+C 手动复制';
  status.style.color = '#b45309';
}}
</script>
</body>
</html>
"""


def export_html(md_path: Path, out_path: Path | None = None) -> tuple[Path, int, list[str]]:
    md_resolved = md_path.resolve()
    target = out_path.resolve() if out_path else md_resolved.with_suffix(".html")
    md_text = md_resolved.read_text(encoding="utf-8")
    title, inner_html, img_count, missing = markdown_to_rich_html(md_text, md_resolved.parent)
    doc = build_html_document(title, inner_html)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(doc, encoding="utf-8")
    return target, img_count, missing


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Markdown article to self-contained HTML with base64 images.")
    parser.add_argument("--md", required=True, type=Path, help="Input article Markdown path")
    parser.add_argument("--out", type=Path, help="Optional output HTML path (defaults to same path with .html)")
    args = parser.parse_args()

    if not args.md.exists():
        print(f"[ERROR] Markdown file not found: {args.md}", file=sys.stderr)
        return 1

    out, img_count, missing = export_html(args.md, args.out)
    print(f"Exported HTML: {out} (embedded_images={img_count}, missing={len(missing)})")
    if missing:
        print(f"[WARN] Missing images: {missing}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
