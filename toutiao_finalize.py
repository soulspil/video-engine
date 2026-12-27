#!/usr/bin/env python3
"""Playwright helper to open a Toutiao draft, fill triple covers, check '引用AI', wait 10s, and publish."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    from patchright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright
    _USING_PATCHRIGHT = True
except Exception:  # pragma: no cover - fallback when patchright isn't in active venv
    from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright  # type: ignore[no-redef]
    _USING_PATCHRIGHT = False

ENGINE_DIR = Path(__file__).resolve().parent
SAU_PYTHON = ENGINE_DIR / "social-auto-upload" / ".venv" / "bin" / "python3"
DEFAULT_PROFILE_DIR = Path.home() / ".config" / "toutiao-playwright" / "profile"
LOGIN_URL = "https://mp.toutiao.com/auth/page/login/"
PUBLISH_URL = "https://mp.toutiao.com/profile_v4/graphic/publish"
DASHBOARD_SUBSTR = "mp.toutiao.com/profile_v4"
CHROME_APP_BIN = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def _needs_patchright_delegation() -> bool:
    """Delegate execution to social-auto-upload's venv when patchright isn't in current interpreter."""
    return (not _USING_PATCHRIGHT) and SAU_PYTHON.is_file()


def _resolve_chrome_user_agent() -> str:
    """Build a standard macOS Chrome UA (without 'HeadlessChrome') matching installed Chrome major version."""
    major = "158"
    try:
        if CHROME_APP_BIN.is_file():
            out = subprocess.check_output([str(CHROME_APP_BIN), "--version"], text=True, timeout=3).strip()
            m = re.search(r"(\d+)\.", out)
            if m:
                major = m.group(1)
    except Exception:
        pass
    return (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    )


def _launch_persistent_chrome(p, profile_dir: Path, headless: bool, viewport: dict | None = None):
    """Launch persistent Chrome context with stealth flags and non-headless UA to avoid ByteDance 7050 bot blocks."""
    kwargs: dict = {
        "user_data_dir": str(profile_dir),
        "channel": "chrome",
        "headless": headless,
        "viewport": viewport or {"width": 1360, "height": 900},
        "args": ["--no-sandbox", "--disable-blink-features=AutomationControlled"],
    }
    if headless:
        kwargs["user_agent"] = _resolve_chrome_user_agent()
    return p.chromium.launch_persistent_context(**kwargs)


def _dismiss_overlays(page: Page) -> None:
    """Close common onboarding popups or modals if present."""
    selectors = [
        ".ai-assistant-drawer .close-btn",
        ".ai-assistant-drawer .byte-drawer-close-icon",
        ".ai-assistant-drawer .byte-drawer-close",
        ".byte-modal-close-icon",
        ".byte-modal-close",
        '[class*="guide"] [class*="close"]',
        'button:has-text("我知道了")',
        'button:has-text("跳过")',
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=400):
                loc.click(timeout=1000)
                page.wait_for_timeout(300)
        except Exception:
            pass


def _is_checked(page: Page, label_text: str) -> bool | None:
    """Best-effort check whether a checkbox/radio associated with label_text is checked."""
    try:
        return page.evaluate(
            """(txt) => {
                const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode())) {
                    if (node.textContent && node.textContent.trim().includes(txt)) {
                        let el = node.parentElement;
                        for (let i = 0; i < 5 && el; i++) {
                            const inp = el.querySelector('input[type="checkbox"], input[type="radio"]');
                            if (inp) return !!inp.checked;
                            const cls = (el.className || '').toString();
                            if (cls.includes('checked')) return true;
                            if (el.getAttribute('aria-checked') === 'true') return true;
                            el = el.parentElement;
                        }
                    }
                }
                return null;
            }""",
            label_text,
        )
    except Exception:
        return None


def _ensure_checkbox_state(page: Page, label_text: str, desired: bool) -> str:
    """Ensure checkbox matching label_text matches desired boolean state."""
    loc = page.locator(f"label.byte-checkbox:has-text('{label_text}')").first
    try:
        loc.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass
    current = _is_checked(page, label_text)
    if current is None:
        if desired:
            loc.click(timeout=5000)
            page.wait_for_timeout(400)
            return "clicked"
        return "unknown_left_untouched"
    if current != desired:
        loc.click(timeout=5000)
        page.wait_for_timeout(400)
        return f"toggled_to_{desired}"
    return f"already_{desired}"


def _ensure_radio_selected(page: Page, label_text: str) -> str:
    """Ensure radio option matching label_text is selected if present and enabled."""
    loc = page.locator(f"label.byte-radio:has-text('{label_text}')").first
    try:
        if loc.count() == 0:
            return "not_found"
        loc.scroll_into_view_if_needed(timeout=3000)
        cls = loc.get_attribute("class") or ""
        if "disabled" in cls:
            return "disabled"
        checked = loc.evaluate(
            "el => el.classList.contains('byte-radio-checked') || !!el.querySelector('input:checked')"
        )
        if checked:
            return "already_selected"
        loc.click(timeout=5000)
        page.wait_for_timeout(400)
        return "selected"
    except Exception:
        return "error"


def _close_stray_drawer(page: Page) -> None:
    """Ensure no cover drawer mask remains open."""
    drawer_sel = ".byte-drawer-wrapper:not(.ai-assistant-drawer)"
    try:
        if page.locator(drawer_sel).count() > 0:
            close_btn = page.locator(f"{drawer_sel} .byte-drawer-close-icon, {drawer_sel} button:has-text('取消')").first
            if close_btn.is_visible(timeout=500):
                close_btn.click(timeout=2000)
                page.wait_for_timeout(500)
    except Exception:
        pass
    try:
        if page.locator(drawer_sel).count() > 0:
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
    except Exception:
        pass


def _wait_and_click_drawer_confirm(page: Page, timeout_iters: int = 20) -> bool:
    """Wait until the upload drawer's '确定' button is enabled and click it."""
    page.wait_for_timeout(1500)
    for _ in range(timeout_iters):
        try:
            clicked = page.evaluate(
                """() => {
                    const btns = Array.from(document.querySelectorAll('.byte-drawer-wrapper:not(.ai-assistant-drawer) button'));
                    const target = btns.filter(
                        b => (b.innerText || '').trim() === '确定'
                             && !b.disabled
                             && !b.classList.contains('byte-btn-disabled')
                             && b.offsetParent !== null
                    ).pop();
                    if (!target) return false;
                    target.click();
                    return true;
                }"""
            )
            if clicked:
                page.wait_for_timeout(1200)
                return True
        except Exception:
            pass
        page.wait_for_timeout(1000)
    return False


