#!/usr/bin/env python3
"""Render article Markdown into 3:4 carousel cards and publish as a Douyin Note (图文) via `sau`."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from publish_douyin_article import _generate_douyin_short_title
from render_xhs_cards import render_article_to_xhs_cards

ENGINE_DIR = Path(__file__).resolve().parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
SAU_PYTHON = SAU_DIR / ".venv" / "bin" / "python3"
DEFAULT_ACCOUNT = "default"
DEFAULT_BGM_TAB = "热门榜"
DEFAULT_DECLARATION = "内容由AI生成"
DEFAULT_COLLECTION = "科技观察哨"
DEFAULT_ALLOW_SAVE = False
MAX_TITLE_CHARS = 20  # Douyin Note (图文) hard title limit is 20 chars
MAX_TOTAL_DESC_CHARS = 980  # Douyin Note hard limit is 1000 chars including hashtags
MAX_TAGS = 5
MAX_CARDS = 35  # Douyin Note supports up to 35 images per post
AI_DISCLOSURE_LINE = "注：本文含 AI 生成内容，仅供参考。"

DOUYIN_NOTE_RUNNER = (
    "import asyncio, json, sys\n"
    "from datetime import datetime\n"
    "from uploader.douyin_uploader.main import DouYinNote, DOUYIN_PUBLISH_STRATEGY_IMMEDIATE, DOUYIN_PUBLISH_STRATEGY_SCHEDULED\n"
    "cfg = json.loads(open(sys.argv[1], encoding='utf-8').read())\n"
    "sched = cfg.get('schedule') or ''\n"
    "if sched:\n"
    "    pub_date = datetime.strptime(sched, '%Y-%m-%d %H:%M')\n"
    "    strategy = DOUYIN_PUBLISH_STRATEGY_SCHEDULED\n"
    "else:\n"
    "    pub_date = 0\n"
    "    strategy = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE\n"
    "note = DouYinNote(\n"
    "    image_paths=cfg['images'],\n"
    "    note=cfg['note'],\n"
    "    tags=cfg['tags'],\n"
    "    publish_date=pub_date,\n"
    "    account_file=cfg['account_file'],\n"
    "    title=cfg['title'],\n"
    "    publish_strategy=strategy,\n"
    "    debug=cfg.get('debug', False),\n"
    "    headless=cfg.get('headless', True),\n"
    "    bgm=cfg.get('bgm', ''),\n"
    "    bgm_tab=cfg.get('bgm_tab', ''),\n"
    "    bgm_rank=cfg.get('bgm_rank', 0),\n"
    "    declaration=cfg.get('declaration', ''),\n"
    "    collection_name=cfg.get('collection_name', ''),\n"
    "    hotspot_keywords=cfg.get('hotspot_keywords', []),\n"
    "    allow_save=cfg.get('allow_save'),\n"
    ")\n"
    "asyncio.run(note.douyin_upload_note())\n"
)


def _strip_inline_plain(text: str) -> str:
    cleaned = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return cleaned.strip()


def parse_article_for_douyin_note(
    md_path: Path,
    title_override: str = "",
    note_override: str = "",
) -> dict[str, Any]:
    """Extract Douyin Note title (<=30 chars), plain-text note (safe w/ tags <=1000), and <=5 tags."""
    raw = md_path.read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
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
    tags = tags[:MAX_TAGS]

    # Reserve exact space for " #tag1 #tag2 ..." appended by Douyin uploader
    tags_reserve = sum(len(t) + 2 for t in tags) + 4 if tags else 0
    note_budget = max(200, MAX_TOTAL_DESC_CHARS - tags_reserve)

    if note_override:
        note_text = note_override.strip()
        if len(note_text) > note_budget:
            note_text = note_text[:note_budget].rstrip()
    else:
        body_lines: list[str] = []
        in_code_fence = False
        has_disclosure = False
        for idx, raw_line in enumerate(lines):
            if idx == h1_idx or idx == tags_line_idx:
                continue
            s = raw_line.strip()
            if s.startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if not s or re.match(r"^(?:[-*_]\s*){3,}$", s):
                continue
            if re.match(r"^!\[[^\]]*\]\([^)]+\)$", s) or s.startswith("▲"):
                continue
            if re.match(r"^(?:注[：:]\s*)?(?:本文|内容)?含\s*AI\s*(?:辅助|协助)?生成内容", s):
                has_disclosure = True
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

        joined = re.sub(r"\n{3,}", "\n\n", "\n".join(body_lines).strip())
        disclosure_tail = f"\n\n{AI_DISCLOSURE_LINE}"
        if len(joined) + len(disclosure_tail) <= note_budget:
            note_text = joined + disclosure_tail
        else:
            non_empty = [ln for ln in joined.splitlines() if ln.strip()]
            closing = non_empty[-1] if non_empty and ("？" in non_empty[-1] or "?" in non_empty[-1]) else ""
            suffix_parts = ["👉 完整步骤与配图请左滑查看图文卡片"]
            if closing:
                suffix_parts.append(closing)
            suffix_parts.append(AI_DISCLOSURE_LINE)
            suffix = "\n\n" + "\n".join(suffix_parts)
            head_budget = max(120, note_budget - len(suffix))
            head = joined[:head_budget].rsplit("\n", 1)[0].strip() or joined[:head_budget].strip()
            note_text = (head + suffix).strip()
        if not has_disclosure and AI_DISCLOSURE_LINE not in note_text and len(note_text) + len(disclosure_tail) <= note_budget:
            note_text += disclosure_tail

    title = _generate_douyin_short_title(title_override or raw_title, limit=MAX_TITLE_CHARS)
    return {
        "title": title,
        "full_title": raw_title,
        "note": note_text[:note_budget],
        "note_budget": note_budget,
        "tags": tags,
    }


def _resolve_cookie_file(account: str) -> Path:
    return SAU_DIR / "cookies" / f"douyin_{account}.json"


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau douyin check --account <account>` and return (is_valid, output)."""
    cookie_file = _resolve_cookie_file(account)
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    proc = subprocess.run(
        [str(SAU_BIN), "douyin", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in output.lower()
    return is_valid, output


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render full article Markdown into 3:4 cards and publish as a Douyin Note (图文) via `sau`."
    )
    parser.add_argument("--md", type=Path, default=None, help="Path to finished article-{HHMM}.md")
    parser.add_argument("--check", action="store_true", help="Check Douyin cookie validity (0=valid, 2=login required)")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help=f"Douyin account alias (default: {DEFAULT_ACCOUNT})")
    parser.add_argument("--title", default="", help="Override Douyin note title (<=30 chars)")
    parser.add_argument("--note", default="", help="Override Douyin plain-text note body")
    parser.add_argument("--bgm", default="", help="Optional exact BGM music name to search (overrides --bgm-tab).")
    parser.add_argument("--bgm-tab", default=DEFAULT_BGM_TAB, help=f"Music tab for auto-pick top 1..3 (default: {DEFAULT_BGM_TAB}).")
    parser.add_argument("--bgm-rank", type=int, default=0, help="Exact rank 1..3 inside --bgm-tab (0 = random 1..3).")
    parser.add_argument("--no-bgm", action="store_true", help="Disable background music selection.")
    parser.add_argument("--declaration", default=DEFAULT_DECLARATION, help=f"Self declaration option (default: {DEFAULT_DECLARATION}).")
    parser.add_argument("--collection", default=DEFAULT_COLLECTION, help=f"Collection name to join (default: {DEFAULT_COLLECTION}).")
    parser.add_argument("--hotspot-keywords", default="", help="Comma-separated hotspot keywords (defaults to article tags).")
    parser.add_argument("--allow-save", action="store_true", default=DEFAULT_ALLOW_SAVE, help="Allow viewers to save images (default: False = 不允许).")
    parser.add_argument("--theme", choices=("warm", "dark"), default="warm", help="3:4 card visual theme")
    parser.add_argument("--max-cards", type=int, default=MAX_CARDS, help=f"Max 3:4 cards to render (default: {MAX_CARDS})")
    parser.add_argument("--cards-dir", type=Path, default=None, help="Existing PNG card dir (skip re-render if provided)")
    parser.add_argument("--keep-cards", action="store_true", help="Keep rendered 3:4 card PNG directory after publish")
    parser.add_argument("--schedule", default="", help="Optional schedule time 'YYYY-MM-DD HH:MM'")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browser headlessly (default: True)")
    parser.add_argument("--headed", dest="headless", action="store_false", help="Run visible browser")
    parser.add_argument("--debug", action="store_true", help="Enable sau debug logging")
    parser.add_argument("--timeout", type=int, default=300, help="Upload timeout seconds (default: 300)")
    parser.add_argument("--skip-check", action="store_true", help="Skip pre-upload cookie check")
    parser.add_argument("--keep-receipt", action="store_true", help="Keep douyin-*.json receipt file after successful publish")
    parser.add_argument("--dry-run", action="store_true", help="Parse and render cards without uploading")
    args = parser.parse_args()

    if not SAU_BIN.is_file() or not SAU_PYTHON.is_file():
        print(f"ERROR: sau runtime not found under {SAU_DIR / '.venv'}", file=sys.stderr)
        return 1

    if args.check:
        ok, out = check_account_cookie(args.account)
        print(json.dumps({
            "platform": "douyin",
            "mode": "note",
            "account": args.account,
            "status": "VALID" if ok else "LOGIN_REQUIRED",
            "detail": out,
        }, ensure_ascii=False))
        return 0 if ok else 2

    if not args.md:
        print("ERROR: --md is required unless --check is specified.", file=sys.stderr)
        return 1

    md_path = args.md.expanduser().resolve()
    if not md_path.is_file():
        print(f"ERROR: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    max_cards = max(1, min(MAX_CARDS, args.max_cards))
    meta = parse_article_for_douyin_note(md_path, title_override=args.title, note_override=args.note)

    created_cards_dir: Path | None = None
    if args.cards_dir:
        cdir = args.cards_dir.expanduser().resolve()
        cards = sorted(str(p) for p in cdir.glob("*.png"))
        if not cards:
            print(f"ERROR: No PNG cards found in --cards-dir: {cdir}", file=sys.stderr)
            return 1
        card_info = {"out_dir": str(cdir), "card_count": len(cards), "cards": cards}
    else:
        cdir = md_path.parent / f"douyin-cards-{md_path.stem}"
        card_info = render_article_to_xhs_cards(
            md_path=md_path,
            out_dir=cdir,
            theme=args.theme,
            max_cards=max_cards,
        )
        cards = list(card_info["cards"])
        if not args.keep_cards and not args.dry_run:
            created_cards_dir = cdir

    if len(cards) > MAX_CARDS:
        cards = cards[:MAX_CARDS]

    bgm_tab = "" if (args.no_bgm or args.bgm.strip()) else args.bgm_tab.strip()
    bgm_rank = max(0, min(3, args.bgm_rank))
    if args.hotspot_keywords.strip():
        hotspot_keywords = [k.strip() for k in args.hotspot_keywords.split(",") if k.strip()]
    else:
        hotspot_keywords = list(meta["tags"])
    snap_path = md_path.parent / f"douyin-{md_path.stem}.json"
    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "platform": "douyin",
            "mode": "note",
            "md": str(md_path),
            "account": args.account,
            "title": meta["title"],
            "title_len": len(meta["title"]),
            "note_len": len(meta["note"]),
            "note_budget": meta["note_budget"],
            "tags": meta["tags"],
            "card_count": len(cards),
            "cards_dir": card_info["out_dir"],
            "cards": cards,
            "bgm": args.bgm or None,
            "bgm_tab": bgm_tab or None,
            "bgm_rank": bgm_rank if bgm_tab else None,
            "declaration": args.declaration or None,
            "collection": args.collection or None,
            "hotspot_keywords": hotspot_keywords,
            "allow_save": args.allow_save,
        }, ensure_ascii=False, indent=2))
        return 0

    if not args.skip_check:
        ok, out = check_account_cookie(args.account)
        if not ok:
            payload = {
                "platform": "douyin",
                "mode": "note",
                "status": "LOGIN_REQUIRED",
                "account": args.account,
                "md": str(md_path),
                "message": "Douyin cookie missing or expired; run publish_douyin_article.py --login",
                "detail": out,
            }
            snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(payload, ensure_ascii=False))
            return 2

    tmp_cfg_path: Path | None = None
    try:
        cfg = {
            "account_file": str(_resolve_cookie_file(args.account)),
            "images": cards,
            "title": meta["title"],
            "note": meta["note"],
            "tags": meta["tags"],
            "schedule": args.schedule.strip(),
            "debug": args.debug,
            "headless": args.headless,
            "bgm": "" if args.no_bgm else args.bgm.strip(),
            "bgm_tab": bgm_tab,
            "bgm_rank": bgm_rank,
            "declaration": args.declaration.strip(),
            "collection_name": args.collection.strip(),
            "hotspot_keywords": hotspot_keywords,
            "allow_save": bool(args.allow_save),
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(cfg, tf, ensure_ascii=False)
            tmp_cfg_path = Path(tf.name)

        cmd = [str(SAU_PYTHON), "-c", DOUYIN_NOTE_RUNNER, str(tmp_cfg_path)]
        proc = subprocess.run(
            cmd,
            cwd=str(SAU_DIR),
            capture_output=True,
            text=True,
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired as exc:
        payload = {
            "platform": "douyin",
            "mode": "note",
            "status": "TIMEOUT",
            "account": args.account,
            "md": str(md_path),
            "message": f"sau douyin note runner timed out after {args.timeout}s",
            "detail": str(exc),
        }
        snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, ensure_ascii=False))
        return 1
    finally:
        if tmp_cfg_path is not None:
            tmp_cfg_path.unlink(missing_ok=True)
        if created_cards_dir is not None and created_cards_dir.exists():
            shutil.rmtree(created_cards_dir, ignore_errors=True)

    output = (proc.stdout + "\n" + proc.stderr).strip()
    if output:
        print(output, flush=True)

    if proc.returncode == 0:
        payload = {
            "platform": "douyin",
            "mode": "note",
            "status": "SUCCESS",
            "account": args.account,
            "md": str(md_path),
            "title": meta["title"],
            "tags": meta["tags"],
            "card_count": len(cards),
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        if args.keep_receipt:
            snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            snap_path.unlink(missing_ok=True)
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    payload = {
        "platform": "douyin",
        "mode": "note",
        "status": "FAILED",
        "account": args.account,
        "md": str(md_path),
        "title": meta["title"],
        "exit_code": proc.returncode,
        "detail": output[-1200:] if output else "",
    }
    snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))
    return proc.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
