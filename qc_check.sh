#!/usr/bin/env bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <video_path> [qc_frames_dir] [voice_meta_or_storyboard_json]" >&2
  exit 2
fi

VIDEO_PATH="$1"
QC_DIR="${2:-$(dirname "$VIDEO_PATH")/qc_frames}"
META_JSON="${3:-}"
mkdir -p "$QC_DIR"

echo "=== 1. FFprobe Stream & Duration Check ==="
ffprobe -v error -show_format -show_streams -of json "$VIDEO_PATH"

echo "=== 2. Black & Full-Frame Freeze Detection ==="
ffmpeg -v info -i "$VIDEO_PATH" \
  -vf "blackdetect=d=1.0:pix_th=0.1,freezedetect=n=-60dB:d=3.0" \
  -f null - 2>&1 | grep -E "black_|freeze_|Duration" || echo "No black/full-frame freeze anomalies detected."

echo "=== 2b. Main-Stage Anti-Static Detection (crop=1080:1018:0:422, n=-55dB, d=2.0s) ==="
STAGE_FREEZE_OUT="$(ffmpeg -v info -i "$VIDEO_PATH" \
  -vf "crop=1080:1018:0:422,freezedetect=n=-55dB:d=2.0" \
  -f null - 2>&1 | grep -E "freeze_(start|duration|end)" || true)"
STAGE_FREEZE_FAILS=0
if [ -n "$STAGE_FREEZE_OUT" ]; then
  echo "$STAGE_FREEZE_OUT"
  echo "[FAIL] Main-stage static freeze >= 2.0s detected (violates v2.1 anti-static rule)"
  STAGE_FREEZE_FAILS=1
else
  echo "[OK] No main-stage static freeze >= 2.0s detected"
fi

echo "=== 3. Silence, Cold-Open (0~0.5s), LRA & Scene-Cut Telemetry ==="
ffmpeg -v info -i "$VIDEO_PATH" \
  -af "silencedetect=noise=-35dB:d=1.5,volumedetect" \
  -f null - 2>&1 | grep -E "silence_|mean_volume|max_volume" || true

COLD_OPEN_FAILS=0
COLD_OPEN_MEAN="$(ffmpeg -v info -t 0.5 -i "$VIDEO_PATH" -af "volumedetect" -f null - 2>&1 | awk '/mean_volume:/ {print $(NF-1); exit}' || true)"
if [ -n "$COLD_OPEN_MEAN" ]; then
  COLD_OPEN_OK="$(awk -v v="$COLD_OPEN_MEAN" 'BEGIN {print (v >= -22.0 && v <= -14.0) ? 1 : 0}')"
  if [ "$COLD_OPEN_OK" -eq 1 ]; then
    echo "[OK] Cold-open 0~0.5s mean_volume = ${COLD_OPEN_MEAN} dB (target -22.0 ~ -14.0 dB)"
  elif awk -v v="$COLD_OPEN_MEAN" 'BEGIN {exit !(v < -22.0)}'; then
    echo "[FAIL] Cold-open 0~0.5s mean_volume = ${COLD_OPEN_MEAN} dB < -22.0 dB (silent intro detected)"
    COLD_OPEN_FAILS=1
  else
    echo "[WARN] Cold-open 0~0.5s mean_volume = ${COLD_OPEN_MEAN} dB > -14.0 dB (hot abrupt opening)"
  fi
else
  echo "[WARN] Could not measure cold-open 0~0.5s mean_volume"
fi

# Mid-sentence/pre-tail silence guard (-35dB, >=0.35s)
SILENCE_FAILS=0
VIDEO_DUR_S="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$VIDEO_PATH" 2>/dev/null || echo "0")"
MID_SILENCE_OUT="$(ffmpeg -v info -i "$VIDEO_PATH" -af "silencedetect=noise=-35dB:d=0.35" -f null - 2>&1 | awk -v dur="$VIDEO_DUR_S" '
  /silence_start:/ { s=$NF }
  /silence_end:/ {
    e=$(NF-3); d=$NF;
    if (dur+0 > 0 && e+0 < dur - 0.5) {
      printf "mid_silence start=%.3fs end=%.3fs dur=%.3fs\n", s, e, d
    }
  }
' || true)"
if [ -n "$MID_SILENCE_OUT" ]; then
  echo "$MID_SILENCE_OUT"
  echo "[FAIL] Mid-video silence >= 0.35s detected (<= -35dB)"
  SILENCE_FAILS=1
else
  echo "[OK] No mid-video silence >= 0.35s detected"
fi

# Dry-voice silence guard (prevents BGM from masking dead gaps inside voice_track.wav)
VOICE_DIR="$(dirname "$VIDEO_PATH")"
VOICE_BASE="$(basename "$VIDEO_PATH" .mp4)"
VOICE_TAG="${VOICE_BASE#video-}"
DRY_VOICE_WAV=""
if [ -f "${VOICE_DIR}/audio-${VOICE_TAG}/voice_track.wav" ]; then
  DRY_VOICE_WAV="${VOICE_DIR}/audio-${VOICE_TAG}/voice_track.wav"
elif [ -f "${VOICE_DIR}/audio/voice_track.wav" ]; then
  DRY_VOICE_WAV="${VOICE_DIR}/audio/voice_track.wav"
