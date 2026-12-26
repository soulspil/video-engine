#!/usr/bin/env python3
"""Isolated MLX subprocess worker for F5-TTS voice cloning and mlx-whisper word timestamps.

Invoked sequentially by audio_engine.py via video-engine/.venv-mlx/bin/python3 so that
F5-TTS (~0.7GB) and Whisper (~1.7GB) never stay resident in memory simultaneously or
compete with Remotion for 16GB Apple Silicon unified memory.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

DEFAULT_F5_MODEL = os.environ.get("MLX_F5_MODEL", "lucasnewman/f5-tts-mlx")
DEFAULT_WHISPER_MODEL = os.environ.get(
    "MLX_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo"
)
TARGET_SR = 24000


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0), 2)


def _ensure_24k_mono_wav(src_wav: Path, tmp_dir: Path) -> Path:
    """Ensure reference audio is 24kHz mono WAV as required by f5-tts-mlx."""
    import soundfile as sf

    data, sr = sf.read(str(src_wav))
    is_mono = getattr(data, "ndim", 1) == 1
    if sr == TARGET_SR and is_mono:
        return src_wav

    out_wav = tmp_dir / "ref_24k_mono.wav"
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(src_wav),
        "-ar",
        str(TARGET_SR),
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    subprocess.run(cmd, check=True)
    return out_wav


_DIGITS_ZH = "零一二三四五六七八九"


def _int_to_zh(num_str: str) -> str:
    """Convert non-negative integer string to natural spoken Chinese numerals."""
    if not num_str.isdigit():
        return num_str
    val = int(num_str)
    if val == 0:
        return "零"
    # Long IDs/codes (>= 9 digits) or 0-prefixed codes -> digit-by-digit
    if (len(num_str) > 1 and num_str.startswith("0")) or len(num_str) >= 9:
        return "".join(_DIGITS_ZH[int(c)] for c in num_str)

    def _under_10000(n: int) -> str:
        units = ["", "十", "百", "千"]
        out = []
        zero_pending = False
        for idx, ch in enumerate(reversed(str(n))):
            d = int(ch)
            if d == 0:
                if out:
                    zero_pending = True
            else:
                if zero_pending:
                    out.append("零")
                    zero_pending = False
                out.append(units[idx])
                out.append(_DIGITS_ZH[d])
        res = "".join(reversed(out))
        if 10 <= n < 20 and res.startswith("一十"):
            res = res[1:]
        return res

    if val < 10000:
        return _under_10000(val)
    if val < 100_000_000:
        hi, lo = divmod(val, 10000)
        hi_s = _under_10000(hi) + "万"
        if lo == 0:
            return hi_s
        lo_s = _under_10000(lo)
        return hi_s + ("零" + lo_s if lo < 1000 else lo_s)
    hi, lo = divmod(val, 100_000_000)
    hi_s = _under_10000(hi) + "亿"
    if lo == 0:
        return hi_s
    return hi_s + _int_to_zh(str(lo))


_FRAC_UNIT_SPOKEN = {
    10: "十",
    100: "百",
    1000: "千",
    10000: "万",
}


TECH_PRONUNCIATION_MAP: tuple[tuple[str, str], ...] = (
    (r"(?<![A-Za-z])wi[-–—]?fi(?![A-Za-z])", "歪派"),
    (r"(?<![A-Za-z])macOS(?![A-Za-z])", "Mac OS"),
    (r"(?<![A-Za-z])iPadOS(?![A-Za-z])", "iPad OS"),
    (r"(?<![A-Za-z])ChatGPT(?![A-Za-z])", "Chat GPT"),
    (r"(?<![A-Za-z])DeepSeek(?![A-Za-z])", "Deep Seek"),
    (r"(?<![A-Za-z])GitHub(?![A-Za-z])", "Git Hub"),
    (r"(?<![A-Za-z])YouTube(?![A-Za-z])", "You Tube"),
    (r"(?<![A-Za-z])iCloud(?![A-Za-z])", "i Cloud"),
    (r"(?<![A-Za-z])AirDrop(?![A-Za-z])", "Air Drop"),
    (r"(?<![A-Za-z])Type[-–—]?C(?![A-Za-z])", "Type C"),
    (r"(?<![A-Za-z])USB[-–—]?C(?![A-Za-z])", "USB C"),
    (r"标识", "标十"),
    (r"深度推理", "深度，推理"),
    (r"扫描全能王", "，扫描全能王"),
    (r"美图设计室", "，美图设计室"),
    (r"重跑一次", "重跑，一次"),
    (r"(?<![A-Za-z])([A-Za-z])盘(?=[和与跟或、,，]|$)", r"\1 盘"),
)


def normalize_zh_numbers_for_tts(text: str) -> str:
    """Convert Arabic fractions, percentages, years, decimals, integers, and tech terms for crisp F5-TTS articulation."""
    def _repl_frac(m: re.Match[str]) -> str:
        num_s, den_s = m.group(1), m.group(2)
        den_val = int(den_s)
        den_zh = _FRAC_UNIT_SPOKEN.get(den_val) or _int_to_zh(den_s)
        return f"{den_zh}分之{_int_to_zh(num_s)}"

    def _repl_pct(m: re.Match[str]) -> str:
        num = m.group(1)
        if "." in num:
            a, b = num.split(".", 1)
            return f"百分之{_int_to_zh(a)}点{''.join(_DIGITS_ZH[int(c)] for c in b)}"
        return f"百分之{_int_to_zh(num)}"

    def _repl_year(m: re.Match[str]) -> str:
        return "".join(_DIGITS_ZH[int(c)] for c in m.group(1)) + "年"

    def _repl_ipv4(m: re.Match[str]) -> str:
        octets = m.groups()
        if any(int(o) > 255 for o in octets):
            return m.group(0)
        return "点".join("".join(_DIGITS_ZH[int(c)] for c in o) for o in octets)

    def _repl_dec(m: re.Match[str]) -> str:
        a, b = m.group(1), m.group(2)
        return f"{_int_to_zh(a)}点{''.join(_DIGITS_ZH[int(c)] for c in b)}"

    def _repl_int(m: re.Match[str]) -> str:
        return _int_to_zh(m.group(0))

    # Strip accidental whitespace around "/" in numeric fractions and between numbers and units
    out = re.sub(r"(\d+)\s*/\s*(\d+)", r"\1/\2", text)
    # F5-TTS vocab lacks full-width '；' and '：'; normalize them to '，' so pauses are preserved
    out = out.replace("；", "，").replace("：", "，")
    for pattern, repl in TECH_PRONUNCIATION_MAP:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)
    out = re.sub(
        r"(\d+(?:\.\d+)?(?:/\d+)?)\s+(秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|万|亿|赫兹|%|Hz|ms|fps|px|GB|MB)",
        r"\1\2",
        out,
    )
    out = re.sub(r"(?<![\w/])(\d{1,4})/(\d{1,5})(?=[^\d/]|$)", _repl_frac, out)
    out = re.sub(r"(\d+(?:\.\d+)?)\s*%", _repl_pct, out)
    out = re.sub(r"\b((?:19|20)\d{2})年", _repl_year, out)
    out = re.sub(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])", _repl_ipv4, out)
    out = re.sub(r"(?<![\d.])(\d{1,3})点(\d{1,3})点(\d{1,3})点(\d{1,3})(?![\d.])", _repl_ipv4, out)
    out = re.sub(r"(\d+)\.(\d+)", _repl_dec, out)
    out = re.sub(r"\d+", _repl_int, out)
    # Collapse duplicate punctuation after replacement
    out = re.sub(r"[，,]{2,}", "，", out)
    # Gently separate Hanzi and Latin acronyms so pinyin tokenizer does not slur boundaries
    out = re.sub(r"([\u4e00-\u9fff])([A-Za-z])", r"\1 \2", out)
    out = re.sub(r"([A-Za-z])([\u4e00-\u9fff])", r"\1 \2", out)
    return re.sub(r" {2,}", " ", out)


def _count_spoken_syllables_for_duration(text: str) -> float:
    """Count Chinese syllables and spoken English unit syllables for accurate F5-TTS duration budgeting."""
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    eng_tokens = re.findall(r"[A-Za-z]+", text)
    eng_syl = 0.0
    for tok in eng_tokens:
        if len(tok) == 1:
            eng_syl += 1.15
        elif len(tok) <= 3:
            eng_syl += 2.0
        elif len(tok) <= 7:
            eng_syl += 2.5
        else:
            eng_syl += 3.2
    digits = len(re.findall(r"\d", text))
    return float(zh_chars + digits) + eng_syl


def _estimate_chinese_duration_sec(
    text: str,
    speed: float = 1.0,
    ref_cps: float = 5.0,
) -> float:
    """Compute a balanced generation duration (~4.8-5.1 syl/s) preserving comma & sentence breath gaps at atempo=1.00."""
    syllables = _count_spoken_syllables_for_duration(text)
    comma_pauses = len(re.findall(r"[，、,;；:：]", text))
    end_pauses = len(re.findall(r"[。！？.!?]", text))
    # Adapt pause budget to default atempo=1.00 (excess silence is later tightened cleanly by silero-vad).
    effective_cps = max(4.8, min(5.30, float(ref_cps) * 0.90)) * max(0.5, speed)
    est = (syllables / effective_cps) + comma_pauses * 0.16 + end_pauses * 0.24 + 0.25
    return max(1.4, round(est, 3))


def _split_tts_clauses(spoken_text: str) -> list[tuple[str, str]]:
    """Split normalized spoken text by clause punctuation, merging tiny fragments (<3 chars) safely."""
    parts = re.split(r"([，。！？；：,.!?;:]+)", spoken_text.strip())
    raw_pairs: list[tuple[str, str]] = []
    i = 0
    while i < len(parts):
        chunk = parts[i].strip()
        punct = parts[i + 1].strip() if i + 1 < len(parts) else ""
        i += 2
        if not chunk:
            continue
        raw_pairs.append((chunk, punct))

    if len(raw_pairs) <= 1:
        return raw_pairs

    def _core_len(s: str) -> int:
        return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", s))

    merged: list[tuple[str, str]] = []
    for chunk, punct in raw_pairs:
        if _core_len(chunk) < 3 and merged:
            prev_c, prev_p = merged[-1]
            joiner = "，" if prev_p in (",", "，", "、", ";", "；", ":", "：") else prev_p
            merged[-1] = (f"{prev_c}{joiner}{chunk}", punct)
        else:
            merged.append((chunk, punct))

    if len(merged) >= 2 and _core_len(merged[0][0]) < 3:
        first_c, first_p = merged[0]
        second_c, second_p = merged[1]
        joiner = "，" if first_p in (",", "，", "、", ";", "；", ":", "：") else first_p
        merged = [(f"{first_c}{joiner}{second_c}", second_p)] + merged[2:]

    finalized: list[tuple[str, str]] = []
    for chunk, punct in merged:
        if punct and any(ch in punct for ch in ("？", "?")):
            end_p = "？"
        elif punct and any(ch in punct for ch in ("！", "!")):
            end_p = "！"
        else:
            end_p = "。"
        finalized.append((f"{chunk}{end_p}", punct))
    return finalized


def _trim_clause_wave_tight(
    gen_wave: Any,
    sr: int = TARGET_SR,
    lead_pad_ms: float = 12.0,
    tail_pad_ms: float = 18.0,
    fade_ms: float = 12.0,
    threshold_db: float = -38.0,
) -> Any:
    """Tightly trim leading/trailing silence on a single clause wave with raised-cosine edge fades."""
    import numpy as np

    arr = np.asarray(gen_wave, dtype=np.float32).copy()
    if arr.size == 0:
        return arr

    hop = max(1, int(0.01 * sr))
    thresh = 10.0 ** (threshold_db / 20.0)
    first_idx = 0
    last_idx = arr.size
    found_start = False
    for pos in range(0, arr.size, hop):
        win = arr[pos : min(arr.size, pos + hop)]
        if win.size and float(np.sqrt(np.mean(np.square(win)))) >= thresh:
            first_idx = pos
            found_start = True
            break
    if not found_start:
        return arr

    for pos in range(max(0, arr.size - hop), first_idx - 1, -hop):
        win = arr[pos : min(arr.size, pos + hop)]
        if win.size and float(np.sqrt(np.mean(np.square(win)))) >= thresh:
            last_idx = min(arr.size, pos + hop)
            break

    s_idx = max(0, first_idx - int(round(lead_pad_ms * sr / 1000.0)))
    e_idx = min(arr.size, last_idx + int(round(tail_pad_ms * sr / 1000.0)))
    trimmed = arr[s_idx:e_idx].copy()
    fade_n = min(trimmed.size // 2, max(1, int(round(fade_ms * sr / 1000.0))))
    return _apply_raised_cosine_fade(trimmed, fade_n, fade_in=True, fade_out=True)


def _clean_gen_boundaries(gen_wave: Any, sr: int = TARGET_SR) -> Any:
    """Strip isolated reference-audio boundary bleed ('啊' leak at 0..0.28s) and leading silence safely."""
    import numpy as np

    arr = np.asarray(gen_wave, dtype=np.float32).copy()
    if arr.size < int(0.35 * sr):
        return arr

    # 1. Strip ref-tail bleed ONLY if an isolated short burst (<= 0.18s) is followed by a real silence valley (>= 60ms)
    hop = max(1, int(0.01 * sr))
    thresh = 0.012  # ~ -38.4 dBFS
    win_rms = [
        float(np.sqrt(np.mean(np.square(arr[pos : min(arr.size, pos + hop)]))))
        for pos in range(0, arr.size, hop)
    ]

    cut_idx = 0
    max_bleed_bins = min(len(win_rms), int(0.20 / 0.01))
    min_valley_bins = 6  # >= 60ms quiet valley distinguishes ref bleed from real speech
    if len(win_rms) > max_bleed_bins + min_valley_bins and max(win_rms[: int(0.14 / 0.01)]) > thresh:
        # Find first quiet valley starting within 0.02s..0.22s
        for i in range(2, min(len(win_rms) - min_valley_bins, int(0.24 / 0.01))):
            if all(r < thresh for r in win_rms[i : i + min_valley_bins]):
                # Advance past the quiet valley to the start of real speech
                j = i + min_valley_bins
                while j < len(win_rms) and win_rms[j] < thresh:
                    j += 1
                cut_idx = min(arr.size, j * hop)
                break

    arr = arr[cut_idx:]

    # 2. Trim remaining leading silence (< -38dB), skipping tiny (<30ms) isolated clicks before >= 80ms silence
    hop_rms = [
        float(np.sqrt(np.mean(np.square(arr[pos : min(arr.size, pos + hop)]))))
        for pos in range(0, arr.size, hop)
    ]
    first_speech = 0
    idx = 0
    while idx < len(hop_rms):
        if hop_rms[idx] >= thresh:
            # Check if this is an isolated click (<= 30ms) followed by >= 80ms silence
            burst_end = idx
            while burst_end < len(hop_rms) and hop_rms[burst_end] >= thresh:
                burst_end += 1
            burst_len = burst_end - idx
            silence_end = burst_end
            while silence_end < len(hop_rms) and hop_rms[silence_end] < thresh:
                silence_end += 1
            if burst_len <= 3 and (silence_end - burst_end) >= 8 and silence_end < len(hop_rms):
                idx = silence_end
                continue
            first_speech = idx * hop
            break
        idx += 1

    pad = int(0.020 * sr)
    start_idx = max(0, first_speech - pad)
    arr = arr[start_idx:]

    fade_n = min(arr.size, int(0.010 * sr))
    if fade_n > 0:
        arr[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
    return arr


def _trim_trailing_silence(
    src_wav: Path,
    out_wav: Path,
    tail_pad_sec: float = 0.20,
    fade_out_sec: float = 0.06,
    threshold_db: float = -52.0,
) -> None:
    """Trim only excess trailing silence below threshold_db while preserving >= tail_pad_sec buffer and smooth fade-out."""
    import numpy as np
    import soundfile as sf

    arr, sr = sf.read(str(src_wav), dtype="float32")
    if arr.ndim > 1:
        mono = np.mean(arr, axis=1)
    else:
        mono = arr

    if mono.size == 0:
        sf.write(str(out_wav), arr, sr)
        return

    hop = max(1, int(0.01 * sr))
    thresh = 10.0 ** (threshold_db / 20.0)
    last_active_end = mono.size
    found = False
    for pos in range(max(0, mono.size - hop), -1, -hop):
        win = mono[pos : min(mono.size, pos + hop)]
        rms = float(np.sqrt(np.mean(np.square(win)))) if win.size else 0.0
        if rms >= thresh:
            last_active_end = min(mono.size, pos + hop)
            found = True
            break

    if not found:
        last_active_end = mono.size

    end_idx = min(mono.size, last_active_end + int(max(0.0, tail_pad_sec) * sr))
    trimmed = arr[:end_idx].copy()

    fade_n = min(trimmed.shape[0], int(max(0.0, fade_out_sec) * sr))
    if fade_n > 0:
        fade = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))
        if trimmed.ndim > 1:
            trimmed[-fade_n:] *= fade[:, None]
        else:
            trimmed[-fade_n:] *= fade

    sf.write(str(out_wav), trimmed, sr)


def _apply_atempo_mp3(src_wav: Path, dst_mp3: Path, atempo: float) -> None:
    """Apply gentle ffmpeg atempo (clamped to 0.5..2.0) and encode clean MP3."""
    clamped = max(0.5, min(2.0, float(atempo)))
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src_wav)]
    if abs(clamped - 1.0) > 1e-3:
        cmd.extend(["-af", f"atempo={clamped:.4f}"])
    cmd.extend(["-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", str(dst_mp3)])
    subprocess.run(cmd, check=True)


def _trim_ref_edge_silence(
    src_wav: Path,
    out_wav: Path,
    lead_pad_sec: float = 0.02,
    tail_pad_sec: float = 0.06,
    fade_sec: float = 0.015,
    threshold_db: float = -46.0,
) -> None:
    """Trim both leading and trailing silence of reference audio so duration ratio reflects true speech pace."""
    import numpy as np
    import soundfile as sf

    arr, sr = sf.read(str(src_wav), dtype="float32")
    mono = np.mean(arr, axis=1) if arr.ndim > 1 else arr
    if mono.size == 0:
        sf.write(str(out_wav), arr, sr)
        return

    hop = max(1, int(0.01 * sr))
    thresh = 10.0 ** (threshold_db / 20.0)
    first_active = 0
    last_active = mono.size
    for pos in range(0, mono.size, hop):
        win = mono[pos : min(mono.size, pos + hop)]
        if win.size and float(np.sqrt(np.mean(np.square(win)))) >= thresh:
            first_active = pos
            break
    for pos in range(max(0, mono.size - hop), -1, -hop):
        win = mono[pos : min(mono.size, pos + hop)]
        if win.size and float(np.sqrt(np.mean(np.square(win)))) >= thresh:
            last_active = min(mono.size, pos + hop)
            break
    if last_active <= first_active:
        first_active = 0
        last_active = mono.size

    start_idx = max(0, first_active - int(max(0.0, lead_pad_sec) * sr))
    end_idx = min(mono.size, last_active + int(max(0.0, tail_pad_sec) * sr))
    trimmed = arr[start_idx:end_idx].copy()

    fade_n = min(trimmed.shape[0] // 3, int(max(0.0, fade_sec) * sr))
    if fade_n > 0:
        fade_in = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))
        fade_out = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))
        if trimmed.ndim > 1:
            trimmed[:fade_n] *= fade_in[:, None]
            trimmed[-fade_n:] *= fade_out[:, None]
        else:
            trimmed[:fade_n] *= fade_in
            trimmed[-fade_n:] *= fade_out

    sf.write(str(out_wav), trimmed, sr)


def run_batch_tts(manifest_path: Path) -> dict[str, Any]:
    """Synthesize a batch of scenes sequentially in one isolated MLX process."""
    t0 = time.perf_counter()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    ref_audio = Path(payload["ref_audio"])
    ref_text = str(payload["ref_text"]).strip()
    model_name = str(payload.get("f5_model") or DEFAULT_F5_MODEL)
    speed = float(payload.get("speed") or 1.0)
    atempo = float(payload.get("atempo") or 1.00)
    steps = int(payload.get("steps") or 24)
    default_seed = payload.get("seed")
    items = payload.get("items") or []

    if not ref_audio.is_file():
        raise FileNotFoundError(f"Reference audio not found: {ref_audio}")
    if not ref_text:
        raise ValueError("Reference text is empty.")

    # Compatibility shim: f5-tts-mlx 0.2.6 passes mx.array scalars inside tuple shapes to
    # mx.random.normal, which strict mlx>=0.32 rejects unless converted to Python ints.
    import mlx.core as mx
    import numpy as np
    import soundfile as sf

    _orig_normal = mx.random.normal

    def _compat_normal(shape: Any = (), *args: Any, **kwargs: Any) -> Any:
        if isinstance(shape, (tuple, list)):
            shape = tuple(int(d.item()) if isinstance(d, mx.array) else int(d) for d in shape)
        return _orig_normal(shape, *args, **kwargs)

    mx.random.normal = _compat_normal

    from f5_tts_mlx.cfm import F5TTS
    from f5_tts_mlx.utils import convert_char_to_pinyin

    f5tts = F5TTS.from_pretrained(model_name)

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="mlx_tts_batch_") as tmp_str:
        tmp_dir = Path(tmp_str)
        ref_24k = _ensure_24k_mono_wav(ref_audio, tmp_dir)
        ref_24k_clean = tmp_dir / "ref_24k_clean.wav"
        _trim_ref_edge_silence(
            ref_24k,
            ref_24k_clean,
            lead_pad_sec=0.02,
            tail_pad_sec=0.06,
            fade_sec=0.015,
            threshold_db=-46.0,
        )
        ref_wave, sr = sf.read(str(ref_24k_clean))
        if sr != TARGET_SR:
            raise RuntimeError(f"Unexpected resampled sample rate: {sr}")
        ref_mx = mx.array(ref_wave)
        rms = mx.sqrt(mx.mean(mx.square(ref_mx)))
        if float(rms.item()) < 0.1 and float(rms.item()) > 1e-6:
            ref_mx = ref_mx * 0.1 / rms
        ref_frames_24k = int(ref_mx.shape[0])
        ref_sec = ref_frames_24k / TARGET_SR

        # Measure true speaking pace of reference audio (syllables/sec)
        ref_spoken_norm = normalize_zh_numbers_for_tts(ref_text)
        ref_syl = max(1.0, _count_spoken_syllables_for_duration(ref_spoken_norm))
        ref_internal_pauses = max(0, len(re.findall(r"[，。！？；：、,.!?;:]", ref_spoken_norm)) - 1)
        ref_speech_net_sec = max(0.5, ref_sec - 0.08 - ref_internal_pauses * 0.08)
        ref_cps = max(4.8, min(6.4, ref_syl / ref_speech_net_sec))

        for idx, item in enumerate(items):
            scene_id = str(item.get("scene_id") or f"scene_{idx}")
            text = str(item.get("text") or "").strip()
            out_mp3 = Path(item["out_mp3"])
            out_mp3.parent.mkdir(parents=True, exist_ok=True)
            if not text:
                raise ValueError(f"Scene '{scene_id}' has empty TTS text.")

            spoken_text = normalize_zh_numbers_for_tts(text)
            item_steps = int(item.get("steps") or steps)
            item_seed = item.get("seed", default_seed)
            split_clauses = bool(item.get("split_clauses"))
            clauses = _split_tts_clauses(spoken_text) if split_clauses else []

            if split_clauses and len(clauses) > 1:
                clause_waves: list[Any] = []
                for c_idx, (clause_txt, orig_punct) in enumerate(clauses):
                    c_sec = _estimate_chinese_duration_sec(clause_txt, speed=speed, ref_cps=ref_cps)
                    c_frames = int((ref_sec + c_sec) * (TARGET_SR / 256.0))
                    if item_seed is not None:
                        mx.random.seed(int(item_seed) + c_idx)
                    c_tokens = convert_char_to_pinyin([f"{ref_text} {clause_txt}"])
                    c_wave, _ = f5tts.sample(
                        mx.expand_dims(ref_mx, axis=0),
                        text=c_tokens,
                        duration=c_frames,
                        steps=item_steps,
                        method="rk4",
                        cfg_strength=2.0,
                        sway_sampling_coef=-1.0,
                        speed=speed,
                    )
                    c_gen = c_wave[ref_frames_24k:]
                    mx.eval(c_gen)
                    c_clean = _clean_gen_boundaries(np.array(c_gen), sr=TARGET_SR)
                    c_tight = _trim_clause_wave_tight(
                        c_clean,
                        sr=TARGET_SR,
                        lead_pad_ms=12.0,
                        tail_pad_ms=18.0,
                        fade_ms=12.0,
                        threshold_db=-38.0,
                    )
                    clause_waves.append(c_tight)
                    if c_idx < len(clauses) - 1:
                        is_sentence_end = any(ch in orig_punct for ch in (".", "。", "！", "!", "？", "?"))
                        gap_ms = 185.0 if is_sentence_end else 115.0
                        gap_samples = int(round(gap_ms * TARGET_SR / 1000.0))
                        clause_waves.append(np.zeros(gap_samples, dtype=np.float32))
                clean_wave = np.concatenate(clause_waves, axis=0)
            else:
                gen_sec = _estimate_chinese_duration_sec(spoken_text, speed=speed, ref_cps=ref_cps)
                total_frames = int((ref_sec + gen_sec) * (TARGET_SR / 256.0))
                if item_seed is not None:
                    mx.random.seed(int(item_seed))

                prompt_tokens = convert_char_to_pinyin([f"{ref_text} {spoken_text}"])

                wave, _ = f5tts.sample(
                    mx.expand_dims(ref_mx, axis=0),
                    text=prompt_tokens,
                    duration=total_frames,
                    steps=item_steps,
                    method="rk4",
                    cfg_strength=2.0,
                    sway_sampling_coef=-1.0,
                    speed=speed,
                )
                gen_wave = wave[ref_frames_24k:]
                mx.eval(gen_wave)
                clean_wave = _clean_gen_boundaries(np.array(gen_wave), sr=TARGET_SR)

            raw_wav = tmp_dir / f"{idx:03d}_raw.wav"
            trimmed_wav = tmp_dir / f"{idx:03d}_trimmed.wav"
            sf.write(str(raw_wav), clean_wave, TARGET_SR)
            _trim_trailing_silence(raw_wav, trimmed_wav)

            tmp_mp3 = out_mp3.with_name(f"{out_mp3.stem}.tmp.mp3")
            _apply_atempo_mp3(trimmed_wav, tmp_mp3, atempo=atempo)
            tmp_mp3.replace(out_mp3)

            results.append(
                {
                    "scene_id": scene_id,
                    "out_mp3": str(out_mp3),
                    "ok": True,
                }
            )

    return {
        "stage": "batch-tts",
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "peak_rss_mb": _peak_rss_mb(),
        "items": results,
    }


def _normalize_whisper_word(word: str) -> str:
    """Convert fullwidth ASCII to halfwidth and strip leading/trailing whitespace."""
    out_chars: list[str] = []
    for ch in word:
        code = ord(ch)
        if code == 0x3000:
            out_chars.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out_chars.append(chr(code - 0xFEE0))
        else:
            out_chars.append(ch)
    return "".join(out_chars).strip()


def run_batch_whisper(manifest_path: Path) -> dict[str, Any]:
    """Extract word-level timestamps sequentially via mlx-whisper in one isolated process."""
    t0 = time.perf_counter()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    whisper_model = str(payload.get("whisper_model") or DEFAULT_WHISPER_MODEL)
    items = payload.get("items") or []

    import mlx_whisper

    results: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        scene_id = str(item.get("scene_id") or f"scene_{idx}")
        audio_path = Path(item["audio_path"])
        hint_text = str(item.get("text") or "").strip()
        if not audio_path.is_file():
            raise FileNotFoundError(f"Audio file not found for whisper: {audio_path}")

        res = mlx_whisper.transcribe(
            str(audio_path),
            path_or_hf_repo=whisper_model,
            word_timestamps=True,
            language="zh",
            initial_prompt=f"简体中文，{hint_text}" if hint_text else "简体中文",
            condition_on_previous_text=False,
            hallucination_silence_threshold=0.2,
        )

        boundaries: list[dict[str, Any]] = []
        for seg in res.get("segments") or []:
            for w in seg.get("words") or []:
                w_text = _normalize_whisper_word(str(w.get("word") or ""))
                if not w_text:
                    continue
                start_s = float(w.get("start") or 0.0)
                end_s = float(w.get("end") or start_s)
                offset_ms = max(0.0, round(start_s * 1000.0, 3))
                duration_ms = max(10.0, round((end_s - start_s) * 1000.0, 3))
                boundaries.append(
                    {
                        "text": w_text,
                        "offset_ms": offset_ms,
                        "duration_ms": duration_ms,
                    }
                )

        results.append(
            {
                "scene_id": scene_id,
                "transcript": str(res.get("text") or "").strip(),
                "word_boundaries": boundaries,
                "ok": True,
            }
        )

    return {
        "stage": "batch-whisper",
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "peak_rss_mb": _peak_rss_mb(),
        "items": results,
    }


def _apply_raised_cosine_fade(arr: Any, fade_samples: int, fade_in: bool = True, fade_out: bool = True) -> Any:
    """Apply smooth raised-cosine fade-in / fade-out to prevent splice clicks."""
    import numpy as np

    n = arr.shape[0]
    if n == 0 or fade_samples <= 0:
        return arr
    fn = min(fade_samples, max(1, n // 3))
    if fade_in:
        curve_in = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fn, dtype=np.float32)))
        if arr.ndim > 1:
            arr[:fn] *= curve_in[:, None]
        else:
            arr[:fn] *= curve_in
    if fade_out:
        curve_out = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fn, dtype=np.float32)))
        if arr.ndim > 1:
            arr[-fn:] *= curve_out[:, None]
        else:
            arr[-fn:] *= curve_out
    return arr


def _vad_compress_single_wav(
    in_wav: Path,
    out_wav: Path,
    vad_model: Any,
    get_speech_timestamps: Any,
    lead_pad_ms: float = 15.0,
    tail_pad_ms: float = 25.0,
    comma_max_ms: float = 130.0,
    comma_target_ms: float = 100.0,
    breath_max_ms: float = 210.0,
    breath_target_ms: float = 160.0,
    fade_ms: float = 15.0,
) -> dict[str, Any]:
    """Compress excess silences using silero-vad while preserving natural comma (~135ms) and breath (~205ms) pauses."""
    from math import gcd
    import numpy as np
    import soundfile as sf
    import torch
    from scipy.signal import resample_poly

    arr, sr = sf.read(str(in_wav), dtype="float32")
    if arr.size == 0:
        sf.write(str(out_wav), arr, sr, subtype="PCM_16")
        return {"original_ms": 0.0, "trimmed_ms": 0.0, "speech_segments": 0, "compressed_gaps": 0}

    mono = np.mean(arr, axis=1) if arr.ndim > 1 else arr
    original_ms = round(arr.shape[0] * 1000.0 / sr, 2)

    if sr == 16000:
        mono_16k = mono.astype(np.float32, copy=False)
    else:
        g = gcd(16000, int(sr))
        mono_16k = resample_poly(mono, 16000 // g, int(sr) // g).astype(np.float32)

    ts_list = get_speech_timestamps(
        torch.from_numpy(mono_16k),
        vad_model,
        sampling_rate=16000,
        threshold=0.45,
        min_speech_duration_ms=70,
        min_silence_duration_ms=70,
        speech_pad_ms=15,
        return_seconds=True,
    )

    fade_n = max(1, int(round(fade_ms * sr / 1000.0)))
    if not ts_list:
        out_arr = _apply_raised_cosine_fade(arr.copy(), fade_n, fade_in=True, fade_out=True)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_wav), out_arr, sr, subtype="PCM_16")
        return {
            "original_ms": original_ms,
            "trimmed_ms": original_ms,
            "speech_segments": 0,
            "compressed_gaps": 0,
        }

    # Merge tiny micro-gaps (< 80ms) so speech stays continuous
    merged: list[tuple[int, int]] = []
    for seg in ts_list:
        s_idx = max(0, int(round(float(seg["start"]) * sr)))
        e_idx = min(arr.shape[0], int(round(float(seg["end"]) * sr)))
        if e_idx <= s_idx:
            continue
        if merged and (s_idx - merged[-1][1]) * 1000.0 / sr < 80.0:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e_idx))
        else:
            merged.append((s_idx, e_idx))

    if not merged:
        out_arr = _apply_raised_cosine_fade(arr.copy(), fade_n, fade_in=True, fade_out=True)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_wav), out_arr, sr, subtype="PCM_16")
        return {
            "original_ms": original_ms,
            "trimmed_ms": original_ms,
            "speech_segments": 0,
            "compressed_gaps": 0,
        }

    lead_n = int(round(lead_pad_ms * sr / 1000.0))
    tail_n = int(round(tail_pad_ms * sr / 1000.0))
    splice_fade_n = max(1, int(round(12.0 * sr / 1000.0)))

    chunks: list[Any] = []
    compressed_gaps = 0
    kept_gaps_ms: list[float] = []

    first_start = max(0, merged[0][0] - lead_n)
    last_end = min(arr.shape[0], merged[-1][1] + tail_n)

    for idx, (seg_s, seg_e) in enumerate(merged):
        c_start = first_start if idx == 0 else seg_s
        c_end = last_end if idx == len(merged) - 1 else seg_e

        if idx > 0:
            prev_e = merged[idx - 1][1]
            gap_samples = max(0, seg_s - prev_e)
            gap_ms = gap_samples * 1000.0 / sr
            if gap_ms > breath_max_ms:
                target_ms = breath_target_ms
            elif gap_ms > comma_max_ms:
                target_ms = comma_target_ms
            else:
                target_ms = gap_ms

            if target_ms < gap_ms - 5.0:
                compressed_gaps += 1
                target_samples = max(0, int(round(target_ms * sr / 1000.0)))
                left_keep = target_samples // 2
                right_keep = target_samples - left_keep
                gap_left = _apply_raised_cosine_fade(
                    arr[prev_e : prev_e + left_keep].copy(),
                    min(splice_fade_n, max(1, left_keep)),
                    fade_in=False,
                    fade_out=True,
                )
                gap_right = _apply_raised_cosine_fade(
                    arr[seg_s - right_keep : seg_s].copy(),
                    min(splice_fade_n, max(1, right_keep)),
                    fade_in=True,
                    fade_out=False,
                )
                if gap_left.shape[0] > 0:
                    chunks.append(gap_left)
                if gap_right.shape[0] > 0:
                    chunks.append(gap_right)
                kept_gaps_ms.append(round(target_ms, 1))
            else:
                if gap_samples > 0:
                    chunks.append(arr[prev_e:seg_s].copy())
                kept_gaps_ms.append(round(gap_ms, 1))

        chunks.append(arr[c_start:c_end].copy())

    out_arr = np.concatenate(chunks, axis=0) if chunks else arr.copy()
    out_arr = _apply_raised_cosine_fade(out_arr, fade_n, fade_in=True, fade_out=True)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), out_arr, sr, subtype="PCM_16")
    trimmed_ms = round(out_arr.shape[0] * 1000.0 / sr, 2)
    return {
        "original_ms": original_ms,
        "trimmed_ms": trimmed_ms,
        "speech_segments": len(merged),
        "compressed_gaps": compressed_gaps,
        "kept_gaps_ms": kept_gaps_ms,
        "max_internal_gap_ms": max(kept_gaps_ms) if kept_gaps_ms else 0.0,
    }


def run_batch_vad_trim(manifest_path: Path) -> dict[str, Any]:
    """Run silero-vad silence compression on a batch of synthesized scene WAVs."""
    t0 = time.perf_counter()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = payload.get("items") or []

    import silero_vad

    vad_model = silero_vad.load_silero_vad()
    results: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        scene_id = str(item.get("scene_id") or f"scene_{idx}")
        in_wav = Path(item["in_wav"])
        out_wav = Path(item["out_wav"])
        if not in_wav.is_file():
            raise FileNotFoundError(f"Input WAV not found for vad-trim: {in_wav}")
        stats = _vad_compress_single_wav(
            in_wav=in_wav,
            out_wav=out_wav,
            vad_model=vad_model,
            get_speech_timestamps=silero_vad.get_speech_timestamps,
            lead_pad_ms=float(payload.get("lead_pad_ms", 25.0)),
            tail_pad_ms=float(payload.get("tail_pad_ms", 40.0)),
            comma_max_ms=float(payload.get("comma_max_ms", 150.0)),
            comma_target_ms=float(payload.get("comma_target_ms", 120.0)),
            breath_max_ms=float(payload.get("breath_max_ms", 280.0)),
            breath_target_ms=float(payload.get("breath_target_ms", 220.0)),
            fade_ms=float(payload.get("fade_ms", 15.0)),
        )
        results.append({"scene_id": scene_id, "out_wav": str(out_wav), **stats})

    return {
        "stage": "vad-trim",
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "peak_rss_mb": _peak_rss_mb(),
        "items": results,
    }


def _clean_text_for_stable_align(text: str) -> str:
    """Collapse consecutive punctuation and normalize whitespace so stable-ts never emits empty gap tokens."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = re.sub(r"([，。！？；：、,.!?;:…])\s*[，。！？；：、,.!?;:…\s]+", r"\1", cleaned)
    return cleaned.strip("，,、 ")


