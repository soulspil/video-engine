#!/usr/bin/env python3
"""Remote GPU worker executed INSIDE Google Colab Pro (L4 / A100) via `colab exec`.

Reads `/content/asset_plan.json`, generates:
  - `image_bank`: 768x1344 vertical 9:16 dark obsidian studio PNGs (FLUX.1-schnell)
  - `article_covers`: 1280x720 horizontal 16:9 natural daylight PNGs (FLUX.1-schnell)
  - `broll_bank`: 480x832 vertical 9:16 motion MP4s (Wan2.1-T2V-1.3B-Diffusers)

Includes:
  - Optional HuggingFace cache persistence via Google Drive (`COLAB_DRIVE_CACHE`)
  - Lightweight remote QC (luminance, contrast, safe zones, sharpness, motion) +
    optional EasyOCR garbled-text gate with automatic re-roll on fresh seed
  - Packages outputs + `remote_manifest.json` into `/content/out_assets.tar.gz`
"""

from __future__ import annotations

import json
import os
import secrets
import tarfile
from pathlib import Path
from typing import Any

PLAN_PATH = Path(os.environ.get("COLAB_ASSET_PLAN", "/content/asset_plan.json"))
OUT_DIR = Path(os.environ.get("COLAB_ASSET_OUT", "/content/out_assets"))
ARCHIVE_PATH = Path(os.environ.get("COLAB_ASSET_ARCHIVE", "/content/out_assets.tar.gz"))
IMAGE_MODEL = os.environ.get("COLAB_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
VIDEO_MODEL = os.environ.get("COLAB_VIDEO_MODEL", "Wan-AI/Wan2.1-T2V-1.3B-Diffusers")
I2V_MODEL = os.environ.get("COLAB_I2V_MODEL", "Lightricks/LTX-Video")
ENABLE_REMOTE_QC = os.environ.get("COLAB_REMOTE_QC", "1") != "0"
ENABLE_REMOTE_OCR = os.environ.get("COLAB_REMOTE_OCR", "1") != "0"
REMOTE_RETRIES = max(0, int(os.environ.get("COLAB_REMOTE_RETRIES", "1")))


def configure_hf_cache(cache_dir: str | None) -> str | None:
    """Point HuggingFace cache env vars at a mounted Google Drive directory when present."""
    if not cache_dir:
        return None
    target = Path(cache_dir)
    if not target.parent.exists():
        print(f"[REMOTE][WARN] Drive cache parent not mounted ({target.parent}); using ephemeral VM cache.")
        return None
    target.mkdir(parents=True, exist_ok=True)
    hub_dir = target / "hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(target)
    os.environ["HUGGINGFACE_HUB_CACHE"] = str(hub_dir)
    print(f"[REMOTE] Using persistent HuggingFace cache -> {target}")
    return str(target)


def compute_image_metrics(img: Any) -> dict[str, float]:
    """Compute lightweight PIL luminance/contrast/edge metrics without requiring OpenCV or GPU."""
    from PIL import Image, ImageFilter, ImageStat

    rgb = img.convert("RGB")
    w, h = rgb.size
    sample_size = (270, 480) if h >= w else (480, 270)
    gray = rgb.resize(sample_size, Image.Resampling.BILINEAR).convert("L")
    stat = ImageStat.Stat(gray)
    hist = gray.histogram()
    total_px = sum(hist) or 1
    sw, sh = gray.size
    return {
        "mean_luma": round(stat.mean[0], 1),
        "std_luma": round(stat.stddev[0], 1),
        "bright_ratio": round(sum(hist[220:]) / total_px, 3),
        "top_luma": round(ImageStat.Stat(gray.crop((0, 0, sw, int(sh * 0.22)))).mean[0], 1),
        "bottom_luma": round(ImageStat.Stat(gray.crop((0, int(sh * 0.80), sw, sh))).mean[0], 1),
        "edge_mean": round(ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).mean[0], 1),
    }


def detect_text_hits_from_ocr(ocr_results: list[Any], min_conf: float = 0.45, min_chars: int = 3) -> list[str]:
    """Filter EasyOCR outputs into suspicious pseudo-text / watermark hits."""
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


