from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class FileLock:
    path: Path
    stale_seconds: float = 3600

    def acquire(self, meta: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                existing = json.loads(self.path.read_text(encoding="utf-8"))
                age = time.time() - float(existing.get("acquiredAt", 0))
                if age < self.stale_seconds:
                    raise RuntimeError(
                        f"lock held: {self.path} by {existing.get('owner')} "
                        f"age={age:.0f}s"
                    )
            except (json.JSONDecodeError, OSError, ValueError):
                pass
        payload = {
            **meta,
            "pid": os.getpid(),
            "acquiredAt": time.time(),
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def release(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
