#!/usr/bin/env python3
"""Publish a finished Markdown article to Baidu Baijiahao Editor (baijiahao.baidu.com)."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = "default"
MAX_TITLE_CHARS = 64
MIN_TITLE_CHARS = 2

BAIJIAHAO_LOGIN_URL = "https://baijiahao.baidu.com/builder/theme/bjh/login"
BAIJIAHAO_HOME_URL = "https://baijiahao.baidu.com/builder/rc/home"
BAIJIAHAO_ARTICLE_EDIT_URL = "https://baijiahao.baidu.com/builder/rc/edit?type=news"
BAIJIAHAO_SUCCESS_PREFIXES = (
    "https://baijiahao.baidu.com/builder/rc/clue",
    "https://baijiahao.baidu.com/builder/rc/content",
)

IMAGE_MD_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
HEADING_RE = re.compile(r"^(#{2,4})\s+(.+)$")


def _resolve_cookie_file(account: str) -> Path:
    return SAU_DIR / "cookies" / f"baijiahao_{account}.json"


def _needs_patchright_delegation() -> bool:
    """Delegate browser execution to social-auto-upload's venv when patchright isn't in current interpreter."""
    try:
        import patchright  # noqa: F401
        return False
    except Exception:
        return SAU_PYTHON.is_file()


def _delegate_to_sau_worker(payload: dict[str, Any]) -> int:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf, ensure_ascii=False)
        payload_path = tf.name
    try:
        proc = subprocess.run(
            [str(SAU_PYTHON), str(Path(__file__).resolve()), "--worker-json", payload_path],
            cwd=str(ENGINE_DIR),
        )
        return proc.returncode
    finally:
        try:
            os.unlink(payload_path)
        except OSError:
            pass


def _trim_to_limit(text: str, limit: int = MAX_TITLE_CHARS) -> str:
    """Fit text within Baijiahao's title character limit without awkward spacing."""
    s = re.sub(r"\s+", " ", text).strip()
    if len(s) <= limit:
        return s
    compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", s)
    compact = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", compact)
    if len(compact) <= limit:
        return compact
    cut = compact[:limit].rstrip("，,、：:;；!！?？ ")
    return cut if cut else compact[:limit]


def _format_inline_md(text: str) -> str:
    """Convert minimal inline Markdown (**bold**, `code`) to escaped HTML."""
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    escaped = html.escape(cleaned)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"\1", escaped)
    return escaped


def _strip_inline_plain(text: str) -> str:
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned.strip()


def _clean_baijiahao_caption_text(text: str) -> str:
    """Remove trailing boilerplate words like '实景'/'实拍' and parenthetical notes."""
    s = re.sub(r"^▲\s*", "", (text or "").strip())
    s = re.sub(r"（[^）]*）|\([^)]*\)", "", s).strip()
    s = re.sub(r"(?:的)?(?:桌面)?(?:实景|实拍)(?:图|照片)?$", "", s).strip()
    s = re.sub(r"[的，、；：。,.]+$", "", s).strip()
    return s


def _shorten_without_truncating(text: str, limit: int) -> str:
    """Shorten a caption at natural clause boundaries without ever chopping mid-word."""
    cleaned = _clean_baijiahao_caption_text(text)
    if not cleaned:
        return ""
    if len(cleaned) <= limit:
        return cleaned
    # Try first complete clause separated by Chinese punctuation
    for sep in ("，", "；", "。", "：", "—", "|"):
        if sep in cleaned:
            head = cleaned.split(sep, 1)[0].strip()
            if 4 <= len(head) <= limit:
                return head
    # Try dropping leading filler phrases like "在..." or "使用..."
    trimmed = re.sub(r"^(?:使用|在|不同数量|年底|用)", "", cleaned).strip()
    if 4 <= len(trimmed) <= limit:
        return trimmed
    # Never hard-slice mid-word; return empty so caller falls back or skips caption safely
    print(f"     [WARN] 图注超过 {limit} 字且无法无损断句，跳过自动截断: {cleaned}", flush=True)
    return ""


def _fit_baijiahao_caption(caption: str, alt: str, limit: int = 18) -> str:
    """Pick a <=18-char native Baijiahao image caption: strip '实景' and never chop mid-word."""
    cap_clean = _clean_baijiahao_caption_text(caption)
    alt_clean = _clean_baijiahao_caption_text(alt)
    if cap_clean and len(cap_clean) <= limit:
        return cap_clean
    if alt_clean and len(alt_clean) <= limit:
        return alt_clean
    for candidate in (alt_clean, cap_clean):
        shortened = _shorten_without_truncating(candidate, limit)
        if shortened:
            return shortened
    return ""


