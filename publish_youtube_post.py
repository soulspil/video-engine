#!/usr/bin/env python3
"""Publish a finished publish-tech-article Markdown post to YouTube Community Posts."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_CHANNEL_ID = "UClpa6n3k4Jx6OZ1TFKcHgSA"  # @soulspil
DEFAULT_PROFILE_DIR = Path.home() / ".config" / "youtube-playwright" / "profile"
ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_COOKIE_OUT = SAU_DIR / "cookies" / "youtube_default.json"

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
POST_HREF_RE = re.compile(r"/post/([A-Za-z0-9_-]+)")
MIN_ASPECT_RATIO = 0.45
MAX_ASPECT_RATIO = 2.2
TARGET_MIN_RATIO = 0.5
TARGET_MAX_RATIO = 2.0
MAX_IMAGE_BYTES = 15 * 1024 * 1024


def _clean_inline_markdown(text: str) -> str:
    """Strip inline Markdown markers while preserving readable plain text."""
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"(?<![0-9])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![0-9])", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned


def parse_article_for_youtube(md_path: Path, max_images: int = 5) -> dict[str, Any]:
    """Extract title, cleaned body text (with trailing hashtags), and local images."""
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    title = ""
    h1_line_idx = -1
    for idx, line in enumerate(lines):
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            title = _clean_inline_markdown(m.group(1).strip())
            h1_line_idx = idx
            break
    if not title:
        title = md_path.stem

    image_paths: list[Path] = []
    missing_images: list[str] = []
    seen_images: set[Path] = set()
    body_lines: list[str] = []

    for idx, line in enumerate(lines):
        if idx == h1_line_idx:
            continue

        stripped = line.strip()
        if stripped.startswith("▲"):
            continue
        if stripped.startswith("<!--") and stripped.endswith("-->"):
            continue
        if re.match(r"^(?:[-*_]\s*){3,}$", stripped):
            body_lines.append("")
            continue

        if stripped.startswith(">"):
            quote_text = _clean_inline_markdown(re.sub(r"^>\s*", "", stripped))
            body_lines.append(f"┃ {quote_text}" if quote_text else "┃")
            continue

        imgs = list(IMAGE_MD_RE.finditer(line))
        if imgs:
            for m in imgs:
                ref = m.group(2).strip()
                if ref.startswith(("http://", "https://", "data:")):
                    continue
                resolved = (md_path.parent / ref).resolve()
                if resolved.is_file():
                    if resolved not in seen_images and len(image_paths) < max_images:
                        seen_images.add(resolved)
                        image_paths.append(resolved)
                else:
                    missing_images.append(ref)
            leftover = IMAGE_MD_RE.sub("", line).strip()
            if leftover:
                body_lines.append(_clean_inline_markdown(leftover))
            continue

        hm = HEADING_RE.match(stripped)
        if hm:
            heading_text = _clean_inline_markdown(hm.group(2).strip())
            if heading_text:
                body_lines.append(f"▍{heading_text}")
            continue

        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet:
            item_text = _clean_inline_markdown(bullet.group(1).strip())
            body_lines.append(f"• {item_text}")
            continue

        body_lines.append(_clean_inline_markdown(line))

    body_text = "\n".join(body_lines).strip()
    body_text = re.sub(r"\n{3,}", "\n\n", body_text)

    full_text = f"{title}\n\n{body_text}".strip() if body_text else title
    return {
        "title": title,
        "text": full_text,
        "char_count": len(full_text),
        "image_paths": image_paths,
        "missing_images": missing_images,
    }


def _pad_and_save_image(img_path: Path, out_path: Path, target_w: int, target_h: int) -> None:
    """Center-pad image onto a clean light canvas and save as JPG/PNG."""
    from PIL import Image, ImageOps

    with Image.open(img_path) as src:
        img = ImageOps.exif_transpose(src)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            canvas = Image.new("RGBA", (target_w, target_h), (248, 249, 250, 255))
            offset = ((target_w - rgba.width) // 2, (target_h - rgba.height) // 2)
            canvas.paste(rgba, offset, rgba)
            rgb = canvas.convert("RGB")
        else:
            rgb_src = img.convert("RGB")
            rgb = Image.new("RGB", (target_w, target_h), (248, 249, 250))
            offset = ((target_w - rgb_src.width) // 2, (target_h - rgb_src.height) // 2)
            rgb.paste(rgb_src, offset)

        if out_path.suffix.lower() == ".png":
            rgb.save(out_path, format="PNG", optimize=True)
        else:
            rgb.save(out_path, format="JPEG", quality=92, optimize=True)


def prepare_images_for_youtube(
    image_paths: list[Path],
    temp_dir: Path | None = None,
) -> tuple[list[Path], list[dict[str, Any]]]:
    """Ensure images meet YouTube Community Post aspect-ratio and format requirements."""
    from PIL import Image, ImageOps

    prepared_paths: list[Path] = []
    details: list[dict[str, Any]] = []

    for idx, img_path in enumerate(image_paths):
        with Image.open(img_path) as src:
            transposed = ImageOps.exif_transpose(src)
            w, h = transposed.size
        ratio = round(w / max(h, 1), 4)
        ext = img_path.suffix.lower()
        size_bytes = img_path.stat().st_size

        reasons: list[str] = []
        target_w, target_h = w, h
        if ratio < MIN_ASPECT_RATIO:
            target_w = max(w, math.ceil(h * TARGET_MIN_RATIO))
            reasons.append(f"aspect_ratio_too_tall ({ratio:.2f} < {MIN_ASPECT_RATIO})")
        elif ratio > MAX_ASPECT_RATIO:
            target_h = max(h, math.ceil(w / TARGET_MAX_RATIO))
            reasons.append(f"aspect_ratio_too_wide ({ratio:.2f} > {MAX_ASPECT_RATIO})")

        if ext == ".webp":
            reasons.append("convert_webp_to_jpg")
        elif ext not in (".jpg", ".jpeg", ".png", ".gif"):
            reasons.append(f"convert_{ext.lstrip('.')}_to_jpg")

        if size_bytes > MAX_IMAGE_BYTES:
            reasons.append(f"compress_large_file ({size_bytes} bytes)")

        adjusted = bool(reasons)
        out_path = img_path
        if adjusted and temp_dir is not None:
            temp_dir.mkdir(parents=True, exist_ok=True)
            out_ext = ".png" if ext == ".png" and size_bytes <= MAX_IMAGE_BYTES else ".jpg"
            out_path = temp_dir / f"yt_img_{idx + 1}_{img_path.stem}{out_ext}"
            _pad_and_save_image(img_path, out_path, target_w, target_h)

        prepared_paths.append(out_path)
        details.append(
            {
                "original": str(img_path),
                "prepared": str(out_path) if (not adjusted or temp_dir is not None) else f"<temp>/yt_img_{idx + 1}_{img_path.stem}.jpg",
                "original_size": f"{w}x{h}",
                "target_size": f"{target_w}x{target_h}",
                "original_ratio": ratio,
                "target_ratio": round(target_w / max(target_h, 1), 4),
                "adjusted": adjusted,
                "reasons": reasons,
            }
        )

    return prepared_paths, details


def _get_sync_playwright():
    """Prefer Patchright (avoids Google CDP detection) and fall back to Playwright."""
    try:
        from patchright.sync_api import sync_playwright  # type: ignore

        return sync_playwright, "patchright"
    except ImportError:
        from playwright.sync_api import sync_playwright  # type: ignore

        return sync_playwright, "playwright"


def _launch_persistent_context(pw, profile_dir: Path, headless: bool):
    profile_dir.mkdir(parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        channel="chrome",
        headless=headless,
        viewport={"width": 1360, "height": 900},
        args=["--disable-blink-features=AutomationControlled"],
    )


def _export_storage_state(context, cookie_out: Path | None) -> None:
    if not cookie_out:
        return
    try:
        cookie_out.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(cookie_out))
    except Exception:
        pass


def _is_logged_in(page) -> bool:
    """Return True only when the YouTube session is authenticated."""
    url = page.url.lower()
    if "accounts.google.com" in url or "/signin" in url:
        return False

    try:
        page.locator(
            "ytd-backstage-post-dialog-renderer, "
            "ytd-masthead #avatar-btn, "
            "ytd-masthead a[href*='accounts.google.com/ServiceLogin']"
        ).first.wait_for(state="visible", timeout=8000)
    except Exception:
        pass

    try:
        if page.locator("ytd-backstage-post-dialog-renderer").first.is_visible(timeout=1500):
            return True
    except Exception:
        pass

    try:
        if page.locator("ytd-masthead #avatar-btn").first.is_visible(timeout=1500):
            return True
    except Exception:
        pass

    return False


def _ensure_post_dialog_visible(page) -> bool:
    """Ensure the community post composer dialog is visible on the posts page."""
    dialog = page.locator("ytd-backstage-post-dialog-renderer").first
    try:
        if dialog.is_visible(timeout=4000):
            return True
    except Exception:
        pass

    # Fallback: open via top-right Create button -> Create post
    create_btn_sel = (
        "ytd-topbar-menu-button-renderer button[aria-label*='创建'], "
        "ytd-topbar-menu-button-renderer button[aria-label*='Create'], "
        "ytd-topbar-menu-button-renderer button[aria-label*='作成'], "
        "button[aria-label*='Create'], button[aria-label*='创建']"
    )
    try:
        btn = page.locator(create_btn_sel).first
        if btn.is_visible(timeout=3000):
            btn.click(timeout=3000)
            page.wait_for_timeout(1000)
            item = page.locator(
                "a[href*='/posts'], "
                "ytd-compact-link-renderer:has-text('帖子'), "
                "ytd-compact-link-renderer:has-text('Create post'), "
                "ytd-compact-link-renderer:has-text('投稿')"
            ).first
            if item.is_visible(timeout=3000):
                item.click(timeout=3000)
                page.wait_for_timeout(2000)
    except Exception:
        pass

    try:
        dialog.wait_for(state="visible", timeout=8000)
        return True
    except Exception:
        return False


def _collect_post_ids(page) -> list[str]:
    """Collect visible backstage post IDs in display order."""
    try:
        hrefs = page.evaluate(
            """() => Array.from(
                document.querySelectorAll('ytd-backstage-post-renderer a[href*="/post/"]')
            ).map(a => a.getAttribute('href') || '')"""
        )
    except Exception:
        return []
    ids: list[str] = []
    for href in hrefs or []:
        m = POST_HREF_RE.search(href)
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


def _dismiss_hashtag_dropdown(page) -> None:
    """Close #hashtag / @mention autocomplete popups that could cover buttons."""
    try:
        dropdown = page.locator("tp-yt-iron-dropdown:visible")
        if dropdown.count() > 0:
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
    except Exception:
        pass


