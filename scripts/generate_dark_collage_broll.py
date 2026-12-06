#!/usr/bin/env python3
"""Offline Dark-Editorial Collage B-Roll Generator (P2 on-demand asset factory).

Adapts the gbro-collage-broll two-keyframe stop-motion methodology to Tech Watchtower's
dark-charcoal (#1C1F26) vertical design system using the local official `gemini-omni-flash-api`
scripts (Gemini Omni 1.2 Flash) + FFmpeg normalization to 1080x1920 60fps silent H.264.

NEVER invoked during unattended daily 09:45 / 19:00 cron runs; run manually offline when
expanding `public/assets/static_bank/broll_bank/`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = VIDEO_ENGINE_DIR / "public"
BROLL_DIR = PUBLIC_DIR / "assets" / "static_bank" / "broll_bank"
MANIFEST_PATH = PUBLIC_DIR / "assets" / "static_bank" / "manifest.json"
OMNI_GEN_SCRIPT = (
    Path.home()
    / ".gemini"
    / "config"
    / "plugins"
    / "gemini-api"
    / "skills"
    / "gemini-omni-flash-api"
    / "scripts"
    / "video"
    / "generate_video.py"
)


def build_dark_collage_prompts(concept: str) -> dict[str, str]:
    """Build cohesive dark-charcoal (#1C1F26) halftone editorial collage prompts."""
    base_palette = (
        "Dark charcoal obsidian matte paper backdrop (#1C1F26) with ultra-subtle architectural dot grid, "
        "vertical 9:16 framing, safe clean margins at top 22% and bottom 20% for typography legibility, "
        "no text, no watermarks, no bright white or bright yellow full-bleed background."
    )
    return {
        "start_frame_prompt": (
            f"Minimalist empty dark-charcoal textured paper surface (#1C1F26) with faint hairline blueprint grid "
            f"and subtle dark halftone grain. {base_palette}"
        ),
        "end_frame_prompt": (
            f"Editorial stop-motion paper collage illustration representing '{concept}': "
            f"crisp black-and-white halftone cutout tech/hardware artifacts layered cleanly in the center stage, "
            f"accented with small electric-blue (#3B82F6) and warm amber (#FFD60A) cardstock geometric strips "
            f"and subtle paper drop shadows. {base_palette}"
        ),
        "motion_prompt": (
            f"Tactile editorial stop-motion paper collage animation assembling '{concept}' from the empty dark "
            f"surface to the final layered collage: cutout halftone pieces slide, snap, and settle cleanly into "
            f"place with rhythmic crisp motion every 0.8 seconds, continuous subtle parallax drift, "
            f"no camera shake, no text overlays, dark charcoal #1C1F26 background preserved throughout."
        ),
    }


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


def normalize_broll_mp4(raw_mp4: Path, out_mp4: Path, target_duration: float = 5.95) -> float:
    """Transcode to match static_bank/broll_bank standard: 1080x1920, 60fps, silent H.264."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_mp4),
        "-an",
        "-t",
        f"{target_duration:.2f}",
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
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return probe_duration_sec(out_mp4)


def register_broll_manifest(clip_id: str, out_mp4: Path, tags: list[str], duration_sec: float) -> None:
    rel_path = out_mp4.resolve().relative_to(PUBLIC_DIR.resolve()).as_posix()
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    broll_list = data.setdefault("broll_bank", [])
    broll_list = [item for item in broll_list if item.get("id") != clip_id]
    broll_list.append(
        {
            "id": clip_id,
            "path": rel_path,
            "tags": tags,
            "durationSec": duration_sec,
        }
    )
    data["broll_bank"] = broll_list
    MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Offline dark-editorial collage B-roll generator using Gemini Omni 1.2 Flash"
    )
    parser.add_argument("--id", required=True, help="Clip ID (e.g. collage_ai_chip_cutout)")
    parser.add_argument("--concept", required=True, help="Visual metaphor concept in English or Chinese")
    parser.add_argument("--tags", required=True, help="Comma-separated tags for manifest.json")
    parser.add_argument("--first-frame", type=Path, default=None, help="Pre-generated empty dark backdrop PNG")
    parser.add_argument("--last-frame", type=Path, default=None, help="Pre-generated final collage PNG")
    parser.add_argument("--duration", type=int, default=6, help="Generation duration in seconds (3..10, default 6)")
    parser.add_argument("--register", action="store_true", help="Register output clip into static_bank/manifest.json")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts & pipeline plan without calling API")
    args = parser.parse_args()

    prompts = build_dark_collage_prompts(args.concept)
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    out_mp4 = BROLL_DIR / f"{args.id}.mp4"

    if args.dry_run:
        print(
            json.dumps(
                {
                    "mode": "dry_run",
                    "clipId": args.id,
                    "outputPath": str(out_mp4),
                    "tags": tags,
                    "omniScriptExists": OMNI_GEN_SCRIPT.is_file(),
                    "prompts": prompts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not OMNI_GEN_SCRIPT.is_file():
        print(f"[ERROR] Missing official gemini-omni-flash-api script: {OMNI_GEN_SCRIPT}", file=sys.stderr)
        return 1
    if not os.environ.get("GEMINI_API_KEY"):
        print("[ERROR] GEMINI_API_KEY environment variable is required.", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="dark_collage_") as tmp_dir:
        raw_mp4 = Path(tmp_dir) / f"{args.id}_raw.mp4"
        cmd = [
            sys.executable,
            str(OMNI_GEN_SCRIPT),
            prompts["motion_prompt"],
            "--aspect-ratio",
            "9:16",
            "--resolution",
            "1080p",
            "--duration",
            str(max(3, min(10, args.duration))),
            "--strip-audio",
            "--output",
            str(raw_mp4),
        ]
        if args.first_frame:
            cmd.extend(["--first-frame", str(args.first_frame.resolve())])
        if args.last_frame:
            cmd.extend(["--last-frame", str(args.last_frame.resolve())])

        print(f"[INFO] Generating dark collage B-roll via Gemini Omni 1.2 Flash: {args.id}")
        subprocess.run(cmd, check=True)
        duration_sec = normalize_broll_mp4(raw_mp4, out_mp4)
        print(f"[OK] Normalized B-roll saved: {out_mp4} (1080x1920 60fps, durationSec={duration_sec})")

        if args.register:
            register_broll_manifest(args.id, out_mp4, tags, duration_sec)
            print(f"[OK] Registered {args.id} in {MANIFEST_PATH}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
