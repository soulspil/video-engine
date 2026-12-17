#!/usr/bin/env python3
"""Ingest & standardize Google Flow (.mp4) assets into public/assets/static_bank/.

Pipeline per video:
  1. Strip native audio (-an)
  2. Verify specs (1080x1920, h264, yuv420p, >=24fps); lossless copy if compliant,
     otherwise scale/crop & transcode via libx264
  3. Run Zone 2 main-stage anti-static check (crop=1080:1018:0:422, freezedetect n=-55dB d=2.0)
  4. Run dark-tone & safe-zone luma audit (via audit_static_bank if Pillow is available)
  5. Archive to public/assets/static_bank/<bank>/<id>.mp4 and upsert manifest.json
     with exact durationSec (backing up manifest.json.bak first)
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = VIDEO_ENGINE_DIR / "public"
STATIC_BANK_DIR = PUBLIC_DIR / "assets" / "static_bank"
MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
DEFAULT_META_PATH = VIDEO_ENGINE_DIR / "scripts" / "flow_prompts_batch.json"
VALID_BANKS = ("intro_bg", "broll_bank")


def resolve_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        cand = Path(prefix) / name
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Required binary not found: {name}")


def parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        den_f = float(den)
        return float(num) / den_f if den_f > 0 else 0.0
    return float(rate_str)


def probe_media(path: Path, ffprobe_bin: str) -> dict[str, Any]:
    out = subprocess.check_output(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    data = json.loads(out)
    streams = data.get("streams") or []
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams:
        raise ValueError("No video stream found")

    vs = v_streams[0]
    dur_raw = vs.get("duration") or (data.get("format") or {}).get("duration") or 0.0
    fps = parse_fps(str(vs.get("avg_frame_rate") or vs.get("r_frame_rate") or "0/1"))
    if fps <= 0:
        fps = parse_fps(str(vs.get("r_frame_rate") or "0/1"))

    return {
        "width": int(vs.get("width") or 0),
        "height": int(vs.get("height") or 0),
        "codec": str(vs.get("codec_name") or ""),
        "pix_fmt": str(vs.get("pix_fmt") or ""),
        "fps": round(fps, 3),
        "duration": round(float(dur_raw), 3),
        "audio_streams": len(a_streams),
    }


def sanitize_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip().lower()).strip("_")
    return cleaned or "flow_asset"


def infer_bank(asset_id: str, explicit_bank: str) -> str:
    if explicit_bank in VALID_BANKS:
        return explicit_bank
    if asset_id.startswith(("intro_", "flow_intro_")):
        return "intro_bg"
    return "broll_bank"


def load_batch_meta(meta_path: Path | None) -> dict[str, dict[str, Any]]:
    if not meta_path or not meta_path.is_file():
        return {}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    items = raw.get("items") if isinstance(raw, dict) else raw
    mapping: dict[str, dict[str, Any]] = {}
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                mapping[str(item["id"])] = item
    return mapping


def standardize_video(
    src: Path,
    dst: Path,
    info: dict[str, Any],
    ffmpeg_bin: str,
    force_transcode: bool = False,
) -> str:
    needs_transcode = force_transcode or not (
        info["width"] == 1080
        and info["height"] == 1920
        and info["codec"] == "h264"
        and info["pix_fmt"] == "yuv420p"
        and info["fps"] >= 24.0
    )

    if not needs_transcode:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-an",
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            str(dst),
        ]
        mode = "remux_copy(-an)"
    else:
        target_fps = 30 if info["fps"] < 24.0 or info["fps"] > 60.0 else round(info["fps"])
        vf = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,setsar=1"
        )
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            vf,
            "-r",
            str(target_fps),
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(dst),
        ]
        mode = f"transcode_libx264({target_fps}fps,-an)"

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({mode}): {proc.stderr.strip()}")
    return mode


def check_zone2_freeze(video_path: Path, ffmpeg_bin: str) -> tuple[bool, list[str]]:
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-v",
            "info",
            "-i",
            str(video_path),
            "-vf",
            "crop=1080:1018:0:422,freezedetect=n=-55dB:d=2.0",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    hits = [
        line.strip()
        for line in proc.stderr.splitlines()
        if "freeze_start" in line or "freeze_duration" in line or "freeze_end" in line
    ]
    return (len(hits) == 0), hits


def check_dark_tone_audit(
    video_path: Path, ffprobe_bin: str, ffmpeg_bin: str
) -> tuple[bool, list[str], dict[str, Any]]:
    try:
        sys.path.insert(0, str(VIDEO_ENGINE_DIR / "scripts"))
        import audit_static_bank as auditor  # type: ignore

        res = auditor.analyze_video(
            video_path,
            ffprobe_bin=ffprobe_bin,
            ffmpeg_bin=ffmpeg_bin,
            min_width=1080,
            min_height=1920,
            min_aspect=0.55,
            max_aspect=0.58,
            min_duration=2.0,
            sample_frames=6,
            min_motion=0.05,
            max_frozen_ratio=0.8,
            frozen_diff_threshold=0.05,
            min_luma=0.5,
            max_luma=135.0,
            max_safezone_luma=145.0,
            max_bright_ratio=0.25,
            min_std=2.5,
            min_edge=0.35,
        )
        return bool(res["ok"]), list(res["reasons"]), dict(res["metrics"])
    except ImportError:
        return True, ["audit_static_bank skipped (Pillow not installed in current python)"], {}


def upsert_manifest(
    manifest_path: Path, bank: str, asset_id: str, tags: list[str], duration_sec: float
) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.setdefault(bank, [])
    rel_path = f"assets/static_bank/{bank}/{asset_id}.mp4"
    new_entry = {
        "id": asset_id,
        "path": rel_path,
        "tags": tags,
        "durationSec": round(duration_sec, 3),
    }
    for idx, item in enumerate(entries):
        if isinstance(item, dict) and item.get("id") == asset_id:
            entries[idx] = new_entry
            break
    else:
        entries.append(new_entry)

    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def process_one(
    src: Path,
    *,
    bank: str,
    asset_id: str,
    tags: list[str],
    ffmpeg_bin: str,
    ffprobe_bin: str,
    dry_run: bool,
    force_transcode: bool,
    skip_freeze: bool,
    skip_luma: bool,
    manifest_path: Path,
) -> tuple[bool, str]:
    try:
        src_info = probe_media(src, ffprobe_bin)
    except Exception as exc:
        return False, f"ffprobe failed: {exc}"

    with tempfile.TemporaryDirectory(prefix="flow_ingest_") as tmp:
        out_tmp = Path(tmp) / f"{asset_id}.mp4"
        try:
            mode = standardize_video(
                src, out_tmp, src_info, ffmpeg_bin, force_transcode=force_transcode
            )
            out_info = probe_media(out_tmp, ffprobe_bin)
        except Exception as exc:
            return False, str(exc)

        if out_info["audio_streams"] != 0:
            return False, f"audio stream still present ({out_info['audio_streams']})"
        if out_info["width"] != 1080 or out_info["height"] != 1920:
            return False, f"unexpected resolution {out_info['width']}x{out_info['height']}"
        if out_info["fps"] < 24.0:
            return False, f"fps too low ({out_info['fps']}<24)"
        if out_info["duration"] < 2.0:
            return False, f"duration too short ({out_info['duration']}s<2.0s)"

        if not skip_freeze:
            ok_freeze, hits = check_zone2_freeze(out_tmp, ffmpeg_bin)
            if not ok_freeze:
                return False, f"Zone 2 freeze >=2.0s detected: {' | '.join(hits[:3])}"

        luma_note = ""
        if not skip_luma:
            ok_luma, reasons, metrics = check_dark_tone_audit(out_tmp, ffprobe_bin, ffmpeg_bin)
            if not ok_luma:
                return False, f"dark-tone/quality audit failed: {', '.join(reasons)}"
            if metrics:
                luma_note = (
                    f" luma={metrics.get('mean_luma')}, "
                    f"top={metrics.get('top_luma')}, bot={metrics.get('bottom_luma')}, "
                    f"motion={metrics.get('motion_mean')}"
                )

        dst_dir = STATIC_BANK_DIR / bank
        dst_path = dst_dir / f"{asset_id}.mp4"
        if not dry_run:
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_tmp, dst_path)
            upsert_manifest(manifest_path, bank, asset_id, tags, out_info["duration"])

        prefix = "[DRY-RUN PASS]" if dry_run else "[INGESTED]"
        return (
            True,
            f"{prefix} {bank}/{asset_id}.mp4 | {mode} | "
            f"{out_info['width']}x{out_info['height']} {out_info['codec']} "
            f"{out_info['fps']}fps {out_info['duration']}s audio=0{luma_note}",
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Standardize Google Flow .mp4 clips and ingest into static_bank + manifest.json."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="Single raw .mp4 file from Google Flow")
    group.add_argument("--input-dir", type=Path, help="Folder of raw .mp4 files (e.g. ~/Downloads/flow_inbox)")
    parser.add_argument(
        "--bank",
        choices=("auto", "intro_bg", "broll_bank"),
        default="auto",
        help="Target bank (default: auto, inferred from meta JSON or intro_ prefix)",
    )
    parser.add_argument("--id", dest="asset_id", default="", help="Target asset ID (single-file mode)")
    parser.add_argument("--tags", default="", help="Comma-separated tags (overrides meta JSON)")
    parser.add_argument(
        "--meta",
        type=Path,
        default=DEFAULT_META_PATH,
        help=f"Optional batch metadata JSON (default: {DEFAULT_META_PATH})",
    )
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH, help="Path to manifest.json")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing to static_bank/manifest.json")
    parser.add_argument("--force-transcode", action="store_true", help="Always transcode with libx264")
    parser.add_argument("--skip-freeze-check", action="store_true", help="Skip Zone 2 freezedetect")
    parser.add_argument("--skip-luma-check", action="store_true", help="Skip dark-tone luma audit")
    args = parser.parse_args()

    ffmpeg_bin = resolve_bin("ffmpeg")
    ffprobe_bin = resolve_bin("ffprobe")
    batch_meta = load_batch_meta(args.meta)

    files: list[Path] = []
    if args.input:
        p = args.input.expanduser().resolve()
        if not p.is_file():
            print(f"[ERROR] Input file not found: {p}", file=sys.stderr)
            return 1
        files = [p]
    else:
        d = args.input_dir.expanduser().resolve()
        if not d.is_dir():
            print(f"[ERROR] Input directory not found: {d}", file=sys.stderr)
            return 1
        files = sorted(d.glob("*.mp4"))
        if not files:
            print(f"[WARN] No .mp4 files found in {d}")
            return 0

    manifest_path = args.manifest.resolve()
    if not args.dry_run:
        if not manifest_path.is_file():
            print(f"[ERROR] Manifest not found: {manifest_path}", file=sys.stderr)
            return 1
        shutil.copy2(manifest_path, manifest_path.with_suffix(".json.bak"))

    passed = 0
    failed = 0
    for src in files:
        asset_id = sanitize_id(args.asset_id if (args.input and args.asset_id) else src.stem)
        meta_item = batch_meta.get(asset_id, {})
        bank = args.bank if args.bank in VALID_BANKS else str(meta_item.get("bank") or infer_bank(asset_id, "auto"))
        if args.tags.strip():
            tags = [t.strip() for t in args.tags.split(",") if t.strip()]
        elif isinstance(meta_item.get("tags"), list) and meta_item["tags"]:
            tags = [str(t) for t in meta_item["tags"]]
        else:
            tags = [tok for tok in asset_id.split("_") if tok not in ("flow", "intro", "broll")]

        ok, msg = process_one(
            src,
            bank=bank,
            asset_id=asset_id,
            tags=tags,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
            dry_run=args.dry_run,
            force_transcode=args.force_transcode,
            skip_freeze=args.skip_freeze_check,
            skip_luma=args.skip_luma_check,
            manifest_path=manifest_path,
        )
        print(f"{'OK  ' if ok else 'FAIL'} | {src.name} -> {msg}")
        if ok:
            passed += 1
        else:
            failed += 1

    print(f"\nSummary: passed={passed}, failed={failed}, dry_run={args.dry_run}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
