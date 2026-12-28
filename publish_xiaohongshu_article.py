#!/usr/bin/env python3
"""Render article Markdown into 3:4 cards and save a Xiaohongshu note draft (no publish)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = "default"
DEFAULT_PROFILE_DIR = Path.home() / ".config" / "xiaohongshu-playwright" / "profile"
MAX_TITLE_CHARS = 20
MAX_NOTE_CHARS = 950
MAX_TAGS = 10
CREATOR_HOME_URL = "https://creator.xiaohongshu.com/"
IMAGE_PUBLISH_URL = "https://creator.xiaohongshu.com/publish/publish?from=homepage&target=image"

SAVE_DRAFT_JS = """
async () => {
  const hosts = Array.from(document.querySelectorAll('xhs-publish-btn'));
  const visible = hosts.filter((el) => {
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  });
  const host = visible[0] || hosts[0];
  if (!host) return { ok: false, reason: 'missing_host' };
  if (host.getAttribute('save-disabled') === 'true') {
    return { ok: false, reason: 'save_disabled' };
  }
  const names = ['_onSave', '_onSaveDraft', '_onDraft', 'onSave'];
  for (const name of names) {
    if (typeof host[name] === 'function') {
      const ret = host[name]();
      if (ret && typeof ret.then === 'function') await ret;
      return {
        ok: true,
        method: name,
        saveText: host.getAttribute('save-text') || '',
      };
    }
  }
  const root = host._sr || host.shadowRoot;
  if (root) {
    const btn = Array.from(root.querySelectorAll('button')).find((node) => {
      const text = (node.textContent || '').trim();
      return text.includes('暂存') && !text.includes('发布');
    });
    if (btn) {
      btn.click();
      return { ok: true, method: 'shadow_click', saveText: (btn.textContent || '').trim() };
    }
  }
  return {
    ok: false,
    reason: 'no_save_handler',
    saveText: host.getAttribute('save-text') || '',
  };
}
"""

READ_IMAGE_DRAFTS_JS = """
async () => {
  const openDb = (name) => new Promise((resolve, reject) => {
    const req = indexedDB.open(name);
    req.onerror = () => reject(req.error || new Error('open failed'));
    req.onsuccess = () => resolve(req.result);
  });
  const readStore = (db, storeName) => new Promise((resolve, reject) => {
    if (!db.objectStoreNames.contains(storeName)) {
      resolve([]);
      return;
    }
    const tx = db.transaction(storeName, 'readonly');
    const req = tx.objectStore(storeName).getAll();
    req.onerror = () => reject(req.error || new Error('read failed'));
    req.onsuccess = () => resolve(req.result || []);
  });
  try {
    const db = await openDb('draft-database-v1');
    const stores = Array.from(db.objectStoreNames);
    const preferred = stores.includes('image-draft') ? ['image-draft'] : stores;
    const rows = [];
    for (const storeName of preferred) {
      const items = await readStore(db, storeName);
      for (const item of items) rows.push({ store: storeName, item });
    }
    db.close();
    return { ok: true, count: rows.length, rows };
  } catch (err) {
    return { ok: false, reason: String(err), count: 0, rows: [] };
  }
}
"""


def _strip_inline_plain(text: str) -> str:
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned.strip()


def trim_xhs_title(raw_title: str, max_chars: int = MAX_TITLE_CHARS) -> str:
    """Fit article title cleanly inside Xiaohongshu's 20-character title cap."""
    compact = re.sub(r"\s+", " ", _strip_inline_plain(raw_title)).strip()
    compact = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", compact)
    if len(compact) <= max_chars:
        return compact

    # Prefer keeping the punchy hook before colon/question mark if it fits well
    for sep in ("？", "：", "!", "！", "，"):
        if sep in compact:
            head = compact.split(sep, 1)[0].strip()
            if 6 <= len(head) + (1 if sep in ("？", "！") else 0) <= max_chars:
                return head + (sep if sep in ("？", "！") else "")

    return compact[: max_chars - 1].rstrip("，、：； ") + "…"


