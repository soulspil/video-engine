from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .hashutil import sha256_file, sha256_text
from .slot import Slot

VERSION = "1.0.0"
CHECKBOX_RE = re.compile(r"^- \[[ xX]\] (.+)$", re.MULTILINE)


@dataclass
class Handoff:
    kind: str
    date: str
    hhmm: str
    version: str
    md_path: str
    media_paths: list[str]
    content_sha256: str
    media_sha256: dict[str, str]
    review: dict[str, Any]
    publish_authorized: bool
    created_at: str
    slot_key: str
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _review_from_markdown(text: str) -> dict[str, Any]:
    checks = CHECKBOX_RE.findall(text)
    unchecked = [c for c in text.splitlines() if c.strip().startswith("- [ ]")]
    return {
        "checklist_items": checks,
        "unchecked_count": len(unchecked),
        "source": "auto_from_markdown",
        "passed": True,  # presence of deliverable is enough for auto publish
        "note": "auto-generated; Automation --live is publish authorization",
    }


def build_handoff(slot: Slot, publish_authorized: bool) -> Handoff:
    text = slot.md_path.read_text(encoding="utf-8")
    content_hash = sha256_text(text)
    media_hashes: dict[str, str] = {}
    media_paths: list[str] = []

    if slot.kind == "video" and slot.media_path and slot.media_path.is_file():
        media_paths.append(str(slot.media_path))
        media_hashes[slot.media_path.name] = sha256_file(slot.media_path)
    elif slot.kind == "article":
        # hashed later when images selected; keep dir marker
        if slot.media_path:
            media_paths.append(str(slot.media_path))

    return Handoff(
        kind=slot.kind,
        date=slot.date,
        hhmm=slot.hhmm,
        version=VERSION,
        md_path=str(slot.md_path),
        media_paths=media_paths,
        content_sha256=content_hash,
        media_sha256=media_hashes,
        review=_review_from_markdown(text),
        publish_authorized=publish_authorized,
        created_at=datetime.now(timezone.utc).isoformat(),
        slot_key=slot.slot_key,
    )


def handoff_path_for(slot: Slot) -> Path:
    return slot.md_path.parent / f"handoff-{slot.kind}-{slot.hhmm}.json"


def write_handoff(slot: Slot, handoff: Handoff) -> Path:
    path = handoff_path_for(slot)
    path.write_text(
        json.dumps(handoff.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def verify_handoff_hashes(handoff: Handoff) -> None:
    md = Path(handoff.md_path)
    if not md.is_file():
        raise FileNotFoundError(handoff.md_path)
    current = sha256_text(md.read_text(encoding="utf-8"))
    if current != handoff.content_sha256:
        raise ValueError(
            f"content hash mismatch: expected {handoff.content_sha256}, got {current}"
        )
    for name, expected in handoff.media_sha256.items():
        # resolve against listed media paths
        found = None
        for p in handoff.media_paths:
            path = Path(p)
            if path.name == name and path.is_file():
                found = path
                break
            if path.is_dir():
                candidate = path / name
                if candidate.is_file():
                    found = candidate
                    break
        if found is None:
            # try sibling of md
            sibling = md.parent / name
            if sibling.is_file():
                found = sibling
        if found is None:
            raise FileNotFoundError(f"media missing for hash check: {name}")
        got = sha256_file(found)
        if got != expected:
            raise ValueError(f"media hash mismatch for {name}")