fi
if [ -n "$DRY_VOICE_WAV" ]; then
  DRY_DUR_S="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$DRY_VOICE_WAV" 2>/dev/null || echo "0")"
  DRY_SILENCE_OUT="$(ffmpeg -v info -i "$DRY_VOICE_WAV" -af "silencedetect=noise=-35dB:d=0.35" -f null - 2>&1 | awk -v dur="$DRY_DUR_S" '
    /silence_start:/ { s=$NF }
    /silence_end:/ {
      e=$(NF-3); d=$NF;
      if (dur+0 > 0 && e+0 < dur - 0.5 && d+0 >= 0.35) {
        printf "dry_silence start=%.3fs end=%.3fs dur=%.3fs\n", s, e, d
      }
    }
  ' || true)"
  if [ -n "$DRY_SILENCE_OUT" ]; then
    echo "$DRY_SILENCE_OUT"
    echo "[WARN] Dry-voice silence >= 0.35s detected in $(basename "$DRY_VOICE_WAV") (check whether natural clause break or mid-word split)"
  else
    echo "[OK] No dry-voice silence >= 0.35s in $(basename "$DRY_VOICE_WAV")"
  fi
fi

PACING_FAILS=0
STRICT_PACING="${QC_STRICT_PACING:-1}"

LN_JSON="$(ffmpeg -v info -i "$VIDEO_PATH" -af "loudnorm=I=-14.5:TP=-1.2:LRA=11:print_format=json" -f null - 2>&1 || true)"
LRA_VAL="$(echo "$LN_JSON" | awk -F'"' '/"input_lra"/ {print $4; exit}' || true)"
TP_VAL="$(echo "$LN_JSON" | awk -F'"' '/"input_tp"/ {print $4; exit}' || true)"
if [ -n "$TP_VAL" ]; then
  if awk -v v="$TP_VAL" 'BEGIN { exit !(v+0 <= -1.0) }'; then
    echo "[OK] True Peak = ${TP_VAL} dBTP (<= -1.0 dBTP)"
  else
    echo "[FAIL] True Peak = ${TP_VAL} dBTP > -1.0 dBTP (transcode clipping risk)"
    PACING_FAILS=$((PACING_FAILS + 1))
  fi
fi
if [ -n "$LRA_VAL" ]; then
  if awk -v v="$LRA_VAL" 'BEGIN { exit !(v+0 >= 1.2 && v+0 <= 9.0) }'; then
    echo "[OK] Audio dynamic range LRA = ${LRA_VAL} LU (target 1.2~9.0 LU)"
  elif awk -v v="$LRA_VAL" 'BEGIN { exit !(v+0 >= 0.8 && v+0 < 1.2) }'; then
    echo "[WARN] Audio dynamic range LRA = ${LRA_VAL} LU (0.8~1.2 LU warning, target 1.2~9.0 LU)"
  else
    if [ "$STRICT_PACING" = "1" ]; then
      echo "[FAIL] Audio dynamic range LRA = ${LRA_VAL} LU (out of [0.8, 9.0] LU range)"
      PACING_FAILS=$((PACING_FAILS + 1))
    else
      echo "[WARN] Audio dynamic range LRA = ${LRA_VAL} LU (out of [0.8, 9.0] LU range)"
    fi
  fi
fi

SCENE_CUTS_SOFT="$(ffmpeg -v info -i "$VIDEO_PATH" -vf "select='gt(scene,0.08)',showinfo" -f null - 2>&1 | grep -c "pts_time:" || true)"
if [ "${SCENE_CUTS_SOFT:-0}" -ge 4 ]; then
  echo "[OK] Visual scene transitions (gt(scene,0.08)) = ${SCENE_CUTS_SOFT} (>= 4)"
elif [ "${SCENE_CUTS_SOFT:-0}" -ge 1 ]; then
  echo "[WARN] Visual scene transitions (gt(scene,0.08)) = ${SCENE_CUTS_SOFT} (1~3 warning, target >= 4)"
else
  if [ "$STRICT_PACING" = "1" ]; then
    echo "[FAIL] Visual scene transitions (gt(scene,0.08)) = 0 (static pacing, zero transitions)"
    PACING_FAILS=$((PACING_FAILS + 1))
  else
    echo "[WARN] Visual scene transitions (gt(scene,0.08)) = 0 (target >= 4 transitions)"
  fi
fi

echo "=== 4. Extract Intro (0.2s), Keyframes (every 5s), 360x640 Contact Sheet & Scene Summary ==="
rm -f "$QC_DIR"/intro_02s.jpg "$QC_DIR"/intro_05s.jpg "$QC_DIR"/frame_*.jpg "$QC_DIR"/contact_sheet.jpg "$QC_DIR"/scene_summary.txt
ffmpeg -y -v error -ss 0.2 -i "$VIDEO_PATH" -frames:v 1 "$QC_DIR/intro_02s.jpg"
ffmpeg -y -v error -i "$VIDEO_PATH" -vf "fps=1/5" "$QC_DIR/frame_%03d.jpg"
ROWS=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$VIDEO_PATH" | awk '{n=int($1)+1; r=int((n+5)/6); if(r<1)r=1; print r}')
ffmpeg -y -v error -i "$VIDEO_PATH" -vf "fps=1,scale=360:640,tile=6x${ROWS}:padding=6:margin=6:color=black" -frames:v 1 "$QC_DIR/contact_sheet.jpg"
ls -la "$QC_DIR"

