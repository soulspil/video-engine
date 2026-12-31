#!/usr/bin/env python3
"""Offline batch EasyOCR audit across existing `static_bank` and `article_covers` via Google Colab.

Packages lightweight resized JPEG frames (plus 3 sampled keyframes per MP4), runs EasyOCR on a
Colab T4/L4 GPU to catch leaked pseudo-text/watermarks/garbled UI labels, downloads a JSON report,
and optionally quarantines flagged assets (`--quarantine`) with automatic manifest backup.

Default mode is read-only reporting. Never run inside unattended daily cron pipelines.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_ENGINE_DIR = SCRIPTS_DIR.parent
MEDIAS_DIR = VIDEO_ENGINE_DIR.parent
STATIC_BANK_DIR = VIDEO_ENGINE_DIR / "public" / "assets" / "static_bank"
STATIC_MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
QUARANTINE_GARBLED_DIR = STATIC_BANK_DIR / "quarantine_garbled_text"
ARTICLE_COVERS_DIR = MEDIAS_DIR / "assets" / "article_covers"
ARTICLE_COVERS_MANIFEST_PATH = ARTICLE_COVERS_DIR / "manifest.json"
REMOTE_AUDIT_WORKER = SCRIPTS_DIR / "colab_ocr_audit_worker.py"
DEFAULT_REPORT_OUT = VIDEO_ENGINE_DIR / "output" / "ocr_audit_report.json"

ALL_BANKS = ("image_bank", "broll_bank", "intro_bg", "article_covers")

sys.path.insert(0, str(SCRIPTS_DIR))
from colab_batch_assets import (  # noqa: E402
    build_gpu_candidates,
    probe_duration_sec,
    provision_session,
    resolve_colab_bin,
    run_cmd,
)


def collect_audit_targets(
    banks: list[str],
    *,
    static_manifest_path: Path = STATIC_MANIFEST_PATH,
    public_dir: Path = VIDEO_ENGINE_DIR / "public",
    article_covers_dir: Path = ARTICLE_COVERS_DIR,
    article_covers_manifest_path: Path = ARTICLE_COVERS_MANIFEST_PATH,
) -> list[dict[str, str]]:
    targets: list[dict[str, str]] = []
    if any(b in ("image_bank", "broll_bank", "intro_bg") for b in banks) and static_manifest_path.is_file():
        sm = json.loads(static_manifest_path.read_text(encoding="utf-8"))
        for bank in ("image_bank", "broll_bank", "intro_bg"):
            if bank not in banks:
                continue
            for entry in sm.get(bank, []):
                rel = str(entry.get("path", "")).strip()
                fp = public_dir / rel
                if fp.is_file():
                    targets.append(
                        {
                            "bank": bank,
                            "id": str(entry.get("id", fp.stem)),
                            "kind": "video" if fp.suffix.lower() in (".mp4", ".mov", ".webm") else "image",
                            "source_path": str(fp),
                        }
                    )
    if "article_covers" in banks and article_covers_manifest_path.is_file():
        cm = json.loads(article_covers_manifest_path.read_text(encoding="utf-8"))
        for entry in cm.get("covers", []):
            fn = str(entry.get("file", "")).strip()
            fp = article_covers_dir / fn
            if fp.is_file():
                targets.append(
                    {
                        "bank": "article_covers",
                        "id": str(entry.get("id", fp.stem)),
                        "kind": "image",
                        "source_path": str(fp),
                    }
                )
    return targets


def _save_resized_jpeg(src: Path, dst: Path, max_edge: int = 1024) -> None:
    with Image.open(src) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        rgb.save(dst, format="JPEG", quality=85)


def package_audit_frames(
    targets: list[dict[str, str]],
    staging_dir: Path,
    archive_path: Path,
    max_edge: int = 1024,
) -> int:
    frames_dir = staging_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    index_frames: list[dict[str, Any]] = []

    for target in targets:
        src = Path(target["source_path"])
        bank = target["bank"]
        asset_id = target["id"]
        if target["kind"] == "image":
            frame_name = f"{bank}__{asset_id}.jpg"
            _save_resized_jpeg(src, frames_dir / frame_name, max_edge=max_edge)
            index_frames.append(
                {"bank": bank, "id": asset_id, "source_path": str(src), "frame_file": f"frames/{frame_name}"}
            )
        else:
            try:
                dur = probe_duration_sec(src)
            except Exception:
                dur = 3.0
            for idx, frac in enumerate((0.15, 0.50, 0.85)):
                ts = max(0.05, dur * frac)
                frame_name = f"{bank}__{asset_id}_f{idx}.jpg"
                out_jpg = frames_dir / frame_name
                raw_jpg = staging_dir / f"_raw_{frame_name}"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-ss",
                        f"{ts:.2f}",
                        "-i",
                        str(src),
                        "-frames:v",
                        "1",
                        "-q:v",
                        "3",
                        str(raw_jpg),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if raw_jpg.is_file():
                    _save_resized_jpeg(raw_jpg, out_jpg, max_edge=max_edge)
                    raw_jpg.unlink()
                    index_frames.append(
                        {"bank": bank, "id": asset_id, "source_path": str(src), "frame_file": f"frames/{frame_name}"}
                    )

    (staging_dir / "index.json").write_text(
        json.dumps({"frames": index_frames}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(frames_dir, arcname="frames")
        tar.add(staging_dir / "index.json", arcname="index.json")
    return len(index_frames)


def apply_quarantine(
    report: dict[str, Any],
    *,
    static_manifest_path: Path = STATIC_MANIFEST_PATH,
    quarantine_garbled_dir: Path = QUARANTINE_GARBLED_DIR,
    article_covers_dir: Path = ARTICLE_COVERS_DIR,
    article_covers_manifest_path: Path = ARTICLE_COVERS_MANIFEST_PATH,
) -> int:
    flagged = [r for r in report.get("results", []) if r.get("flagged")]
    if not flagged:
        return 0

    static_dirty = False
    covers_dirty = False
    sm = json.loads(static_manifest_path.read_text(encoding="utf-8")) if static_manifest_path.is_file() else {}
    cm = (
        json.loads(article_covers_manifest_path.read_text(encoding="utf-8"))
        if article_covers_manifest_path.is_file()
        else {"covers": []}
    )
    moved = 0

    for rec in flagged:
        bank = rec["bank"]
        asset_id = rec["id"]
        src = Path(rec.get("source_path") or "")
        if not src.is_file():
            continue
        if bank == "image_bank":
            dest_dir = quarantine_garbled_dir
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest_dir / src.name))
            sm[bank] = [x for x in sm.get(bank, []) if x.get("id") != asset_id]
            static_dirty = True
            moved += 1
        elif bank in ("broll_bank", "intro_bg"):
            dest_dir = static_manifest_path.parent / f"_rejected_{bank}"
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest_dir / src.name))
            sm[bank] = [x for x in sm.get(bank, []) if x.get("id") != asset_id]
            static_dirty = True
            moved += 1
        elif bank == "article_covers":
            dest_dir = article_covers_dir / "_quarantine"
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest_dir / src.name))
            cm["covers"] = [x for x in cm.get("covers", []) if x.get("id") != asset_id]
            covers_dirty = True
            moved += 1
        print(f"[QUARANTINED] {bank}/{asset_id} -> {dest_dir / src.name} (hits={rec.get('ocr_hits')[:3]})")

    if static_dirty:
        shutil.copy2(static_manifest_path, static_manifest_path.with_suffix(".json.bak"))
        static_manifest_path.write_text(json.dumps(sm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if covers_dirty:
        shutil.copy2(article_covers_manifest_path, article_covers_manifest_path.with_suffix(".json.bak"))
        article_covers_manifest_path.write_text(json.dumps(cm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return moved


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch EasyOCR pseudo-text audit across static_bank and article_covers on Colab")
    parser.add_argument(
        "--banks",
        default=",".join(ALL_BANKS),
        help=f"Comma-separated banks to scan (default: {','.join(ALL_BANKS)})",
    )
    parser.add_argument("--gpu", default="T4", help="Colab GPU type (default: T4)")
    parser.add_argument("--fallback-gpus", default="L4", help="Comma-separated fallback GPUs on capacity error (default: L4)")
    parser.add_argument("--session", default="media-ocr-audit", help="Colab session name (default: media-ocr-audit)")
    parser.add_argument("--min-conf", type=float, default=0.45, help="EasyOCR confidence threshold (default: 0.45)")
    parser.add_argument("--min-chars", type=int, default=3, help="Minimum alphanumeric/CJK chars per hit (default: 3)")
    parser.add_argument("--max-edge", type=int, default=1024, help="Max JPEG edge length for upload (default: 1024)")
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT_OUT, help="Local JSON report destination")
    parser.add_argument("--quarantine", action="store_true", help="Move flagged assets to quarantine & prune manifests")
    parser.add_argument("--dry-run", action="store_true", help="List scan counts and Colab commands without spinning up GPU")
    args = parser.parse_args()

    banks = [b.strip() for b in args.banks.split(",") if b.strip() in ALL_BANKS]
    if not banks:
        print(f"[ERROR] No valid banks selected. Choose from: {', '.join(ALL_BANKS)}", file=sys.stderr)
        return 1

    targets = collect_audit_targets(banks)
    img_cnt = sum(1 for t in targets if t["kind"] == "image")
    vid_cnt = sum(1 for t in targets if t["kind"] == "video")
    print(f"[AUDIT] Banks={banks} -> {len(targets)} assets ({img_cnt} images, {vid_cnt} videos ≈ {img_cnt + vid_cnt * 3} frames)")
    if not targets:
        return 0

    colab = resolve_colab_bin()
    gpus = build_gpu_candidates(args.gpu, args.fallback_gpus)
    with tempfile.TemporaryDirectory(prefix="colab_ocr_audit_") as td:
        tmp_path = Path(td)
        archive_path = tmp_path / "audit_images.tar.gz"
        if args.dry_run:
            print(f"[DRY-RUN] Would package ~{img_cnt + vid_cnt * 3} resized JPEG frames (max_edge={args.max_edge}) -> {archive_path.name}")
        else:
            frame_cnt = package_audit_frames(targets, tmp_path, archive_path, max_edge=args.max_edge)
            size_mb = archive_path.stat().st_size / (1024 * 1024)
            print(f"[PACKED] {frame_cnt} frames -> {archive_path.name} ({size_mb:.2f} MB)")

        report_local = args.out.resolve()
        report_local.parent.mkdir(parents=True, exist_ok=True)
        started = False
        try:
            provision_session(colab=colab, session=args.session, gpus=gpus, dry_run=args.dry_run)
            started = True
            run_cmd([colab, "install", "-s", args.session, "easyocr"], dry_run=args.dry_run)
            run_cmd([colab, "upload", "-s", args.session, str(archive_path), "/content/audit_images.tar.gz"], dry_run=args.dry_run)
            run_cmd([colab, "upload", "-s", args.session, str(REMOTE_AUDIT_WORKER), "/content/colab_ocr_audit_worker.py"], dry_run=args.dry_run)
            run_cmd(
                [
                    colab,
                    "exec",
                    "-s",
                    args.session,
                    "--timeout",
                    "0",
                    "-f",
                    str(REMOTE_AUDIT_WORKER),
                    "--env",
                    f"COLAB_OCR_MIN_CONF={args.min_conf}",
                    "--env",
                    f"COLAB_OCR_MIN_CHARS={args.min_chars}",
                ],
                dry_run=args.dry_run,
            )
            run_cmd([colab, "download", "-s", args.session, "/content/ocr_audit_report.json", str(report_local)], dry_run=args.dry_run)
        finally:
            if started:
                try:
                    run_cmd([colab, "stop", "-s", args.session], dry_run=args.dry_run)
                except Exception as exc:
                    print(f"[WARN] Failed to stop Colab session '{args.session}': {exc}", file=sys.stderr)

        if args.dry_run:
            return 0

        report = json.loads(report_local.read_text(encoding="utf-8"))
        print(f"[REPORT] Total={report.get('total_assets')}, Flagged={report.get('flagged_count')} -> {report_local}")
        for r in report.get("results", []):
            if r.get("flagged"):
                print(f"  - [FLAG] {r['bank']}/{r['id']}: {r.get('ocr_hits', [])[:4]}")
        if args.quarantine:
            moved = apply_quarantine(report)
            print(f"[DONE] Quarantined {moved} flagged assets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