def _upload_post_images(page, dialog, image_paths: list[Path]) -> int:
    """Attach up to 5 local images into the community post composer."""
    if not image_paths:
        return 0

    img_btn = dialog.locator(
        "#image-button button, #image-button, "
        "ytd-button-renderer:has(yt-icon[icon='image']), "
        "button[aria-label*='图片'], button[aria-label*='Image'], button[aria-label*='画像'], "
        "yt-button-shape button:has-text('图片'), yt-button-shape button:has-text('Image'), yt-button-shape button:has-text('画像')"
    ).first
    try:
        img_btn.wait_for(state="visible", timeout=6000)
        img_btn.click(timeout=4000)
        page.wait_for_timeout(1200)
    except Exception:
        pass

    str_paths = [str(p) for p in image_paths]
    file_input = dialog.locator("input[type='file']").first
    uploaded_via_batch = False

    if file_input.count() > 0:
        is_multiple = False
        try:
            is_multiple = bool(file_input.evaluate("el => !!el.multiple"))
        except Exception:
            pass
        if is_multiple or len(str_paths) == 1:
            file_input.set_input_files(str_paths)
            uploaded_via_batch = True
        else:
            file_input.set_input_files(str_paths[0])
    else:
        select_btn = dialog.locator(
            "#select-button button, #select-button, "
            "ytd-backstage-image-upload-renderer button, "
            "ytd-backstage-multi-image-upload-renderer button"
        ).first
        with page.expect_file_chooser(timeout=8000) as fc_info:
            select_btn.click(timeout=4000)
        fc_info.value.set_files(str_paths)
        uploaded_via_batch = True

    preview_sel = (
        "ytd-backstage-image-preview-renderer, "
        "ytd-backstage-image-editor-renderer, "
        "ytd-backstage-image-upload-renderer img[src]:not([src='']), "
        "ytd-backstage-multi-image-upload-renderer img[src]:not([src=''])"
    )
    current_count = 0
    for _ in range(10):
        current_count = dialog.locator(preview_sel).count()
        if current_count >= len(str_paths):
            break
        page.wait_for_timeout(1000)

    # Only fall back to sequential upload if single-file input was used or batch clearly accepted <= 1 image
    if len(str_paths) > 1 and (not uploaded_via_batch or current_count <= 1):
        start_idx = max(1, current_count) if current_count > 0 else 1
        for next_path in str_paths[start_idx:]:
            add_input = dialog.locator("input[type='file']").last
            added = False
            try:
                add_btn = dialog.locator(
                    "button[aria-label*='添加'], button[aria-label*='Add'], "
                    "button:has-text('添加图片'), button:has-text('Add image'), button:has-text('画像を追加')"
                ).last
                if add_btn.is_visible(timeout=2000):
                    try:
                        with page.expect_file_chooser(timeout=4000) as fc_info:
                            add_btn.click(timeout=3000)
                        fc_info.value.set_files(next_path)
                        added = True
                    except Exception:
                        pass
            except Exception:
                pass
            if not added and add_input.count() > 0:
                add_input.set_input_files(next_path)
                added = True
            if added:
                page.wait_for_timeout(1500)

    # Wait for upload spinners to finish (up to 45s)
    for _ in range(45):
        spinners = dialog.locator("tp-yt-paper-spinner[active], tp-yt-paper-spinner-lite[active], [uploading]").count()
        if spinners == 0:
            break
        page.wait_for_timeout(1000)

    page.wait_for_timeout(1000)
    return dialog.locator(preview_sel).count()


