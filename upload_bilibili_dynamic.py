#!/usr/bin/env python3
"""Publish a finished article Markdown as a Bilibili image+text dynamic."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
HASHTAG_LINE_RE = re.compile(r"^(#[^\s#].*)$")

ENGINE_DIR = Path(__file__).resolve().parent
MEDIA_ROOT = ENGINE_DIR.parent
SAU_DIR = ENGINE_DIR / "social-auto-upload"
SAU_BIN = SAU_DIR / ".venv" / "bin" / "sau"
DEFAULT_ACCOUNT = "default"
ARTICLE_STEM_RE = re.compile(r"article-(\d{4})")
MAX_DYNAMIC_CHARS = 1000
MAX_IMAGES = 9

if str(MEDIA_ROOT) not in sys.path:
    sys.path.insert(0, str(MEDIA_ROOT))
from bilibili_receipts import bilibili_receipt_path, receipt_day_from_slot_or_path  # noqa: E402
from media_slots import find_nearest_slot, parse_now  # noqa: E402


def load_cookie_map(cookie_path: Path) -> dict[str, str]:
    data = json.loads(cookie_path.read_text(encoding="utf-8"))
    cookies = data.get("cookie_info", {}).get("cookies")
    if not isinstance(cookies, list):
        raise ValueError(f"unexpected cookie format: {cookie_path}")
    out: dict[str, str] = {}
    for item in cookies:
        name = item.get("name")
        value = item.get("value")
        if name and value is not None:
            out[str(name)] = str(value)
    if "SESSDATA" not in out or "bili_jct" not in out:
        raise ValueError(f"cookie missing SESSDATA/bili_jct: {cookie_path}")
    return out


def credential_from_cookie_file(cookie_path: Path):
    from bilibili_api import Credential

    m = load_cookie_map(cookie_path)
    return Credential(
        sessdata=m.get("SESSDATA"),
        bili_jct=m.get("bili_jct"),
        dedeuserid=m.get("DedeUserID"),
        buvid3=m.get("buvid3") or m.get("buvid3".upper()) or m.get("BUVID3"),
        buvid4=m.get("buvid4") or m.get("BUVID4"),
    )


def assert_dynamic_text(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("dynamic text is empty")
    if len(cleaned) > MAX_DYNAMIC_CHARS:
        raise ValueError(
            f"dynamic text length {len(cleaned)} exceeds max {MAX_DYNAMIC_CHARS}"
        )
    return cleaned


def _clean_inline_markdown(text: str) -> str:
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return cleaned


def parse_article_for_dynamic(md_path: Path, max_images: int = MAX_IMAGES) -> dict:
    raw = md_path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    title = ""
    h1_line_idx = -1
    for idx, line in enumerate(lines):
        if line.startswith("# "):
            title = _clean_inline_markdown(line[2:].strip())
            h1_line_idx = idx
            break
    if not title:
        title = md_path.stem

    while lines and not lines[-1].strip():
        lines.pop()
    hashtags: list[str] = []
    hashtag_lines: list[str] = []
    while lines and HASHTAG_LINE_RE.match(lines[-1].strip()):
        tag_line = lines.pop().strip()
        hashtag_lines.insert(0, tag_line)
        hashtags = tag_line.split() + hashtags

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
                body_lines.append(heading_text)
            continue

        body_lines.append(_clean_inline_markdown(line))

    while body_lines and not body_lines[-1].strip():
        body_lines.pop()

    body = "\n".join(body_lines).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    if body and not body.startswith(title):
        source_text = f"{title}\n\n{body}".strip()
    elif body:
        source_text = body
    else:
        source_text = title

    if hashtag_lines:
        source_text = f"{source_text}\n\n" + "\n".join(hashtag_lines)

    return {
        "title": title,
        "source_text": source_text,
        "hashtags": hashtags,
        "image_paths": image_paths[:max_images],
        "source_char_count": len(source_text),
        "missing_images": missing_images,
    }


def resolve_article_slot(
    *,
    md: Path | None,
    now: datetime | None,
    media_root: Path = MEDIA_ROOT,
) -> tuple[Path, str | None]:
    if md is not None:
        return md.expanduser().resolve(), None
    slot = find_nearest_slot(media_root, "article", now=now)
    return slot.md_path, slot.slot_key


def _read_live_text(args: argparse.Namespace) -> str:
    if args.text_file:
        return Path(args.text_file).expanduser().resolve().read_text(encoding="utf-8")
    if args.text is not None:
        return args.text
    raise ValueError("live publish requires --text or --text-file (agent summary)")


def check_account_cookie(account: str) -> tuple[bool, str]:
    """Run `sau bilibili check --account <account>` and return (is_valid, output)."""
    cookie_file = SAU_DIR / "cookies" / f"bilibili_{account}.json"
    if not cookie_file.is_file():
        return False, f"cookie file not found: {cookie_file}"
    if not SAU_BIN.is_file():
        return False, f"sau runtime not found: {SAU_BIN}"
    proc = subprocess.run(
        [str(SAU_BIN), "bilibili", "check", "--account", account],
        cwd=str(SAU_DIR),
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    is_valid = proc.returncode == 0 and "valid" in proc.stdout.lower()
    return is_valid, output


def _hhmm_from_slot_or_md(slot_key: str | None, md_path: Path) -> str:
    if slot_key:
        parts = slot_key.split(":")
        if len(parts) >= 3:
            return parts[-1]
    m = ARTICLE_STEM_RE.match(md_path.stem)
    if m:
        return m.group(1)
    raise ValueError(f"cannot derive HHMM from {md_path}")


def dynamic_id_from_result(result: dict) -> str | None:
    if not isinstance(result, dict):
        return None
    dyn_id = result.get("dyn_id_str") or result.get("dynamic_id")
    if dyn_id is not None:
        return str(dyn_id)
    data = result.get("data")
    if isinstance(data, dict):
        dyn_id = data.get("dyn_id_str")
        if dyn_id is not None:
            return str(dyn_id)
    return None


async def publish_dynamic(
    *, text: str, image_paths: list[Path], credential
) -> dict:
    from bilibili_api import dynamic
    from bilibili_api.utils.picture import Picture

    dyn = dynamic.BuildDynamic.empty()
    dyn.add_plain_text(text)
    for path in image_paths:
        dyn.add_image(Picture.from_file(str(path)))
    return await dynamic.send_dynamic(info=dyn, credential=credential)


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish article as Bilibili dynamic.")
    parser.add_argument("--md", type=Path, default=None)
    parser.add_argument("--now", type=str, default=None)
    parser.add_argument("--account", default=DEFAULT_ACCOUNT)
    parser.add_argument("--text", default=None)
    parser.add_argument("--text-file", type=Path, default=None)
    parser.add_argument("--max-images", type=int, default=MAX_IMAGES)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-check", action="store_true")
    args = parser.parse_args()

    try:
        md_path, slot_key = resolve_article_slot(
            md=args.md,
            now=parse_now(args.now) if args.now else None,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not md_path.is_file():
        print(f"ERROR: markdown not found: {md_path}", file=sys.stderr)
        return 1

    parsed = parse_article_for_dynamic(md_path, max_images=max(0, args.max_images))
    meta = {
        "account": args.account,
        "md": str(md_path),
        "slot_key": slot_key,
        "title": parsed["title"],
        "image_paths": [str(p) for p in parsed["image_paths"]],
        "missing_images": parsed["missing_images"],
        "hashtags": parsed["hashtags"],
        "source_char_count": parsed["source_char_count"],
        "max_dynamic_chars": MAX_DYNAMIC_CHARS,
    }
    if args.dry_run:
        print("=== Parsed Bilibili Dynamic Metadata ===")
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        print("=== Source text (for agent summary; not posted) ===")
        print(parsed["source_text"])
        return 0

    if parsed["missing_images"]:
        print(
            f"ERROR: missing local images: {', '.join(parsed['missing_images'])}",
            file=sys.stderr,
        )
        return 1

    try:
        text = assert_dynamic_text(_read_live_text(args))
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    cookie_path = SAU_DIR / "cookies" / f"bilibili_{args.account}.json"
    if not cookie_path.is_file():
        print(
            f"SKIPPED: Bilibili cookie not found: {cookie_path}\n"
            f"Run once in a local terminal to scan QR:\n"
            f"  {SAU_BIN} bilibili login --account {args.account}",
            file=sys.stderr,
        )
        return 2

    if not args.skip_check:
        is_valid, check_out = check_account_cookie(args.account)
        if not is_valid:
            print(
                f"SKIPPED: Bilibili account '{args.account}' is not logged in or cookie expired ({check_out}).\n"
                f"Run once in a local terminal to scan QR:\n"
                f"  {SAU_BIN} bilibili login --account {args.account}",
                file=sys.stderr,
            )
            return 2

    try:
        credential = credential_from_cookie_file(cookie_path)
        api_result = asyncio.run(
            publish_dynamic(
                text=text,
                image_paths=parsed["image_paths"],
                credential=credential,
            )
        )
    except Exception as exc:
        print(f"ERROR: Bilibili dynamic publish failed: {exc}", file=sys.stderr)
        return 1

    dynamic_id = dynamic_id_from_result(api_result)
    if not dynamic_id:
        print(
            f"ERROR: publish response missing dynamic id: {api_result!r}",
            file=sys.stderr,
        )
        return 1

    hhmm = _hhmm_from_slot_or_md(slot_key, md_path)
    day = receipt_day_from_slot_or_path(slot_key, md_path)
    receipt_path = bilibili_receipt_path(
        MEDIA_ROOT, day=day, kind="dynamic", hhmm=hhmm
    )
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt = {
        "platform": "bilibili",
        "kind": "dynamic",
        "status": "SUCCESS",
        "account": args.account,
        "slot_key": slot_key,
        "md": str(md_path),
        "images": [str(p) for p in parsed["image_paths"]],
        "title": parsed["title"],
        "text": text,
        "text_len": len(text),
        "dynamic_id": dynamic_id,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "uploader": "bilibili-api",
    }
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"SUCCESS: dynamic_id={dynamic_id} receipt={receipt_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())