echo "=== 5. Voice Pace & Micro-SFX Metadata Check ==="
VIDEO_DIR="$(dirname "$VIDEO_PATH")"
VIDEO_BASE="$(basename "$VIDEO_PATH")"
HHMM=""
if [[ "$VIDEO_BASE" =~ -([0-9]{4})\.[^.]+$ ]]; then
  HHMM="${BASH_REMATCH[1]}"
fi

if [ -z "$META_JSON" ]; then
  for cand in \
    ${HHMM:+"$VIDEO_DIR/audio-${HHMM}/voice_meta.json"} \
    ${HHMM:+"$VIDEO_DIR/voice_meta-${HHMM}.json"} \
    ${HHMM:+"$VIDEO_DIR/voice_meta_${HHMM}.json"} \
    "$VIDEO_DIR/audio/voice_meta.json" \
    "$VIDEO_DIR/voice_meta.json" \
    ${HHMM:+"/Users/caozhaorui/workspace/medias/video-engine/public-${HHMM}/voice_meta.json"} \
    "/Users/caozhaorui/workspace/medias/video-engine/public/voice_meta.json"; do
    if [ -n "$cand" ] && [ -f "$cand" ]; then
      META_JSON="$cand"
      break
    fi
  done
  if [ -z "$META_JSON" ]; then
    META_JSON="$(find "$VIDEO_DIR" -maxdepth 1 -type f -name 'voice_meta*.json' 2>/dev/null | sort | head -n 1 || true)"
  fi
  if [ -z "$META_JSON" ]; then
    for cand in \
      ${HHMM:+"$VIDEO_DIR/storyboard-${HHMM}.json"} \
      ${HHMM:+"$VIDEO_DIR/storyboard_${HHMM}.json"} \
      "$VIDEO_DIR/storyboard.json" \
      ${HHMM:+"/Users/caozhaorui/workspace/medias/video-engine/public-${HHMM}/storyboard-${HHMM}.json"} \
      ${HHMM:+"/Users/caozhaorui/workspace/medias/video-engine/public-${HHMM}/storyboard.json"} \
      "/Users/caozhaorui/workspace/medias/video-engine/public/storyboard.json"; do
      if [ -n "$cand" ] && [ -f "$cand" ]; then
        META_JSON="$cand"
        break
      fi
    done
  fi
  if [ -z "$META_JSON" ]; then
    META_JSON="$(find "$VIDEO_DIR" -maxdepth 1 -type f -name 'storyboard*.json' 2>/dev/null | sort | head -n 1 || true)"
  fi
fi

VENV_PY="/Users/caozhaorui/workspace/medias/video-engine/.venv/bin/python3"
if [ ! -x "$VENV_PY" ]; then
  VENV_PY="$(command -v python3)"
fi

META_EXIT=0
if [ -n "$META_JSON" ] && [ -f "$META_JSON" ]; then
  echo "Checking metadata: $META_JSON"
  "$VENV_PY" - "$META_JSON" "$QC_DIR" "$VIDEO_DIR" "$HHMM" "$VIDEO_DUR_S" "$VIDEO_BASE" <<'PYEOF' || META_EXIT=$?
import json
import math
import re
import sys
from pathlib import Path

PUNCT_RE = re.compile(r"[，。！？、；：“”‘’（）()《》【】\[\]—…·,.;:!?\"'\s-]")
POLYPHONE_RE = re.compile(r"\{([^|{}\n]+)\|[^}]+\}")
meta_path = Path(sys.argv[1])
qc_dir = Path(sys.argv[2])
video_dir = Path(sys.argv[3])
hhmm = sys.argv[4]
video_dur_s = float(sys.argv[5] or 0.0)
video_base = sys.argv[6]
video_stem = Path(video_base).stem
try:
    data = json.loads(meta_path.read_text(encoding="utf-8"))
except Exception as exc:
    print(f"[FAIL] Unable to parse {meta_path}: {exc}")
    sys.exit(1)

# Auto-merge sibling audio-{HHMM}/voice_meta.json when passed a storyboard JSON
if isinstance(data, dict) and data.get("bgm_ducking") is None and data.get("voice_loudness") is None:
    vm_cands = []
    if hhmm:
        vm_cands.extend([
            video_dir / f"audio-{hhmm}" / "voice_meta.json",
            video_dir / f"voice_meta-{hhmm}.json",
            meta_path.parent / f"audio-{hhmm}" / "voice_meta.json",
            meta_path.parent / f"voice_meta-{hhmm}.json",
        ])
    vm_cands.extend([
        video_dir / "audio" / "voice_meta.json",
        video_dir / "voice_meta.json",
    ])
    for vm_cand in vm_cands:
        if vm_cand.is_file() and vm_cand.resolve() != meta_path.resolve():
            try:
                vm_data = json.loads(vm_cand.read_text(encoding="utf-8"))
                if isinstance(vm_data, dict):
                    for mk in (
                        "voice_loudness",
                        "bgm_ducking",
                        "bgm",
                        "audio_mix",
                        "sfx_cues",
                        "lines",
                        "stats",
                        "metrics",
                        "summary",
                        "phrase_warnings",
                        "whisper_qa_warnings",
                        "clause_slur_warnings",
                        "abnormal_pause_warnings",
                    ):
                        if mk in vm_data and data.get(mk) in (None, [], {}):
                            data[mk] = vm_data[mk]
                    print(f"[INFO] Merged sibling voice_meta: {vm_cand}")
                    break
            except Exception:
                pass

stats = {}
for k in ("metrics", "stats", "summary"):
    if isinstance(data.get(k), dict):
        stats.update(data[k])