def _upload_single_cover_via_upload_tab(page: Page, img_path: Path) -> bool:
    """Switch to '上传图片' tab inside open drawer, upload one file, and click '确定'."""
    upload_tab = page.locator('.byte-drawer-wrapper:not(.ai-assistant-drawer) .byte-tabs-header-title:has-text("上传图片")').first
    if upload_tab.is_visible(timeout=1500):
        upload_tab.click(timeout=3000)
        page.wait_for_timeout(1500)

    uploaded = False
    file_input = page.locator('.byte-drawer-wrapper:not(.ai-assistant-drawer) input[type="file"], input[type="file"]').last
    if file_input.count() > 0:
        file_input.set_input_files(str(img_path))
        uploaded = True
    else:
        for sel in ['.byte-drawer-wrapper:not(.ai-assistant-drawer) :text("点击上传")', '.byte-drawer-wrapper:not(.ai-assistant-drawer) button:has-text("上传图片")']:
            loc = page.locator(sel).first
            try:
                if loc.is_visible(timeout=1000):
                    with page.expect_file_chooser(timeout=4000) as fc_info:
                        loc.click(timeout=3000)
                    fc_info.value.set_files(str(img_path))
                    uploaded = True
                    break
            except Exception:
                continue

    if not uploaded:
        return False

    return _wait_and_click_drawer_confirm(page, timeout_iters=15)


def _set_triple_covers(page: Page, cover_paths: list[Path]) -> int:
    """Select triple-cover mode (or single if <3 images) and pick/upload cover images."""
    use_triple = len(cover_paths) >= 3
    mode_label = "三图" if use_triple else "单图"
    target_count = 3 if use_triple else min(1, len(cover_paths))

    radio = page.locator(f"label:has-text('{mode_label}')").first
    radio.scroll_into_view_if_needed(timeout=5000)
    radio.click(timeout=5000)
    page.wait_for_timeout(1000)

    if target_count == 0:
        return 0

    existing_covers = page.locator('.article-cover-images img[alt="cover"]').count()
    if existing_covers >= target_count:
        return existing_covers

    # Open the cover drawer once via the first "+" slot
    slot_loc = page.locator('[class*="article-cover-add"], [class*="cover"] [class*="add"], [class*="cover"] [class*="plus"]').first
    slot_loc.scroll_into_view_if_needed(timeout=3000)
    slot_loc.click(timeout=5000)
    try:
        page.locator('.byte-drawer-wrapper:not(.ai-assistant-drawer) .resource-item-txt, .byte-drawer-wrapper:not(.ai-assistant-drawer) .byte-tabs-header-title').first.wait_for(
            state="visible", timeout=3500
        )
    except Exception:
        pass
    page.wait_for_timeout(1500)

    # Prefer picking directly from "正文图片" tab (all body images are already on Toutiao CDN and multi-selectable!)
    body_items = page.locator('.byte-drawer-wrapper:not(.ai-assistant-drawer) .resource-item-txt')
    body_count = body_items.count()
    if body_count >= target_count:
        for i in range(target_count):
            body_items.nth(i).click(timeout=3000)
            page.wait_for_timeout(300)
        if _wait_and_click_drawer_confirm(page, timeout_iters=8):
            page.wait_for_timeout(1500)
            _close_stray_drawer(page)
            return target_count
        _close_stray_drawer(page)
        return existing_covers

    # Fallback: upload local files slot-by-slot via "上传图片" tab
    filled = existing_covers
    for idx in range(existing_covers, target_count):
        if idx > existing_covers:
            next_slot = page.locator('[class*="article-cover-add"], [class*="cover"] [class*="add"], [class*="cover"] [class*="plus"]').first
            if not next_slot.is_visible(timeout=2000):
                break
            next_slot.click(timeout=3000)
            page.wait_for_timeout(1000)
        if _upload_single_cover_via_upload_tab(page, cover_paths[idx]):
            filled += 1
        _close_stray_drawer(page)
    return filled