def run_login(profile_dir: Path, channel_id: str, cookie_out: Path | None) -> int:
    """Open visible Chrome so user can sign into Google/YouTube and persist session."""
    sync_playwright, backend = _get_sync_playwright()
    posts_url = f"https://www.youtube.com/channel/{channel_id}/posts"
    print(f"[{backend}] 启动 Chrome 登录 YouTube（频道 {channel_id}），最长等待 5 分钟...")
    with sync_playwright() as pw:
        ctx = _launch_persistent_context(pw, profile_dir, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
        print("请在弹出的 Chrome 窗口中登录 YouTube 账号并进入频道帖子页...")

        logged_in = False
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            url = page.url.lower()
            if "accounts.google.com" not in url and "/signin" not in url:
                try:
                    if (
                        page.locator("ytd-backstage-post-dialog-renderer").first.is_visible(timeout=500)
                        or page.locator("ytd-masthead #avatar-btn").first.is_visible(timeout=500)
                    ):
                        logged_in = True
                        break
                except Exception:
                    pass
            page.wait_for_timeout(1500)

        if not logged_in:
            print("ERROR: 登录超时（5 分钟内未检测到已登录的 YouTube 页面）。", file=sys.stderr)
            ctx.close()
            return 1

        page.wait_for_timeout(2000)
        if "youtube.com/channel/" not in page.url:
            page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)

        _export_storage_state(ctx, cookie_out)
        ctx.close()

    print(f"登录成功！YouTube 持久化配置已保存至：{profile_dir}")
    if cookie_out:
        print(f"同时已同步导出 Cookie：{cookie_out}")
    return 0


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


