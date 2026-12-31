#!/usr/bin/env python3
"""Remote GPU worker executed INSIDE Google Colab Pro (L4 / A100) for original instrumental BGM generation.

Reads `/content/bgm_plan.json`, generates voiceover-friendly instrumental beds using
`facebook/musicgen-medium` (configurable via `COLAB_BGM_MODEL`), crossfade-extends tracks
to the target duration (`duration_sec`, default 60s), performs basic RMS/clipping QC,
and packages outputs + `remote_bgm_manifest.json` into `/content/out_bgm.tar.gz`.
"""

from __future__ import annotations

import json
import math
import os
import secrets
import tarfile
import wave
from pathlib import Path
from typing import Any

PLAN_PATH = Path(os.environ.get("COLAB_BGM_PLAN", "/content/bgm_plan.json"))
OUT_DIR = Path(os.environ.get("COLAB_BGM_OUT", "/content/out_bgm"))
ARCHIVE_PATH = Path(os.environ.get("COLAB_BGM_ARCHIVE", "/content/out_bgm.tar.gz"))
BGM_MODEL = os.environ.get("COLAB_BGM_MODEL", "facebook/musicgen-medium")


def configure_hf_cache(cache_dir: str | None) -> str | None:
    if not cache_dir:
        return None
    target = Path(cache_dir)
    if not target.parent.exists():
        print(f"[BGM][WARN] Drive cache parent not mounted ({target.parent}); using ephemeral cache.")
        return None
    target.mkdir(parents=True, exist_ok=True)
    hub_dir = target / "hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(target)
    os.environ["HUGGINGFACE_HUB_CACHE"] = str(hub_dir)
    print(f"[BGM] Using persistent HuggingFace cache -> {target}")
    return str(target)


def compute_audio_stats(samples: list[float] | Any) -> dict[str, float]:
    """Compute peak, RMS dBFS, and clip ratio for a mono float waveform in [-1, 1]."""
    if hasattr(samples, "tolist"):
        vals = [float(x) for x in samples.reshape(-1).tolist()]
    else:
        vals = [float(x) for x in samples]
    if not vals:
        return {"peak": 0.0, "rms_db": -96.0, "clip_ratio": 0.0, "nan_count": 0}
    nan_count = sum(1 for v in vals if not math.isfinite(v))
    clean = [v for v in vals if math.isfinite(v)]
    if not clean:
        return {"peak": 0.0, "rms_db": -96.0, "clip_ratio": 0.0, "nan_count": nan_count}
    peak = max(abs(v) for v in clean)
    rms = math.sqrt(sum(v * v for v in clean) / len(clean))
    rms_db = round(20.0 * math.log10(max(rms, 1e-5)), 2)
    clip_ratio = round(sum(1 for v in clean if abs(v) >= 0.995) / len(clean), 5)
    return {"peak": round(peak, 4), "rms_db": rms_db, "clip_ratio": clip_ratio, "nan_count": nan_count}


def evaluate_bgm_qc(stats: dict[str, float]) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if stats.get("nan_count", 0) > 0:
        reasons.append("non_finite_samples")
    if stats.get("rms_db", -96.0) < -36.0:
        reasons.append("too_quiet")
    if stats.get("clip_ratio", 0.0) > 0.01:
        reasons.append("excessive_clipping")
    return len(reasons) == 0, reasons