def parse_article_for_xhs(
    md_path: Path,
    title_override: str = "",
    note_override: str = "",
) -> dict[str, Any]:
    """Extract Xiaohongshu title (<=20 chars), condensed plain-text note (<=950 chars), and tags (<=10)."""
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()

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

    body_lines: list[str] = []
    in_code_fence = False
    for idx, raw_line in enumerate(lines):
        if idx == h1_idx or idx == tags_line_idx:
            continue
        s = raw_line.strip()
        if s.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if not s or (s.startswith("<!--") and s.endswith("-->")) or re.match(r"^(?:[-*_]\s*){3,}$", s):
            continue
        if re.match(r"^!\[[^\]]*\]\([^)]+\)$", s) or s.startswith("▲"):
            continue
        if in_code_fence:
            body_lines.append(raw_line.rstrip())
            continue
        hm = re.match(r"^(#{2,4})\s+(.+)$", s)
        if hm:
            body_lines.append(f"\n📌 {_strip_inline_plain(hm.group(2))}")
            continue
        if s.startswith(">"):
            q = _strip_inline_plain(re.sub(r"^>\s*", "", s))
            if q:
                body_lines.append(f"💡 {q}")
            continue
        lm = re.match(r"^[-*]\s+(.+)$", s)
        if lm:
            body_lines.append(f"• {_strip_inline_plain(lm.group(1))}")
            continue
        body_lines.append(_strip_inline_plain(s))

    if note_override:
        note_text = note_override.strip()
    else:
        # Pack lines cleanly up to MAX_NOTE_CHARS while keeping ending interaction question if possible
        joined = "\n".join(body_lines).strip()
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        if len(joined) <= MAX_NOTE_CHARS:
            note_text = joined
        else:
            # Keep last non-empty line (closing question) and truncate middle smoothly
            non_empty = [ln for ln in joined.splitlines() if ln.strip()]
            closing = non_empty[-1] if non_empty and ("？" in non_empty[-1] or "?" in non_empty[-1]) else ""
            suffix = f"\n\n👉 完整图文与实操细节见滑动卡片\n{closing}".strip() if closing else "\n\n👉 完整图文与实操细节见滑动卡片"
            budget = max(120, MAX_NOTE_CHARS - len(suffix) - 2)
            head = joined[:budget].rsplit("\n", 1)[0].strip()
            if not head:
                head = joined[:budget].strip()
            note_text = f"{head}\n{suffix}".strip()

    headings = [
        _strip_inline_plain(m.group(1))
        for line in lines
        if (m := re.match(r"^#{2,4}\s+(.+)$", line.strip()))
    ]
    from render_xhs_cards import expand_xhs_tags

    title = trim_xhs_title(title_override or raw_title, MAX_TITLE_CHARS)
    return {
        "title": title,
        "full_title": raw_title,
        "note": note_text[:MAX_NOTE_CHARS],
        "tags": expand_xhs_tags(tags, title=raw_title, headings=headings, limit=MAX_TAGS),
    }


def receipt_path_for(md_path: Path) -> Path:
    return md_path.parent / f"xiaohongshu-{md_path.stem}.json"


def delete_receipt(md_path: Path) -> Path:
    snap_path = receipt_path_for(md_path)
    snap_path.unlink(missing_ok=True)
    return snap_path


