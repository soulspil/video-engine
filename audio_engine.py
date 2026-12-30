#!/usr/bin/env python3
"""Reusable audio & SFX engineering core for Tech Watchtower short videos.

Features:
1. Per-scene MD5 cached single-pass continuous Edge TTS synthesis with WordBoundary
   alignment and dual-track polyphone separation via script_lint.
2. Bilingual subtitle punctuation normalization & SRT / WebVTT export.
3. Sample-accurate BGM auto-ducking (-18dB pauses -> -26dB speech, 1.5s outro fade)
   and millisecond-accurate micro-SFX mixing into clipping-free master audio.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from array import array
from pathlib import Path
from typing import Any

import edge_tts
import edge_tts.communicate
import edge_tts.voices

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from mlx_tts_worker import normalize_zh_numbers_for_tts  # noqa: E402
from script_lint import (  # noqa: E402
    POLYPHONE_MARK_RE,
    PUNCT_RE,
    render_tts_text,
    strip_polyphone_marks,
)

# Apply SSL CA bundle if provided in environment (matching tts_probe.py)
_CA_BUNDLE = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
if _CA_BUNDLE and Path(_CA_BUNDLE).exists():
    edge_tts.voices._SSL_CTX.load_verify_locations(cafile=_CA_BUNDLE)
    edge_tts.communicate._SSL_CTX.load_verify_locations(cafile=_CA_BUNDLE)

SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit PCM

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
DEFAULT_RATE = "+18%"
DEFAULT_TTS_BACKEND = "doubao_tts"
DEFAULT_VOICE_REF_DIR = Path(
    os.environ.get("AUDIO_VOICE_REF_DIR") or "/Users/caozhaorui/workspace/medias/templates/voice_ref"
)
DEFAULT_MLX_PYTHON = SCRIPT_DIR / ".venv-mlx" / "bin" / "python3"
DEFAULT_MLX_WORKER = SCRIPT_DIR / "mlx_tts_worker.py"
DEFAULT_MLX_SPEED = float(os.environ.get("AUDIO_MLX_SPEED") or "1.0")
DEFAULT_MLX_ATEMPO = float(os.environ.get("AUDIO_MLX_ATEMPO") or "1.00")
DEFAULT_MLX_STEPS = int(os.environ.get("AUDIO_MLX_STEPS") or "24")
DEFAULT_DOUBAO_MODEL = os.environ.get("DOUBAO_TTS_MODEL") or "doubao-seed-tts-3.0"
DEFAULT_DOUBAO_VOICE = os.environ.get("DOUBAO_VOICE_TYPE") or "悠悠君子 3.0"
_DOUBAO_SPEED_ENV = os.environ.get("AUDIO_DOUBAO_SPEED")
DEFAULT_DOUBAO_SPEED: float = float(_DOUBAO_SPEED_ENV) if _DOUBAO_SPEED_ENV else 1.05
DEFAULT_DOUBAO_ENV_FILES = (
    SCRIPT_DIR / ".env",
    Path("/Users/caozhaorui/workspace/medias/ai-daily-dog/.env"),
)
DOUBAO_VOICE_NAME_MAP: dict[str, str] = {
    "云舟 3.0": "multi_male_m191_v3_uranus_bigtts",
    "云舟3.0": "multi_male_m191_v3_uranus_bigtts",
    "佩奇猪 3.0": "multi_female_peiqi_v3_uranus_bigtts",
    "佩奇猪3.0": "multi_female_peiqi_v3_uranus_bigtts",
    "悠悠君子 3.0": "multi_male_youyoujunzi_v3_uranus_bigtts",
    "悠悠君子3.0": "multi_male_youyoujunzi_v3_uranus_bigtts",
    "黑猫侦探社咪仔 3.0": "multi_female_mizai_v3_uranus_bigtts",
    "黑猫侦探社咪仔3.0": "multi_female_mizai_v3_uranus_bigtts",
    "咪仔 3.0": "multi_female_mizai_v3_uranus_bigtts",
    "咪仔3.0": "multi_female_mizai_v3_uranus_bigtts",
    "团子 3.0": "multi_female_tuanzi_v3_uranus_bigtts",
    "团子3.0": "multi_female_tuanzi_v3_uranus_bigtts",
    "小天 3.0": "multi_male_taocheng_v3_uranus_bigtts",
    "小天3.0": "multi_male_taocheng_v3_uranus_bigtts",
    "知性女声 3.0": "multi_female_zhixingnv_v3_uranus_bigtts",
    "知性女声3.0": "multi_female_zhixingnv_v3_uranus_bigtts",
    "温柔小雅 3.0": "multi_female_wenrouxiaoya_v3_uranus_bigtts",
    "温柔小雅3.0": "multi_female_wenrouxiaoya_v3_uranus_bigtts",
    "阳光青年 3.0": "multi_male_yangguangqingnian_v3_uranus_bigtts",
    "阳光青年3.0": "multi_male_yangguangqingnian_v3_uranus_bigtts",
}
DOUBAO_VOICE_DEFAULT_SPEED_MAP: dict[str, float] = {
    "multi_male_m191_v3_uranus_bigtts": 1.18,  # 云舟 3.0 (实测去标点 5.23 字/s，含幕间停顿净语速 ~4.94)
    "multi_female_peiqi_v3_uranus_bigtts": 1.22,  # 佩奇猪 3.0 (实测去标点 4.94 字/s，含幕间停顿净语速 ~4.68)
    "multi_male_youyoujunzi_v3_uranus_bigtts": 1.06,  # 悠悠君子 3.0 (实测去标点 5.12 字/s，含幕间停顿净语速 ~4.85)
    "multi_female_mizai_v3_uranus_bigtts": 1.06,  # 黑猫侦探社咪仔 3.0 (实测去标点 4.96 字/s，含幕间停顿净语速 ~4.70)
}
DOUBAO_S01_MAX_CPS: float = 6.0
DOUBAO_S01_TARGET_CPS: float = 5.4
DOUBAO_S01_MIN_UNITS: int = 6
DOUBAO_S01_MIN_SPEED: float = 0.85
DEFAULT_INTRO_MS = 0
DEFAULT_STORYBOARD_INTRO_MS = 0
DEFAULT_PAUSE_AFTER_MS = 300
MIN_INTER_SCENE_PAUSE_MS = 250
MAX_INTER_SCENE_PAUSE_MS = 350
COMMA_PAUSE_MIN_MS = 120
COMMA_PAUSE_MAX_MS = 180
SAME_CHAPTER_BREATH_MIN_MS = 220
SAME_CHAPTER_BREATH_MAX_MS = 280
SAME_CHAPTER_BREATH_TARGET_MS = 250
CROSS_CHAPTER_PAUSE_MIN_MS = 350
CROSS_CHAPTER_PAUSE_MAX_MS = 420
CROSS_CHAPTER_PAUSE_DEFAULT_MS = 380
MIN_SCENE_TAIL_BUFFER_MS = 300
MIN_FINAL_PAUSE_AFTER_MS = 350
MAX_FINAL_PAUSE_AFTER_MS = 500
ABNORMAL_CHAR_PAUSE_WARN_MS = 120.0
DEFAULT_FPS = 30
VOICE_TARGET_LUFS = -14.5
VOICE_TARGET_TP = -1.2
VOICE_TARGET_LRA = 11.0
BGM_TARGET_LUFS = -21.5
MAX_ZH_SUBTITLE_LINE_CHARS = 14
REPETITIVE_TRANSITION_SFX = {"whoosh", "soft_whoosh", "swipe", "marker_highlight"}
TRANSITION_SFX_COOLDOWN_MS = 4000.0

DEFAULT_CACHE_DIR = SCRIPT_DIR / ".tts_cache"
DEFAULT_PUBLIC_DIR = SCRIPT_DIR / "public"
DEFAULT_SFX_DIR = Path("/Users/caozhaorui/workspace/medias/templates/sfx")
FALLBACK_SFX_DIR = SCRIPT_DIR / "public" / "sfx"
ASSETS_SFX_DIR = SCRIPT_DIR / "assets" / "sfx"
BGM_CHOICES_DIR = Path("/Users/caozhaorui/workspace/medias/templates/bgm_choices")
DEFAULT_BGM_PATH = BGM_CHOICES_DIR / "02_Minimal_Lofi_Tech_CC0.mp3"

BGM_STYLE_MAP: dict[str, Path | None] = {
    "minimal_tech_lofi": BGM_CHOICES_DIR / "02_Minimal_Lofi_Tech_CC0.mp3",
    "minimal_lofi_tech": BGM_CHOICES_DIR / "02_Minimal_Lofi_Tech_CC0.mp3",
    "lofi": BGM_CHOICES_DIR / "02_Minimal_Lofi_Tech_CC0.mp3",
    "minimal": BGM_CHOICES_DIR / "02_Minimal_Lofi_Tech_CC0.mp3",
    "chill_beat": BGM_CHOICES_DIR / "01_Chill_Beat_Tech_CC0.mp3",
    "chill_beat_tech": BGM_CHOICES_DIR / "01_Chill_Beat_Tech_CC0.mp3",
    "chill": BGM_CHOICES_DIR / "01_Chill_Beat_Tech_CC0.mp3",
    "none": None,
}

UPBEAT_BGM_STYLES = {
    "upbeat_tech",
    "upbeat",
    "synthwave",
    "cyberpunk",
    "tech_house",
    "glitch_beat",
    "energetic",
}
UPBEAT_BGM_KEYWORDS = (
    "upbeat",
    "synthwave",
    "cyberpunk",
    "tech_house",
    "glitch",
    "energetic",
    "bpm",
    "drive",
    "pulse",
)

SFX_ALIAS_MAP: dict[str, str] = {
    "soft_whoosh": "whoosh",
    "whoosh": "soft_whoosh",
    "marker_highlight": "swipe",
    "swipe": "marker_highlight",
    "low_thud": "thud",
    "thud": "low_thud",
}

DEFAULT_BGM_BASE_DB = -20.0
DEFAULT_BGM_DUCK_DB = -24.0
DEFAULT_DUCK_ATTACK_MS = 80.0
DEFAULT_DUCK_RELEASE_MS = 180.0
DEFAULT_OUTRO_FADE_MS = 1500.0

_ALIGN_KEEP_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9%]+")
_BREATH_TAG_RE = re.compile(r"\[留白[^\]]*\]")
_CLAUSE_PUNCT_END_RE = re.compile(r"[，。！？；：、,.!?;:…]$")
_ASCII_EDGE_RE = re.compile(r"[A-Za-z0-9]$")
_ASCII_START_RE = re.compile(r"^[A-Za-z0-9]")
_COUNTABLE_CHAR_RE = re.compile(r"[\u4e00-\u9fff0-9]|[A-Za-z]+")
_NUM_UNIT_JOIN_EDGE_RE = re.compile(r"[零一二三四五六七八九十百千万亿两几半\d%]$")
_NUM_UNIT_JOIN_HEAD_RE = re.compile(r"^(?:秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|万|亿|赫兹|%|Hz|ms|fps|px|GB|MB)")
_PHRASE_EDGE_JOIN_RE = re.compile(r"[会能要把被给让使向往从在对和与跟的地得着了过每]$")
_PHRASE_SPLIT_NUM_UNIT_RE = re.compile(
    r"([零一二三四五六七八九十百千万亿两几半\d%]+)\s*[，、,\s/]+\s*(秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|赫兹)"
)
_FRAC_SPACE_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
_ZH_SPACE_CLEAN_RE = re.compile(r"(?<=[\u4e00-\u9fff\d%])\s+(?=[\u4e00-\u9fff])|(?<=[\u4e00-\u9fff])\s+(?=[\d%])")
_TTS_NON_SSML_TAG_RE = re.compile(
    r"</?(?!(?:break|speak|prosody|emphasis|say-as|phoneme|sub|mstts:[A-Za-z0-9_-]+)(?=[\s/>]))"
    r"[A-Za-z][A-Za-z0-9:_-]*(?:\s+[^<>]*)?\s*/?>",
    re.IGNORECASE,
)
_TTS_BRACKET_HL_RE = re.compile(r"\[([^\[\]]*)\]")
_TTS_MD_BOLD_RE = re.compile(r"\*{2,}")
_TTS_MD_UNDERLINE_RE = re.compile(r"__([^_\n]+)__")
_TTS_MD_CODE_RE = re.compile(r"`([^`\n]+)`")
_TTS_ZH_SPACE_RE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
_TTS_ZH_PUNCT_SPACE_RE = re.compile(
    r"(?<=[\u4e00-\u9fffA-Za-z0-9%])\s+(?=[，。！？；：、])|(?<=[，。！？；：、])\s+(?=[\u4e00-\u9fffA-Za-z0-9%])"
)
_SENTENCE_END_PUNCT_RE = re.compile(r"[。？！…?!.][”’\"'）)\]】》]*$")
_DANGLING_TAIL_PUNCT_RE = re.compile(r"([，、；：,;:])([”’\"'）)\]】》]*)$")
_TRAILING_CLOSERS_RE = re.compile(r"([”’\"'）)\]】》]+)$")
_TRAILING_SSML_TAG_RE = re.compile(r"((?:\s*<(?:break\b[^<>]*/?|/speak)>)+)\s*$", re.IGNORECASE)
_NUM_SPAN_TOKEN_RE = re.compile(
    r"(?<![\w/])\d{1,4}\s*/\s*\d{1,5}(?=[^\d/]|$)|\d+(?:\.\d+)?\s*%|\b(?:19|20)\d{2}(?=年)|\d+\.\d+|\d+"
)
_SSML_BREAK_RE = re.compile(r"<break\b[^<>]*/?>", re.IGNORECASE)
_PAUSE_TRAIL_PUNCT_RE = re.compile(r"[，。！？；：、,.!?;:…—\-”’\"'）)\]】》/]+$")
_PAUSE_LEAD_PUNCT_RE = re.compile(r"^[，。！？；：、,.!?;:…—\-“‘\"'（(\[【《/]+")
_PAUSE_BETWEEN_PUNCT_RE = re.compile(r"[，。！？；：、,.!?;:…—\-“”‘’\"'（）()\[\]【】《》/\s]")
_PAUSE_BETWEEN_REAL_PUNCT_RE = re.compile(r"[，。！？；：、,.!?;:…—\-“”‘’\"'（）()\[\]【】《》/]")
_ZH_TAIL_RE = re.compile(r"[\u4e00-\u9fff]$")
_ZH_HEAD_RE = re.compile(r"^[\u4e00-\u9fff]")
_ALNUM_TAIL_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]$")
_ALNUM_HEAD_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9]")
_HAS_ZH_RE = re.compile(r"[\u4e00-\u9fff]")
_CLAUSE_STOP_RE = re.compile(r"[，。！？；：、,.!?;:…\s]")
_CLAUSE_SLUR_PUNCT_RE = re.compile(r"[，。！？；：]")


def sanitize_tts_text(text: str) -> str:
    """Strip frontend highlight markup and Hanzi-only spaces/newlines before TTS while preserving SSML, polyphones, English spacing, and number+unit intact."""
    if not text:
        return ""
    out = _BREATH_TAG_RE.sub("", text)
    for _ in range(3):
        nxt = _TTS_NON_SSML_TAG_RE.sub("", out)
        nxt = _TTS_BRACKET_HL_RE.sub(r"\1", nxt)
        if nxt == out:
            break
        out = nxt
    out = _TTS_MD_BOLD_RE.sub("", out)
    out = _TTS_MD_UNDERLINE_RE.sub(r"\1", out)
    out = _TTS_MD_CODE_RE.sub(r"\1", out)
    out = _TTS_ZH_SPACE_RE.sub("", out)
    out = _TTS_ZH_PUNCT_SPACE_RE.sub("", out)
    return re.sub(r"\s+", " ", out).strip()


def protect_tts_phrases(text: str) -> str:
    """Collapse unintended spaces/punctuation splits inside number+unit phrases before TTS."""
    out = _FRAC_SPACE_RE.sub(r"\1/\2", text)
    out = _ZH_SPACE_CLEAN_RE.sub("", out)
    out = _PHRASE_SPLIT_NUM_UNIT_RE.sub(r"\1\2", out)
    return out


def _count_clause_syllables(clause: str) -> int:
    zh = len(re.findall(r"[\u4e00-\u9fff]", clause))
    digits = len(re.findall(r"\d", clause))
    eng = sum(2 if len(tok) <= 8 else 3 for tok in re.findall(r"[A-Za-z]+", clause))
    return zh + digits + eng


def check_tts_phrase_integrity(tts_text: str) -> list[str]:
    """Detect broken number+unit splits or overlong unpunctuated clauses that cause unnatural TTS pauses."""
    issues: list[str] = []
    for m in re.finditer(
        r"(?:分之[零一二三四五六七八九十百千万亿\d]+|[零一二三四五六七八九十百千万亿两几半\d]+)\s*[，、,/\s]+\s*(?:秒|毫秒|分钟|小时|天|年|次|倍|个|项|步|条|帧|层|核|路|赫兹)",
        tts_text,
    ):
        issues.append(f"数字与单位之间存在停顿拆分风险: '{m.group(0)}'")
    for m in re.finditer(
        r"(?<![A-Za-z])[A-Za-z]\s*[、/／]\s*[A-Za-z](?![A-Za-z])[\u4e00-\u9fff]{1,2}",
        tts_text,
    ):
        issues.append(f"单字母枚举+汉字存在停顿及跨句粘连风险(建议展开写全如C盘和D盘): '{m.group(0)}'")
    for m in re.finditer(
        r"(?<=[\u4e00-\u9fffA-Za-z0-9]{2})(?<!全)(全往|都往|全从|都从)(?=[\u4e00-\u9fffA-Za-z])",
        tts_text,
    ):
        issues.append(f"易劈断副词+介词短语(建议前补逗号): '{m.group(1)}'")
    for m in re.finditer(r"(\d+)\s*/\s*(\d+)", tts_text):
        # Flag slashes inside fractions if spaces were present or unnormalized raw slashes
        if " " in m.group(0):
            issues.append(f"分数词中间存在空白分隔: '{m.group(0)}'")
    for raw_clause in re.split(r"[，。！？；：、,.!?;:（）()《》【】\[\]“”‘’\"'—…·]+", tts_text):
        clause = re.sub(r"\s+", " ", raw_clause).strip()
        if not clause:
            continue
        syl = _count_clause_syllables(clause)
        if syl >= 16:
            issues.append(f"无标点长意群({syl}音节>=16)存在词中劈断风险: '{clause}'")
    return issues


def _audit_whisper_transcript(
    tts_text: str,
    cache_path: Path,
    hash_key: str,
    min_similarity: float = 0.92,
) -> dict[str, Any] | None:
    """Compare MLX Whisper back-transcription against expected TTS text to catch misreads/splits."""
    json_cache = cache_path / f"{hash_key}.json"
    if not json_cache.is_file():
        return None
    try:
        meta = json.loads(json_cache.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if meta.get("tts_backend") != "mlx_clone":
        return None
    transcript = str(meta.get("transcript") or "").strip()
    if not transcript:
        return None
    norm_exp = _normalize_for_align(tts_text, normalize_numbers=True)
    norm_tr = _normalize_for_align(transcript, normalize_numbers=True)
    if len(norm_exp) < 4:
        return None
    sim = difflib.SequenceMatcher(None, norm_exp, norm_tr, autojunk=False).ratio()
    if sim < min_similarity:
        return {
            "similarity": round(sim, 3),
            "expected": tts_text,
            "transcript": transcript,
        }
    return None


def clean_zh(text: str) -> str:
    """Strip polyphone annotations and trailing non-expressive Chinese/ASCII punctuation."""
    cleaned = strip_polyphone_marks(text).strip()
    # Keep ? / ! / ？ / ！ while stripping trailing ，。；：、,.．:;
    cleaned = cleaned.rstrip("，。；：、,.．:; \t\r\n")
    return cleaned


def clean_en(text: str) -> str:
    """Strip trailing ,.:; (keeping ? / !) and force first alphabetical letter uppercase."""
    cleaned = text.strip().rstrip(",.:;，。；：、 \t\r\n")
    if not cleaned:
        return ""
    return re.sub(
        r"^([^A-Za-z]*)([a-z])",
        lambda m: m.group(1) + m.group(2).upper(),
        cleaned,
        count=1,
    )


def _normalize_for_align(text: str, normalize_numbers: bool = False) -> str:
    """Normalize text for character-level WordBoundary alignment."""
    src = normalize_zh_numbers_for_tts(text) if normalize_numbers else text
    parts = _ALIGN_KEEP_RE.findall(src)
    return "".join(parts).lower()


def _join_scene_tts_lines(tts_lines: list[str]) -> str:
    """Join lines in one scene into a natural continuous TTS utterance without splitting number+unit pairs."""
    parts: list[str] = []
    for idx, piece in enumerate(tts_lines):
        seg = piece.strip()
        if not seg:
            continue
        if parts:
            prev = parts[-1]
            if _NUM_UNIT_JOIN_EDGE_RE.search(prev) and _NUM_UNIT_JOIN_HEAD_RE.search(seg):
                # Never insert comma/space between a number and its following unit across line breaks
                pass
            elif _PHRASE_EDGE_JOIN_RE.search(prev) and re.match(r"^[\u4e00-\u9fffA-Za-z0-9]", seg):
                # Never insert pause comma after auxiliary verbs/prepositions like 会/把/的
                pass
            elif _CLAUSE_PUNCT_END_RE.search(prev):
                if _ASCII_EDGE_RE.search(prev) and _ASCII_START_RE.search(seg):
                    parts.append(" ")
            else:
                if _ASCII_EDGE_RE.search(prev) and _ASCII_START_RE.search(seg):
                    parts.append(", ")
                else:
                    parts.append("，")
        parts.append(seg)
    return protect_tts_phrases(sanitize_tts_text("".join(parts)))


def _ensure_complete_sentence_tts(tts_text: str) -> tuple[str, str | None]:
    """Ensure whole-scene TTS unit terminates with sentence-final punctuation for natural falling prosody."""
    stripped = tts_text.strip()
    if not stripped:
        return tts_text, None

    trailing_ssml = ""
    core = stripped
    m_ssml = _TRAILING_SSML_TAG_RE.search(stripped)
    if m_ssml:
        core = stripped[: m_ssml.start()].rstrip()
        trailing_ssml = m_ssml.group(1)
        if not core:
            return stripped, None

    if _SENTENCE_END_PUNCT_RE.search(core):
        return stripped, None

    m_dangle = _DANGLING_TAIL_PUNCT_RE.search(core)
    if m_dangle:
        bad_p = m_dangle.group(1)
        fixed_core = f"{core[:m_dangle.start()]}。{m_dangle.group(2)}"
        return (
            f"{fixed_core}{trailing_ssml}",
            f"分镜口播末尾为悬空标点'{bad_p}'，已自动归一为句号'。'以保证整句合成自然落调",
        )

    m_close = _TRAILING_CLOSERS_RE.search(core)
    if m_close:
        fixed_core = f"{core[:m_close.start()]}。{m_close.group(1)}"
    else:
        fixed_core = f"{core}。"
    return (
        f"{fixed_core}{trailing_ssml}",
        "分镜口播未以完整句末标点(。？！)收束，已自动补齐句号'。'以保证整句合成自然落调",
    )


def _count_spoken_units(display_text: str) -> int:
    """Count Chinese characters, digits, and English tokens for speed metrics."""
    clean = strip_polyphone_marks(display_text)
    return len(_COUNTABLE_CHAR_RE.findall(clean))


def _decode_audio_to_wav(src_path: Path, dst_wav: Path) -> int:
    """Decode any audio file to 44.1kHz 16-bit stereo PCM WAV and return frame count."""
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src_path),
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            str(CHANNELS),
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
    )
    with wave.open(str(dst_wav), "rb") as wf:
        return wf.getnframes()


def _probe_audio(path: Path) -> dict[str, Any]:
    """Run ffprobe on an audio file and return format + first audio stream info."""
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


async def _synthesize_edge_tts_async(
    text: str,
    voice: str,
    rate: str,
    mp3_path: Path,
) -> list[dict[str, Any]]:
    """Call Edge TTS once on complete scene text and capture WordBoundary events."""
    clean_text = sanitize_tts_text(text)
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    comm = edge_tts.Communicate(
        clean_text,
        voice=voice,
        rate=rate,
        boundary="WordBoundary",
        proxy=proxy,
    )
    boundaries: list[dict[str, Any]] = []
    tmp_mp3 = mp3_path.with_suffix(".mp3.tmp")
    mp3_path.parent.mkdir(parents=True, exist_ok=True)

    audio_bytes = 0
    with open(tmp_mp3, "wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                data = chunk["data"]
                f.write(data)
                audio_bytes += len(data)
            elif ctype == "WordBoundary":
                boundaries.append(
                    {
                        "text": chunk["text"],
                        "offset_ms": round(chunk["offset"] / 10000.0, 3),
                        "duration_ms": round(chunk["duration"] / 10000.0, 3),
                    }
                )
    if audio_bytes == 0:
        tmp_mp3.unlink(missing_ok=True)
        raise RuntimeError(f"Edge TTS returned empty audio for text: {clean_text!r}")
    tmp_mp3.replace(mp3_path)
    return boundaries


def _run_edge_tts_with_retry(
    text: str,
    voice: str,
    rate: str,
    mp3_path: Path,
    max_attempts: int = 3,
) -> list[dict[str, Any]]:
    """Execute async Edge TTS synthesis with transient failure retries."""
    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return asyncio.run(_synthesize_edge_tts_async(text, voice, rate, mp3_path))
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < max_attempts:
                import time

                time.sleep(1.0 * attempt)
    raise RuntimeError(
        f"Edge TTS failed after {max_attempts} attempts "
        f"(HTTPS_PROXY={os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')}, "
        f"SSL_CERT_FILE={os.environ.get('SSL_CERT_FILE')}): {last_err}"
    ) from last_err


def _resolve_sfx_file(sfx_name: str, sfx_dir: Path) -> Path:
    """Resolve an SFX WAV asset across templates/sfx, public/sfx, and assets/sfx with alias fallback."""
    raw = sfx_name.strip()
    if not raw:
        raise FileNotFoundError("Empty SFX name")
    stem = raw[:-4] if raw.lower().endswith(".wav") else raw
    candidates = [stem]
    alias = SFX_ALIAS_MAP.get(stem)
    if alias:
        candidates.append(alias)
    search_dirs = [sfx_dir, DEFAULT_SFX_DIR, FALLBACK_SFX_DIR, ASSETS_SFX_DIR]
    checked: list[str] = []
    for d in search_dirs:
        if not d.exists():
            continue
        for cand in candidates:
            candidate_path = d / f"{cand}.wav"
            checked.append(str(candidate_path))
            if candidate_path.is_file():
                return candidate_path
    raise FileNotFoundError(f"SFX file not found for '{sfx_name}' (searched: {checked})")


def _resolve_bgm_from_audio_config(
    audio_cfg: dict[str, Any],
    cli_bgm: str | Path | None = None,
) -> Path | None:
    """Resolve BGM file path from CLI override or storyboard audioConfig."""
    if cli_bgm is not None:
        if str(cli_bgm).strip().lower() == "none":
            return None
        return Path(cli_bgm)

    raw_path = str(audio_cfg.get("bgmPath") or audio_cfg.get("bgm") or "").strip()
    if raw_path:
        if raw_path.lower() == "none":
            return None
        return Path(raw_path)

    style = str(audio_cfg.get("bgmStyle") or "").strip().lower()
    if style in BGM_STYLE_MAP:
        return BGM_STYLE_MAP[style]
    if style in UPBEAT_BGM_STYLES and BGM_CHOICES_DIR.is_dir():
        mp3s = sorted(BGM_CHOICES_DIR.glob("*.mp3"))
        for mp3 in mp3s:
            if style in mp3.stem.lower():
                return mp3
        for mp3 in mp3s:
            stem_l = mp3.stem.lower()
            if any(kw in stem_l for kw in UPBEAT_BGM_KEYWORDS):
                return mp3
        chill_fallback = BGM_CHOICES_DIR / "01_Chill_Beat_Tech_CC0.mp3"
        if chill_fallback.is_file():
            return chill_fallback
    if style and BGM_CHOICES_DIR.is_dir():
        for mp3 in sorted(BGM_CHOICES_DIR.glob("*.mp3")):
            if style in mp3.stem.lower():
                return mp3
    return DEFAULT_BGM_PATH


def _resolve_ducking_dbs(audio_cfg: dict[str, Any]) -> tuple[float, float]:
    """Convert storyboard audioConfig bgmVolume/duckingVolume to dB levels."""
    bgm_vol = audio_cfg.get("bgmVolume")
    if bgm_vol is not None:
        v = float(bgm_vol)
        base_db = round(20.0 * math.log10(v), 3) if v > 0.0 else -96.0
    else:
        base_db = DEFAULT_BGM_BASE_DB

    duck_vol = audio_cfg.get("duckingVolume")
    if duck_vol is not None:
        dv = float(duck_vol)
        duck_db = round(20.0 * math.log10(dv), 3) if dv > 0.0 else -96.0
        duck_db = min(base_db, duck_db)
    else:
        duck_db = min(base_db, DEFAULT_BGM_DUCK_DB)

    return base_db, duck_db


def _build_narration_char_maps(
    raw_text: str,
) -> tuple[str, str, list[tuple[int, int]]]:
    """Build clean display text, TTS text, and per-char mapping display_idx -> (tts_start, tts_end)."""
    cleaned = protect_tts_phrases(sanitize_tts_text(raw_text))
    display_parts: list[str] = []
    tts_parts: list[str] = []
    char_spans: list[tuple[int, int]] = []
    tts_cursor = 0
    last_end = 0

    for m in POLYPHONE_MARK_RE.finditer(cleaned):
        plain = cleaned[last_end : m.start()]
        for ch in plain:
            display_parts.append(ch)
            tts_parts.append(ch)
            char_spans.append((tts_cursor, tts_cursor + 1))
            tts_cursor += 1

        orig = m.group(1)
        tts_rep = render_tts_text(m.group(0))
        tts_end = tts_cursor + len(tts_rep)
        for ch in orig:
            display_parts.append(ch)
            char_spans.append((tts_cursor, tts_end))
        tts_parts.append(tts_rep)
        tts_cursor = tts_end
        last_end = m.end()

    tail = cleaned[last_end:]
    for ch in tail:
        display_parts.append(ch)
        tts_parts.append(ch)
        char_spans.append((tts_cursor, tts_cursor + 1))
        tts_cursor += 1

    return "".join(display_parts), "".join(tts_parts), char_spans


def _build_norm_with_char_map(text: str) -> tuple[str, list[int | None]]:
    """Normalize text for alignment while mapping each original char index to its norm index."""
    norm_chars: list[str] = []
    char_to_norm: list[int | None] = [None] * len(text)
    for m in _ALIGN_KEEP_RE.finditer(text):
        for pos in range(m.start(), m.end()):
            char_to_norm[pos] = len(norm_chars)
            norm_chars.append(text[pos].lower())
    return "".join(norm_chars), char_to_norm


def _build_norm_with_char_spans(
    text: str,
    normalize_numbers: bool = False,
) -> tuple[str, list[tuple[int, int]]]:
    """Normalize text for alignment and map each source char index to (norm_start, norm_end)."""
    if not text:
        return "", []
    if not normalize_numbers:
        norm_str, char_map = _build_norm_with_char_map(text)
        spans: list[tuple[int, int]] = []
        cursor = 0
        for ni in char_map:
            if ni is not None:
                spans.append((ni, ni + 1))
                cursor = ni + 1
            else:
                spans.append((cursor, cursor))
        return norm_str, spans

    norm_parts: list[str] = []
    spans = [(0, 0)] * len(text)
    norm_cursor = 0
    last_end = 0

    def _push_plain(start_i: int, end_i: int) -> None:
        nonlocal norm_cursor
        for pos in range(start_i, end_i):
            c_norm = _normalize_for_align(text[pos], normalize_numbers=False)
            n_end = norm_cursor + len(c_norm)
            spans[pos] = (norm_cursor, n_end)
            if c_norm:
                norm_parts.append(c_norm)
            norm_cursor = n_end

    for m in _NUM_SPAN_TOKEN_RE.finditer(text):
        _push_plain(last_end, m.start())
        tok = m.group(0)
        is_year_stem = m.end() < len(text) and text[m.end()] == "年" and bool(re.fullmatch(r"(?:19|20)\d{2}", tok))
        spoken_num = normalize_zh_numbers_for_tts(tok + "年")[:-1] if is_year_stem else normalize_zh_numbers_for_tts(tok)
        rep_norm = _normalize_for_align(spoken_num, normalize_numbers=False)
        r_len = len(rep_norm)
        t_len = max(1, m.end() - m.start())
        if rep_norm:
            norm_parts.append(rep_norm)
        for k, pos in enumerate(range(m.start(), m.end())):
            if r_len == 0:
                spans[pos] = (norm_cursor, norm_cursor)
            else:
                sub_s = norm_cursor + (k * r_len) // t_len
                sub_e = norm_cursor + ((k + 1) * r_len) // t_len
                if sub_e <= sub_s:
                    sub_s = min(norm_cursor + r_len - 1, sub_s)
                    sub_e = sub_s + 1
                spans[pos] = (sub_s, sub_e)
        norm_cursor += r_len
        last_end = m.end()

    _push_plain(last_end, len(text))
    return "".join(norm_parts), spans


def _build_wb_timeline(
    boundaries: list[dict[str, Any]],
    normalize_numbers: bool = False,
) -> tuple[str, list[tuple[float, float]]]:
    """Build character-level normalized stream and (start_ms, end_ms) timeline from WordBoundary."""
    wb_chars: list[str] = []
    wb_times: list[tuple[float, float]] = []
    for wb in boundaries:
        tok = _normalize_for_align(str(wb.get("text") or ""), normalize_numbers=normalize_numbers)
        if not tok:
            continue
        start = max(0.0, float(wb["offset_ms"]))
        dur = max(1.0, float(wb["duration_ms"]))
        m = len(tok)
        for k, ch in enumerate(tok):
            c_start = start + dur * (k / m)
            c_end = start + dur * ((k + 1) / m)
            wb_chars.append(ch)
            wb_times.append((c_start, c_end))
    return "".join(wb_chars), wb_times


def _map_stream_to_wb(expected_stream: str, wb_stream: str) -> list[int | None]:
    """Map every index in expected_stream to a character index in wb_stream via SequenceMatcher."""
    expected_to_wb: list[int | None] = [None] * len(expected_stream)
    if not expected_stream or not wb_stream:
        return expected_to_wb
    if expected_stream == wb_stream:
        return list(range(len(wb_stream)))

    sm = difflib.SequenceMatcher(None, expected_stream, wb_stream, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                expected_to_wb[i1 + offset] = j1 + offset
        elif tag == "replace" and (i2 - i1) > 0 and (j2 - j1) > 0:
            span_e = i2 - i1
            span_w = j2 - j1
            for offset in range(span_e):
                mapped_j = j1 + min(span_w - 1, int(offset * span_w / span_e))
                expected_to_wb[i1 + offset] = mapped_j
    return expected_to_wb


def _resolve_tts_backend(
    cli_backend: str | None = None,
    audio_cfg: dict[str, Any] | None = None,
) -> str:
    """Resolve active TTS backend ('mlx_clone', 'doubao_tts', or 'edge_tts')."""
    raw = (
        cli_backend
        or (audio_cfg.get("ttsBackend") if isinstance(audio_cfg, dict) else None)
        or os.environ.get("AUDIO_TTS_BACKEND")
        or os.environ.get("TTS_BACKEND")
        or DEFAULT_TTS_BACKEND
    )
    norm = str(raw).strip().lower().replace("-", "_")
    if norm in ("edge", "edge_tts"):
        return "edge_tts"
    if norm in ("doubao", "doubao_tts", "seed_tts", "volc", "volc_tts"):
        return "doubao_tts"
    return "mlx_clone"


def _load_env_file_vars(env_path: Path) -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without modifying os.environ."""
    env_vars: dict[str, str] = {}
    if not env_path.is_file():
        return env_vars
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, _, v = s.partition("=")
        env_vars[k.strip()] = v.strip().strip('"').strip("'")
    return env_vars