def run_check(profile_dir: Path, channel_id: str, cookie_out: Path | None, headless: bool) -> int:
    """Check whether the saved YouTube browser session is still authenticated."""
    sync_playwright, _ = _get_sync_playwright()
    posts_url = f"https://www.youtube.com/channel/{channel_id}/posts"
    pw = sync_playwright().start()
    ctx = None
    try:
        ctx = _launch_persistent_context(pw, profile_dir, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3000)
        ok = _is_logged_in(page)
        if ok:
            _export_storage_state(ctx, cookie_out)
            print(json.dumps({"status": "VALID", "channel_id": channel_id, "url": page.url}, ensure_ascii=False))
            return 0
        print(
            f"LOGIN_REQUIRED: YouTube session is not logged in. Run:\n"
            f"  /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
            f"{Path(__file__).resolve()} --login",
            file=sys.stderr,
        )
        return 2
    finally:
        _close_persistent_browser_bounded(pw, ctx, profile_dir)


def run_browser_publish(payload: dict[str, Any]) -> int:
    """Execute the browser automation step for publishing a YouTube Community Post."""
    sync_playwright, backend = _get_sync_playwright()
    profile_dir = Path(payload["profile_dir"])
    cookie_out = Path(payload["cookie_out"]) if payload.get("cookie_out") else None
    channel_id = payload["channel_id"]
    posts_url = f"https://www.youtube.com/channel/{channel_id}/posts"
    headless = bool(payload.get("headless", True))
    draft_only = bool(payload.get("draft_only", False))
    settle_seconds = float(payload.get("settle_seconds", 3.0))
    images = [Path(p) for p in payload.get("images", [])]
    text = payload["text"]
    md_path = Path(payload["md"])
    snap_path = Path(payload["snapshot_path"])

    result: dict[str, Any] = {
        "platform": "youtube_post",
        "status": "FAILED",
        "backend": backend,
        "md": str(md_path),
        "title": payload["title"],
        "char_count": payload["char_count"],
        "images": [str(p) for p in images],
        "channel_id": channel_id,
        "channel_posts_url": posts_url,
        "post_id": None,
        "post_url": None,
        "published_at": None,
    }

    pw = sync_playwright().start()
    ctx = None
    try:
        ctx = _launch_persistent_context(pw, profile_dir, headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(45000)
        page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)

        if not _is_logged_in(page):
            result["status"] = "LOGIN_REQUIRED"
            result["message"] = (
                "YouTube 登录态不存在或已失效，请先执行一次交互登录："
                "/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
                f"{Path(__file__).resolve()} --login"
            )
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(
                f"LOGIN_REQUIRED: Run once to sign in:\n"
                f"  /Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3 "
                f"{Path(__file__).resolve()} --login",
                file=sys.stderr,
            )
            return 2

        if not _ensure_post_dialog_visible(page):
            result["message"] = "已登录，但未在频道帖子页找到发帖编辑框 (ytd-backstage-post-dialog-renderer)"
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1

        before_ids = _collect_post_ids(page)
        dialog = page.locator("ytd-backstage-post-dialog-renderer").first

        if images:
            result["uploaded_preview_count"] = _upload_post_images(page, dialog, images)

        box = dialog.locator("#contenteditable-root[contenteditable='true'], div[contenteditable='true']").first
        box.wait_for(state="visible", timeout=15000)
        box.click()
        page.keyboard.press("Meta+A" if sys.platform == "darwin" else "Control+A")
        page.keyboard.press("Backspace")
        try:
            box.fill(text)
        except Exception:
            page.keyboard.insert_text(text)

        try:
            box.evaluate(
                "el => { el.dispatchEvent(new Event('input', { bubbles: true })); "
                "el.dispatchEvent(new Event('change', { bubbles: true })); }"
            )
        except Exception:
            pass
        page.wait_for_timeout(500)
        _dismiss_hashtag_dropdown(page)

        if settle_seconds > 0:
            time.sleep(settle_seconds)

        submit_btn = dialog.locator(
            "#submit-button button, ytd-button-renderer#submit-button button, #submit-button"
        ).first
        submit_btn.wait_for(state="visible", timeout=15000)

        for _ in range(20):
            disabled_attr = submit_btn.get_attribute("disabled")
            aria_disabled = submit_btn.get_attribute("aria-disabled")
            if disabled_attr is None and aria_disabled != "true":
                break
            page.wait_for_timeout(500)

        if draft_only:
            result["status"] = "DRAFT_READY"
            _export_storage_state(ctx, cookie_out)
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        submit_btn.click(timeout=10000)

        new_post_id = None
        for _ in range(20):
            page.wait_for_timeout(1000)
            after_ids = _collect_post_ids(page)
            for pid in after_ids:
                if pid not in before_ids:
                    new_post_id = pid
                    break
            if new_post_id:
                break

        if not new_post_id:
            page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)
            after_ids = _collect_post_ids(page)
            for pid in after_ids:
                if pid not in before_ids:
                    new_post_id = pid
                    break

        _export_storage_state(ctx, cookie_out)
        result["status"] = "SUCCESS"
        result["post_id"] = new_post_id
        result["post_url"] = f"https://www.youtube.com/post/{new_post_id}" if new_post_id else posts_url
        result["published_at"] = datetime.now(timezone.utc).isoformat()
        # Persist early receipt before polling/posting self-comment
        snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        self_comment_text = str(payload.get("self_comment") or "").strip()
        if self_comment_text and new_post_id:
            try:
                import self_comment as _self_comment

                comment_res = _self_comment.post_youtube_self_comment(
                    page,
                    result["post_url"],
                    self_comment_text,
                    source=str(payload.get("self_comment_source") or "auto_generated"),
                    max_wait_seconds=int(payload.get("comment_timeout", 300)),
                )
            except Exception as comment_exc:
                comment_res = {
                    "status": "FAILED",
                    "post_url": result["post_url"],
                    "comment": self_comment_text,
                    "message": str(comment_exc),
                }
            result["self_comment"] = comment_res
            snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print(f"Saved YouTube post record: {snap_path}")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        result["message"] = str(exc)
        snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"ERROR: YouTube post publish failed: {exc}", file=sys.stderr)
        return 1
    finally:
        _close_persistent_browser_bounded(pw, ctx, profile_dir)


