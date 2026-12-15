#!/usr/bin/env python3
"""Publish a finished Markdown article to Douyin Long-Article Editor (creator.douyin.com)."""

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
DEFAULT_MUSIC_TAB = "热门榜"
DEFAULT_MUSIC_QUERY = ""
ARTICLE_NEW_URL = (
    "https://creator.douyin.com/creator-micro/content/post/article"
    "?enter_from=publish_page&media_type=article&type=new"
)
MANAGE_URL_SUBSTR = "creator-micro/content/manage"

IMAGE_MD_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
HEADING_RE = re.compile(r"^(#{2,4})\s+(.+)$")


def _resolve_cookie_file(account: str) -> Path:
    return SAU_DIR / "cookies" / f"douyin_{account}.json"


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


def _compact_cjk_spacing(text: str) -> str:
    """Collapse redundant whitespace and spaces between CJK and ASCII/digits."""
    s = re.sub(r"\s+", " ", text).strip()
    compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", s)
    compact = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", compact)
    return compact


def _generate_douyin_short_title(text: str, limit: int = 30) -> str:
    """Compress a >30-char H1 title into a natural <=30-char Douyin title at publish time."""
    compact = _compact_cjk_spacing(text)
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
    return _trim_to_limit(base, limit)


def _fit_title_strict(text: str, limit: int = 30, *, auto_shorten: bool = False) -> str:
    """Fit title within Douyin's limit; auto-compress H1 when auto_shorten=True."""
    compact = _compact_cjk_spacing(text)
    if len(compact) <= limit:
        return compact
    if auto_shorten:
        return _generate_douyin_short_title(compact, limit)
    raise ValueError(
        f"TITLE_TOO_LONG: Douyin title exceeds {limit} chars ({len(compact)} chars): {compact!r}. "
        f"Do not truncate mid-sentence; shorten the H1 title or pass --title <= {limit} chars."
    )


def _trim_to_limit(text: str, limit: int) -> str:
    """Fit summary text within Douyin's character limit without awkward spacing around ASCII."""
    s = re.sub(r"\s+", " ", text).strip()
    if len(s) <= limit:
        return s
    compact = _compact_cjk_spacing(s)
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