def _resolve_doubao_api_key() -> str | None:
    """Resolve DOUBAO_TTS_API_KEY from env, DOUBAO_ENV_FILE, video-engine/.env, or ai-daily-dog/.env."""
    direct = (os.environ.get("DOUBAO_TTS_API_KEY") or "").strip()
    if direct:
        return direct
    candidates: list[Path] = []
    override_env = (os.environ.get("DOUBAO_ENV_FILE") or "").strip()
    if override_env:
        candidates.append(Path(override_env))
    candidates.extend(DEFAULT_DOUBAO_ENV_FILES)
    for env_path in candidates:
        vals = _load_env_file_vars(env_path)
        key = (vals.get("DOUBAO_TTS_API_KEY") or "").strip()
        if key:
            return key
    return None


def _resolve_doubao_voice_id(raw_voice: str | None = None) -> str:
    """Map a Chinese preset name (e.g. '云舟 3.0') to its official Seed TTS 3.0 speaker ID."""
    v = str(raw_voice or DEFAULT_DOUBAO_VOICE).strip()
    if v in DOUBAO_VOICE_NAME_MAP:
        return DOUBAO_VOICE_NAME_MAP[v]
    compact = re.sub(r"\s+", "", v)
    for name, vid in DOUBAO_VOICE_NAME_MAP.items():
        if re.sub(r"\s+", "", name) == compact:
            return vid
    return v


def _resolve_doubao_speed(
    raw_voice: str | None = None,
    cli_speed: float | None = None,
    audio_cfg: dict[str, Any] | None = None,
) -> float:
    """Resolve Doubao speed: explicit CLI > audioConfig.doubaoSpeed > AUDIO_DOUBAO_SPEED env > per-voice preset."""
    if cli_speed is not None:
        return float(cli_speed)
    if isinstance(audio_cfg, dict) and audio_cfg.get("doubaoSpeed") is not None:
        return float(audio_cfg["doubaoSpeed"])
    if _DOUBAO_SPEED_ENV:
        return float(_DOUBAO_SPEED_ENV)
    voice_id = _resolve_doubao_voice_id(raw_voice)
    return DOUBAO_VOICE_DEFAULT_SPEED_MAP.get(voice_id, DEFAULT_DOUBAO_SPEED)


