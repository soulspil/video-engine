#!/usr/bin/env python3
"""Sync a finished publish-tech-article Markdown file to Toutiao (and optional platforms) via @wechatsync/cli."""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import toutiao_finalize

WECHATSYNC_BIN = "/opt/homebrew/bin/wechatsync"
WECHATSYNC_CLI_DIR = "/opt/homebrew/lib/node_modules/@wechatsync/cli"
DEFAULT_TOKEN_FILE = Path.home() / ".config" / "wechatsync" / "token"
BRIDGE_STATUS_URL = "http://127.0.0.1:9528/status"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def ensure_wechatsync_bridge_daemon(token: str) -> dict:
    """Ensure a persistent PRIMARY Wechatsync WebSocket/HTTP bridge (9527/9528) is running so Chrome MV3 extension stays connected."""
    def _check_status() -> dict | None:
        try:
            with urllib.request.urlopen(BRIDGE_STATUS_URL, timeout=1.5) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    status = _check_status()
    if status is not None:
        return status

    if not Path(WECHATSYNC_CLI_DIR).exists():
        return {"connected": False, "mode": "missing_cli"}

    # Spawn a lightweight persistent primary bridge on 9527 (WS) / 9528 (HTTP) matching @wechatsync/cli protocol
    daemon_js = r"""
const http = require('http');
const { WebSocketServer, WebSocket } = require('/opt/homebrew/lib/node_modules/@wechatsync/cli/node_modules/ws');
const port = parseInt(process.env.SYNC_WS_PORT || '9527', 10);
const token = process.env.WECHATSYNC_TOKEN || process.env.MCP_TOKEN || '';
let client = null;
const pending = new Map();
const wss = new WebSocketServer({ port });
wss.on('connection', (ws) => {
  client = ws;
  ws.on('message', (raw) => {
    try {
      const msg = JSON.parse(raw.toString());
      const p = pending.get(msg.id);
      if (!p) return;
      clearTimeout(p.timer);
      pending.delete(msg.id);
      if (msg.error) p.reject(new Error(msg.error.message || 'Extension error'));
      else p.resolve(msg.result);
    } catch {}
  });
  ws.on('close', () => { if (client === ws) client = null; });
  ws.on('error', () => {});
});
const server = http.createServer((req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, GET, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') { res.writeHead(200); res.end(); return; }
  if (req.method === 'GET' && req.url === '/status') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ connected: !!(client && client.readyState === WebSocket.OPEN), mode: 'primary' }));
    return;
  }
  if (req.method === 'POST' && req.url === '/request') {
    let body = '';
    req.on('data', (c) => body += c);
    req.on('end', () => {
      if (!client || client.readyState !== WebSocket.OPEN) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Extension not connected' }));
        return;
      }
      try {
        const { method, params } = JSON.parse(body);
        const id = `${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
        const timer = setTimeout(() => {
          pending.delete(id);
          res.writeHead(500, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: `Request timeout: ${method}` }));
        }, 360000);
        pending.set(id, {
          timer,
          resolve: (result) => {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ result }));
          },
          reject: (err) => {
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: err.message }));
          },
        });
        client.send(JSON.stringify({ id, method, token, params }));
      } catch (e) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: e.message }));
      }
    });
    return;
  }
  res.writeHead(404); res.end('Not found');
});
server.listen(port + 1);
"""
    env = os.environ.copy()
    if token:
        env["WECHATSYNC_TOKEN"] = token
    subprocess.Popen(
        ["/opt/homebrew/bin/node", "-e", daemon_js],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    for _ in range(10):
        time.sleep(0.3)
        status = _check_status()
        if status is not None:
            return status
    return {"connected": False, "mode": "starting"}


def _strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def parse_article_md(md_path: Path) -> dict:
    """Extract title and local image paths from an article Markdown file."""
    text = md_path.read_text(encoding="utf-8")
    title = ""
    for line in text.splitlines():
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            title = m.group(1).strip()
            break
    if not title:
        title = md_path.stem

    local_images: list[Path] = []
    missing_images: list[str] = []
    for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
        ref = m.group(1).strip()
        if ref.startswith(("http://", "https://", "data:")):
            continue
        resolved = (md_path.parent / ref).resolve()
        if resolved.exists():
            local_images.append(resolved)
        else:
            missing_images.append(ref)

    cleaned_text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    has_captions = bool(re.search(r"(?m)^▲\s+.+$", cleaned_text))

    return {
        "title": title,
        "local_images": local_images,
        "missing_images": missing_images,
        "has_captions": has_captions,
    }


def embed_local_images_as_data_uri(md_path: Path, text: str) -> str:
    """Convert local image refs to data URIs so Toutiao uploads them inside publish() with page signatures."""

    def _to_data_uri(ref: str) -> str | None:
        if ref.startswith(("http://", "https://", "data:")):
            return None
        resolved = (md_path.parent / ref).resolve()
        mime = mimetypes.guess_type(str(resolved))[0] or "image/png"
        b64 = base64.b64encode(resolved.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"

    def _replace_md(m: re.Match[str]) -> str:
        alt, ref = m.group(1), m.group(2).strip()
        uri = _to_data_uri(ref)
        return f"![{alt}]({uri})" if uri else m.group(0)

    def _replace_html(m: re.Match[str]) -> str:
        prefix, ref, suffix = m.group(1), m.group(2).strip(), m.group(3)
        uri = _to_data_uri(ref)
        return f"{prefix}{uri}{suffix}" if uri else m.group(0)

    out = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    out = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _replace_md, out)
    out = re.sub(r"(<img[^>]+src=[\"'])([^\"']+)([\"'][^>]*>)", _replace_html, out, flags=re.IGNORECASE)
    return out


def resolve_token(explicit_token: str | None) -> str:
    """Resolve WECHATSYNC_TOKEN from CLI flag, env vars, or ~/.config/wechatsync/token."""
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    for env_key in ("WECHATSYNC_TOKEN", "MCP_TOKEN"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    if DEFAULT_TOKEN_FILE.exists():
        val = DEFAULT_TOKEN_FILE.read_text(encoding="utf-8").strip()
        if val:
            return val
    return ""


def parse_sync_output(raw_output: str, platforms: list[str]) -> dict:
    """Determine actual sync outcome since @wechatsync/cli exits 0 even on partial/request failures."""
    clean = _strip_ansi(raw_output)
    if (
        "需要安装 Chrome 扩展" in clean
        or "扩展连接超时" in clean
        or "Chrome Extension 未连接" in clean
    ):
        return {"status": "SKIPPED_NO_EXTENSION", "results": {}, "urls": {}}

    results: dict[str, str] = {}
    urls: dict[str, str] = {}
    lines = clean.splitlines()
    for idx, line in enumerate(lines):
        s = line.strip()
        for plat in platforms:
            if re.match(rf"^✓\s+{re.escape(plat)}\b", s):
                results[plat] = "draft" if "(草稿)" in s else "success"
                if idx + 1 < len(lines):
                    next_s = lines[idx + 1].strip()
                    if next_s.startswith(("http://", "https://")):
                        urls[plat] = next_s
            elif re.match(rf"^✗\s+{re.escape(plat)}\b", s):
                err_msg = lines[idx + 1].strip() if idx + 1 < len(lines) else "unknown error"
                results[plat] = f"failed: {err_msg}"

    if "同步失败" in clean and not any(v in ("draft", "success") for v in results.values()):
        return {"status": "FAILED", "results": results, "urls": urls}

    if platforms and all(results.get(p) in ("draft", "success") for p in platforms):
        return {"status": "SUCCESS", "results": results, "urls": urls}
    if any(results.get(p) in ("draft", "success") for p in platforms):
        return {"status": "PARTIAL", "results": results, "urls": urls}
    return {"status": "FAILED", "results": results, "urls": urls}


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync finished article Markdown to Toutiao via wechatsync + Playwright finalize (with Playwright direct fallback).")
    parser.add_argument("--login", action="store_true", help="Open Chrome for one-time Toutiao Playwright QR login.")
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md file.")
    parser.add_argument("--draft-url", default=None, help="Existing Toutiao draft URL (?pgc_id=...) to skip wechatsync and finalize directly.")
    parser.add_argument("--direct-playwright", action="store_true", help="Skip Wechatsync and create/publish directly via authorized Playwright session.")
    parser.add_argument("--platforms", default="toutiao", help="Comma-separated target platforms (default: toutiao).")
    parser.add_argument("--title", default=None, help="Override article title.")
    parser.add_argument("--cover", default=None, help="Cover image path or URL (defaults to first local image in article).")
    parser.add_argument("--token", default=None, help="Wechatsync MCP token (or use WECHATSYNC_TOKEN / ~/.config/wechatsync/token).")
    parser.add_argument("--timeout", type=int, default=30000, help="Extension bridge timeout in ms (default: 30000).")
    parser.add_argument("--settle-seconds", type=int, default=10, help="Seconds to stay on draft page after setting covers before publish (default: 10).")
    parser.add_argument("--draft-only", action="store_true", help="Fill triple covers and declaration, wait settle-seconds, then stop without clicking Publish.")
    parser.add_argument("--self-comment", default="", help="Optional explicit self-comment text (overrides <!-- SELF_COMMENT --> and auto generation).")
    parser.add_argument("--enable-self-comment", action="store_true", help="Opt in to automatic self-comment after approval (default: disabled; use post_self_comment.py after manual confirmation).")
    parser.add_argument("--no-self-comment", action="store_true", help="Deprecated no-op; self-comment is now disabled by default.")
    parser.add_argument("--comment-timeout", type=int, default=300, help="Max seconds to poll Toutiao review status when --enable-self-comment is set (default: 300).")
    parser.add_argument("--skip-finalize", action="store_true", help="Only run Wechatsync draft sync; skip Playwright cover/publish step.")
    parser.add_argument("--headless", action="store_true", help="Run Playwright Chrome headlessly during finalize/direct step.")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep toutiao-synced-*.json receipt file after successful publish.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and preview command without syncing.")
    args = parser.parse_args()

    if not args.dry_run and toutiao_finalize._needs_patchright_delegation():
        proc = subprocess.run([str(toutiao_finalize.SAU_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])
        return proc.returncode

    if args.login:
        return toutiao_finalize.run_login(toutiao_finalize.DEFAULT_PROFILE_DIR)

    if not args.md:
        print("ERROR: --md is required unless --login is specified.", file=sys.stderr)
        return 1

    md_path = args.md.resolve()
    if not md_path.exists():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    meta = parse_article_md(md_path)
    if meta["missing_images"]:
        print(f"ERROR: Missing local image(s): {', '.join(meta['missing_images'])}", file=sys.stderr)
        return 1

    title = toutiao_finalize._fit_toutiao_title(args.title or meta["title"], limit=30)
    cover = args.cover
    if not cover and meta["local_images"]:
        cover = str(meta["local_images"][0])

    comment_text = ""
    comment_source = "disabled"
    if args.enable_self_comment and not args.no_self_comment and not args.draft_only and not args.skip_finalize:
        import self_comment as _self_comment

        comment_text, comment_source = _self_comment.extract_or_generate_self_comment(
            md_path,
            override=args.self_comment,
            platform="toutiao",
        )

    platforms = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]

    use_direct_playwright = args.direct_playwright or (
        not args.draft_url
        and not args.skip_finalize
        and platforms == ["toutiao"]
        and meta.get("has_captions", False)
    )

    outcome: dict = {"status": "SKIPPED_NO_EXTENSION", "results": {}, "urls": {}}
    if args.draft_url:
        outcome = {
            "status": "SUCCESS",
            "results": {"toutiao": "draft"},
            "urls": {"toutiao": args.draft_url},
        }
    elif use_direct_playwright:
        if args.direct_playwright:
            print("使用 Playwright 直连通道新建图文并发布...")
        else:
            print("检测到正文含 ▲ 图注，自动使用 Playwright 直连通道写入头条原生图片描述框...")
        if args.dry_run:
            print(json.dumps({
                "status": "DRY_RUN",
                "channel": "direct_playwright",
                "title": title,
                "images": len(meta["local_images"]),
                "has_captions": meta.get("has_captions", False),
                "self_comment": {"text": comment_text, "source": comment_source, "timeout": args.comment_timeout},
            }, ensure_ascii=False))
            return 0
    else:
        token = resolve_token(args.token)
        has_cli = Path(WECHATSYNC_BIN).exists()
        if not args.dry_run and (not has_cli or not token):
            print("未检测到可用的 Wechatsync CLI/Token，自动切换为 Playwright 直连发布通道...")
        else:
            bridge_state = ensure_wechatsync_bridge_daemon(token)
            if not bridge_state.get("connected"):
                print(f"[Wechatsync Bridge] 常驻桥接服务已监听 9527/9528（当前扩展连接状态: {bridge_state.get('connected')}），等待扩展连接...")
            env = os.environ.copy()
            if token:
                env["WECHATSYNC_TOKEN"] = token

            tmp_md_path: Path | None = None
            sync_target = md_path
            if not args.dry_run and meta["local_images"]:
                raw_text = md_path.read_text(encoding="utf-8")
                embedded_text = embed_local_images_as_data_uri(md_path, raw_text)
                with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
                    tf.write(embedded_text)
                    tmp_md_path = Path(tf.name)
                sync_target = tmp_md_path

            cmd = [
                WECHATSYNC_BIN,
                "--timeout",
                str(args.timeout),
                "sync",
                str(sync_target),
                "-p",
                ",".join(platforms),
                "-t",
                title,
            ]
            if cover:
                cmd.extend(["--cover", cover])
            if args.dry_run:
                cmd.append("--dry-run")

            try:
                proc = subprocess.run(
                    cmd,
                    input="n\n",
                    text=True,
                    capture_output=True,
                    env=env,
                )
            finally:
                if tmp_md_path is not None:
                    tmp_md_path.unlink(missing_ok=True)
            combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            print(_strip_ansi(combined).strip())

            if args.dry_run:
                return proc.returncode

            outcome = parse_sync_output(combined, platforms)

    snap_path = md_path.parent / f"toutiao-synced-{md_path.stem}.json"
    finalize_result: dict | None = None
    toutiao_draft_url = outcome["urls"].get("toutiao")
    need_direct_fallback = False
    if (
        not args.skip_finalize
        and "toutiao" in platforms
        and toutiao_draft_url
        and outcome["status"] in ("SUCCESS", "PARTIAL")
    ):
        finalize_result = toutiao_finalize.finalize_draft(
            draft_url=toutiao_draft_url,
            cover_paths=meta["local_images"][:3],
            profile_dir=toutiao_finalize.DEFAULT_PROFILE_DIR,
            settle_seconds=args.settle_seconds,
            publish=not args.draft_only,
            headless=args.headless,
            receipt_path=snap_path,
            self_comment=comment_text,
            self_comment_source=comment_source,
            comment_timeout=max(0, args.comment_timeout),
        )
        print("\nPlaywright 补封面与发布结果：")
        print(json.dumps(finalize_result, ensure_ascii=False, indent=2))
        if finalize_result.get("status") not in ("PUBLISHED", "DRAFT_FINALIZED"):
            outcome["status"] = "FAILED"
            outcome["results"]["toutiao"] = f"failed: {finalize_result.get('message') or finalize_result.get('status')}"
            if finalize_result.get("status") != "LOGIN_REQUIRED" and not args.draft_url:
                need_direct_fallback = True
    if (
        not args.skip_finalize
        and not args.draft_url
        and "toutiao" in platforms
        and (use_direct_playwright or need_direct_fallback or outcome["status"] in ("SKIPPED_NO_EXTENSION", "FAILED"))
        and not (finalize_result and finalize_result.get("status") in ("PUBLISHED", "DRAFT_FINALIZED", "LOGIN_REQUIRED"))
    ):
        if need_direct_fallback:
            print("\nWechatsync 草稿补封面发布失败，自动切换 Playwright 直连新建兜底发布...")
        elif outcome["status"] in ("SKIPPED_NO_EXTENSION", "FAILED") and not use_direct_playwright:
            print(f"\nWechatsync 状态为 {outcome['status']}，自动启动 Playwright 直连兜底发布...")
        finalize_result = toutiao_finalize.publish_from_markdown(
            md_path=md_path,
            title=title,
            cover_paths=meta["local_images"][:3],
            profile_dir=toutiao_finalize.DEFAULT_PROFILE_DIR,
            settle_seconds=args.settle_seconds,
            publish=not args.draft_only,
            headless=args.headless,
            receipt_path=snap_path,
            self_comment=comment_text,
            self_comment_source=comment_source,
            comment_timeout=max(0, args.comment_timeout),
        )
        print("\nPlaywright 直连发布结果：")
        print(json.dumps(finalize_result, ensure_ascii=False, indent=2))
        if finalize_result.get("status") in ("PUBLISHED", "DRAFT_FINALIZED"):
            outcome = {
                "status": "SUCCESS",
                "results": {
                    "toutiao": "published_direct" if finalize_result.get("status") == "PUBLISHED" else "draft_direct"
                },
                "urls": {"toutiao": finalize_result.get("url", "")},
            }
        else:
            outcome = {
                "status": "FAILED",
                "results": {
                    "toutiao": f"failed: {finalize_result.get('message') or finalize_result.get('status')}"
                },
                "urls": {"toutiao": finalize_result.get("url", "")},
            }

    payload = {
        "status": outcome["status"],
        "md": str(md_path),
        "title": title,
        "cover": cover,
        "platforms": platforms,
        "results": outcome["results"],
        "urls": outcome["urls"],
        "finalize": finalize_result,
        "self_comment": finalize_result.get("self_comment") if isinstance(finalize_result, dict) else None,
    }
    if finalize_result and finalize_result.get("status") == "LOGIN_REQUIRED":
        rc = 2
    elif outcome["status"] == "SKIPPED_NO_EXTENSION":
        rc = 2
    elif outcome["status"] in ("SUCCESS", "PARTIAL"):
        if finalize_result and finalize_result.get("status") not in ("PUBLISHED", "DRAFT_FINALIZED"):
            rc = 1
        else:
            rc = 0
    else:
        rc = 1

    if rc == 0 and not args.keep_receipt:
        snap_path.unlink(missing_ok=True)
    else:
        snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved sync record: {snap_path}")
    print(json.dumps(payload, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
