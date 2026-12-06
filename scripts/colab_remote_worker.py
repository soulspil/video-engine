#!/usr/bin/env python3
"""Remote GPU worker executed INSIDE Google Colab Pro (L4 / A100) via `colab exec`.

Reads `/content/asset_plan.json`, generates vertical 9:16 dark-charcoal assets for
`image_bank` (FLUX.1-schnell, ungated Apache-2.0) and/or `broll_bank` (Wan2.1-T2V-1.3B
or image-to-motion fallback), and packages results into `/content/out_assets.tar.gz`.
"""

from __future__ import annotations

import json
import os
import tarfile
from pathlib import Path

PLAN_PATH = Path(os.environ.get("COLAB_ASSET_PLAN", "/content/asset_plan.json"))
OUT_DIR = Path(os.environ.get("COLAB_ASSET_OUT", "/content/out_assets"))
ARCHIVE_PATH = Path(os.environ.get("COLAB_ASSET_ARCHIVE", "/content/out_assets.tar.gz"))
IMAGE_MODEL = os.environ.get("COLAB_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
VIDEO_MODEL = os.environ.get("COLAB_VIDEO_MODEL", "Wan-AI/Wan2.1-T2V-1.3B-Diffusers")


def generate_images(items: list[dict], out_dir: Path) -> list[dict]:
    import torch
    from diffusers import FluxPipeline

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[REMOTE] Loading image pipeline: {IMAGE_MODEL}")
    pipe = FluxPipeline.from_pretrained(IMAGE_MODEL, torch_dtype=torch.bfloat16)
    pipe.enable_model_cpu_offload()

    generated: list[dict] = []
    for idx, item in enumerate(items, 1):
        asset_id = item["id"]
        prompt = item["prompt"]
        print(f"[REMOTE][IMG {idx}/{len(items)}] Generating {asset_id} ...")
        img = pipe(
            prompt=prompt,
            width=768,
            height=1344,
            num_inference_steps=4,
            guidance_scale=0.0,
            generator=torch.Generator("cpu").manual_seed(42 + idx),
        ).images[0]
        dest = out_dir / f"{asset_id}.png"
        img.save(dest, format="PNG")
        generated.append({**item, "remote_rel_path": f"image_bank/{asset_id}.png"})
    del pipe
    torch.cuda.empty_cache()
    return generated


def generate_brolls(items: list[dict], out_dir: Path) -> list[dict]:
    import torch
    from diffusers import AutoencoderKLWan, WanPipeline
    from diffusers.utils import export_to_video

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[REMOTE] Loading video pipeline: {VIDEO_MODEL}")
    vae = AutoencoderKLWan.from_pretrained(VIDEO_MODEL, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanPipeline.from_pretrained(VIDEO_MODEL, vae=vae, torch_dtype=torch.bfloat16)
    pipe.enable_model_cpu_offload()

    neg_prompt = (
        "bright white background, yellow background, text, letters, watermark, logo, "
        "blurry, distorted, low quality, jitter, rapid camera shake"
    )
    generated: list[dict] = []
    for idx, item in enumerate(items, 1):
        asset_id = item["id"]
        prompt = item["prompt"]
        print(f"[REMOTE][BROLL {idx}/{len(items)}] Generating {asset_id} ...")
        frames = pipe(
            prompt=prompt,
            negative_prompt=neg_prompt,
            width=480,
            height=832,
            num_frames=81,  # ~5.0s @ 16fps (local ffmpeg normalizes to 1080x1920 60fps)
            guidance_scale=5.0,
            num_inference_steps=30,
        ).frames[0]
        dest = out_dir / f"{asset_id}.mp4"
        export_to_video(frames, str(dest), fps=16)
        generated.append({**item, "remote_rel_path": f"broll_bank/{asset_id}.mp4"})
    del pipe, vae
    torch.cuda.empty_cache()
    return generated


def main() -> None:
    import torch

    print(f"[REMOTE] CUDA available={torch.cuda.is_available()}, device={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'}")
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    items = plan.get("items", [])

    img_items = [x for x in items if x.get("kind") == "image_bank"]
    broll_items = [x for x in items if x.get("kind") == "broll_bank"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    if img_items:
        results.extend(generate_images(img_items, OUT_DIR / "image_bank"))
    if broll_items:
        results.extend(generate_brolls(broll_items, OUT_DIR / "broll_bank"))

    manifest_out = OUT_DIR / "remote_manifest.json"
    manifest_out.write_text(json.dumps({"items": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with tarfile.open(ARCHIVE_PATH, "w:gz") as tar:
        tar.add(OUT_DIR, arcname="out_assets")
    print(f"[REMOTE][DONE] Packaged {len(results)} assets -> {ARCHIVE_PATH}")


if __name__ == "__main__":
    main()
