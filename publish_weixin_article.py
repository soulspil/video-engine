#!/usr/bin/env python3
"""Sync a finished publish-tech-article Markdown file to WeChat Official Account drafts via @wechatsync/cli.

Plan A only: writes rich inline-styled HTML (without toolbar/script or duplicate H1), images,
and cover into the WeChat Official Account draft box via the local Chrome extension. Final
review, AI disclosure checkbox, and publishing remain manual on mp.weixin.qq.com.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import export_article_html
import publish_toutiao

WECHAT_TITLE_LIMIT = 64
H1_BLOCK_RE = re.compile(r"^\s*<h1\b[^>]*>.*?</h1>\s*", re.IGNORECASE | re.DOTALL)
TRAILING_TAGS_P_RE = re.compile(
    r"\s*<p\b[^>]*>\s*(?:#[^\s#<]+(?:\s+#[^\s#<]+)*)\s*</p>\s*$",
    re.IGNORECASE,
)


def _fit_weixin_title(title: str, limit: int = WECHAT_TITLE_LIMIT) -> str:
    clean = re.sub(r"\s+", " ", title).strip()
    if len(clean) <= limit:
        return clean
    return clean[:limit].rstrip("，。；：、！？—- ")


def build_weixin_html(
    md_path: Path,
    *,
    embed_data_uri: bool = False,
    keep_trailing_tags: bool = False,
) -> tuple[str, str, int, list[str]]:
    """Build a minimal HTML document containing only inline-styled article body HTML.

    Strips the preview toolbar/script and leading H1 (since wechatsync sets the title separately).
    """
    md_text = md_path.read_text(encoding="utf-8")
    if embed_data_uri:
        title, inner_html, img_count, missing = export_article_html.markdown_to_rich_html(
            md_text, md_path.parent
        )
    else:
        # Leave local image paths untouched so @wechatsync/cli uploads them via uploadImageChunked.
        lines = md_text.splitlines()
        rewritten: list[str] = []
        img_paths: list[str] = []
        for raw in lines:
            m = export_article_html.IMG_LINE_RE.match(raw.strip())
            if m:
                ref = m.group(2).strip()
                resolved = (md_path.parent / ref).resolve()
                if resolved.is_file():
                    img_paths.append(str(resolved))
                    alt = html.escape(m.group(1).strip())
                    rewritten.append(f"__WX_IMG_PLACEHOLDER_{len(img_paths) - 1}__{alt}__")
                    continue
            rewritten.append(raw)
        title, inner_html, _, missing = export_article_html.markdown_to_rich_html(
            "\n".join(rewritten), md_path.parent
        )
        img_count = len(img_paths)
        for idx, abs_path in enumerate(img_paths):
            pattern = re.compile(
                rf"<p[^>]*>\s*__WX_IMG_PLACEHOLDER_{idx}__(.*?)__\s*</p>"
            )
            inner_html = pattern.sub(
                lambda mm, p=abs_path: (
                    '<p style="text-align:center;margin:22px 0 8px;">'
                    f'<img src="{html.escape(p, quote=True)}" alt="{mm.group(1)}" '
                    'style="max-width:100%;height:auto;border-radius:8px;display:block;margin:0 auto;" />'
                    "</p>"
                ),
                inner_html,
            )

    inner_html = H1_BLOCK_RE.sub("", inner_html, count=1).strip()
    if not keep_trailing_tags:
        inner_html = TRAILING_TAGS_P_RE.sub("", inner_html).strip()

    safe_title = html.escape(title)
    doc = (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8" />\n'
        f"<title>{safe_title}</title>\n"
        "</head>\n<body>\n"
        f"{inner_html}\n"
        "</body>\n</html>\n"
    )
    return title, doc, img_count, missing


def check_weixin_auth(token: str, timeout_ms: int = 30000) -> dict:
    """Verify the Wechatsync extension is connected and logged into WeChat Official Account."""
    env = os.environ.copy()
    if token:
        env["WECHATSYNC_TOKEN"] = token
    proc = subprocess.run(
        [publish_toutiao.WECHATSYNC_BIN, "--timeout", str(timeout_ms), "auth", "weixin"],
        input="n\n",
        text=True,
        capture_output=True,
        env=env,
    )
    combined = publish_toutiao._strip_ansi(
        (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    ).strip()
    if "需要安装 Chrome 扩展" in combined or "扩展连接超时" in combined or "Chrome Extension 未连接" in combined:
        return {"status": "SKIPPED_NO_EXTENSION", "detail": combined}
    if "已登录" in combined:
        user = ""
        m = re.search(r"用户:\s*(.+)", combined)
        if m:
            user = m.group(1).strip()
        return {"status": "LOGGED_IN", "user": user, "detail": combined}
    return {"status": "LOGIN_REQUIRED", "detail": combined}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync finished article Markdown to WeChat Official Account drafts via @wechatsync/cli."
    )
    parser.add_argument("--md", type=Path, required=True, help="Path to finished article-{HHMM}.md file.")
    parser.add_argument("--title", default=None, help="Override article title (<=64 chars).")
    parser.add_argument("--cover", default=None, help="Cover image path or URL (defaults to first local image).")
    parser.add_argument("--token", default=None, help="Wechatsync MCP token (or WECHATSYNC_TOKEN / ~/.config/wechatsync/token).")
    parser.add_argument("--timeout", type=int, default=30000, help="Extension bridge timeout in ms (default: 30000).")
    parser.add_argument("--local-img-upload", action="store_true", help="Deprecated no-op; local file upload is now the default to prevent WeChat stripping base64 data URIs.")
    parser.add_argument("--embed-data-uri", action="store_true", help="Opt in to embedding base64 data URIs instead of uploading local image files.")
    parser.add_argument("--keep-tags", action="store_true", help="Keep trailing #hashtag line in WeChat article body.")
    parser.add_argument("--check-auth", action="store_true", help="Only check WeChat Official Account login status via Wechatsync.")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep weixin-*.json receipt file after success.")
    parser.add_argument("--headless", action="store_true", help="Accepted for publish_article_all.py compatibility (no-op).")
    parser.add_argument("--draft-only", action="store_true", help="Accepted for publish_article_all.py compatibility (always draft-only).")
    parser.add_argument("--dry-run", action="store_true", help="Preview HTML export and sync command without pushing.")
    args = parser.parse_args()

    token = publish_toutiao.resolve_token(args.token)
    if not Path(publish_toutiao.WECHATSYNC_BIN).exists():
        print(json.dumps({"status": "FAILED", "error": f"wechatsync not found: {publish_toutiao.WECHATSYNC_BIN}"}, ensure_ascii=False))
        return 1

    if args.check_auth:
        if not token:
            print(json.dumps({"status": "FAILED", "error": "missing WECHATSYNC_TOKEN (~/.config/wechatsync/token)"}, ensure_ascii=False))
            return 1
        publish_toutiao.ensure_wechatsync_bridge_daemon(token)
        auth_res = check_weixin_auth(token, args.timeout)
        print(json.dumps(auth_res, ensure_ascii=False))
        return 0 if auth_res["status"] == "LOGGED_IN" else 2

    md_path = args.md.resolve()
    if not md_path.is_file():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    meta = publish_toutiao.parse_article_md(md_path)
    if meta["missing_images"]:
        print(f"ERROR: Missing local image(s): {', '.join(meta['missing_images'])}", file=sys.stderr)
        return 1

    extracted_title, html_doc, img_count, html_missing = build_weixin_html(
        md_path,
        embed_data_uri=args.embed_data_uri,
        keep_trailing_tags=args.keep_tags,
    )
    if html_missing:
        print(f"ERROR: Missing image(s) during HTML build: {', '.join(html_missing)}", file=sys.stderr)
        return 1

    title = _fit_weixin_title(args.title or extracted_title or meta["title"])
    cover = args.cover
    if not cover and meta["local_images"]:
        cover = str(meta["local_images"][0])

    if args.dry_run:
        payload = {
            "status": "DRY_RUN",
            "md": str(md_path),
            "platform": "weixin",
            "mode": "draft_only",
            "title": title,
            "title_len": len(title),
            "cover": cover,
            "images": img_count,
            "image_transport": "data_uri" if args.embed_data_uri else "local_upload",
            "html_bytes": len(html_doc.encode("utf-8")),
            "has_toolbar": "copy-btn" in html_doc or "一键复制全文" in html_doc,
            "has_script": "<script" in html_doc.lower(),
            "has_h1": bool(re.search(r"<h1\b", html_doc, re.IGNORECASE)),
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    if not token:
        print(json.dumps({"status": "FAILED", "error": "missing WECHATSYNC_TOKEN (~/.config/wechatsync/token)"}, ensure_ascii=False))
        return 1

    bridge_state = publish_toutiao.ensure_wechatsync_bridge_daemon(token)
    if not bridge_state.get("connected"):
        print(
            f"[Wechatsync Bridge] 常驻桥接服务已监听 9527/9528（当前扩展连接状态: {bridge_state.get('connected')}），等待扩展连接...",
            file=sys.stderr,
        )

    env = os.environ.copy()
    env["WECHATSYNC_TOKEN"] = token

    tmp_html_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
            tf.write(html_doc)
            tmp_html_path = Path(tf.name)

        cmd = [
            publish_toutiao.WECHATSYNC_BIN,
            "--timeout",
            str(args.timeout),
            "sync",
            str(tmp_html_path),
            "-p",
            "weixin",
            "-t",
            title,
        ]
        if cover:
            cmd.extend(["--cover", cover])

        proc = subprocess.run(
            cmd,
            input="n\n",
            text=True,
            capture_output=True,
            env=env,
        )
    finally:
        if tmp_html_path is not None:
            tmp_html_path.unlink(missing_ok=True)

    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    clean_out = publish_toutiao._strip_ansi(combined).strip()
    if clean_out:
        print(clean_out, file=sys.stderr)

    outcome = publish_toutiao.parse_sync_output(combined, ["weixin"])
    draft_url = outcome["urls"].get("weixin", "")
    snap_path = md_path.parent / f"weixin-{md_path.stem}.json"

    payload = {
        "status": outcome["status"],
        "mode": "draft_only",
        "md": str(md_path),
        "title": title,
        "cover": cover,
        "images": img_count,
        "url": draft_url,
        "results": outcome["results"],
        "urls": outcome["urls"],
    }

    if outcome["status"] == "SKIPPED_NO_EXTENSION":
        rc = 2
    elif outcome["status"] == "SUCCESS":
        rc = 0
    else:
        rc = 1

    if rc == 0 and not args.keep_receipt:
        snap_path.unlink(missing_ok=True)
    else:
        snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(payload, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
