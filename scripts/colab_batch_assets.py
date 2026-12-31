#!/usr/bin/env python3
"""Local orchestrator for offline Google Colab Pro batch asset generation.

Workflow (100% decoupled from daily 09:30 / 10:00 / 18:30 / 19:30 unattended cron):
  1. Run `scan_static_bank_gaps.py` -> produces `asset_plan.json` (pure-English zero-text prompts)
  2. Run `colab_batch_assets.py asset_plan.json --gpu L4 --register`
     - Provisions a Colab Pro GPU session (`colab new`)
     - Optionally mounts Google Drive (`--drive-cache`) to cache HuggingFace weights
     - Installs diffusers/accelerate (+ optional `easyocr` for remote pseudo-text QC)
     - Uploads `asset_plan.json` and `colab_remote_worker.py`
     - Runs `colab exec` on L4/A100 GPU with remote QC + auto re-roll
     - Downloads `/content/out_assets.tar.gz`
     - ALWAYS stops the remote Colab session in a `finally:` block to avoid burning compute units
     - Locally post-processes `image_bank`, `article_covers`, and `broll_bank` and updates manifests.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
MEDIAS_DIR = VIDEO_ENGINE_DIR.parent
PUBLIC_DIR = VIDEO_ENGINE_DIR / "public"
STATIC_BANK_DIR = PUBLIC_DIR / "assets" / "static_bank"
MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
ARTICLE_COVERS_DIR = MEDIAS_DIR / "assets" / "article_covers"
ARTICLE_COVERS_MANIFEST_PATH = ARTICLE_COVERS_DIR / "manifest.json"
REMOTE_WORKER = Path(__file__).resolve().parent / "colab_remote_worker.py"
UPSCALER_SCRIPT = Path(__file__).resolve().parent / "upscale_image_bank.py"
AUDIT_SCRIPT = Path(__file__).resolve().parent / "audit_static_bank.py"
DEFAULT_DRIVE_CACHE_DIR = "/content/drive/MyDrive/tech_watchtower_hf_cache"

RETRYABLE_ALLOC_MARKERS = (
    "503",
    "502",
    "504",
    "429",
    "temporarily unavailable",
    "capacity",
    "while allocating",
    "timed out",
    "timeout",
    "connectionerror",
    "remotedisconnected",
    "connection aborted",
    "connection reset",
    "broken pipe",
    "sslerror",
    "eof occurred",
)


def resolve_colab_bin() -> str:
    local_bin = Path.home() / ".local" / "bin" / "colab"
    if local_bin.is_file():
        return str(local_bin)
    found = shutil.which("colab")
    if found:
        return found
    raise FileNotFoundError("colab CLI not found. Install google-colab-cli first.")


def resolve_hf_token() -> str | None:
    for key in ("HF_TOKEN", "HUGGINGFACE_HUB_TOKEN"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    env_file = VIDEO_ENGINE_DIR / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() in ("HF_TOKEN", "HUGGINGFACE_HUB_TOKEN"):
                    cleaned = v.strip().strip("'").strip('"')
                    if cleaned:
                        return cleaned
    return None


def _redact_args(cmd: list[str]) -> list[str]:
    redacted: list[str] = []
    for arg in cmd:
        if arg.startswith(("HF_TOKEN=", "HUGGINGFACE_HUB_TOKEN=")):
            key = arg.split("=", 1)[0]
            redacted.append(f"{key}=***")
        else:
            redacted.append(arg)
    return redacted


def _redact_cmd(cmd: list[str]) -> str:
    return " ".join(_redact_args(cmd))


def run_cmd(cmd: list[str], dry_run: bool = False) -> None:
    printable = _redact_cmd(cmd)
    if dry_run:
        print(f"[DRY-RUN] {printable}")
        return
    print(f"[RUN] {printable}")
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as exc:
        raise subprocess.CalledProcessError(
            exc.returncode,
            _redact_args(cmd),
            output=exc.output,
            stderr=exc.stderr,
        ) from None


def build_gpu_candidates(primary_gpu: str, fallback_gpus: str | None) -> list[str]:
    primary = primary_gpu.strip().upper()
    if fallback_gpus is None:
        extras = ["G4", "A100"] if primary == "L4" else []
    else:
        extras = [g.strip().upper() for g in fallback_gpus.split(",") if g.strip()]

    candidates: list[str] = []
    for gpu in [primary, *extras]:
        if gpu and gpu not in candidates:
            candidates.append(gpu)
    return candidates


def is_retryable_alloc_error(output: str) -> bool:
    lowered = output.lower()
    return any(marker in lowered for marker in RETRYABLE_ALLOC_MARKERS)


def provision_session(
    colab: str,
    session: str,
    gpus: list[str],
    retries_per_gpu: int = 2,
    retry_wait: float = 15.0,
    dry_run: bool = False,
) -> str:
    attempts = max(1, retries_per_gpu)
    if dry_run:
        fallback_note = f" (fallbacks: {', '.join(gpus[1:])})" if len(gpus) > 1 else ""
        print(f"[DRY-RUN] {colab} new -s {session} --gpu {gpus[0]}{fallback_note}")
        return gpus[0]

    last_rc = 1
    last_cmd: list[str] = []
    for gpu_idx, gpu in enumerate(gpus):
        cmd = [colab, "new", "-s", session, "--gpu", gpu]
        last_cmd = cmd
        for attempt in range(1, attempts + 1):
            print(f"[RUN] {' '.join(cmd)} (attempt {attempt}/{attempts})")
            proc = subprocess.run(cmd, text=True, capture_output=True)
            if proc.stdout:
                print(proc.stdout, end="")
            if proc.stderr:
                print(proc.stderr, end="", file=sys.stderr)
            if proc.returncode == 0:
                print(f"[OK] Allocated Colab session '{session}' on {gpu}")
                return gpu

            last_rc = proc.returncode
            combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            if not is_retryable_alloc_error(combined):
                raise subprocess.CalledProcessError(proc.returncode, cmd)

            if attempt < attempts:
                wait_sec = retry_wait * attempt
                print(
                    f"[WARN] Allocation on {gpu} hit transient error (attempt {attempt}/{attempts}); "
                    f"retrying in {wait_sec:.0f}s...",
                    file=sys.stderr,
                )
                time.sleep(wait_sec)
            elif gpu_idx + 1 < len(gpus):
                next_gpu = gpus[gpu_idx + 1]
                print(
                    f"[WARN] Exhausted {gpu} allocation attempts; falling back to {next_gpu}...",
                    file=sys.stderr,
                )

    raise subprocess.CalledProcessError(last_rc, last_cmd)


def probe_duration_sec(video_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        text=True,
    ).strip()
    return round(float(out), 3)


def normalize_video_to_broll(src_mp4: Path, dst_mp4: Path) -> float:
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_mp4),
            "-an",
            "-vf",
            "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=60,format=yuv420p",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "medium",
            "-movflags",
            "+faststart",
            str(dst_mp4),
        ],
        check=True,
    )
    return probe_duration_sec(dst_mp4)


def register_assets(
    extracted_dir: Path,
    register_manifest: bool,
    upscale_images: bool,
    static_manifest_path: Path = MANIFEST_PATH,
    article_covers_dir: Path = ARTICLE_COVERS_DIR,
    article_covers_manifest_path: Path = ARTICLE_COVERS_MANIFEST_PATH,
) -> dict[str, int]:
    remote_manifest_path = extracted_dir / "out_assets" / "remote_manifest.json"
    if not remote_manifest_path.is_file():
        raise FileNotFoundError(f"Missing remote_manifest.json in {extracted_dir}")
    remote_items = json.loads(remote_manifest_path.read_text(encoding="utf-8")).get("items", [])

    static_manifest = json.loads(static_manifest_path.read_text(encoding="utf-8")) if static_manifest_path.is_file() else {}
    covers_manifest = (
        json.loads(article_covers_manifest_path.read_text(encoding="utf-8"))
        if article_covers_manifest_path.is_file()
        else {"covers": []}
    )
    static_dirty = False
    covers_dirty = False
    counts = {"image_bank": 0, "broll_bank": 0, "article_covers": 0, "qc_pass": 0, "qc_warn": 0}

    for item in remote_items:
        kind = item["kind"]
        asset_id = item["id"]
        src = extracted_dir / "out_assets" / item["remote_rel_path"]
        if not src.is_file():
            print(f"[WARN] Missing downloaded file: {src}", file=sys.stderr)
            continue

        if item.get("qc_status") == "WARN":
            counts["qc_warn"] += 1
            print(
                f"[WARN][REMOTE-QC] {asset_id} finished with warnings "
                f"reasons={item.get('qc_reasons')} ocr={item.get('ocr_hits')}",
                file=sys.stderr,
            )
        else:
            counts["qc_pass"] += 1

        if kind == "image_bank":
            dst = static_manifest_path.parent / "image_bank" / f"{asset_id}.png"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if upscale_images and UPSCALER_SCRIPT.is_file():
                subprocess.run([sys.executable, str(UPSCALER_SCRIPT), str(dst)], check=True)
            if register_manifest:
                bank = [x for x in static_manifest.get("image_bank", []) if x.get("id") != asset_id]
                entry = {
                    "id": asset_id,
                    "path": f"assets/static_bank/image_bank/{asset_id}.png",
                    "tags": item.get("tags", []),
                }
                if item.get("topic"):
                    entry["topic"] = item["topic"]
                if item.get("source_episode"):
                    entry["source_episode"] = item["source_episode"]
                bank.append(entry)
                static_manifest["image_bank"] = bank
                static_dirty = True
            counts["image_bank"] += 1
            print(f"[OK] Imported image_bank -> {dst}")

        elif kind == "article_covers":
            dst = article_covers_dir / f"{asset_id}.png"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if register_manifest:
                covers = [x for x in covers_manifest.get("covers", []) if x.get("id") != asset_id]
                covers.append(
                    {
                        "id": asset_id,
                        "file": f"{asset_id}.png",
                        "tags": item.get("tags", []),
                    }
                )
                covers_manifest["covers"] = covers
                covers_dirty = True
            counts["article_covers"] += 1
            print(f"[OK] Imported article_covers -> {dst}")

        elif kind == "broll_bank":
            dst = static_manifest_path.parent / "broll_bank" / f"{asset_id}.mp4"
            dur = normalize_video_to_broll(src, dst)
            if register_manifest:
                bank = [x for x in static_manifest.get("broll_bank", []) if x.get("id") != asset_id]
                entry = {
                    "id": asset_id,
                    "path": f"assets/static_bank/broll_bank/{asset_id}.mp4",
                    "tags": item.get("tags", []),
                    "durationSec": dur,
                }
                if item.get("topic"):
                    entry["topic"] = item["topic"]
                if item.get("source_episode"):
                    entry["source_episode"] = item["source_episode"]
                bank.append(entry)
                static_manifest["broll_bank"] = bank
                static_dirty = True
            counts["broll_bank"] += 1
            print(f"[OK] Imported broll_bank -> {dst} (durationSec={dur})")

    if static_dirty:
        static_manifest_path.write_text(json.dumps(static_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Updated {static_manifest_path}")
    if covers_dirty:
        article_covers_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        article_covers_manifest_path.write_text(
            json.dumps(covers_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"[OK] Updated {article_covers_manifest_path}")
    print(
        f"[SUMMARY] image_bank={counts['image_bank']}, broll_bank={counts['broll_bank']}, "
        f"article_covers={counts['article_covers']}, remote_qc_pass={counts['qc_pass']}, remote_qc_warn={counts['qc_warn']}"
    )
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Run offline batch asset generation on Google Colab Pro")
    parser.add_argument("plan_json", type=Path, help="Path to asset_plan.json from scan_static_bank_gaps.py")
    parser.add_argument("--gpu", default="L4", help="Colab Pro GPU type (T4, L4, A100; default: L4)")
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
    parser.add_argument("--register", action="store_true", help="Copy outputs to asset banks and update manifests")
    parser.add_argument("--no-upscale", action="store_true", help="Skip local 2x Real-ESRGAN upscale for image_bank")
    parser.add_argument("--no-audit", action="store_true", help="Skip automatic static_bank quality audit & prune")
    parser.add_argument(
        "--drive-cache",
        action="store_true",
        help="Mount Google Drive on Colab and persist HuggingFace model weights across runs",
    )
    parser.add_argument(
        "--drive-cache-dir",
        default=DEFAULT_DRIVE_CACHE_DIR,
        help=f"Remote HuggingFace cache path on mounted Drive (default: {DEFAULT_DRIVE_CACHE_DIR})",
    )
    parser.add_argument("--no-remote-qc", action="store_true", help="Disable remote luminance/contrast/motion QC")
    parser.add_argument("--no-remote-ocr", action="store_true", help="Disable remote EasyOCR pseudo-text gate")
    parser.add_argument(
        "--remote-retries",
        type=int,
        default=1,
        help="Automatic remote re-roll retries per item on QC/OCR failure (default: 1)",
    )
    parser.add_argument("--image-model", default=None, help="Override HuggingFace image model ID on Colab")
    parser.add_argument("--video-model", default=None, help="Override HuggingFace T2V model ID on Colab")
    parser.add_argument("--i2v-model", default=None, help="Override HuggingFace I2V model ID on Colab (default: Lightricks/LTX-Video)")
    parser.add_argument("--exec-timeout", type=float, default=0.0, help="colab exec idle timeout seconds (0 = no limit, default 0)")
    parser.add_argument("--staging-dir", type=Path, default=None, help="Optional directory to keep downloaded archive")
    parser.add_argument("--dry-run", action="store_true", help="Print exact Colab CLI commands without provisioning GPU")
    args = parser.parse_args()

    plan_path = args.plan_json.resolve()
    if not plan_path.is_file():
        print(f"[ERROR] Plan file not found: {plan_path}", file=sys.stderr)
        return 1

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    items = plan.get("items", [])
    if not items:
        print("[INFO] asset_plan.json contains 0 items; nothing to generate.")
        return 0

    colab = resolve_colab_bin()
    gpu_candidates = build_gpu_candidates(args.gpu, args.fallback_gpus)
    has_video = any(x.get("kind") == "broll_bank" for x in items)
    has_static_bank = any(x.get("kind") in ("image_bank", "broll_bank") for x in items)
    use_remote_qc = not args.no_remote_qc
    use_remote_ocr = use_remote_qc and not args.no_remote_ocr

    pip_pkgs = ["diffusers", "transformers", "accelerate", "safetensors", "sentencepiece"]
    if has_video:
        pip_pkgs.extend(["imageio", "imageio-ffmpeg", "ftfy"])
    if use_remote_ocr:
        pip_pkgs.append("easyocr")

    session = args.session
    with tempfile.TemporaryDirectory(prefix="colab_assets_") as tmp_dir:
        tmp_path = args.staging_dir.resolve() if args.staging_dir else Path(tmp_dir)
        tmp_path.mkdir(parents=True, exist_ok=True)
        local_archive = tmp_path / "out_assets.tar.gz"

        started = False
        try:
            provision_session(
                colab=colab,
                session=session,
                gpus=gpu_candidates,
                retries_per_gpu=args.alloc_retries,
                retry_wait=args.retry_wait,
                dry_run=args.dry_run,
            )
            started = True
            if args.drive_cache:
                run_cmd([colab, "drivemount", "-s", session, "/content/drive"], dry_run=args.dry_run)
            run_cmd([colab, "install", "-s", session, *pip_pkgs], dry_run=args.dry_run)

            # Prepare remote plan copy (uploads local I2V source frames without mutating caller's plan JSON)
            remote_plan_path = plan_path
            i2v_uploads: list[tuple[Path, str]] = []
            plan_copy = json.loads(json.dumps(plan))
            for item in plan_copy.get("items", []):
                if item.get("kind") == "broll_bank" and item.get("mode") == "i2v":
                    src_str = str(item.get("source_image_path") or "").strip()
                    src_path = Path(src_str)
                    if src_str and src_path.is_file():
                        remote_src = f"/content/i2v_{item['id']}{src_path.suffix or '.png'}"
                        i2v_uploads.append((src_path, remote_src))
                        item["remote_source_image"] = remote_src
            if i2v_uploads:
                remote_plan_path = tmp_path / "asset_plan_remote.json"
                remote_plan_path.write_text(json.dumps(plan_copy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                for local_img, remote_img in i2v_uploads:
                    run_cmd([colab, "upload", "-s", session, str(local_img), remote_img], dry_run=args.dry_run)

            run_cmd([colab, "upload", "-s", session, str(remote_plan_path), "/content/asset_plan.json"], dry_run=args.dry_run)
            run_cmd([colab, "upload", "-s", session, str(REMOTE_WORKER), "/content/colab_remote_worker.py"], dry_run=args.dry_run)
            exec_cmd = [colab, "exec", "-s", session, "--timeout", str(args.exec_timeout), "-f", str(REMOTE_WORKER)]
            hf_token = resolve_hf_token()
            if hf_token:
                exec_cmd.extend(["--env", f"HF_TOKEN={hf_token}"])
            else:
                print(
                    "[WARN] Local HF_TOKEN not set; gated HuggingFace models (e.g. FLUX.1-schnell) may return 401.",
                    file=sys.stderr,
                )
            if args.drive_cache:
                exec_cmd.extend(["--env", f"COLAB_DRIVE_CACHE={args.drive_cache_dir}"])
            exec_cmd.extend(["--env", f"COLAB_REMOTE_QC={'1' if use_remote_qc else '0'}"])
            exec_cmd.extend(["--env", f"COLAB_REMOTE_OCR={'1' if use_remote_ocr else '0'}"])
            exec_cmd.extend(["--env", f"COLAB_REMOTE_RETRIES={max(0, args.remote_retries)}"])
            if args.image_model:
                exec_cmd.extend(["--env", f"COLAB_IMAGE_MODEL={args.image_model}"])
            if args.video_model:
                exec_cmd.extend(["--env", f"COLAB_VIDEO_MODEL={args.video_model}"])
            if args.i2v_model:
                exec_cmd.extend(["--env", f"COLAB_I2V_MODEL={args.i2v_model}"])
            run_cmd(exec_cmd, dry_run=args.dry_run)
            run_cmd([colab, "download", "-s", session, "/content/out_assets.tar.gz", str(local_archive)], dry_run=args.dry_run)
        finally:
            if started:
                try:
                    run_cmd([colab, "stop", "-s", session], dry_run=args.dry_run)
                except Exception as exc:
                    print(f"[WARN] Failed to stop Colab session '{session}': {exc}", file=sys.stderr)

        if args.dry_run:
            print(
                f"[DRY-RUN] Plan has {len(items)} items "
                f"(register={args.register}, upscale={not args.no_upscale}, "
                f"drive_cache={args.drive_cache}, remote_qc={use_remote_qc}, remote_ocr={use_remote_ocr}, "
                f"audit={args.register and not args.no_audit and has_static_bank})."
            )
            if args.register and not args.no_audit and has_static_bank and AUDIT_SCRIPT.is_file():
                print(f"[DRY-RUN] {sys.executable} {AUDIT_SCRIPT} --banks image_bank,broll_bank,intro_bg --prune")
            return 0

        with tarfile.open(local_archive, "r:gz") as tar:
            tar.extractall(tmp_path)
        register_assets(tmp_path, register_manifest=args.register, upscale_images=not args.no_upscale)
        if args.register and not args.no_audit and has_static_bank and AUDIT_SCRIPT.is_file():
            run_cmd([sys.executable, str(AUDIT_SCRIPT), "--banks", "image_bank,broll_bank,intro_bg", "--prune"])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
