#!/usr/bin/env python3
"""Remote GPU worker executed INSIDE Google Colab (T4 / L4) for batch EasyOCR pseudo-text auditing.

Unpacks `/content/audit_images.tar.gz`, scans every image frame with EasyOCR (`en`, `ch_sim`),
and writes `/content/ocr_audit_report.json` mapping each asset to detected text hits.
"""

from __future__ import annotations

import json
import os
import tarfile
from pathlib import Path
from typing import Any

ARCHIVE_PATH = Path(os.environ.get("COLAB_AUDIT_ARCHIVE", "/content/audit_images.tar.gz"))
EXTRACT_DIR = Path(os.environ.get("COLAB_AUDIT_DIR", "/content/audit_frames"))
REPORT_PATH = Path(os.environ.get("COLAB_AUDIT_REPORT", "/content/ocr_audit_report.json"))
MIN_CONF = float(os.environ.get("COLAB_OCR_MIN_CONF", "0.45"))
MIN_CHARS = int(os.environ.get("COLAB_OCR_MIN_CHARS", "3"))


def filter_ocr_hits(ocr_results: list[Any], min_conf: float = 0.45, min_chars: int = 3) -> list[str]:
    hits: list[str] = []
    for entry in ocr_results or []:
        if not isinstance(entry, (list, tuple)) or len(entry) < 3:
            continue
        text = str(entry[1] or "").strip()
        try:
            conf = float(entry[2])
        except (TypeError, ValueError):
            continue
        compact = "".join(ch for ch in text if ch.isalnum())
        if conf >= min_conf and len(compact) >= min_chars:
            hits.append(f"{text}({conf:.2f})")
    return hits


def aggregate_asset_results(frame_hits: dict[str, list[str]], index_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for item in index_items:
        key = f"{item['bank']}:{item['id']}"
        hits = frame_hits.get(item["frame_file"], [])
        rec = grouped.setdefault(
            key,
            {
                "bank": item["bank"],
                "id": item["id"],
                "source_path": item.get("source_path", ""),
                "frames_scanned": 0,
                "ocr_hits": [],
                "flagged": False,
            },
        )
        rec["frames_scanned"] += 1
        for h in hits:
            if h not in rec["ocr_hits"]:
                rec["ocr_hits"].append(h)
        if rec["ocr_hits"]:
            rec["flagged"] = True
    return list(grouped.values())


def main() -> None:
    import easyocr
    import numpy as np
    import torch
    from PIL import Image

    if EXTRACT_DIR.exists():
        for p in EXTRACT_DIR.rglob("*"):
            if p.is_file():
                p.unlink()
    EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(ARCHIVE_PATH, "r:gz") as tar:
        tar.extractall(EXTRACT_DIR)

    index_path = EXTRACT_DIR / "index.json"
    index_items: list[dict[str, Any]] = json.loads(index_path.read_text(encoding="utf-8")).get("frames", [])
    use_gpu = torch.cuda.is_available()
    print(f"[OCR-AUDIT] Scanning {len(index_items)} frames on {'CUDA' if use_gpu else 'CPU'} (min_conf={MIN_CONF}, min_chars={MIN_CHARS}) ...")
    reader = easyocr.Reader(["en", "ch_sim"], gpu=use_gpu, verbose=False)

    frame_hits: dict[str, list[str]] = {}
    for idx, item in enumerate(index_items, 1):
        fp = EXTRACT_DIR / item["frame_file"]
        if not fp.is_file():
            continue
        arr = np.array(Image.open(fp).convert("RGB"))
        raw = reader.readtext(arr)
        hits = filter_ocr_hits(raw, min_conf=MIN_CONF, min_chars=MIN_CHARS)
        frame_hits[item["frame_file"]] = hits
        if hits:
            print(f"[FLAG][{idx}/{len(index_items)}] {item['bank']}/{item['id']} -> {hits[:4]}")
        elif idx % 20 == 0 or idx == len(index_items):
            print(f"[PROGRESS] {idx}/{len(index_items)} frames scanned")

    results = aggregate_asset_results(frame_hits, index_items)
    flagged_cnt = sum(1 for r in results if r["flagged"])
    payload = {
        "total_assets": len(results),
        "total_frames": len(index_items),
        "flagged_count": flagged_cnt,
        "min_conf": MIN_CONF,
        "min_chars": MIN_CHARS,
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OCR-AUDIT][DONE] Scanned {len(results)} assets ({len(index_items)} frames), flagged={flagged_cnt} -> {REPORT_PATH}")


if __name__ == "__main__":
    main()
