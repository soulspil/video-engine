from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Terminal / blocking statuses that forbid re-submit for the same slot+platform
BLOCKING_STATUSES = frozenset(
    {"SUCCESS", "SUBMITTING", "SENT", "UNKNOWN", "PENDING_SEND"}
)


@dataclass
class PlatformResult:
    platform: str
    status: str
    post_id: str | None = None
    work_url: str | None = None
    submit_count: int = 0
    error: str | None = None
    updated_at: str | None = None


@dataclass
class PublishLog:
    kind: str
    date: str
    hhmm: str
    version: str
    content_sha256: str
    media_sha256: dict[str, str] = field(default_factory=dict)
    platforms: dict[str, PlatformResult] = field(default_factory=dict)
    handoff_path: str | None = None

    @property
    def slot_key(self) -> str:
        return f"{self.kind}:{self.date}:{self.hhmm}"

    def platform_key(self, platform: str) -> str:
        return f"{self.slot_key}:{platform}"


def log_path(log_dir: Path, date: str, kind: str, hhmm: str) -> Path:
    return log_dir / date / f"{kind}-{hhmm}.json"


def load_log(path: Path) -> PublishLog | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    platforms = {}
    for k, v in (data.get("platforms") or {}).items():
        platforms[k] = PlatformResult(**v)
    return PublishLog(
        kind=data["kind"],
        date=data["date"],
        hhmm=data["hhmm"],
        version=data.get("version", ""),
        content_sha256=data.get("content_sha256", ""),
        media_sha256=dict(data.get("media_sha256") or {}),
        platforms=platforms,
        handoff_path=data.get("handoff_path"),
    )


def save_log(log_dir: Path, log: PublishLog) -> Path:
    path = log_path(log_dir, log.date, log.kind, log.hhmm)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "kind": log.kind,
        "date": log.date,
        "hhmm": log.hhmm,
        "version": log.version,
        "content_sha256": log.content_sha256,
        "media_sha256": log.media_sha256,
        "handoff_path": log.handoff_path,
        "platforms": {k: asdict(v) for k, v in log.platforms.items()},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def is_platform_blocked(log: PublishLog | None, platform: str) -> tuple[bool, str]:
    """Dedup by date directory + file HHMM (+ platform)."""
    if log is None:
        return False, ""
    pr = log.platforms.get(platform)
    if pr is None:
        return False, ""
    if pr.status in BLOCKING_STATUSES:
        return True, f"{log.platform_key(platform)} status={pr.status}"
    return False, ""


def find_logs_for_date(log_dir: Path, date: str) -> list[PublishLog]:
    day = log_dir / date
    if not day.is_dir():
        return []
    out: list[PublishLog] = []
    for path in sorted(day.glob("*.json")):
        loaded = load_log(path)
        if loaded:
            out.append(loaded)
    return out