def run_login(profile_dir: Path) -> int:
    """Open visible Chrome so user can scan QR code and persist mp.toutiao.com session."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = _launch_persistent_chrome(p, profile_dir, headless=False, viewport={"width": 1280, "height": 860})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
        print("请在弹出的 Chrome 窗口中扫码登录今日头条创作者后台（最多等待 5 分钟）...")
        try:
            page.wait_for_url(
                lambda url: DASHBOARD_SUBSTR in url and "/auth/" not in url,
                timeout=300_000,
            )
            page.wait_for_timeout(2000)
            print(f"登录成功！会话已保存至：{profile_dir}")
            return 0
        except PlaywrightTimeoutError:
            print("ERROR: 登录超时（5 分钟内未检测到跳转后台）。", file=sys.stderr)
            return 1
        finally:
            ctx.close()


def _format_inline_md(text: str) -> str:
    """Convert minimal inline Markdown (**bold**, `code`) to escaped HTML."""
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"\1", escaped)
    return escaped


def _markdown_to_editor_segments(md_text: str, md_dir: Path) -> list[tuple[str, str]]:
    """Split article Markdown (excluding H1 title) into ordered ('html'|'image', payload) segments."""
    segments: list[tuple[str, str]] = []
    html_parts: list[str] = []
    list_items: list[str] = []
    list_tag: str | None = None
    quote_lines: list[str] = []
    table_rows: list[list[str]] = []
    in_fence = False
    fence_char = ""
    fence_lines: list[str] = []
    skipped_h1 = False

    def _flush_list() -> None:
        nonlocal list_tag
        if list_items:
            tag = list_tag or "ul"
            html_parts.append(f"<{tag}>" + "".join(list_items) + f"</{tag}>")
            list_items.clear()
        list_tag = None

    def _flush_quote() -> None:
        if quote_lines:
            html_parts.append("<blockquote>" + "".join(f"<p>{q}</p>" for q in quote_lines) + "</blockquote>")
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
                html_parts.append(f"<blockquote>{body_html}</blockquote>")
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

    img_line_re = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
    caption_re = re.compile(r"^▲\s*(.+)$")
    fence_re = re.compile(r"^(`{3,}|~{3,})")
    ul_re = re.compile(r"^[-*]\s+(.+)$")
    ol_re = re.compile(r"^\d+[.)]\s+(.+)$")
    cleaned_md = re.sub(r"<!--.*?-->", "", md_text, flags=re.DOTALL)
    lines = cleaned_md.splitlines()
    i = 0
    while i < len(lines):
        raw_line = lines[i]
        line = raw_line.strip()
        i += 1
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
        if not skipped_h1 and re.match(r"^#\s+.+$", line):
            skipped_h1 = True
            continue
        img_m = img_line_re.match(line)
        if img_m:
            ref = img_m.group(2).strip()
            resolved = (md_dir / ref).resolve()
            caption = ""
            # Peek ahead (skipping optional blank lines) for a trailing '▲ ...' caption
            j = i
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines):
                cap_m = caption_re.match(lines[j].strip())
                if cap_m:
                    caption = cap_m.group(1).strip()
                    i = j + 1
            if resolved.exists():
                _flush_html()
                segments.append(("image", f"{resolved}\n{caption}" if caption else str(resolved)))
            continue
        heading_m = re.match(r"^(#{2,4})\s+(.+)$", line)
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
    return segments


def _focus_editor_end(page: Page) -> None:
    """Place caret at the end of Toutiao's ProseMirror editor."""
    page.evaluate(
        """() => {
            const ed = document.querySelector("div.ProseMirror");
            if (!ed) return;
            ed.focus();
            const range = document.createRange();
            range.selectNodeContents(ed);
            range.collapse(false);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
        }"""
    )


def _paste_html_chunk(page: Page, html_chunk: str) -> None:
    """Paste an HTML fragment into ProseMirror at the end of the document."""
    _focus_editor_end(page)
    plain_text = re.sub(r"</(?:p|h[1-6]|li|blockquote|ul|ol)[^>]*>", "\n", html_chunk, flags=re.IGNORECASE)
    plain_text = html.unescape(re.sub(r"<[^>]+>", "", plain_text)).strip()
    page.evaluate(
        """({ htmlStr, textStr }) => {
            const ed = document.querySelector("div.ProseMirror");
            if (!ed) return;
            const dt = new DataTransfer();
            dt.setData("text/html", htmlStr);
            dt.setData("text/plain", textStr);
            ed.dispatchEvent(new ClipboardEvent("paste", {
                clipboardData: dt,
                bubbles: true,
                cancelable: true,
            }));
        }""",
        {"htmlStr": html_chunk, "textStr": plain_text},
    )
    page.wait_for_timeout(350)