stats.update({k: v for k, v in data.items() if not isinstance(v, (dict, list))})

fails = 0
warns = 0

# 1. Effective chars & chars_per_sec
eff_chars = stats.get("effective_chars") or stats.get("chars_no_punct") or stats.get("char_count")
chars_per_sec = stats.get("chars_per_sec") or stats.get("net_chars_per_sec")

lines = data.get("lines") or data.get("captions") or data.get("subtitles") or data.get("segments") or []
scenes = data.get("scenes") or []
video_cfg = data.get("videoConfig") if isinstance(data.get("videoConfig"), dict) else {}
audio_cfg = data.get("audioConfig") if isinstance(data.get("audioConfig"), dict) else {}
fps = float(video_cfg.get("fps") or stats.get("fps") or 30)

def _clean_chars_count(txt: str) -> int:
    clean = POLYPHONE_RE.sub(r"\1", str(txt))
    return len(PUNCT_RE.sub("", clean))

if eff_chars is None and isinstance(lines, list) and lines:
    total_c = 0
    for item in lines:
        if isinstance(item, dict):
            txt = item.get("display_text") or item.get("zh") or item.get("text") or ""
            total_c += _clean_chars_count(txt)
    eff_chars = total_c if total_c > 0 else None

if eff_chars is None and isinstance(scenes, list) and scenes:
    total_c = 0
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        narr = sc.get("narration")
        if isinstance(narr, str) and narr.strip():
            total_c += _clean_chars_count(narr)
            continue
        sc_subs = sc.get("subtitles")
        if isinstance(sc_subs, list) and sc_subs:
            for sub in sc_subs:
                if isinstance(sub, dict):
                    total_c += _clean_chars_count(sub.get("zh") or sub.get("text") or "")
            continue
        sc_lines = sc.get("lines")
        if isinstance(sc_lines, list):
            for ln in sc_lines:
                if isinstance(ln, dict):
                    total_c += _clean_chars_count(ln.get("display_text") or ln.get("zh") or ln.get("raw") or ln.get("text") or "")
    eff_chars = total_c if total_c > 0 else None

if chars_per_sec is None:
    speech_ms = stats.get("net_speech_ms") or stats.get("speech_duration_ms") or stats.get("voice_duration_ms") or stats.get("total_speech_ms")
    if speech_ms is None and isinstance(lines, list) and lines:
        durs = []
        for item in lines:
            if isinstance(item, dict) and "start_ms" in item:
                end_v = item.get("speech_end_ms") if item.get("speech_end_ms") is not None else item.get("end_ms")
                if end_v is not None and end_v >= item["start_ms"]:
                    durs.append(end_v - item["start_ms"])
        if durs:
            speech_ms = sum(durs)
    if speech_ms is None and isinstance(scenes, list) and scenes:
        scene_durs = []
        for sc in scenes:
            if not isinstance(sc, dict):
                continue
            au = sc.get("audio")
            if not isinstance(au, dict):
                continue
            dur_val = None
            for dk in ("speechDurationMs", "speech_duration_ms", "voiceDurationMs", "voice_duration_ms", "netSpeechMs", "net_speech_ms", "durationMs", "duration_ms"):
                if au.get(dk) is not None and float(au[dk]) > 0:
                    dur_val = float(au[dk])
                    break
            if dur_val is None:
                for sk in ("durationSec", "duration_sec"):
                    if au.get(sk) is not None and float(au[sk]) > 0:
                        dur_val = float(au[sk]) * 1000.0
                        break
            if dur_val is None:
                caps = au.get("captions") or au.get("lines")
                if isinstance(caps, list) and caps:
                    starts = []
                    ends = []
                    for cap in caps:
                        if isinstance(cap, dict):
                            s_v = cap.get("startMs") if cap.get("startMs") is not None else cap.get("start_ms")
                            e_v = cap.get("endMs") if cap.get("endMs") is not None else cap.get("end_ms")
                            if s_v is not None and e_v is not None:
                                starts.append(float(s_v))
                                ends.append(float(e_v))
                    if starts and ends and max(ends) > min(starts):
                        dur_val = max(ends) - min(starts)
            if dur_val is None and au.get("durationInFrames") is not None and float(au["durationInFrames"]) > 0:
                pause_v = sc.get("pauseAfterMs") if sc.get("pauseAfterMs") is not None else sc.get("pause_after_ms")
                pause_ms = float(pause_v) if pause_v is not None else 0.0
                est_speech = float(au["durationInFrames"]) * 1000.0 / fps - pause_ms
                if est_speech > 0:
                    dur_val = est_speech
            if dur_val is not None and dur_val > 0:
                scene_durs.append(dur_val)
        if scene_durs:
            speech_ms = sum(scene_durs)
    if eff_chars is not None and speech_ms and float(speech_ms) > 0:
        chars_per_sec = round(float(eff_chars) / (float(speech_ms) / 1000.0), 2)

total_dur_sec = stats.get("total_duration_sec")
if total_dur_sec is None and stats.get("total_duration_ms"):
    total_dur_sec = float(stats["total_duration_ms"]) / 1000.0
if total_dur_sec is not None:
    td = float(total_dur_sec)
    if td > 60.5:
        print(f"[FAIL] Total duration = {td:.2f}s > 60s hard cap")
        fails += 1
    elif 30.0 <= td <= 55.0:
        print(f"[OK] Total duration = {td:.2f}s (elastic target 30~55s, hard cap <= 60s)")
    else:
        print(f"[WARN] Total duration = {td:.2f}s (elastic target 30~55s, hard cap <= 60s)")
        warns += 1