def evaluate_image_qc(
    img: Any,
    kind: str,
    ocr_hits: list[str] | None = None,
) -> tuple[bool, list[str], dict[str, float]]:
    """Run fast visual + OCR gate on a generated image."""
    m = compute_image_metrics(img)
    reasons: list[str] = []
    if ocr_hits:
        reasons.append("garbled_text")

    if kind == "article_covers":
        if m["mean_luma"] < 28:
            reasons.append("too_dark")
        if m["mean_luma"] > 235:
            reasons.append("overexposed_or_white_bg")
        if m["std_luma"] < 14:
            reasons.append("low_contrast_or_blank")
        if m["edge_mean"] < 5.0:
            reasons.append("too_blurry_or_empty")
    else:
        if m["mean_luma"] > 95:
            reasons.append("too_bright")
        if m["mean_luma"] < 10:
            reasons.append("too_dark")
        if m["bright_ratio"] > 0.16:
            reasons.append("overexposed_or_white_bg")
        if m["top_luma"] > 85:
            reasons.append("bright_top_safezone")
        if m["bottom_luma"] > 85:
            reasons.append("bright_bottom_safezone")
        if m["std_luma"] < 12:
            reasons.append("low_contrast_or_blank")
        if m["edge_mean"] < 4.5:
            reasons.append("too_blurry_or_empty")

    return len(reasons) == 0, reasons, m