def _set_editor_image_caption(page: Page, caption: str) -> None:
    """Fill Toutiao's native image description textarea (<=50 chars) for the most recently inserted image."""
    text = re.sub(r"^▲\s*", "", (caption or "").strip())
    if not text:
        return
    text = text[:50]
    # Patchright locators skip textarea inside <mask contenteditable="false">, so target via evaluate + mouse.
    box = page.evaluate(
        """() => {
            const tas = document.querySelectorAll("div.ProseMirror textarea.pgc-img-caption-ipt");
            const ta = tas[tas.length - 1];
            if (!ta) return null;
            ta.scrollIntoView({ block: "center" });
            const r = ta.getBoundingClientRect();
            return { x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height };
        }"""
    )
    if not box or box["w"] <= 0 or box["h"] <= 0:
        return
    page.mouse.click(box["x"], box["y"])
    page.wait_for_timeout(150)
    page.keyboard.insert_text(text)
    page.wait_for_timeout(200)
    page.evaluate(
        """() => {
            const tas = document.querySelectorAll("div.ProseMirror textarea.pgc-img-caption-ipt");
            const ta = tas[tas.length - 1];
            if (!ta) return;
            ta.dispatchEvent(new Event("input", { bubbles: true }));
            ta.dispatchEvent(new Event("change", { bubbles: true }));
            ta.blur();
        }"""
    )
    page.wait_for_timeout(300)
    _focus_editor_end(page)


def _insert_editor_image(page: Page, img_path: Path, caption: str = "") -> bool:
    """Upload and insert one local image into ProseMirror via the toolbar image drawer."""
    _focus_editor_end(page)
    before_count = page.locator("div.ProseMirror img").count()
    img_btn = page.locator(".syl-toolbar-tool.image.static button").first
    img_btn.click(timeout=5000)
    page.wait_for_timeout(1500)

    fi = page.locator('.byte-drawer-wrapper:not(.ai-assistant-drawer) input[type="file"]').first
    fi.wait_for(state="attached", timeout=5000)
    fi.set_input_files(str(img_path))
    ok = _wait_and_click_drawer_confirm(page, timeout_iters=60)
    _close_stray_drawer(page)
    if not ok:
        return False

    for _ in range(15):
        if page.locator("div.ProseMirror img").count() > before_count:
            break
        page.wait_for_timeout(400)
    page.wait_for_timeout(500)
    inserted = page.locator("div.ProseMirror img").count() > before_count
    if inserted and caption:
        _set_editor_image_caption(page, caption)
    return inserted


def _collect_error_toasts(page: Page) -> list[str]:
    """Return any visible error/warning toast or form validation texts on the Toutiao editor page."""
    try:
        texts = page.evaluate(
            """() => Array.from(
                document.querySelectorAll('.byte-message, .byte-message-notice, .byte-form-item-message, [class*="error-tip"], [role="alert"]')
            ).map(el => (el.innerText || '').trim()).filter(Boolean)"""
        )
        bad_keywords = ("失败", "错误", "异常", "频繁", "受限", "拦截", "无法", "必填", "超过", "未登录", "过期")
        seen: list[str] = []
        for t in texts:
            if any(k in t for k in bad_keywords) and t not in seen:
                seen.append(t)
        return seen
    except Exception:
        return []


def _is_auth_api_error(record: dict | None) -> bool:
    """Return True when a captured /mp/agw/article/publish record indicates session expiration."""
    if not record:
        return False
    if record.get("http_status") in (401, 403):
        return True
    if record.get("err_no") in (4001, 10001):
        return True
    msg = str(record.get("message") or "")
    return any(k in msg for k in ("未登录", "登录失效", "登录过期", "重新登录"))


def _compact_cjk_spacing(text: str) -> str:
    """Collapse redundant whitespace and spaces between CJK and ASCII/digits."""
    s = re.sub(r"\s+", " ", text).strip()
    compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", s)
    compact = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", compact)
    return compact


def _fit_toutiao_title(title: str, limit: int = 30) -> str:
    """Compress >30-char titles into a natural <=30-char Toutiao title without mid-sentence truncation."""
    compact = _compact_cjk_spacing(title)
    if len(compact) <= limit:
        return compact
    stripped = _compact_cjk_spacing(re.sub(r"（[^）]*）|\([^)]*\)", "", compact))
    if 8 <= len(stripped) <= limit:
        return stripped
    base = stripped if len(stripped) >= 8 else compact
    clauses = [
        c.strip()
        for c in re.findall(r"[^？?！!：:｜|，,。；;]+[？?！!：:｜|，,。；;]?", base)
        if c.strip()
    ]
    if len(clauses) >= 2:
        candidates: list[str] = []
        for idxs in (
            list(range(1, len(clauses))),
            [0, len(clauses) - 1],
            list(range(len(clauses) - 1)),
            [len(clauses) - 1],
            [0],
        ):
            joined = "".join(clauses[i] for i in idxs).rstrip("，,、：:;； ")
            if 8 <= len(joined) <= limit:
                candidates.append(joined)
        if candidates:
            return max(candidates, key=len)
    trimmed = base[:limit].rstrip("，,、；;：:！？!? ")
    return trimmed or base[:limit]