def parse_article_for_baijiahao(
    md_path: Path,
    title_override: str = "",
    keep_hashtags: bool = False,
) -> dict[str, Any]:
    """Parse Markdown article into Baijiahao title, tags, ordered HTML/image segments, and local images."""
    raw = md_path.read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    lines = raw.splitlines()
    md_dir = md_path.parent

    raw_title = ""
    h1_idx = -1
    for idx, line in enumerate(lines):
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            raw_title = _strip_inline_plain(m.group(1))
            h1_idx = idx
            break
    if not raw_title:
        raw_title = md_path.stem

    tags: list[str] = []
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

    segments: list[tuple[str, str]] = []
    html_parts: list[str] = []
    list_items: list[str] = []
    list_tag: str | None = None
    quote_lines: list[str] = []
    table_rows: list[list[str]] = []
    in_fence = False
    fence_char = ""
    fence_lines: list[str] = []
    image_paths: list[Path] = []
    missing_images: list[str] = []

    def _flush_list() -> None:
        nonlocal list_tag
        if list_items:
            tag = list_tag or "ul"
            html_parts.append(f"<{tag}>" + "".join(list_items) + f"</{tag}>")
            list_items.clear()
        list_tag = None

    def _flush_quote() -> None:
        if quote_lines:
            html_parts.append(
                '<blockquote class="bjh-blockquote">'
                + "".join(f"<p>{q}</p>" for q in quote_lines)
                + "</blockquote>"
            )
            quote_lines.clear()

    def _flush_table() -> None:
        if not table_rows:
            return
        headers = table_rows[0]
        body_rows = [
            r for r in table_rows[1:]
            if not all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in r if c.strip())
        ]
        items: list[str] = []
        for row in body_rows:
            if not row:
                continue
            lead = re.sub(r"\*\*(.+?)\*\*", r"\1", row[0]).strip()
            details = [
                f"{headers[idx]}：{val}" if idx < len(headers) and headers[idx] else val
                for idx, val in enumerate(row[1:], start=1)
                if val
            ]
            if details:
                items.append(f"<li><strong>{_format_inline_md(lead)}</strong>：{_format_inline_md('；'.join(details))}</li>")
            else:
                items.append(f"<li><strong>{_format_inline_md(lead)}</strong></li>")
        if items:
            html_parts.append("<ul>" + "".join(items) + "</ul>")
        table_rows.clear()

    def _flush_fence() -> None:
        nonlocal in_fence, fence_char
        if fence_lines:
            body_html = "".join(f"<p>{html.escape(ln)}</p>" for ln in fence_lines if ln.strip())
            if body_html:
                html_parts.append(f'<blockquote class="bjh-blockquote">{body_html}</blockquote>')
            fence_lines.clear()
        in_fence = False
        fence_char = ""

    def _flush_html() -> None:
        _flush_fence()
        _flush_table()
        _flush_list()
        _flush_quote()
        if html_parts:
            segments.append(("html", "".join(html_parts)))
            html_parts.clear()

    caption_re = re.compile(r"^▲\s*(.+)$")
    fence_re = re.compile(r"^(`{3,}|~{3,})")
    ul_re = re.compile(r"^[-*]\s+(.+)$")
    ol_re = re.compile(r"^\d+[.)]\s+(.+)$")
    idx = 0
    while idx < len(lines):
        raw_line = lines[idx]
        cur_idx = idx
        idx += 1
        if cur_idx == h1_idx:
            continue
        if cur_idx == tags_line_idx and not keep_hashtags:
            continue
        line = raw_line.strip()
        fence_m = fence_re.match(line)
        if fence_m:
            marker_char = fence_m.group(1)[0]
            if not in_fence:
                _flush_table()
                _flush_list()
                _flush_quote()
                in_fence = True
                fence_char = marker_char
                fence_lines.clear()
                continue
            if marker_char == fence_char:
                _flush_fence()
                continue
        if in_fence:
            fence_lines.append(raw_line.rstrip())
            continue
        if not line:
            _flush_table()
            _flush_list()
            _flush_quote()
            continue
        if line.startswith("|") and line.endswith("|") and line.count("|") >= 2:
            _flush_list()
            _flush_quote()
            table_rows.append([c.strip() for c in line.strip("|").split("|")])
            continue
        _flush_table()

        img_m = IMAGE_MD_RE.match(line)
        if img_m:
            alt_text = img_m.group(1).strip()
            ref = img_m.group(2).strip()
            raw_caption = ""
            # Peek ahead (skipping optional blank lines) for a trailing '▲ ...' caption
            j = idx
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines):
                cap_m = caption_re.match(lines[j].strip())
                if cap_m:
                    raw_caption = cap_m.group(1).strip()
                    idx = j + 1
            if ref.startswith(("http://", "https://", "data:")):
                continue
            resolved = (md_dir / ref).resolve()
            if not resolved.is_file():
                missing_images.append(ref)
                continue
            short_caption = _fit_baijiahao_caption(raw_caption, alt_text, limit=18)
            _flush_html()
            image_paths.append(resolved)
            segments.append(("image", f"{resolved}\n{short_caption}" if short_caption else str(resolved)))
            continue

        heading_m = HEADING_RE.match(line)
        if heading_m:
            _flush_list()
            _flush_quote()
            level = min(4, max(2, len(heading_m.group(1))))
            html_parts.append(f"<h{level}>{_format_inline_md(heading_m.group(2).strip())}</h{level}>")
            continue

        if line.startswith(">"):
            _flush_list()
            q_body = re.sub(r"^>\s*", "", line)
            if q_body:
                quote_lines.append(_format_inline_md(q_body))
            continue

        _flush_quote()
        ul_m = ul_re.match(line)
        ol_m = ol_re.match(line)
        if ul_m or ol_m:
            target_tag = "ul" if ul_m else "ol"
            if list_tag and list_tag != target_tag:
                _flush_list()
            list_tag = target_tag
            item_text = (ul_m or ol_m).group(1).strip()  # type: ignore[union-attr]
            list_items.append(f"<li>{_format_inline_md(item_text)}</li>")
            continue

        _flush_list()
        if re.match(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容", line):
            html_parts.append(f'<p style="font-size:12px;color:#9ca3af;"><small>{_format_inline_md(line)}</small></p>')
        else:
            html_parts.append(f"<p>{_format_inline_md(line)}</p>")

    _flush_html()

    final_title = _trim_to_limit(title_override or raw_title, MAX_TITLE_CHARS)
    if len(final_title) < MIN_TITLE_CHARS:
        final_title = (final_title + " 实用指南")[:MAX_TITLE_CHARS]

    return {
        "title": final_title,
        "full_title": raw_title,
        "tags": tags[:5],
        "segments": segments,
        "image_paths": [str(p) for p in image_paths],
        "missing_images": missing_images,
        "body_chars": sum(len(re.sub(r"<[^>]+>", "", val)) for kind, val in segments if kind == "html"),
    }


def resolve_cover_plan(
    image_paths: list[str],
    cover_override: Path | None = None,
    cover_mode: str = "auto",
) -> tuple[str, list[str]]:
    """Determine Baijiahao cover mode ('triple' or 'single') and ordered cover image paths."""
    pool = [str(Path(p).resolve()) for p in image_paths]
    if cover_override is not None:
        cov = str(cover_override.expanduser().resolve())
        pool = [cov] + [p for p in pool if p != cov]

    if not pool:
        raise ValueError("百家号图文至少需要 1 张本地封面图（--cover 或文章内本地配图）")

    mode = cover_mode.lower()
    if mode == "auto":
        mode = "triple" if len(pool) >= 3 else "single"
    elif mode == "triple" and len(pool) < 3:
        mode = "single"

    if mode == "triple":
        return "triple", pool[:3]
    return "single", pool[:1]


def _launch_browser(pw, headless: bool):
    return pw.chromium.launch(
        headless=headless,
        channel="chromium",
        args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
    )


def _is_editor_ready(page) -> bool:
    if "login" in page.url.lower() or "passport.baidu.com" in page.url.lower():
        return False
    return page.locator('[data-testid="news-title-input"]').count() > 0


def _find_editor_frame(page):
    for frame in page.frames:
        try:
            if frame.locator("body.news-editor-pc").count() > 0:
                return frame
        except Exception:
            continue
    return None


def _run_check(account: str, headless: bool) -> int:
    from patchright.sync_api import sync_playwright

    cookie_file = _resolve_cookie_file(account)
    if not cookie_file.is_file():
        print(f"INVALID: cookie file not found: {cookie_file}", file=sys.stderr)
        return 2

    with sync_playwright() as pw:
        browser = _launch_browser(pw, headless=headless)
        ctx = browser.new_context(storage_state=str(cookie_file), viewport={"width": 1440, "height": 1100})
        page = ctx.new_page()
        try:
            page.goto(BAIJIAHAO_ARTICLE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            if _is_editor_ready(page) and _find_editor_frame(page) is not None:
                ctx.storage_state(path=str(cookie_file))
                print(json.dumps({"status": "VALID", "account": account, "url": page.url}, ensure_ascii=False))
                return 0
            print(f"LOGIN_REQUIRED: Baijiahao session expired or editor inaccessible ({page.url})", file=sys.stderr)
            return 2
        finally:
            ctx.close()
            browser.close()


def _run_login(account: str) -> int:
    if SAU_BIN.is_file():
        proc = subprocess.run(
            [str(SAU_BIN), "baijiahao", "login", "--account", account, "--headed"],
            cwd=str(SAU_DIR),
        )
        return proc.returncode

    from patchright.sync_api import sync_playwright

    cookie_file = _resolve_cookie_file(account)
    cookie_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"启动浏览器登录百家号（账号 {account}），请在弹出窗口使用百度 App 扫码登录（最多等待 5 分钟）...")
    with sync_playwright() as pw:
        browser = _launch_browser(pw, headless=False)
        ctx = browser.new_context(
            storage_state=str(cookie_file) if cookie_file.is_file() else None,
            viewport={"width": 1440, "height": 1000},
        )
        page = ctx.new_page()
        try:
            page.goto(BAIJIAHAO_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)
            login_btn = page.get_by_text("登录", exact=True).first
            try:
                if login_btn.count() > 0:
                    login_btn.click(timeout=5000)
            except Exception:
                pass
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                cookies = ctx.cookies()
                has_auth = any(c.get("name") in ("BDUSS", "STOKEN") for c in cookies)
                if "login" not in page.url.lower() or has_auth:
                    page.wait_for_timeout(2000)
                    ctx.storage_state(path=str(cookie_file))
                    print(f"登录成功！Cookie 已保存至：{cookie_file}")
                    return 0
                page.wait_for_timeout(1500)
            print("ERROR: 登录超时（5 分钟内未检测到百家号登录完成）。", file=sys.stderr)
            return 1
        finally:
            ctx.close()
            browser.close()


def _dismiss_popovers(page) -> None:
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    page.wait_for_timeout(250)


def _focus_editor_end(ed_frame) -> None:
    ed_frame.evaluate(
        """() => {
            const body = document.body;
            if (!body) return;
            const last = body.lastElementChild;
            if (!last || last.tagName !== "P" || (last.innerText || "").trim() !== "" || last.querySelector("img")) {
                const p = document.createElement("p");
                p.innerHTML = "<br>";
                body.appendChild(p);
            }
            body.focus();
            const target = body.lastElementChild;
            const range = document.createRange();
            range.selectNodeContents(target);
            range.collapse(true);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
        }"""
    )


def _insert_html_chunk(page, ed_frame, html_chunk: str) -> None:
    _focus_editor_end(ed_frame)
    ed_frame.evaluate(
        """(htmlStr) => {
            const body = document.body;
            if (!body) return;
            body.focus();
            // Remove initial empty placeholder paragraph if editor is still pristine
            if (body.children.length === 1 && body.firstElementChild.tagName === 'P' &&
                (body.innerText || '').trim() === '' && body.querySelectorAll('img').length === 0) {
                body.innerHTML = '';
            }
            const range = document.createRange();
            range.selectNodeContents(body);
            range.collapse(false);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
            document.execCommand("insertHTML", false, htmlStr);
            body.dispatchEvent(new Event("input", { bubbles: true }));
        }""",
        html_chunk,
    )
    page.wait_for_timeout(350)


def _set_body_image_caption(page, ed_frame, caption: str) -> None:
    """Write a <=18-char caption into Baijiahao UEditor's native p.bjh-image-caption field."""
    text = (caption or "").strip()[:18]
    if not text:
        return
    filled = ed_frame.evaluate(
        """(capText) => {
            const containers = document.querySelectorAll("p.bjh-image-container");
            const cont = containers[containers.length - 1];
            if (!cont) return false;
            const cid = cont.getAttribute("data-bjh-caption-id");
            const capEl = cid
                ? document.querySelector(`p.bjh-image-caption[data-bjh-caption-for="${cid}"]`)
                : cont.nextElementSibling;
            if (!capEl || !capEl.classList.contains("bjh-image-caption")) return false;
            capEl.scrollIntoView({ block: "center" });
            capEl.classList.remove("ue_t");
            capEl.textContent = capText;
            capEl.setAttribute("data-bjh-caption-text", capText);
            if (document.body) {
                document.body.dispatchEvent(new Event("input", { bubbles: true }));
                document.body.dispatchEvent(new Event("keyup", { bubbles: true }));
            }
            return capEl.textContent === capText;
        }""",
        text,
    )
    if filled:
        print(f"     图注: {text}", flush=True)
    page.wait_for_timeout(200)
    _focus_editor_end(ed_frame)


def _insert_body_image(page, ed_frame, img_path: str, caption: str = "") -> bool:
    """Insert a local image into Baijiahao UEditor via .edui-for-insertimage modal."""
    print(f"  -> 插入正文图片: {Path(img_path).name}", flush=True)
    _focus_editor_end(ed_frame)
    before_count = ed_frame.locator("img").count()

    img_btn = page.locator(".edui-for-insertimage").first
    img_btn.scroll_into_view_if_needed(timeout=5000)
    img_btn.click(timeout=5000)

    modal = page.locator(".cheetah-ui-pro-image-modal:visible").first
    modal.wait_for(state="visible", timeout=10000)
    page.wait_for_timeout(400)

    file_input = modal.locator('input[type="file"]').first
    file_input.set_input_files(img_path)

    confirm_btn = modal.locator('button:has-text("确认")').first
    ready = False
    for _ in range(45):
        txt = modal.inner_text() or ""
        if "上传失败" in txt:
            raise RuntimeError(f"百家号正文图片上传失败: {img_path}")
        if "上传成功" in txt and not confirm_btn.is_disabled():
            ready = True
            break
        page.wait_for_timeout(500)
    if not ready:
        raise RuntimeError(f"等待正文图片上传完成超时: {img_path}")

    confirm_btn.click(timeout=5000)

    for _ in range(30):
        cur_count = ed_frame.locator("img").count()
        modal_open = page.locator(".cheetah-ui-pro-image-modal:visible").count() > 0
        if cur_count > before_count and not modal_open:
            break
        page.wait_for_timeout(400)

    page.wait_for_timeout(600)
    after_count = ed_frame.locator("img").count()
    inserted = after_count > before_count
    if inserted and caption:
        _set_body_image_caption(page, ed_frame, caption)
    _focus_editor_end(ed_frame)
    return inserted


def _upload_covers(page, cover_mode: str, cover_paths: list[str]) -> int:
    """Select 单图/三图 cover mode and upload local cover image(s) into each 选择封面 slot."""
    cover_item = page.locator('.cheetah-form-item:has-text("设置封面")').first
    cover_item.evaluate("el => el.scrollIntoView({block: 'center'})")
    page.wait_for_timeout(300)

    mode_label = "三图" if cover_mode == "triple" else "单图"
    radio = cover_item.locator(f'label:has-text("{mode_label}")').first
    if radio.count() > 0:
        radio.click(timeout=5000)
        page.wait_for_timeout(800)

    uploaded = 0
    for idx, cov_path in enumerate(cover_paths, start=1):
        print(f"  -> 上传封面 ({idx}/{len(cover_paths)}): {Path(cov_path).name}", flush=True)
        slots = cover_item.get_by_text("选择封面", exact=True)
        if slots.count() == 0:
            break
        before_imgs = cover_item.locator("img").count()
        slot_card = slots.first.locator("xpath=../..")
        slot_card.evaluate("el => el.scrollIntoView({block: 'center'})")
        page.wait_for_timeout(300)
        slot_card.hover(timeout=3000)
        page.wait_for_timeout(200)
        slot_card.click(timeout=5000)

        def _find_visible_cover_modal():
            all_m = page.locator(".cheetah-modal")
            for i in range(all_m.count() - 1, -1, -1):
                m = all_m.nth(i)
                try:
                    if m.is_visible():
                        txt = m.inner_text() or ""
                        if "封面预览" in txt or "AI封面" in txt or "本地上传" in txt:
                            return m
                except Exception:
                    continue
            return None

        modal = None
        for attempt in range(3):
            for _ in range(15):
                modal = _find_visible_cover_modal()
                if modal is not None:
                    break
                page.wait_for_timeout(300)
            if modal is not None:
                break
            if attempt == 0:
                slots.first.click(force=True, timeout=5000)
            else:
                slot_card.evaluate("el => el.click()")
        if modal is None:
            debug_modals = [
                (i, page.locator(".cheetah-modal").nth(i).is_visible(), (page.locator(".cheetah-modal").nth(i).inner_text() or "").replace("\n", "|")[:80])
                for i in range(page.locator(".cheetah-modal").count())
            ]
            raise RuntimeError(f"未检测到封面上传弹窗 (modals={debug_modals})")
        page.wait_for_timeout(400)

        file_input = modal.locator('input[type="file"]').first
        file_input.set_input_files(cov_path)
        page.wait_for_timeout(2500)

        ok_btn = modal.locator('button:has-text("确定")').first
        ready = False
        for _ in range(45):
            txt = modal.inner_text() or ""
            if "上传失败" in txt:
                raise RuntimeError(f"百家号封面上传失败: {cov_path}")
            if not ok_btn.is_disabled() and "上传中" not in txt and "正在上传" not in txt:
                ready = True
                break
            page.wait_for_timeout(500)
        if not ready:
            raise RuntimeError(f"等待封面上传确认超时: {cov_path}")

        ok_btn.click(timeout=5000)

        for wait_step in range(30):
            modal_open = _find_visible_cover_modal() is not None
            cur_imgs = cover_item.locator("img").count()
            if not modal_open and cur_imgs > before_imgs:
                break
            if modal_open and wait_step in (6, 14):
                try:
                    if not ok_btn.is_disabled():
                        ok_btn.click(timeout=3000)
                except Exception:
                    pass
            page.wait_for_timeout(400)

        if cover_item.locator("img").count() <= before_imgs:
            raise RuntimeError(f"封面槽位未显示已上传图片: {cov_path}")
        uploaded += 1
        page.wait_for_timeout(500)

    return uploaded


def _set_ai_declaration(page, enabled: bool) -> bool:
    if not enabled:
        return False
    lbl = page.locator('label:has-text("采用AI生成内容")').first
    if lbl.count() == 0:
        raise RuntimeError("未找到创作声明「采用AI生成内容」勾选框")
    lbl.evaluate("el => el.scrollIntoView({block: 'center'})")
    page.wait_for_timeout(200)
    cb = lbl.locator('input[type="checkbox"]').first
    if cb.count() > 0 and not cb.is_checked():
        lbl.click(timeout=5000)
        page.wait_for_timeout(300)
        if not cb.is_checked():
            cb.click(force=True, timeout=5000)
            page.wait_for_timeout(300)
    if cb.count() > 0 and not cb.is_checked():
        raise RuntimeError("勾选创作声明「采用AI生成内容」后状态仍未选中")
    print("  -> 已勾选创作声明: 采用AI生成内容", flush=True)
    return True


def _collect_error_toasts(page) -> list[str]:
    try:
        texts = page.evaluate(
            """() => Array.from(
                document.querySelectorAll('.cheetah-message-error, .cheetah-message-warning, .cheetah-notification-notice, [role="alert"]')
            ).map(el => (el.innerText || '').trim()).filter(Boolean)"""
        )
        bad_kw = ("失败", "错误", "异常", "请上传", "请填写", "不能为空", "超限", "频繁", "至少", "超过")
        return [t for t in texts if any(k in t for k in bad_kw)]
    except Exception:
        return []


def run_browser_publish(payload: dict[str, Any]) -> int:
    from patchright.sync_api import sync_playwright

    account = payload["account"]
    cookie_file = _resolve_cookie_file(account)
    md_path = Path(payload["md"])
    snap_path = Path(payload["snapshot_path"])
    headless = bool(payload.get("headless", True))
    draft_only = bool(payload.get("draft_only", False))
    settle_seconds = float(payload.get("settle_seconds", 5.0))
    cover_mode = payload["cover_mode"]
    cover_paths = payload["cover_paths"]
    ai_declaration = bool(payload.get("ai_declaration", True))

    result: dict[str, Any] = {
        "platform": "baijiahao",
        "status": "FAILED",
        "account": account,
        "md": str(md_path),
        "title": payload["title"],
        "tags": payload["tags"],
        "cover_mode": cover_mode,
        "covers": cover_paths,
        "ai_declaration": ai_declaration,
        "draft_only": draft_only,
        "inserted_body_images": 0,
        "uploaded_covers": 0,
        "url": BAIJIAHAO_ARTICLE_EDIT_URL,
        "published_at": None,
    }

    if not cookie_file.is_file():
        result["status"] = "LOGIN_REQUIRED"
        result["message"] = f"Baijiahao cookie not found: {cookie_file}"
        snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"LOGIN_REQUIRED: Cookie missing: {cookie_file}\n"
            f"Run: /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
            f"{Path(__file__).resolve()} --login --account {account}",
            file=sys.stderr,
        )
        return 2

    with sync_playwright() as pw:
        browser = _launch_browser(pw, headless=headless)
        ctx = browser.new_context(storage_state=str(cookie_file), viewport={"width": 1440, "height": 1100})
        page = ctx.new_page()
        page.set_default_timeout(45000)
        try:
            page.goto(BAIJIAHAO_ARTICLE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4500)

            ed_frame = _find_editor_frame(page)
            if not _is_editor_ready(page) or ed_frame is None:
                result["status"] = "LOGIN_REQUIRED"
                result["url"] = page.url
                result["message"] = "百家号登录态失效或未进入图文编辑器"
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(
                    f"LOGIN_REQUIRED: Session expired ({page.url}).\n"
                    f"Run: /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
                    f"{Path(__file__).resolve()} --login --account {account}",
                    file=sys.stderr,
                )
                return 2

            _dismiss_popovers(page)

            # 1. Title (Lexical contenteditable)
            title_ed = page.locator('[data-testid="news-title-input"] [contenteditable="true"]').first
            title_ed.click(timeout=5000)
            title_ed.fill(payload["title"])
            page.wait_for_timeout(300)

            # 2. Body HTML & inline images in UEditor iframe
            for kind, value in payload["segments"]:
                if kind == "html":
                    _insert_html_chunk(page, ed_frame, value)
                elif kind == "image":
                    if "\n" in value:
                        img_str, caption = value.split("\n", 1)
                    else:
                        img_str, caption = value, ""
                    if _insert_body_image(page, ed_frame, img_str, caption=caption):
                        result["inserted_body_images"] += 1
                    else:
                        raise RuntimeError(f"正文插图上传失败: {img_str}")

            # 3. Cover image(s)
            result["uploaded_covers"] = _upload_covers(page, cover_mode, cover_paths)

            # 4. Creation declaration (采用AI生成内容)
            if ai_declaration:
                result["ai_declaration"] = _set_ai_declaration(page, True)

            # 5. Settle before submit
            if settle_seconds > 0:
                page.wait_for_timeout(int(settle_seconds * 1000))

            if draft_only:
                draft_btn = page.locator('button:has-text("存草稿")').first
                draft_btn.scroll_into_view_if_needed(timeout=5000)
                draft_btn.click(timeout=5000)
                page.wait_for_timeout(3000)
                toasts = _collect_error_toasts(page)
                if toasts:
                    result["toasts"] = toasts
                    raise RuntimeError(f"百家号存草稿校验失败: {'; '.join(toasts)}")
                result["status"] = "DRAFT_SAVED"
                result["url"] = page.url
                result["published_at"] = datetime.now(timezone.utc).isoformat()
                ctx.storage_state(path=str(cookie_file))
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"Saved Baijiahao article draft: {snap_path}")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0

            # 6. Persist draft once before publishing so Baijiahao commits all UEditor images & captions
            pre_draft_btn = page.locator('button:has-text("存草稿")').first
            if pre_draft_btn.count() > 0:
                try:
                    pre_draft_btn.scroll_into_view_if_needed(timeout=5000)
                    pre_draft_btn.click(timeout=5000)
                    page.wait_for_timeout(2500)
                    print("  -> 已预存草稿以固化正文图片与图注", flush=True)
                except Exception as exc:
                    print(f"  -> 预存草稿跳过: {exc}", flush=True)

            # 7. Publish
            pub_btn = page.locator('[data-testid="publish-btn"]').first
            if pub_btn.count() == 0:
                pub_btn = page.locator('button:text-is("发布")').first
            pub_btn.scroll_into_view_if_needed(timeout=5000)
            print(f"  -> 点击发布按钮: {pub_btn.inner_text().strip()}", flush=True)
            pub_btn.click(timeout=5000)

            def _is_published_redirect(cur_url: str) -> bool:
                return (
                    any(cur_url.startswith(p) for p in BAIJIAHAO_SUCCESS_PREFIXES)
                    or "/rc/content" in cur_url
                    or "/rc/home" in cur_url
                )

            redirected = False
            for _ in range(30):
                if _is_published_redirect(page.url):
                    redirected = True
                    break
                if page.locator('text="百度安全验证"').count() > 0:
                    raise RuntimeError("出现百度安全验证，需人工处理")
                # Handle possible confirmation modal
                modal = page.locator(".cheetah-modal-wrap:visible").first
                if modal.count() > 0:
                    confirm_btn = modal.locator(
                        'button:has-text("确认发布"), button:has-text("继续发布"), button:has-text("确定"), button:has-text("确认")'
                    ).last
                    if confirm_btn.count() > 0 and confirm_btn.is_visible():
                        confirm_btn.click(timeout=3000)
                toasts = _collect_error_toasts(page)
                if toasts:
                    result["toasts"] = toasts
                    raise RuntimeError(f"百家号发布校验失败: {'; '.join(toasts)}")
                page.wait_for_timeout(500)

            result["url"] = page.url
            if redirected:
                result["status"] = "SUCCESS"
                result["published_at"] = datetime.now(timezone.utc).isoformat()
                ctx.storage_state(path=str(cookie_file))
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"Saved Baijiahao article record: {snap_path}")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0

            toasts = _collect_error_toasts(page)
            result["toasts"] = toasts
            result["message"] = f"点击发布后未跳转到成功页面（当前 URL: {page.url}）"
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        except Exception as exc:
            result["message"] = str(exc)
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        finally:
            ctx.close()
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish a Markdown article to Baidu Baijiahao Editor.")
    parser.add_argument("--md", type=Path, help="Path to finished article-{HHMM}.md file.")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Baijiahao cookie account name (default: {DEFAULT_ACCOUNT}).")
    parser.add_argument("--title", default="", help=f"Optional title override (auto-trimmed <= {MAX_TITLE_CHARS} chars).")
    parser.add_argument("--cover", type=Path, default=None, help="Optional cover image override.")
    parser.add_argument("--cover-mode", default="auto", choices=["auto", "triple", "single"], help="Cover layout (default: auto -> triple if >=3 images else single).")
    ai_group = parser.add_mutually_exclusive_group()
    ai_group.add_argument(
        "--ai-declaration",
        dest="ai_declaration",
        action="store_true",
        default=True,
        help="Check 采用AI生成内容 declaration (default: enabled).",
    )
    ai_group.add_argument(
        "--no-ai-declaration",
        dest="ai_declaration",
        action="store_false",
        help="Do not check 采用AI生成内容 declaration.",
    )
    parser.add_argument("--keep-hashtags", action="store_true", help="Keep trailing #hashtags line in article body.")
    parser.add_argument("--settle-seconds", type=float, default=5.0, help="Seconds to wait before clicking publish/draft (default: 5.0).")
    parser.add_argument("--draft-only", action="store_true", help="Fill all fields and save draft (存草稿) without publishing.")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep baijiahao-*.json receipt file after successful publish.")
    parser.add_argument("--dry-run", action="store_true", help="Parse Markdown and print payload without opening browser.")
    parser.add_argument("--headed", action="store_true", help="Run visible Chromium instead of headless.")
    parser.add_argument("--headless", action="store_true", help="Run headless Chromium (default).")
    parser.add_argument("--check", action="store_true", help="Check whether Baijiahao cookie session is valid.")
    parser.add_argument("--login", action="store_true", help="Open visible Chromium to login and save Baijiahao cookie.")
    parser.add_argument("--worker-json", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker_json:
        payload = json.loads(args.worker_json.read_text(encoding="utf-8"))
        act = payload.get("action")
        if act == "check":
            return _run_check(payload["account"], payload.get("headless", True))
        if act == "login":
            return _run_login(payload["account"])
        return run_browser_publish(payload)

    headless = not args.headed

    if args.login:
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker({"action": "login", "account": args.account})
        return _run_login(args.account)

    if args.check:
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker({"action": "check", "account": args.account, "headless": headless})
        return _run_check(args.account, headless)

    if not args.md:
        print("ERROR: --md is required unless --login or --check is specified.", file=sys.stderr)
        return 1

    md_path = args.md.expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    parsed = parse_article_for_baijiahao(md_path, title_override=args.title, keep_hashtags=args.keep_hashtags)
    if parsed["missing_images"]:
        print(f"ERROR: Missing local image(s): {', '.join(parsed['missing_images'])}", file=sys.stderr)
        return 1

    try:
        cover_mode, cover_paths = resolve_cover_plan(
            parsed["image_paths"],
            cover_override=args.cover,
            cover_mode=args.cover_mode,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for cov in cover_paths:
        if not Path(cov).is_file():
            print(f"ERROR: Cover image not found: {cov}", file=sys.stderr)
            return 1

    snap_path = md_path.parent / f"baijiahao-{md_path.stem}.json"

    if args.dry_run:
        preview = {
            "dry_run": True,
            "md": str(md_path),
            "account": args.account,
            "title": parsed["title"],
            "title_len": len(parsed["title"]),
            "tags": parsed["tags"],
            "body_chars": parsed["body_chars"],
            "segment_count": len(parsed["segments"]),
            "body_images": parsed["image_paths"],
            "cover_mode": cover_mode,
            "covers": cover_paths,
            "ai_declaration": args.ai_declaration,
            "snapshot_path": str(snap_path),
        }
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0

    payload = {
        "action": "publish",
        "account": args.account,
        "md": str(md_path),
        "title": parsed["title"],
        "tags": parsed["tags"],
        "segments": parsed["segments"],
        "cover_mode": cover_mode,
        "cover_paths": cover_paths,
        "ai_declaration": args.ai_declaration,
        "settle_seconds": args.settle_seconds,
        "draft_only": args.draft_only,
        "headless": headless,
        "snapshot_path": str(snap_path),
    }

    if _needs_patchright_delegation():
        rc = _delegate_to_sau_worker(payload)
    else:
        rc = run_browser_publish(payload)
    if rc == 0 and not args.keep_receipt:
        snap_path.unlink(missing_ok=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