if eff_chars is not None:
    ec = int(eff_chars)
    if ec > 290:
        print(f"[FAIL] Effective chars = {ec} > 290 hard cap (<= 60s, no filler)")
        fails += 1
    elif 150 <= ec <= 240:
        print(f"[OK] Effective chars = {ec} (elastic target 150~240, hard cap <= 290)")
    elif 240 < ec <= 290:
        print(f"[WARN] Effective chars = {ec} in 240~290 deep-mechanism flex buffer (confirm zero filler & <= 60s)")
        warns += 1
    else:
        print(f"[WARN] Effective chars = {ec} (elastic target 150~240, hard cap <= 290)")
        warns += 1
else:
    print("[WARN] Effective chars count not found in metadata")
    warns += 1

if chars_per_sec is not None:
    cps = float(chars_per_sec)
    if cps > 6.2:
        print(f"[FAIL] Net voice pace chars_per_sec = {cps:.2f} > 6.2 字/秒 hard cap")
        fails += 1
    elif 4.2 <= cps <= 5.8:
        print(f"[OK] Net voice pace chars_per_sec = {cps:.2f} 字/秒 (v2.2 target 4.2~5.8)")
    else:
        print(f"[WARN] Net voice pace chars_per_sec = {cps:.2f} 字/秒 (v2.2 target 4.2~5.8)")
        warns += 1
else:
    print("[WARN] chars_per_sec could not be derived from metadata")
    warns += 1

# 1a. S01 opening hook pace check (warn if > 6.2 字/秒)
s_list = data.get("scenes") if isinstance(data.get("scenes"), list) else []
if s_list:
    s0 = s_list[0] if isinstance(s_list[0], dict) else {}
    s0_text = str(s0.get("tts_text") or s0.get("narration") or s0.get("text") or "")
    s0_text = re.sub(r"\{([^|{}]+)\|[^|{}]+\|[^|{}]+\}", r"\1", s0_text)
    s0_units = len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9]+", s0_text))
    s0_dur_ms = None
    if s0.get("speech_start_ms") is not None and s0.get("speech_end_ms") is not None:
        s0_dur_ms = float(s0["speech_end_ms"]) - float(s0["speech_start_ms"])
    elif s0.get("audio_end_ms") is not None and s0.get("start_ms") is not None:
        s0_dur_ms = float(s0["audio_end_ms"]) - float(s0["start_ms"])
    elif s0.get("end_ms") is not None and s0.get("start_ms") is not None:
        pause_ms = float(s0.get("pause_after_ms") or 0.0)
        s0_dur_ms = float(s0["end_ms"]) - float(s0["start_ms"]) - pause_ms
    if s0_units >= 6 and s0_dur_ms is not None and s0_dur_ms > 200.0:
        s0_cps = s0_units / (s0_dur_ms / 1000.0)
        if s0_cps > 6.2:
            print(f"[WARN] S01 opening pace = {s0_cps:.2f} 字/秒 (> 6.2 字/秒, {s0_units}字 / {s0_dur_ms/1000.0:.2f}s)")
            warns += 1
        else:
            print(f"[OK] S01 opening pace = {s0_cps:.2f} 字/秒 (<= 6.2 字/秒, {s0_units}字 / {s0_dur_ms/1000.0:.2f}s)")

# 1b. v2.1 Voice Loudness (-14 LUFS +-1), VAD intra-scene gap <=300ms, and en.srt check
vl = data.get("voice_loudness")
if isinstance(vl, dict) and vl.get("output_lufs") is not None:
    lufs_val = float(vl["output_lufs"])
    if -15.0 <= lufs_val <= -13.0:
        print(f"[OK] Voice loudness = {lufs_val:.2f} LUFS (target -14 LUFS +-1)")
    else:
        print(f"[FAIL] Voice loudness = {lufs_val:.2f} LUFS out of [-15.0, -13.0] range")
        fails += 1

if isinstance(scenes, list):
    for sc in scenes:
        if isinstance(sc, dict) and isinstance(sc.get("vad_stats"), dict):
            max_gap = sc["vad_stats"].get("max_internal_gap_ms")
            if max_gap is not None and float(max_gap) > 300.0:
                print(f"[FAIL] Scene {sc.get('id')} internal gap {max_gap}ms > 300ms")
                fails += 1

en_srt_cands = [
    video_dir / f"{video_stem}.en.srt",
    meta_path.parent / f"{video_stem}.en.srt",
    video_dir / "en.srt",
    meta_path.parent / "en.srt",
    meta_path.parent.parent / "en.srt",
]
en_srt_found = next((p for p in en_srt_cands if p.is_file()), None)
if en_srt_found is not None:
    raw_bytes = en_srt_found.read_bytes()
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        print(f"[FAIL] {en_srt_found} contains UTF-8 BOM (must be UTF-8 without BOM)")
        fails += 1
    else:
        txt_srt = raw_bytes.decode("utf-8", errors="replace")
        ts_matches = re.findall(r"(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2}):(\d{2}):(\d{2}),(\d{3})", txt_srt)
        if ts_matches:
            last = ts_matches[-1]
            srt_end_s = int(last[4]) * 3600 + int(last[5]) * 60 + int(last[6]) + int(last[7]) / 1000.0
            if video_dur_s > 0 and abs(srt_end_s - video_dur_s) > 3.0:
                print(f"[FAIL] SRT duration mismatch: {en_srt_found.name} ends at {srt_end_s:.2f}s vs video {video_dur_s:.2f}s (diff > 3.0s)")
                fails += 1
            else:
                print(f"[OK] {en_srt_found.name} valid UTF-8 (no BOM), end={srt_end_s:.2f}s vs video={video_dur_s:.2f}s")
            if en_srt_found.name == "en.srt":
                print(f"[WARN] Legacy bare filename 'en.srt' detected; migrate to '{video_stem}.en.srt' to avoid dual-slot overwrite")
                warns += 1
        else:
            print(f"[FAIL] {en_srt_found} missing standard comma ms timestamps")
            fails += 1
