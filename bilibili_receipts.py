"""Shared Bilibili article/dynamic receipt paths under medias/bilibili/YYYY-MM-DD/."""

from __future__ import annotations

import re
from pathlib import Path

DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def receipt_day_from_slot_or_path(slot_key: str | None, path: Path) -> str:
    """Derive YYYY-MM-DD from slot_key (article:DATE:HHMM) or a dated parent folder."""
    if slot_key:
        parts = slot_key.split(":")
        if len(parts) >= 2 and DATE_DIR_RE.match(parts[1]):
            return parts[1]
    for candidate in (path.parent, *path.parents):
        if DATE_DIR_RE.match(candidate.name):
            return candidate.name
    raise ValueError(f"cannot derive YYYY-MM-DD from slot={slot_key!r} path={path}")


def bilibili_receipt_path(
    media_root: Path,
    *,
    day: str,
    kind: str,
    hhmm: str,
) -> Path:
    """Return medias/bilibili/YYYY-MM-DD/bilibili-{dynamic|article}-HHMM.json."""
    if kind not in {"dynamic", "article"}:
        raise ValueError(f"unsupported receipt kind: {kind}")
    if not DATE_DIR_RE.match(day):
        raise ValueError(f"invalid day dir: {day}")
    return media_root / "bilibili" / day / f"bilibili-{kind}-{hhmm}.json"