def _attach_publish_api_tracker(page: Page) -> list[dict]:
    """Listen to /mp/agw/article/publish responses and record parsed JSON payloads."""
    records: list[dict] = []

    def _on_response(resp) -> None:
        if "/mp/agw/article/publish" not in resp.url:
            return
        try:
            data = resp.json()
        except Exception:
            return
        post_data = ""
        try:
            post_data = resp.request.post_data or ""
        except Exception:
            pass
        is_publish_submit = "save=1" in post_data
        records.append(
            {
                "http_status": resp.status,
                "code": data.get("code"),
                "err_no": data.get("err_no"),
                "message": data.get("message") or data.get("reason") or "",
                "pgc_id": (data.get("data") or {}).get("pgc_id") if isinstance(data.get("data"), dict) else None,
                "is_publish_submit": is_publish_submit,
            }
        )

    page.on("response", _on_response)
    return records


def _finalize_open_editor_page(
    page: Page,
    cover_paths: list[Path],
    settle_seconds: int = 10,
    publish: bool = True,
    screenshot_path: Path | None = None,
    api_records: list[dict] | None = None,
) -> dict:
    """Set triple covers, keep '头条首发' unchecked, check '引用AI', wait settle_seconds, and publish."""
    if api_records is None:
        api_records = _attach_publish_api_tracker(page)

    _dismiss_overlays(page)
    filled_covers = _set_triple_covers(page, cover_paths)
    page.wait_for_timeout(1500)

    # 0. 确保选择「投放广告赚收益」（Wechatsync 创建的草稿默认 article_ad_type=2 即不投放广告）
    ad_state = _ensure_radio_selected(page, "投放广告赚收益")
    # 1. 不勾选「头条首发」
    first_publish_state = _ensure_checkbox_state(page, "头条首发", desired=False)
    # 2. 作品声明勾选「引用AI」
    declaration_state = _ensure_checkbox_state(page, "引用AI", desired=True)

    if screenshot_path is not None:
        page.screenshot(path=str(screenshot_path), full_page=True)

    # 补好封面和声明后，在页面停留指定秒数（默认 10s）再点发布；使用 wait_for_timeout 保持事件循环活跃
    if settle_seconds > 0:
        print(f"封面与声明已就绪（填充封面 {filled_covers} 张），按要求页面停留 {settle_seconds} 秒...")
        page.wait_for_timeout(settle_seconds * 1000)

    toasts = _collect_error_toasts(page)
    last_err = next((r for r in reversed(api_records) if r.get("err_no") not in (0, None)), None)
    last_ok = next((r for r in reversed(api_records) if r.get("err_no") == 0), None)

    if "/auth/" in page.url or "login" in page.url.lower() or _is_auth_api_error(last_err):
        return {
            "status": "LOGIN_REQUIRED",
            "url": page.url,
            "api_error": last_err,
            "toasts": toasts,
            "message": "头条登录态已失效，请运行 --login 重新扫码登录。",
        }

    if not publish:
        if last_err and not last_ok:
            return {
                "status": "SAVE_FAILED",
                "url": page.url,
                "filled_covers": filled_covers,
                "first_publish": first_publish_state,
                "declaration_ai": declaration_state,
                "api_error": last_err,
                "toasts": toasts,
                "message": f"头条草稿自动保存失败（err_no={last_err.get('err_no')}: {last_err.get('message')}）",
            }
        return {
            "status": "DRAFT_FINALIZED",
            "url": page.url,
            "filled_covers": filled_covers,
            "first_publish": first_publish_state,
            "declaration_ai": declaration_state,
            "pgc_id": last_ok.get("pgc_id") if last_ok else None,
        }

    # If an earlier auto-save failed (e.g. transient 7050), trigger a minor title nudge to re-save draft before modal
    if last_err and (not last_ok or api_records.index(last_err) > api_records.index(last_ok)):
        try:
            save_draft_btn = page.locator('button:has-text("存草稿")').first
            if save_draft_btn.count() > 0 and save_draft_btn.is_visible(timeout=1000):
                save_draft_btn.click(timeout=3000)
                page.wait_for_timeout(2500)
        except Exception:
            pass

    _dismiss_overlays(page)
    preview_btn = page.locator('button:has-text("预览并发布")').first
    preview_btn.scroll_into_view_if_needed(timeout=5000)
    preview_btn.click(timeout=10000)
    page.wait_for_timeout(3000)

    # Handle pre-preview confirmation modal (e.g. "该文章选择了不投放广告，将不会产生广告收益")
    try:
        pre_clicked = page.evaluate(
            """() => {
                const b = Array.from(document.querySelectorAll('button')).filter(
                    e => ['确定', '确认'].includes((e.innerText || '').trim())
                         && !e.disabled
                         && e.offsetParent !== null
                         && !e.closest('.ai-assistant-drawer')
                ).pop();
                if (b) { b.click(); return true; }
                return false;
            }"""
        )
        if pre_clicked:
            page.wait_for_timeout(4000)
    except Exception:
        pass

    pre_submit_count = len(api_records)
    confirm_clicked = False
    for _ in range(16):
        try:
            clicked_pub = page.evaluate(
                """() => {
                    const b = Array.from(document.querySelectorAll('button')).filter(
                        e => (e.innerText || '').trim().includes('确认发布')
                             && !e.disabled
                             && !e.classList.contains('byte-btn-disabled')
                             && e.offsetParent !== null
                    ).pop();
                    if (b) { b.click(); return true; }
                    return false;
                }"""
            )
            if clicked_pub:
                confirm_clicked = True
                break
        except Exception:
            pass
        page.wait_for_timeout(500)
    if not confirm_clicked:
        modal_pub = page.locator('.byte-modal-wrapper button:has-text("发布"), .byte-drawer-wrapper:not(.ai-assistant-drawer) button:has-text("发布")').last
        if modal_pub.count() > 0 and modal_pub.is_visible(timeout=2000):
            modal_pub.click(timeout=10000)
            confirm_clicked = True
    page.wait_for_timeout(2000)

    # Handle optional secondary confirmation modal (e.g. "不投放广告" second prompt)
    try:
        sec_clicked = page.evaluate(
            """() => {
                const b = Array.from(document.querySelectorAll('button')).filter(
                    e => ['确定', '确认'].includes((e.innerText || '').trim())
                         && !e.disabled
                         && e.offsetParent !== null
                         && !e.closest('.ai-assistant-drawer')
                ).pop();
                if (b) { b.click(); return true; }
                return false;
            }"""
        )
        if sec_clicked:
            page.wait_for_timeout(2000)
    except Exception:
        pass

    # Wait up to 10s for redirect away from /graphic/publish or a clean publish response
    for _ in range(20):
        if "/graphic/publish" not in page.url:
            break
        page.wait_for_timeout(500)

    if screenshot_path is not None:
        post_shot = screenshot_path.with_name(screenshot_path.stem + "-after" + screenshot_path.suffix)
        page.screenshot(path=str(post_shot), full_page=True)

    toasts = _collect_error_toasts(page)
    post_records = api_records[pre_submit_count:]
    any_err = next((r for r in reversed(api_records) if r.get("err_no") not in (0, None)), None)
    submit_ok = next(
        (r for r in reversed(post_records) if r.get("err_no") == 0 and r.get("pgc_id") not in (None, "", "0")),
        None,
    )
    redirected = "/graphic/publish" not in page.url

    if "/auth/" in page.url or "login" in page.url.lower() or _is_auth_api_error(any_err):
        return {
            "status": "LOGIN_REQUIRED",
            "url": page.url,
            "filled_covers": filled_covers,
            "first_publish": first_publish_state,
            "declaration_ai": declaration_state,
            "api_error": any_err,
            "toasts": toasts,
            "message": "头条登录态已失效，请运行 --login 重新扫码登录。",
        }

    if not redirected and not submit_ok:
        reason_parts = []
        if not confirm_clicked:
            reason_parts.append("「确认发布」按钮处于禁用状态未能点击（通常因草稿保存失败）")
        if any_err:
            reason_parts.append(f"接口返回 err_no={any_err.get('err_no')} ({any_err.get('message')})")
        if toasts:
            reason_parts.append(f"页面提示：{', '.join(toasts)}")
        if not reason_parts:
            reason_parts.append(f"点击发布后页面未跳转且未收到成功响应（当前 URL: {page.url}）")
        return {
            "status": "PUBLISH_FAILED",
            "url": page.url,
            "filled_covers": filled_covers,
            "first_publish": first_publish_state,
            "declaration_ai": declaration_state,
            "confirm_clicked": confirm_clicked,
            "api_error": any_err,
            "toasts": toasts,
            "message": "；".join(reason_parts),
        }

    return {
        "status": "PUBLISHED",
        "url": page.url,
        "filled_covers": filled_covers,
        "first_publish": first_publish_state,
        "declaration_ai": declaration_state,
        "pgc_id": submit_ok.get("pgc_id") if submit_ok else None,
    }