else:
    print(f"[FAIL] External English subtitle not found (expected {video_stem}.en.srt)")
    fails += 1

# 2. Inter-scene breath pauses >= 350ms (0.4s target)
pause_ms_list = []
for key in ("breath_pauses_ms", "scene_gaps_ms", "inter_scene_pauses_ms", "pauses_ms", "breath_pauses"):
    val = data.get(key)
    if isinstance(val, list):
        for p in val:
            if isinstance(p, (int, float)):
                pause_ms_list.append(float(p))
            elif isinstance(p, dict):
                for pk in ("duration_ms", "gap_ms", "pause_ms", "ms"):
                    if p.get(pk) is not None:
                        pause_ms_list.append(float(p[pk]))
                        break

if not pause_ms_list and isinstance(scenes, list) and len(scenes) >= 2:
    for i in range(len(scenes)):
        sc = scenes[i]
        if isinstance(sc, dict):
            found_sc_pause = False
            for pk in ("pause_after_ms", "pauseAfterMs", "breath_pause_ms", "breathPauseMs", "gap_after_ms", "gapAfterMs"):
                if sc.get(pk) is not None:
                    pause_ms_list.append(float(sc[pk]))
                    found_sc_pause = True
                    break
            if not found_sc_pause and isinstance(sc.get("audio"), dict):
                for pk in ("pause_after_ms", "pauseAfterMs"):
                    if sc["audio"].get(pk) is not None:
                        pause_ms_list.append(float(sc["audio"][pk]))
                        break
            if i + 1 < len(scenes) and isinstance(scenes[i + 1], dict):
                prev_end = sc.get("speech_end_ms") if sc.get("speech_end_ms") is not None else sc.get("end_ms")
                next_start = scenes[i + 1].get("start_ms")
                if prev_end is not None and next_start is not None:
                    gap = float(next_start) - float(prev_end)
                    if gap >= 0:
                        pause_ms_list.append(gap)

if not pause_ms_list and isinstance(lines, list) and len(lines) >= 2:
    for i in range(len(lines) - 1):
        a, b = lines[i], lines[i + 1]
        if isinstance(a, dict) and isinstance(b, dict):
            if a.get("pause_after_ms") is not None:
                pause_ms_list.append(float(a["pause_after_ms"]))
            prev_end = a.get("speech_end_ms") if a.get("speech_end_ms") is not None else a.get("end_ms")
            next_start = b.get("start_ms")
            if prev_end is not None and next_start is not None:
                gap = float(next_start) - float(prev_end)
                if gap >= 200:
                    pause_ms_list.append(gap)

qualifying_pauses = [p for p in pause_ms_list if p >= 250.0]
if qualifying_pauses:
    print(f"[OK] Inter-scene pauses >= 250ms: {len(qualifying_pauses)} found (max={max(qualifying_pauses):.0f}ms, v2.1 target 250~350ms)")
elif pause_ms_list:
    print(f"[FAIL] Inter-scene pauses found ({len(pause_ms_list)}) but none >= 250ms (max={max(pause_ms_list):.0f}ms)")
    fails += 1
else:
    print("[FAIL] No >= 250ms inter-scene pauses recorded in metadata")
    fails += 1

# 3. Micro-SFX cue count >= 4
sfx_raw = data.get("sfx_cues")
if sfx_raw is None:
    for k in ("sfxCues", "micro_sfx", "sfx", "sound_effects"):
        if data.get(k) is not None:
            sfx_raw = data[k]
            break
if sfx_raw is None and isinstance(scenes, list):
    collected_sfx = []
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        sc_sfx = sc.get("sfxCues") if sc.get("sfxCues") is not None else sc.get("sfx_cues")
        if isinstance(sc_sfx, list):
            collected_sfx.extend(sc_sfx)
        elif isinstance(sc.get("audio"), dict):
            au_sfx = sc["audio"].get("sfxTriggersMs") if sc["audio"].get("sfxTriggersMs") is not None else sc["audio"].get("sfx_triggers_ms")
            if isinstance(au_sfx, list):
                collected_sfx.extend(au_sfx)
    if collected_sfx:
        sfx_raw = collected_sfx

if isinstance(sfx_raw, list):
    sfx_count = len(sfx_raw)
elif isinstance(sfx_raw, (int, float)):
    sfx_count = int(sfx_raw)
else:
    sfx_count = 0

if sfx_count >= 5:
    print(f"[OK] sfx_cues count = {sfx_count} (>= 5 ideal)")
elif sfx_count >= 4:
    print(f"[OK] sfx_cues count = {sfx_count} (>= 4 minimum, recommend >= 5)")