def parse_article_for_douyin(
    md_path: Path,
    title_override: str = "",
    summary_override: str = "",
) -> dict[str, Any]:
    """Parse Markdown article into Douyin title, summary, tags, ordered HTML/image segments, and local images."""
    raw = md_path.read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    lines = raw.splitlines()
    md_dir = md_path.parent

    # 1. Extract H1 title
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

    # 2. Extract trailing #hashtags line (e.g. "#AI技巧 #防坑指南 ...")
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

    # 3. Build ordered ('html' | 'image', payload) segments
    segments: list[tuple[str, str]] = []
    html_parts: list[str] = []
    list_items: list[str] = []
    quote_lines: list[str] = []
    image_paths: list[Path] = []
    missing_images: list[str] = []
    first_plain_para = ""

    def _flush_list() -> None:
        if list_items:
            html_parts.append("<ul>" + "".join(list_items) + "</ul>")
            list_items.clear()

    def _flush_quote() -> None:
        if quote_lines:
            html_parts.append("<blockquote>" + "".join(f"<p>{q}</p>" for q in quote_lines) + "</blockquote>")
            quote_lines.clear()

    def _flush_html() -> None:
        _flush_list()
        _flush_quote()
        if html_parts:
            segments.append(("html", "".join(html_parts)))
            html_parts.clear()

    for idx, raw_line in enumerate(lines):
        if idx in (h1_idx, tags_line_idx):
            continue
        line = raw_line.strip()
        if not line:
            _flush_list()
            _flush_quote()
            continue

        img_m = IMAGE_MD_RE.match(line)
        if img_m:
            ref = img_m.group(2).strip()
            if ref.startswith(("http://", "https://", "data:")):
                continue
            resolved = (md_dir / ref).resolve()
            if not resolved.is_file():
                missing_images.append(ref)
                continue
            _flush_html()
            image_paths.append(resolved)
            segments.append(("image", str(resolved)))
            continue

        heading_m = HEADING_RE.match(line)
        if heading_m:
            _flush_list()
            _flush_quote()
            html_parts.append(f"<h2>{_format_inline_md(heading_m.group(2).strip())}</h2>")
            continue

        if line.startswith(">"):
            _flush_list()
            q_body = re.sub(r"^>\s*", "", line)
            if q_body:
                quote_lines.append(_format_inline_md(q_body))
            continue

        _flush_quote()
        list_m = re.match(r"^[-*]\s+(.+)$", line)
        if list_m:
            list_items.append(f"<li><p>{_format_inline_md(list_m.group(1).strip())}</p></li>")
            continue

        _flush_list()
        if re.match(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容", line):
            html_parts.append(f'<p style="font-size:12px;color:#9ca3af;"><small>{_format_inline_md(line)}</small></p>')
        else:
            if not first_plain_para and not line.startswith("▲"):
                first_plain_para = _strip_inline_plain(line)
            html_parts.append(f"<p>{_format_inline_md(line)}</p>")

    _flush_html()

    final_title = _fit_title_strict(
        title_override or raw_title,
        30,
        auto_shorten=not bool(title_override),
    )
    raw_summary = summary_override or re.split(r"[。！？!?]", first_plain_para)[0] or final_title
    final_summary = _trim_to_limit(raw_summary, 30)

    return {
        "title": final_title,
        "full_title": raw_title,
        "summary": final_summary,
        "tags": tags[:5],
        "segments": segments,
        "image_paths": [str(p) for p in image_paths],
        "missing_images": missing_images,
        "body_chars": sum(len(re.sub(r"<[^>]+>", "", val)) for kind, val in segments if kind == "html"),
    }


def _launch_browser(pw, headless: bool):
    return pw.chromium.launch(
        headless=headless,
        channel="chromium",
        args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
    )


def _is_logged_in_url(url: str) -> bool:
    return "creator.douyin.com/creator-micro" in url


def _run_check(account: str, headless: bool) -> int:
    from patchright.sync_api import sync_playwright

    cookie_file = _resolve_cookie_file(account)
    if not cookie_file.is_file():
        print(f"INVALID: cookie file not found: {cookie_file}", file=sys.stderr)
        return 2

    with sync_playwright() as pw:
        browser = _launch_browser(pw, headless=headless)
        ctx = browser.new_context(storage_state=str(cookie_file), viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        try:
            page.goto(ARTICLE_NEW_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)
            if _is_logged_in_url(page.url) and page.locator('input[placeholder*="请输入文章标题"]').count() > 0:
                ctx.storage_state(path=str(cookie_file))
                print(json.dumps({"status": "VALID", "account": account, "url": page.url}, ensure_ascii=False))
                return 0
            print(f"LOGIN_REQUIRED: Douyin session expired or article editor inaccessible ({page.url})", file=sys.stderr)
            return 2
        finally:
            ctx.close()
            browser.close()


def _run_login(account: str) -> int:
    from patchright.sync_api import sync_playwright

    cookie_file = _resolve_cookie_file(account)
    cookie_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"启动浏览器登录抖音创作者中心（账号 {account}），请在弹出窗口扫码登录（最多等待 5 分钟）...")
    with sync_playwright() as pw:
        browser = _launch_browser(pw, headless=False)
        ctx = browser.new_context(
            storage_state=str(cookie_file) if cookie_file.is_file() else None,
            viewport={"width": 1440, "height": 900},
        )
        page = ctx.new_page()
        try:
            page.goto("https://creator.douyin.com/", wait_until="domcontentloaded", timeout=60000)
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                if _is_logged_in_url(page.url):
                    page.wait_for_timeout(2000)
                    ctx.storage_state(path=str(cookie_file))
                    print(f"登录成功！Cookie 已保存至：{cookie_file}")
                    return 0
                page.wait_for_timeout(1500)
            print("ERROR: 登录超时（5 分钟内未检测到进入创作者后台）。", file=sys.stderr)
            return 1
        finally:
            ctx.close()
            browser.close()


def _focus_editor_end(page) -> None:
    page.evaluate(
        """() => {
            const ed = document.querySelector('div.tiptap.ProseMirror[contenteditable="true"]');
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


def _paste_html_chunk(page, html_chunk: str) -> None:
    _focus_editor_end(page)
    plain_text = re.sub(r"<[^>]+>", "", html_chunk)
    page.evaluate(
        """({ htmlStr, textStr }) => {
            const ed = document.querySelector('div.tiptap.ProseMirror[contenteditable="true"]');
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


def _dismiss_popovers(page) -> None:
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    page.wait_for_timeout(200)


def _insert_body_image(page, img_path: str) -> bool:
    """Click the Tiptap toolbar image button, upload image in modal, confirm crop, and verify insertion."""
    print(f"  -> 插入正文图片: {Path(img_path).name}", flush=True)
    _focus_editor_end(page)
    before_count = page.locator('div.tiptap.ProseMirror[contenteditable="true"] img').count()

    # Toolbar index 7 is the image icon in .menu-DA6h3d
    toolbar_items = page.locator('[class*="menu-DA6h3d"] > div')
    if toolbar_items.count() <= 7:
        raise RuntimeError("未找到抖音长文章编辑器工具栏插图按钮")
    img_icon = toolbar_items.nth(7)
    img_icon.scroll_into_view_if_needed(timeout=3000)
    img_icon.click(timeout=5000)
    page.wait_for_timeout(800)

    upload_area = page.locator('.modal-mUQ28V .body-Nd_aET').first
    upload_area.wait_for(state="visible", timeout=8000)
    page.wait_for_timeout(400)
    with page.expect_file_chooser(timeout=8000) as fc_info:
        upload_area.click(timeout=5000)
    fc_info.value.set_files(img_path)

    # Confirm in the crop modal (.cropModal-cQxIf3 inside .semi-portal)
    confirm_btn = None
    for _ in range(30):
        cand = page.locator('.semi-portal button:has-text("确定")')
        for idx in range(cand.count()):
            b = cand.nth(idx)
            if b.is_visible():
                confirm_btn = b
                break
        if confirm_btn is not None:
            break
        page.wait_for_timeout(500)
    if confirm_btn is None:
        portals = page.evaluate(
            "() => Array.from(document.querySelectorAll('.semi-portal')).map(e => e.innerText.trim())"
        )
        raise RuntimeError(f"正文插图裁剪弹窗未出现确定按钮; portals={portals}")
    page.wait_for_timeout(500)
    confirm_btn.click(timeout=5000)

    # Wait until modal closes and <img> appears in ProseMirror
    for _ in range(40):
        cur_count = page.locator('div.tiptap.ProseMirror[contenteditable="true"] img').count()
        modal_open = page.locator('[class*="cropModal"], .modal-mUQ28V').count() > 0
        if cur_count > before_count and not modal_open:
            break
        page.wait_for_timeout(500)

    page.wait_for_timeout(800)
    after_count = page.locator('div.tiptap.ProseMirror[contenteditable="true"] img').count()
    _focus_editor_end(page)
    return after_count > before_count


def _upload_head_image(page, img_path: str) -> bool:
    """Upload optional 文章头图 and confirm crop dialog."""
    print(f"  -> 上传文章头图: {Path(img_path).name}", flush=True)
    trigger = page.get_by_text("点击上传图片", exact=True).first
    if trigger.count() == 0 or not trigger.is_visible(timeout=2000):
        return False
    trigger.scroll_into_view_if_needed(timeout=3000)
    with page.expect_file_chooser(timeout=8000) as fc_info:
        trigger.click(timeout=5000)
    fc_info.value.set_files(img_path)

    confirm_btn = None
    for _ in range(30):
        cand = page.locator('.semi-portal button:has-text("确定")')
        for idx in range(cand.count()):
            b = cand.nth(idx)
            if b.is_visible():
                confirm_btn = b
                break
        if confirm_btn is not None:
            break
        page.wait_for_timeout(500)
    if confirm_btn is None:
        raise RuntimeError("文章头图裁剪弹窗未出现确定按钮")
    page.wait_for_timeout(500)
    confirm_btn.click(timeout=5000)
    for _ in range(25):
        if page.locator('[class*="cropModal"], .semi-modal:has-text("图片编辑")').count() == 0:
            break
        page.wait_for_timeout(400)
    page.wait_for_timeout(500)
    return True


def _upload_cover_image(page, img_path: str) -> bool:
    """Upload required 封面设置 image and click 完成 in the cover editor overlay."""
    print(f"  -> 上传封面图: {Path(img_path).name}", flush=True)
    trigger = page.get_by_text("点击上传封面图", exact=True).first
    trigger.scroll_into_view_if_needed(timeout=3000)
    with page.expect_file_chooser(timeout=8000) as fc_info:
        trigger.click(timeout=5000)
    fc_info.value.set_files(img_path)

    complete_btn = None
    for _ in range(30):
        cand = page.locator('button[class*="completeButton"], [class*="modalOverlay"] button:has-text("完成"), .semi-portal button:has-text("确定")')
        for idx in range(cand.count()):
            b = cand.nth(idx)
            if b.is_visible():
                complete_btn = b
                break
        if complete_btn is not None:
            break
        page.wait_for_timeout(500)
    if complete_btn is None:
        overlays = page.evaluate(
            "() => Array.from(document.querySelectorAll('[class*=\"modalOverlay\"], .semi-portal')).map(e => e.innerText.trim())"
        )
        raise RuntimeError(f"封面编辑弹窗未出现完成按钮; overlays={overlays}")
    page.wait_for_timeout(800)
    complete_btn.click(timeout=5000)
    for _ in range(25):
        if page.locator('[class*="modalOverlay"]').count() == 0:
            break
        page.wait_for_timeout(400)
    page.wait_for_timeout(500)
    return True


def _add_topics(page, tags: list[str]) -> list[str]:
    """Open 添加话题 modal and select up to 5 matching topics."""
    if not tags:
        return []
    print(f"  -> 添加话题: {tags[:5]}", flush=True)
    trigger = page.get_by_text("点击添加话题", exact=True).first
    if trigger.count() == 0 or not trigger.is_visible(timeout=2000):
        return []
    trigger.scroll_into_view_if_needed(timeout=3000)
    trigger.click(timeout=5000)

    inp = page.locator('input[placeholder="搜索或输入你想添加的话题"]').first
    inp.wait_for(state="visible", timeout=8000)
    modal = page.locator('[class*="topicsModal"]').first

    added: list[str] = []
    for tag in tags[:5]:
        inp.fill("")
        inp.fill(tag)
        page.wait_for_timeout(1200)
        items = modal.locator('[class*="dropdownItem-"]')
        picked = False
        for _ in range(8):
            if items.count() > 0:
                items.first.click(timeout=3000)
                added.append(tag)
                picked = True
                page.wait_for_timeout(400)
                break
            page.wait_for_timeout(400)
        if not picked:
            inp.fill("")

    confirm_btn = modal.locator('button[class*="confirmButton"]').first
    if confirm_btn.is_visible(timeout=2000) and added:
        confirm_btn.click(timeout=5000)
    else:
        close_icon = modal.locator('[class*="closeIcon"]').first
        if close_icon.is_visible(timeout=1500):
            close_icon.click(timeout=3000)
        else:
            page.keyboard.press("Escape")

    for _ in range(15):
        if not inp.is_visible():
            break
        page.wait_for_timeout(300)
    return added


def _select_music(
    page,
    music_query: str = DEFAULT_MUSIC_QUERY,
    music_tab: str = DEFAULT_MUSIC_TAB,
    music_index: int = 0,
) -> dict[str, str] | None:
    """Open 选择音乐 drawer, search or pick a tab, hover a track, and click 使用."""
    trigger = page.get_by_text("选择音乐", exact=True).first
    if trigger.count() == 0 or not trigger.is_visible(timeout=2000):
        print("  -> 未找到选择音乐入口，跳过配乐", flush=True)
        return None

    print(
        f"  -> 选择配乐 (tab={music_tab or '-'}, query={music_query or '-'}, index={music_index})",
        flush=True,
    )
    trigger.scroll_into_view_if_needed(timeout=3000)
    trigger.click(timeout=5000)

    sheet = page.locator(".semi-sidesheet").first
    sheet.wait_for(state="visible", timeout=8000)
    page.wait_for_timeout(1200)

    def _wait_cards(timeout_steps: int = 12) -> int:
        cards = sheet.locator('[class*="card-wrapper"]')
        for _ in range(timeout_steps):
            if cards.count() > 0:
                return cards.count()
            page.wait_for_timeout(300)
        return 0

    def _switch_tab(tab_name: str) -> int:
        tab = sheet.locator(f'[role="tab"]:has-text("{tab_name}")').first
        if tab.count() > 0:
            tab.scroll_into_view_if_needed(timeout=3000)
            tab.click(timeout=3000)
            page.wait_for_timeout(1200)
            return _wait_cards()
        return 0

    card_count = 0
    if music_tab:
        card_count = _switch_tab(music_tab)
    elif music_query:
        search_inp = sheet.locator('input[placeholder="搜索音乐"]').first
        if search_inp.count() > 0 and search_inp.is_visible(timeout=2000):
            search_inp.click(timeout=3000)
            search_inp.fill(music_query)
            page.keyboard.press("Enter")
            page.wait_for_timeout(1500)
            card_count = _wait_cards()

    if card_count == 0:
        # Clear failed search if any, then fall back to 热门榜 / 推荐 tab
        search_inp = sheet.locator('input[placeholder="搜索音乐"]').first
        if search_inp.count() > 0:
            try:
                search_inp.fill("")
                page.keyboard.press("Enter")
                page.wait_for_timeout(1000)
            except Exception:
                pass
        for fallback_tab in ("热门榜", "推荐"):
            card_count = _switch_tab(fallback_tab)
            if card_count > 0:
                break
        if card_count == 0:
            card_count = _wait_cards()

    if card_count == 0:
        close_btn = sheet.locator(".semi-sidesheet-close").first
        if close_btn.count() > 0 and close_btn.is_visible(timeout=1500):
            close_btn.click(timeout=3000)
        raise RuntimeError("选择音乐抽屉未加载出可用曲目")

    pick_idx = max(0, min(music_index, card_count - 1))
    card = sheet.locator('[class*="card-wrapper"]').nth(pick_idx)
    card.scroll_into_view_if_needed(timeout=3000)
    page.wait_for_timeout(300)

    song_info = card.evaluate(
        """el => ({
            name: (el.querySelector('[class*="song-name"]')?.innerText || '').trim(),
            author: (el.querySelector('[class*="song-author"]')?.innerText || '').trim(),
            duration: (el.querySelector('[class*="song-duration"]')?.innerText || '').trim(),
        })"""
    )

    card.hover(timeout=3000)
    page.wait_for_timeout(300)
    apply_btn = card.locator('button[class*="apply-btn"], button:has-text("使用")').first
    apply_btn.wait_for(state="visible", timeout=3000)
    apply_btn.click(timeout=5000)

    for _ in range(20):
        if page.locator(".semi-sidesheet").count() == 0:
            break
        page.wait_for_timeout(300)
    page.wait_for_timeout(500)

    if page.get_by_text("修改音乐", exact=True).count() == 0:
        raise RuntimeError(f"点击使用配乐后页面未显示已选音乐: {song_info}")

    print(f"  -> 已选配乐: {song_info.get('name', '')} ({song_info.get('duration', '')})", flush=True)
    return song_info


def _set_visibility(page, visibility: str) -> None:
    if visibility == "公开":
        return
    lbl = page.locator(f'label:has-text("{visibility}")').first
    if lbl.count() > 0 and lbl.is_visible(timeout=2000):
        lbl.scroll_into_view_if_needed(timeout=2000)
        lbl.click(timeout=3000)
        page.wait_for_timeout(300)


def _collect_error_toasts(page) -> list[str]:
    try:
        texts = page.evaluate(
            """() => Array.from(
                document.querySelectorAll('.semi-toast-content, .semi-notification-notice, [role="alert"]')
            ).map(el => (el.innerText || '').trim()).filter(Boolean)"""
        )
        bad_kw = ("失败", "错误", "异常", "请上传", "请填写", "不能为空", "超限", "频繁")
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
    cover_path = payload["cover_path"]
    head_image_path = payload.get("head_image_path") or ""
    music_enabled = bool(payload.get("music_enabled", True))
    music_query = str(payload.get("music_query", DEFAULT_MUSIC_QUERY))
    music_tab = str(payload.get("music_tab", "" if music_query else DEFAULT_MUSIC_TAB))
    music_index = int(payload.get("music_index", 0))
    visibility = payload.get("visibility", "公开")

    result: dict[str, Any] = {
        "platform": "douyin_article",
        "status": "FAILED",
        "account": account,
        "md": str(md_path),
        "title": payload["title"],
        "summary": payload["summary"],
        "tags": payload["tags"],
        "cover": cover_path,
        "head_image": head_image_path or None,
        "music": None,
        "visibility": visibility,
        "draft_only": draft_only,
        "inserted_body_images": 0,
        "added_topics": [],
        "url": ARTICLE_NEW_URL,
        "published_at": None,
    }

    if not cookie_file.is_file():
        result["status"] = "LOGIN_REQUIRED"
        result["message"] = f"Douyin cookie not found: {cookie_file}"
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
        ctx = browser.new_context(storage_state=str(cookie_file), viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(45000)
        try:
            page.goto(ARTICLE_NEW_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)

            if not _is_logged_in_url(page.url) or page.locator('input[placeholder*="请输入文章标题"]').count() == 0:
                result["status"] = "LOGIN_REQUIRED"
                result["url"] = page.url
                result["message"] = "抖音登录态失效或未进入长文章编辑页"
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(
                    f"LOGIN_REQUIRED: Session expired ({page.url}).\n"
                    f"Run: /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
                    f"{Path(__file__).resolve()} --login --account {account}",
                    file=sys.stderr,
                )
                return 2

            _dismiss_popovers(page)

            # 1. Title & Summary
            title_inp = page.locator('input[placeholder*="请输入文章标题"]').first
            title_inp.click(timeout=5000)
            title_inp.fill(payload["title"])

            summary_inp = page.locator('input[placeholder*="添加内容摘要"]').first
            if summary_inp.count() > 0 and summary_inp.is_visible(timeout=2000):
                summary_inp.click(timeout=5000)
                summary_inp.fill(payload["summary"])

            # 2. Rich-text body & inline images
            for kind, value in payload["segments"]:
                if kind == "html":
                    _paste_html_chunk(page, value)
                elif kind == "image":
                    if _insert_body_image(page, value):
                        result["inserted_body_images"] += 1
                    else:
                        raise RuntimeError(f"正文插图上传失败: {value}")

            # 3. Head image (optional)
            if head_image_path:
                result["head_image_uploaded"] = _upload_head_image(page, head_image_path)

            # 4. Cover image (required)
            if not _upload_cover_image(page, cover_path):
                raise RuntimeError(f"封面图上传失败: {cover_path}")

            # 5. Topics
            result["added_topics"] = _add_topics(page, payload["tags"])

            # 6. Background music (default enabled so Douyin articles have BGM)
            if music_enabled:
                result["music"] = _select_music(
                    page,
                    music_query=music_query,
                    music_tab=music_tab,
                    music_index=music_index,
                )

            # 7. Visibility
            _set_visibility(page, visibility)

            # 7. Settle before submit
            if settle_seconds > 0:
                page.wait_for_timeout(int(settle_seconds * 1000))

            if draft_only:
                draft_btn = page.locator('button:has-text("暂存离开")').first
                draft_btn.scroll_into_view_if_needed(timeout=3000)
                draft_btn.click(timeout=5000)
                page.wait_for_timeout(3500)
                result["status"] = "DRAFT_SAVED"
                result["url"] = page.url
                result["published_at"] = datetime.now(timezone.utc).isoformat()
                ctx.storage_state(path=str(cookie_file))
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"Saved Douyin article draft: {snap_path}")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0

            # 8. Publish
            pub_btn = page.locator('button:has-text("发布")').last
            pub_btn.wait_for(state="visible", timeout=10000)
            try:
                pub_btn.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            print(f"  -> 点击发布按钮: {pub_btn.inner_text().strip()}", flush=True)
            pub_btn.click(timeout=5000)

            def _is_published_redirect(cur_url: str) -> bool:
                return MANAGE_URL_SUBSTR in cur_url or (_is_logged_in_url(cur_url) and "post/article" not in cur_url)

            redirected = False
            for _ in range(30):
                if _is_published_redirect(page.url):
                    redirected = True
                    break
                toasts = _collect_error_toasts(page)
                if toasts:
                    result["toasts"] = toasts
                    raise RuntimeError(f"抖音发布校验失败: {'; '.join(toasts)}")
                page.wait_for_timeout(500)

            if not redirected:
                # Check if confirmation modal popped up
                confirm_pub = page.locator('.semi-modal button:has-text("确定"), .semi-modal button:has-text("确认发布")').last
                if confirm_pub.count() > 0 and confirm_pub.is_visible(timeout=1500):
                    confirm_pub.click(timeout=3000)
                    for _ in range(20):
                        if _is_published_redirect(page.url):
                            redirected = True
                            break
                        page.wait_for_timeout(500)

            result["url"] = page.url
            if redirected:
                result["status"] = "SUCCESS"
                result["published_at"] = datetime.now(timezone.utc).isoformat()
                ctx.storage_state(path=str(cookie_file))
                snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"Saved Douyin article record: {snap_path}")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0

            toasts = _collect_error_toasts(page)
            result["toasts"] = toasts
            result["message"] = f"点击发布后未跳转到内容管理页（当前 URL: {page.url}）"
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
    parser = argparse.ArgumentParser(description="Publish a Markdown article to Douyin Long-Article Editor.")
    parser.add_argument("--md", type=Path, help="Path to finished article-{HHMM}.md file.")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Douyin cookie account name (default: {DEFAULT_ACCOUNT}).")
    parser.add_argument("--title", default="", help="Optional title override (auto-trimmed <= 30 chars).")
    parser.add_argument("--summary", default="", help="Optional summary override (auto-trimmed <= 30 chars).")
    parser.add_argument("--cover", type=Path, default=None, help="Optional cover image path (defaults to first article image).")
    parser.add_argument("--head-image", type=Path, default=None, help="Optional head image path (defaults to first article image).")
    parser.add_argument("--no-head-image", action="store_true", help="Skip uploading 文章头图.")
    parser.add_argument("--music", default="", help="Optional music search keyword in 选择配乐 (overrides default 热门榜).")
    parser.add_argument("--music-tab", default="", help=f"Music category tab to pick from (default: {DEFAULT_MUSIC_TAB} when --music is empty).")
    parser.add_argument("--music-index", type=int, default=0, help="0-based track index to select from results (default: 0).")
    parser.add_argument("--no-music", action="store_true", help="Skip selecting background music (选择配乐).")
    parser.add_argument("--visibility", default="公开", choices=["公开", "好友可见", "仅自己可见"], help="Article visibility (default: 公开).")
    parser.add_argument("--settle-seconds", type=float, default=5.0, help="Seconds to wait before clicking publish/draft (default: 5.0).")
    parser.add_argument("--draft-only", action="store_true", help="Fill all fields and save draft (暂存离开) without publishing.")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep douyin-*.json receipt file after successful publish.")
    parser.add_argument("--dry-run", action="store_true", help="Parse Markdown and print payload without opening browser.")
    parser.add_argument("--headed", action="store_true", help="Run visible Chromium instead of headless.")
    parser.add_argument("--headless", action="store_true", help="Run headless Chromium (default).")
    parser.add_argument("--check", action="store_true", help="Check whether Douyin cookie session is valid.")
    parser.add_argument("--login", action="store_true", help="Open visible Chromium to login and save Douyin cookie.")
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

    parsed = parse_article_for_douyin(md_path, title_override=args.title, summary_override=args.summary)
    if parsed["missing_images"]:
        print(f"ERROR: Missing local image(s): {', '.join(parsed['missing_images'])}", file=sys.stderr)
        return 1

    cover_path = args.cover.expanduser().resolve() if args.cover else (Path(parsed["image_paths"][0]) if parsed["image_paths"] else None)
    if not cover_path or not cover_path.is_file():
        print("ERROR: Douyin long article requires at least one cover image (--cover or Markdown image).", file=sys.stderr)
        return 1

    if args.no_head_image:
        head_image_path = ""
    elif args.head_image:
        resolved_head = args.head_image.expanduser().resolve()
        if not resolved_head.is_file():
            print(f"ERROR: Head image not found: {resolved_head}", file=sys.stderr)
            return 1
        head_image_path = str(resolved_head)
    else:
        head_image_path = str(cover_path)

    music_query = args.music.strip()
    music_tab = args.music_tab.strip() or ("" if music_query else DEFAULT_MUSIC_TAB)

    snap_path = md_path.parent / f"douyin-{md_path.stem}.json"

    if args.dry_run:
        preview = {
            "dry_run": True,
            "md": str(md_path),
            "account": args.account,
            "title": parsed["title"],
            "title_len": len(parsed["title"]),
            "summary": parsed["summary"],
            "summary_len": len(parsed["summary"]),
            "tags": parsed["tags"],
            "body_chars": parsed["body_chars"],
            "segment_count": len(parsed["segments"]),
            "body_images": parsed["image_paths"],
            "cover": str(cover_path),
            "head_image": head_image_path or None,
            "music_enabled": not args.no_music,
            "music_query": music_query,
            "music_tab": music_tab,
            "music_index": args.music_index,
            "visibility": args.visibility,
            "snapshot_path": str(snap_path),
        }
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0

    payload = {
        "action": "publish",
        "account": args.account,
        "md": str(md_path),
        "title": parsed["title"],
        "summary": parsed["summary"],
        "tags": parsed["tags"],
        "segments": parsed["segments"],
        "cover_path": str(cover_path),
        "head_image_path": head_image_path,
        "music_enabled": not args.no_music,
        "music_query": music_query,
        "music_tab": music_tab,
        "music_index": args.music_index,
        "visibility": args.visibility,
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