def _close_persistent_browser_bounded(pw, ctx, profile_dir: Path, timeout_sec: float = 6.0) -> None:
    """Close Playwright persistent context with a bounded timeout so Chrome hang never stalls Phase 5 for 600s."""
    def _do_close() -> None:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass

    t = threading.Thread(target=_do_close, daemon=True)
    t.start()
    t.join(timeout=timeout_sec)
    if t.is_alive():
        pattern = f"--user-data-dir={profile_dir}"
        try:
            subprocess.run(["pkill", "-TERM", "-f", pattern], capture_output=True, timeout=5)
            time.sleep(0.8)
            subprocess.run(["pkill", "-KILL", "-f", pattern], capture_output=True, timeout=5)
        except Exception:
            pass
        t.join(timeout=2.0)


def _open_authorized_editor(
    p,
    target_url: str,
    profile_dir: Path,
    headless: bool,
):
    """Launch persistent Chrome context and navigate to target Toutiao editor URL."""
    ctx = _launch_persistent_chrome(p, profile_dir, headless=headless, viewport={"width": 1360, "height": 900})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(3000)
    return ctx, page


def _write_early_receipt(receipt_path: Path | None, result: dict) -> None:
    """Persist receipt immediately after publish succeeds, before ctx.close() can hang."""
    if receipt_path is None or result.get("status") not in ("PUBLISHED", "DRAFT_FINALIZED"):
        return
    try:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": "SUCCESS" if result.get("status") == "PUBLISHED" else result.get("status"),
            "url": result.get("url", ""),
            "pgc_id": result.get("pgc_id"),
            "finalize": result,
            "early_receipt": True,
        }
        receipt_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def _maybe_post_self_comment(
    page: Page,
    result: dict,
    *,
    publish: bool,
    self_comment: str,
    self_comment_source: str,
    comment_timeout: int,
    comment_poll_interval: int,
    receipt_path: Path | None,
    fallback_url: str = "",
) -> None:
    """After Toutiao publish succeeds, poll up to comment_timeout for approval and post a self-comment."""
    if not publish or result.get("status") != "PUBLISHED" or not (self_comment or "").strip():
        return
    pgc_id = result.get("pgc_id")
    if not pgc_id and fallback_url:
        m = re.search(r"pgc_id=(\d+)", fallback_url)
        if m:
            pgc_id = m.group(1)
            result["pgc_id"] = pgc_id
    try:
        import self_comment as _self_comment

        comment_res = _self_comment.post_toutiao_self_comment(
            page,
            str(pgc_id or ""),
            self_comment,
            source=self_comment_source or "auto_generated",
            max_wait_seconds=max(0, comment_timeout),
            poll_interval=max(1, comment_poll_interval),
        )
    except Exception as exc:
        comment_res = {
            "status": "FAILED",
            "pgc_id": str(pgc_id or ""),
            "comment": self_comment,
            "message": str(exc),
        }
    result["self_comment"] = comment_res
    _write_early_receipt(receipt_path, result)


