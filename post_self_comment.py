#!/usr/bin/env python3
"""Standalone self-comment poster for Toutiao, YouTube Community, Douyin, and Baijiahao.

Intended for manual post-review confirmation: publish first (now skips
self-comment by default), wait until you confirm review has passed, then run
this script on demand to submit the first comment.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import self_comment  # noqa: E402

PGC_ID_URL_RE = re.compile(r"/(?:article|item)/(\d+)")
DIGITS_ONLY_RE = re.compile(r"^\d{10,}$")
HEADING_H1_RE = re.compile(r"^#\s+(.+)$")
VALID_PLATFORMS = ("toutiao", "youtube", "douyin", "baijiahao")
OK_STATUSES = frozenset({"COMMENTED", "ALREADY_COMMENTED"})


def extract_pgc_id(value: str) -> str:
    """Accept a raw Toutiao pgc_id or a /article/<id>/ or /item/<id>/ URL."""
    raw = (value or "").strip()
    if not raw:
        return ""
    m = PGC_ID_URL_RE.search(raw)
    if m:
        return m.group(1)
    if DIGITS_ONLY_RE.match(raw):
        return raw
    return raw


def _extract_h1_title(md_path: Path) -> str:
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines():
            m = HEADING_H1_RE.match(line.strip())
            if m:
                return m.group(1).strip()
    except Exception:
        pass
    return ""


def _read_receipt_targets(md_path: Path) -> dict[str, str]:
    """Best-effort lookup of pgc_id, post_url, and baijiahao_url from sibling receipt JSON files."""
    found: dict[str, str] = {}
    tt_receipt = md_path.parent / f"toutiao-synced-{md_path.stem}.json"
    if tt_receipt.is_file():
        try:
            data = json.loads(tt_receipt.read_text(encoding="utf-8"))
            fin = data.get("finalize") if isinstance(data, dict) else None
            pgc_id = ""
            if isinstance(fin, dict) and fin.get("pgc_id"):
                pgc_id = str(fin["pgc_id"])
            elif isinstance(data, dict) and data.get("pgc_id"):
                pgc_id = str(data["pgc_id"])
            if pgc_id:
                found["pgc_id"] = extract_pgc_id(pgc_id)
        except Exception:
            pass

    yt_receipt = md_path.parent / f"youtube-post-{md_path.stem}.json"
    if yt_receipt.is_file():
        try:
            data = json.loads(yt_receipt.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("post_url"):
                found["post_url"] = str(data["post_url"]).strip()
        except Exception:
            pass

    bjh_receipt = md_path.parent / f"baijiahao-{md_path.stem}.json"
    if bjh_receipt.is_file():
        try:
            data = json.loads(bjh_receipt.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                url = str(data.get("url") or "")
                if "baijiahao.baidu.com/s?id=" in url:
                    found["baijiahao_url"] = url.strip()
        except Exception:
            pass
    return found


def resolve_platforms(
    raw_platform: str,
    *,
    pgc_id: str,
    post_url: str,
    baijiahao_url: str = "",
) -> list[str]:
    """Determine target platform list from explicit --platform or available IDs/URLs."""
    text = (raw_platform or "").strip().lower()
    if text:
        if text == "all":
            return list(VALID_PLATFORMS)
        if text == "both":
            return ["toutiao", "youtube"]
        out: list[str] = []
        for tok in text.split(","):
            name = tok.strip()
            if name in VALID_PLATFORMS and name not in out:
                out.append(name)
        return out

    inferred: list[str] = []
    if pgc_id:
        inferred.append("toutiao")
    if post_url:
        inferred.append("youtube")
    if baijiahao_url:
        inferred.append("baijiahao")
    return inferred


def _has_patchright() -> bool:
    try:
        import patchright.sync_api  # noqa: F401

        return True
    except Exception:
        return False


def _delegate_to_sau_worker(payload: dict[str, Any]) -> int:
    fd, tmp_name = tempfile.mkstemp(prefix="post_self_comment_", suffix=".json")
    os.close(fd)
    worker_file = Path(tmp_name)
    try:
        worker_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([str(SAU_PYTHON), str(Path(__file__).resolve()), "--_worker", str(worker_file)])
        return proc.returncode
    finally:
        worker_file.unlink(missing_ok=True)


def _post_toutiao(payload: dict[str, Any]) -> dict[str, Any]:
    import toutiao_finalize
    from patchright.sync_api import sync_playwright

    profile_dir = Path(payload.get("toutiao_profile_dir") or toutiao_finalize.DEFAULT_PROFILE_DIR).expanduser().resolve()
    if not profile_dir.is_dir():
        return {
            "status": "LOGIN_REQUIRED",
            "pgc_id": payload["pgc_id"],
            "message": f"未找到头条 Playwright 登录态目录：{profile_dir}，请先运行 publish_toutiao.py --login 扫码登录一次。",
        }

    with sync_playwright() as p:
        ctx = toutiao_finalize._launch_persistent_chrome(p, profile_dir, headless=bool(payload.get("headless", True)))
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return self_comment.post_toutiao_self_comment(
                page,
                str(payload["pgc_id"]),
                str(payload["comment"]),
                source=str(payload.get("source") or "override"),
                max_wait_seconds=int(payload.get("timeout", 30)),
                skip_review_check=bool(payload.get("skip_review_check", False)),
            )
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def _post_youtube(payload: dict[str, Any]) -> dict[str, Any]:
    import publish_youtube_post as yt
    from patchright.sync_api import sync_playwright

    profile_dir = Path(payload.get("youtube_profile_dir") or yt.DEFAULT_PROFILE_DIR).expanduser().resolve()
    if not profile_dir.is_dir():
        return {
            "status": "LOGIN_REQUIRED",
            "post_url": payload["post_url"],
            "message": f"未找到 YouTube Playwright 登录态目录：{profile_dir}，请先运行 publish_youtube_post.py --login 登录一次。",
        }

    with sync_playwright() as p:
        ctx = yt._launch_persistent_context(p, profile_dir, headless=bool(payload.get("headless", True)))
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return self_comment.post_youtube_self_comment(
                page,
                str(payload["post_url"]),
                str(payload["comment"]),
                source=str(payload.get("source") or "override"),
                max_wait_seconds=int(payload.get("timeout", 30)),
            )
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def _post_douyin(payload: dict[str, Any]) -> dict[str, Any]:
    from patchright.sync_api import sync_playwright

    account = str(payload.get("douyin_account") or "default")
    cookie_file = SAU_DIR / "cookies" / f"douyin_{account}.json"
    if not cookie_file.is_file():
        return {
            "status": "LOGIN_REQUIRED",
            "message": f"未找到抖音 Cookie 文件：{cookie_file}，请先运行 publish_douyin_article.py --login 登录一次。",
        }

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=bool(payload.get("headless", True)),
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        try:
            ctx = browser.new_context(
                storage_state=str(cookie_file),
                viewport={"width": 1360, "height": 900},
            )
            page = ctx.new_page()
            return self_comment.post_douyin_self_comment(
                page,
                str(payload["comment"]),
                title=str(payload.get("title") or ""),
                source=str(payload.get("source") or "override"),
                max_wait_seconds=int(payload.get("timeout", 30)),
            )
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _post_baijiahao(payload: dict[str, Any]) -> dict[str, Any]:
    from patchright.sync_api import sync_playwright

    account = str(payload.get("baijiahao_account") or "default")
    cookie_file = SAU_DIR / "cookies" / f"baijiahao_{account}.json"
    if not cookie_file.is_file():
        return {
            "status": "LOGIN_REQUIRED",
            "message": f"未找到百家号 Cookie 文件：{cookie_file}，请先运行 publish_baijiahao_article.py --login 登录一次。",
        }

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=bool(payload.get("headless", True)),
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        try:
            ctx = browser.new_context(
                storage_state=str(cookie_file),
                viewport={"width": 1360, "height": 900},
            )
            page = ctx.new_page()
            return self_comment.post_baijiahao_self_comment(
                page,
                str(payload.get("baijiahao_url") or ""),
                str(payload["comment"]),
                title=str(payload.get("title") or ""),
                source=str(payload.get("source") or "override"),
                max_wait_seconds=int(payload.get("timeout", 30)),
            )
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _run_worker(payload: dict[str, Any]) -> int:
    platforms: list[str] = list(payload["platforms"])
    results: dict[str, Any] = {}
    dispatch = {
        "toutiao": _post_toutiao,
        "youtube": _post_youtube,
        "douyin": _post_douyin,
        "baijiahao": _post_baijiahao,
    }
    for plat in platforms:
        try:
            results[plat] = dispatch[plat](payload)
        except Exception as exc:
            results[plat] = {"status": "FAILED", "message": str(exc)}

    statuses = [str(r.get("status", "")) for r in results.values()]
    overall = (
        "SUCCESS"
        if statuses and all(s in OK_STATUSES for s in statuses)
        else ("LOGIN_REQUIRED" if statuses and all(s == "LOGIN_REQUIRED" for s in statuses) else "FAILED")
    )
    summary = {
        "status": overall,
        "comment": payload["comment"],
        "source": payload["source"],
        "platforms": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if overall == "SUCCESS":
        return 0
    if any(s == "LOGIN_REQUIRED" for s in statuses) and not any(s not in OK_STATUSES | {"LOGIN_REQUIRED"} for s in statuses):
        return 2
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Post a self-comment to already-published Toutiao, YouTube Community, Douyin, and/or Baijiahao posts."
    )
    parser.add_argument(
        "--platform",
        default="",
        help="Target platform(s): toutiao, youtube, douyin, baijiahao, both (toutiao+youtube), all, or comma-separated.",
    )
    parser.add_argument("--md", type=Path, default=None, help="Article Markdown path (extracts <!-- SELF_COMMENT -->, title, and sibling receipts).")
    parser.add_argument("--comment", default="", help="Explicit comment text (overrides <!-- SELF_COMMENT --> in --md).")
    parser.add_argument("--title", default="", help="Article/note title override for locating Douyin/Baijiahao posts.")
    parser.add_argument("--pgc-id", default="", help="Toutiao pgc_id or full article URL.")
    parser.add_argument("--post-url", default="", help="YouTube Community Post URL.")
    parser.add_argument("--baijiahao-url", default="", help="Optional Baijiahao public article URL (baijiahao.baidu.com/s?id=...).")
    parser.add_argument("--douyin-account", default="default", help="Douyin cookie alias (default: default).")
    parser.add_argument("--baijiahao-account", default="default", help="Baijiahao cookie alias (default: default).")
    parser.add_argument("--timeout", type=int, default=30, help="Max wait seconds per platform (default: 30).")
    parser.add_argument(
        "--skip-review-check",
        action="store_true",
        help="On Toutiao, go straight to the public article page without polling the creator list for 已发布.",
    )
    parser.add_argument("--toutiao-profile-dir", type=Path, default=None, help="Override Toutiao Playwright profile dir.")
    parser.add_argument("--youtube-profile-dir", type=Path, default=None, help="Override YouTube Playwright profile dir.")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--headless", dest="headless", action="store_true", help="Run browser headlessly (default).")
    mode_group.add_argument("--headed", dest="headless", action="store_false", help="Run browser with visible UI.")
    parser.set_defaults(headless=True)
    parser.add_argument("--dry-run", action="store_true", help="Print resolved targets and comment JSON without opening a browser.")
    parser.add_argument("--_worker", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args._worker is not None:
        return _run_worker(json.loads(args._worker.read_text(encoding="utf-8")))

    md_path = args.md.expanduser().resolve() if args.md else None
    if md_path is not None and not md_path.is_file():
        print(json.dumps({"status": "ERROR", "error": f"Markdown not found: {md_path}"}, ensure_ascii=False))
        return 1

    pgc_id = extract_pgc_id(args.pgc_id)
    post_url = args.post_url.strip()
    baijiahao_url = args.baijiahao_url.strip()
    title = args.title.strip()
    if md_path is not None:
        title = title or _extract_h1_title(md_path)
        if not pgc_id or not post_url or not baijiahao_url:
            receipt_targets = _read_receipt_targets(md_path)
            pgc_id = pgc_id or receipt_targets.get("pgc_id", "")
            post_url = post_url or receipt_targets.get("post_url", "")
            baijiahao_url = baijiahao_url or receipt_targets.get("baijiahao_url", "")

    platforms = resolve_platforms(
        args.platform,
        pgc_id=pgc_id,
        post_url=post_url,
        baijiahao_url=baijiahao_url,
    )
    if not platforms:
        print(
            json.dumps(
                {"status": "ERROR", "error": "无法确定目标平台，请传 --platform（如 douyin,baijiahao / all）或 --pgc-id / --post-url。"},
                ensure_ascii=False,
            )
        )
        return 1
    if "toutiao" in platforms and not pgc_id:
        print(json.dumps({"status": "ERROR", "error": "头条评论需要 --pgc-id（或文章链接 / 同目录回执 JSON）。"}, ensure_ascii=False))
        return 1
    if "youtube" in platforms and not post_url:
        print(json.dumps({"status": "ERROR", "error": "YouTube 评论需要 --post-url（或同目录回执 JSON）。"}, ensure_ascii=False))
        return 1
    if "douyin" in platforms and not title:
        print(json.dumps({"status": "ERROR", "error": "抖音评论需要 --title 或带 H1 的 --md 用于匹配作品。"}, ensure_ascii=False))
        return 1
    if "baijiahao" in platforms and not baijiahao_url and not title:
        print(json.dumps({"status": "ERROR", "error": "百家号评论需要 --baijiahao-url、--title 或带 H1 的 --md。"}, ensure_ascii=False))
        return 1

    comment_text = ""
    comment_source = ""
    if md_path is not None:
        comment_text, comment_source = self_comment.extract_or_generate_self_comment(
            md_path,
            override=args.comment,
        )
    elif args.comment.strip():
        comment_text = self_comment.sanitize_comment(args.comment)
        comment_source = "override"

    if not comment_text:
        print(json.dumps({"status": "ERROR", "error": "未找到评论内容，请提供 --comment 或带内容的 --md。"}, ensure_ascii=False))
        return 1

    payload: dict[str, Any] = {
        "platforms": platforms,
        "pgc_id": pgc_id,
        "post_url": post_url,
        "baijiahao_url": baijiahao_url,
        "title": title,
        "douyin_account": args.douyin_account,
        "baijiahao_account": args.baijiahao_account,
        "comment": comment_text,
        "source": comment_source,
        "timeout": max(0, args.timeout),
        "skip_review_check": bool(args.skip_review_check),
        "headless": bool(args.headless),
        "toutiao_profile_dir": str(args.toutiao_profile_dir.expanduser().resolve()) if args.toutiao_profile_dir else "",
        "youtube_profile_dir": str(args.youtube_profile_dir.expanduser().resolve()) if args.youtube_profile_dir else "",
    }

    if args.dry_run:
        print(json.dumps({"status": "DRY_RUN", **payload}, ensure_ascii=False, indent=2))
        return 0

    if not _has_patchright() and SAU_PYTHON.is_file():
        return _delegate_to_sau_worker(payload)
    return _run_worker(payload)


if __name__ == "__main__":
    raise SystemExit(main())