else:
    print(f"[FAIL] sfx_cues count = {sfx_count} < 4 minimum (must have >= 4 micro-SFX cues)")
    fails += 1

# 4. BGM volume (0.08~0.18) & BGM ducking enabled & ducked to -24dB ~ -28dB (or ~0.06 gain)
bgm_vol_raw = audio_cfg.get("bgmVolume") if audio_cfg.get("bgmVolume") is not None else audio_cfg.get("bgm_volume")
if bgm_vol_raw is not None and not isinstance(bgm_vol_raw, bool):
    bgm_vol = float(bgm_vol_raw)
    if bgm_vol < 0 or bgm_vol > 0.18:
        print(f"[FAIL] audioConfig.bgmVolume = {bgm_vol} out of range (target 0.08~0.18, hard max 0.18)")
        fails += 1
    elif 0.08 <= bgm_vol <= 0.18:
        print(f"[OK] audioConfig.bgmVolume = {bgm_vol} (target 0.08~0.18)")
    else:
        print(f"[WARN] audioConfig.bgmVolume = {bgm_vol} < 0.08 (target 0.08~0.18)")
        warns += 1

duck_obj = data.get("bgm_ducking")
bgm_obj = data.get("bgm") if isinstance(data.get("bgm"), dict) else {}
mix_obj = data.get("audio_mix") if isinstance(data.get("audio_mix"), dict) else {}

if isinstance(duck_obj, dict):
    duck_enabled = bool(duck_obj.get("enabled", True))
elif isinstance(duck_obj, bool):
    duck_enabled = duck_obj
else:
    duck_enabled = bool(bgm_obj.get("ducking") or mix_obj.get("bgm_ducking"))
    if not duck_enabled and audio_cfg:
        if audio_cfg.get("ducking") is False or audio_cfg.get("duckingEnabled") is False or audio_cfg.get("enabled") is False:
            duck_enabled = False
        elif any(
            audio_cfg.get(k) is not None
            for k in (
                "duckingVolume",
                "duck_gain",
                "duckGain",
                "ducked_gain",
                "duck_volume",
                "duckVolume",
                "duck_db",
                "duckDb",
                "ducked_db",
                "ducking",
                "duckingEnabled",
            )
        ):
            duck_enabled = True

duck_db = None
duck_gain = None
for src in (duck_obj if isinstance(duck_obj, dict) else {}, audio_cfg, bgm_obj, mix_obj, data):
    if duck_db is None:
        for dk in ("duck_db", "duckDb", "ducked_db", "target_db", "speech_db", "bgm_duck_db", "min_db"):
            if src.get(dk) is not None:
                duck_db = float(src[dk])
                break
    if duck_gain is None:
        for gk in ("duck_gain", "duckGain", "ducked_gain", "duck_volume", "duckVolume", "duckingVolume", "speech_gain", "min_gain", "bgm_duck_gain", "ducking_gain"):
            if src.get(gk) is not None:
                duck_gain = float(src[gk])
                break

if duck_db is None and duck_gain is not None and duck_gain > 0:
    duck_db = round(20.0 * math.log10(duck_gain), 2)

if not duck_enabled:
    print("[FAIL] bgm_ducking is disabled or missing")
    fails += 1
else:
    db_ok = duck_db is not None and (-28.5 <= duck_db <= -19.5)
    gain_ok = duck_gain is not None and (0.035 <= duck_gain <= 0.11)
    if db_ok or gain_ok:
        detail = []
        if duck_db is not None:
            detail.append(f"{duck_db:.1f}dB")
        if duck_gain is not None:
            detail.append(f"gain={duck_gain}")
        print(f"[OK] bgm_ducking enabled ({', '.join(detail)}; target -20dB ~ -28dB)")
    elif duck_db is not None or duck_gain is not None:
        print(f"[FAIL] bgm_ducking level out of target range (-20dB ~ -28dB): db={duck_db}, gain={duck_gain}")
        fails += 1
    else:
        print("[WARN] bgm_ducking enabled, but duck dB/gain level not reported")
        warns += 1

p_warns = data.get("phrase_warnings") or []
for pw in p_warns:
    if isinstance(pw, dict):
        sid = pw.get("scene_id", "-")
        for iss in pw.get("issues") or []:
            print(f"[WARN] TTS phrase check ({sid}): {iss}")
            warns += 1

wq_warns = data.get("whisper_qa_warnings") or []
for wq in wq_warns:
    if isinstance(wq, dict):
        sid = wq.get("scene_id", "-")
        sim = wq.get("similarity", "-")
        tr = wq.get("transcript", "")
        print(f"[WARN] Whisper back-check ({sid}, sim={sim}): transcript={tr!r} (check for mid-word split or misread)")
        warns += 1

slur_warns = data.get("clause_slur_warnings") or []
for sw in slur_warns:
    if isinstance(sw, dict):
        sid = sw.get("scene_id", "-")
        punct = sw.get("punct", "，")
        ctx = f"{sw.get('left_context', '')}{punct}{sw.get('right_context', '')}"
        ag = sw.get("aligned_gap_ms", "-")
        vg = sw.get("acoustic_valley_ms", "-")
        print(f"[FAIL] TTS cross-clause slur ({sid}): '{ctx}' aligned_gap={ag}ms, valley={vg}ms")
        fails += 1