def finalize_draft(
    draft_url: str,
    cover_paths: list[Path],
    profile_dir: Path,
    settle_seconds: int = 10,
    publish: bool = True,
    headless: bool = False,
    screenshot_path: Path | None = None,
    receipt_path: Path | None = None,
    self_comment: str = "",
    self_comment_source: str = "",
    comment_timeout: int = 300,
    comment_poll_interval: int = 15,
) -> dict:
    """Open draft URL, set triple covers, keep '头条首发' unchecked, check '引用AI', wait 10s, and publish."""
    if not profile_dir.exists():
        return {
            "status": "LOGIN_REQUIRED",
            "message": f"未找到头条 Playwright 登录态目录：{profile_dir}，请先运行 --login 扫码登录一次。",
        }

    p = sync_playwright().start()
    ctx = None
    try:
        ctx, page = _open_authorized_editor(p, draft_url, profile_dir, headless)
        if "/auth/" in page.url or "login" in page.url.lower():
            return {
                "status": "LOGIN_REQUIRED",
                "url": page.url,
                "message": "头条登录态已过期或未登录，请运行 --login 重新扫码登录。",
            }

        api_records = _attach_publish_api_tracker(page)
        _dismiss_overlays(page)
        page.wait_for_selector('[contenteditable="true"]', timeout=15000)
        page.wait_for_timeout(1000)
        result = _finalize_open_editor_page(
            page=page,
            cover_paths=cover_paths,
            settle_seconds=settle_seconds,
            publish=publish,
            screenshot_path=screenshot_path,
            api_records=api_records,
        )
        _write_early_receipt(receipt_path, result)
        _maybe_post_self_comment(
            page,
            result,
            publish=publish,
            self_comment=self_comment,
            self_comment_source=self_comment_source,
            comment_timeout=comment_timeout,
            comment_poll_interval=comment_poll_interval,
            receipt_path=receipt_path,
            fallback_url=draft_url,
        )
        return result
    finally:
        _close_persistent_browser_bounded(p, ctx, profile_dir)


