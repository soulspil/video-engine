#!/usr/bin/env python3
"""Static-bank quality auditor & pruner for `image_bank` (PNG), `broll_bank` (MP4), and `intro_bg` (MP4).

Checks:
  - image_bank (PNG):
      1. File existence & decodability
      2. Portrait 9:16 aspect ratio & minimum resolution
      3. Dark-charcoal studio aesthetic (no bright/white backgrounds, readable top/bottom safe zones)
      4. Contrast & edge detail (rejects blank/solid or severely blurred frames)
      5. Manifest <-> disk consistency (missing files & orphan PNGs)
  - broll_bank & intro_bg (MP4):
      1. File existence & valid video stream (ffprobe)
      2. Portrait 9:16 aspect ratio, minimum resolution, minimum duration
      3. Motion / static-frame detection across sampled frames (rejects frozen or near-static MP4s)
      4. Dark-charcoal studio aesthetic & safe-zone readability across sampled frames
      5. Manifest <-> disk consistency (missing files & orphan MP4s)

Default mode is read-only audit. Pass `--prune` to safely quarantine rejected files under
`public/assets/static_bank/_rejected_<bank>/` and remove them from `manifest.json`
(with an automatic `manifest.json.bak` backup).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageFilter, ImageStat

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = VIDEO_ENGINE_DIR / "public"
STATIC_BANK_DIR = PUBLIC_DIR / "assets" / "static_bank"
MANIFEST_PATH = STATIC_BANK_DIR / "manifest.json"
REJECTED_HISTORY_PATH = STATIC_BANK_DIR / "rejected_history.json"
ALL_BANKS = ("image_bank", "broll_bank", "intro_bg", "icons_3d")
VIDEO_BANKS = ("broll_bank", "intro_bg")


def resolve_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        cand = Path(prefix) / name
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Required binary not found: {name}")


def _frame_stats(rgb: Image.Image) -> dict[str, float]:
    sample = rgb.resize((270, 480), Image.Resampling.BILINEAR)
    gray = sample.convert("L")
    stat = ImageStat.Stat(gray)
    mean_luma = round(stat.mean[0], 1)
    std_luma = round(stat.stddev[0], 1)

    hist = gray.histogram()
    total_px = sum(hist) or 1
    bright_ratio = round(sum(hist[220:]) / total_px, 3)

    top_luma = round(ImageStat.Stat(gray.crop((0, 0, 270, int(480 * 0.22)))).mean[0], 1)
    bottom_luma = round(ImageStat.Stat(gray.crop((0, int(480 * 0.80), 270, 480))).mean[0], 1)
    edge_mean = round(ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).mean[0], 1)

    return {
        "mean_luma": mean_luma,
        "std_luma": std_luma,
        "bright_ratio": bright_ratio,
        "top_luma": top_luma,
        "bottom_luma": bottom_luma,
        "edge_mean": edge_mean,
    }


def _check_frame_metrics(
    m: dict[str, float],
    *,
    min_luma: float,
    max_luma: float,
    max_safezone_luma: float,
    max_bright_ratio: float,
    min_std: float,
    min_edge: float,
) -> list[str]:
    reasons: list[str] = []
    if m["mean_luma"] < min_luma:
        reasons.append(f"too_dark(luma={m['mean_luma']}<{min_luma})")
    if m["mean_luma"] > max_luma:
        reasons.append(f"too_bright(luma={m['mean_luma']}>{max_luma})")
    if m["top_luma"] > max_safezone_luma:
        reasons.append(f"bright_top_safezone({m['top_luma']}>{max_safezone_luma})")
    if m["bottom_luma"] > max_safezone_luma:
        reasons.append(f"bright_bottom_safezone({m['bottom_luma']}>{max_safezone_luma})")
    if m["bright_ratio"] > max_bright_ratio:
        reasons.append(f"overexposed_or_white_bg(bright={m['bright_ratio']:.1%}>{max_bright_ratio:.0%})")
    if m["std_luma"] < min_std:
        reasons.append(f"low_contrast_or_blank(std={m['std_luma']}<{min_std})")
    if m["edge_mean"] < min_edge:
        reasons.append(f"too_blurry_or_empty(edge={m['edge_mean']}<{min_edge})")
    return reasons


def analyze_image(
    img_path: Path,
    *,
    min_width: int,
    min_height: int,
    min_aspect: float,
    max_aspect: float,
    min_luma: float,
    max_luma: float,
    max_safezone_luma: float,
    max_bright_ratio: float,
    min_std: float,
    min_edge: float,
) -> dict[str, Any]:
    reasons: list[str] = []
    metrics: dict[str, Any] = {}

    if not img_path.is_file():
        return {"ok": False, "reasons": ["missing_file"], "metrics": metrics}
    if img_path.stat().st_size == 0:
        return {"ok": False, "reasons": ["empty_file"], "metrics": metrics}

    try:
        with Image.open(img_path) as raw:
            raw.load()
            w, h = raw.size
            rgb = raw.convert("RGB")
    except Exception as exc:
        return {"ok": False, "reasons": [f"corrupt_image:{exc}"], "metrics": metrics}

    aspect = round(w / h, 4) if h else 0.0
    metrics["size"] = f"{w}x{h}"
    metrics["aspect"] = aspect

    if w < min_width or h < min_height:
        reasons.append(f"low_res({w}x{h}<{min_width}x{min_height})")
    if w >= h:
        reasons.append(f"not_portrait({w}x{h})")
    elif not (min_aspect <= aspect <= max_aspect):
        reasons.append(f"bad_aspect({aspect:.3f})")

    fstats = _frame_stats(rgb)
    metrics.update(fstats)
    reasons.extend(
        _check_frame_metrics(
            fstats,
            min_luma=min_luma,
            max_luma=max_luma,
            max_safezone_luma=max_safezone_luma,
            max_bright_ratio=max_bright_ratio,
            min_std=min_std,
            min_edge=min_edge,
        )
    )
    return {"ok": len(reasons) == 0, "reasons": reasons, "metrics": metrics}


def analyze_icon(
    icon_path: Path,
    *,
    min_size: int = 512,
    min_transparent_ratio: float = 0.15,
    max_transparent_ratio: float = 0.96,
    min_edge: float = 1.5,
) -> dict[str, Any]:
    reasons: list[str] = []
    metrics: dict[str, Any] = {}

    if not icon_path.is_file():
        return {"ok": False, "reasons": ["missing_file"], "metrics": metrics}
    if icon_path.stat().st_size == 0:
        return {"ok": False, "reasons": ["empty_file"], "metrics": metrics}

    try:
        with Image.open(icon_path) as raw:
            raw.load()
            w, h = raw.size
            mode = raw.mode
            rgba = raw.convert("RGBA") if "A" in mode else None
    except Exception as exc:
        return {"ok": False, "reasons": [f"corrupt_icon:{exc}"], "metrics": metrics}

    aspect = round(w / h, 4) if h else 0.0
    metrics["size"] = f"{w}x{h}"
    metrics["aspect"] = aspect
    metrics["mode"] = mode

    if w < min_size or h < min_size:
        reasons.append(f"low_res({w}x{h}<{min_size}x{min_size})")
    if not (0.9 <= aspect <= 1.1):
        reasons.append(f"not_square({w}x{h})")

    if rgba is None:
        reasons.append(f"no_alpha_channel(mode={mode})")
        return {"ok": False, "reasons": reasons, "metrics": metrics}

    alpha = rgba.getchannel("A")
    hist = alpha.histogram()
    total_px = sum(hist) or 1
    transparent_ratio = round(sum(hist[:16]) / total_px, 3)
    metrics["transparent_ratio"] = transparent_ratio

    if transparent_ratio < min_transparent_ratio:
        reasons.append(f"opaque_background(transparent={transparent_ratio:.1%}<{min_transparent_ratio:.0%})")
    if transparent_ratio > max_transparent_ratio:
        reasons.append(f"mostly_empty_icon(transparent={transparent_ratio:.1%}>{max_transparent_ratio:.0%})")

    sample_gray = rgba.resize((256, 256), Image.Resampling.BILINEAR).convert("L")
    edge_mean = round(ImageStat.Stat(sample_gray.filter(ImageFilter.FIND_EDGES)).mean[0], 1)
    metrics["edge_mean"] = edge_mean
    if edge_mean < min_edge:
        reasons.append(f"too_blurry_or_empty(edge={edge_mean}<{min_edge})")

    return {"ok": len(reasons) == 0, "reasons": reasons, "metrics": metrics}


def probe_video(video_path: Path, ffprobe_bin: str) -> dict[str, Any]:
    out = subprocess.check_output(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,codec_name,duration,r_frame_rate,nb_frames",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        text=True,
    )
    data = json.loads(out)
    streams = data.get("streams") or []
    if not streams:
        raise ValueError("no video stream")
    st = streams[0]
    dur_raw = st.get("duration") or (data.get("format") or {}).get("duration")
    dur = float(dur_raw) if dur_raw is not None else 0.0
    return {
        "width": int(st.get("width", 0)),
        "height": int(st.get("height", 0)),
        "codec": st.get("codec_name", ""),
        "duration": round(dur, 3),
    }


def analyze_video(
    video_path: Path,
    *,
    ffprobe_bin: str,
    ffmpeg_bin: str,
    min_width: int,
    min_height: int,
    min_aspect: float,
    max_aspect: float,
    min_duration: float,
    sample_frames: int,
    min_motion: float,
    max_frozen_ratio: float,
    frozen_diff_threshold: float,
    min_luma: float,
    max_luma: float,
    max_safezone_luma: float,
    max_bright_ratio: float,
    min_std: float,
    min_edge: float,
) -> dict[str, Any]:
    reasons: list[str] = []
    metrics: dict[str, Any] = {}

    if not video_path.is_file():
        return {"ok": False, "reasons": ["missing_file"], "metrics": metrics}
    if video_path.stat().st_size == 0:
        return {"ok": False, "reasons": ["empty_file"], "metrics": metrics}

    try:
        info = probe_video(video_path, ffprobe_bin)
    except Exception as exc:
        return {"ok": False, "reasons": [f"corrupt_video:{exc}"], "metrics": metrics}

    w, h, dur = info["width"], info["height"], info["duration"]
    aspect = round(w / h, 4) if h else 0.0
    metrics["size"] = f"{w}x{h}"
    metrics["aspect"] = aspect
    metrics["duration"] = dur
    metrics["codec"] = info["codec"]

    if w < min_width or h < min_height:
        reasons.append(f"low_res({w}x{h}<{min_width}x{min_height})")
    if w >= h:
        reasons.append(f"not_portrait({w}x{h})")
    elif not (min_aspect <= aspect <= max_aspect):
        reasons.append(f"bad_aspect({aspect:.3f})")
    if dur < min_duration:
        reasons.append(f"too_short({dur}s<{min_duration}s)")

    # Extract evenly spaced frames for motion & visual quality audit
    n_samples = max(3, sample_frames)
    fps = n_samples / max(dur, 0.5)
    with tempfile.TemporaryDirectory(prefix="audit_mp4_") as tmp:
        pattern = str(Path(tmp) / "f_%03d.png")
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-v",
                "error",
                "-i",
                str(video_path),
                "-vf",
                f"fps={fps:.4f},scale=270:480:flags=bilinear",
                "-frames:v",
                str(n_samples),
                pattern,
            ],
            capture_output=True,
            text=True,
        )
        frame_files = sorted(Path(tmp).glob("f_*.png"))
        if proc.returncode != 0 or len(frame_files) < 2:
            reasons.append(f"frame_extract_failed(count={len(frame_files)})")
            return {"ok": False, "reasons": reasons, "metrics": metrics}

        grays: list[Image.Image] = []
        per_frame: list[dict[str, float]] = []
        for fp in frame_files:
            with Image.open(fp) as im:
                rgb = im.convert("RGB")
                grays.append(rgb.convert("L"))
                per_frame.append(_frame_stats(rgb))

    diffs: list[float] = []
    for a, b in zip(grays, grays[1:]):
        diff_img = ImageChops.difference(a, b)
        diffs.append(ImageStat.Stat(diff_img).mean[0])

    motion_mean = round(sum(diffs) / len(diffs), 2) if diffs else 0.0
    motion_max = round(max(diffs), 2) if diffs else 0.0
    frozen_pairs = sum(1 for d in diffs if d < frozen_diff_threshold)
    frozen_ratio = round(frozen_pairs / len(diffs), 3) if diffs else 1.0

    avg_frame = {
        k: round(sum(f[k] for f in per_frame) / len(per_frame), 3 if k == "bright_ratio" else 1)
        for k in per_frame[0]
    }
    metrics.update(avg_frame)
    metrics["motion_mean"] = motion_mean
    metrics["motion_max"] = motion_max
    metrics["frozen_ratio"] = frozen_ratio
    metrics["sampled_frames"] = len(per_frame)

    if motion_mean < min_motion:
        reasons.append(f"static_or_low_motion(motion={motion_mean}<{min_motion})")
    if frozen_ratio > max_frozen_ratio:
        reasons.append(f"mostly_frozen(frozen={frozen_ratio:.0%}>{max_frozen_ratio:.0%})")

    reasons.extend(
        _check_frame_metrics(
            avg_frame,
            min_luma=min_luma,
            max_luma=max_luma,
            max_safezone_luma=max_safezone_luma,
            max_bright_ratio=max_bright_ratio,
            min_std=min_std,
            min_edge=min_edge,
        )
    )
    return {"ok": len(reasons) == 0, "reasons": reasons, "metrics": metrics}


def audit_bank(
    bank: str,
    entries: list[dict[str, Any]],
    args: argparse.Namespace,
    ffprobe_bin: str | None,
    ffmpeg_bin: str | None,
) -> dict[str, Any]:
    passed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    registered_paths: set[Path] = set()
    is_video = bank in VIDEO_BANKS

    for item in entries:
        rel_path = item.get("path", "")
        full_path = (PUBLIC_DIR / rel_path).resolve()
        registered_paths.add(full_path)

        if is_video:
            assert ffprobe_bin and ffmpeg_bin
            res = analyze_video(
                full_path,
                ffprobe_bin=ffprobe_bin,
                ffmpeg_bin=ffmpeg_bin,
                min_width=args.min_width,
                min_height=args.min_height,
                min_aspect=args.min_aspect,
                max_aspect=args.max_aspect,
                min_duration=args.min_duration,
                sample_frames=args.sample_frames,
                min_motion=args.min_motion,
                max_frozen_ratio=args.max_frozen_ratio,
                frozen_diff_threshold=args.frozen_diff_threshold,
                min_luma=args.video_min_luma,
                max_luma=args.max_luma,
                max_safezone_luma=args.max_safezone_luma,
                max_bright_ratio=args.max_bright_ratio,
                min_std=args.video_min_std,
                min_edge=args.video_min_edge,
            )
        elif bank == "icons_3d":
            res = analyze_icon(full_path)
        else:
            res = analyze_image(
                full_path,
                min_width=args.min_width,
                min_height=args.min_height,
                min_aspect=args.min_aspect,
                max_aspect=args.max_aspect,
                min_luma=args.min_luma,
                max_luma=args.max_luma,
                max_safezone_luma=args.max_safezone_luma,
                max_bright_ratio=args.max_bright_ratio,
                min_std=args.min_std,
                min_edge=args.min_edge,
            )

        record = {
            "id": item.get("id"),
            "bank": bank,
            "path": rel_path,
            "full_path": str(full_path),
            "topic": item.get("topic", ""),
            "source_episode": item.get("source_episode", ""),
            **res,
        }
        if res["ok"]:
            passed.append(record)
        else:
            rejected.append(record)

    bank_dir = STATIC_BANK_DIR / bank
    ext = "*.mp4" if is_video else "*.png"
    orphans: list[Path] = []
    if bank_dir.is_dir():
        for f in sorted(bank_dir.glob(ext)):
            if f.resolve() not in registered_paths:
                orphans.append(f.resolve())

    return {
        "bank": bank,
        "total": len(entries),
        "passed": passed,
        "rejected": rejected,
        "orphans": orphans,
    }


def _extract_reason_categories(reasons: list[str]) -> list[str]:
    cats: list[str] = []
    for r in reasons:
        cat = r.split("(", 1)[0].split(":", 1)[0].strip()
        if cat and cat not in cats:
            cats.append(cat)
    return cats


def _update_rejected_history(results_by_bank: dict[str, dict[str, Any]]) -> None:
    history: list[dict[str, Any]] = []
    if REJECTED_HISTORY_PATH.is_file():
        try:
            data = json.loads(REJECTED_HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                history = data["entries"]
        except Exception:
            history = []

    now = dt.datetime.now().isoformat(timespec="seconds")
    updated = 0
    for bank, res in results_by_bank.items():
        for rec in res["rejected"]:
            topic = str(rec.get("topic") or "").strip()
            src_ep = str(rec.get("source_episode") or "").strip()
            asset_id = str(rec.get("id") or "").strip()
            cats = _extract_reason_categories(rec.get("reasons") or [])

            match = None
            for existing in history:
                if existing.get("bank") != bank:
                    continue
                if topic and str(existing.get("topic") or "").strip().lower() == topic.lower():
                    match = existing
                    break
                if src_ep and str(existing.get("source_episode") or "").strip() == src_ep:
                    match = existing
                    break
                if not topic and not src_ep and existing.get("last_id") == asset_id:
                    match = existing
                    break

            if match is None:
                history.append(
                    {
                        "bank": bank,
                        "topic": topic,
                        "source_episode": src_ep,
                        "attempts": 1,
                        "last_id": asset_id,
                        "last_reasons": rec.get("reasons") or [],
                        "all_categories": cats,
                        "last_rejected_at": now,
                    }
                )
            else:
                match["attempts"] = int(match.get("attempts") or 0) + 1
                match["last_id"] = asset_id
                match["last_reasons"] = rec.get("reasons") or []
                prev_cats = list(match.get("all_categories") or [])
                for c in cats:
                    if c not in prev_cats:
                        prev_cats.append(c)
                match["all_categories"] = prev_cats
                match["last_rejected_at"] = now
            updated += 1

    if updated > 0:
        REJECTED_HISTORY_PATH.write_text(
            json.dumps({"updatedAt": now, "entries": history}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"[HISTORY] Recorded {updated} rejection(s) -> {REJECTED_HISTORY_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit static_bank (image_bank PNG + broll_bank/intro_bg MP4) and optionally prune rejected assets."
    )
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH, help="Path to static_bank/manifest.json")
    parser.add_argument(
        "--banks",
        default="image_bank,broll_bank,intro_bg,icons_3d",
        help="Comma-separated banks to audit (choices: image_bank,broll_bank,intro_bg,icons_3d; default: all)",
    )
    parser.add_argument("--min-width", type=int, default=720, help="Minimum width in pixels (default: 720)")
    parser.add_argument("--min-height", type=int, default=1280, help="Minimum height in pixels (default: 1280)")
    parser.add_argument("--min-aspect", type=float, default=0.48, help="Min width/height ratio (default: 0.48)")
    parser.add_argument("--max-aspect", type=float, default=0.65, help="Max width/height ratio (default: 0.65)")
    parser.add_argument("--min-luma", type=float, default=8.0, help="Min average brightness 0-255 (default: 8.0)")
    parser.add_argument("--max-luma", type=float, default=135.0, help="Max average brightness 0-255 (default: 135.0)")
    parser.add_argument("--max-safezone-luma", type=float, default=145.0, help="Max top/bottom safe-zone brightness (default: 145.0)")
    parser.add_argument("--max-bright-ratio", type=float, default=0.25, help="Max ratio of pixels with luma>=220 (default: 0.25)")
    parser.add_argument("--min-std", type=float, default=10.0, help="Min brightness std dev (default: 10.0)")
    parser.add_argument("--min-edge", type=float, default=2.5, help="Min edge energy score (default: 2.5)")
    parser.add_argument("--min-duration", type=float, default=2.0, help="Min MP4 duration in seconds (default: 2.0)")
    parser.add_argument("--sample-frames", type=int, default=6, help="Frames sampled per MP4 for motion/luma audit (default: 6)")
    parser.add_argument("--video-min-luma", type=float, default=0.5, help="Min average brightness 0-255 for dark-neon MP4s (default: 0.5)")
    parser.add_argument("--video-min-std", type=float, default=2.5, help="Min brightness std dev for dark-neon MP4s (default: 2.5)")
    parser.add_argument("--video-min-edge", type=float, default=0.35, help="Min edge energy score for dark-neon MP4s (default: 0.35)")
    parser.add_argument("--min-motion", type=float, default=0.05, help="Min mean frame-to-frame pixel diff for MP4 (default: 0.05)")
    parser.add_argument("--frozen-diff-threshold", type=float, default=0.05, help="Per-pair diff below which a segment is considered frozen (default: 0.05)")
    parser.add_argument("--max-frozen-ratio", type=float, default=0.8, help="Max ratio of frozen frame pairs in an MP4 (default: 0.8)")
    parser.add_argument("--prune", action="store_true", help="Quarantine rejected files and remove them from manifest.json")
    parser.add_argument("--delete", action="store_true", help="Permanently delete rejected files instead of quarantining (requires --prune)")
    parser.add_argument("--prune-orphans", action="store_true", help="Also quarantine unregistered PNG/MP4 files on disk (requires --prune)")
    parser.add_argument("--verbose", action="store_true", help="Print metrics for passed assets as well")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to save full JSON audit report")
    args = parser.parse_args()

    banks = [b.strip() for b in args.banks.split(",") if b.strip()]
    for b in banks:
        if b not in ALL_BANKS:
            print(f"[ERROR] Unknown bank '{b}'. Allowed: {', '.join(ALL_BANKS)}", file=sys.stderr)
            return 1

    manifest_path = args.manifest.resolve()
    if not manifest_path.is_file():
        print(f"[ERROR] Manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    need_video = any(b in VIDEO_BANKS for b in banks)
    ffprobe_bin = resolve_bin("ffprobe") if need_video else None
    ffmpeg_bin = resolve_bin("ffmpeg") if need_video else None

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    results_by_bank: dict[str, dict[str, Any]] = {}

    total_rejected = 0
    total_orphans = 0

    for bank in banks:
        entries = manifest.get(bank, [])
        res = audit_bank(bank, entries, args, ffprobe_bin, ffmpeg_bin)
        results_by_bank[bank] = res
        total_rejected += len(res["rejected"])
        total_orphans += len(res["orphans"])

        print(
            f"[AUDIT] {bank}: total={res['total']} passed={len(res['passed'])} "
            f"rejected={len(res['rejected'])} orphans={len(res['orphans'])}"
        )
        if args.verbose:
            for rec in res["passed"]:
                m = rec["metrics"]
                extra = f", dur={m['duration']}s, motion={m['motion_mean']}" if bank in VIDEO_BANKS else ""
                print(
                    f"  [PASS]   {rec['id']} ({m.get('size', '?')}, luma={m.get('mean_luma', '?')}, "
                    f"top={m.get('top_luma', '?')}, bot={m.get('bottom_luma', '?')}, edge={m.get('edge_mean', '?')}{extra})"
                )
        for rec in res["rejected"]:
            m = rec["metrics"]
            extra = (
                f", dur={m.get('duration', '?')}s, motion={m.get('motion_mean', '?')}, frozen={m.get('frozen_ratio', '?')}"
                if bank in VIDEO_BANKS
                else ""
            )
            print(
                f"  [REJECT] {rec['id']} ({m.get('size', '?')}, luma={m.get('mean_luma', '?')}, "
                f"top={m.get('top_luma', '?')}, bot={m.get('bottom_luma', '?')}, "
                f"bright={m.get('bright_ratio', '?')}, edge={m.get('edge_mean', '?')}{extra}) -> {', '.join(rec['reasons'])}"
            )
        for orph in res["orphans"]:
            print(f"  [ORPHAN] {bank}/{orph.name} (not registered in manifest.json)")

    if args.json_out:
        serializable = {
            bank: {
                "total": res["total"],
                "passed": len(res["passed"]),
                "rejected": res["rejected"],
                "orphans": [str(p) for p in res["orphans"]],
            }
            for bank, res in results_by_bank.items()
        }
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(serializable, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[REPORT] Saved JSON report -> {args.json_out}")

    should_prune = args.prune and (total_rejected > 0 or (args.prune_orphans and total_orphans > 0))
    if should_prune:
        backup_path = manifest_path.with_suffix(".json.bak")
        shutil.copy2(manifest_path, backup_path)

        pruned_total = 0
        for bank, res in results_by_bank.items():
            rej = res["rejected"]
            orphs = res["orphans"] if args.prune_orphans else []
            if not rej and not orphs:
                continue

            quarantine_dir = STATIC_BANK_DIR / f"_rejected_{bank}"
            if not args.delete:
                quarantine_dir.mkdir(parents=True, exist_ok=True)

            if rej:
                rej_ids = {rec["id"] for rec in rej}
                manifest[bank] = [x for x in manifest.get(bank, []) if x.get("id") not in rej_ids]
                pruned_total += len(rej)

                for rec in rej:
                    src = Path(rec["full_path"])
                    if not src.is_file():
                        continue
                    if args.delete:
                        src.unlink()
                        print(f"  [DELETED] {bank}/{src.name}")
                    else:
                        dst = quarantine_dir / src.name
                        shutil.move(str(src), str(dst))
                        print(f"  [QUARANTINED] {bank}/{src.name} -> {dst}")

            for orph in orphs:
                if args.delete:
                    orph.unlink()
                    print(f"  [DELETED ORPHAN] {bank}/{orph.name}")
                else:
                    dst = quarantine_dir / orph.name
                    shutil.move(str(orph), str(dst))
                    print(f"  [QUARANTINED ORPHAN] {bank}/{orph.name} -> {dst}")

        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _update_rejected_history(results_by_bank)
        print(f"[PRUNED] Removed {pruned_total} entries from {manifest_path} (backup: {backup_path})")
    elif args.prune:
        print("[PRUNE] Nothing to prune; all audited assets passed.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