def _needs_patchright_delegation() -> bool:
    try:
        import patchright.sync_api  # noqa: F401

        return False
    except ImportError:
        return SAU_PYTHON.is_file()


def _delegate_to_sau_worker(worker_payload: dict[str, Any]) -> int:
    """Run browser phase inside social-auto-upload's Patchright Python environment."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(worker_payload, tf, ensure_ascii=False, indent=2)
        payload_path = Path(tf.name)
    try:
        proc = subprocess.run([str(SAU_PYTHON), str(Path(__file__).resolve()), "--_worker", str(payload_path)])
        return proc.returncode
    finally:
        payload_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish article Markdown + images to YouTube Community Posts.")
    parser.add_argument("--login", action="store_true", help="Open Chrome for one-time YouTube login.")
    parser.add_argument("--check", action="store_true", help="Check whether the saved YouTube session is valid.")
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md file.")
    parser.add_argument("--channel-id", default=DEFAULT_CHANNEL_ID, help=f"YouTube channel ID (default: {DEFAULT_CHANNEL_ID}).")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR, help="Persistent Chrome user_data_dir.")
    parser.add_argument("--cookie-out", type=Path, default=DEFAULT_COOKIE_OUT, help="Optional storage_state JSON sync target.")
    parser.add_argument("--max-images", type=int, default=5, help="Max local images to attach (default: 5).")
    parser.add_argument("--settle-seconds", type=float, default=3.0, help="Seconds to wait before clicking Post (default: 3.0).")
    parser.add_argument("--draft-only", action="store_true", help="Fill text and upload images, then stop without clicking Post.")
    parser.add_argument("--self-comment", default="", help="Optional explicit self-comment text (overrides <!-- SELF_COMMENT --> and auto generation).")
    parser.add_argument("--enable-self-comment", action="store_true", help="Opt in to automatic self-comment after publishing (default: disabled; use post_self_comment.py after manual confirmation).")
    parser.add_argument("--no-self-comment", action="store_true", help="Deprecated no-op; self-comment is now disabled by default.")
    parser.add_argument("--comment-timeout", type=int, default=300, help="Max seconds to poll for comment box readiness when --enable-self-comment is set (default: 300).")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep youtube-post-*.json receipt file after successful publish.")
    parser.add_argument("--dry-run", action="store_true", help="Parse Markdown and check images without opening browser.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--headless", dest="headless", action="store_true", help="Run browser headlessly (default).")
    mode_group.add_argument("--headed", dest="headless", action="store_false", help="Run browser with visible UI.")
    parser.set_defaults(headless=True)
    parser.add_argument("--_worker", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args._worker is not None:
        worker_payload = json.loads(args._worker.read_text(encoding="utf-8"))
        action = worker_payload["action"]
        if action == "login":
            return run_login(
                Path(worker_payload["profile_dir"]),
                worker_payload["channel_id"],
                Path(worker_payload["cookie_out"]) if worker_payload.get("cookie_out") else None,
            )
        if action == "check":
            return run_check(
                Path(worker_payload["profile_dir"]),
                worker_payload["channel_id"],
                Path(worker_payload["cookie_out"]) if worker_payload.get("cookie_out") else None,
                bool(worker_payload.get("headless", True)),
            )
        return run_browser_publish(worker_payload)

    profile_dir = args.profile_dir.expanduser().resolve()
    cookie_out = args.cookie_out.expanduser().resolve() if args.cookie_out else None

    if args.login:
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker(
                {
                    "action": "login",
                    "profile_dir": str(profile_dir),
                    "channel_id": args.channel_id,
                    "cookie_out": str(cookie_out) if cookie_out else None,
                }
            )
        return run_login(profile_dir, args.channel_id, cookie_out)

    if args.check:
        if _needs_patchright_delegation():
            return _delegate_to_sau_worker(
                {
                    "action": "check",
                    "profile_dir": str(profile_dir),
                    "channel_id": args.channel_id,
                    "cookie_out": str(cookie_out) if cookie_out else None,
                    "headless": args.headless,
                }
            )
        return run_check(profile_dir, args.channel_id, cookie_out, args.headless)

    if not args.md:
        print("ERROR: --md is required unless --login or --check is specified.", file=sys.stderr)
        return 1

    md_path = args.md.expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    parsed = parse_article_for_youtube(md_path, max_images=max(0, args.max_images))
    if parsed["missing_images"]:
        print(f"ERROR: Missing local image(s): {', '.join(parsed['missing_images'])}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="yt_post_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        prepared_images, image_details = prepare_images_for_youtube(
            parsed["image_paths"],
            temp_dir=None if args.dry_run else tmp_dir,
        )

        snap_path = md_path.parent / f"youtube-post-{md_path.stem}.json"

        comment_text = ""
        comment_source = "disabled"
        if args.enable_self_comment and not args.no_self_comment and not args.draft_only:
            import self_comment as _self_comment

            comment_text, comment_source = _self_comment.extract_or_generate_self_comment(
                md_path,
                override=args.self_comment,
                platform="youtube",
            )

        if args.dry_run:
            preview = {
                "dry_run": True,
                "md": str(md_path),
                "channel_id": args.channel_id,
                "channel_posts_url": f"https://www.youtube.com/channel/{args.channel_id}/posts",
                "title": parsed["title"],
                "char_count": parsed["char_count"],
                "text": parsed["text"],
                "images": image_details,
                "self_comment": {"text": comment_text, "source": comment_source, "timeout": args.comment_timeout},
                "snapshot_path": str(snap_path),
            }
            print(json.dumps(preview, ensure_ascii=False, indent=2))
            return 0

        worker_payload = {
            "action": "publish",
            "md": str(md_path),
            "channel_id": args.channel_id,
            "profile_dir": str(profile_dir),
            "cookie_out": str(cookie_out) if cookie_out else None,
            "headless": args.headless,
            "draft_only": args.draft_only,
            "settle_seconds": args.settle_seconds,
            "self_comment": comment_text,
            "self_comment_source": comment_source,
            "comment_timeout": max(0, args.comment_timeout),
            "title": parsed["title"],
            "text": parsed["text"],
            "char_count": parsed["char_count"],
            "images": [str(p) for p in prepared_images],
            "snapshot_path": str(snap_path),
        }

        if _needs_patchright_delegation():
            rc = _delegate_to_sau_worker(worker_payload)
        else:
            rc = run_browser_publish(worker_payload)
        if rc == 0 and not args.keep_receipt:
            snap_path.unlink(missing_ok=True)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