def cookie_file_for(account: str) -> Path:
    return SAU_DIR / "cookies" / f"xiaohongshu_{account}.json"


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau xiaohongshu check --account <account>` and return (is_valid, output)."""
    cookie_file = cookie_file_for(account)
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    proc = subprocess.run(
        [str(SAU_BIN), "xiaohongshu", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def _run_login(account: str, headless: bool) -> int:
    if not SAU_BIN.is_file():
        print(f"ERROR: sau binary not found at {SAU_BIN}", file=sys.stderr)
        return 1
    cmd = [
        str(SAU_BIN),
        "xiaohongshu",
        "login",
        "--account",
        account,
        "--headless" if headless else "--headed",
    ]
    proc = subprocess.run(cmd, cwd=str(SAU_DIR), text=True)
    return proc.returncode


def _needs_patchright_delegation() -> bool:
    try:
        import patchright  # noqa: F401
        return False
    except Exception:
        return SAU_PYTHON.is_file()


def _delegate_to_sau_worker(payload: dict[str, Any], timeout: int | None) -> int:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf, ensure_ascii=False)
        payload_path = tf.name
    try:
        proc = subprocess.run(
            [str(SAU_PYTHON), str(Path(__file__).resolve()), "--worker-json", payload_path],
            cwd=str(ENGINE_DIR),
            timeout=timeout if timeout and timeout > 0 else None,
        )
        return proc.returncode
    except subprocess.TimeoutExpired:
        print(f"ERROR: Xiaohongshu draft worker timed out after {timeout}s.", file=sys.stderr)
        return 124
    finally:
        try:
            os.unlink(payload_path)
        except OSError:
            pass


def _ensure_sau_on_path() -> None:
    sau = str(SAU_DIR)
    if sau not in sys.path:
        sys.path.insert(0, sau)


def _draft_title_from_row(row: dict[str, Any]) -> str:
    item = row.get("item") if isinstance(row, dict) else None
    if not isinstance(item, dict):
        return ""
    for key in ("title", "noteTitle", "displayTitle", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    data = item.get("data")
    if isinstance(data, dict):
        for key in ("title", "noteTitle", "displayTitle"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


async def _inject_cookies(context: Any, cookie_file: Path) -> None:
    if not cookie_file.is_file():
        return
    state = json.loads(cookie_file.read_text(encoding="utf-8"))
    cookies = state.get("cookies") or []
    if cookies:
        await context.add_cookies(cookies)


async def _page_needs_login(page: Any) -> bool:
    url = page.url or ""
    if "/login" in url:
        return True
    login_box = page.locator("div[class*='login-box']").first
    try:
        return bool(await login_box.count()) and await login_box.is_visible()
    except Exception:
        return False


async def _dismiss_editor_overlays(page: Any) -> None:
    for label in ("我知道了", "知道了", "暂不编辑"):
        btn = page.get_by_role("button", name=label, exact=True).first
        try:
            if await btn.count() and await btn.is_visible():
                await btn.click(timeout=2000)
                await page.wait_for_timeout(400)
        except Exception:
            continue


async def _read_draft_box_count(page: Any) -> int | None:
    try:
        text = await page.locator("body").inner_text(timeout=3000)
    except Exception:
        return None
    match = re.search(r"草稿箱\s*[（(]?\s*(\d+)\s*[)）]?", text)
    if not match:
        return None
    return int(match.group(1))


async def _click_visible_save_button(page: Any) -> dict[str, Any]:
    candidates = [
        page.get_by_role("button", name="暂存离开", exact=True),
        page.locator('button:has-text("暂存离开")'),
        page.get_by_text("暂存离开", exact=True),
    ]
    for locator in candidates:
        target = locator.first
        try:
            if await target.count() and await target.is_visible():
                text = (await target.inner_text()).strip()
                if "发布" in text:
                    continue
                await target.click(timeout=5000)
                return {"ok": True, "method": "visible_button", "saveText": text}
        except Exception:
            continue
    return {"ok": False, "reason": "visible_save_button_missing"}


async def _click_save_draft(page: Any) -> dict[str, Any]:
    await _dismiss_editor_overlays(page)
    host = page.locator("xhs-publish-btn").first
    result: dict[str, Any] = {"ok": False, "reason": "missing_host"}
    try:
        await host.wait_for(state="attached", timeout=8000)
        for _ in range(20):
            result = await page.evaluate(SAVE_DRAFT_JS)
            if result.get("ok"):
                return result
            if result.get("reason") != "save_disabled":
                break
            await page.wait_for_timeout(500)
    except Exception:
        result = {"ok": False, "reason": "missing_host"}

    visible = await _click_visible_save_button(page)
    if visible.get("ok"):
        return visible
    result["visible_fallback"] = visible
    return result


async def _verify_draft_saved(page: Any, title: str, before_count: int | None) -> dict[str, Any]:
    if "publish/success" in (page.url or ""):
        raise RuntimeError("检测到发布成功页，草稿流程误触发了公开发布")

    deadline_ok = False
    toast_hit = False
    after_count = before_count
    drafts: dict[str, Any] = {"ok": False, "count": 0, "rows": []}
    for _ in range(20):
        await page.wait_for_timeout(500)
        if "publish/success" in (page.url or ""):
            raise RuntimeError("检测到发布成功页，草稿流程误触发了公开发布")
        try:
            body = await page.locator("body").inner_text(timeout=2000)
        except Exception:
            body = ""
        if "保存成功" in body or "已保存" in body:
            toast_hit = True
        after_count = await _read_draft_box_count(page)
        drafts = await page.evaluate(READ_IMAGE_DRAFTS_JS)
        titles = [_draft_title_from_row(row) for row in drafts.get("rows") or []]
        title_hit = any(title and title in found for found in titles)
        count_hit = (
            before_count is not None
            and after_count is not None
            and after_count > before_count
        )
        if toast_hit or title_hit or count_hit:
            deadline_ok = True
            break

    return {
        "verified": deadline_ok,
        "toast_hit": toast_hit,
        "draft_box_before": before_count,
        "draft_box_after": after_count,
        "indexeddb_ok": bool(drafts.get("ok")),
        "indexeddb_count": drafts.get("count") or 0,
        "matched_title": title,
    }


async def _launch_persistent_context(playwright: Any, profile_dir: Path, headless: bool) -> Any:
    profile_dir.mkdir(parents=True, exist_ok=True)
    _ensure_sau_on_path()
    from utils.base_social_media import set_init_script

    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        headless=headless,
        channel="chromium",
        viewport={"width": 1440, "height": 960},
        permissions=["geolocation"],
        args=["--disable-blink-features=AutomationControlled"],
    )
    return await set_init_script(context)


async def save_note_draft(payload: dict[str, Any]) -> int:
    _ensure_sau_on_path()
    from patchright.async_api import async_playwright
    from uploader.xiaohongshu_uploader.main import XiaoHongShuNote

    cookie_file = Path(payload["cookie_file"])
    profile_dir = Path(payload["profile_dir"])
    image_paths = list(payload["images"])
    title = payload["title"]
    note = payload["note"]
    tags = list(payload.get("tags") or [])
    headless = bool(payload.get("headless", True))
    debug = bool(payload.get("debug", False))

    uploader = XiaoHongShuNote(
        image_paths=image_paths,
        note=note,
        tags=tags,
        publish_date=0,
        account_file=str(cookie_file),
        title=title,
        desc=note,
        debug=debug,
        headless=headless,
    )

    async with async_playwright() as playwright:
        context = await _launch_persistent_context(playwright, profile_dir, headless=headless)
        try:
            await _inject_cookies(context, cookie_file)
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(IMAGE_PUBLISH_URL, wait_until="domcontentloaded")
            await page.wait_for_timeout(2500)
            if await _page_needs_login(page):
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "status": "LOGIN_REQUIRED",
                    "account": payload.get("account"),
                    "message": "Xiaohongshu creator session expired in the persistent draft profile.",
                }, ensure_ascii=False))
                return 2

            before_count = await _read_draft_box_count(page)
            upload_input = page.locator('input[type="file"][accept*="image"]').first
            if not await upload_input.count():
                upload_input = page.locator("div[class^='upload-content'] input[class='upload-input']").first
            await upload_input.wait_for(state="attached", timeout=30000)
            await upload_input.set_input_files(image_paths)

            title_container = page.locator('input[placeholder*="填写标题"]').first
            await title_container.wait_for(state="visible", timeout=60000)
            await _dismiss_editor_overlays(page)
            await uploader.fill_meta(page)

            save_result = await _click_save_draft(page)
            if not save_result.get("ok"):
                if debug:
                    shot = Path(payload.get("debug_screenshot") or (ENGINE_DIR / "xiaohongshu-draft-fail.png"))
                    await page.screenshot(path=str(shot), full_page=True)
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "status": "FAILED",
                    "message": f"未能点击「暂存离开」: {save_result}",
                }, ensure_ascii=False))
                return 1

            verify = await _verify_draft_saved(page, title, before_count)
            await context.storage_state(path=str(cookie_file))
            result = {
                "platform": "xiaohongshu",
                "status": "DRAFT_SAVED" if verify["verified"] else "DRAFT_SAVE_UNCONFIRMED",
                "account": payload.get("account"),
                "md": payload.get("md"),
                "title": title,
                "tags": tags,
                "cards_dir": payload.get("cards_dir"),
                "card_count": payload.get("card_count"),
                "cards": image_paths,
                "profile_dir": str(profile_dir),
                "save_method": save_result.get("method"),
                "verify": verify,
                "url": CREATOR_HOME_URL,
                "draft_saved_at": datetime.now(timezone.utc).isoformat(),
                "note": "草稿保存在本机自动化浏览器配置中，请用 --open-drafts 打开同一配置核对后手动发布。",
            }
            snap_path = Path(payload["snapshot_path"])
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False))
            return 0 if verify["verified"] else 1
        finally:
            await context.close()


async def open_drafts_browser(payload: dict[str, Any]) -> int:
    _ensure_sau_on_path()
    from patchright.async_api import async_playwright

    cookie_file = Path(payload["cookie_file"])
    profile_dir = Path(payload["profile_dir"])
    async with async_playwright() as playwright:
        context = await _launch_persistent_context(playwright, profile_dir, headless=False)
        try:
            await _inject_cookies(context, cookie_file)
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(IMAGE_PUBLISH_URL, wait_until="domcontentloaded")
            print(
                "已打开小红书草稿浏览器。请在右上角「草稿箱」核对图文，确认后手动点发布。"
                "关闭该浏览器窗口后本命令结束。不要清理该配置目录，否则本地草稿会丢失。",
                flush=True,
            )
            while context.pages:
                await asyncio.sleep(1)
            return 0
        finally:
            try:
                await context.close()
            except Exception:
                pass


def run_worker(payload: dict[str, Any]) -> int:
    action = payload.get("action")
    if action == "open_drafts":
        return asyncio.run(open_drafts_browser(payload))
    return asyncio.run(save_note_draft(payload))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 3:4 cards from Markdown and save a Xiaohongshu note draft (does not publish)."
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md")
    parser.add_argument("--login", action="store_true", help="Run Xiaohongshu QR login flow via `sau`")
    parser.add_argument("--check", action="store_true", help="Check Xiaohongshu cookie validity (0=valid, 2=login required)")
    parser.add_argument("--open-drafts", action="store_true", help="Open the persistent draft browser for manual review/publish")
    parser.add_argument("--delete-receipt", action="store_true", help="Delete xiaohongshu-*.json receipt after the note has been published")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Xiaohongshu account alias (default: {DEFAULT_ACCOUNT})")
    parser.add_argument("--title", default="", help="Override Xiaohongshu note title (<=20 chars)")
    parser.add_argument("--note", default="", help="Override Xiaohongshu plain-text note body")
    parser.add_argument("--theme", choices=("warm", "dark"), default="warm", help="3:4 card visual theme")
    parser.add_argument("--max-cards", type=int, default=12, help="Max 3:4 cards to render (default: 12)")
    parser.add_argument("--cards-dir", type=Path, default=None, help="Existing PNG card dir (skip re-render if provided)")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR, help="Persistent Chromium profile that stores local drafts")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browser headlessly (default: True)")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browser")
    parser.add_argument("--debug", action="store_true", help="Save a screenshot if draft save fails")
    parser.add_argument("--timeout", type=int, default=300, help="Draft-save timeout seconds (default: 300)")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-save cookie check")
    parser.add_argument("--dry-run", action="store_true", help="Parse and render cards (unless --cards-dir) without opening the creator editor")
    parser.add_argument("--worker-json", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker_json:
        payload = json.loads(args.worker_json.read_text(encoding="utf-8"))
        return run_worker(payload)

    if not SAU_BIN.is_file() or not SAU_PYTHON.is_file():
        print(f"ERROR: sau runtime not found under {SAU_DIR / '.venv'}", file=sys.stderr)
        return 1

    if args.login:
        return _run_login(args.account, headless=False)

    if args.delete_receipt:
        if not args.md:
            print("ERROR: --md is required with --delete-receipt.", file=sys.stderr)
            return 1
        md_path = args.md.expanduser().resolve()
        snap_path = delete_receipt(md_path)
        print(json.dumps({
            "platform": "xiaohongshu",
            "status": "RECEIPT_DELETED",
            "md": str(md_path),
            "receipt": str(snap_path),
        }, ensure_ascii=False))
        return 0

    if args.check:
        ok, out = check_account_cookie(args.account)
        payload = {
            "platform": "xiaohongshu",
            "account": args.account,
            "status": "VALID" if ok else "LOGIN_REQUIRED",
            "detail": out,
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0 if ok else 2

    cookie_file = cookie_file_for(args.account)
    profile_dir = args.profile_dir.expanduser().resolve()

    if args.open_drafts:
        if not args.skip_check:
            is_valid, check_out = check_account_cookie(args.account)
            if not is_valid:
                print(json.dumps({
                    "platform": "xiaohongshu",
                    "status": "LOGIN_REQUIRED",
                    "account": args.account,
                    "message": f"Xiaohongshu cookie missing or expired ({check_out}).",
                    "login_cmd": f"{sys.executable} {Path(__file__).resolve()} --login --account {args.account}",
                }, ensure_ascii=False))
                return 2
        worker_payload = {
            "action": "open_drafts",
            "account": args.account,
            "cookie_file": str(cookie_file),
            "profile_dir": str(profile_dir),
        }
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker(worker_payload, timeout=None)
        return run_worker(worker_payload)

    if not args.md:
        print("ERROR: --md is required unless --login, --check, or --open-drafts is specified.", file=sys.stderr)
        return 1

    md_path = args.md.expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    meta = parse_article_for_xhs(md_path, title_override=args.title, note_override=args.note)

    if args.cards_dir:
        cdir = args.cards_dir.expanduser().resolve()
        cards = sorted(str(p) for p in cdir.glob("*.png"))
        if not cards:
            print(f"ERROR: No PNG cards found in --cards-dir: {cdir}", file=sys.stderr)
            return 1
        card_info = {
            "out_dir": str(cdir),
            "card_count": len(cards),
            "cards": cards,
        }
    else:
        from render_xhs_cards import render_article_to_xhs_cards

        card_info = render_article_to_xhs_cards(
            md_path=md_path,
            theme=args.theme,
            max_cards=args.max_cards,
        )

    snap_path = receipt_path_for(md_path)

    if args.dry_run:
        preview = {
            "platform": "xiaohongshu",
            "dry_run": True,
            "mode": "draft_only",
            "md": str(md_path),
            "account": args.account,
            "title": meta["title"],
            "title_len": len(meta["title"]),
            "full_title": meta["full_title"],
            "note_len": len(meta["note"]),
            "note_preview": meta["note"][:180],
            "tags": meta["tags"],
            "cards_dir": card_info["out_dir"],
            "card_count": card_info["card_count"],
            "cards": card_info["cards"],
            "profile_dir": str(profile_dir),
            "snapshot_path": str(snap_path),
        }
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0

    if not args.skip_check:
        is_valid, check_out = check_account_cookie(args.account)
        if not is_valid:
            err_payload = {
                "platform": "xiaohongshu",
                "status": "LOGIN_REQUIRED",
                "account": args.account,
                "message": f"Xiaohongshu cookie missing or expired ({check_out}).",
                "login_cmd": f"{SAU_BIN} xiaohongshu login --account {args.account} --headed",
            }
            print(json.dumps(err_payload, ensure_ascii=False))
            return 2

    worker_payload = {
        "action": "save_draft",
        "account": args.account,
        "md": str(md_path),
        "cookie_file": str(cookie_file),
        "profile_dir": str(profile_dir),
        "title": meta["title"],
        "note": meta["note"],
        "tags": meta["tags"],
        "images": card_info["cards"],
        "cards_dir": card_info["out_dir"],
        "card_count": card_info["card_count"],
        "headless": args.headless,
        "debug": args.debug,
        "snapshot_path": str(snap_path),
    }
    if _needs_patchright_delegation():
        return _delegate_to_sau_worker(worker_payload, timeout=args.timeout)
    return run_worker(worker_payload)


if __name__ == "__main__":
    raise SystemExit(main())
