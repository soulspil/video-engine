#!/usr/bin/env python3
"""Unified Phase 5 runner: optional draft promotion, lint, HTML export, and parallel 5-platform publishing."""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
from dataclasses import dataclass, field
from html.parser import HTMLParser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
PYTHON_BIN = sys.executable

PLATFORM_SPECS = [
    ("toutiao", ENGINE_DIR / "publish_toutiao.py", "toutiao-synced-{stem}.json"),
    ("youtube", ENGINE_DIR / "publish_youtube_post.py", "youtube-post-{stem}.json"),
    ("douyin", ENGINE_DIR / "publish_douyin_note.py", "douyin-{stem}.json"),
    ("baijiahao", ENGINE_DIR / "publish_baijiahao_article.py", "baijiahao-{stem}.json"),
    ("weixin", ENGINE_DIR / "publish_weixin_article.py", "weixin-{stem}.json"),
]

AI_DISCLOSURE_LINE = "注：本文含 AI 生成内容，仅供参考。"
AI_DISCLOSURE_RE = re.compile(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容")


def ensure_ai_disclosure(md_path: Path, disclosure_line: str = AI_DISCLOSURE_LINE) -> bool:
    """Insert a subtle AI disclosure line right before trailing #hashtags if missing."""
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    non_empty = [idx for idx, ln in enumerate(lines) if ln.strip()]
    if not non_empty:
        return False

    tail_indices = non_empty[-6:]
    if any(AI_DISCLOSURE_RE.match(lines[idx].strip()) for idx in tail_indices):
        return False

    last_idx = non_empty[-1]
    last_tokens = lines[last_idx].strip().split()
    has_trailing_tags = bool(last_tokens) and all(t.startswith("#") and len(t) > 1 for t in last_tokens)

    if has_trailing_tags:
        before = lines[:last_idx]
        while before and not before[-1].strip():
            before.pop()
        updated = before + ["", disclosure_line, "", lines[last_idx]]
    else:
        trimmed = lines[: last_idx + 1]
        updated = trimmed + ["", disclosure_line]

    md_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    return True


def _run_step(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _extract_last_json(text: str) -> dict[str, Any] | None:
    for line in reversed(text.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                val = json.loads(s)
                if isinstance(val, dict):
                    return val
            except Exception:
                continue
    # Fallback: parse trailing pretty-printed JSON object (e.g. from publish_youtube_post.py)
    decoder = json.JSONDecoder()
    last_obj: dict[str, Any] | None = None
    idx = text.find("{")
    while idx != -1:
        try:
            obj, end = decoder.raw_decode(text, idx)
            if isinstance(obj, dict):
                last_obj = obj
            idx = text.find("{", end)
        except Exception:
            idx = text.find("{", idx + 1)
    return last_obj


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _resolve_html_image(
    src: str,
    html_dir: Path,
    out_dir: Path,
    data_idx: int,
    extract_data_images: bool,
    created_files: list[Path] | None = None,
) -> tuple[str, int]:
    """Resolve an HTML img src (relative file or data: URI) to a path relative to out_dir."""
    if src.startswith("data:image/"):
        m = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", src, flags=re.DOTALL)
        if not m:
            return src, data_idx
        ext = m.group(1).lower().split("+")[0]
        if ext == "jpeg":
            ext = "jpg"
        data_idx += 1
        img_name = f"html_img_{data_idx}.{ext}"
        img_path = out_dir / img_name
        if extract_data_images:
            existed = img_path.exists()
            raw_bytes = base64.b64decode(re.sub(r"\s+", "", m.group(2)))
            img_path.write_bytes(raw_bytes)
            if not existed and created_files is not None:
                created_files.append(img_path)
        return img_name, data_idx

    if src.startswith(("http://", "https://")):
        return src, data_idx

    resolved = (html_dir / src).resolve()
    try:
        return os.path.relpath(resolved, out_dir), data_idx
    except ValueError:
        return str(resolved), data_idx


_VOID_HTML_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})


@dataclass
class _DomNode:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_DomNode | str] = field(default_factory=list)

    @property
    def classes(self) -> set[str]:
        raw = self.attrs.get("class", "")
        return {tok.lower() for tok in raw.split() if tok}

    def get_text(self, sep: str = "", strip: bool = False) -> str:
        parts: list[str] = []
        for ch in self.children:
            if isinstance(ch, str):
                parts.append(ch)
            else:
                t = ch.get_text(sep=sep, strip=False)
                if t:
                    parts.append(t)
        joined = sep.join(parts) if sep else "".join(parts)
        return joined.strip() if strip else joined

    def find_first(self, tag: str) -> _DomNode | None:
        target = tag.lower()
        for ch in self.children:
            if isinstance(ch, _DomNode):
                if ch.tag == target:
                    return ch
                found = ch.find_first(target)
                if found is not None:
                    return found
        return None

    def find_all(self, tag: str, recursive: bool = True) -> list[_DomNode]:
        target = tag.lower()
        out: list[_DomNode] = []
        for ch in self.children:
            if isinstance(ch, _DomNode):
                if ch.tag == target:
                    out.append(ch)
                if recursive:
                    out.extend(ch.find_all(target, recursive=True))
        return out

    def find_by_class(self, cls_name: str) -> list[_DomNode]:
        target = cls_name.lower()
        out: list[_DomNode] = []
        for ch in self.children:
            if isinstance(ch, _DomNode):
                if target in ch.classes:
                    out.append(ch)
                out.extend(ch.find_by_class(target))
        return out


