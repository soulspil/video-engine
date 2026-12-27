#!/usr/bin/env python3
"""Finalize video-{HHMM}.md with ffprobe/loudnorm truth values, per-episode <stem>.en.srt,
Stage 5B status writeback, and consistent DISABLED enumeration.

Usage:
  .venv/bin/python3 finalize_video_md.py --video video/2026-12-23/video-1930.mp4 --stage5b PASS
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def probe_video_metrics(video_path: Path) -> dict[str, float | int | None]:
    duration_s: float | None = None
    frames: int | None = None
    lufs: float | None = None
    tp_db: float | None = None
    lra_lu: float | None = None

    p_res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=nb_frames,r_frame_rate,codec_type",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    if p_res.returncode == 0:
        data = json.loads(p_res.stdout)
        raw_dur = (data.get("format") or {}).get("duration")
        if raw_dur is not None:
            duration_s = float(raw_dur)
        for st in data.get("streams") or []:
            if st.get("codec_type") == "video":
                nb = st.get("nb_frames")
                if nb and str(nb).isdigit():
                    frames = int(nb)
                elif duration_s is not None and st.get("r_frame_rate"):
                    num, _, den = str(st["r_frame_rate"]).partition("/")
                    fps = float(num) / float(den or 1)
                    frames = int(round(duration_s * fps))
                break

    a_res = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(video_path),
            "-af",
            "loudnorm=I=-14.5:TP=-1.2:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", a_res.stderr, flags=re.DOTALL)
    if matches:
        try:
            ln = json.loads(matches[-1])
            lufs = float(ln["input_i"])
            tp_db = float(ln["input_tp"])
            lra_lu = float(ln["input_lra"])
        except Exception:
            pass

    return {
        "duration_s": duration_s,
        "frames": frames,
        "lufs": lufs,
        "tp_db": tp_db,
        "lra_lu": lra_lu,
    }


def _extract_track_safe(text: str) -> str:
    try:
        from topic_dedup import extract_track_from_text

        return extract_track_from_text(text)
    except Exception:
        m = re.search(r"(?:选题赛道|选题类型|所属池别|赛道)[^\n]*?[：:]\s*(.+)", text)
        if not m:
            return ""
        raw = re.sub(r"[`*]", "", m.group(1)).strip()
        return re.split(r"[（(]", raw, maxsplit=1)[0].strip()[:36]


def _resolve_topic_track(video_path: Path, md_text: str) -> str:
    if re.search(r"-\s*\*\*(?:选题赛道|选题类型|所属池别)\*\*", md_text):
        return ""
    m = re.search(r"-(\d{4})$", video_path.stem)
    cands = [video_path.parent / f"topic-{m.group(1)}.md"] if m else []
    cands.append(video_path.parent / "topic.md")
    for cand in cands:
        if cand.is_file():
            try:
                found = _extract_track_safe(cand.read_text(encoding="utf-8"))
                if found:
                    return found
            except Exception:
                pass
    return ""


def update_video_md(
    md_path: Path,
    video_path: Path,
    metrics: dict[str, float | int | None],
    stage5b_status: str = "PASS",
    captions_mounted: bool | None = None,
    track: str | None = None,
) -> str:
    text = md_path.read_text(encoding="utf-8")
    stem = video_path.stem
    srt_path = video_path.parent / f"{stem}.en.srt"

    # 1. Replace bare en.srt references with collision-free <stem>.en.srt
    text = re.sub(
        rf"(?<!{re.escape(stem)}\.)(?<![A-Za-z0-9_-])en\.srt\b",
        f"{stem}.en.srt",
        text,
    )

    # 2. Update duration & frame count with ffprobe truth
    if metrics["duration_s"] is not None:
        dur_str = f"{metrics['duration_s']:.2f}s"
        if metrics["frames"] is not None:
            dur_str = f"{dur_str}（{metrics['frames']} 帧）"
        text = re.sub(
            r"(- \*\*时长 / 规格\*\*：)[\d.]+s(?:（\d+\s*帧）)?",
            rf"\g<1>{dur_str}",
            text,
        )

    # 3. Update measured LUFS / TP / LRA if present
    if metrics["lufs"] is not None and metrics["tp_db"] is not None and metrics["lra_lu"] is not None:
        stats_repl = f"成片实测响度 `{metrics['lufs']:.1f} LUFS`，`TP {metrics['tp_db']:.2f} dBTP`，`LRA {metrics['lra_lu']:.2f} LU`"
        if re.search(r"成片实测响度[^\n）)]*", text):
            text = re.sub(r"成片实测响度[^\n）)]*", stats_repl, text)
        elif re.search(r"响度\s*`?-?[\d.]+\s*LUFS`?", text):
            text = re.sub(r"响度\s*`?-?[\d.]+\s*LUFS`?", stats_repl, text)

    # 4. Clear stale Stage 5B pending strings
    text = re.sub(
        r"待\s*Stage\s*5B\s*(?:终审|复审)(?:确认)?",
        f"Stage 5B 终审已 {stage5b_status}",
        text,
    )

    # 5. Normalize disabled Kuaishou status to DISABLED
    text = re.sub(
        r"(\*\*快手（Kuaishou）\*\*：)`?SKIPPED`?",
        r"\1`DISABLED`",
        text,
    )

    # 6. Update YouTube caption status if receipt indicates mounted
    if captions_mounted and srt_path.is_file():
        text = re.sub(
            r"暂不支持自动挂载外挂字幕|upload_youtube\.py\s*暂未提供字幕上传\s*CLI\s*参数[^）)]*",
            f"已自动挂载 `{srt_path.name}`",
            text,
        )

    # 7. Backfill topic track before Stage 7 deletes topic-{HHMM}.md
    resolved_track = (track or "").strip() if track is not None else _resolve_topic_track(video_path, text)
    if resolved_track and not re.search(r"-\s*\*\*(?:选题赛道|选题类型|所属池别)\*\*", text):
        track_line = f"- **选题赛道**：{resolved_track}"
        if re.search(r"^- \*\*下期埋钩待填\*\*", text, flags=re.M):
            text = re.sub(r"^(- \*\*下期埋钩待填\*\*)", f"{track_line}\n\\1", text, count=1, flags=re.M)
        elif re.search(r"^- \*\*本期 BGM 记录\*\*[^\n]*$", text, flags=re.M):
            text = re.sub(r"^(- \*\*本期 BGM 记录\*\*[^\n]*)$", f"\\1\n{track_line}", text, count=1, flags=re.M)

    md_path.write_text(text, encoding="utf-8")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Write back ffprobe truth metrics and Stage 5B PASS into video-{HHMM}.md")
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--md", type=Path, default=None)
    parser.add_argument("--stage5b", default="PASS")
    parser.add_argument("--youtube-receipt", type=Path, default=None)
    args = parser.parse_args()

    video_path = args.video.expanduser().resolve()
    md_path = (args.md or video_path.with_suffix(".md")).expanduser().resolve()
    if not video_path.is_file():
        print(f"ERROR: video not found: {video_path}", file=sys.stderr)
        return 1
    if not md_path.is_file():
        print(f"ERROR: md not found: {md_path}", file=sys.stderr)
        return 1

    captions_mounted: bool | None = None
    if args.youtube_receipt and args.youtube_receipt.is_file():
        try:
            rcpt = json.loads(args.youtube_receipt.read_text(encoding="utf-8"))
            captions_mounted = bool(rcpt.get("captions_mounted"))
        except Exception:
            pass

    metrics = probe_video_metrics(video_path)
    update_video_md(md_path, video_path, metrics, stage5b_status=args.stage5b, captions_mounted=captions_mounted)
    print(json.dumps({"md": str(md_path), "metrics": metrics, "stage5b": args.stage5b, "captions_mounted": captions_mounted}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