def _doubao_scene_cache_key(
    scene_tts_text: str,
    voice_id: str,
    speed: float,
    model_id: str = DEFAULT_DOUBAO_MODEL,
) -> str:
    payload = f"doubao_v3|{model_id}|{voice_id}|{speed:.3f}|{scene_tts_text}"
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def _synthesize_doubao_tts_streaming(
    api_key: str,
    voice_id: str,
    text: str,
    speed: float = DEFAULT_DOUBAO_SPEED,
    model_id: str = DEFAULT_DOUBAO_MODEL,
    timeout_sec: float = 120.0,
    max_retries: int = 2,
) -> tuple[bytes, list[dict[str, Any]]]:
    """Call Volcengine Doubao Seed TTS 3.0 streaming endpoint and return (mp3_bytes, word_boundaries)."""
    url = f"https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming"
    payload = {
        "text": text,
        "model_id": model_id,
        "enable_subtitle": True,
        "output_format": {"format": "mp3", "sample_rate": 24000},
        "voice_settings": {
            "speed": float(speed),
            "volume": 1.0,
        },
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "X-Api-Key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        audio_buf = bytearray()
        boundaries: list[dict[str, Any]] = []
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                for raw_line in resp:
                    raw_line = raw_line.strip()
                    if not raw_line:
                        continue
                    try:
                        evt_obj = json.loads(raw_line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    evt = evt_obj.get("event")
                    if evt == "audio":
                        b64 = evt_obj.get("audio")
                        if b64:
                            audio_buf.extend(base64.b64decode(b64))
                    elif evt == "alignment":
                        w_list = evt_obj.get("words")
                        if w_list is None:
                            w_list = (evt_obj.get("alignment") or {}).get("words", [])
                        for w in w_list:
                            w_text = str(w.get("word") or "")
                            if not w_text:
                                continue
                            start_s = float(w.get("startTime", 0.0))
                            end_s = float(w.get("endTime", start_s))
                            boundaries.append(
                                {
                                    "text": w_text,
                                    "offset_ms": round(start_s * 1000.0, 1),
                                    "duration_ms": round(max(0.0, (end_s - start_s) * 1000.0), 1),
                                }
                            )
                    elif evt == "error":
                        raise RuntimeError(f"Doubao TTS error event: {evt_obj.get('error') or evt_obj}")
                    elif evt == "final":
                        break
            if not audio_buf:
                raise RuntimeError(f"Doubao TTS returned empty audio (text={text[:24]!r})")
            return bytes(audio_buf), boundaries
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            last_err = RuntimeError(f"Doubao TTS HTTP {exc.code}: {err_body}")
            if exc.code in (400, 401, 403, 404):
                break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        if attempt < max_retries:
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Doubao TTS failed after {max_retries + 1} attempts: {last_err}") from last_err


def _prepare_doubao_scene_cache(
    scene_specs: list[tuple[int, str, str]],
    cache_path: Path,
    backend: str,
    doubao_voice: str | None = None,
    doubao_speed: float = DEFAULT_DOUBAO_SPEED,
    doubao_model: str = DEFAULT_DOUBAO_MODEL,
) -> tuple[dict[int, str], dict[str, Any]]:
    """Synthesize or retrieve MD5-cached whole-scene audio via Doubao Seed TTS 3.0."""
    stats: dict[str, Any] = {
        "requested_backend": backend,
        "active_backend": None,
        "tts_elapsed_sec": 0.0,
        "model_id": doubao_model,
        "voice_id": _resolve_doubao_voice_id(doubao_voice),
        "speed": float(doubao_speed),
        "newly_synthesized_indices": [],
        "fallback_reason": None,
    }
    if backend != "doubao_tts":
        return {}, stats

    api_key = _resolve_doubao_api_key()
    if not api_key:
        print("[WARN] DOUBAO_TTS_API_KEY missing; falling back to mlx_clone / edge-tts.", file=sys.stderr)
        stats["fallback_reason"] = "doubao_api_key_missing"
        return {}, stats

    voice_id = stats["voice_id"]
    key_map: dict[int, str] = {}
    pending: list[dict[str, Any]] = []
    for idx, scene_id, tts_text in scene_specs:
        clean_tts = sanitize_tts_text(tts_text)
        if not clean_tts:
            continue
        hkey = _doubao_scene_cache_key(clean_tts, voice_id, doubao_speed, doubao_model)
        mp3_cache = cache_path / f"{hkey}.mp3"
        json_cache = cache_path / f"{hkey}.json"
        if mp3_cache.is_file() and mp3_cache.stat().st_size > 0 and json_cache.is_file():
            key_map[idx] = hkey
        else:
            pending.append(
                {
                    "idx": idx,
                    "scene_id": scene_id,
                    "text": clean_tts,
                    "hash_key": hkey,
                    "out_mp3": mp3_cache,
                    "out_json": json_cache,
                }
            )

    if not pending:
        stats["active_backend"] = "doubao_tts"
        return key_map, stats

    t0 = time.monotonic()
    print(f"[DOUBAO TTS]    synthesizing {len(pending)} scene(s) via {doubao_model} ({voice_id}, speed={doubao_speed:.2f})...")
    failed_any = False
    for p in pending:
        try:
            mp3_bytes, boundaries = _synthesize_doubao_tts_streaming(
                api_key=api_key,
                voice_id=voice_id,
                text=p["text"],
                speed=doubao_speed,
                model_id=doubao_model,
            )
            tmp_mp3 = p["out_mp3"].with_suffix(".mp3.tmp")
            tmp_mp3.write_bytes(mp3_bytes)
            tmp_mp3.replace(p["out_mp3"])
            probe = _probe_audio(p["out_mp3"])
            duration_s = float((probe.get("format") or {}).get("duration") or probe.get("duration") or 0.0)
            duration_ms = round(duration_s * 1000.0, 3)
            cache_payload = {
                "hash_key": p["hash_key"],
                "tts_backend": "doubao_tts",
                "model_id": doubao_model,
                "voice_id": voice_id,
                "speed": float(doubao_speed),
                "tts_text": p["text"],
                "duration_ms": duration_ms,
                "word_boundaries": boundaries,
            }
            tmp_json = p["out_json"].with_suffix(".json.tmp")
            tmp_json.write_text(json.dumps(cache_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_json.replace(p["out_json"])
            key_map[p["idx"]] = p["hash_key"]
            stats["newly_synthesized_indices"].append(p["idx"])

            # Guard against Doubao TTS 3.0 rushing short S01 opening hooks.
            if p["idx"] == 0 and duration_ms > 0:
                units = _count_spoken_units(p["text"])
                raw_cps = units / (duration_ms / 1000.0)
                if units >= DOUBAO_S01_MIN_UNITS and raw_cps > DOUBAO_S01_MAX_CPS:
                    retry_speed = max(
                        DOUBAO_S01_MIN_SPEED,
                        min(
                            round(float(doubao_speed) * 0.90, 2),
                            round(float(doubao_speed) * (DOUBAO_S01_TARGET_CPS / raw_cps), 2),
                        ),
                    )
                    if retry_speed < float(doubao_speed):
                        retry_hkey = _doubao_scene_cache_key(p["text"], voice_id, retry_speed, doubao_model)
                        retry_mp3 = cache_path / f"{retry_hkey}.mp3"
                        retry_json = cache_path / f"{retry_hkey}.json"
                        retry_duration_ms = 0.0
                        if retry_mp3.is_file() and retry_mp3.stat().st_size > 0 and retry_json.is_file():
                            try:
                                rmeta = json.loads(retry_json.read_text(encoding="utf-8"))
                                retry_duration_ms = float(rmeta.get("duration_ms") or 0.0)
                            except Exception:  # noqa: BLE001
                                retry_duration_ms = 0.0
                        else:
                            print(
                                f"[DOUBAO TTS]    S01 opening pace too fast ({raw_cps:.2f} 字/s > {DOUBAO_S01_MAX_CPS:.1f}); "
                                f"retrying at speed={retry_speed:.2f}..."
                            )
                            try:
                                r_bytes, r_boundaries = _synthesize_doubao_tts_streaming(
                                    api_key=api_key,
                                    voice_id=voice_id,
                                    text=p["text"],
                                    speed=retry_speed,
                                    model_id=doubao_model,
                                )
                                r_tmp_mp3 = retry_mp3.with_suffix(".mp3.tmp")
                                r_tmp_mp3.write_bytes(r_bytes)
                                r_tmp_mp3.replace(retry_mp3)
                                r_probe = _probe_audio(retry_mp3)
                                r_dur_s = float((r_probe.get("format") or {}).get("duration") or r_probe.get("duration") or 0.0)
                                retry_duration_ms = round(r_dur_s * 1000.0, 3)
                                r_payload = {
                                    "hash_key": retry_hkey,
                                    "tts_backend": "doubao_tts",
                                    "model_id": doubao_model,
                                    "voice_id": voice_id,
                                    "speed": float(retry_speed),
                                    "tts_text": p["text"],
                                    "duration_ms": retry_duration_ms,
                                    "word_boundaries": r_boundaries,
                                    "s01_pace_retry_from": p["hash_key"],
                                }
                                r_tmp_json = retry_json.with_suffix(".json.tmp")
                                r_tmp_json.write_text(json.dumps(r_payload, ensure_ascii=False, indent=2), encoding="utf-8")
                                r_tmp_json.replace(retry_json)
                            except Exception as r_exc:  # noqa: BLE001
                                retry_mp3.unlink(missing_ok=True)
                                retry_json.unlink(missing_ok=True)
                                retry_duration_ms = 0.0
                                print(f"[WARN] Doubao TTS S01 slow-down retry failed ({r_exc}); keeping original.", file=sys.stderr)
                        if retry_duration_ms > duration_ms:
                            retry_cps = units / (retry_duration_ms / 1000.0)
                            key_map[p["idx"]] = retry_hkey
                            stats["s01_speed_override"] = {
                                "base_speed": float(doubao_speed),
                                "retry_speed": float(retry_speed),
                                "raw_cps": round(raw_cps, 2),
                                "retry_cps": round(retry_cps, 2),
                                "duration_ms": retry_duration_ms,
                            }
                            print(
                                f"[DOUBAO TTS]    S01 retry pace: {retry_cps:.2f} 字/s "
                                f"({retry_duration_ms:.0f}ms, speed={retry_speed:.2f})"
                            )
        except Exception as exc:  # noqa: BLE001
            failed_any = True
            p["out_mp3"].unlink(missing_ok=True)
            p["out_json"].unlink(missing_ok=True)
            print(f"[WARN] Doubao TTS failed on {p['scene_id']} ({exc}); falling back.", file=sys.stderr)
            stats["fallback_reason"] = str(exc)

    stats["tts_elapsed_sec"] = round(time.monotonic() - t0, 3)
    stats["active_backend"] = "doubao_tts" if not failed_any else ("partial_doubao_tts" if key_map else None)
    return key_map, stats


def _resolve_voice_ref(
    ref_audio_path: str | Path | None = None,
    ref_text_path: str | Path | None = None,
) -> tuple[Path, str, str] | None:
    """Load reference audio/transcript and compute MD5 hash for cache invalidation."""
    wav_path = Path(ref_audio_path) if ref_audio_path else (DEFAULT_VOICE_REF_DIR / "ref.wav")
    txt_path = Path(ref_text_path) if ref_text_path else (DEFAULT_VOICE_REF_DIR / "ref.txt")
    if not wav_path.is_file() or wav_path.stat().st_size == 0:
        print(f"[WARN] MLX voice_ref missing ({wav_path}); falling back to edge-tts.", file=sys.stderr)
        return None
    if not txt_path.is_file():
        print(f"[WARN] MLX voice_ref transcript missing ({txt_path}); falling back to edge-tts.", file=sys.stderr)
        return None
    ref_text = txt_path.read_text(encoding="utf-8").strip()
    if not ref_text:
        print(f"[WARN] MLX voice_ref transcript empty ({txt_path}); falling back to edge-tts.", file=sys.stderr)
        return None
    if not DEFAULT_MLX_PYTHON.is_file() or not DEFAULT_MLX_WORKER.is_file():
        print(
            f"[WARN] MLX runtime unavailable ({DEFAULT_MLX_PYTHON} / {DEFAULT_MLX_WORKER}); falling back to edge-tts.",
            file=sys.stderr,
        )
        return None
    h = hashlib.md5()
    h.update(wav_path.read_bytes())
    h.update(b"|")
    h.update(ref_text.encode("utf-8"))
    return wav_path, ref_text, h.hexdigest()[:16]


def _mlx_scene_cache_key(
    scene_tts_text: str,
    ref_hash: str,
    speed: float,
    atempo: float,
    steps: int = DEFAULT_MLX_STEPS,
) -> str:
    payload = f"mlx_clone_v25|{ref_hash}|{speed:.3f}|{atempo:.3f}|{steps}|{scene_tts_text}"
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def _prepare_mlx_scene_cache(
    scene_specs: list[tuple[int, str, str]],
    cache_path: Path,
    tmp_dir: Path,
    backend: str,
    ref_audio_path: str | Path | None = None,
    ref_text_path: str | Path | None = None,
    mlx_speed: float = DEFAULT_MLX_SPEED,
    mlx_atempo: float = DEFAULT_MLX_ATEMPO,
) -> tuple[dict[int, str], dict[str, Any]]:
    """Run isolated f5-tts-mlx subprocess for uncached whole-scene TTS (alignment deferred until after VAD+loudnorm)."""
    stats: dict[str, Any] = {
        "requested_backend": backend,
        "active_backend": "edge_tts",
        "tts_elapsed_sec": 0.0,
        "tts_peak_rss_mb": 0.0,
        "vad_elapsed_sec": 0.0,
        "align_elapsed_sec": 0.0,
        "fallback_reason": None,
    }
    if backend != "mlx_clone":
        return {}, stats

    ref_info = _resolve_voice_ref(ref_audio_path, ref_text_path)
    if ref_info is None:
        stats["fallback_reason"] = "voice_ref_or_venv_missing"
        return {}, stats

    ref_wav, ref_text, ref_hash = ref_info
    stats["ref_hash"] = ref_hash
    stats["newly_synthesized_indices"] = []
    key_map: dict[int, str] = {}
    pending: list[dict[str, Any]] = []

    for idx, scene_id, tts_text in scene_specs:
        clean_tts = sanitize_tts_text(tts_text)
        if not clean_tts:
            continue
        hkey = _mlx_scene_cache_key(clean_tts, ref_hash, mlx_speed, mlx_atempo)
        mp3_cache = cache_path / f"{hkey}.mp3"
        json_cache = cache_path / f"{hkey}.json"
        if mp3_cache.is_file() and mp3_cache.stat().st_size > 0 and json_cache.is_file():
            key_map[idx] = hkey
        else:
            pending.append(
                {
                    "idx": idx,
                    "scene_id": scene_id,
                    "text": clean_tts,
                    "hash_key": hkey,
                    "out_mp3": str(mp3_cache),
                    "out_json": str(json_cache),
                }
            )

    if not pending:
        stats["active_backend"] = "mlx_clone"
        return key_map, stats

    tts_manifest = tmp_dir / "mlx_tts_manifest.json"
    tts_out_json = tmp_dir / "mlx_tts_result.json"

    tts_manifest.write_text(
        json.dumps(
            {
                "ref_audio": str(ref_wav),
                "ref_text": ref_text,
                "speed": mlx_speed,
                "atempo": mlx_atempo,
                "steps": DEFAULT_MLX_STEPS,
                "items": [
                    {"scene_id": p["scene_id"], "text": p["text"], "out_mp3": p["out_mp3"]}
                    for p in pending
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    try:
        print(f"[MLX TTS]       synthesizing {len(pending)} whole scene(s) via f5-tts-mlx (isolated subprocess)...")
        proc_tts = subprocess.run(
            [
                str(DEFAULT_MLX_PYTHON),
                str(DEFAULT_MLX_WORKER),
                "batch-tts",
                "--manifest",
                str(tts_manifest),
                "--out-json",
                str(tts_out_json),
            ],
            capture_output=True,
            text=True,
            timeout=360,
        )
        if proc_tts.returncode != 0 or not tts_out_json.is_file():
            err_tail = (proc_tts.stderr or proc_tts.stdout or "").strip()[-400:]
            raise RuntimeError(f"f5-tts-mlx exited {proc_tts.returncode}: {err_tail}")
        tts_res = json.loads(tts_out_json.read_text(encoding="utf-8"))
        stats["tts_elapsed_sec"] = tts_res.get("elapsed_sec", 0.0)
        stats["tts_peak_rss_mb"] = tts_res.get("peak_rss_mb", 0.0)

        for p in pending:
            mp3_p = Path(p["out_mp3"])
            if not mp3_p.is_file() or mp3_p.stat().st_size == 0:
                raise RuntimeError(f"Missing generated MP3 for {p['scene_id']}")
            probe = _probe_audio(mp3_p)
            duration_ms = round(float(probe.get("duration") or 0.0) * 1000.0, 3)
            cache_payload = {
                "hash_key": p["hash_key"],
                "tts_backend": "mlx_clone",
                "ref_hash": ref_hash,
                "speed": mlx_speed,
                "atempo": mlx_atempo,
                "tts_text": p["text"],
                "duration_ms": duration_ms,
                "word_boundaries": [],
            }
            json_p = Path(p["out_json"])
            tmp_j = json_p.with_suffix(".json.tmp")
            tmp_j.write_text(json.dumps(cache_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_j.replace(json_p)
            key_map[p["idx"]] = p["hash_key"]
            stats["newly_synthesized_indices"].append(p["idx"])

        stats["active_backend"] = "mlx_clone"
        return key_map, stats
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] MLX voice cloning failed ({exc}); falling back to edge-tts.", file=sys.stderr)
        stats["fallback_reason"] = str(exc)
        for p in pending:
            Path(p["out_mp3"]).unlink(missing_ok=True)
            Path(p["out_json"]).unlink(missing_ok=True)
        return {}, stats


def _synthesize_or_load_cached_scene_tts(
    scene_id: str,
    scene_tts_text: str,
    voice: str,
    rate: str,
    cache_path: Path,
    tmp_dir: Path,
    tmp_stem: str,
    preferred_hash_key: str | None = None,
) -> tuple[Path, int, list[dict[str, Any]], str, bool, str]:
    """Synthesize or retrieve MD5-cached whole-scene TTS audio, decoded to 44.1kHz WAV (pre-VAD)."""
    clean_tts_text = sanitize_tts_text(scene_tts_text)
    if not clean_tts_text:
        raise ValueError(f"Scene '{scene_id}' has empty TTS text.")

    hash_key = preferred_hash_key or hashlib.md5(f"v21|{voice}|{rate}|{clean_tts_text}".encode("utf-8")).hexdigest()
    mp3_cache = cache_path / f"{hash_key}.mp3"
    json_cache = cache_path / f"{hash_key}.json"

    cached = False
    used_backend = "edge_tts"
    boundaries: list[dict[str, Any]] = []
    if mp3_cache.is_file() and mp3_cache.stat().st_size > 0 and json_cache.is_file():
        try:
            cached_meta = json.loads(json_cache.read_text(encoding="utf-8"))
            used_backend = str(cached_meta.get("tts_backend") or "edge_tts")
            boundaries = list(cached_meta.get("word_boundaries") or [])
            cached = True
        except (OSError, json.JSONDecodeError):
            cached = False

    if preferred_hash_key and not cached:
        hash_key = hashlib.md5(f"v21|{voice}|{rate}|{clean_tts_text}".encode("utf-8")).hexdigest()
        mp3_cache = cache_path / f"{hash_key}.mp3"
        json_cache = cache_path / f"{hash_key}.json"
        if mp3_cache.is_file() and mp3_cache.stat().st_size > 0 and json_cache.is_file():
            try:
                cached_meta = json.loads(json_cache.read_text(encoding="utf-8"))
                used_backend = str(cached_meta.get("tts_backend") or "edge_tts")
                boundaries = list(cached_meta.get("word_boundaries") or [])
                cached = True
            except (OSError, json.JSONDecodeError):
                cached = False

    scene_wav = tmp_dir / f"{tmp_stem}_{hash_key}_raw.wav"
    if cached:
        tag = (
            "DOUBAO CACHE HIT"
            if used_backend == "doubao_tts"
            else ("MLX CACHE HIT" if used_backend == "mlx_clone" else "TTS CACHE HIT")
        )
        print(f"[{tag}] scene={scene_id} key={hash_key}")
        scene_frames = _decode_audio_to_wav(mp3_cache, scene_wav)
    else:
        print(f"[TTS SYNTH]     scene={scene_id} key={hash_key} text={clean_tts_text!r}")
        boundaries = _run_edge_tts_with_retry(clean_tts_text, voice, rate, mp3_cache)
        used_backend = "edge_tts"
        scene_frames = _decode_audio_to_wav(mp3_cache, scene_wav)
        scene_audio_ms_tmp = round(scene_frames * 1000.0 / SAMPLE_RATE, 3)
        cache_payload = {
            "hash_key": hash_key,
            "tts_backend": "edge_tts",
            "voice": voice,
            "rate": rate,
            "tts_text": clean_tts_text,
            "duration_ms": scene_audio_ms_tmp,
            "word_boundaries": boundaries,
        }
        tmp_json = json_cache.with_suffix(".json.tmp")
        tmp_json.write_text(
            json.dumps(cache_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_json.replace(json_cache)

    return scene_wav, scene_frames, boundaries, hash_key, cached, used_backend


def _extract_scene_chapters(
    scenes: list[dict[str, Any]],
    root_payload: dict[str, Any] | None = None,
) -> list[str]:
    """Resolve per-scene chapter labels from scene.chapter/chapterId or root/videoConfig.chapters."""
    n = len(scenes)
    if n == 0:
        return []

    def _ffill(labels: list[str]) -> list[str]:
        prev = next((c for c in labels if c), "")
        out: list[str] = []
        for ch in labels:
            prev = ch or prev
            out.append(prev)
        return out

    direct = [
        str((sc.get("chapter") or sc.get("chapterId") or "") if isinstance(sc, dict) else "").strip()
        for sc in scenes
    ]
    if any(direct):
        return _ffill(direct)

    if isinstance(root_payload, dict):
        vc = root_payload.get("videoConfig") if isinstance(root_payload.get("videoConfig"), dict) else {}
        explicit_chs = root_payload.get("chapters") or vc.get("chapters")
        if isinstance(explicit_chs, list) and explicit_chs:
            mapped = [""] * n
            ch_len = len(explicit_chs)
            for idx, ch_item in enumerate(explicit_chs):
                if not isinstance(ch_item, dict):
                    continue
                label = str(ch_item.get("label") or "").strip()
                if not label:
                    continue
                raw_s = ch_item.get("startSceneIndex", ch_item.get("startScene"))
                raw_e = ch_item.get("endSceneIndex", ch_item.get("endScene"))
                auto_s = min(n - 1, (idx * n) // ch_len)
                auto_e = max(auto_s, min(n - 1, ((idx + 1) * n) // ch_len - 1))
                s_i = max(0, min(n - 1, int(raw_s) if isinstance(raw_s, int) else auto_s))
                e_i = max(s_i, min(n - 1, int(raw_e) if isinstance(raw_e, int) else (s_i if isinstance(raw_s, int) else auto_e)))
                for pos in range(s_i, e_i + 1):
                    mapped[pos] = label
            if any(mapped):
                return _ffill(mapped)

    return [""] * n


def _resolve_tier_scene_pause(
    raw_pause_ms: int | None,
    pause_before_ms: int = 0,
    is_final: bool = False,
    is_cross_chapter: bool = False,
    has_explicit_chapters: bool = False,
) -> tuple[int, str]:
    """Resolve 3-tier inter-scene silence and enforce scene_duration >= audio_duration + 300ms."""
    eff_raw = DEFAULT_PAUSE_AFTER_MS if raw_pause_ms is None else int(raw_pause_ms)
    anti_clip_floor = max(0, MIN_SCENE_TAIL_BUFFER_MS - max(0, int(pause_before_ms)))

    if is_final:
        base = max(MIN_FINAL_PAUSE_AFTER_MS, min(MAX_FINAL_PAUSE_AFTER_MS, eff_raw))
        return max(base, anti_clip_floor), "final_outro"

    if is_cross_chapter:
        if raw_pause_ms is None or eff_raw <= DEFAULT_PAUSE_AFTER_MS:
            base = CROSS_CHAPTER_PAUSE_DEFAULT_MS
        else:
            base = max(CROSS_CHAPTER_PAUSE_MIN_MS, min(CROSS_CHAPTER_PAUSE_MAX_MS, eff_raw))
        return max(base, anti_clip_floor), "cross_chapter"

    if has_explicit_chapters:
        if raw_pause_ms is None or eff_raw == DEFAULT_PAUSE_AFTER_MS:
            base = SAME_CHAPTER_BREATH_TARGET_MS
        else:
            base = max(SAME_CHAPTER_BREATH_MIN_MS, min(SAME_CHAPTER_BREATH_MAX_MS, eff_raw))
        return max(base, anti_clip_floor), "same_chapter"

    base = max(MIN_INTER_SCENE_PAUSE_MS, min(MAX_INTER_SCENE_PAUSE_MS, eff_raw))
    return max(base, anti_clip_floor), "legacy_inter_scene"


def _clamp_inter_scene_pause(pause_ms: int, is_final: bool = False) -> int:
    """Backward-compatible pause clamp wrapper preserving >=300ms scene tail buffer."""
    resolved_ms, _ = _resolve_tier_scene_pause(
        raw_pause_ms=pause_ms,
        pause_before_ms=0,
        is_final=is_final,
        is_cross_chapter=False,
        has_explicit_chapters=False,
    )
    return resolved_ms


def _apply_edge_afade_wav(in_wav: Path, out_wav: Path, fade_ms: float = 15.0) -> int:
    """Apply 15ms ffmpeg afade in/out to eliminate splice clicks and return 44.1kHz stereo frame count."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(in_wav), "rb") as wf:
        frames = wf.getnframes()
        sr = wf.getframerate()
    dur_sec = frames / max(1, sr)
    fade_sec = max(0.001, fade_ms / 1000.0)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(in_wav),
    ]
    if dur_sec > fade_sec * 2.5:
        fade_out_st = max(0.0, dur_sec - fade_sec)
        cmd.extend(["-af", f"afade=t=in:st=0:d={fade_sec:.4f},afade=t=out:st={fade_out_st:.4f}:d={fade_sec:.4f}"])
    cmd.extend(["-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-c:a", "pcm_s16le", str(out_wav)])
    subprocess.run(cmd, check=True)
    with wave.open(str(out_wav), "rb") as wf:
        return wf.getnframes()


def _run_silero_vad_trim_batch(
    vad_specs: list[tuple[str, Path, Path]],
    tmp_dir: Path,
) -> tuple[list[dict[str, Any]], float]:
    """Compress excess silences via silero-vad (or ffmpeg fallback), returning per-scene stats and elapsed sec."""
    if not vad_specs:
        return [], 0.0
    if DEFAULT_MLX_PYTHON.is_file() and DEFAULT_MLX_WORKER.is_file():
        vad_manifest = tmp_dir / "vad_trim_manifest.json"
        vad_out_json = tmp_dir / "vad_trim_result.json"
        vad_manifest.write_text(
            json.dumps(
                {
                    "lead_pad_ms": 20.0,
                    "tail_pad_ms": 35.0,
                    "comma_max_ms": float(SAME_CHAPTER_BREATH_MAX_MS),
                    "comma_target_ms": float(SAME_CHAPTER_BREATH_TARGET_MS),
                    "breath_max_ms": float(SAME_CHAPTER_BREATH_MAX_MS),
                    "breath_target_ms": float(SAME_CHAPTER_BREATH_TARGET_MS),
                    "fade_ms": 15.0,
                    "items": [
                        {"scene_id": sid, "in_wav": str(in_w), "out_wav": str(out_w)}
                        for sid, in_w, out_w in vad_specs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        try:
            proc = subprocess.run(
                [
                    str(DEFAULT_MLX_PYTHON),
                    str(DEFAULT_MLX_WORKER),
                    "vad-trim",
                    "--manifest",
                    str(vad_manifest),
                    "--out-json",
                    str(vad_out_json),
                ],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if proc.returncode == 0 and vad_out_json.is_file():
                data = json.loads(vad_out_json.read_text(encoding="utf-8"))
                return list(data.get("items") or []), float(data.get("elapsed_sec") or 0.0)
            err_tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            print(f"[WARN] silero-vad worker failed ({err_tail}); using ffmpeg silenceremove fallback.", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] silero-vad execution failed ({exc}); using ffmpeg silenceremove fallback.", file=sys.stderr)

    # Lightweight ffmpeg fallback if .venv-mlx is absent
    items_out: list[dict[str, Any]] = []
    for sid, in_w, out_w in vad_specs:
        out_w.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(in_w),
                "-af",
                "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-42dB:stop_periods=-1:stop_duration=0.28:stop_threshold=-42dB",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                str(CHANNELS),
                "-c:a",
                "pcm_s16le",
                str(out_w),
            ],
            check=True,
        )
        items_out.append({"scene_id": sid, "out_wav": str(out_w), "fallback": "ffmpeg"})
    return items_out, 0.0


def _measure_loudnorm_stats(audio_path: Path, target_lufs: float = VOICE_TARGET_LUFS) -> dict[str, Any]:
    """Run ffmpeg loudnorm pass-1 measurement and return parsed JSON stats."""
    res = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(audio_path),
            "-af",
            f"loudnorm=I={target_lufs:.1f}:TP={VOICE_TARGET_TP:.1f}:LRA={VOICE_TARGET_LRA:.1f}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr, flags=re.DOTALL)
    if not matches:
        return {}
    try:
        return json.loads(matches[-1])
    except json.JSONDecodeError:
        return {}


def _loudnorm_wav_two_pass(
    in_wav: Path,
    out_wav: Path,
    target_lufs: float = VOICE_TARGET_LUFS,
) -> dict[str, Any]:
    """Normalize speech WAV to target LUFS via two-pass linear loudnorm (preserving silence floor)."""
    stats = _measure_loudnorm_stats(in_wav, target_lufs=target_lufs)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    input_i_raw = stats.get("input_i")
    gain_db = 0.0
    if input_i_raw is not None and str(input_i_raw) not in ("-inf", "inf"):
        try:
            in_i = float(input_i_raw)
            gain_db = max(-18.0, min(18.0, target_lufs - in_i))
        except (TypeError, ValueError):
            gain_db = 0.0

    if stats and all(k in stats for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")):
        af = (
            f"loudnorm=I={target_lufs:.1f}:TP={VOICE_TARGET_TP:.1f}:LRA={VOICE_TARGET_LRA:.1f}:"
            f"linear=true:measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}"
        )
    else:
        af = f"loudnorm=I={target_lufs:.1f}:TP={VOICE_TARGET_TP:.1f}:LRA={VOICE_TARGET_LRA:.1f}"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(in_wav),
            "-af",
            af,
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            str(CHANNELS),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )
    post = _measure_loudnorm_stats(out_wav, target_lufs=target_lufs)
    output_lufs: float | None = None
    if post.get("input_i") not in (None, "-inf", "inf"):
        try:
            output_lufs = round(float(post["input_i"]), 2)
        except (TypeError, ValueError):
            output_lufs = None
    return {
        "target_lufs": target_lufs,
        "input_lufs": round(float(input_i_raw), 2) if input_i_raw not in (None, "-inf", "inf") else None,
        "output_lufs": output_lufs,
        "gain_db": round(gain_db, 3),
    }


def _apply_volume_db_wav(in_wav: Path, out_wav: Path, gain_db: float) -> None:
    """Apply uniform dB gain with soft limiter to a per-scene WAV so it matches loudnormed voice_track."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if abs(gain_db) < 0.05:
        if in_wav.resolve() != out_wav.resolve():
            shutil.copy2(in_wav, out_wav)
        return
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(in_wav),
            "-af",
            f"volume={gain_db:.3f}dB,alimiter=limit=0.94:attack=2:release=50:level=false",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            str(CHANNELS),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )


def _run_stable_ts_align(
    voice_track_wav: Path,
    full_text: str,
    tmp_dir: Path,
    language: str = "zh",
    scene_segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run stable-ts forced alignment on the FINAL post-trimmed/loudnormed voice_track.wav."""
    if not DEFAULT_MLX_PYTHON.is_file() or not DEFAULT_MLX_WORKER.is_file():
        return {"words": [], "elapsed_sec": 0.0, "backend": "unavailable"}

    align_manifest = tmp_dir / "stable_align_manifest.json"
    align_out_json = tmp_dir / "stable_align_result.json"
    manifest_payload: dict[str, Any] = {
        "audio_path": str(voice_track_wav),
        "text": full_text,
        "language": language,
    }
    if scene_segments:
        manifest_payload["scene_segments"] = scene_segments
    align_manifest.write_text(
        json.dumps(
            manifest_payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[STABLE-TS]     running forced alignment on final audio ({voice_track_wav.name})...")
    proc = subprocess.run(
        [
            str(DEFAULT_MLX_PYTHON),
            str(DEFAULT_MLX_WORKER),
            "stable-align",
            "--manifest",
            str(align_manifest),
            "--out-json",
            str(align_out_json),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0 or not align_out_json.is_file():
        err_tail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"stable-ts alignment failed (exit {proc.returncode}): {err_tail}")
    data = json.loads(align_out_json.read_text(encoding="utf-8"))
    return {
        "words": list(data.get("words") or []),
        "elapsed_sec": float(data.get("elapsed_sec") or 0.0),
        "peak_rss_mb": float(data.get("peak_rss_mb") or 0.0),
        "backend": "stable-ts+mlx_whisper",
    }


def _count_zh_display_len(text: str) -> int:
    """Count visible subtitle units (Chinese chars + ASCII chars/digits, ignoring punctuation & spaces)."""
    clean = strip_polyphone_marks(text).strip()
    clean = re.sub(r"[，。！？；：、,.!?;:\s]+", "", clean)
    return len(clean)


def _split_zh_to_max_chars(text: str, max_chars: int = MAX_ZH_SUBTITLE_LINE_CHARS) -> list[str]:
    """Split Chinese subtitle text into semantic chunks each <= max_chars (ignoring punctuation)."""
    cleaned = clean_zh(text)
    if not cleaned:
        return []
    if _count_zh_display_len(cleaned) <= max_chars:
        return [cleaned]

    # First split on explicit punctuation or spaces
    raw_clauses = [c.strip() for c in re.split(r"[，。；：、,\s]+", cleaned) if c.strip()]
    out_chunks: list[str] = []
    for clause in raw_clauses:
        if _count_zh_display_len(clause) <= max_chars:
            if out_chunks and _count_zh_display_len(out_chunks[-1]) + _count_zh_display_len(clause) <= max_chars:
                out_chunks[-1] = f"{out_chunks[-1]} {clause}"
            else:
                out_chunks.append(clause)
            continue
        # Sub-split overlong unpunctuated clause cleanly without splitting ASCII tokens
        tokens = re.findall(r"[A-Za-z0-9.%+-]+|[\u4e00-\u9fff]|[^\s]", clause)
        cur_buf = ""
        for tok in tokens:
            cand = cur_buf + tok
            if _count_zh_display_len(cand) > max_chars and cur_buf:
                out_chunks.append(cur_buf.strip())
                cur_buf = tok
            else:
                cur_buf = cand
        if cur_buf.strip():
            out_chunks.append(cur_buf.strip())
    return out_chunks


def _normalize_highlights_list(raw_highlights: Any) -> list[dict[str, Any]]:
    """Normalize highlights entries to [{word, style, occurrence?, startIdx?}] supporting legacy str and v2.1 dict items."""
    normalized: list[dict[str, Any]] = []
    if not isinstance(raw_highlights, list):
        return normalized
    for item in raw_highlights:
        if isinstance(item, str):
            w = item.strip()
            if w:
                normalized.append({"word": w, "style": "pop_yellow"})
        elif isinstance(item, dict):
            w = str(item.get("word") or item.get("text") or "").strip()
            style = str(item.get("style") or "pop_yellow").strip()
            if style not in ("pop_yellow", "pill_red", "pill_accent"):
                style = "pop_yellow"
            if w:
                entry: dict[str, Any] = {"word": w, "style": style}
                raw_occ = item.get("occurrence")
                if isinstance(raw_occ, int) and not isinstance(raw_occ, bool) and raw_occ >= 0:
                    entry["occurrence"] = raw_occ
                raw_si = item.get("startIdx")
                if isinstance(raw_si, int) and not isinstance(raw_si, bool) and raw_si >= 0:
                    entry["startIdx"] = raw_si
                normalized.append(entry)
    return normalized[:2]


def _extract_polyphone_mark_spans_in_zh(raw_narration: str, zh_text: str) -> list[tuple[int, int]]:
    """Locate {orig|...} polyphone annotation spans projected onto zh_text (exact substring match)."""
    if not raw_narration or "{" not in raw_narration or not zh_text:
        return []
    cleaned_raw = protect_tts_phrases(sanitize_tts_text(raw_narration))
    plain_chars: list[str] = []
    raw_spans: list[tuple[int, int]] = []
    cursor = 0
    last_end = 0
    for m in POLYPHONE_MARK_RE.finditer(cleaned_raw):
        plain = cleaned_raw[last_end : m.start()]
        plain_chars.append(plain)
        cursor += len(plain)
        orig = m.group(1)
        raw_spans.append((cursor, cursor + len(orig)))
        plain_chars.append(orig)
        cursor += len(orig)
        last_end = m.end()
    plain_chars.append(cleaned_raw[last_end:])
    full_plain = "".join(plain_chars)
    base = full_plain.find(zh_text)
    if base < 0:
        # 兼容字幕去除句中标点后的对齐映射
        zh_norm_chars = [(i, ch) for i, ch in enumerate(zh_text) if _ALIGN_KEEP_RE.match(ch)]
        raw_norm_chars = [(i, ch) for i, ch in enumerate(full_plain) if _ALIGN_KEEP_RE.match(ch)]
        zh_s = "".join(ch for _, ch in zh_norm_chars)
        raw_s = "".join(ch for _, ch in raw_norm_chars)
        norm_base = raw_s.find(zh_s) if zh_s else -1
        if norm_base < 0:
            return []
        raw_idx_to_zh: dict[int, int] = {}
        for off in range(len(zh_s)):
            raw_idx_to_zh[raw_norm_chars[norm_base + off][0]] = zh_norm_chars[off][0]
        projected: list[tuple[int, int]] = []
        for s_r, e_r in raw_spans:
            if s_r in raw_idx_to_zh and (e_r - 1) in raw_idx_to_zh:
                projected.append((raw_idx_to_zh[s_r], raw_idx_to_zh[e_r - 1] + 1))
        return projected
    base_end = base + len(zh_text)
    return [(s_r - base, e_r - base) for s_r, e_r in raw_spans if s_r >= base and e_r <= base_end]


def resolve_highlight_start_idx(
    zh_text: str,
    word: str,
    occupied: list[tuple[int, int]] | None = None,
    preferred_start_idx: int | None = None,
    occurrence: int | None = None,
    raw_narration: str = "",
    sub_char_spans: list[tuple[int, int]] | None = None,
    sub_expected_to_wb: list[int | None] | None = None,
) -> int:
    """Resolve the best word-boundary-aligned start index for a highlight substring (overlapping-safe)."""
    if not zh_text or not word:
        return -1

    all_positions: list[int] = []
    search_from = 0
    while search_from <= len(zh_text) - len(word):
        pos = zh_text.find(word, search_from)
        if pos < 0:
            break
        all_positions.append(pos)
        search_from = pos + 1
    if not all_positions:
        return -1

    occ_list = occupied or []

    def _is_free(pos: int) -> bool:
        end = pos + len(word)
        return not any(not (end <= s or pos >= e) for s, e in occ_list)

    valid_positions = [p for p in all_positions if _is_free(p)]
    if not valid_positions:
        return -1

    if preferred_start_idx is not None and preferred_start_idx in valid_positions:
        return preferred_start_idx
    if occurrence is not None and 0 <= occurrence < len(all_positions):
        occ_pos = all_positions[occurrence]
        if occ_pos in valid_positions:
            return occ_pos
    if len(valid_positions) == 1:
        return valid_positions[0]

    poly_spans = _extract_polyphone_mark_spans_in_zh(raw_narration, zh_text)
    poly_bounds: set[int] = set()
    for ps, pe in poly_spans:
        poly_bounds.add(ps)
        poly_bounds.add(pe)

    def _wb_id_at(char_pos: int) -> int | None:
        if not sub_char_spans or not sub_expected_to_wb or not (0 <= char_pos < len(sub_char_spans)):
            return None
        ns, ne = sub_char_spans[char_pos]
        for ni in range(ns, min(len(sub_expected_to_wb), ne)):
            if sub_expected_to_wb[ni] is not None:
                return sub_expected_to_wb[ni]
        return None

    is_redup_cjk = (
        len(word) == 2
        and word[0] == word[1]
        and bool(_ZH_HEAD_RE.match(word[0]))
    )

    best_pos = valid_positions[0]
    best_score = -10**9
    for pos in valid_positions:
        end = pos + len(word)
        score = 0

        # 1) raw_narration 多音字标记边界信号（如 字数{数|...}{数|...}）
        if poly_spans:
            aligned_start = pos in poly_bounds
            aligned_end = end in poly_bounds
            covers_marks = any(ps >= pos and pe <= end for ps, pe in poly_spans)
            splits_mark = any(ps < pos < pe or ps < end < pe for ps, pe in poly_spans)
            leaves_adj_mark = any(
                (pe == pos and any(ps2 >= pos and pe2 <= end for ps2, pe2 in poly_spans))
                or (ps == end and any(ps2 >= pos and pe2 <= end for ps2, pe2 in poly_spans))
                for ps, pe in poly_spans
            )
            if covers_marks and aligned_start and aligned_end and not leaves_adj_mark:
                score += 8
            elif aligned_start and aligned_end:
                score += 4
            if splits_mark:
                score -= 6
            # 恰好覆盖最后连续两个独立单字标音（典型叠字 {数}{数}）
            if any(ps == pos and pe == pos + 1 for ps, pe in poly_spans) and any(
                ps == pos + 1 and pe == end for ps, pe in poly_spans
            ):
                score += 8

        # 2) stable-ts 词元边界信号
        if sub_char_spans and sub_expected_to_wb:
            left_cur = _wb_id_at(pos)
            left_prev = _wb_id_at(pos - 1) if pos > 0 else None
            right_cur = _wb_id_at(end - 1)
            right_next = _wb_id_at(end) if end < len(zh_text) else None
            if left_cur is not None and (left_prev is None or left_prev != left_cur):
                score += 3
            if right_cur is not None and (right_next is None or right_next != right_cur):
                score += 3

        # 3) 中文 X + AAA 叠字结构消歧（如 "字数数数" 优先选末尾 [7, 9)）
        if is_redup_cjk:
            ch = word[0]
            if pos > 0 and _ZH_TAIL_RE.search(zh_text[pos - 1]) and end < len(zh_text) and zh_text[end] == ch:
                score -= 5
            if pos >= 2 and _ZH_TAIL_RE.search(zh_text[pos - 2]) and zh_text[pos - 1] == ch:
                score += 5

        if score > best_score:
            best_score = score
            best_pos = pos

    return best_pos


def _extract_highlight_timings(
    zh_text: str,
    raw_highlights: Any,
    scene_boundaries: list[dict[str, Any]],
    speech_offset_ms: int,
    sub_start_ms: int,
    sub_end_ms: int,
    normalize_numbers: bool = False,
    sub_char_spans: list[tuple[int, int]] | None = None,
    sub_expected_to_wb: list[int | None] | None = None,
    wb_times_precomputed: list[tuple[float, float]] | None = None,
    raw_narration: str = "",
) -> list[dict[str, Any]]:
    """Compute word-level trigger timestamps (30ms pre-roll) and disambiguated startIdx for subtitle highlights."""
    items = _normalize_highlights_list(raw_highlights)
    if not items or not zh_text:
        return []

    if wb_times_precomputed is not None:
        wb_times = wb_times_precomputed
        wb_stream = ""
    else:
        wb_stream, wb_times = _build_wb_timeline(scene_boundaries, normalize_numbers=normalize_numbers)
    if not wb_times:
        return []

    if sub_char_spans is not None and sub_expected_to_wb is not None:
        char_spans = sub_char_spans
        sub_to_wb = sub_expected_to_wb
    else:
        if not wb_stream:
            wb_stream, _ = _build_wb_timeline(scene_boundaries, normalize_numbers=normalize_numbers)
        sub_norm, char_spans = _build_norm_with_char_spans(zh_text, normalize_numbers=normalize_numbers)
        if not sub_norm:
            return []
        sub_to_wb = _map_stream_to_wb(sub_norm, wb_stream)

    results: list[dict[str, Any]] = []
    occupied: list[tuple[int, int]] = []
    for hl in items:
        word = hl["word"]
        idx = resolve_highlight_start_idx(
            zh_text=zh_text,
            word=word,
            occupied=occupied,
            preferred_start_idx=hl.get("startIdx"),
            occurrence=hl.get("occurrence"),
            raw_narration=raw_narration,
            sub_char_spans=char_spans,
            sub_expected_to_wb=sub_to_wb,
        )
        if idx < 0:
            # Silent degradation if highlight word does not match subtitle text
            continue
        end_char_idx = min(len(char_spans), idx + len(word))
        if end_char_idx <= idx:
            continue
        occupied.append((idx, end_char_idx))
        norm_indices: list[int] = []
        for pos in range(idx, end_char_idx):
            ns, ne = char_spans[pos]
            for ni in range(ns, min(len(sub_to_wb), ne)):
                norm_indices.append(ni)
        wb_hits = [sub_to_wb[ni] for ni in norm_indices if 0 <= ni < len(sub_to_wb) and sub_to_wb[ni] is not None]
        if not wb_hits:
            continue
        w_start = round(wb_times[wb_hits[0]][0]) + speech_offset_ms
        w_end = round(wb_times[wb_hits[-1]][1]) + speech_offset_ms
        w_start = max(sub_start_ms, min(sub_end_ms - 30, w_start))
        w_end = max(w_start + 30, min(sub_end_ms, w_end))
        results.append(
            {
                "word": word,
                "style": hl["style"],
                "startIdx": idx,
                "startMs": w_start,
                "endMs": w_end,
                "triggerAtMs": max(sub_start_ms, w_start - 30),
            }
        )
    return results


def _split_global_words_to_scenes(
    global_words: list[dict[str, Any]],
    scene_windows: list[dict[str, Any]],
) -> dict[int, list[dict[str, Any]]]:
    """Partition global stable-ts word timestamps into scene-relative boundaries by speech timeline windows."""
    per_scene: dict[int, list[dict[str, Any]]] = {i: [] for i in range(len(scene_windows))}
    if not global_words or not scene_windows:
        return per_scene

    for w in global_words:
        s_ms = float(w.get("offset_ms", w.get("start_ms", 0.0)))
        dur_ms = max(10.0, float(w.get("duration_ms", max(10.0, float(w.get("end_ms", s_ms)) - s_ms))))
        e_ms = s_ms + dur_ms
        mid_ms = 0.5 * (s_ms + e_ms)

        chosen_idx = 0
        best_dist = float("inf")
        for idx, win in enumerate(scene_windows):
            sp_start = float(win["speech_global_start_ms"])
            sp_end = float(win["speech_global_end_ms"])
            if sp_start - 80.0 <= mid_ms <= sp_end + 80.0:
                chosen_idx = idx
                best_dist = 0.0
                break
            dist = min(abs(mid_ms - sp_start), abs(mid_ms - sp_end))
            if dist < best_dist:
                best_dist = dist
                chosen_idx = idx

        win = scene_windows[chosen_idx]
        sp_start = float(win["speech_global_start_ms"])
        speech_len = max(20.0, float(win["speech_audio_ms"]))
        rel_start = max(0.0, min(speech_len - 10.0, s_ms - sp_start))
        rel_end = max(rel_start + 10.0, min(speech_len, e_ms - sp_start))
        per_scene[chosen_idx].append(
            {
                "text": str(w.get("text") or ""),
                "offset_ms": round(rel_start, 3),
                "duration_ms": round(max(10.0, rel_end - rel_start), 3),
                "probability": w.get("probability"),
            }
        )
    return per_scene


def _evaluate_low_confidence_mlx_scenes(
    raw_scene_records: list[dict[str, Any]],
    per_scene_boundaries: dict[int, list[dict[str, Any]]],
    min_avg_prob: float = 0.55,
    max_zero_ratio: float = 0.35,
    alignment_backend: str | None = "stable-ts+mlx_whisper",
) -> list[dict[str, Any]]:
    """Identify MLX-cloned scenes with low Whisper confidence, cross-clause slurs, or >=210ms mid-phrase splits."""
    flagged: list[dict[str, Any]] = []
    for s_idx, rec in enumerate(raw_scene_records):
        if rec.get("used_backend") != "mlx_clone":
            continue
        bounds = per_scene_boundaries.get(s_idx) or []
        probs = [float(b["probability"]) for b in bounds if b.get("probability") is not None]
        display_text = str(rec["ps"].get("display_text") or "")
        reasons: list[str] = []
        avg_prob = round(sum(probs) / len(probs), 3) if probs else 1.0
        low_ratio = round(sum(1 for p in probs if p < 0.25) / len(probs), 3) if probs else 0.0
        if len(probs) >= 3 and (avg_prob < min_avg_prob or low_ratio > max_zero_ratio):
            reasons.append("low_confidence")

        slurs = _detect_clause_slurs(
            scene_id=rec["ps"]["scene_id"],
            boundaries=bounds,
            display_text=display_text,
            alignment_backend=alignment_backend,
            vad_wav=rec.get("vad_wav"),
            min_gap_ms=75.0,
        )
        if slurs:
            reasons.append("clause_slur")

        splits = _detect_abnormal_char_pauses(
            scene_id=rec["ps"]["scene_id"],
            boundaries=bounds,
            display_text=display_text,
            alignment_backend=alignment_backend,
            vad_wav=rec.get("vad_wav"),
            threshold_ms=120.0,
            min_acoustic_valley_ms=100.0,
        )
        if splits:
            reasons.append("mid_phrase_split")

        if reasons:
            flagged.append(
                {
                    "idx": s_idx,
                    "scene_id": rec["ps"]["scene_id"],
                    "avg_prob": avg_prob,
                    "low_ratio": low_ratio,
                    "word_count": len(probs),
                    "reasons": reasons,
                    "slur_count": len(slurs),
                    "split_count": len(splits),
                    "split_clauses": ("clause_slur" in reasons or "mid_phrase_split" in reasons),
                }
            )
    # Prioritize clause slurs / mid-phrase splits and cap to <=2 scenes per pass to avoid 300s timeouts
    flagged.sort(
        key=lambda item: (
            0 if item.get("split_clauses") else 1,
            -int(item.get("slur_count") or 0),
            -int(item.get("split_count") or 0),
            float(item.get("avg_prob") or 1.0),
        )
    )
    return flagged[:2]


def _retry_low_confidence_mlx_scenes(
    flagged_scenes: list[dict[str, Any]],
    raw_scene_records: list[dict[str, Any]],
    cache_path: Path,
    tmp_dir: Path,
    ref_audio_path: str | Path | None = None,
    ref_text_path: str | Path | None = None,
    mlx_speed: float = DEFAULT_MLX_SPEED,
    mlx_atempo: float = DEFAULT_MLX_ATEMPO,
    retry_steps: int = 28,
) -> list[dict[str, Any]]:
    """Re-synthesize only low-confidence MLX scenes once with higher diffusion steps & fresh seed."""
    if not flagged_scenes:
        return []
    ref_info = _resolve_voice_ref(ref_audio_path, ref_text_path)
    if ref_info is None:
        return []
    ref_wav, ref_text, ref_hash = ref_info

    retry_items: list[dict[str, Any]] = []
    for f_item in flagged_scenes:
        s_idx = int(f_item["idx"])
        rec = raw_scene_records[s_idx]
        ps = rec["ps"]
        hkey = rec["hash_key"]
        mp3_cache = cache_path / f"{hkey}.mp3"
        retry_items.append(
            {
                "idx": s_idx,
                "scene_id": ps["scene_id"],
                "text": sanitize_tts_text(ps["tts_text"]),
                "out_mp3": str(mp3_cache),
                "steps": retry_steps,
                "seed": 42 + s_idx,
                "split_clauses": bool(f_item.get("split_clauses")),
                "reason": f_item,
            }
        )

    manifest_path = tmp_dir / "mlx_tts_retry_manifest.json"
    out_json_path = tmp_dir / "mlx_tts_retry_result.json"
    manifest_path.write_text(
        json.dumps(
            {
                "ref_audio": str(ref_wav),
                "ref_text": ref_text,
                "speed": mlx_speed,
                "atempo": mlx_atempo,
                "steps": retry_steps,
                "items": [
                    {
                        "scene_id": it["scene_id"],
                        "text": it["text"],
                        "out_mp3": it["out_mp3"],
                        "steps": it["steps"],
                        "seed": it["seed"],
                        "split_clauses": it["split_clauses"],
                    }
                    for it in retry_items
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"[MLX RETRY]     re-synthesizing {len(retry_items)} low-confidence scene(s) with steps={retry_steps}: "
        f"{[it['scene_id'] for it in retry_items]}"
    )
    try:
        proc = subprocess.run(
            [
                str(DEFAULT_MLX_PYTHON),
                str(DEFAULT_MLX_WORKER),
                "batch-tts",
                "--manifest",
                str(manifest_path),
                "--out-json",
                str(out_json_path),
            ],
            capture_output=True,
            text=True,
            timeout=360,
        )
        if proc.returncode != 0 or not out_json_path.is_file():
            err_tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            print(f"[WARN] MLX low-confidence retry failed ({err_tail}); keeping initial synthesis.", file=sys.stderr)
            return []
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] MLX low-confidence retry exception ({exc}); keeping initial synthesis.", file=sys.stderr)
        return []

    retried: list[dict[str, Any]] = []
    for it in retry_items:
        s_idx = it["idx"]
        rec = raw_scene_records[s_idx]
        mp3_p = Path(it["out_mp3"])
        if not mp3_p.is_file() or mp3_p.stat().st_size == 0:
            continue
        raw_wav = rec.get("raw_wav")
        if isinstance(raw_wav, Path):
            rec["raw_frames"] = _decode_audio_to_wav(mp3_p, raw_wav)
        json_p = cache_path / f"{rec['hash_key']}.json"
        if json_p.is_file():
            try:
                meta = json.loads(json_p.read_text(encoding="utf-8"))
                meta["retried_steps"] = retry_steps
                meta["retried_seed"] = it["seed"]
                meta["ref_hash"] = ref_hash
                json_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                pass
        retried.append(
            {
                "idx": s_idx,
                "scene_id": it["scene_id"],
                "steps": retry_steps,
                "seed": it["seed"],
                "before": it["reason"],
            }
        )
    return retried


def _rescale_fallback_boundaries(
    fallback_bounds: list[dict[str, Any]],
    raw_frames: int,
    post_vad_audio_ms: float,
) -> list[dict[str, Any]]:
    """Proportionally rescale pre-VAD Edge TTS WordBoundary timestamps onto post-VAD scene speech duration."""
    if not fallback_bounds:
        return []
    max_bound_end = max(
        (float(b.get("offset_ms", 0.0)) + float(b.get("duration_ms", 0.0)) for b in fallback_bounds),
        default=0.0,
    )
    raw_ms = max(1.0, (raw_frames * 1000.0 / SAMPLE_RATE) if raw_frames > 0 else max_bound_end, max_bound_end)
    target_ms = max(20.0, float(post_vad_audio_ms))
    ratio = target_ms / raw_ms
    scaled: list[dict[str, Any]] = []
    for b in fallback_bounds:
        txt = str(b.get("text") or "")
        if not txt:
            continue
        s_ms = max(0.0, min(target_ms - 10.0, float(b.get("offset_ms", 0.0)) * ratio))
        d_ms = max(10.0, min(target_ms - s_ms, float(b.get("duration_ms", 10.0)) * ratio))
        scaled.append(
            {
                "text": txt,
                "offset_ms": round(s_ms, 3),
                "duration_ms": round(d_ms, 3),
            }
        )
    return scaled


def _measure_acoustic_valley_ms(
    wav_path: Path,
    win_start_ms: float,
    win_end_ms: float,
    rms_thresh: float = 730.0,
) -> float | None:
    """Measure the longest contiguous quiet valley (10ms RMS < ~-33 dBFS) inside a PCM16 WAV window."""
    if not wav_path or not wav_path.is_file():
        return None
    try:
        with wave.open(str(wav_path), "rb") as wf:
            if wf.getsampwidth() != 2:
                return None
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            n_frames = wf.getnframes()
            if sr <= 0 or n_frames <= 0:
                return None
            s_frame = max(0, min(n_frames, int(round(win_start_ms * sr / 1000.0))))
            e_frame = max(s_frame, min(n_frames, int(round(win_end_ms * sr / 1000.0))))
            if e_frame <= s_frame:
                return 0.0
            wf.setpos(s_frame)
            raw = wf.readframes(e_frame - s_frame)
        samples = array("h")
        samples.frombytes(raw)
        hop = max(1, int(round(0.010 * sr)))
        total_frames = len(samples) // max(1, n_ch)
        max_run_hops = 0
        cur_run_hops = 0
        for f0 in range(0, total_frames - hop + 1, hop):
            acc = 0.0
            count = hop * n_ch
            base = f0 * n_ch
            for k in range(base, base + count):
                v = float(samples[k])
                acc += v * v
            rms = math.sqrt(acc / max(1, count))
            if rms < rms_thresh:
                cur_run_hops += 1
                if cur_run_hops > max_run_hops:
                    max_run_hops = cur_run_hops
            else:
                cur_run_hops = 0
        return round(max_run_hops * (hop * 1000.0 / sr), 1)
    except (OSError, wave.Error, EOFError):
        return None


def _detect_clause_slurs(
    scene_id: str,
    boundaries: list[dict[str, Any]],
    display_text: str,
    alignment_backend: str | None,
    vad_wav: Path | None = None,
    scene_start_ms: int = 0,
    speech_offset_ms: int = 0,
    min_gap_ms: float = 75.0,
) -> list[dict[str, Any]]:
    """Detect swallowed clause punctuation (comma/period gap < min_gap_ms in both alignment and acoustic RMS)."""
    if alignment_backend != "stable-ts+mlx_whisper" or len(boundaries) < 2 or not display_text:
        return []

    ref_text = protect_tts_phrases(normalize_zh_numbers_for_tts(_SSML_BREAK_RE.sub("，", display_text))).strip()
    ref_alnum = [(m.group(0).lower(), m.start()) for m in re.finditer(r"[\u4e00-\u9fffA-Za-z0-9]", ref_text)]
    if len(ref_alnum) < 2:
        return []
    ref_stream = "".join(ch for ch, _ in ref_alnum)

    tok_stream_parts: list[str] = []
    tok_ranges: list[tuple[int, int]] = []
    cursor = 0
    for b in boundaries:
        raw_tok = str(b.get("text") or "").strip()
        alnum = "".join(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", raw_tok)).lower()
        tok_ranges.append((cursor, cursor + len(alnum)))
        if alnum:
            tok_stream_parts.append(alnum)
        cursor += len(alnum)

    tok_stream = "".join(tok_stream_parts)
    if not tok_stream:
        return []
    tok_to_ref = _map_stream_to_wb(tok_stream, ref_stream)

    warnings_out: list[dict[str, Any]] = []
    for i in range(1, len(boundaries)):
        prev_tok = boundaries[i - 1]
        curr_tok = boundaries[i]
        p_rng = tok_ranges[i - 1]
        c_rng = tok_ranges[i]
        if p_rng[1] <= p_rng[0] or c_rng[1] <= c_rng[0]:
            continue
        left_ref_idx = tok_to_ref[p_rng[1] - 1]
        right_ref_idx = tok_to_ref[c_rng[0]]
        if left_ref_idx is None or right_ref_idx is None or right_ref_idx <= left_ref_idx:
            continue

        pos_l = ref_alnum[left_ref_idx][1]
        pos_r = ref_alnum[right_ref_idx][1]
        between = ref_text[pos_l + 1 : pos_r]
        m_punct = _CLAUSE_SLUR_PUNCT_RE.search(between)
        if not m_punct:
            continue
        punct = m_punct.group(0)

        prev_end_ms = float(prev_tok.get("offset_ms", 0.0)) + float(prev_tok.get("duration_ms", 0.0))
        curr_start_ms = float(curr_tok.get("offset_ms", 0.0))
        aligned_gap_ms = round(curr_start_ms - prev_end_ms, 1)
        if aligned_gap_ms >= min_gap_ms:
            continue

        acoustic_valley_ms = _measure_acoustic_valley_ms(
            vad_wav,
            max(0.0, prev_end_ms - 90.0),
            curr_start_ms + 90.0,
        ) if vad_wav is not None else None
        if acoustic_valley_ms is not None and acoustic_valley_ms >= min_gap_ms:
            continue

        ctx_start = max(0, pos_l - 4)
        ctx_end = min(len(ref_text), pos_r + 5)
        left_ctx = ref_text[ctx_start : pos_l + 1]
        right_ctx = ref_text[pos_r:ctx_end]
        global_at_ms = max(0, round(scene_start_ms + speech_offset_ms + prev_end_ms))

        print(
            f"[audio_engine SLUR WARN] {scene_id}: 跨句标点粘连 '{punct}' "
            f"(aligned={aligned_gap_ms:.0f}ms, valley={acoustic_valley_ms if acoustic_valley_ms is not None else 'n/a'}ms < {min_gap_ms:.0f}ms) "
            f"@ {global_at_ms}ms — 「{left_ctx}{punct}{right_ctx}」",
            file=sys.stderr,
        )
        warnings_out.append(
            {
                "scene_id": scene_id,
                "punct": punct,
                "left_context": left_ctx,
                "right_context": right_ctx,
                "aligned_gap_ms": aligned_gap_ms,
                "acoustic_valley_ms": acoustic_valley_ms,
                "global_at_ms": global_at_ms,
            }
        )

    return warnings_out


def _detect_abnormal_char_pauses(
    scene_id: str,
    boundaries: list[dict[str, Any]],
    display_text: str,
    alignment_backend: str | None,
    vad_wav: Path | None = None,
    scene_start_ms: int = 0,
    speech_offset_ms: int = 0,
    threshold_ms: float = ABNORMAL_CHAR_PAUSE_WARN_MS,
    min_acoustic_valley_ms: float = 100.0,
) -> list[dict[str, Any]]:
    """Detect non-punctuation pauses (>120ms Hanzi-Hanzi, >140ms Hanzi-ASCII) using stable-ts word boundaries."""
    if alignment_backend != "stable-ts+mlx_whisper" or len(boundaries) < 2 or not display_text:
        return []

    ref_text = protect_tts_phrases(normalize_zh_numbers_for_tts(_SSML_BREAK_RE.sub("，", display_text))).strip()
    ref_alnum = [(m.group(0).lower(), m.start()) for m in re.finditer(r"[\u4e00-\u9fffA-Za-z0-9]", ref_text)]
    if len(ref_alnum) < 2:
        return []
    ref_stream = "".join(ch for ch, _ in ref_alnum)

    tok_stream_parts: list[str] = []
    tok_ranges: list[tuple[int, int]] = []
    cursor = 0
    for b in boundaries:
        raw_tok = str(b.get("text") or "").strip()
        alnum = "".join(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", raw_tok)).lower()
        tok_ranges.append((cursor, cursor + len(alnum)))
        if alnum:
            tok_stream_parts.append(alnum)
        cursor += len(alnum)

    tok_stream = "".join(tok_stream_parts)
    if not tok_stream:
        return []
    tok_to_ref = _map_stream_to_wb(tok_stream, ref_stream)

    warnings_out: list[dict[str, Any]] = []
    for i in range(1, len(boundaries)):
        prev_tok = boundaries[i - 1]
        curr_tok = boundaries[i]
        prev_raw = str(prev_tok.get("text") or "").strip()
        curr_raw = str(curr_tok.get("text") or "").strip()
        if not prev_raw or not curr_raw:
            continue
        if _PAUSE_TRAIL_PUNCT_RE.search(prev_raw) or _PAUSE_LEAD_PUNCT_RE.search(curr_raw):
            continue
        if not _ALNUM_TAIL_RE.search(prev_raw) or not _ALNUM_HEAD_RE.search(curr_raw):
            continue
        is_zh_zh = bool(_ZH_TAIL_RE.search(prev_raw) and _ZH_HEAD_RE.search(curr_raw))
        has_any_zh = bool(_HAS_ZH_RE.search(prev_raw) or _HAS_ZH_RE.search(curr_raw))
        if not has_any_zh:
            continue
        eff_threshold = threshold_ms if is_zh_zh else max(threshold_ms, 200.0)

        prev_end_ms = float(prev_tok.get("offset_ms", 0.0)) + float(prev_tok.get("duration_ms", 0.0))
        curr_start_ms = float(curr_tok.get("offset_ms", 0.0))
        gap_ms = round(curr_start_ms - prev_end_ms, 1)
        if gap_ms <= eff_threshold:
            continue

        p_rng = tok_ranges[i - 1]
        c_rng = tok_ranges[i]
        if p_rng[1] <= p_rng[0] or c_rng[1] <= c_rng[0]:
            continue
        left_ref_idx = tok_to_ref[p_rng[1] - 1]
        right_ref_idx = tok_to_ref[c_rng[0]]
        if left_ref_idx is None or right_ref_idx is None or right_ref_idx <= left_ref_idx:
            continue

        pos_l = ref_alnum[left_ref_idx][1]
        pos_r = ref_alnum[right_ref_idx][1]
        # 使用不含普通空格的真实标点正则，避免漏检 "贴进 WPS" 这类被插空格的中英词边界
        if _PAUSE_BETWEEN_REAL_PUNCT_RE.search(ref_text[pos_l + 1 : pos_r]):
            continue

        acoustic_valley_ms = (
            _measure_acoustic_valley_ms(
                vad_wav,
                max(0.0, prev_end_ms - 60.0),
                curr_start_ms + 60.0,
            )
            if vad_wav is not None and vad_wav.is_file()
            else None
        )
        # 抑制音译词（如达不溜P S）引发的 stable-ts 伪拉伸：声学波形实际连续无静音谷值时跳过
        if acoustic_valley_ms is not None and acoustic_valley_ms < min_acoustic_valley_ms:
            continue

        ch_l, ch_r = prev_raw[-1], curr_raw[0]
        ctx_start = pos_l
        while ctx_start > 0 and (pos_l - ctx_start) < 3 and not _CLAUSE_STOP_RE.match(ref_text[ctx_start - 1]):
            ctx_start -= 1
        ctx_end = pos_r + 1
        while ctx_end < len(ref_text) and (ctx_end - pos_r) < 4 and not _CLAUSE_STOP_RE.match(ref_text[ctx_end]):
            ctx_end += 1

        left_ctx = ref_text[ctx_start : pos_l + 1]
        right_ctx = ref_text[pos_r:ctx_end]
        marked_context = f"{left_ctx}|{right_ctx}"
        scene_at_ms = max(0, round(prev_end_ms + speech_offset_ms))
        global_at_ms = max(0, round(scene_start_ms + speech_offset_ms + prev_end_ms))

        valley_note = f", valley={acoustic_valley_ms:.0f}ms" if acoustic_valley_ms is not None else ""
        print(
            f"[audio_engine PAUSE WARN] {scene_id}: 非标点相邻异常停顿 {gap_ms:.0f}ms "
            f"(>{eff_threshold:.0f}ms{valley_note}) @ {global_at_ms}ms — 词语定位「{marked_context}」('{prev_raw}'→'{curr_raw}')",
            file=sys.stderr,
        )
        warn_entry: dict[str, Any] = {
            "scene_id": scene_id,
            "left_char": ch_l,
            "right_char": ch_r,
            "left_token": prev_raw,
            "right_token": curr_raw,
            "word_context": marked_context,
            "clause_snippet": f"{left_ctx}{right_ctx}",
            "gap_ms": gap_ms,
            "scene_at_ms": scene_at_ms,
            "global_at_ms": global_at_ms,
        }
        if acoustic_valley_ms is not None:
            warn_entry["acoustic_valley_ms"] = acoustic_valley_ms
        warnings_out.append(warn_entry)

    return warnings_out


def _prepare_scene_subtitles_max14(
    raw_subs: list[dict[str, Any]],
    display_text: str,
) -> list[dict[str, Any]]:
    """Ensure every subtitle line is <= 14 Chinese chars (splitting or auto-chunking if empty/overlong)."""
    if not raw_subs:
        chunks = _split_zh_to_max_chars(display_text, max_chars=MAX_ZH_SUBTITLE_LINE_CHARS)
        return [{"zh": c, "en": "", "highlights": []} for c in chunks]

    normalized: list[dict[str, Any]] = []
    for sub in raw_subs:
        if not isinstance(sub, dict):
            continue
        zh_raw = str(sub.get("zh") or "")
        en_raw = str(sub.get("en") or "")
        highlights = _normalize_highlights_list(sub.get("highlights") or [])
        chunks = _split_zh_to_max_chars(zh_raw, max_chars=MAX_ZH_SUBTITLE_LINE_CHARS)
        if len(chunks) <= 1:
            copied = dict(sub)
            copied["zh"] = chunks[0] if chunks else clean_zh(zh_raw)
            normalized.append(copied)
        else:
            # Distribute highlights to matching split chunk and apportion English text cleanly
            en_words = clean_en(en_raw).split()
            total_zh = max(1, sum(_count_zh_display_len(c) for c in chunks))
            en_cursor = 0
            for c_idx, chunk in enumerate(chunks):
                chunk_hl = [
                    h if isinstance(sub.get("highlights", [None])[0], dict) else h["word"]
                    for h in highlights
                    if h["word"] in chunk
                ]
                if c_idx == len(chunks) - 1:
                    chunk_en = " ".join(en_words[en_cursor:])
                else:
                    take = max(1, round(len(en_words) * _count_zh_display_len(chunk) / total_zh)) if en_words else 0
                    chunk_en = " ".join(en_words[en_cursor : en_cursor + take])
                    en_cursor += take
                normalized.append(
                    {
                        "zh": chunk,
                        "en": clean_en(chunk_en),
                        "highlights": chunk_hl,
                    }
                )
    return normalized


def _align_lines_to_boundaries(
    line_norms: list[str],
    boundaries: list[dict[str, Any]],
    scene_audio_ms: float,
    normalize_numbers: bool = False,
) -> list[tuple[float, float]]:
    """Map each scene line to (start_ms, speech_end_ms) relative to scene start."""
    n_lines = len(line_norms)
    if n_lines == 0:
        return []

    wb_stream, wb_times = _build_wb_timeline(boundaries, normalize_numbers=normalize_numbers)
    if not wb_times:
        # Fallback: proportional split across scene duration
        weights = [max(1, len(s)) for s in line_norms]
        total_w = sum(weights)
        spans: list[tuple[float, float]] = []
        cur = 0.0
        for w in weights:
            dur = scene_audio_ms * (w / total_w)
            spans.append((cur, cur + dur))
            cur += dur
        return spans

    expected_stream = "".join(line_norms)
    expected_to_wb = _map_stream_to_wb(expected_stream, wb_stream)

    # Compute per-line spans from mapped indices
    spans = []
    char_cursor = 0
    prev_end = wb_times[0][0]
    for idx, norm in enumerate(line_norms):
        seg_len = len(norm)
        if seg_len == 0:
            spans.append((prev_end, min(scene_audio_ms, prev_end + 250.0)))
            prev_end = spans[-1][1]
            continue

        mapped = [
            expected_to_wb[p]
            for p in range(char_cursor, char_cursor + seg_len)
            if expected_to_wb[p] is not None
        ]
        char_cursor += seg_len

        if mapped:
            s_ms = wb_times[mapped[0]][0]
            e_ms = wb_times[mapped[-1]][1]
        else:
            # Interpolate smoothly from remaining duration
            rem_lines = max(1, n_lines - idx)
            rem_ms = max(100.0, scene_audio_ms - prev_end)
            s_ms = prev_end
            e_ms = min(scene_audio_ms, s_ms + rem_ms / rem_lines)

        s_ms = max(prev_end if idx > 0 else 0.0, s_ms)
        e_ms = max(s_ms + 80.0, e_ms)
        spans.append((s_ms, e_ms))
        prev_end = e_ms

    return spans


def _find_nth_substring(text: str, sub: str, occurrence: int = 0) -> int:
    """Find the Nth (0-indexed) occurrence of sub in text, falling back to first if fewer exist."""
    if not sub:
        return -1
    start = 0
    found = -1
    for step in range(max(0, occurrence) + 1):
        idx = text.find(sub, start)
        if idx < 0:
            break
        found = idx
        start = idx + max(1, len(sub))
    return found


def _locate_keyword_at_ms(
    trigger_keyword: str,
    raw_narration: str,
    display_text: str,
    tts_text: str,
    display_to_tts_spans: list[tuple[int, int]],
    tts_norm: str,
    tts_char_to_norm: list[int | None],
    tts_to_wb: list[int | None],
    wb_stream: str,
    wb_times: list[tuple[float, float]],
    speech_duration_ms: float,
    occurrence: int = 0,
) -> int:
    """Locate scene-relative start millisecond of triggerKeyword via WordBoundary alignment."""
    max_ms = max(0, round(speech_duration_ms))
    if not wb_times:
        d_idx = _find_nth_substring(display_text, strip_polyphone_marks(trigger_keyword), occurrence)
        if d_idx >= 0 and display_text:
            return min(max_ms, round(speech_duration_ms * d_idx / len(display_text)))
        return min(max_ms, round(speech_duration_ms * 0.5))

    display_kw = strip_polyphone_marks(trigger_keyword).strip()
    norm_indices: list[int] = []

    d_idx = _find_nth_substring(display_text, display_kw, occurrence)
    if d_idx >= 0 and display_to_tts_spans:
        d_end = min(len(display_to_tts_spans), d_idx + len(display_kw))
        t_start = display_to_tts_spans[d_idx][0]
        t_end = display_to_tts_spans[d_end - 1][1]
        norm_indices = [
            tts_char_to_norm[p]
            for p in range(t_start, min(len(tts_char_to_norm), t_end))
            if tts_char_to_norm[p] is not None
        ]
    else:
        raw_idx = _find_nth_substring(raw_narration, trigger_keyword, occurrence)
        tts_kw = render_tts_text(trigger_keyword).strip()
        t_idx = _find_nth_substring(tts_text, tts_kw, occurrence) if raw_idx >= 0 else -1
        if t_idx >= 0:
            norm_indices = [
                tts_char_to_norm[p]
                for p in range(t_idx, min(len(tts_char_to_norm), t_idx + len(tts_kw)))
                if tts_char_to_norm[p] is not None
            ]

    if not norm_indices:
        kw_norm = _normalize_for_align(display_kw or trigger_keyword)
        if kw_norm:
            n_idx = _find_nth_substring(tts_norm, kw_norm, occurrence)
            if n_idx >= 0:
                norm_indices = list(range(n_idx, n_idx + len(kw_norm)))
            else:
                wb_idx = _find_nth_substring(wb_stream, kw_norm, occurrence)
                if wb_idx >= 0:
                    return max(0, min(max_ms, round(wb_times[wb_idx][0])))
                sm = difflib.SequenceMatcher(None, kw_norm, tts_norm, autojunk=False)
                best = sm.find_longest_match(0, len(kw_norm), 0, len(tts_norm))
                if best.size > 0:
                    norm_indices = list(range(best.b, best.b + best.size))

    if norm_indices:
        for ni in norm_indices:
            wb_pos = tts_to_wb[ni]
            if wb_pos is not None:
                return max(0, min(max_ms, round(wb_times[wb_pos][0])))

        # Interpolate between nearest mapped left & right neighbors in tts_norm
        anchor = norm_indices[0]
        left_i = next((i for i in range(anchor - 1, -1, -1) if tts_to_wb[i] is not None), None)
        right_i = next(
            (i for i in range(anchor + 1, len(tts_to_wb)) if tts_to_wb[i] is not None),
            None,
        )
        t_left = wb_times[tts_to_wb[left_i]][1] if left_i is not None else 0.0
        t_right = wb_times[tts_to_wb[right_i]][0] if right_i is not None else speech_duration_ms
        idx_l = left_i if left_i is not None else 0
        idx_r = right_i if right_i is not None else max(1, len(tts_to_wb))
        frac = (anchor - idx_l) / max(1, idx_r - idx_l)
        est = t_left + (t_right - t_left) * max(0.0, min(1.0, frac))
        return max(0, min(max_ms, round(est)))

    print(
        f"[WARN] triggerKeyword {trigger_keyword!r} not found in narration; falling back to midpoint",
        file=sys.stderr,
    )
    return max(0, min(max_ms, round(speech_duration_ms * 0.5)))


def synthesize_scenes_cached(
    scenes: list[dict[str, Any]],
    out_dir: str | Path,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    intro_ms: int = DEFAULT_INTRO_MS,
    default_pause_after_ms: int = DEFAULT_PAUSE_AFTER_MS,
    fps: int = DEFAULT_FPS,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    sfx_dir: str | Path = DEFAULT_SFX_DIR,
    tts_backend: str | None = None,
    ref_audio_path: str | Path | None = None,
    ref_text_path: str | Path | None = None,
    mlx_speed: float = DEFAULT_MLX_SPEED,
    mlx_atempo: float = DEFAULT_MLX_ATEMPO,
    doubao_voice: str | None = None,
    doubao_speed: float | None = None,
) -> dict[str, Any]:
    """Whole-scene TTS -> silero-vad trim + 15ms afade + loudnorm (-14 LUFS) -> stable-ts forced align on final track."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    cache_path = Path(cache_dir)
    cache_path.mkdir(parents=True, exist_ok=True)
    sfx_root = Path(sfx_dir)
    if not sfx_root.exists() and FALLBACK_SFX_DIR.exists():
        sfx_root = FALLBACK_SFX_DIR

    eff_backend = _resolve_tts_backend(tts_backend)
    eff_doubao_speed = _resolve_doubao_speed(doubao_voice, cli_speed=doubao_speed)
    voice_track_path = out_path / "voice_track.wav"
    meta_path = out_path / "voice_meta.json"

    intro_frames = round(intro_ms * SAMPLE_RATE / 1000.0)
    cache_hits = 0
    cache_misses = 0
    total_spoken_chars = 0
    backends_used: set[str] = set()

    with tempfile.TemporaryDirectory(prefix="audio_engine_tts_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)

        prepped_scenes: list[dict[str, Any]] = []
        mlx_specs: list[tuple[int, str, str]] = []
        phrase_warnings: list[dict[str, Any]] = []
        total_scene_count = len(scenes)
        scene_chapters = _extract_scene_chapters(scenes)
        has_explicit_chapters = any(bool(ch) for ch in scene_chapters)
        for s_idx, scene in enumerate(scenes):
            scene_id = str(scene.get("id") or f"scene_{s_idx + 1}")
            visual_type = str(scene.get("visualType") or "")
            raw_pause_val = scene.get("pauseAfterMs")
            raw_pause = int(raw_pause_val if raw_pause_val is not None else default_pause_after_ms)
            is_final_scene = s_idx == total_scene_count - 1
            is_cross_chapter = bool(
                has_explicit_chapters
                and not is_final_scene
                and scene_chapters[s_idx] != scene_chapters[s_idx + 1]
            )
            pause_after_ms, pause_tier = _resolve_tier_scene_pause(
                raw_pause_ms=raw_pause if raw_pause_val is not None else None,
                pause_before_ms=0,
                is_final=is_final_scene,
                is_cross_chapter=is_cross_chapter,
                has_explicit_chapters=has_explicit_chapters,
            )
            raw_lines = scene.get("lines") or []
            tts_pieces: list[str] = []
            display_pieces: list[str] = []
            prepared_lines: list[dict[str, Any]] = []
            for l_item in raw_lines:
                raw_text = str(l_item.get("raw") or "")
                en_raw = str(l_item.get("en") or "")
                highlights = list(l_item.get("highlights") or [])

                tts_piece = render_tts_text(raw_text).strip()
                zh_display = clean_zh(raw_text)
                en_display = clean_en(en_raw)

                tts_pieces.append(tts_piece)
                display_pieces.append(strip_polyphone_marks(raw_text).strip())
                total_spoken_chars += _count_spoken_units(raw_text)

                if _count_zh_display_len(zh_display) <= MAX_ZH_SUBTITLE_LINE_CHARS:
                    prepared_lines.append(
                        {
                            "raw": raw_text,
                            "zh": zh_display,
                            "en": en_display,
                            "tts": tts_piece,
                            "highlights": highlights,
                        }
                    )
                else:
                    split_subs = _prepare_scene_subtitles_max14(
                        [{"zh": zh_display, "en": en_display, "highlights": highlights}],
                        zh_display,
                    )
                    for sub_chunk in split_subs:
                        chunk_zh = str(sub_chunk.get("zh") or "")
                        prepared_lines.append(
                            {
                                "raw": chunk_zh,
                                "zh": chunk_zh,
                                "en": clean_en(str(sub_chunk.get("en") or "")),
                                "tts": render_tts_text(chunk_zh).strip(),
                                "highlights": list(sub_chunk.get("highlights") or []),
                            }
                        )

            raw_scene_tts = _join_scene_tts_lines(tts_pieces)
            scene_tts_text, sent_warn = _ensure_complete_sentence_tts(raw_scene_tts)
            if sent_warn:
                phrase_warnings.append({"scene_id": scene_id, "issues": [sent_warn]})
                print(f"[audio_engine WARN] {scene_id}: {sent_warn}", file=sys.stderr)
            scene_display_text = _join_scene_tts_lines(display_pieces) or raw_scene_tts
            line_norms_raw: list[str] = []
            line_norms_num: list[str] = []
            line_spans_raw: list[list[tuple[int, int]]] = []
            line_spans_num: list[list[tuple[int, int]]] = []
            for p in prepared_lines:
                nr, sr = _build_norm_with_char_spans(p["zh"], normalize_numbers=False)
                nn, sn = _build_norm_with_char_spans(p["zh"], normalize_numbers=True)
                line_norms_raw.append(nr)
                line_spans_raw.append(sr)
                line_norms_num.append(nn)
                line_spans_num.append(sn)
            prepped_scenes.append(
                {
                    "scene": scene,
                    "scene_id": scene_id,
                    "chapter": scene_chapters[s_idx],
                    "pause_tier": pause_tier,
                    "entered_new_chapter": bool(
                        has_explicit_chapters and s_idx > 0 and scene_chapters[s_idx] != scene_chapters[s_idx - 1]
                    ),
                    "visual_type": visual_type,
                    "pause_after_ms": pause_after_ms,
                    "line_norms_raw": line_norms_raw,
                    "line_norms_num": line_norms_num,
                    "line_spans_raw": line_spans_raw,
                    "line_spans_num": line_spans_num,
                    "prepared_lines": prepared_lines,
                    "scene_tts_text": scene_tts_text,
                    "scene_display_text": scene_display_text,
                }
            )
            mlx_specs.append((s_idx, scene_id, scene_tts_text))

        # Step 2: Whole-scene TTS synthesis
        doubao_specs = [(s_idx, ps["scene_id"], ps["scene_display_text"]) for s_idx, ps in enumerate(prepped_scenes)]
        doubao_key_map, doubao_stats = _prepare_doubao_scene_cache(
            scene_specs=doubao_specs,
            cache_path=cache_path,
            backend=eff_backend,
            doubao_voice=doubao_voice,
            doubao_speed=eff_doubao_speed,
        )
        fallback_mlx_specs = [sp for sp in mlx_specs if sp[0] not in doubao_key_map]
        mlx_backend_for_remaining = (
            "mlx_clone" if (eff_backend == "doubao_tts" and fallback_mlx_specs) else eff_backend
        )
        mlx_key_map, mlx_stats = _prepare_mlx_scene_cache(
            scene_specs=fallback_mlx_specs,
            cache_path=cache_path,
            tmp_dir=tmp_dir,
            backend=mlx_backend_for_remaining,
            ref_audio_path=ref_audio_path,
            ref_text_path=ref_text_path,
            mlx_speed=mlx_speed,
            mlx_atempo=mlx_atempo,
        )
        if eff_backend == "doubao_tts":
            mlx_stats["doubao_stats"] = doubao_stats
            if doubao_stats.get("active_backend") == "doubao_tts":
                mlx_stats["active_backend"] = "doubao_tts"
                mlx_stats["tts_elapsed_sec"] = doubao_stats.get("tts_elapsed_sec", 0.0)
        preferred_key_map = {**mlx_key_map, **doubao_key_map}
        fresh_idxs = set(mlx_stats.get("newly_synthesized_indices") or []) | set(
            doubao_stats.get("newly_synthesized_indices") or []
        )
        vad_specs: list[tuple[str, Path, Path]] = []
        raw_scene_records: list[dict[str, Any]] = []
        for s_idx, ps in enumerate(prepped_scenes):
            scene_wav, _raw_frames, fallback_bounds, hash_key, cached, used_backend = _synthesize_or_load_cached_scene_tts(
                scene_id=ps["scene_id"],
                scene_tts_text=ps["scene_tts_text"],
                voice=voice,
                rate=rate,
                cache_path=cache_path,
                tmp_dir=tmp_dir,
                tmp_stem=f"{s_idx:03d}",
                preferred_hash_key=preferred_key_map.get(s_idx),
            )
            if s_idx in fresh_idxs:
                cached = False
            backends_used.add(used_backend)
            if cached:
                cache_hits += 1
            else:
                cache_misses += 1

            vad_wav = tmp_dir / f"{s_idx:03d}_{hash_key}_vad.wav"
            faded_wav = tmp_dir / f"{s_idx:03d}_{hash_key}_faded.wav"
            vad_specs.append((ps["scene_id"], scene_wav, vad_wav))
            raw_scene_records.append(
                {
                    "ps": ps,
                    "raw_frames": _raw_frames,
                    "hash_key": hash_key,
                    "cached": cached,
                    "used_backend": used_backend,
                    "fallback_bounds": fallback_bounds,
                    "vad_wav": vad_wav,
                    "faded_wav": faded_wav,
                }
            )

        # Step 3a: silero-vad silence compression + 15ms afade
        vad_results, vad_elapsed = _run_silero_vad_trim_batch(vad_specs, tmp_dir)
        mlx_stats["vad_elapsed_sec"] = vad_elapsed

        cur_frames = intro_frames
        pcm_segments: list[bytes] = (
            [b"\x00" * (intro_frames * CHANNELS * SAMPLE_WIDTH)] if intro_frames > 0 else []
        )
        scene_windows: list[dict[str, Any]] = []
        for s_idx, rec in enumerate(raw_scene_records):
            ps = rec["ps"]
            scene_frames = _apply_edge_afade_wav(rec["vad_wav"], rec["faded_wav"], fade_ms=15.0)
            with wave.open(str(rec["faded_wav"]), "rb") as wf:
                scene_pcm = wf.readframes(scene_frames)
            pcm_segments.append(scene_pcm)

            pause_after_ms = ps["pause_after_ms"]
            min_buffer_samples = round(MIN_SCENE_TAIL_BUFFER_MS * SAMPLE_RATE / 1000.0)
            pause_frames = max(min_buffer_samples, round(pause_after_ms * SAMPLE_RATE / 1000.0))
            pause_after_ms = round(pause_frames * 1000.0 / SAMPLE_RATE)
            ps["pause_after_ms"] = pause_after_ms
            if pause_frames > 0:
                pcm_segments.append(b"\x00" * (pause_frames * CHANNELS * SAMPLE_WIDTH))

            scene_start_ms = round(cur_frames * 1000.0 / SAMPLE_RATE)
            scene_audio_ms = scene_frames * 1000.0 / SAMPLE_RATE
            scene_audio_end_ms = round((cur_frames + scene_frames) * 1000.0 / SAMPLE_RATE)
            scene_end_ms = round((cur_frames + scene_frames + pause_frames) * 1000.0 / SAMPLE_RATE)

            scene_windows.append(
                {
                    "scene_id": ps["scene_id"],
                    "scene_start_ms": scene_start_ms,
                    "speech_global_start_ms": scene_start_ms,
                    "speech_global_end_ms": scene_audio_end_ms,
                    "speech_audio_ms": scene_audio_ms,
                    "scene_audio_end_ms": scene_audio_end_ms,
                    "scene_end_ms": scene_end_ms,
                    "vad_stats": vad_results[s_idx] if s_idx < len(vad_results) else {},
                }
            )
            cur_frames += scene_frames + pause_frames

        # Step 3b: Assemble raw voice track & loudnorm to -14 LUFS BEFORE alignment
        raw_voice_track = tmp_dir / "voice_track_raw.wav"
        with wave.open(str(raw_voice_track), "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(SAMPLE_RATE)
            for seg in pcm_segments:
                wf.writeframes(seg)

        voice_loudness = _loudnorm_wav_two_pass(raw_voice_track, voice_track_path, target_lufs=VOICE_TARGET_LUFS)

        # Step 4: Forced alignment via stable-ts on the FINAL post-trimmed, post-loudnorm voice_track.wav
        scene_align_segments: list[dict[str, Any]] = []
        scene_align_texts: list[str] = []
        for s_idx, rec in enumerate(raw_scene_records):
            st_txt = protect_tts_phrases(normalize_zh_numbers_for_tts(rec["ps"]["scene_display_text"])).strip()
            if not st_txt:
                continue
            scene_align_texts.append(st_txt)
            win = scene_windows[s_idx]
            scene_align_segments.append(
                {
                    "scene_id": rec["ps"]["scene_id"],
                    "text": st_txt,
                    "speech_global_start_ms": win["speech_global_start_ms"],
                    "speech_global_end_ms": win["speech_global_end_ms"],
                }
            )
        full_align_text = " ".join(scene_align_texts)
        align_res = _run_stable_ts_align(voice_track_path, full_align_text, tmp_dir, scene_segments=scene_align_segments)
        mlx_stats["align_elapsed_sec"] = align_res.get("elapsed_sec", 0.0)
        global_words = list(align_res.get("words") or [])
        per_scene_boundaries = _split_global_words_to_scenes(global_words, scene_windows)

        scene_metas: list[dict[str, Any]] = []
        all_lines_flat: list[dict[str, Any]] = []
        all_sfx_cues: list[dict[str, Any]] = []
        speech_intervals_ms: list[list[int]] = []
        abnormal_pause_warnings: list[dict[str, Any]] = []
        clause_slur_warnings: list[dict[str, Any]] = []

        for s_idx, rec in enumerate(raw_scene_records):
            ps = rec["ps"]
            win = scene_windows[s_idx]
            scene = ps["scene"]
            scene_id = ps["scene_id"]
            pause_after_ms = ps["pause_after_ms"]
            prepared_lines = ps["prepared_lines"]
            scene_tts_text = ps["scene_tts_text"]

            stable_bounds = per_scene_boundaries.get(s_idx) or []
            scene_pause_warns = _detect_abnormal_char_pauses(
                scene_id=scene_id,
                boundaries=stable_bounds,
                display_text=ps["scene_display_text"],
                alignment_backend=align_res.get("backend"),
                scene_start_ms=win["scene_start_ms"],
                speech_offset_ms=0,
            )
            abnormal_pause_warnings.extend(scene_pause_warns)
            scene_slur_warns = _detect_clause_slurs(
                scene_id=scene_id,
                boundaries=stable_bounds,
                display_text=ps["scene_display_text"],
                alignment_backend=align_res.get("backend"),
                vad_wav=rec.get("vad_wav"),
                scene_start_ms=win["scene_start_ms"],
                speech_offset_ms=0,
            )
            clause_slur_warnings.extend(scene_slur_warns)

            boundaries = stable_bounds
            if not boundaries and rec["fallback_bounds"]:
                boundaries = _rescale_fallback_boundaries(
                    rec["fallback_bounds"],
                    rec["raw_frames"],
                    win["speech_audio_ms"],
                )
            use_num_norm = bool(boundaries) or (rec["used_backend"] == "mlx_clone")
            line_norms = ps["line_norms_num"] if use_num_norm else ps["line_norms_raw"]
            line_spans = ps["line_spans_num"] if use_num_norm else ps["line_spans_raw"]
            rel_spans = _align_lines_to_boundaries(
                line_norms,
                boundaries,
                win["speech_audio_ms"],
                normalize_numbers=use_num_norm,
            )
            wb_stream_sc, wb_times_sc = _build_wb_timeline(boundaries, normalize_numbers=use_num_norm)
            exp_to_wb_sc = _map_stream_to_wb("".join(line_norms), wb_stream_sc) if wb_times_sc else []

            scene_lines_out: list[dict[str, Any]] = []
            norm_offset = 0
            for j, prep in enumerate(prepared_lines):
                rel_start_ms, rel_speech_end_ms = rel_spans[j]
                seg_len = len(line_norms[j])
                sub_wb_slice = exp_to_wb_sc[norm_offset : norm_offset + seg_len] if exp_to_wb_sc else None
                norm_offset += seg_len
                abs_start_ms = round(win["scene_start_ms"] + rel_start_ms)
                abs_speech_end_ms = round(win["scene_start_ms"] + rel_speech_end_ms)
                rel_s_int = max(0, round(rel_start_ms))
                rel_e_int = max(rel_s_int + 80, round(rel_speech_end_ms))
                hl_timings = _extract_highlight_timings(
                    zh_text=prep["zh"],
                    raw_highlights=prep.get("highlights"),
                    scene_boundaries=boundaries,
                    speech_offset_ms=0,
                    sub_start_ms=rel_s_int,
                    sub_end_ms=rel_e_int,
                    normalize_numbers=use_num_norm,
                    sub_char_spans=line_spans[j],
                    sub_expected_to_wb=sub_wb_slice,
                    wb_times_precomputed=wb_times_sc,
                    raw_narration=str(prep.get("raw") or ""),
                )
                line_obj = {
                    "index": len(all_lines_flat),
                    "scene_id": scene_id,
                    **prep,
                    "start_ms": abs_start_ms,
                    "speech_end_ms": abs_speech_end_ms,
                    "end_ms": max(abs_start_ms + 100, abs_speech_end_ms),
                    "start_frame": round(abs_start_ms * fps / 1000.0),
                    "end_frame": round(max(abs_start_ms + 100, abs_speech_end_ms) * fps / 1000.0),
                    "highlight_timings": hl_timings,
                }
                scene_lines_out.append(line_obj)
                all_lines_flat.append(line_obj)

            for j in range(len(scene_lines_out)):
                if j + 1 < len(scene_lines_out):
                    next_start = scene_lines_out[j + 1]["start_ms"]
                    end_ms = max(scene_lines_out[j]["speech_end_ms"], next_start)
                else:
                    end_ms = max(scene_lines_out[j]["speech_end_ms"], win["scene_audio_end_ms"])
                scene_lines_out[j]["end_ms"] = end_ms
                start_f = scene_lines_out[j]["start_frame"]
                scene_lines_out[j]["end_frame"] = max(start_f + 1, round(end_ms * fps / 1000.0))

            if scene_lines_out:
                speech_start_ms = scene_lines_out[0]["start_ms"]
                speech_end_ms = scene_lines_out[-1]["speech_end_ms"]
            else:
                speech_start_ms = win["scene_start_ms"]
                speech_end_ms = win["scene_audio_end_ms"]
            speech_intervals_ms.append([speech_start_ms, speech_end_ms])

            scene_sfx_out: list[dict[str, Any]] = []
            for cue in scene.get("sfxCues") or []:
                sfx_type = str(cue.get("type") or cue.get("sound") or "").strip()
                if not sfx_type:
                    continue
                offset_ms = int(cue.get("offsetMs") or 0)
                volume = float(cue.get("volume") if cue.get("volume") is not None else 0.45)
                abs_time_ms = max(0, win["scene_start_ms"] + offset_ms)
                sfx_file = _resolve_sfx_file(sfx_type, sfx_root)
                cue_meta = {
                    "scene_id": scene_id,
                    "type": sfx_type[:-4] if sfx_type.endswith(".wav") else sfx_type,
                    "offset_ms": offset_ms,
                    "time_ms": abs_time_ms,
                    "frame": round(abs_time_ms * fps / 1000.0),
                    "volume": volume,
                    "sfx_path": str(sfx_file),
                }
                if ps["entered_new_chapter"] and offset_ms <= 60:
                    cue_meta["is_chapter_transition"] = True
                scene_sfx_out.append(cue_meta)
                all_sfx_cues.append(cue_meta)

            scene_metas.append(
                {
                    "id": scene_id,
                    "chapter": ps["chapter"],
                    "pause_tier": ps["pause_tier"],
                    "visualType": ps["visual_type"],
                    "cache_key": rec["hash_key"],
                    "cached": rec["cached"],
                    "tts_text": scene_tts_text,
                    "pause_after_ms": pause_after_ms,
                    "start_ms": win["scene_start_ms"],
                    "audio_end_ms": win["scene_audio_end_ms"],
                    "end_ms": win["scene_end_ms"],
                    "speech_start_ms": speech_start_ms,
                    "speech_end_ms": speech_end_ms,
                    "start_frame": round(win["scene_start_ms"] * fps / 1000.0),
                    "end_frame": round(win["scene_end_ms"] * fps / 1000.0),
                    "vad_stats": win["vad_stats"],
                    "abnormal_pause_warnings": scene_pause_warns,
                    "clause_slur_warnings": scene_slur_warns,
                    "sfx_cues": scene_sfx_out,
                    "lines": scene_lines_out,
                }
            )

    total_duration_ms = round(cur_frames * 1000.0 / SAMPLE_RATE)
    total_duration_sec = round(total_duration_ms / 1000.0, 3)
    speech_ms_total = sum(max(0, e - s) for s, e in speech_intervals_ms)
    chars_per_sec = round(total_spoken_chars / max(0.001, total_duration_sec), 3)
    speech_chars_per_sec = round(
        total_spoken_chars / max(0.001, speech_ms_total / 1000.0), 3
    )

    eff_tts_backend_label = (
        "doubao_tts"
        if backends_used == {"doubao_tts"}
        else (
            "mlx_clone"
            if backends_used == {"mlx_clone"}
            else (
                "edge_tts"
                if "edge_tts" in backends_used and not (backends_used - {"edge_tts"})
                else ",".join(sorted(backends_used)) or eff_backend
            )
        )
    )
    voice_label = (
        f"doubao_tts:{doubao_stats['voice_id']}"
        if eff_tts_backend_label == "doubao_tts"
        else ("mlx_clone:voice_ref" if eff_tts_backend_label == "mlx_clone" else voice)
    )
    rate_label = (
        f"speed={eff_doubao_speed:.2f}"
        if eff_tts_backend_label == "doubao_tts"
        else (f"atempo={mlx_atempo:.2f}" if eff_tts_backend_label == "mlx_clone" else rate)
    )
    voice_meta: dict[str, Any] = {
        "synthesis_mode": "whole_scene_tts_vad_loudnorm_stable_ts",
        "tts_backend": eff_tts_backend_label,
        "alignment_backend": align_res.get("backend"),
        "mlx_stats": mlx_stats,
        "voice_loudness": voice_loudness,
        "voice": voice_label,
        "rate": rate_label,
        "fps": fps,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "intro_ms": intro_ms,
        "default_pause_after_ms": default_pause_after_ms,
        "total_duration_ms": total_duration_ms,
        "total_duration_sec": total_duration_sec,
        "total_frames": round(total_duration_ms * fps / 1000.0),
        "speech_duration_ms": speech_ms_total,
        "total_chars": total_spoken_chars,
        "chars_per_sec": chars_per_sec,
        "speech_chars_per_sec": speech_chars_per_sec,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "phrase_warnings": phrase_warnings,
        "abnormal_pause_warnings": abnormal_pause_warnings,
        "clause_slur_warnings": clause_slur_warnings,
        "whisper_qa_warnings": [],
        "voice_track_path": str(voice_track_path),
        "word_timestamps": global_words,
        "bgm_ducking": {
            "base_db": DEFAULT_BGM_BASE_DB,
            "duck_db": DEFAULT_BGM_DUCK_DB,
            "base_gain": round(10.0 ** (DEFAULT_BGM_BASE_DB / 20.0), 5),
            "duck_gain": round(10.0 ** (DEFAULT_BGM_DUCK_DB / 20.0), 5),
            "attack_ms": DEFAULT_DUCK_ATTACK_MS,
            "release_ms": DEFAULT_DUCK_RELEASE_MS,
            "outro_fade_ms": DEFAULT_OUTRO_FADE_MS,
            "speech_intervals_ms": speech_intervals_ms,
        },
        "sfx_cues": all_sfx_cues,
        "scenes": scene_metas,
        "lines": all_lines_flat,
    }

    meta_path.write_text(json.dumps(voice_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return voice_meta


def _format_timestamp_srt(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    minutes = (ms % 3_600_000) // 60_000
    seconds = (ms % 60_000) // 1_000
    millis = ms % 1_000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _format_timestamp_vtt(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    minutes = (ms % 3_600_000) // 60_000
    seconds = (ms % 60_000) // 1_000
    millis = ms % 1_000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def resolve_en_srt_filename(storyboard_path: Path | None = None, episode_id: str | None = None) -> str:
    """Derive a collision-free per-episode English SRT filename (<stem>.en.srt) so dual-slot days never overwrite."""
    if storyboard_path is not None:
        stem = storyboard_path.stem
        m = re.search(r"(\d{4})$", stem)
        if m:
            return f"video-{m.group(1)}.en.srt"
        if stem.startswith("storyboard-"):
            return f"video-{stem.removeprefix('storyboard-')}.en.srt"
        return f"{stem}.en.srt"
    if episode_id:
        m = re.search(r"(\d{4})$", str(episode_id))
        if m:
            return f"video-{m.group(1)}.en.srt"
    return "en.srt"


def export_en_srt(
    voice_meta: dict[str, Any] | str | Path,
    out_dir: str | Path,
    extra_dirs: list[Path] | None = None,
    filename: str = "en.srt",
) -> Path:
    """Export English-only external subtitle (<stem>.en.srt, UTF-8 without BOM, comma ms) synced to final audio."""
    if isinstance(voice_meta, (str, Path)):
        meta = json.loads(Path(voice_meta).read_text(encoding="utf-8"))
    else:
        meta = voice_meta

    lines: list[dict[str, Any]] = list(meta.get("lines") or [])
    if not lines and meta.get("scenes"):
        for sc in meta["scenes"]:
            lines.extend(sc.get("lines") or [])

    srt_blocks: list[str] = []
    cue_idx = 1
    for line in lines:
        start_ms = max(0, int(line["start_ms"]))
        end_ms = max(start_ms + 100, int(line["end_ms"]))
        en = clean_en(str(line.get("en") or ""))
        if not en:
            continue
        srt_blocks.append(
            f"{cue_idx}\n{_format_timestamp_srt(start_ms)} --> {_format_timestamp_srt(end_ms)}\n{en}\n"
        )
        cue_idx += 1

    content = "\n".join(srt_blocks)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    primary_srt = out_path / filename
    primary_srt.write_text(content, encoding="utf-8")

    if extra_dirs:
        for d in extra_dirs:
            d_resolved = Path(d)
            d_resolved.mkdir(parents=True, exist_ok=True)
            extra_srt = d_resolved / filename
            if extra_srt.resolve() != primary_srt.resolve():
                extra_srt.write_text(content, encoding="utf-8")
    return primary_srt


def export_subtitles(
    voice_meta: dict[str, Any] | str | Path,
    out_dir: str | Path,
    vtt_bilingual: bool = True,
    extra_en_srt_dirs: list[Path] | None = None,
    en_srt_filename: str = "en.srt",
) -> dict[str, Path]:
    """Export <stem>.en.srt (UTF-8 no BOM), subtitles.srt, and subtitles.vtt from final voice_meta timestamps."""
    if isinstance(voice_meta, (str, Path)):
        meta = json.loads(Path(voice_meta).read_text(encoding="utf-8"))
    else:
        meta = voice_meta

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    lines: list[dict[str, Any]] = list(meta.get("lines") or [])
    if not lines and meta.get("scenes"):
        for sc in meta["scenes"]:
            lines.extend(sc.get("lines") or [])

    srt_blocks: list[str] = []
    vtt_blocks: list[str] = ["WEBVTT", ""]

    for idx, line in enumerate(lines, start=1):
        start_ms = int(line["start_ms"])
        end_ms = max(start_ms + 100, int(line["end_ms"]))
        zh = clean_zh(str(line.get("zh") or line.get("raw") or ""))
        en = clean_en(str(line.get("en") or ""))

        bilingual_text = f"{zh}\n{en}" if (zh and en) else (zh or en)
        if not bilingual_text:
            continue

        srt_blocks.append(
            f"{idx}\n{_format_timestamp_srt(start_ms)} --> {_format_timestamp_srt(end_ms)}\n{bilingual_text}\n"
        )
        vtt_text = bilingual_text if vtt_bilingual else (en or zh)
        vtt_blocks.append(
            f"{_format_timestamp_vtt(start_ms)} --> {_format_timestamp_vtt(end_ms)}\n{vtt_text}\n"
        )

    srt_path = out_path / "subtitles.srt"
    vtt_path = out_path / "subtitles.vtt"
    srt_path.write_text("\n".join(srt_blocks), encoding="utf-8")
    vtt_path.write_text("\n".join(vtt_blocks), encoding="utf-8")
    en_srt_path = export_en_srt(
        meta,
        out_path,
        extra_dirs=extra_en_srt_dirs,
        filename=en_srt_filename,
    )
    return {"srt": srt_path, "vtt": vtt_path, "en_srt": en_srt_path}


def _merge_intervals(intervals_ms: list[list[int] | tuple[int, int]], min_gap_ms: int = 220) -> list[tuple[int, int]]:
    """Merge speech intervals closer than min_gap_ms so ducking stays smooth."""
    if not intervals_ms:
        return []
    ordered = sorted((int(a), int(b)) for a, b in intervals_ms if b > a)
    if not ordered:
        return []
    merged: list[list[int]] = [[ordered[0][0], ordered[0][1]]]
    for s, e in ordered[1:]:
        if s - merged[-1][1] <= min_gap_ms:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(a, b) for a, b in merged]


def _build_ducking_envelope_f32(
    total_frames: int,
    speech_intervals_ms: list[list[int] | tuple[int, int]],
    base_db: float,
    duck_db: float,
    attack_ms: float,
    release_ms: float,
    outro_fade_ms: float,
) -> array:
    """Build 44.1kHz mono float32 BGM gain envelope with cosine ducking & outro fade."""
    base_gain = 10.0 ** (base_db / 20.0)
    duck_gain = 10.0 ** (duck_db / 20.0)

    env = array("f", [base_gain]) * total_frames
    merged = _merge_intervals(speech_intervals_ms, min_gap_ms=220)

    atk_n = max(1, round(attack_ms * SAMPLE_RATE / 1000.0))
    rel_n = max(1, round(release_ms * SAMPLE_RATE / 1000.0))

    for s_ms, e_ms in merged:
        s_idx = max(0, min(total_frames, round(s_ms * SAMPLE_RATE / 1000.0)))
        e_idx = max(s_idx, min(total_frames, round(e_ms * SAMPLE_RATE / 1000.0)))

        # Ramp down smoothly right before speech starts
        r_down_start = max(0, s_idx - atk_n)
        down_len = s_idx - r_down_start
        if down_len > 0:
            for k in range(down_len):
                u = k / down_len
                t_g = base_gain + (duck_gain - base_gain) * 0.5 * (1.0 - math.cos(math.pi * u))
                idx = r_down_start + k
                if t_g < env[idx]:
                    env[idx] = t_g

        # Hold ducked level throughout speech
        if e_idx > s_idx:
            env[s_idx:e_idx] = array("f", [duck_gain]) * (e_idx - s_idx)

        # Ramp back up smoothly into the inter-scene pause
        r_up_end = min(total_frames, e_idx + rel_n)
        up_len = r_up_end - e_idx
        if up_len > 0:
            for k in range(up_len):
                u = k / up_len
                t_g = duck_gain + (base_gain - duck_gain) * 0.5 * (1.0 - math.cos(math.pi * u))
                idx = e_idx + k
                if t_g < env[idx]:
                    env[idx] = t_g

    # Gentle 1.5s raised-cosine outro fade-out at the end of the track
    outro_n = min(total_frames, max(0, round(outro_fade_ms * SAMPLE_RATE / 1000.0)))
    if outro_n > 0:
        start_fade = total_frames - outro_n
        for k in range(outro_n):
            fade_mul = 0.5 * (1.0 + math.cos(math.pi * (k + 1) / outro_n))
            env[start_fade + k] *= fade_mul

    return env


def _is_repetitive_transition_sfx(cue: dict[str, Any]) -> bool:
    """Identify repetitive harsh page-turn/whoosh SFX cues to drop in v2.1 master mix (exempting cross-chapter transitions)."""
    if cue.get("is_chapter_transition"):
        return False
    sfx_type = str(cue.get("type") or cue.get("sound") or "").strip().lower()
    if sfx_type.endswith(".wav"):
        sfx_type = sfx_type[:-4]
    trigger = str(cue.get("trigger") or "").strip().lower()
    if sfx_type in REPETITIVE_TRANSITION_SFX and trigger in ("", "scene_start", "transition"):
        return True
    return False


def _build_sfx_track_wav(
    sfx_cues: list[dict[str, Any]],
    total_frames: int,
    sfx_dir: Path,
    out_wav: Path,
    tmp_dir: Path,
    suppress_repetitive_transitions: bool = True,
) -> int:
    """Mix semantic millisecond-scheduled micro-SFX onto a silent 44.1kHz stereo WAV (with per-type cooldown on transition SFX)."""
    buf_l = array("d", [0.0]) * total_frames
    buf_r = array("d", [0.0]) * total_frames
    loaded = 0
    last_transition_sfx_ms: dict[str, float] = {}

    for idx, cue in enumerate(sfx_cues):
        cue_time_ms = float(cue.get("time_ms") if cue.get("time_ms") is not None else cue.get("offset_ms", 0))
        if suppress_repetitive_transitions and _is_repetitive_transition_sfx(cue):
            sfx_key = str(cue.get("type") or cue.get("sound") or "").strip().lower()
            if sfx_key.endswith(".wav"):
                sfx_key = sfx_key[:-4]
            prev_ms = last_transition_sfx_ms.get(sfx_key)
            if prev_ms is not None and (cue_time_ms - prev_ms) < TRANSITION_SFX_COOLDOWN_MS:
                continue
            last_transition_sfx_ms[sfx_key] = cue_time_ms
        sfx_path_str = cue.get("sfx_path")
        sfx_type = str(cue.get("type") or cue.get("sound") or "").strip()
        sfx_path = Path(sfx_path_str) if sfx_path_str else None
        if sfx_path is None or not sfx_path.is_file():
            sfx_path = _resolve_sfx_file(sfx_type, sfx_dir)

        # Ensure 44.1kHz stereo pcm_s16le
        use_wav = sfx_path
        with wave.open(str(sfx_path), "rb") as wf:
            if wf.getnchannels() != CHANNELS or wf.getsampwidth() != SAMPLE_WIDTH or wf.getframerate() != SAMPLE_RATE:
                use_wav = tmp_dir / f"sfx_resamp_{idx}.wav"
                _decode_audio_to_wav(sfx_path, use_wav)

        with wave.open(str(use_wav), "rb") as wf:
            n_sfx = wf.getnframes()
            raw_bytes = wf.readframes(n_sfx)

        time_ms = float(cue.get("time_ms") if cue.get("time_ms") is not None else cue.get("offset_ms", 0))
        volume = float(cue.get("volume") if cue.get("volume") is not None else 0.45)
        start_sample = max(0, round(time_ms * SAMPLE_RATE / 1000.0))
        copy_n = min(n_sfx, total_frames - start_sample)
        if copy_n <= 0:
            continue

        scale = volume / 32767.0
        samples = array("h")
        samples.frombytes(raw_bytes[: copy_n * 4])
        for k in range(copy_n):
            sl = samples[2 * k] * scale
            sr = samples[2 * k + 1] * scale
            pos = start_sample + k
            buf_l[pos] += sl
            buf_r[pos] += sr
        loaded += 1

    # Pack to 16-bit stereo WAV with smooth tanh protection only if overlap > 0.96
    pcm = bytearray(total_frames * 4)
    for i in range(total_frames):
        vl = buf_l[i]
        vr = buf_r[i]
        if vl > 0.96 or vl < -0.96:
            vl = math.tanh(vl)
        if vr > 0.96 or vr < -0.96:
            vr = math.tanh(vr)
        il = max(-32767, min(32767, round(vl * 32767.0)))
        ir = max(-32767, min(32767, round(vr * 32767.0)))
        struct.pack_into("<hh", pcm, i * 4, il, ir)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)
    return loaded


def mix_master_audio(
    voice_meta: dict[str, Any] | str | Path,
    out_path: str | Path,
    bgm_path: str | Path | None = DEFAULT_BGM_PATH,
    sfx_dir: str | Path = DEFAULT_SFX_DIR,
    base_db: float | None = None,
    duck_db: float | None = None,
    attack_ms: float | None = None,
    release_ms: float | None = None,
    outro_fade_ms: float | None = None,
) -> dict[str, Any]:
    """Mix voice_track.wav + dynamically ducked BGM + millisecond-aligned micro-SFX."""
    if isinstance(voice_meta, (str, Path)):
        meta_file = Path(voice_meta)
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        voice_wav = Path(meta.get("voice_track_path") or (meta_file.parent / "voice_track.wav"))
    else:
        meta = voice_meta
        voice_wav = Path(meta["voice_track_path"])

    if not voice_wav.is_file():
        raise FileNotFoundError(f"voice_track.wav not found: {voice_wav}")

    with wave.open(str(voice_wav), "rb") as wf:
        total_frames = wf.getnframes()
        sr = wf.getframerate()
    if sr != SAMPLE_RATE:
        raise ValueError(f"Expected {SAMPLE_RATE} Hz voice_track.wav, got {sr} Hz")

    total_duration_sec = total_frames / SAMPLE_RATE
    duck_cfg = meta.get("bgm_ducking") or {}
    eff_base_db = float(base_db if base_db is not None else duck_cfg.get("base_db", DEFAULT_BGM_BASE_DB))
    eff_duck_db = float(duck_db if duck_db is not None else duck_cfg.get("duck_db", DEFAULT_BGM_DUCK_DB))
    eff_attack_ms = float(attack_ms if attack_ms is not None else duck_cfg.get("attack_ms", DEFAULT_DUCK_ATTACK_MS))
    eff_release_ms = float(release_ms if release_ms is not None else duck_cfg.get("release_ms", DEFAULT_DUCK_RELEASE_MS))
    eff_outro_ms = float(outro_fade_ms if outro_fade_ms is not None else duck_cfg.get("outro_fade_ms", DEFAULT_OUTRO_FADE_MS))
    speech_intervals = list(duck_cfg.get("speech_intervals_ms") or [])

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    sfx_root = Path(sfx_dir)
    if not sfx_root.exists() and FALLBACK_SFX_DIR.exists():
        sfx_root = FALLBACK_SFX_DIR

    resolved_bgm = Path(bgm_path) if bgm_path else None
    if resolved_bgm is not None and not resolved_bgm.is_file():
        raise FileNotFoundError(f"BGM file not found: {resolved_bgm}")

    with tempfile.TemporaryDirectory(prefix="audio_engine_mix_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        sfx_wav = tmp_dir / "sfx_track.wav"
        sfx_count = _build_sfx_track_wav(
            list(meta.get("sfx_cues") or []),
            total_frames,
            sfx_root,
            sfx_wav,
            tmp_dir,
        )

        is_wav_out = out_file.suffix.lower() == ".wav"
        codec_args = (
            ["-c:a", "pcm_s16le"]
            if is_wav_out
            else ["-c:a", "libmp3lame", "-b:a", "192k"]
        )

        if resolved_bgm is not None:
            fade_dur = min(max(0.2, eff_outro_ms / 1000.0), max(0.2, total_duration_sec * 0.45))
            fade_start = max(0.0, total_duration_sec - fade_dur)
            # Normalize BGM to -21.5 LUFS and gently duck under voice while locking True Peak <= -1.2 dBTP & preserving LRA >= 4.0 LU
            filter_complex = (
                f"[0:a]asplit=2[voice_main][voice_sc];"
                f"[1:a]atrim=0:{total_duration_sec:.6f},asetpts=PTS-STARTPTS,"
                f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"loudnorm=I={BGM_TARGET_LUFS:.1f}:TP=-2.0:LRA=9.0[bgm_norm];"
                f"[bgm_norm][voice_sc]sidechaincompress=threshold=0.02:ratio=3.2:attack=80:release=320:makeup=1,"
                f"afade=t=out:st={fade_start:.4f}:d={fade_dur:.4f}[bgm_ducked];"
                f"[voice_main][bgm_ducked][2:a]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,"
                f"afade=t=in:st=0:d=0.06,"
                f"alimiter=limit=0.87:attack=3:release=60:level=false:latency=true[out]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(voice_wav),
                "-stream_loop",
                "-1",
                "-i",
                str(resolved_bgm),
                "-i",
                str(sfx_wav),
                "-filter_complex",
                filter_complex,
                "-map",
                "[out]",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                str(CHANNELS),
                *codec_args,
                str(out_file),
            ]
        else:
            filter_complex = (
                "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                "afade=t=in:st=0:d=0.06,"
                "alimiter=limit=0.87:attack=3:release=60:level=false:latency=true[out]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(voice_wav),
                "-i",
                str(sfx_wav),
                "-filter_complex",
                filter_complex,
                "-map",
                "[out]",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                str(CHANNELS),
                *codec_args,
                str(out_file),
            ]

        subprocess.run(cmd, check=True)

    probe = _probe_audio(out_file)
    vol_res = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(out_file),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    max_vol_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
    mean_vol_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
    ln_stats = _measure_loudnorm_stats(out_file, target_lufs=VOICE_TARGET_LUFS)
    integrated_lufs: float | None = None
    if ln_stats.get("input_i") not in (None, "-inf", "inf"):
        try:
            integrated_lufs = round(float(ln_stats["input_i"]), 2)
        except (TypeError, ValueError):
            integrated_lufs = None

    return {
        "master_audio_path": str(out_file),
        "bgm_path": str(resolved_bgm) if resolved_bgm else None,
        "sfx_mixed_count": sfx_count,
        "base_db": eff_base_db,
        "duck_db": eff_duck_db,
        "bgm_target_lufs": BGM_TARGET_LUFS,
        "integrated_lufs": integrated_lufs,
        "max_volume_db": float(max_vol_m.group(1)) if max_vol_m else None,
        "mean_volume_db": float(mean_vol_m.group(1)) if mean_vol_m else None,
        "duration_sec": float(probe.get("format", {}).get("duration", total_duration_sec)),
        "probe": probe,
    }


def _is_storyboard_payload(data: Any) -> bool:
    """Detect whether parsed JSON follows the storyboard-{HHMM}.json schema."""
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        return False
    if "audioConfig" in data:
        return True
    return any(
        isinstance(sc, dict) and ("narration" in sc or "visualTemplate" in sc)
        for sc in data["scenes"]
    )


def _load_scenes_payload(input_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = json.loads(input_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data, {}
    if isinstance(data, dict) and isinstance(data.get("scenes"), list):
        return data["scenes"], data
    raise ValueError(f"Expected JSON list or object with 'scenes' list in {input_path}")


def _align_storyboard_subtitles(
    raw_subs: list[dict[str, Any]],
    boundaries: list[dict[str, Any]],
    speech_audio_ms: float,
    speech_duration_ms: int,
    duration_ms: int,
    duration_in_frames: int,
    fps: int,
    scene_id: str,
    scene_start_ms: int,
    speech_offset_ms: int,
    all_lines_flat: list[dict[str, Any]],
    normalize_numbers: bool = False,
    raw_narration: str = "",
) -> list[dict[str, Any]]:
    """Compute scene-relative subtitle timings and highlightTimings from final stable-ts word timestamps."""
    if not raw_subs:
        return []

    line_norms: list[str] = []
    line_char_spans: list[list[tuple[int, int]]] = []
    prepared: list[dict[str, Any]] = []
    for sub in raw_subs:
        zh_raw = str(sub.get("zh") or "")
        en_raw = str(sub.get("en") or "")
        highlights = list(sub.get("highlights") or [])
        zh_display = strip_polyphone_marks(zh_raw).strip()
        zh_clean = clean_zh(zh_raw) or zh_display
        sub_norm, sub_spans = _build_norm_with_char_spans(zh_clean, normalize_numbers=normalize_numbers)
        line_norms.append(sub_norm)
        line_char_spans.append(sub_spans)
        prepared.append(
            {
                "raw": zh_raw,
                "zh": zh_clean,
                "en": clean_en(en_raw),
                "highlights": highlights,
            }
        )

    rel_spans = _align_lines_to_boundaries(
        line_norms,
        boundaries,
        speech_audio_ms,
        normalize_numbers=normalize_numbers,
    )
    wb_stream, wb_times = _build_wb_timeline(boundaries, normalize_numbers=normalize_numbers)
    expected_to_wb = _map_stream_to_wb("".join(line_norms), wb_stream) if wb_times else []
    sub_norm_offsets: list[int] = []
    running_norm_offset = 0
    for ln in line_norms:
        sub_norm_offsets.append(running_norm_offset)
        running_norm_offset += len(ln)
    n_subs = len(raw_subs)
    raw_bounds: list[tuple[int, int]] = []
    for j in range(n_subs):
        r_start, r_end = rel_spans[j]
        s_ms = max(0, min(max(0, duration_ms - 100), round(r_start) + speech_offset_ms))
        e_ms = max(s_ms + 80, min(duration_ms, round(r_end) + speech_offset_ms))
        raw_bounds.append((s_ms, e_ms))

    scene_lines_out: list[dict[str, Any]] = []
    prev_end_ms = 0
    prev_end_frame = 0
    for j, sub in enumerate(raw_subs):
        s_ms, e_ms = raw_bounds[j]
        if j > 0:
            s_ms = max(s_ms, prev_end_ms)
        if j + 1 < n_subs:
            e_ms = min(duration_ms, max(s_ms + 80, e_ms, raw_bounds[j + 1][0]))
        else:
            e_ms = min(duration_ms, max(s_ms + 80, e_ms, speech_offset_ms + speech_duration_ms))

        s_frame = max(0, min(max(0, duration_in_frames - 1), round(s_ms * fps / 1000.0)))
        if j > 0:
            s_frame = max(prev_end_frame, min(max(0, duration_in_frames - 1), s_frame))

        if j + 1 < n_subs:
            e_frame = max(
                s_frame + 1,
                min(max(1, duration_in_frames - 1), round(e_ms * fps / 1000.0)),
            )
        else:
            e_frame = max(
                s_frame + 1,
                min(duration_in_frames, round(e_ms * fps / 1000.0)),
            )

        sub_wb_slice = (
            expected_to_wb[sub_norm_offsets[j] : sub_norm_offsets[j] + len(line_norms[j])]
            if expected_to_wb
            else None
        )
        hl_timings = _extract_highlight_timings(
            zh_text=prepared[j]["zh"],
            raw_highlights=sub.get("highlights"),
            scene_boundaries=boundaries,
            speech_offset_ms=speech_offset_ms,
            sub_start_ms=s_ms,
            sub_end_ms=e_ms,
            normalize_numbers=normalize_numbers,
            sub_char_spans=line_char_spans[j],
            sub_expected_to_wb=sub_wb_slice,
            wb_times_precomputed=wb_times,
            raw_narration=raw_narration,
        )

        sub["zh"] = prepared[j]["zh"]
        if prepared[j]["en"]:
            sub["en"] = prepared[j]["en"]
        sub["startMs"] = s_ms
        sub["endMs"] = e_ms
        sub["startFrame"] = s_frame
        sub["endFrame"] = e_frame
        if hl_timings:
            sub["highlightTimings"] = hl_timings
        prev_end_ms = e_ms
        prev_end_frame = e_frame

        abs_start_ms = scene_start_ms + s_ms
        abs_end_ms = scene_start_ms + e_ms
        line_obj = {
            "index": len(all_lines_flat),
            "scene_id": scene_id,
            **prepared[j],
            "start_ms": abs_start_ms,
            "speech_end_ms": scene_start_ms + min(speech_offset_ms + speech_duration_ms, e_ms),
            "end_ms": abs_end_ms,
            "start_frame": round(abs_start_ms * fps / 1000.0),
            "end_frame": max(
                round(abs_start_ms * fps / 1000.0) + 1,
                round(abs_end_ms * fps / 1000.0),
            ),
            "highlight_timings": hl_timings,
        }
        scene_lines_out.append(line_obj)
        all_lines_flat.append(line_obj)

    return scene_lines_out


def process_storyboard(
    storyboard_path: str | Path,
    out_dir: str | Path | None = None,
    storyboard_out_path: str | Path | None = None,
    voice: str | None = None,
    rate: str | None = None,
    intro_ms: int | None = None,
    default_pause_after_ms: int | None = None,
    fps: int | None = None,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    sfx_dir: str | Path = DEFAULT_SFX_DIR,
    bgm_path: str | Path | None = None,
    master_name: str = "master_audio.mp3",
    sync_public: bool = True,
    public_dir: str | Path = DEFAULT_PUBLIC_DIR,
    tts_backend: str | None = None,
    ref_audio_path: str | Path | None = None,
    ref_text_path: str | Path | None = None,
    mlx_speed: float = DEFAULT_MLX_SPEED,
    mlx_atempo: float = DEFAULT_MLX_ATEMPO,
    doubao_voice: str | None = None,
    doubao_speed: float | None = None,
) -> dict[str, Any]:
    """Run v2.1 4-step pipeline: whole-scene TTS -> silero-vad + 15ms afade + loudnorm (-14 LUFS) -> stable-ts align -> en.srt & master mix."""
    sb_path = Path(storyboard_path).resolve()
    storyboard = json.loads(sb_path.read_text(encoding="utf-8"))
    if not isinstance(storyboard, dict) or not isinstance(storyboard.get("scenes"), list) or not storyboard["scenes"]:
        raise ValueError(f"Storyboard JSON must be an object with non-empty 'scenes' list: {sb_path}")

    target_storyboard = Path(storyboard_out_path).resolve() if storyboard_out_path is not None else sb_path
    resolved_out_dir = Path(out_dir).resolve() if out_dir is not None else sb_path.parent
    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    audio_out_dir = resolved_out_dir / "audio"
    audio_out_dir.mkdir(parents=True, exist_ok=True)

    cache_path = Path(cache_dir)
    cache_path.mkdir(parents=True, exist_ok=True)
    sfx_root = Path(sfx_dir)
    if not sfx_root.exists() and FALLBACK_SFX_DIR.exists():
        sfx_root = FALLBACK_SFX_DIR

    video_cfg = storyboard.get("videoConfig") if isinstance(storyboard.get("videoConfig"), dict) else {}
    audio_cfg = storyboard.get("audioConfig") if isinstance(storyboard.get("audioConfig"), dict) else {}

    episode_id = str(storyboard.get("episodeId") or sb_path.stem).strip() or sb_path.stem
    eff_fps = int(fps if fps is not None else (video_cfg.get("fps") or DEFAULT_FPS))
    eff_intro_ms = int(
        intro_ms
        if intro_ms is not None
        else (video_cfg.get("introMs") if video_cfg.get("introMs") is not None else DEFAULT_STORYBOARD_INTRO_MS)
    )
    eff_voice = str(voice or audio_cfg.get("voice") or DEFAULT_VOICE)
    eff_rate = str(rate or audio_cfg.get("rate") or DEFAULT_RATE)
    eff_backend = _resolve_tts_backend(tts_backend, audio_cfg=audio_cfg)
    eff_doubao_voice = str(doubao_voice or audio_cfg.get("doubaoVoice") or DEFAULT_DOUBAO_VOICE)
    eff_doubao_speed = _resolve_doubao_speed(eff_doubao_voice, cli_speed=doubao_speed, audio_cfg=audio_cfg)
    eff_default_pause = int(
        default_pause_after_ms
        if default_pause_after_ms is not None
        else (audio_cfg.get("pauseAfterMs") if audio_cfg.get("pauseAfterMs") is not None else DEFAULT_PAUSE_AFTER_MS)
    )

    resolved_bgm = _resolve_bgm_from_audio_config(audio_cfg, cli_bgm=bgm_path)
    base_db, duck_db = _resolve_ducking_dbs(audio_cfg)
    eff_attack_ms = float(audio_cfg.get("attackMs") if audio_cfg.get("attackMs") is not None else DEFAULT_DUCK_ATTACK_MS)
    eff_release_ms = float(audio_cfg.get("releaseMs") if audio_cfg.get("releaseMs") is not None else DEFAULT_DUCK_RELEASE_MS)
    eff_outro_ms = float(audio_cfg.get("outroFadeMs") if audio_cfg.get("outroFadeMs") is not None else DEFAULT_OUTRO_FADE_MS)

    intro_frames = round(eff_intro_ms * SAMPLE_RATE / 1000.0)
    cache_hits = 0
    cache_misses = 0
    total_spoken_chars = 0
    effective_chars_no_punct = 0
    backends_used: set[str] = set()

    with tempfile.TemporaryDirectory(prefix="audio_engine_sb_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)

        prepped_scenes: list[dict[str, Any]] = []
        mlx_specs: list[tuple[int, str, str]] = []
        phrase_warnings: list[dict[str, Any]] = []
        total_scene_count = len(storyboard["scenes"])
        scene_chapters = _extract_scene_chapters(storyboard["scenes"], root_payload=storyboard)
        has_explicit_chapters = any(bool(ch) for ch in scene_chapters)
        for s_idx, scene in enumerate(storyboard["scenes"]):
            if not isinstance(scene, dict):
                raise ValueError(f"Storyboard scenes[{s_idx}] must be an object")

            scene_id = str(scene.get("sceneId") or scene.get("id") or f"S{s_idx + 1}").strip()
            safe_scene_stem = re.sub(r"[\\/]+", "_", scene_id)
            visual_template = str(scene.get("visualTemplate") or scene.get("visualType") or "")
            raw_pause_before = scene.get("pauseBeforeFrames")
            pause_before_frames_video = (
                max(0, int(raw_pause_before))
                if isinstance(raw_pause_before, (int, float)) and not isinstance(raw_pause_before, bool) and raw_pause_before > 0
                else 0
            )
            pause_before_ms = round(pause_before_frames_video * 1000.0 / eff_fps) if pause_before_frames_video > 0 else 0
            raw_pause_val = scene.get("pauseAfterMs")
            raw_pause = int(raw_pause_val if raw_pause_val is not None else eff_default_pause)
            is_final_scene = s_idx == total_scene_count - 1
            is_cross_chapter = bool(
                has_explicit_chapters
                and not is_final_scene
                and scene_chapters[s_idx] != scene_chapters[s_idx + 1]
            )
            pause_after_ms, pause_tier = _resolve_tier_scene_pause(
                raw_pause_ms=raw_pause if raw_pause_val is not None else None,
                pause_before_ms=pause_before_ms,
                is_final=is_final_scene,
                is_cross_chapter=is_cross_chapter,
                has_explicit_chapters=has_explicit_chapters,
            )
            raw_narration = str(scene.get("narration") or "")
            display_text, raw_tts_text, display_to_tts_spans = _build_narration_char_maps(raw_narration)
            if not raw_tts_text.strip():
                raise ValueError(f"Storyboard scene '{scene_id}' has empty narration.")
            tts_text, sent_warn = _ensure_complete_sentence_tts(raw_tts_text)
            p_issues = check_tts_phrase_integrity(tts_text)
            if sent_warn:
                p_issues = [sent_warn, *p_issues]
            if p_issues:
                phrase_warnings.append({"scene_id": scene_id, "issues": p_issues})
                for p_msg in p_issues:
                    print(f"[audio_engine WARN] {scene_id}: {p_msg}", file=sys.stderr)

            total_spoken_chars += _count_spoken_units(display_text)
            effective_chars_no_punct += len(PUNCT_RE.sub("", display_text))

            prepped_scenes.append(
                {
                    "scene": scene,
                    "scene_id": scene_id,
                    "chapter": scene_chapters[s_idx],
                    "pause_tier": pause_tier,
                    "entered_new_chapter": bool(
                        has_explicit_chapters and s_idx > 0 and scene_chapters[s_idx] != scene_chapters[s_idx - 1]
                    ),
                    "safe_scene_stem": safe_scene_stem,
                    "visual_template": visual_template,
                    "pause_after_ms": pause_after_ms,
                    "pause_before_frames_video": pause_before_frames_video,
                    "pause_before_ms": pause_before_ms,
                    "raw_narration": raw_narration,
                    "display_text": display_text,
                    "tts_text": tts_text,
                    "display_to_tts_spans": display_to_tts_spans,
                }
            )
            mlx_specs.append((s_idx, scene_id, tts_text))

        # Step 2: Whole-scene TTS synthesis (never per-subtitle-line)
        doubao_specs = [(s_idx, ps["scene_id"], ps["display_text"]) for s_idx, ps in enumerate(prepped_scenes)]
        doubao_key_map, doubao_stats = _prepare_doubao_scene_cache(
            scene_specs=doubao_specs,
            cache_path=cache_path,
            backend=eff_backend,
            doubao_voice=eff_doubao_voice,
            doubao_speed=eff_doubao_speed,
        )
        fallback_mlx_specs = [sp for sp in mlx_specs if sp[0] not in doubao_key_map]
        mlx_backend_for_remaining = (
            "mlx_clone" if (eff_backend == "doubao_tts" and fallback_mlx_specs) else eff_backend
        )
        mlx_key_map, mlx_stats = _prepare_mlx_scene_cache(
            scene_specs=fallback_mlx_specs,
            cache_path=cache_path,
            tmp_dir=tmp_dir,
            backend=mlx_backend_for_remaining,
            ref_audio_path=ref_audio_path,
            ref_text_path=ref_text_path,
            mlx_speed=mlx_speed,
            mlx_atempo=mlx_atempo,
        )
        if eff_backend == "doubao_tts":
            mlx_stats["doubao_stats"] = doubao_stats
            if doubao_stats.get("active_backend") == "doubao_tts":
                mlx_stats["active_backend"] = "doubao_tts"
                mlx_stats["tts_elapsed_sec"] = doubao_stats.get("tts_elapsed_sec", 0.0)
        preferred_key_map = {**mlx_key_map, **doubao_key_map}
        fresh_idxs = set(mlx_stats.get("newly_synthesized_indices") or []) | set(
            doubao_stats.get("newly_synthesized_indices") or []
        )
        vad_specs: list[tuple[str, Path, Path]] = []
        raw_scene_records: list[dict[str, Any]] = []
        for s_idx, ps in enumerate(prepped_scenes):
            scene_wav, _raw_frames, fallback_bounds, hash_key, cached, used_backend = _synthesize_or_load_cached_scene_tts(
                scene_id=ps["scene_id"],
                scene_tts_text=ps["tts_text"],
                voice=eff_voice,
                rate=eff_rate,
                cache_path=cache_path,
                tmp_dir=tmp_dir,
                tmp_stem=f"{s_idx:03d}_{ps['safe_scene_stem']}",
                preferred_hash_key=preferred_key_map.get(s_idx),
            )
            if s_idx in fresh_idxs:
                cached = False
            backends_used.add(used_backend)
            if cached:
                cache_hits += 1
            else:
                cache_misses += 1

            vad_wav = tmp_dir / f"{s_idx:03d}_{ps['safe_scene_stem']}_vad.wav"
            faded_wav = tmp_dir / f"{s_idx:03d}_{ps['safe_scene_stem']}_faded.wav"
            vad_specs.append((ps["scene_id"], scene_wav, vad_wav))
            raw_scene_records.append(
                {
                    "ps": ps,
                    "raw_wav": scene_wav,
                    "raw_frames": _raw_frames,
                    "hash_key": hash_key,
                    "cached": cached,
                    "used_backend": used_backend,
                    "fallback_bounds": fallback_bounds,
                    "vad_wav": vad_wav,
                    "faded_wav": faded_wav,
                }
            )

        # Step 3a: silero-vad silence compression + 15ms afade on each scene clip
        vad_results, vad_elapsed = _run_silero_vad_trim_batch(vad_specs, tmp_dir)
        mlx_stats["vad_elapsed_sec"] = vad_elapsed
        voice_track_path = resolved_out_dir / "voice_track.wav"

        def _assemble_loudnorm_and_align(vad_items: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]], dict[str, Any], list[tuple[Path, str]], dict[str, Any], list[dict[str, Any]], dict[int, list[dict[str, Any]]]]:
            loc_cur_frames = intro_frames
            loc_pcm: list[bytes] = (
                [b"\x00" * (intro_frames * CHANNELS * SAMPLE_WIDTH)] if intro_frames > 0 else []
            )
            loc_windows: list[dict[str, Any]] = []
            loc_pre_norm: list[tuple[Path, Path, str]] = []

            for s_idx, rec in enumerate(raw_scene_records):
                ps = rec["ps"]
                scene_frames = _apply_edge_afade_wav(rec["vad_wav"], rec["faded_wav"], fade_ms=15.0)
                with wave.open(str(rec["faded_wav"]), "rb") as wf:
                    scene_pcm = wf.readframes(scene_frames)

                pause_before_ms = ps["pause_before_ms"]
                pause_after_ms = ps["pause_after_ms"]
                pause_before_samples = max(0, round(pause_before_ms * SAMPLE_RATE / 1000.0))
                pause_before_pcm = b"\x00" * (pause_before_samples * CHANNELS * SAMPLE_WIDTH)
                pause_frames = max(0, round(pause_after_ms * SAMPLE_RATE / 1000.0))
                min_buffer_samples = round(MIN_SCENE_TAIL_BUFFER_MS * SAMPLE_RATE / 1000.0)
                if pause_before_samples + pause_frames < min_buffer_samples:
                    pause_frames = min_buffer_samples - pause_before_samples
                    pause_after_ms = round(pause_frames * 1000.0 / SAMPLE_RATE)
                    ps["pause_after_ms"] = pause_after_ms
                pause_pcm = b"\x00" * (pause_frames * CHANNELS * SAMPLE_WIDTH)
                if pause_before_samples > 0:
                    loc_pcm.append(pause_before_pcm)
                loc_pcm.append(scene_pcm)
                if pause_frames > 0:
                    loc_pcm.append(pause_pcm)

                scene_pre_norm = tmp_dir / f"scene_prenorm_{s_idx:03d}.wav"
                with wave.open(str(scene_pre_norm), "wb") as wf:
                    wf.setnchannels(CHANNELS)
                    wf.setsampwidth(SAMPLE_WIDTH)
                    wf.setframerate(SAMPLE_RATE)
                    if pause_before_samples > 0:
                        wf.writeframes(pause_before_pcm)
                    wf.writeframes(scene_pcm)
                    if pause_frames > 0:
                        wf.writeframes(pause_pcm)

                scene_out_wav = audio_out_dir / f"{ps['safe_scene_stem']}.wav"
                loc_pre_norm.append((scene_pre_norm, scene_out_wav, f"{ps['safe_scene_stem']}.wav"))

                total_scene_frames = pause_before_samples + scene_frames + pause_frames
                scene_start_ms = round(loc_cur_frames * 1000.0 / SAMPLE_RATE)
                speech_offset_ms = round(pause_before_samples * 1000.0 / SAMPLE_RATE)
                speech_audio_ms = scene_frames * 1000.0 / SAMPLE_RATE
                speech_duration_ms = round(speech_audio_ms)
                duration_ms = round(total_scene_frames * 1000.0 / SAMPLE_RATE)
                scene_audio_end_ms = round((loc_cur_frames + pause_before_samples + scene_frames) * 1000.0 / SAMPLE_RATE)
                scene_end_ms = round((loc_cur_frames + total_scene_frames) * 1000.0 / SAMPLE_RATE)

                loc_windows.append(
                    {
                        "scene_id": ps["scene_id"],
                        "scene_start_ms": scene_start_ms,
                        "speech_offset_ms": speech_offset_ms,
                        "speech_global_start_ms": scene_start_ms + speech_offset_ms,
                        "speech_global_end_ms": scene_audio_end_ms,
                        "speech_audio_ms": speech_audio_ms,
                        "speech_duration_ms": speech_duration_ms,
                        "duration_ms": duration_ms,
                        "scene_audio_end_ms": scene_audio_end_ms,
                        "scene_end_ms": scene_end_ms,
                        "vad_stats": vad_items[s_idx] if s_idx < len(vad_items) else {},
                    }
                )
                loc_cur_frames += total_scene_frames

            raw_voice_track = tmp_dir / "voice_track_raw.wav"
            with wave.open(str(raw_voice_track), "wb") as wf:
                wf.setnchannels(CHANNELS)
                wf.setsampwidth(SAMPLE_WIDTH)
                wf.setframerate(SAMPLE_RATE)
                for seg in loc_pcm:
                    wf.writeframes(seg)

            loc_loudness = _loudnorm_wav_two_pass(raw_voice_track, voice_track_path, target_lufs=VOICE_TARGET_LUFS)
            gain_db = float(loc_loudness.get("gain_db") or 0.0)
            loc_per_scene_wavs: list[tuple[Path, str]] = []
            for src_p, dst_p, wav_name in loc_pre_norm:
                _apply_volume_db_wav(src_p, dst_p, gain_db)
                loc_per_scene_wavs.append((dst_p, wav_name))

            scene_align_segments: list[dict[str, Any]] = []
            scene_align_texts: list[str] = []
            for s_idx, rec in enumerate(raw_scene_records):
                st_txt = protect_tts_phrases(normalize_zh_numbers_for_tts(rec["ps"]["display_text"])).strip()
                if not st_txt:
                    continue
                scene_align_texts.append(st_txt)
                win = loc_windows[s_idx]
                scene_align_segments.append(
                    {
                        "scene_id": rec["ps"]["scene_id"],
                        "text": st_txt,
                        "speech_global_start_ms": win["speech_global_start_ms"],
                        "speech_global_end_ms": win["speech_global_end_ms"],
                    }
                )
            full_align_text = " ".join(scene_align_texts)
            loc_align_res = _run_stable_ts_align(voice_track_path, full_align_text, tmp_dir, scene_segments=scene_align_segments)
            loc_global_words = list(loc_align_res.get("words") or [])
            loc_per_scene_bounds = _split_global_words_to_scenes(loc_global_words, loc_windows)
            return (
                loc_cur_frames,
                loc_windows,
                loc_loudness,
                loc_per_scene_wavs,
                loc_align_res,
                loc_global_words,
                loc_per_scene_bounds,
            )

        (
            cur_frames,
            scene_windows,
            voice_loudness,
            per_scene_wav_paths,
            align_res,
            global_words,
            per_scene_boundaries,
        ) = _assemble_loudnorm_and_align(vad_results)
        mlx_stats["align_elapsed_sec"] = align_res.get("elapsed_sec", 0.0)

        # Step 4b: Whisper-confidence + clause-slur + mid-phrase-split self-healing retry (single pass)
        if os.environ.get("AUDIO_WHISPER_RETRY", "1") != "0" and "mlx_clone" in backends_used:
            flagged_mlx = _evaluate_low_confidence_mlx_scenes(
                raw_scene_records,
                per_scene_boundaries,
                alignment_backend=align_res.get("backend"),
            )
            if flagged_mlx:
                retried_info = _retry_low_confidence_mlx_scenes(
                    flagged_scenes=flagged_mlx,
                    raw_scene_records=raw_scene_records,
                    cache_path=cache_path,
                    tmp_dir=tmp_dir,
                    ref_audio_path=ref_audio_path,
                    ref_text_path=ref_text_path,
                    mlx_speed=mlx_speed,
                    mlx_atempo=mlx_atempo,
                    retry_steps=28,
                )
                if retried_info:
                    retry_vad_specs = [
                        (
                            raw_scene_records[it["idx"]]["ps"]["scene_id"],
                            raw_scene_records[it["idx"]]["raw_wav"],
                            raw_scene_records[it["idx"]]["vad_wav"],
                        )
                        for it in retried_info
                    ]
                    retry_vad_res, retry_vad_elapsed = _run_silero_vad_trim_batch(retry_vad_specs, tmp_dir)
                    mlx_stats["vad_elapsed_sec"] = round(float(mlx_stats.get("vad_elapsed_sec") or 0.0) + retry_vad_elapsed, 3)
                    for r_i, it in enumerate(retried_info):
                        if r_i < len(retry_vad_res) and it["idx"] < len(vad_results):
                            vad_results[it["idx"]] = retry_vad_res[r_i]
                    (
                        cur_frames,
                        scene_windows,
                        voice_loudness,
                        per_scene_wav_paths,
                        align_res,
                        global_words,
                        per_scene_boundaries,
                    ) = _assemble_loudnorm_and_align(vad_results)
                    mlx_stats["align_elapsed_sec"] = round(
                        float(mlx_stats.get("align_elapsed_sec") or 0.0) + float(align_res.get("elapsed_sec") or 0.0),
                        3,
                    )
                    mlx_stats["retried_scenes"] = retried_info

        scene_metas: list[dict[str, Any]] = []
        all_lines_flat: list[dict[str, Any]] = []
        all_sfx_cues: list[dict[str, Any]] = []
        speech_intervals_ms: list[list[int]] = []
        abnormal_pause_warnings: list[dict[str, Any]] = []
        clause_slur_warnings: list[dict[str, Any]] = []

        for s_idx, rec in enumerate(raw_scene_records):
            ps = rec["ps"]
            win = scene_windows[s_idx]
            scene = ps["scene"]
            scene_id = ps["scene_id"]
            safe_scene_stem = ps["safe_scene_stem"]
            visual_template = ps["visual_template"]
            pause_after_ms = ps["pause_after_ms"]
            pause_before_frames_video = ps["pause_before_frames_video"]
            raw_narration = ps["raw_narration"]
            display_text = ps["display_text"]
            tts_text = ps["tts_text"]
            display_to_tts_spans = ps["display_to_tts_spans"]

            scene_start_ms = win["scene_start_ms"]
            speech_offset_ms = win["speech_offset_ms"]
            speech_audio_ms = win["speech_audio_ms"]
            speech_duration_ms = win["speech_duration_ms"]
            duration_ms = win["duration_ms"]
            scene_audio_end_ms = win["scene_audio_end_ms"]
            scene_end_ms = win["scene_end_ms"]

            start_frame = round(scene_start_ms * eff_fps / 1000.0)
            end_frame = round(scene_end_ms * eff_fps / 1000.0)
            duration_in_frames = max(1, end_frame - start_frame)

            stable_bounds = per_scene_boundaries.get(s_idx) or []
            scene_pause_warns = _detect_abnormal_char_pauses(
                scene_id=scene_id,
                boundaries=stable_bounds,
                display_text=display_text,
                alignment_backend=align_res.get("backend"),
                vad_wav=rec.get("vad_wav"),
                scene_start_ms=scene_start_ms,
                speech_offset_ms=speech_offset_ms,
            )
            abnormal_pause_warnings.extend(scene_pause_warns)
            scene_slur_warns = _detect_clause_slurs(
                scene_id=scene_id,
                boundaries=stable_bounds,
                display_text=display_text,
                alignment_backend=align_res.get("backend"),
                vad_wav=rec.get("vad_wav"),
                scene_start_ms=scene_start_ms,
                speech_offset_ms=speech_offset_ms,
            )
            clause_slur_warnings.extend(scene_slur_warns)

            boundaries = stable_bounds
            if not boundaries and rec["fallback_bounds"]:
                boundaries = _rescale_fallback_boundaries(
                    rec["fallback_bounds"],
                    rec["raw_frames"],
                    speech_audio_ms,
                )
            captions: list[dict[str, Any]] = []
            for wb in boundaries:
                c_start = max(0, round(float(wb["offset_ms"]) + speech_offset_ms))
                c_end = max(
                    c_start + 1,
                    round(float(wb["offset_ms"]) + float(wb["duration_ms"]) + speech_offset_ms),
                )
                captions.append(
                    {
                        "text": str(wb["text"]),
                        "startMs": c_start,
                        "endMs": c_end,
                        "globalStartMs": scene_start_ms + c_start,
                        "globalEndMs": scene_start_ms + c_end,
                    }
                )
            if not captions and display_text:
                captions = [
                    {
                        "text": display_text,
                        "startMs": speech_offset_ms,
                        "endMs": speech_offset_ms + max(100, speech_duration_ms),
                        "globalStartMs": scene_start_ms + speech_offset_ms,
                        "globalEndMs": scene_start_ms + speech_offset_ms + max(100, speech_duration_ms),
                    }
                ]

            wb_stream, wb_times = _build_wb_timeline(boundaries, normalize_numbers=bool(boundaries))
            tts_norm, tts_char_to_norm = _build_norm_with_char_map(tts_text)
            tts_to_wb = _map_stream_to_wb(tts_norm, wb_stream)

            sfx_triggers_ms: list[dict[str, Any]] = []
            scene_sfx_meta: list[dict[str, Any]] = []
            for cue in scene.get("sfxCues") or []:
                if not isinstance(cue, dict):
                    continue
                sound_name = str(cue.get("sound") or cue.get("type") or "").strip()
                if not sound_name:
                    continue
                sound_stem = sound_name[:-4] if sound_name.lower().endswith(".wav") else sound_name
                trigger = str(
                    cue.get("trigger")
                    or ("keyword" if cue.get("triggerKeyword") else "scene_start")
                ).strip()
                volume = float(cue.get("volume") if cue.get("volume") is not None else 0.45)
                kw = str(cue.get("triggerKeyword") or "").strip()

                if cue.get("offsetMs") is not None and not cue.get("trigger"):
                    at_ms = max(0, int(cue["offsetMs"]))
                elif trigger == "scene_start":
                    at_ms = 0
                elif trigger == "scene_end":
                    at_ms = max(0, speech_duration_ms - 120)
                elif trigger == "keyword":
                    occ = int(cue.get("occurrence") or 0)
                    at_ms = _locate_keyword_at_ms(
                        trigger_keyword=kw,
                        raw_narration=raw_narration,
                        display_text=display_text,
                        tts_text=tts_text,
                        display_to_tts_spans=display_to_tts_spans,
                        tts_norm=tts_norm,
                        tts_char_to_norm=tts_char_to_norm,
                        tts_to_wb=tts_to_wb,
                        wb_stream=wb_stream,
                        wb_times=wb_times,
                        speech_duration_ms=speech_audio_ms,
                        occurrence=occ,
                    )
                else:
                    at_ms = max(0, int(cue.get("offsetMs") or 0))

                at_ms += speech_offset_ms
                global_ms = max(0, scene_start_ms + at_ms)
                sfx_file = _resolve_sfx_file(sound_stem, sfx_root)

                is_ch_trans_cue = bool(
                    ps["entered_new_chapter"] and trigger in ("", "scene_start", "transition")
                )
                trig_entry: dict[str, Any] = {
                    "sound": sound_stem,
                    "trigger": trigger,
                    "atMs": at_ms,
                    "globalMs": global_ms,
                    "volume": volume,
                }
                if trigger == "keyword" and kw:
                    trig_entry["triggerKeyword"] = kw
                if is_ch_trans_cue:
                    trig_entry["is_chapter_transition"] = True
                sfx_triggers_ms.append(trig_entry)

                cue_meta: dict[str, Any] = {
                    "scene_id": scene_id,
                    "type": sound_stem,
                    "sound": sound_stem,
                    "trigger": trigger,
                    "offset_ms": at_ms,
                    "time_ms": global_ms,
                    "frame": round(global_ms * eff_fps / 1000.0),
                    "volume": volume,
                    "sfx_path": str(sfx_file),
                }
                if trigger == "keyword" and kw:
                    cue_meta["triggerKeyword"] = kw
                if is_ch_trans_cue:
                    cue_meta["is_chapter_transition"] = True
                scene_sfx_meta.append(cue_meta)
                all_sfx_cues.append(cue_meta)

            raw_subs = scene.get("subtitles") if isinstance(scene.get("subtitles"), list) else []
            norm_subs = _prepare_scene_subtitles_max14(raw_subs, display_text)
            scene["subtitles"] = norm_subs
            scene_lines_out = _align_storyboard_subtitles(
                raw_subs=norm_subs,
                boundaries=boundaries,
                speech_audio_ms=speech_audio_ms,
                speech_duration_ms=speech_duration_ms,
                duration_ms=duration_ms,
                duration_in_frames=duration_in_frames,
                fps=eff_fps,
                scene_id=scene_id,
                scene_start_ms=scene_start_ms,
                speech_offset_ms=speech_offset_ms,
                all_lines_flat=all_lines_flat,
                normalize_numbers=bool(boundaries) or (rec["used_backend"] == "mlx_clone"),
                raw_narration=raw_narration,
            )

            if boundaries:
                rel_sp_start = max(0.0, float(boundaries[0]["offset_ms"]))
                rel_sp_end = min(
                    speech_audio_ms,
                    max(float(b["offset_ms"]) + float(b["duration_ms"]) for b in boundaries),
                )
                if speech_audio_ms - rel_sp_end > 180.0:
                    rel_sp_end = speech_audio_ms
                speech_start_ms = round(scene_start_ms + speech_offset_ms + rel_sp_start)
                speech_end_ms = round(scene_start_ms + speech_offset_ms + max(rel_sp_start + 50.0, rel_sp_end))
            else:
                speech_start_ms = scene_start_ms + speech_offset_ms
                speech_end_ms = scene_audio_end_ms
            speech_intervals_ms.append([speech_start_ms, speech_end_ms])

            scene_out_wav = audio_out_dir / f"{safe_scene_stem}.wav"
            audio_rel_path = Path(
                os.path.relpath(scene_out_wav, target_storyboard.parent)
            ).as_posix()
            public_rel_path = (
                f"episodes/{episode_id}/audio/{safe_scene_stem}.wav"
                if sync_public
                else None
            )

            scene["audio"] = {
                "audioPath": audio_rel_path,
                "publicPath": public_rel_path,
                "durationMs": duration_ms,
                "speechDurationMs": speech_duration_ms,
                "pauseAfterMs": pause_after_ms,
                "pauseBeforeFrames": pause_before_frames_video,
                "durationInFrames": duration_in_frames,
                "startMs": scene_start_ms,
                "endMs": scene_end_ms,
                "startFrame": start_frame,
                "endFrame": end_frame,
                "captions": captions,
                "sfxTriggersMs": sfx_triggers_ms,
            }

            scene_metas.append(
                {
                    "id": scene_id,
                    "chapter": ps["chapter"],
                    "pause_tier": ps["pause_tier"],
                    "visualType": visual_template,
                    "cache_key": rec["hash_key"],
                    "cached": rec["cached"],
                    "tts_text": tts_text,
                    "pause_after_ms": pause_after_ms,
                    "start_ms": scene_start_ms,
                    "audio_end_ms": scene_audio_end_ms,
                    "end_ms": scene_end_ms,
                    "speech_start_ms": speech_start_ms,
                    "speech_end_ms": speech_end_ms,
                    "start_frame": start_frame,
                    "end_frame": end_frame,
                    "vad_stats": win["vad_stats"],
                    "abnormal_pause_warnings": scene_pause_warns,
                    "clause_slur_warnings": scene_slur_warns,
                    "audio_path": str(scene_out_wav),
                    "sfx_cues": scene_sfx_meta,
                    "lines": scene_lines_out,
                }
            )

    total_duration_ms = round(cur_frames * 1000.0 / SAMPLE_RATE)
    total_duration_sec = round(total_duration_ms / 1000.0, 3)
    speech_ms_total = sum(max(0, e - s) for s, e in speech_intervals_ms)
    chars_per_sec = round(total_spoken_chars / max(0.001, total_duration_sec), 3)
    speech_chars_per_sec = round(
        total_spoken_chars / max(0.001, speech_ms_total / 1000.0), 3
    )

    eff_tts_backend_label = (
        "doubao_tts"
        if backends_used == {"doubao_tts"}
        else (
            "mlx_clone"
            if backends_used == {"mlx_clone"}
            else (
                "edge_tts"
                if "edge_tts" in backends_used and not (backends_used - {"edge_tts"})
                else ",".join(sorted(backends_used)) or eff_backend
            )
        )
    )
    voice_label = (
        f"doubao_tts:{doubao_stats['voice_id']}"
        if eff_tts_backend_label == "doubao_tts"
        else ("mlx_clone:voice_ref" if eff_tts_backend_label == "mlx_clone" else eff_voice)
    )
    rate_label = (
        f"speed={eff_doubao_speed:.2f}"
        if eff_tts_backend_label == "doubao_tts"
        else (f"atempo={mlx_atempo:.2f}" if eff_tts_backend_label == "mlx_clone" else eff_rate)
    )
    voice_meta: dict[str, Any] = {
        "synthesis_mode": "whole_scene_tts_vad_loudnorm_stable_ts",
        "tts_backend": eff_tts_backend_label,
        "alignment_backend": align_res.get("backend"),
        "mlx_stats": mlx_stats,
        "voice_loudness": voice_loudness,
        "episode_id": episode_id,
        "voice": voice_label,
        "rate": rate_label,
        "fps": eff_fps,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "intro_ms": eff_intro_ms,
        "default_pause_after_ms": eff_default_pause,
        "total_duration_ms": total_duration_ms,
        "total_duration_sec": total_duration_sec,
        "total_frames": round(total_duration_ms * eff_fps / 1000.0),
        "speech_duration_ms": speech_ms_total,
        "effective_chars": effective_chars_no_punct,
        "total_chars": total_spoken_chars,
        "chars_per_sec": chars_per_sec,
        "speech_chars_per_sec": speech_chars_per_sec,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "phrase_warnings": phrase_warnings,
        "abnormal_pause_warnings": abnormal_pause_warnings,
        "clause_slur_warnings": clause_slur_warnings,
        "whisper_qa_warnings": [],
        "voice_track_path": str(voice_track_path),
        "word_timestamps": global_words,
        "bgm_ducking": {
            "enabled": resolved_bgm is not None,
            "base_db": base_db,
            "duck_db": duck_db,
            "base_gain": round(10.0 ** (base_db / 20.0), 5),
            "duck_gain": round(10.0 ** (duck_db / 20.0), 5),
            "attack_ms": eff_attack_ms,
            "release_ms": eff_release_ms,
            "outro_fade_ms": eff_outro_ms,
            "speech_intervals_ms": speech_intervals_ms,
        },
        "sfx_cues": all_sfx_cues,
        "scenes": scene_metas,
        "lines": all_lines_flat,
    }
    meta_path = resolved_out_dir / "voice_meta.json"
    meta_path.write_text(json.dumps(voice_meta, ensure_ascii=False, indent=2), encoding="utf-8")

    extra_srt_dirs = [target_storyboard.parent] if target_storyboard.parent != resolved_out_dir else None
    en_srt_name = resolve_en_srt_filename(target_storyboard, episode_id)
    subs = export_subtitles(
        voice_meta,
        resolved_out_dir,
        extra_en_srt_dirs=extra_srt_dirs,
        en_srt_filename=en_srt_name,
    )
    master_out_path = resolved_out_dir / master_name
    mix_res = mix_master_audio(
        voice_meta=voice_meta,
        out_path=master_out_path,
        bgm_path=resolved_bgm,
        sfx_dir=sfx_root,
        base_db=base_db,
        duck_db=duck_db,
        attack_ms=eff_attack_ms,
        release_ms=eff_release_ms,
        outro_fade_ms=eff_outro_ms,
    )

    public_episode_dir: Path | None = None
    if sync_public:
        public_episode_dir = Path(public_dir).resolve() / "episodes" / episode_id
        public_audio_dir = public_episode_dir / "audio"
        public_audio_dir.mkdir(parents=True, exist_ok=True)
        for src_wav, wav_name in per_scene_wav_paths:
            dst_wav = public_audio_dir / wav_name
            if src_wav.resolve() != dst_wav.resolve():
                shutil.copy2(src_wav, dst_wav)
        dst_master = public_episode_dir / master_name
        if master_out_path.resolve() != dst_master.resolve():
            shutil.copy2(master_out_path, dst_master)

    master_rel_path = Path(
        os.path.relpath(master_out_path, target_storyboard.parent)
    ).as_posix()
    storyboard["masterAudioPath"] = master_rel_path
    storyboard["masterAudioPublicPath"] = (
        f"episodes/{episode_id}/{master_name}" if sync_public else None
    )
    storyboard["enSrtPath"] = Path(os.path.relpath(subs["en_srt"], target_storyboard.parent)).as_posix()

    target_storyboard.parent.mkdir(parents=True, exist_ok=True)
    tmp_sb = target_storyboard.with_suffix(".json.tmp")
    tmp_sb.write_text(
        json.dumps(storyboard, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp_sb.replace(target_storyboard)

    return {
        "storyboard_path": str(target_storyboard),
        "episode_id": episode_id,
        "voice_meta_path": str(meta_path),
        "voice_track_path": str(voice_track_path),
        "subtitles_srt": str(subs["srt"]),
        "subtitles_vtt": str(subs["vtt"]),
        "en_srt": str(subs["en_srt"]),
        "master_audio_path": str(master_out_path),
        "master_audio_rel_path": master_rel_path,
        "master_audio_public_path": storyboard["masterAudioPublicPath"],
        "public_episode_dir": str(public_episode_dir) if public_episode_dir else None,
        "scene_audio_paths": [str(p) for p, _ in per_scene_wav_paths],
        "voice_meta": voice_meta,
        "mix_res": mix_res,
        "storyboard": storyboard,
    }


def run_self_test(
    bgm_path: Path = DEFAULT_BGM_PATH,
    sfx_dir: Path = DEFAULT_SFX_DIR,
) -> int:
    """Run comprehensive end-to-end self-test verifying legacy scenes + storyboard backfill & 8 SFX."""
    test_root = DEFAULT_CACHE_DIR / "self_test"
    if test_root.exists():
        shutil.rmtree(test_root)
    test_cache = test_root / "tts_cache"
    out_dir = test_root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    sample_scenes: list[dict[str, Any]] = [
        {
            "id": "scene_01_hook",
            "visualType": "intro_and_terminal",
            "pauseAfterMs": 400,
            "lines": [
                {
                    "raw": "问一句我这样改{行|xíng|形}不行？",
                    "en": "can I tweak this line with AI?",
                    "highlights": ["改行"],
                },
                {
                    "raw": "AI其实没有真记忆，",
                    "en": "AI actually has no real memory.",
                    "highlights": ["AI", "真记忆"],
                },
                {
                    "raw": "用对这三步提示词就够了！",
                    "en": "these three prompt steps are enough!",
                    "highlights": ["提示词"],
                },
            ],
            "sfxCues": [
                {"type": "whoosh", "offsetMs": 0, "volume": 0.40},
                {"type": "typing", "offsetMs": 320, "volume": 0.38},
                {"type": "click", "offsetMs": 880, "volume": 0.42},
                {"type": "pop", "offsetMs": 1450, "volume": 0.42},
            ],
        },
        {
            "id": "scene_02_action",
            "visualType": "highlight_and_alert",
            "pauseAfterMs": 400,
            "lines": [
                {
                    "raw": "先锁定核心规则别乱删，",
                    "en": "lock core rules first without deleting;",
                    "highlights": ["核心规则"],
                },
                {
                    "raw": "每次让AI输出前先自检一遍。",
                    "en": "let AI self-check before every output:",
                    "highlights": ["AI", "自检"],
                },
            ],
            "sfxCues": [
                {"type": "swipe", "offsetMs": 80, "volume": 0.40},
                {"type": "thud", "offsetMs": 720, "volume": 0.35},
                {"type": "ding", "offsetMs": 1500, "volume": 0.42},
            ],
        },
    ]

    print("=== [1/6] First TTS Synthesis (expect cache_misses=2, cached=False) ===")
    meta_pass1 = synthesize_scenes_cached(
        scenes=sample_scenes,
        out_dir=out_dir,
        cache_dir=test_cache,
        sfx_dir=sfx_dir,
    )
    assert meta_pass1["synthesis_mode"] == "whole_scene_tts_vad_loudnorm_stable_ts"
    assert meta_pass1["cache_misses"] == 2 and meta_pass1["cache_hits"] == 0, meta_pass1
    assert all(s["cached"] is False for s in meta_pass1["scenes"])

    print("=== [2/6] Second TTS Synthesis (expect MD5 cache hit: cache_hits=2, cached=True) ===")
    meta_pass2 = synthesize_scenes_cached(
        scenes=sample_scenes,
        out_dir=out_dir,
        cache_dir=test_cache,
        sfx_dir=sfx_dir,
    )
    assert meta_pass2["cache_hits"] == 2 and meta_pass2["cache_misses"] == 0, meta_pass2
    assert all(s["cached"] is True for s in meta_pass2["scenes"])

    # Verify dual-track separation & no AI->诶爱 corruption
    s1_tts = meta_pass2["scenes"][0]["tts_text"]
    s1_zh_line0 = meta_pass2["scenes"][0]["lines"][0]["zh"]
    s1_en_line0 = meta_pass2["scenes"][0]["lines"][0]["en"]
    assert "形" in s1_tts and "{" not in s1_tts, f"Unexpected TTS text: {s1_tts}"
    assert "AI" in s1_tts and "诶爱" not in s1_tts, f"AI replacement leaked: {s1_tts}"
    assert s1_zh_line0 == "问一句我这样改行不行？", f"Unexpected zh clean: {s1_zh_line0}"
    assert s1_en_line0 == "Can I tweak this line with AI?", f"Unexpected en clean: {s1_en_line0}"
    assert clean_zh("末尾逗号应该去掉，") == "末尾逗号应该去掉"
    assert clean_en("lowercase start,") == "Lowercase start"
    assert clean_en("preserve question?") == "Preserve question?"

    print("=== [3/6] Inter-Scene Pause (250-350ms), Zero-Latency Intro (0ms) & -14 LUFS Voice Verification ===")
    sc0, sc1 = meta_pass2["scenes"][0], meta_pass2["scenes"][1]
    assert sc0["start_ms"] == 0, f"Expected zero-latency intro 0ms, got {sc0['start_ms']}"
    gap_ms = sc1["start_ms"] - sc0["audio_end_ms"]
    assert 248 <= gap_ms <= 352, f"Expected 250-350ms gap, got {gap_ms}ms"
    v_lufs = meta_pass2["voice_loudness"].get("output_lufs")
    assert v_lufs is not None and -15.5 <= v_lufs <= -12.5, meta_pass2["voice_loudness"]

    print("=== [4/6] Bilingual & English-Only Subtitle Export (en.srt UTF-8 no BOM) ===")
    subs = export_subtitles(meta_pass2, out_dir)
    srt_text = subs["srt"].read_text(encoding="utf-8")
    vtt_text = subs["vtt"].read_text(encoding="utf-8")
    en_srt_bytes = subs["en_srt"].read_bytes()
    assert not en_srt_bytes.startswith(b"\xef\xbb\xbf"), "en.srt must NOT contain UTF-8 BOM"
    en_srt_text = en_srt_bytes.decode("utf-8")
    assert re.search(r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}", en_srt_text), en_srt_text
    assert "问一句" not in en_srt_text and "Can I tweak this line with AI?" in en_srt_text
    assert "-->" in srt_text and "Can I tweak this line with AI?" in srt_text
    assert vtt_text.startswith("WEBVTT") and "Lock core rules first without deleting" in vtt_text

    print("=== [5/6] Semantic SFX (Non-Repetitive) + -27 LUFS Sidechain BGM Master Mix & FFprobe Check ===")
    master_mp3 = out_dir / "master_audio.mp3"
    mix_res = mix_master_audio(
        voice_meta=meta_pass2,
        out_path=master_mp3,
        bgm_path=bgm_path,
        sfx_dir=sfx_dir,
    )
    assert mix_res["sfx_mixed_count"] >= 5, f"Expected >=5 semantic SFX mixed, got {mix_res['sfx_mixed_count']}"
    assert mix_res["max_volume_db"] is not None and mix_res["max_volume_db"] <= -0.3, mix_res
    assert mix_res["integrated_lufs"] is not None and -15.5 <= mix_res["integrated_lufs"] <= -12.5, mix_res

    streams = mix_res["probe"].get("streams", [])
    assert streams and streams[0]["codec_name"] == "mp3", streams
    assert int(streams[0]["sample_rate"]) == 44100, streams
    assert int(streams[0]["channels"]) == 2, streams

    print("=== [6/6] Storyboard Native Ingestion, Keyword SFX, Particle Pour & In-Place Backfill ===")
    sb_dir = test_root / "storyboard_case"
    sb_dir.mkdir(parents=True, exist_ok=True)
    sb_public_dir = test_root / "public_sync"
    sb_path = sb_dir / "storyboard-selftest.json"
    sb_payload: dict[str, Any] = {
        "schemaVersion": "1.0",
        "episodeId": "selftest-20261120",
        "title": "让AI写300字为啥总写超",
        "videoConfig": {
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "subtitleBottomOffset": 390,
        },
        "audioConfig": {
            "bgmStyle": "minimal_tech_lofi",
            "bgmVolume": 0.12,
            "duckingVolume": 0.06,
        },
        "scenes": [
            {
                "sceneId": "S1_Hook",
                "visualTemplate": "HookImpact",
                "narration": "让AI写300字，它硬给你憋出600字，末尾还标着共计298字。",
                "visualDirection": "Beat 1 居中砸出300字；Beat 2 红线划掉300字并弹出298字伪造徽章。",
                "onScreenText": ["300字 -> 600字", "共计298字"],
                "sfxCues": [
                    {"trigger": "scene_start", "sound": "low_thud", "volume": 0.55},
                    {"trigger": "keyword", "triggerKeyword": "298字", "sound": "ding", "volume": 0.50},
                    {"trigger": "scene_end", "sound": "particle_pour", "volume": 0.45},
                ],
                "pauseAfterMs": 350,
                "subtitles": [
                    {
                        "zh": "让AI写300字 它硬给你憋出600字",
                        "en": "Ask AI for 300 words and it writes 600",
                        "highlights": ["300字", "600字"],
                    },
                    {
                        "zh": "末尾还标着共计298字",
                        "en": "Then labels it 298 words total",
                        "highlights": ["298字"],
                    },
                ],
                "audio": None,
            },
            {
                "sceneId": "S2_DocProof",
                "visualTemplate": "DocZoomFocus",
                "narration": "翻开底层文档就知道，大约0.6个词块顶一个汉字，像一把把粒子倒进筛子。",
                "visualDirection": "Beat 1 展示暗化文档；Beat 2 放大2.4倍推镜到0.6个词块并触发粒子倾倒。",
                "onScreenText": ["1 汉字 ≈ 0.6 词块"],
                "sfxCues": [
                    {"trigger": "scene_start", "sound": "soft_whoosh", "volume": 0.45},
                    {"trigger": "keyword", "triggerKeyword": "0.6个词块", "sound": "marker_highlight", "volume": 0.55},
                    {"trigger": "keyword", "triggerKeyword": "粒子倒进筛子", "sound": "particle_pour", "volume": 0.48},
                ],
                "pauseAfterMs": 400,
                "subtitles": [
                    {
                        "zh": "翻开底层文档就知道 大约0.6个词块顶一个汉字",
                        "en": "Roughly 0.6 tokens equal one Chinese character",
                        "highlights": ["0.6个词块"],
                    },
                    {
                        "zh": "像一把把粒子倒进筛子",
                        "en": "Like pouring fine particles through a sieve",
                        "highlights": ["粒子"],
                    },
                ],
                "audio": None,
            },
        ],
    }
    sb_path.write_text(json.dumps(sb_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    assert _is_storyboard_payload(sb_payload)

    sb_res1 = process_storyboard(
        storyboard_path=sb_path,
        cache_dir=test_cache,
        sfx_dir=sfx_dir,
        bgm_path=bgm_path if bgm_path != DEFAULT_BGM_PATH else None,
        public_dir=sb_public_dir,
    )
    assert sb_res1["voice_meta"]["cache_misses"] == 2
    # Run second time to confirm storyboard MD5 cache hit
    sb_res2 = process_storyboard(
        storyboard_path=sb_path,
        cache_dir=test_cache,
        sfx_dir=sfx_dir,
        bgm_path=bgm_path if bgm_path != DEFAULT_BGM_PATH else None,
        public_dir=sb_public_dir,
    )
    assert sb_res2["voice_meta"]["cache_hits"] == 2 and sb_res2["voice_meta"]["cache_misses"] == 0

    reloaded_sb = json.loads(sb_path.read_text(encoding="utf-8"))
    assert reloaded_sb["masterAudioPath"] == "master_audio.mp3", reloaded_sb
    assert reloaded_sb["masterAudioPublicPath"] == "episodes/selftest-20261120/master_audio.mp3"
    assert (sb_dir / "master_audio.mp3").is_file()
    assert (sb_public_dir / "episodes" / "selftest-20261120" / "master_audio.mp3").is_file()

    sb_s0 = reloaded_sb["scenes"][0]
    sb_s1 = reloaded_sb["scenes"][1]
    a0 = sb_s0["audio"]
    a1 = sb_s1["audio"]
    assert a0 is not None and a1 is not None
    assert a0["audioPath"] == "audio/S1_Hook.wav"
    assert a0["publicPath"] == "episodes/selftest-20261120/audio/S1_Hook.wav"
    assert a0["startMs"] == 0 and a0["startFrame"] == 0
    assert a0["durationInFrames"] > 0 and a1["durationInFrames"] > 0
    assert a0["durationMs"] >= a0["speechDurationMs"] + 349
    assert a1["startMs"] == a0["endMs"]
    assert len(a0["captions"]) > 0 and len(a1["captions"]) > 0

    # Verify sfxTriggersMs accuracy for scene_start, keyword, scene_end
    t0 = a0["sfxTriggersMs"]
    assert len(t0) == 3 and t0[0]["sound"] == "low_thud" and t0[0]["atMs"] == 0
    assert t0[1]["sound"] == "ding" and 0 < t0[1]["atMs"] < a0["speechDurationMs"]
    cap_298 = next((c for c in a0["captions"] if "298" in c["text"] or c["text"] in ("二", "二百")), None)
    assert cap_298 is not None and abs(t0[1]["atMs"] - cap_298["startMs"]) <= 150, (t0[1], cap_298)
    assert t0[2]["sound"] == "particle_pour" and t0[2]["atMs"] == max(0, a0["speechDurationMs"] - 120)

    t1 = a1["sfxTriggersMs"]
    assert len(t1) == 3 and t1[0]["sound"] == "soft_whoosh" and t1[0]["atMs"] == 0
    assert t1[1]["sound"] == "marker_highlight" and 0 < t1[1]["atMs"] < a1["speechDurationMs"]
    assert t1[1]["globalMs"] == a1["startMs"] + t1[1]["atMs"]
    assert t1[2]["sound"] == "particle_pour" and t1[1]["atMs"] < t1[2]["atMs"] < a1["speechDurationMs"]

    # Verify per-scene subtitle timestamps & <=14 Chinese chars auto-splitting + en.srt
    assert (sb_dir / "en.srt").is_file(), "en.srt missing next to storyboard"
    for sc in (sb_s0, sb_s1):
        sa = sc["audio"]
        for sub in sc["subtitles"]:
            assert _count_zh_display_len(sub["zh"]) <= MAX_ZH_SUBTITLE_LINE_CHARS, sub
            assert 0 <= sub["startMs"] < sub["endMs"] <= sa["durationMs"], sub
            assert 0 <= sub["startFrame"] < sub["endFrame"] <= sa["durationInFrames"], sub

    # Verify per-scene WAV and master_audio.mp3 via ffprobe
    for wav_rel in (a0["audioPath"], a1["audioPath"]):
        wav_probe = _probe_audio(sb_dir / wav_rel)
        w_streams = wav_probe.get("streams", [])
        assert w_streams and w_streams[0]["codec_name"] == "pcm_s16le", w_streams
        assert int(w_streams[0]["sample_rate"]) == 44100 and int(w_streams[0]["channels"]) == 2

    sb_mix = sb_res2["mix_res"]
    assert sb_mix["sfx_mixed_count"] >= 4, sb_mix
    assert sb_mix["max_volume_db"] is not None and sb_mix["max_volume_db"] <= -0.3, sb_mix
    assert sb_mix["integrated_lufs"] is not None and -15.5 <= sb_mix["integrated_lufs"] <= -12.5, sb_mix
    sb_streams = sb_mix["probe"].get("streams", [])
    assert sb_streams and sb_streams[0]["codec_name"] == "mp3", sb_streams
    assert int(sb_streams[0]["sample_rate"]) == 44100 and int(sb_streams[0]["channels"]) == 2

    summary = {
        "status": "PASS",
        "self_test_dir": str(out_dir),
        "pass1_cache_misses": meta_pass1["cache_misses"],
        "pass2_cache_hits": meta_pass2["cache_hits"],
        "intro_ms": sc0["start_ms"],
        "inter_scene_pause_ms": gap_ms,
        "chars_per_sec": meta_pass2["chars_per_sec"],
        "speech_chars_per_sec": meta_pass2["speech_chars_per_sec"],
        "sfx_mixed_count": mix_res["sfx_mixed_count"],
        "bgm_base_db": mix_res["base_db"],
        "bgm_duck_db": mix_res["duck_db"],
        "master_duration_sec": mix_res["duration_sec"],
        "master_max_volume_db": mix_res["max_volume_db"],
        "master_mean_volume_db": mix_res["mean_volume_db"],
        "storyboard_test": {
            "storyboard": str(sb_path),
            "episode_id": reloaded_sb["episodeId"],
            "s1_duration_in_frames": a0["durationInFrames"],
            "s2_duration_in_frames": a1["durationInFrames"],
            "s1_sfx_triggers": t0,
            "s2_sfx_triggers": t1,
            "bgm_base_db": sb_mix["base_db"],
            "bgm_duck_db": sb_mix["duck_db"],
            "master_duration_sec": sb_mix["duration_sec"],
            "master_max_volume_db": sb_mix["max_volume_db"],
        },
        "outputs": {
            "voice_track": str(out_dir / "voice_track.wav"),
            "voice_meta": str(out_dir / "voice_meta.json"),
            "subtitles_srt": str(subs["srt"]),
            "subtitles_vtt": str(subs["vtt"]),
            "master_audio": str(master_mp3),
            "storyboard_json": str(sb_path),
            "storyboard_master_audio": str(sb_dir / "master_audio.mp3"),
        },
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Tech Watchtower reusable audio, TTS cache, subtitle, storyboard & SFX mixing engine."
    )
    parser.add_argument(
        "input_pos",
        nargs="?",
        type=Path,
        help="Optional positional path to storyboard-{HHMM}.json or scenes.json",
    )
    parser.add_argument("--storyboard", type=Path, help="Path to storyboard-{HHMM}.json (in-place backfill)")
    parser.add_argument("--input", type=Path, help="Path to scenes.json or storyboard-{HHMM}.json")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory (optional for --storyboard; defaults to storyboard parent directory)",
    )
    parser.add_argument(
        "--bgm",
        type=str,
        default=None,
        help=f"BGM track path override (default: audioConfig.bgmStyle or {DEFAULT_BGM_PATH}); pass 'none' to skip BGM",
    )
    parser.add_argument(
        "--sfx-dir",
        type=Path,
        default=DEFAULT_SFX_DIR,
        help="Directory with 8 standard micro-SFX WAV files",
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR, help="MD5 TTS cache directory")
    parser.add_argument("--tts-backend", default=None, choices=["mlx_clone", "doubao_tts", "edge_tts", "mlx", "doubao", "seed_tts", "edge"], help="TTS backend override (default: doubao_tts with auto fallback to mlx_clone -> edge_tts)")
    parser.add_argument("--doubao-voice", default=None, help=f"Doubao Seed TTS 3.0 preset name or speaker ID (default: {DEFAULT_DOUBAO_VOICE})")
    parser.add_argument("--doubao-speed", type=float, default=None, help="Doubao Seed TTS 3.0 speed override (default: audioConfig.doubaoSpeed or per-voice tuned preset)")
    parser.add_argument("--ref-audio", type=Path, default=None, help=f"Reference wav for mlx_clone (default: {DEFAULT_VOICE_REF_DIR / 'ref.wav'})")
    parser.add_argument("--ref-text", type=Path, default=None, help=f"Reference transcript for mlx_clone (default: {DEFAULT_VOICE_REF_DIR / 'ref.txt'})")
    parser.add_argument("--mlx-speed", type=float, default=DEFAULT_MLX_SPEED, help=f"F5-TTS-MLX duration speed factor (default: {DEFAULT_MLX_SPEED})")
    parser.add_argument("--mlx-atempo", type=float, default=DEFAULT_MLX_ATEMPO, help=f"Post-generation ffmpeg atempo factor (default: {DEFAULT_MLX_ATEMPO})")
    parser.add_argument("--voice", default=None, help=f"Edge TTS voice (default: {DEFAULT_VOICE})")
    parser.add_argument("--rate", default=None, help="Edge TTS rate (default: +18%%)")
    parser.add_argument(
        "--intro-ms",
        type=int,
        default=None,
        help=f"Intro silence ms (default: 0 for storyboard, {DEFAULT_INTRO_MS} for legacy scenes.json)",
    )
    parser.add_argument(
        "--pause-ms",
        type=int,
        default=None,
        help=f"Default pauseAfterMs (default: {DEFAULT_PAUSE_AFTER_MS})",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=None,
        help=f"Video FPS for frame timestamps (default: videoConfig.fps or {DEFAULT_FPS})",
    )
    parser.add_argument("--master-name", default="master_audio.mp3", help="Output master filename inside --out-dir")
    parser.add_argument(
        "--no-sync-public",
        action="store_true",
        help="Disable syncing per-scene WAVs and master_audio.mp3 to video-engine/public/episodes/{episodeId}/",
    )
    parser.add_argument(
        "--public-dir",
        type=Path,
        default=DEFAULT_PUBLIC_DIR,
        help=f"Remotion public/ directory for episode audio sync (default: {DEFAULT_PUBLIC_DIR})",
    )
    parser.add_argument("--self-test", action="store_true", help="Run built-in end-to-end verification suite")
    args = parser.parse_args()

    if args.self_test:
        bgm = DEFAULT_BGM_PATH if args.bgm is None else (None if args.bgm.lower() == "none" else Path(args.bgm))
        return run_self_test(bgm_path=bgm or DEFAULT_BGM_PATH, sfx_dir=args.sfx_dir)

    input_path = args.storyboard or args.input or args.input_pos
    if input_path is None:
        parser.error("--storyboard, --input, positional JSON path, or --self-test is required.")
    if not input_path.is_file():
        parser.error(f"Input file not found: {input_path}")

    raw_payload = json.loads(input_path.read_text(encoding="utf-8"))
    is_storyboard = args.storyboard is not None or _is_storyboard_payload(raw_payload)

    if is_storyboard:
        result = process_storyboard(
            storyboard_path=input_path,
            out_dir=args.out_dir,
            voice=args.voice,
            rate=args.rate,
            intro_ms=args.intro_ms,
            default_pause_after_ms=args.pause_ms,
            fps=args.fps,
            cache_dir=args.cache_dir,
            sfx_dir=args.sfx_dir,
            bgm_path=args.bgm,
            master_name=args.master_name,
            sync_public=not args.no_sync_public,
            public_dir=args.public_dir,
            tts_backend=args.tts_backend,
            ref_audio_path=args.ref_audio,
            ref_text_path=args.ref_text,
            mlx_speed=args.mlx_speed,
            mlx_atempo=args.mlx_atempo,
            doubao_voice=args.doubao_voice,
            doubao_speed=args.doubao_speed,
        )
        vm = result["voice_meta"]
        mr = result["mix_res"]
        print(
            json.dumps(
                {
                    "mode": "storyboard",
                    "tts_backend": vm.get("tts_backend"),
                    "mlx_stats": vm.get("mlx_stats"),
                    "storyboard": result["storyboard_path"],
                    "episode_id": result["episode_id"],
                    "voice_meta": result["voice_meta_path"],
                    "voice_track": result["voice_track_path"],
                    "subtitles_srt": result["subtitles_srt"],
                    "subtitles_vtt": result["subtitles_vtt"],
                    "en_srt": result["en_srt"],
                    "master_audio": result["master_audio_path"],
                    "master_audio_public": result["master_audio_public_path"],
                    "public_episode_dir": result["public_episode_dir"],
                    "scene_audio_count": len(result["scene_audio_paths"]),
                    "duration_sec": mr["duration_sec"],
                    "chars_per_sec": vm["chars_per_sec"],
                    "speech_chars_per_sec": vm["speech_chars_per_sec"],
                    "voice_lufs": vm["voice_loudness"].get("output_lufs"),
                    "master_lufs": mr.get("integrated_lufs"),
                    "bgm_base_db": mr["base_db"],
                    "bgm_duck_db": mr["duck_db"],
                    "sfx_mixed_count": mr["sfx_mixed_count"],
                    "cache_hits": vm["cache_hits"],
                    "cache_misses": vm["cache_misses"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if not args.out_dir:
        parser.error("--out-dir is required for legacy scenes.json input.")

    scenes, root_cfg = _load_scenes_payload(input_path)
    voice = str(args.voice or root_cfg.get("voice") or DEFAULT_VOICE)
    rate = str(args.rate or root_cfg.get("rate") or DEFAULT_RATE)
    intro_ms = int(
        args.intro_ms
        if args.intro_ms is not None
        else (root_cfg.get("introMs") if root_cfg.get("introMs") is not None else DEFAULT_INTRO_MS)
    )
    pause_ms = int(
        args.pause_ms
        if args.pause_ms is not None
        else (root_cfg.get("pauseAfterMs") if root_cfg.get("pauseAfterMs") is not None else DEFAULT_PAUSE_AFTER_MS)
    )
    fps = int(args.fps if args.fps is not None else (root_cfg.get("fps") or DEFAULT_FPS))

    bgm_arg: Path | None
    if args.bgm is not None:
        bgm_arg = None if args.bgm.lower() == "none" else Path(args.bgm)
    elif root_cfg.get("bgm"):
        bgm_arg = Path(root_cfg["bgm"])
    else:
        bgm_arg = DEFAULT_BGM_PATH

    meta = synthesize_scenes_cached(
        scenes=scenes,
        out_dir=args.out_dir,
        voice=voice,
        rate=rate,
        intro_ms=intro_ms,
        default_pause_after_ms=pause_ms,
        fps=fps,
        cache_dir=args.cache_dir,
        sfx_dir=args.sfx_dir,
        tts_backend=args.tts_backend,
        ref_audio_path=args.ref_audio,
        ref_text_path=args.ref_text,
        mlx_speed=args.mlx_speed,
        mlx_atempo=args.mlx_atempo,
        doubao_voice=args.doubao_voice,
        doubao_speed=args.doubao_speed,
    )
    subs = export_subtitles(meta, args.out_dir)
    mix_res = mix_master_audio(
        voice_meta=meta,
        out_path=args.out_dir / args.master_name,
        bgm_path=bgm_arg,
        sfx_dir=args.sfx_dir,
    )
    print(
        json.dumps(
            {
                "mode": "scenes",
                "tts_backend": meta.get("tts_backend"),
                "mlx_stats": meta.get("mlx_stats"),
                "voice_meta": str(args.out_dir / "voice_meta.json"),
                "voice_track": meta["voice_track_path"],
                "subtitles_srt": str(subs["srt"]),
                "subtitles_vtt": str(subs["vtt"]),
                "master_audio": mix_res["master_audio_path"],
                "duration_sec": mix_res["duration_sec"],
                "chars_per_sec": meta["chars_per_sec"],
                "cache_hits": meta["cache_hits"],
                "cache_misses": meta["cache_misses"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
