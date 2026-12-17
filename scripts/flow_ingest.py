#!/usr/bin/env python3
"""Zero-arg Stage 2 command: ingest all videos & images in ~/Downloads/flow_inbox/ -> archive originals -> final audit.

Usage (zero arguments required):
  .venv/bin/python3 scripts/flow_ingest.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_ENGINE_DIR = SCRIPTS_DIR.parent
VENV_PY = VIDEO_ENGINE_DIR / ".venv" / "bin" / "python3"
INGEST_SCRIPT = SCRIPTS_DIR / "ingest_flow_assets.py"
AUDIT_SCRIPT = SCRIPTS_DIR / "audit_static_bank.py"


def resolve_inbox_dir() -> Path:
    parts = VIDEO_ENGINE_DIR.parts
    if len(parts) >= 3 and parts[1] == "Users":
        return Path("/") / parts[1] / parts[2] / "Downloads" / "flow_inbox"
    return Path.home() / "Downloads" / "flow_inbox"


INBOX_DIR = resolve_inbox_dir()
DONE_DIR = INBOX_DIR / "_done"


def resolve_python() -> str:
    return str(VENV_PY) if VENV_PY.is_file() else sys.executable


def main() -> int:
    py = resolve_python()
    INBOX_DIR.mkdir(parents=True, exist_ok=True)

    print(f"=== [1/2] 批量标准化并入库：{INBOX_DIR} ===")
    ingest_proc = subprocess.run(
        [
            py,
            str(INGEST_SCRIPT),
            "--input-dir",
            str(INBOX_DIR),
            "--archive-done-dir",
            str(DONE_DIR),
        ]
    )

    print("\n=== [2/2] 全库终审复检并隔离不合格项 (image_bank + broll_bank + intro_bg + icons_3d) ===")
    audit_proc = subprocess.run(
        [py, str(AUDIT_SCRIPT), "--banks", "image_bank,broll_bank,intro_bg,icons_3d", "--prune"]
    )

    return 0 if (ingest_proc.returncode == 0 and audit_proc.returncode == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
