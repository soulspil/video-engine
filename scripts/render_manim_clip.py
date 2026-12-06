#!/usr/bin/env python3
"""Offline Manim pre-render helper for heavy math/physics/optics special episodes (P2 on-demand).

Renders a Manim scene into a #1C1F26 dark-charcoal 30fps silent MP4 sized for Zone 2 (992x1018)
or full vertical (1080x1920), then runs FFmpeg `freezedetect=n=-55dB:d=2.0` pre-flight check so
the clip drops cleanly into Remotion `<OffthreadVideo>` without violating qc_check.sh.

Keep Manim isolated in `video-engine/.venv-manim` (never install into .venv or .venv-mlx).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
ISOLATED_MANIM = VIDEO_ENGINE_DIR / ".venv-manim" / "bin" / "manim"


def resolve_manim_bin() -> Path | None:
    if ISOLATED_MANIM.is_file():
        return ISOLATED_MANIM
    which = shutil.which("manim")
    return Path(which) if which else None


def check_freeze_2s(mp4_path: Path) -> str:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(mp4_path),
            "-vf",
            "freezedetect=n=-55dB:d=2.0",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    hits = [line for line in proc.stderr.splitlines() if "freeze_" in line]
    return "\n".join(hits)


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-render a dark-mode Manim clip for Remotion")
    parser.add_argument("scene_file", type=Path, help="Path to Manim Python scene file")
    parser.add_argument("scene_class", help="Manim Scene subclass name")
    parser.add_argument("--out", type=Path, required=True, help="Output MP4 path (under public/ or episode assets)")
    parser.add_argument(
        "--layout",
        choices=("zone2", "full"),
        default="zone2",
        help="zone2 = 992x1018 (default), full = 1080x1920",
    )
    parser.add_argument("--fps", type=int, default=30, help="Frame rate (default 30)")
    args = parser.parse_args()

    manim_bin = resolve_manim_bin()
    if manim_bin is None:
        print(
            "[INFO] Manim is not installed yet (P2 on-demand). To install in an isolated venv:\n"
            "  brew install cairo pango pkg-config\n"
            f"  python3 -m venv {VIDEO_ENGINE_DIR / '.venv-manim'}\n"
            f"  {VIDEO_ENGINE_DIR / '.venv-manim/bin/pip'} install manim",
            file=sys.stderr,
        )
        return 2

    res = "992,1018" if args.layout == "zone2" else "1080,1920"
    out_path = args.out.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(manim_bin),
        "render",
        "-r",
        res,
        "--fps",
        str(args.fps),
        "--background_color",
        "#1C1F26",
        "-o",
        str(out_path),
        str(args.scene_file.resolve()),
        args.scene_class,
    ]
    print(f"[INFO] Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)

    freeze_report = check_freeze_2s(out_path)
    if freeze_report:
        print(f"[WARN] Static freeze >= 2.0s detected in {out_path}:\n{freeze_report}", file=sys.stderr)
        return 1

    print(f"[OK] Manim clip verified (<2.0s anti-static clean): {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