pause_warns = data.get("abnormal_pause_warnings") or []
for ap in pause_warns:
    if isinstance(ap, dict):
        sid = ap.get("scene_id", "-")
        gap = float(ap.get("gap_ms") or 0.0)
        ctx = ap.get("word_context", "")
        if gap >= 280.0:
            print(f"[FAIL] TTS abnormal mid-phrase pause ({sid}): '{ctx}' gap={gap:.0f}ms (>=280ms)")
            fails += 1
        elif gap >= 180.0:
            print(f"[WARN] TTS mid-phrase pause ({sid}): '{ctx}' gap={gap:.0f}ms")
            warns += 1

print(f"Metadata QC Summary: {'FAIL' if fails else ('PASS_WITH_WARNINGS' if warns else 'PASS')} (fails={fails}, warns={warns})")

# 5. Compact Scene Timeline Summary (for Stage 5B fast alignment without reading full 1600-line storyboard)
sb_data = data if ("scenes" in data and isinstance(data.get("scenes"), list) and any(isinstance(s, dict) and ("beats" in s or "subtitles" in s or "props" in s) for s in data["scenes"])) else None
if sb_data is None:
    sb_cands = []
    if hhmm:
        sb_cands.extend([
            video_dir / f"storyboard-{hhmm}.json",
            meta_path.parent / f"storyboard-{hhmm}.json",
            meta_path.parent.parent / f"storyboard-{hhmm}.json",
        ])
    sb_cands.extend([
        video_dir / "storyboard.json",
        meta_path.parent / "storyboard.json",
        meta_path.parent.parent / "storyboard.json",
    ])
    for cand in sb_cands:
        if cand.is_file():
            try:
                sb_data = json.loads(cand.read_text(encoding="utf-8"))
                break
            except Exception:
                pass

sb_map = {}
if isinstance(sb_data, dict) and isinstance(sb_data.get("scenes"), list):
    for sc in sb_data["scenes"]:
        if isinstance(sc, dict):
            sid = str(sc.get("id") or "")
            if sid:
                sb_map[sid] = sc

summary_lines = ["sceneId | time_range | dur | visualType | beats | promptCard | subtitle_head"]
summary_scenes = scenes if isinstance(scenes, list) and scenes else (sb_data.get("scenes", []) if isinstance(sb_data, dict) else [])
for idx, sc in enumerate(summary_scenes):
    if not isinstance(sc, dict):
        continue
    sid = str(sc.get("id") or f"scene_{idx + 1}")
    sb_sc = sb_map.get(sid, sc)
    vtype = str(sc.get("visualType") or sb_sc.get("visualType") or "-")
    s_ms = sc.get("start_ms")
    e_ms = sc.get("end_ms")
    if s_ms is not None and e_ms is not None:
        t_range = f"{float(s_ms)/1000.0:.2f}s~{float(e_ms)/1000.0:.2f}s"
        dur_s = f"{(float(e_ms)-float(s_ms))/1000.0:.2f}s"
    else:
        au = sc.get("audio") if isinstance(sc.get("audio"), dict) else {}
        d_f = au.get("durationInFrames")
        t_range = "-"
        dur_s = f"{float(d_f)/fps:.2f}s" if d_f else "-"
    beats = sb_sc.get("beats") if isinstance(sb_sc.get("beats"), list) else []
    props = sb_sc.get("props") if isinstance(sb_sc.get("props"), dict) else {}
    has_prompt = "yes" if (props.get("userPrompt") or props.get("promptText")) else "no"
    sub_head = ""
    if isinstance(sb_sc.get("subtitles"), list) and sb_sc["subtitles"]:
        first_sub = sb_sc["subtitles"][0]
        if isinstance(first_sub, dict):
            sub_head = str(first_sub.get("zh") or "")
    elif isinstance(sc.get("lines"), list) and sc["lines"]:
        first_ln = sc["lines"][0]
        if isinstance(first_ln, dict):
            sub_head = str(first_ln.get("display_text") or first_ln.get("zh") or "")
    sub_head = POLYPHONE_RE.sub(r"\1", sub_head).replace("\n", " ")[:22]
    summary_lines.append(f"{sid} | {t_range} | {dur_s} | {vtype} | {len(beats)} | {has_prompt} | {sub_head}")

summary_path = qc_dir / "scene_summary.txt"
summary_text = "\n".join(summary_lines) + "\n"
summary_path.write_text(summary_text, encoding="utf-8")
print(f"\n=== 6. Compact Scene Timeline Summary ({summary_path}) ===")
print(summary_text.rstrip())

if fails > 0:
    sys.exit(1)
PYEOF
elif [ -n "$META_JSON" ]; then
  echo "[WARN] Specified metadata file not found: $META_JSON"
else
  echo "[SKIP] No voice_meta*.json or storyboard*.json found near $VIDEO_PATH (optional Step 5 skipped)."
fi

if [ "$STAGE_FREEZE_FAILS" -ne 0 ] || [ "$COLD_OPEN_FAILS" -ne 0 ] || [ "$SILENCE_FAILS" -ne 0 ] || [ "$META_EXIT" -ne 0 ] || [ "$PACING_FAILS" -ne 0 ]; then
  echo "[FAIL] Overall qc_check.sh failed (STAGE_FREEZE_FAILS=$STAGE_FREEZE_FAILS, COLD_OPEN_FAILS=$COLD_OPEN_FAILS, SILENCE_FAILS=$SILENCE_FAILS, META_EXIT=$META_EXIT, PACING_FAILS=$PACING_FAILS)"
  exit 1
fi