def extend_with_crossfade(segment: list[float], sample_rate: int, target_sec: float, fade_sec: float = 2.0) -> list[float]:
    """Repeat a generated instrumental loop seamlessly to target_sec using linear crossfade + head/tail fade."""
    target_len = max(1, int(round(target_sec * sample_rate)))
    seg_len = len(segment)
    if seg_len == 0:
        return [0.0] * target_len
    if seg_len >= target_len:
        out = list(segment[:target_len])
    else:
        fade_len = min(int(round(fade_sec * sample_rate)), max(1, seg_len // 4))
        out = list(segment)
        while len(out) < target_len:
            overlap = min(fade_len, len(out), seg_len)
            tail = out[-overlap:]
            head = segment[:overlap]
            blended = [
                tail[i] * (1.0 - (i / max(1, overlap - 1))) + head[i] * (i / max(1, overlap - 1))
                for i in range(overlap)
            ]
            out = out[:-overlap] + blended + list(segment[overlap:])
        out = out[:target_len]

    # Gentle 0.4s fade-in and 1.2s fade-out so loop boundaries feel polished
    fi = min(int(0.4 * sample_rate), len(out) // 6)
    fo = min(int(1.2 * sample_rate), len(out) // 4)
    for i in range(fi):
        out[i] *= i / max(1, fi)
    for i in range(fo):
        out[len(out) - 1 - i] *= i / max(1, fo)
    return out


def _write_wav_16bit(path: Path, samples: list[float], sample_rate: int) -> None:
    import struct

    peak = max((abs(v) for v in samples), default=1.0)
    gain = 0.89 / peak if peak > 0.89 else 1.0
    frames = bytearray()
    for v in samples:
        s = max(-1.0, min(1.0, v * gain))
        frames.extend(struct.pack("<h", int(round(s * 32767.0))))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


def generate_tracks(items: list[dict[str, Any]], out_dir: Path) -> list[dict[str, Any]]:
    import torch
    from transformers import AutoProcessor, MusicgenForConditionalGeneration

    out_dir.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"[BGM] Loading {BGM_MODEL} on {device} ...")
    processor = AutoProcessor.from_pretrained(BGM_MODEL)
    model = MusicgenForConditionalGeneration.from_pretrained(BGM_MODEL)
    model = model.to(device)
    sample_rate = int(model.config.audio_encoder.sampling_rate)

    results: list[dict[str, Any]] = []
    for idx, item in enumerate(items, 1):
        track_id = item["id"]
        prompt = item["prompt"]
        target_sec = float(item.get("duration_sec") or 60.0)
        # MusicGen generates up to ~30s natively (50 tokens/sec) -> crossfade-extend to target_sec
        gen_sec = min(30.0, max(12.0, target_sec))
        max_new_tokens = int(gen_sec * 50)
        seed = int(item.get("seed") or secrets.randbits(32))

        best_wav: list[float] | None = None
        best_stats: dict[str, float] = {}
        best_reasons: list[str] = []
        passed = False
        attempts = 0

        for attempt in range(1, 3):
            attempts = attempt
            use_seed = seed if attempt == 1 else secrets.randbits(32)
            torch.manual_seed(use_seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(use_seed)
            print(
                f"[BGM {idx}/{len(items)}] Generating {track_id} "
                f"(gen={gen_sec:.0f}s -> {target_sec:.0f}s, attempt={attempt}/2, seed={use_seed}) ..."
            )
            inputs = processor(text=[prompt], padding=True, return_tensors="pt").to(device)
            audio_values = model.generate(
                **inputs,
                do_sample=True,
                guidance_scale=3.0,
                max_new_tokens=max_new_tokens,
            )
            raw_vals = audio_values[0, 0].detach().cpu().float().tolist()
            stats = compute_audio_stats(raw_vals)
            ok, reasons = evaluate_bgm_qc(stats)
            if best_wav is None or ok or len(reasons) < len(best_reasons):
                best_wav = raw_vals
                best_stats = stats
                best_reasons = reasons
            if ok:
                passed = True
                print(f"[BGM][QC PASS] {track_id} stats={stats}")
                break
            print(f"[BGM][QC RETRY] {track_id} attempt={attempt}/2 reasons={reasons} stats={stats}")

        assert best_wav is not None
        extended = extend_with_crossfade(best_wav, sample_rate=sample_rate, target_sec=target_sec)
        dest = out_dir / f"{track_id}.wav"
        _write_wav_16bit(dest, extended, sample_rate=sample_rate)
        results.append(
            {
                **item,
                "remote_rel_path": f"{track_id}.wav",
                "sample_rate": sample_rate,
                "duration_sec": round(len(extended) / sample_rate, 2),
                "qc_status": "PASS" if passed else "WARN",
                "qc_attempts": attempts,
                "qc_reasons": best_reasons,
                "audio_stats": best_stats,
            }
        )
    return results


def main() -> None:
    configure_hf_cache(os.environ.get("COLAB_DRIVE_CACHE"))
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    items = plan.get("items", [])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = generate_tracks(items, OUT_DIR)
    (OUT_DIR / "remote_bgm_manifest.json").write_text(
        json.dumps({"items": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with tarfile.open(ARCHIVE_PATH, "w:gz") as tar:
        tar.add(OUT_DIR, arcname="out_bgm")
    passed_cnt = sum(1 for r in results if r.get("qc_status") == "PASS")
    print(f"[BGM][DONE] Packaged {len(results)} tracks (PASS={passed_cnt}) -> {ARCHIVE_PATH}")


if __name__ == "__main__":
    main()