def publish_from_markdown(
    md_path: Path,
    title: str,
    cover_paths: list[Path],
    profile_dir: Path,
    settle_seconds: int = 10,
    publish: bool = True,
    headless: bool = False,
    screenshot_path: Path | None = None,
    receipt_path: Path | None = None,
    self_comment: str = "",
    self_comment_source: str = "",
    comment_timeout: int = 300,
    comment_poll_interval: int = 15,
) -> dict:
    """Create a fresh Toutiao article directly in Playwright from Markdown, upload images, and publish."""
    if not profile_dir.exists():
        return {
            "status": "LOGIN_REQUIRED",
            "message": f"未找到头条 Playwright 登录态目录：{profile_dir}，请先运行 --login 扫码登录一次。",
        }

    md_text = md_path.read_text(encoding="utf-8")
    segments = _markdown_to_editor_segments(md_text, md_path.parent)

    p = sync_playwright().start()
    ctx = None
    try:
        ctx, page = _open_authorized_editor(p, PUBLISH_URL, profile_dir, headless)
        if "/auth/" in page.url or "login" in page.url.lower():
            return {
                "status": "LOGIN_REQUIRED",
                "url": page.url,
                "message": "头条登录态已过期或未登录，请运行 --login 重新扫码登录。",
            }

        api_records = _attach_publish_api_tracker(page)
        _dismiss_overlays(page)
        page.wait_for_selector("div.ProseMirror", timeout=15000)
        page.wait_for_timeout(1000)

        fitted_title = _fit_toutiao_title(title, limit=30)
        title_box = page.locator('textarea[placeholder*="请输入文章标题"]').first
        title_box.click(timeout=5000)
        title_box.fill(fitted_title)
        # Trigger real keyboard events so React/bdms register natural input activity
        page.keyboard.press("End")
        page.keyboard.type(" ")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(500)

        page.locator("div.ProseMirror").first.click(timeout=5000)
        page.wait_for_timeout(300)

        uploaded_images = 0
        for kind, payload in segments:
            if kind == "html":
                _paste_html_chunk(page, payload)
            elif kind == "image":
                if "\n" in payload:
                    img_str, caption = payload.split("\n", 1)
                else:
                    img_str, caption = payload, ""
                if _insert_editor_image(page, Path(img_str), caption=caption):
                    uploaded_images += 1
                else:
                    return {
                        "status": "IMAGE_UPLOAD_FAILED",
                        "url": page.url,
                        "message": f"正文图片上传失败：{img_str}",
                    }

        page.wait_for_timeout(1500)
        result = _finalize_open_editor_page(
            page=page,
            cover_paths=cover_paths,
            settle_seconds=settle_seconds,
            publish=publish,
            screenshot_path=screenshot_path,
            api_records=api_records,
        )
        result["uploaded_body_images"] = uploaded_images
        result["mode"] = "playwright_direct"
        _write_early_receipt(receipt_path, result)
        _maybe_post_self_comment(
            page,
            result,
            publish=publish,
            self_comment=self_comment,
            self_comment_source=self_comment_source,
            comment_timeout=comment_timeout,
            comment_poll_interval=comment_poll_interval,
            receipt_path=receipt_path,
        )
        return result
    finally:
        _close_persistent_browser_bounded(p, ctx, profile_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Finalize Toutiao draft covers, declaration, 10s settle, and publish.")
    parser.add_argument("--login", action="store_true", help="Open Chrome for one-time Toutiao QR login.")
    parser.add_argument("--draft-url", default=None, help="Toutiao draft URL (?pgc_id=...).")
    parser.add_argument("--md", type=Path, default=None, help="Directly publish a local Markdown file via Playwright.")
    parser.add_argument("--title", default=None, help="Optional title override when using --md.")
    parser.add_argument("--covers", nargs="*", default=[], help="Cover image paths (3 images for triple cover).")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument("--settle-seconds", type=int, default=10, help="Seconds to wait after setting covers before publish (default: 10).")
    parser.add_argument("--draft-only", action="store_true", help="Set covers and declaration, wait 10s, but do not click Publish.")
    parser.add_argument("--self-comment", default="", help="Optional self-comment text to post after approval.")
    parser.add_argument("--comment-timeout", type=int, default=300, help="Max seconds to poll Toutiao review status before commenting (default: 300).")
    parser.add_argument("--headless", action="store_true", help="Run Chrome headlessly.")
    parser.add_argument("--screenshot", type=Path, default=None, help="Optional full-page screenshot path before publish.")
    args = parser.parse_args()

    if _needs_patchright_delegation():
        proc = subprocess.run([str(SAU_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])
        return proc.returncode

    if args.login:
        return run_login(args.profile_dir)

    cover_paths = [Path(p).resolve() for p in args.covers if Path(p).exists()]
    if args.md:
        md_path = args.md.resolve()
        title = (args.title or "").strip()
        if not title:
            for line in md_path.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^#\s+(.+)$", line.strip())
                if m:
                    title = m.group(1).strip()
                    break
        result = publish_from_markdown(
            md_path=md_path,
            title=title or md_path.stem,
            cover_paths=cover_paths,
            profile_dir=args.profile_dir,
            settle_seconds=args.settle_seconds,
            publish=not args.draft_only,
            headless=args.headless,
            screenshot_path=args.screenshot,
            self_comment=args.self_comment,
            self_comment_source="override" if args.self_comment else "",
            comment_timeout=args.comment_timeout,
        )
    elif args.draft_url:
        result = finalize_draft(
            draft_url=args.draft_url,
            cover_paths=cover_paths,
            profile_dir=args.profile_dir,
            settle_seconds=args.settle_seconds,
            publish=not args.draft_only,
            headless=args.headless,
            screenshot_path=args.screenshot,
            self_comment=args.self_comment,
            self_comment_source="override" if args.self_comment else "",
            comment_timeout=args.comment_timeout,
        )
    else:
        print("ERROR: Must pass --draft-url, --md, or --login.", file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") == "LOGIN_REQUIRED":
        return 2
    if result.get("status") in ("PUBLISHED", "DRAFT_FINALIZED"):
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
