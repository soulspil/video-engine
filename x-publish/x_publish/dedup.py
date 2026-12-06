from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .logstore import PublishLog, find_logs_for_date, is_platform_blocked
from .slot import Slot


@dataclass
class DedupDecision:
    platform: str
    skip: bool
    reason: str = ""


def decide_platforms(
    log_dir: Path,
    slot: Slot,
    platforms: list[str],
    existing_log: PublishLog | None,
) -> list[DedupDecision]:
    """Skip platforms already published / in-flight for this date+HHMM."""
    decisions: list[DedupDecision] = []
    # Also scan all logs for the date in case of renamed files
    day_logs = find_logs_for_date(log_dir, slot.date)
    by_hhmm = [lg for lg in day_logs if lg.kind == slot.kind and lg.hhmm == slot.hhmm]
    if existing_log is not None and existing_log not in by_hhmm:
        by_hhmm.append(existing_log)

    for platform in platforms:
        skip = False
        reason = ""
        for lg in by_hhmm:
            blocked, why = is_platform_blocked(lg, platform)
            if blocked:
                skip = True
                reason = why or f"already handled {slot.date}+{slot.hhmm}/{platform}"
                break
        decisions.append(DedupDecision(platform=platform, skip=skip, reason=reason))
    return decisions
