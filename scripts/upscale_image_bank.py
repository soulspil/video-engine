#!/usr/bin/env python3
"""Offline 2x super-resolution utility for static_bank/image_bank and low-res evidence images.

Uses the local Apple Silicon Metal-accelerated `realesrgan-ncnn-vulkan` binary under
`video-engine/bin/realesrgan/` without touching .venv / .venv-mlx Python ML dependencies.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BIN = VIDEO_ENGINE_DIR / "bin" / "realesrgan" / "realesrgan-ncnn-vulkan"
DEFAULT_MODELS = VIDEO_ENGINE_DIR / "bin" / "realesrgan" / "models"
DEFAULT_IMAGE_BANK = VIDEO_ENGINE_DIR / "public" / "assets" / "static_bank" / "image_bank"


def upscale_single(
    src: Path,
    bin_path: Path,
    models_dir: Path,
    min_width: int = 1080,
    model_name: str = "realesr-animevideov3",
    scale: int = 2,
    optimize_png: bool = True,
) -> tuple[str, tuple[int, int], tuple[int, int]]:
    with Image.open(src) as im:
        orig_size = im.size
    if orig_size[0] >= min_width:
        return ("skipped", orig_size, orig_size)

    with tempfile.TemporaryDirectory(prefix="esrgan_") as tmp_dir:
        tmp_out = Path(tmp_dir) / src.name
        cmd = [
            str(bin_path),
            "-i",
            str(src),
            "-o",
            str(tmp_out),
            "-n",
            model_name,
            "-s",
            str(scale),
            "-m",
            str(models_dir),
            "-f",
            "png",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 or not tmp_out.is_file():
            raise RuntimeError(
                f"realesrgan failed for {src.name} (code={proc.returncode}): {proc.stderr.strip()}"
            )

        with Image.open(tmp_out) as up_im:
            new_size = up_im.size
            if optimize_png:
                tmp_opt = Path(tmp_dir) / f"opt_{src.name}"
                up_im.save(tmp_opt, format="PNG", optimize=True, compress_level=6)
                os.replace(tmp_opt, src)
            else:
                os.replace(tmp_out, src)
        return ("upscaled", orig_size, new_size)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline 2x Real-ESRGAN upscaler for image_bank or single images")
    parser.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=DEFAULT_IMAGE_BANK,
        help="Target directory (default: public/assets/static_bank/image_bank) or single image file",
    )
    parser.add_argument("--bin", type=Path, default=DEFAULT_BIN, help="Path to realesrgan-ncnn-vulkan")
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS, help="Path to models directory")
    parser.add_argument("--min-width", type=int, default=1080, help="Skip images already >= this width")
    parser.add_argument("--model", default="realesr-animevideov3", help="Model name (default: realesr-animevideov3)")
    parser.add_argument("--scale", type=int, default=2, help="Scale factor (default: 2)")
    parser.add_argument("--no-optimize", action="store_true", help="Skip Pillow PNG optimize pass")
    args = parser.parse_args()

    if not args.bin.is_file():
        print(f"[ERROR] Missing binary: {args.bin}", file=sys.stderr)
        return 1
    if not args.models.is_dir():
        print(f"[ERROR] Missing models dir: {args.models}", file=sys.stderr)
        return 1

    target = args.target.resolve()
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() == ".png")
    else:
        print(f"[ERROR] Target not found: {target}", file=sys.stderr)
        return 1

    upscaled = 0
    skipped = 0
    for idx, img_path in enumerate(files, 1):
        status, old_sz, new_sz = upscale_single(
            img_path,
            bin_path=args.bin,
            models_dir=args.models,
            min_width=args.min_width,
            model_name=args.model,
            scale=args.scale,
            optimize_png=not args.no_optimize,
        )
        if status == "upscaled":
            upscaled += 1
            print(f"[{idx:02d}/{len(files):02d}] UPSCALED {img_path.name}: {old_sz} -> {new_sz}")
        else:
            skipped += 1
            print(f"[{idx:02d}/{len(files):02d}] SKIPPED  {img_path.name}: already {old_sz}")

    print(f"[DONE] total={len(files)} upscaled={upscaled} skipped={skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