def run_stable_align(manifest_path: Path) -> dict[str, Any]:
    """Run stable-ts forced alignment on the final post-trimmed, post-normalized voice track."""
    t0 = time.perf_counter()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    audio_path = Path(payload["audio_path"])
    raw_text = str(payload.get("text") or "").strip()
    text = _clean_text_for_stable_align(raw_text)
    language = str(payload.get("language") or "zh").strip()
    whisper_model = str(payload.get("whisper_model") or DEFAULT_WHISPER_MODEL)
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found for stable-align: {audio_path}")
    if not text:
        raise ValueError("Alignment text is empty.")

    import stable_whisper

    model = stable_whisper.load_mlx_whisper(whisper_model)
    def _extract_words(res_obj: Any, offset_ms_shift: float = 0.0) -> list[dict[str, Any]]:
        extracted: list[dict[str, Any]] = []
        if res_obj is None:
            return extracted
        for seg in getattr(res_obj, "segments", None) or []:
            for w in getattr(seg, "words", None) or []:
                w_text = _normalize_whisper_word(str(getattr(w, "word", "") or ""))
                if not w_text:
                    continue
                s_sec = max(0.0, float(getattr(w, "start", 0.0) or 0.0))
                e_sec = max(s_sec + 0.01, float(getattr(w, "end", s_sec) or s_sec))
                start_ms = round(s_sec * 1000.0 + offset_ms_shift, 3)
                end_ms = round(e_sec * 1000.0 + offset_ms_shift, 3)
                prob_raw = getattr(w, "probability", None)
                extracted.append(
                    {
                        "text": w_text,
                        "offset_ms": start_ms,
                        "duration_ms": max(10.0, round(end_ms - start_ms, 3)),
                        "start_ms": round(start_ms),
                        "end_ms": round(end_ms),
                        "probability": round(float(prob_raw), 3) if prob_raw is not None else None,
                    }
                )
        return extracted

    def _align_single(wav_file: str, txt: str) -> Any:
        try:
            return model.align(
                wav_file,
                txt,
                language=language,
                word_dur_factor=2.0,
                max_word_dur=3.0,
            )
        except RuntimeError:
            fallback_txt = re.sub(r"[，。！？；：、,.!?;:…]+", " ", txt).strip()
            return model.align(
                wav_file,
                fallback_txt,
                language=language,
                word_dur_factor=2.0,
                max_word_dur=3.0,
            )

    result = _align_single(str(audio_path), text)
    words = _extract_words(result, 0.0)

    # Guard against stable-whisper dropping trailing/collapsed tokens (probability==0 clustered near audio end)
    scene_segments = payload.get("scene_segments") or []
    zero_prob_count = sum(1 for w in words if (w.get("probability") or 0.0) <= 0.0 and w.get("duration_ms", 0) <= 15.0)
    if scene_segments and (not words or zero_prob_count >= 4):
        import soundfile as sf
        import tempfile

        audio_samples, sr = sf.read(str(audio_path), dtype="float32")
        recovered_words: list[dict[str, Any]] = []
        with tempfile.TemporaryDirectory(prefix="stable_seg_") as seg_tmp:
            for seg_idx, seg_meta in enumerate(scene_segments):
                seg_txt = _clean_text_for_stable_align(str(seg_meta.get("text") or ""))
                if not seg_txt:
                    continue
                g_start = max(0.0, float(seg_meta.get("speech_global_start_ms") or 0.0))
                g_end = max(g_start + 50.0, float(seg_meta.get("speech_global_end_ms") or g_start + 50.0))
                pad_pre = min(g_start, 80.0)
                s_idx_sample = max(0, int(round((g_start - pad_pre) * sr / 1000.0)))
                e_idx_sample = min(len(audio_samples), int(round((g_end + 80.0) * sr / 1000.0)))
                slice_samples = audio_samples[s_idx_sample:e_idx_sample]
                if len(slice_samples) < int(0.05 * sr):
                    continue
                seg_wav = Path(seg_tmp) / f"seg_{seg_idx:03d}.wav"
                sf.write(str(seg_wav), slice_samples, sr, subtype="PCM_16")
                seg_res = _align_single(str(seg_wav), seg_txt)
                recovered_words.extend(_extract_words(seg_res, offset_ms_shift=max(0.0, g_start - pad_pre)))
        if recovered_words:
            words = recovered_words

    return {
        "stage": "stable-align",
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "peak_rss_mb": _peak_rss_mb(),
        "audio_path": str(audio_path),
        "word_count": len(words),
        "words": words,
        "items": words,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated MLX TTS & Whisper worker")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_tts = sub.add_parser("batch-tts")
    p_tts.add_argument("--manifest", type=Path, required=True)
    p_tts.add_argument("--out-json", type=Path, required=True)

    p_wh = sub.add_parser("batch-whisper")
    p_wh.add_argument("--manifest", type=Path, required=True)
    p_wh.add_argument("--out-json", type=Path, required=True)

    p_vad = sub.add_parser("vad-trim")
    p_vad.add_argument("--manifest", type=Path, required=True)
    p_vad.add_argument("--out-json", type=Path, required=True)

    p_align = sub.add_parser("stable-align")
    p_align.add_argument("--manifest", type=Path, required=True)
    p_align.add_argument("--out-json", type=Path, required=True)

    args = parser.parse_args()
    if args.cmd == "batch-tts":
        res = run_batch_tts(args.manifest)
    elif args.cmd == "batch-whisper":
        res = run_batch_whisper(args.manifest)
    elif args.cmd == "vad-trim":
        res = run_batch_vad_trim(args.manifest)
    else:
        res = run_stable_align(args.manifest)

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "stage": res["stage"],
                "elapsed_sec": res["elapsed_sec"],
                "peak_rss_mb": res["peak_rss_mb"],
                "count": len(res["items"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
