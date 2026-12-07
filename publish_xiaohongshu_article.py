#!/usr/bin/env python3
"""Render article Markdown into 3:4 cards and publish to Xiaohongshu via social-auto-upload (`sau`)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from render_xhs_cards import render_article_to_xhs_cards

SAU_DIR = Path(__file__).resolve().parent / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = "default"
MAX_TITLE_CHARS = 20
MAX_NOTE_CHARS = 950
MAX_TAGS = 10

# Wrapper runner around `sau` that skips XiaoHongShuBaseUploader.check_original_declaration()
# when no repost_source is supplied (preventing accidental click on 「来源转载」 for original posts).
SAU_XHS_RUNNER = (
    "import sys, uploader.xiaohongshu_uploader.main as xm, sau_cli\n"
    "_orig_decl = xm.XiaoHongShuBaseUploader.check_original_declaration\n"
    "async def _safe_decl(self, page):\n"
    "    if getattr(self, 'repost_source', ''):\n"
    "        return await _orig_decl(self, page)\n"
    "xm.XiaoHongShuBaseUploader.check_original_declaration = _safe_decl\n"
    "sys.argv = ['sau'] + sys.argv[1:]\n"
    "raise SystemExit(sau_cli.main())"
)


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

    title = trim_xhs_title(title_override or raw_title, MAX_TITLE_CHARS)
    return {
        "title": title,
        "full_title": raw_title,
        "note": note_text[:MAX_NOTE_CHARS],
        "tags": tags[:MAX_TAGS],
    }


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau xiaohongshu check --account <account>` and return (is_valid, output)."""
    cookie_file = SAU_DIR / "cookies" / f"xiaohongshu_{account}.json"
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 3:4 cards from Markdown and publish note to Xiaohongshu via `sau`."
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md")
    parser.add_argument("--login", action="store_true", help="Run Xiaohongshu QR login flow via `sau`")
    parser.add_argument("--check", action="store_true", help="Check Xiaohongshu cookie validity (0=valid, 2=login required)")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Xiaohongshu account alias (default: {DEFAULT_ACCOUNT})")
    parser.add_argument("--title", default="", help="Override Xiaohongshu note title (<=20 chars)")
    parser.add_argument("--note", default="", help="Override Xiaohongshu plain-text note body")
    parser.add_argument("--theme", choices=("warm", "dark"), default="warm", help="3:4 card visual theme")
    parser.add_argument("--max-cards", type=int, default=12, help="Max 3:4 cards to render (default: 12)")
    parser.add_argument("--cards-dir", type=Path, default=None, help="Existing PNG card dir (skip re-render if provided)")
    parser.add_argument("--schedule", default="", help="Optional schedule time 'YYYY-MM-DD HH:MM'")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browser headlessly (default: True)")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browser")
    parser.add_argument("--debug", action="store_true", help="Enable sau debug logging")
    parser.add_argument("--timeout", type=int, default=300, help="Upload timeout seconds (default: 300)")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-upload cookie check")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep xiaohongshu-*.json receipt file after successful publish")
    parser.add_argument("--dry-run", action="store_true", help="Parse and render cards (unless --cards-dir) without uploading")
    args = parser.parse_args()

    if not SAU_BIN.is_file() or not SAU_PYTHON.is_file():
        print(f"ERROR: sau runtime not found under {SAU_DIR / '.venv'}", file=sys.stderr)
        return 1

    if args.login:
        return _run_login(args.account, headless=False)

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

    if not args.md:
        print("ERROR: --md is required unless --login or --check is specified.", file=sys.stderr)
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
        card_info = render_article_to_xhs_cards(
            md_path=md_path,
            theme=args.theme,
            max_cards=args.max_cards,
        )

    sau_args = [
        "xiaohongshu",
        "upload-note",
        "--account",
        args.account,
        "--images",
        *card_info["cards"],
        "--title",
        meta["title"],
        "--note",
        meta["note"],
    ]
    if meta["tags"]:
        sau_args.extend(["--tags", ",".join(meta["tags"])])
    if args.schedule:
        sau_args.extend(["--schedule", args.schedule])
    sau_args.append("--headless" if args.headless else "--headed")
    if args.debug:
        sau_args.append("--debug")

    cmd = [str(SAU_PYTHON), "-c", SAU_XHS_RUNNER, *sau_args]
    snap_path = md_path.parent / f"xiaohongshu-{md_path.stem}.json"

    if args.dry_run:
        preview = {
            "platform": "xiaohongshu",
            "dry_run": True,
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

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(SAU_DIR),
            text=True,
            timeout=args.timeout if args.timeout > 0 else None,
        )
    except subprocess.TimeoutExpired:
        print(f"ERROR: Xiaohongshu upload timed out after {args.timeout}s.", file=sys.stderr)
        return 124

    if proc.returncode != 0:
        return proc.returncode

    result = {
        "platform": "xiaohongshu",
        "status": "SUCCESS",
        "account": args.account,
        "md": str(md_path),
        "title": meta["title"],
        "tags": meta["tags"],
        "cards_dir": card_info["out_dir"],
        "card_count": card_info["card_count"],
        "cards": card_info["cards"],
        "schedule": args.schedule or "immediate",
        "url": "https://creator.xiaohongshu.com/new/note-manager",
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    if args.keep_receipt:
        snap_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        snap_path.unlink(missing_ok=True)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