def evaluate_video_qc(
    frames: list[Any],
    ocr_hits: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Sample start/mid/end frames of a generated B-roll clip for darkness, blur, text, and motion."""
    from PIL import ImageChops, ImageStat

    if not frames:
        return False, ["empty_video"]
    indices = sorted({0, len(frames) // 2, len(frames) - 1})
    reasons: list[str] = []
    if ocr_hits:
        reasons.append("garbled_text")

    samples = []
    for idx in indices:
        fr = frames[idx]
        if hasattr(fr, "convert"):
            pil_fr = fr
        else:
            import numpy as np
            from PIL import Image

            arr = fr
            if getattr(arr, "dtype", None) is not None and arr.dtype != np.uint8:
                arr = np.clip(arr * 255.0 if arr.max() <= 1.0 else arr, 0, 255).astype(np.uint8)
            pil_fr = Image.fromarray(arr)
        samples.append(pil_fr.convert("RGB"))
        ok, img_reasons, _ = evaluate_image_qc(pil_fr, "broll_bank")
        if not ok:
            for r in img_reasons:
                if r not in reasons:
                    reasons.append(r)

    if len(samples) >= 2:
        g0 = samples[0].resize((135, 240)).convert("L")
        g1 = samples[-1].resize((135, 240)).convert("L")
        diff_mean = ImageStat.Stat(ImageChops.difference(g0, g1)).mean[0]
        if diff_mean < 1.2:
            reasons.append("static_or_low_motion")

    return len(reasons) == 0, reasons


def load_ocr_reader() -> Any | None:
    if not (ENABLE_REMOTE_QC and ENABLE_REMOTE_OCR):
        return None
    try:
        import easyocr
        import torch

        use_gpu = torch.cuda.is_available()
        print(f"[REMOTE][OCR] Initializing EasyOCR (gpu={use_gpu}) ...")
        return easyocr.Reader(["en", "ch_sim"], gpu=use_gpu, verbose=False)
    except Exception as exc:
        print(f"[REMOTE][OCR][WARN] Skipping OCR gate ({exc})")
        return None


def scan_image_ocr(reader: Any | None, img: Any) -> list[str]:
    if reader is None:
        return []
    try:
        import numpy as np

        arr = np.array(img.convert("RGB"))
        results = reader.readtext(arr)
        return detect_text_hits_from_ocr(results)
    except Exception as exc:
        print(f"[REMOTE][OCR][WARN] OCR read failed: {exc}")
        return []


def _to_pil_frame(frame: Any) -> Any:
    if hasattr(frame, "convert"):
        return frame
    import numpy as np
    from PIL import Image

    arr = frame
    if getattr(arr, "dtype", None) is not None and arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0 if arr.max() <= 1.0 else arr, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def select_torch_dtype() -> Any:
    """Use bfloat16 on Ampere+ (L4/A100/G4) and float16 on older GPUs (T4) to avoid slow/broken emulation."""
    import torch

    if torch.cuda.is_available() and hasattr(torch.cuda, "is_bf16_supported") and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


def generate_images(items: list[dict], out_root: Path, ocr_reader: Any | None) -> list[dict]:
    import torch
    from diffusers import FluxPipeline

    dtype = select_torch_dtype()
    print(f"[REMOTE] Loading image pipeline: {IMAGE_MODEL} (dtype={dtype})")
    pipe = FluxPipeline.from_pretrained(IMAGE_MODEL, torch_dtype=dtype)
    pipe.enable_model_cpu_offload()

    max_attempts = 1 + REMOTE_RETRIES
    generated: list[dict] = []
    for idx, item in enumerate(items, 1):
        kind = str(item.get("kind") or "image_bank")
        asset_id = item["id"]
        prompt = item["prompt"]
        width, height = (1280, 720) if kind == "article_covers" else (768, 1344)
        subdir = out_root / kind
        subdir.mkdir(parents=True, exist_ok=True)
        dest = subdir / f"{asset_id}.png"

        best_img = None
        best_reasons: list[str] = []
        best_ocr_hits: list[str] = []
        best_seed = 0
        passed = False
        attempts_used = 0

        for attempt_idx in range(1, max_attempts + 1):
            attempts_used = attempt_idx
            seed = int(item["seed"]) if (attempt_idx == 1 and item.get("seed")) else secrets.randbits(32)
            print(
                f"[REMOTE][{kind} {idx}/{len(items)}] {asset_id} "
                f"({width}x{height}, attempt={attempt_idx}/{max_attempts}, seed={seed}) ..."
            )
            img = pipe(
                prompt=prompt,
                width=width,
                height=height,
                num_inference_steps=4,
                guidance_scale=0.0,
                generator=torch.Generator("cpu").manual_seed(seed),
            ).images[0]

            if not ENABLE_REMOTE_QC:
                best_img = img
                best_seed = seed
                passed = True
                break

            ocr_hits = scan_image_ocr(ocr_reader, img)
            ok, reasons, metrics = evaluate_image_qc(img, kind, ocr_hits=ocr_hits)
            if best_img is None or (ok and not passed) or (len(reasons) < len(best_reasons)):
                best_img = img
                best_reasons = reasons
                best_ocr_hits = ocr_hits
                best_seed = seed
            if ok:
                passed = True
                print(f"[REMOTE][QC PASS] {asset_id} metrics={metrics}")
                break
            print(
                f"[REMOTE][QC RETRY] {asset_id} attempt={attempt_idx}/{max_attempts} "
                f"reasons={reasons} ocr={ocr_hits[:3]} metrics={metrics}"
            )
            prompt = (
                f"{item['prompt']} Clean unlabelled matte surfaces, zero text, zero letters, "
                "zero digits, zero signage."
                if "garbled_text" in reasons
                else item["prompt"]
            )

        assert best_img is not None
        best_img.save(dest, format="PNG")
        generated.append(
            {
                **item,
                "remote_rel_path": f"{kind}/{asset_id}.png",
                "seed_used": best_seed,
                "qc_status": "PASS" if passed else "WARN",
                "qc_attempts": attempts_used,
                "qc_reasons": best_reasons,
                "ocr_hits": best_ocr_hits[:5],
            }
        )
    del pipe
    torch.cuda.empty_cache()
    return generated


def generate_brolls(items: list[dict], out_dir: Path, ocr_reader: Any | None) -> list[dict]:
    import torch
    from diffusers import AutoencoderKLWan, WanPipeline
    from diffusers.utils import export_to_video

    out_dir.mkdir(parents=True, exist_ok=True)
    dtype = select_torch_dtype()
    print(f"[REMOTE] Loading video pipeline: {VIDEO_MODEL} (dtype={dtype})")
    vae = AutoencoderKLWan.from_pretrained(VIDEO_MODEL, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanPipeline.from_pretrained(VIDEO_MODEL, vae=vae, torch_dtype=dtype)
    pipe.enable_model_cpu_offload()

    base_neg_prompt = (
        "bright white background, yellow background, text, letters, watermark, logo, "
        "blurry, distorted, low quality, jitter, rapid camera shake, pitch black void, static frozen frame"
    )
    max_attempts = 1 + REMOTE_RETRIES
    generated: list[dict] = []
    for idx, item in enumerate(items, 1):
        asset_id = item["id"]
        prompt = item["prompt"]
        extra_neg = str(item.get("negative_prompt_extra") or "").strip()
        neg_prompt = f"{base_neg_prompt}, {extra_neg}" if extra_neg else base_neg_prompt
        base_guidance = 6.0 if int(item.get("retry_attempt") or 1) >= 2 else 5.0

        best_frames = None
        best_reasons: list[str] = []
        best_ocr_hits: list[str] = []
        best_seed = 0
        passed = False
        attempts_used = 0

        for attempt_idx in range(1, max_attempts + 1):
            attempts_used = attempt_idx
            seed = int(item["seed"]) if (attempt_idx == 1 and item.get("seed")) else secrets.randbits(32)
            guidance = base_guidance + (0.5 if attempt_idx >= 2 else 0.0)
            print(
                f"[REMOTE][BROLL {idx}/{len(items)}] {asset_id} "
                f"(attempt={attempt_idx}/{max_attempts}, seed={seed}, guidance={guidance}) ..."
            )
            frames = pipe(
                prompt=prompt,
                negative_prompt=neg_prompt,
                width=480,
                height=832,
                num_frames=81,  # ~5.0s @ 16fps (local ffmpeg normalizes to 1080x1920 60fps)
                guidance_scale=guidance,
                num_inference_steps=30,
                generator=torch.Generator("cpu").manual_seed(seed),
            ).frames[0]

            if not ENABLE_REMOTE_QC:
                best_frames = frames
                best_seed = seed
                passed = True
                break

            mid_pil = _to_pil_frame(frames[len(frames) // 2])
            ocr_hits = scan_image_ocr(ocr_reader, mid_pil)
            ok, reasons = evaluate_video_qc(frames, ocr_hits=ocr_hits)
            if best_frames is None or (ok and not passed) or (len(reasons) < len(best_reasons)):
                best_frames = frames
                best_reasons = reasons
                best_ocr_hits = ocr_hits
                best_seed = seed
            if ok:
                passed = True
                print(f"[REMOTE][QC PASS] {asset_id}")
                break
            print(
                f"[REMOTE][QC RETRY] {asset_id} attempt={attempt_idx}/{max_attempts} "
                f"reasons={reasons} ocr={ocr_hits[:3]}"
            )

        assert best_frames is not None
        dest = out_dir / f"{asset_id}.mp4"
        export_to_video(best_frames, str(dest), fps=16)
        generated.append(
            {
                **item,
                "remote_rel_path": f"broll_bank/{asset_id}.mp4",
                "seed_used": best_seed,
                "qc_status": "PASS" if passed else "WARN",
                "qc_attempts": attempts_used,
                "qc_reasons": best_reasons,
                "ocr_hits": best_ocr_hits[:5],
            }
        )
    del pipe, vae
    torch.cuda.empty_cache()
    return generated


def select_i2v_pipeline_family(model_id: str) -> str:
    """Return 'wan' or 'ltx' based on the configured HuggingFace I2V model ID."""
    low = model_id.lower()
    if "wan" in low:
        return "wan"
    return "ltx"


def generate_brolls_i2v(items: list[dict], out_dir: Path, ocr_reader: Any | None) -> list[dict]:
    import torch
    from PIL import Image, ImageOps
    from diffusers.utils import export_to_video

    out_dir.mkdir(parents=True, exist_ok=True)
    dtype = select_torch_dtype()
    family = select_i2v_pipeline_family(I2V_MODEL)
    print(f"[REMOTE] Loading I2V pipeline ({family}): {I2V_MODEL} (dtype={dtype})")
    if family == "wan":
        from diffusers import AutoencoderKLWan, WanImageToVideoPipeline

        vae = AutoencoderKLWan.from_pretrained(I2V_MODEL, subfolder="vae", torch_dtype=torch.float32)
        pipe = WanImageToVideoPipeline.from_pretrained(I2V_MODEL, vae=vae, torch_dtype=dtype)
    else:
        from diffusers import LTXImageToVideoPipeline

        vae = None
        pipe = LTXImageToVideoPipeline.from_pretrained(I2V_MODEL, torch_dtype=dtype)
    pipe.enable_model_cpu_offload()

    base_neg_prompt = (
        "bright white background, text, letters, watermark, logo, blurry, distorted, "
        "morphing artifacts, jitter, rapid camera shake, static frozen frame"
    )
    max_attempts = 1 + REMOTE_RETRIES
    generated: list[dict] = []
    for idx, item in enumerate(items, 1):
        asset_id = item["id"]
        src_path = Path(str(item.get("remote_source_image") or ""))
        if not src_path.is_file():
            print(f"[REMOTE][I2V][WARN] Missing uploaded source image for {asset_id}: {src_path}")
            continue

        target_size = (480, 832) if family == "wan" else (512, 896)
        init_img = ImageOps.fit(Image.open(src_path).convert("RGB"), target_size, Image.Resampling.LANCZOS)
        prompt = item["prompt"]
        extra_neg = str(item.get("negative_prompt_extra") or "").strip()
        neg_prompt = f"{base_neg_prompt}, {extra_neg}" if extra_neg else base_neg_prompt

        best_frames = None
        best_reasons: list[str] = []
        best_ocr_hits: list[str] = []
        best_seed = 0
        passed = False
        attempts_used = 0

        for attempt_idx in range(1, max_attempts + 1):
            attempts_used = attempt_idx
            seed = int(item["seed"]) if (attempt_idx == 1 and item.get("seed")) else secrets.randbits(32)
            print(
                f"[REMOTE][I2V {idx}/{len(items)}] {asset_id} "
                f"(family={family}, src={src_path.name}, attempt={attempt_idx}/{max_attempts}, seed={seed}) ..."
            )
            gen = torch.Generator("cpu").manual_seed(seed)
            if family == "wan":
                frames = pipe(
                    image=init_img,
                    prompt=prompt,
                    negative_prompt=neg_prompt,
                    width=480,
                    height=832,
                    num_frames=81,
                    guidance_scale=5.0,
                    num_inference_steps=30,
                    generator=gen,
                ).frames[0]
                out_fps = 16
            else:
                frames = pipe(
                    image=init_img,
                    prompt=prompt,
                    negative_prompt=neg_prompt,
                    width=512,
                    height=896,
                    num_frames=97,
                    num_inference_steps=40,
                    guidance_scale=3.0,
                    generator=gen,
                ).frames[0]
                out_fps = 24

            if not ENABLE_REMOTE_QC:
                best_frames = frames
                best_seed = seed
                passed = True
                break

            mid_pil = _to_pil_frame(frames[len(frames) // 2])
            ocr_hits = scan_image_ocr(ocr_reader, mid_pil)
            ok, reasons = evaluate_video_qc(frames, ocr_hits=ocr_hits)
            if best_frames is None or (ok and not passed) or (len(reasons) < len(best_reasons)):
                best_frames = frames
                best_reasons = reasons
                best_ocr_hits = ocr_hits
                best_seed = seed
            if ok:
                passed = True
                print(f"[REMOTE][QC PASS] {asset_id}")
                break
            print(
                f"[REMOTE][QC RETRY] {asset_id} attempt={attempt_idx}/{max_attempts} "
                f"reasons={reasons} ocr={ocr_hits[:3]}"
            )

        assert best_frames is not None
        dest = out_dir / f"{asset_id}.mp4"
        export_to_video(best_frames, str(dest), fps=out_fps)
        generated.append(
            {
                **item,
                "mode": "i2v",
                "remote_rel_path": f"broll_bank/{asset_id}.mp4",
                "seed_used": best_seed,
                "qc_status": "PASS" if passed else "WARN",
                "qc_attempts": attempts_used,
                "qc_reasons": best_reasons,
                "ocr_hits": best_ocr_hits[:5],
            }
        )
    del pipe
    if vae is not None:
        del vae
    torch.cuda.empty_cache()
    return generated


def main() -> None:
    import torch

    configure_hf_cache(os.environ.get("COLAB_DRIVE_CACHE"))
    print(
        f"[REMOTE] CUDA available={torch.cuda.is_available()}, "
        f"device={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'}, "
        f"qc={ENABLE_REMOTE_QC}, ocr={ENABLE_REMOTE_OCR}, retries={REMOTE_RETRIES}"
    )
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    items = plan.get("items", [])

    img_items = [x for x in items if x.get("kind") in ("image_bank", "article_covers")]
    broll_items = [x for x in items if x.get("kind") == "broll_bank"]
    i2v_items = [x for x in broll_items if x.get("mode") == "i2v" and x.get("remote_source_image")]
    t2v_items = [x for x in broll_items if x not in i2v_items]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ocr_reader = load_ocr_reader() if (img_items or broll_items) else None
    results: list[dict] = []
    if img_items:
        results.extend(generate_images(img_items, OUT_DIR, ocr_reader))
    if t2v_items:
        results.extend(generate_brolls(t2v_items, OUT_DIR / "broll_bank", ocr_reader))
    if i2v_items:
        results.extend(generate_brolls_i2v(i2v_items, OUT_DIR / "broll_bank", ocr_reader))

    manifest_out = OUT_DIR / "remote_manifest.json"
    manifest_out.write_text(json.dumps({"items": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with tarfile.open(ARCHIVE_PATH, "w:gz") as tar:
        tar.add(OUT_DIR, arcname="out_assets")
    passed_cnt = sum(1 for x in results if x.get("qc_status") == "PASS")
    warn_cnt = sum(1 for x in results if x.get("qc_status") != "PASS")
    print(f"[REMOTE][DONE] Packaged {len(results)} assets (PASS={passed_cnt}, WARN={warn_cnt}) -> {ARCHIVE_PATH}")


if __name__ == "__main__":
    main()
