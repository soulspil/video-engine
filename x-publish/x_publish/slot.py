"""Compatibility shim — slot logic lives in medias/media_slots."""

from __future__ import annotations

import sys
from pathlib import Path

_MEDIAS_ROOT = Path(__file__).resolve().parents[3]
if str(_MEDIAS_ROOT) not in sys.path:
    sys.path.insert(0, str(_MEDIAS_ROOT))

from media_slots.slot import (  # noqa: E402
    ARTICLE_RE,
    VIDEO_MD_RE,
    Slot,
    find_nearest_slot,
    parse_now,
)

__all__ = [
    "ARTICLE_RE",
    "VIDEO_MD_RE",
    "Slot",
    "find_nearest_slot",
    "parse_now",
]
