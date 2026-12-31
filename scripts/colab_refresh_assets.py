#!/usr/bin/env python3
"""One-command offline asset factory: scan recent video/article gaps -> generate on Colab Pro -> register.

Examples:
  colab-assets                              # Scan last 30 days (video gaps + quarantine backfill)
  colab-assets --dry-run                    # Preview discovered gaps & exact Colab CLI commands (0 GPU cost)
  colab-assets --kind article_covers --limit 10 --drive-cache
  colab-assets --kind all --limit 12 --gpu L4 --drive-cache
  colab-assets --kind broll_bank --limit 4 --gpu A100
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_ENGINE_DIR = SCRIPTS_DIR.parent
VENV_PY = VIDEO_ENGINE_DIR / ".venv" / "bin" / "python3"
SCAN_SCRIPT = SCRIPTS_DIR / "scan_static_bank_gaps.py"
BATCH_SCRIPT = SCRIPTS_DIR / "colab_batch_assets.py"
DEFAULT_PLAN = SCRIPTS_DIR / "asset_plan.json"


def resolve_python() -> str:
    return str(VENV_PY) if VENV_PY.is_file() else sys.executable


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="colab-assets",
        description="One-command offline Colab Pro asset refresh (scan topic gaps -> GPU generate -> remote QC -> register)",
    )
    parser.add_argument("--days", type=int, default=30, help="Scan episodes/articles from the last N days (0 = all, default: 30)")
    parser.add_argument("--limit", type=int, default=8, help="Max assets to generate in one batch (default: 8)")
    parser.add_argument(
        "--kind",
        choices=("image_bank", "broll_bank", "both", "article_covers", "all"),
        default="both",
        help="Target asset bank (default: both)",
    )
    parser.add_argument("--no-quarantine", action="store_true", help="Skip P0 backfill for quarantine_garbled_text/ PNGs")
    parser.add_argument(
        "--broll-mode",
        choices=("t2v", "i2v"),
        default="t2v",
        help="B-roll generation mode: t2v (text-to-video) or i2v (image_bank first frame to video)",
    )
    parser.add_argument("--gpu", default="L4", help="Colab Pro GPU type: T4, L4, A100 (default: L4)")
    parser.add_argument(
        "--fallback-gpus",
        default=None,
        help="Comma-separated fallback GPUs on 503/capacity error (default: G4,A100 when --gpu L4; pass '' to disable)",
    )
    parser.add_argument(
        "--alloc-retries",
        type=int,
        default=2,
        help="Attempts per GPU when `colab new` fails with 503/capacity error (default: 2)",
    )
    parser.add_argument(
        "--retry-wait",
        type=float,
        default=15.0,
        help="Base wait seconds before retrying `colab new` (default: 15)",
    )
    parser.add_argument("--session", default="media-assets", help="Colab session name (default: media-assets)")
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="Asset plan JSON path")
    parser.add_argument("--skip-scan", action="store_true", help="Reuse existing --plan JSON without re-scanning")
    parser.add_argument("--plan-only", action="store_true", help="Only generate --plan JSON and exit before calling Colab")
    parser.add_argument("--no-register", action="store_true", help="Download assets without modifying manifests")
    parser.add_argument("--no-upscale", action="store_true", help="Skip local 2x Real-ESRGAN upscale for image_bank")
    parser.add_argument("--no-audit", action="store_true", help="Skip automatic static_bank quality audit & prune")
    parser.add_argument(
        "--drive-cache",
        action="store_true",
        help="Mount Google Drive on Colab and cache HuggingFace model weights across runs",
    )
    parser.add_argument("--drive-cache-dir", default=None, help="Override remote HuggingFace cache directory on Drive")
    parser.add_argument("--no-remote-qc", action="store_true", help="Disable remote luminance/contrast/motion QC")
    parser.add_argument("--no-remote-ocr", action="store_true", help="Disable remote EasyOCR pseudo-text gate")
    parser.add_argument("--remote-retries", type=int, default=1, help="Remote QC re-roll retries per item (default: 1)")
    parser.add_argument("--image-model", default=None, help="Override HuggingFace image model ID")
    parser.add_argument("--video-model", default=None, help="Override HuggingFace T2V model ID")
    parser.add_argument("--i2v-model", default=None, help="Override HuggingFace I2V model ID (default: Lightricks/LTX-Video)")
    parser.add_argument("--dry-run", action="store_true", help="Scan gaps and print Colab commands without spinning up GPU")
    args = parser.parse_args()

    py = resolve_python()
    plan_path = args.plan.resolve()

    if not args.skip_scan:
        scan_cmd = [
            py,
            str(SCAN_SCRIPT),
            "--days",
            str(args.days),
            "--limit",
            str(args.limit),
            "--kind",
            args.kind,
            "--broll-mode",
            args.broll_mode,
            "--out",
            str(plan_path),
        ]
        if args.no_quarantine:
            scan_cmd.append("--no-quarantine")
        subprocess.run(scan_cmd, check=True)

    if args.plan_only:
        print(f"[DONE] Plan ready for manual review: {plan_path}")
        return 0

    batch_cmd = [
        py,
        str(BATCH_SCRIPT),
        str(plan_path),
        "--gpu",
        args.gpu,
        "--alloc-retries",
        str(args.alloc_retries),
        "--retry-wait",
        str(args.retry_wait),
        "--remote-retries",
        str(args.remote_retries),
        "--session",
        args.session,
    ]
    if args.fallback_gpus is not None:
        batch_cmd.extend(["--fallback-gpus", args.fallback_gpus])
    if not args.no_register:
        batch_cmd.append("--register")
    if args.no_upscale:
        batch_cmd.append("--no-upscale")
    if args.no_audit:
        batch_cmd.append("--no-audit")
    if args.drive_cache:
        batch_cmd.append("--drive-cache")
    if args.drive_cache_dir:
        batch_cmd.extend(["--drive-cache-dir", args.drive_cache_dir])
    if args.no_remote_qc:
        batch_cmd.append("--no-remote-qc")
    if args.no_remote_ocr:
        batch_cmd.append("--no-remote-ocr")
    if args.image_model:
        batch_cmd.extend(["--image-model", args.image_model])
    if args.video_model:
        batch_cmd.extend(["--video-model", args.video_model])
    if args.i2v_model:
        batch_cmd.extend(["--i2v-model", args.i2v_model])
    if args.dry_run:
        batch_cmd.append("--dry-run")

    subprocess.run(batch_cmd, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