class _DomBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _DomNode("#document")
        self._stack: list[_DomNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        node = _DomNode(t, attr_map)
        self._stack[-1].children.append(node)
        if t not in _VOID_HTML_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        self._stack[-1].children.append(_DomNode(t, attr_map))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(data)


def convert_html_to_markdown(
    html_path: Path,
    out_md: Path,
    tags: list[str] | None = None,
    extract_data_images: bool = True,
    created_files: list[Path] | None = None,
) -> Path:
    """Convert a local HTML article (including relative or data: URI images) to Markdown."""
    raw = html_path.read_text(encoding="utf-8", errors="replace")
    parser = _DomBuilder()
    parser.feed(raw)
    parser.close()
    doc = parser.root

    root = doc.find_first("article") or doc.find_first("main") or doc.find_first("body") or doc
    h1 = root.find_first("h1") or doc.find_first("h1")
    title_el = doc.find_first("title")
    if h1 and h1.get_text(" ", strip=True):
        title = _collapse_ws(h1.get_text(" ", strip=True))
    elif title_el and title_el.get_text(" ", strip=True):
        title = _collapse_ws(title_el.get_text(" ", strip=True))
    else:
        title = html_path.stem

    header_tags: list[str] = []
    for t_el in root.find_by_class("tag"):
        tok = re.sub(r"\s+", "", t_el.get_text(strip=True)).lstrip("#")
        if tok and len(tok) <= 24 and tok not in header_tags:
            header_tags.append(tok)

    html_dir = html_path.parent.resolve()
    out_dir = out_md.parent.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    data_idx = 0

    def _inline_children(node: _DomNode, in_strong: bool = False) -> str:
        parts: list[str] = []
        for child in node.children:
            if isinstance(child, str):
                parts.append(re.sub(r"\s+", " ", child))
                continue
            name = child.tag
            if name in ("script", "style", "noscript", "template"):
                continue
            if name == "br":
                parts.append(" ")
            elif name in ("strong", "b"):
                inner = _inline_children(child, in_strong=True).strip()
                if inner:
                    parts.append(inner if in_strong else f"**{inner}**")
            elif name in ("em", "i"):
                inner = _inline_children(child, in_strong=in_strong).strip()
                if inner:
                    parts.append(inner if in_strong else f"**{inner}**")
            elif name == "code":
                inner = child.get_text()
                if inner:
                    parts.append(f"`{inner}`")
            else:
                parts.append(_inline_children(child, in_strong=in_strong))
        return "".join(parts)

    def _clean_inline(text: str) -> str:
        s = re.sub(r" {2,}", " ", text).strip()
        s = re.sub(r"\*\*\s+(.+?)\s+\*\*", r"**\1**", s)
        return s

    blocks: list[str] = [f"# {title}"]
    skip_classes = {"meta", "author", "date", "byline", "footer", "copyright"}

    def _emit_image(img: _DomNode, caption: str = "") -> None:
        nonlocal data_idx
        src = img.attrs.get("src", "").strip()
        if not src:
            return
        ref, data_idx = _resolve_html_image(
            src, html_dir, out_dir, data_idx, extract_data_images, created_files
        )
        alt = _collapse_ws(img.attrs.get("alt", ""))
        if caption:
            blocks.append(f"![{alt}]({ref})\n▲ {caption}")
        else:
            blocks.append(f"![{alt}]({ref})")

    def _walk(container: _DomNode) -> None:
        for child in container.children:
            if isinstance(child, str):
                continue
            name = child.tag
            if name in ("script", "style", "noscript", "template", "header", "nav", "footer", "h1"):
                continue
            if child.classes & skip_classes:
                continue
            if name == "div" and "tags" in child.classes:
                continue
            if name == "div" and "prompt-label" in child.classes:
                lbl = _clean_inline(_inline_children(child))
                if lbl:
                    blocks.append(f"**{lbl}**")
                continue
            if name == "div" and (child.classes & {"warning", "callout", "note", "tip"}):
                q_lines: list[str] = []
                p_nodes = child.find_all("p")
                if p_nodes:
                    for p_el in p_nodes:
                        t = _clean_inline(_inline_children(p_el))
                        if t:
                            q_lines.append(f"> {t}")
                else:
                    t = _clean_inline(_inline_children(child))
                    if t:
                        q_lines.append(f"> {t}")
                if q_lines:
                    blocks.append("\n".join(q_lines))
                continue
            if name == "table":
                rows = child.find_all("tr")
                if rows:
                    header_cells = rows[0].find_all("th")
                    headers = [_collapse_ws(th.get_text(" ", strip=True)) for th in header_cells]
                    data_rows = rows[1:] if header_cells else rows
                    bullets: list[str] = []
                    for tr in data_rows:
                        cells = [_clean_inline(_inline_children(td)) for td in tr.find_all("td")]
                        if not cells:
                            continue
                        lead = cells[0].replace("**", "").strip()
                        details = [
                            f"{h}：{val}" if h else val
                            for h, val in zip(headers[1:], cells[1:])
                            if val
                        ] if headers else [val for val in cells[1:] if val]
                        if details:
                            bullets.append(f"- **{lead}**：" + "；".join(details))
                        else:
                            bullets.append(f"- **{lead}**")
                    if bullets:
                        blocks.append("\n".join(bullets))
                continue
            if name in ("div", "section", "main", "article"):
                has_block_child = any(
                    isinstance(gc, _DomNode)
                    and gc.tag in ("div", "section", "main", "article", "p", "ul", "ol", "table", "pre", "blockquote", "figure", "h1", "h2", "h3", "h4", "h5", "h6")
                    for gc in child.children
                )
                if not has_block_child:
                    txt = _clean_inline(_inline_children(child))
                    if txt:
                        blocks.append(txt)
                        continue
                _walk(child)
                continue
            if name in ("h2", "h3", "h4", "h5", "h6"):
                level = int(name[1])
                heading = _clean_inline(_inline_children(child))
                if heading:
                    blocks.append(f"{'#' * level} {heading}")
                continue
            if name == "figure":
                img = child.find_first("img")
                if img is not None:
                    cap_el = child.find_first("figcaption")
                    cap = _collapse_ws(cap_el.get_text(" ", strip=True)) if cap_el else ""
                    _emit_image(img, cap)
                continue
            if name == "img":
                _emit_image(child)
                continue
            if name == "p":
                imgs = child.find_all("img")
                if imgs and not _collapse_ws(child.get_text(" ", strip=True)):
                    for im in imgs:
                        _emit_image(im)
                    continue
                txt = _clean_inline(_inline_children(child))
                if txt:
                    blocks.append(txt)
                continue
            if name in ("ul", "ol"):
                items: list[str] = []
                for idx, li in enumerate(child.find_all("li", recursive=False), 1):
                    item_txt = _clean_inline(_inline_children(li))
                    if item_txt:
                        prefix = "- " if name == "ul" else f"{idx}. "
                        items.append(f"{prefix}{item_txt}")
                if items:
                    blocks.append("\n".join(items))
                continue
            if name == "blockquote":
                q_lines: list[str] = []
                p_nodes = child.find_all("p")
                if p_nodes:
                    for p_el in p_nodes:
                        t = _clean_inline(_inline_children(p_el))
                        if t:
                            q_lines.append(f"> {t}")
                else:
                    t = _clean_inline(_inline_children(child))
                    if t:
                        q_lines.append(f"> {t}")
                if q_lines:
                    blocks.append("\n".join(q_lines))
                continue
            if name == "pre":
                code_txt = child.get_text().strip("\n")
                if code_txt:
                    blocks.append(f"```\n{code_txt}\n```")
                continue
            _walk(child)

    _walk(root)

    has_trailing_tags = bool(
        blocks and re.fullmatch(r"(?:#[^\s#]+(?:\s+|$))+", blocks[-1].strip())
    )
    chosen_tags = [t.strip().lstrip("#") for t in (tags or []) if t.strip()]
    if not chosen_tags and not has_trailing_tags:
        chosen_tags = header_tags
    if chosen_tags and not has_trailing_tags:
        blocks.append(" ".join(f"#{t}" for t in chosen_tags[:5]))

    out_md.write_text("\n\n".join(blocks).rstrip() + "\n", encoding="utf-8")
    return out_md


def _run_platform(
    platform: str,
    script_path: Path,
    snap_tpl: str,
    md_path: Path,
    headless: bool,
    dry_run: bool,
    draft_only: bool,
    timeout: int,
    extra_args: list[str] | None = None,
    keep_receipts: bool = False,
) -> dict[str, Any]:
    cmd = [PYTHON_BIN, str(script_path), "--md", str(md_path)]
    if headless:
        cmd.append("--headless")
    if dry_run:
        cmd.append("--dry-run")
    if draft_only:
        cmd.append("--draft-only")
    if keep_receipts:
        cmd.append("--keep-receipt")
    if extra_args:
        cmd.extend(extra_args)

    snap_path = md_path.parent / snap_tpl.format(stem=md_path.stem)
    try:
        proc = _run_step(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        if not dry_run and snap_path.is_file():
            try:
                snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
            except Exception:
                snap_data = None
            if isinstance(snap_data, dict) and str(snap_data.get("status", "")).upper() in (
                "SUCCESS",
                "PUBLISHED",
                "DRAFT_FINALIZED",
            ):
                out: dict[str, Any] = {
                    "platform": platform,
                    "status": str(snap_data["status"]),
                    "exit_code": 0,
                    "recovered_from_timeout": True,
                    "snapshot": str(snap_path),
                }
                for key in ("post_url", "url", "pgc_id", "urls", "finalize", "self_comment", "title"):
                    if key in snap_data:
                        out[key] = snap_data[key]
                return out
        return {"platform": platform, "status": "TIMEOUT", "exit_code": 124}
    except Exception as exc:
        return {"platform": platform, "status": "FAILED", "exit_code": 1, "error": str(exc)}

    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
    snap_data = None
    if not dry_run and snap_path.is_file():
        try:
            snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
        except Exception:
            snap_data = None
    if snap_data is None:
        snap_data = _extract_last_json(combined)

    status = "SUCCESS" if proc.returncode == 0 else ("LOGIN_REQUIRED" if proc.returncode == 2 else "FAILED")
    if isinstance(snap_data, dict) and snap_data.get("status"):
        status = str(snap_data["status"])

    out: dict[str, Any] = {
        "platform": platform,
        "status": status,
        "exit_code": proc.returncode,
    }
    if not dry_run and snap_path.is_file():
        if proc.returncode == 0 and not keep_receipts:
            snap_path.unlink(missing_ok=True)
        else:
            out["snapshot"] = str(snap_path)
    if isinstance(snap_data, dict):
        for key in (
            "post_url",
            "url",
            "pgc_id",
            "urls",
            "finalize",
            "self_comment",
            "inserted_body_images",
            "uploaded_covers",
            "cover_mode",
            "added_topics",
            "music",
            "card_count",
            "cards_dir",
            "title",
        ):
            if key in snap_data:
                out[key] = snap_data[key]
    if proc.returncode != 0:
        tail = "\n".join(combined.splitlines()[-8:])
        if tail:
            out["tail"] = tail
        if proc.returncode == 2:
            out["login_cmd"] = f"{PYTHON_BIN} {script_path} --login"
    return out


def write_unified_article_receipt(md_path: Path, summary: dict[str, Any]) -> Path:
    """Persist a single compact article-{HHMM}.receipt.json so post_self_comment.py keeps IDs/URLs."""
    platforms = summary.get("platforms") if isinstance(summary.get("platforms"), dict) else {}
    tt = platforms.get("toutiao") if isinstance(platforms.get("toutiao"), dict) else {}
    tt_fin = tt.get("finalize") if isinstance(tt.get("finalize"), dict) else {}
    yt = platforms.get("youtube") if isinstance(platforms.get("youtube"), dict) else {}
    bjh = platforms.get("baijiahao") if isinstance(platforms.get("baijiahao"), dict) else {}
    wx = platforms.get("weixin") if isinstance(platforms.get("weixin"), dict) else {}

    pgc_id = str(tt.get("pgc_id") or tt_fin.get("pgc_id") or "").strip()
    toutiao_url = str(tt.get("url") or tt_fin.get("url") or "").strip()
    post_url = str(yt.get("post_url") or yt.get("url") or "").strip()
    baijiahao_url = str(bjh.get("url") or "").strip()
    weixin_url = str(wx.get("url") or "").strip()

    receipt_path = md_path.with_suffix(".receipt.json")
    payload = {
        "md": str(md_path),
        "status": summary.get("status"),
        "pgc_id": pgc_id,
        "toutiao_url": toutiao_url,
        "post_url": post_url,
        "baijiahao_url": baijiahao_url,
        "weixin_url": weixin_url,
        "platforms": {
            name: {
                k: v
                for k, v in pdata.items()
                if k in ("status", "pgc_id", "post_url", "url", "title", "card_count")
            }
            for name, pdata in platforms.items()
            if isinstance(pdata, dict)
        },
    }
    receipt_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return receipt_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run lint, self-contained HTML export, and parallel 5-platform publishing."
    )
    parser.add_argument("--md", type=Path, default=None, help="Target article-{HHMM}.md path.")
    parser.add_argument("--html", type=Path, default=None, help="Source HTML file (e.g. index.html) to convert to Markdown and publish.")
    parser.add_argument("--promote-from", type=Path, default=None, help="Optional draft-{HHMM}.md to move to --md.")
    parser.add_argument("--douyin-title", default="", help="Optional <=20-char title override for Douyin Note (or <=30-char for long article).")
    parser.add_argument("--toutiao-title", default="", help="Optional <=30-char title override for Toutiao.")
    parser.add_argument("--tags", default="", help="Optional comma-separated tags appended when converting --html.")
    parser.add_argument("--skip-lint", action="store_true", help="Skip script_lint.py check.")
    parser.add_argument("--skip-html", action="store_true", help="Skip export_article_html.py.")
    parser.add_argument("--platforms", default="toutiao,youtube,douyin,baijiahao,weixin", help="Comma-separated platforms.")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browsers headlessly (default: True).")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browsers.")
    parser.add_argument("--dry-run", action="store_true", help="Dry-run without publishing or modifying HTML/snapshots.")
    parser.add_argument("--draft-only", action="store_true", help="Save drafts only on supported platforms.")
    parser.add_argument("--keep-receipts", action="store_true", help="Keep per-platform receipt JSON files after successful publish.")
    parser.add_argument("--enable-self-comment", action="store_true", help="Opt in to automatic self-comment on YouTube/Toutiao during publish (default: disabled; use post_self_comment.py after manual review confirmation).")
    parser.add_argument("--no-self-comment", action="store_true", help="Deprecated no-op; self-comment is now disabled by default during publish.")
    parser.add_argument("--comment-timeout", type=int, default=300, help="Max seconds to poll when --enable-self-comment is set (default: 300).")
    parser.add_argument("--timeout", type=int, default=600, help="Per-platform timeout seconds (default: 600).")
    args = parser.parse_args()

    if args.md is None and args.html is None:
        print(json.dumps({"status": "ERROR", "error": "either --md or --html is required"}, ensure_ascii=False))
        return 1
    if args.html is not None and args.promote_from is not None:
        print(json.dumps({"status": "ERROR", "error": "--html cannot be combined with --promote-from"}, ensure_ascii=False))
        return 1

    temp_md_to_cleanup: Path | None = None
    temp_imgs_to_cleanup: list[Path] = []
    source_html: Path | None = None

    if args.html is not None:
        source_html = args.html.resolve()
        if not source_html.is_file():
            print(json.dumps({"status": "ERROR", "error": f"html not found: {source_html}"}, ensure_ascii=False))
            return 1
        default_md = source_html.parent / ("article.md" if source_html.name == "index.html" else f"{source_html.stem}.md")
        target_md = args.md.resolve() if args.md is not None else default_md
        tags_list = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else None
        if args.dry_run:
            fd, tmp_name = tempfile.mkstemp(prefix=".dryrun_", suffix=".md", dir=str(target_md.parent))
            os.close(fd)
            temp_md_to_cleanup = Path(tmp_name)
            md_path = temp_md_to_cleanup
        else:
            md_path = target_md
        convert_html_to_markdown(
            source_html,
            md_path,
            tags=tags_list,
            extract_data_images=True,
            created_files=temp_imgs_to_cleanup if args.dry_run else None,
        )
    else:
        assert args.md is not None
        md_path = args.md.resolve()
        if args.promote_from is not None:
            src = args.promote_from.resolve()
            if not src.is_file():
                print(json.dumps({"status": "ERROR", "error": f"draft not found: {src}"}, ensure_ascii=False))
                return 1
            md_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(md_path))

    try:
        if not md_path.is_file():
            print(json.dumps({"status": "ERROR", "error": f"article not found: {md_path}"}, ensure_ascii=False))
            return 1

        # No longer auto-insert trailing AI disclosure text into article body;
        # platforms use native AI declaration toggles (e.g. 引用AI / 内容由AI生成 / 采用AI生成内容).

        summary: dict[str, Any] = {"md": str(md_path), "dry_run": args.dry_run}
        if source_html is not None:
            summary["source_html"] = str(source_html)

        skip_lint = args.skip_lint or (source_html is not None)
        skip_html = args.skip_html or (source_html is not None)

        if not skip_lint:
            lint_proc = _run_step(
                [PYTHON_BIN, str(ENGINE_DIR / "script_lint.py"), "--mode", "article", str(md_path)],
                timeout=60,
            )
            summary["lint_exit_code"] = lint_proc.returncode
            summary["lint_summary"] = " | ".join(ln.strip() for ln in lint_proc.stdout.splitlines()[:2] if ln.strip())
            if lint_proc.returncode != 0:
                summary["status"] = "LINT_FAILED"
                summary["lint_error"] = (lint_proc.stdout + "\n" + lint_proc.stderr).strip()
                print(json.dumps(summary, ensure_ascii=False, indent=2))
                return 1

        if not skip_html and not args.dry_run:
            html_proc = _run_step(
                [PYTHON_BIN, str(ENGINE_DIR / "export_article_html.py"), "--md", str(md_path)],
                timeout=60,
            )
            summary["html_exit_code"] = html_proc.returncode
            summary["html"] = str(md_path.with_suffix(".html"))
            if html_proc.returncode != 0:
                summary["html_error"] = (html_proc.stdout + "\n" + html_proc.stderr).strip()

        wanted = {p.strip().lower() for p in args.platforms.split(",") if p.strip()}
        selected = [spec for spec in PLATFORM_SPECS if spec[0] in wanted]

        results: dict[str, Any] = {}
        def _extra_args_for(name: str) -> list[str] | None:
            extra: list[str] = []
            if name == "douyin" and args.douyin_title:
                extra.extend(["--title", args.douyin_title])
            elif name == "toutiao" and args.toutiao_title:
                extra.extend(["--title", args.toutiao_title])
            if name in ("toutiao", "youtube"):
                if args.enable_self_comment and not args.no_self_comment:
                    extra.extend(["--enable-self-comment", "--comment-timeout", str(max(0, args.comment_timeout))])
                else:
                    extra.append("--no-self-comment")
            return extra or None

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
            futures = {
                pool.submit(
                    _run_platform,
                    name,
                    script,
                    snap_tpl,
                    md_path,
                    args.headless,
                    args.dry_run,
                    args.draft_only,
                    args.timeout,
                    _extra_args_for(name),
                    args.keep_receipts,
                ): name
                for name, script, snap_tpl in selected
            }
            for fut in concurrent.futures.as_completed(futures):
                res = fut.result()
                results[res["platform"]] = res

        summary["platforms"] = {name: results[name] for name, _, _ in selected if name in results}
        codes = [r.get("exit_code", 1) for r in summary["platforms"].values()]
        summary["status"] = "SUCCESS" if all(c == 0 for c in codes) else ("PARTIAL_OR_LOGIN_REQUIRED" if any(c == 0 for c in codes) else "FAILED")
        if not args.dry_run and any(c == 0 for c in codes):
            receipt_path = write_unified_article_receipt(md_path, summary)
            summary["receipt"] = str(receipt_path)
        print(json.dumps(summary, ensure_ascii=False, indent=2))

        if all(c == 0 for c in codes):
            return 0
        if any(c == 2 for c in codes) and not any(c not in (0, 2) for c in codes):
            return 2
        return 1
    finally:
        if temp_md_to_cleanup is not None and temp_md_to_cleanup.exists():
            temp_md_to_cleanup.unlink(missing_ok=True)
        for img_tmp in temp_imgs_to_cleanup:
            img_tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
