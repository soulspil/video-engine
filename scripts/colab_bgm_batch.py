#!/usr/bin/env python3
"""Offline Google Colab Pro factory for original voiceover-friendly instrumental BGM.

Generates original, royalty-free instrumental beds on Colab L4/A100 (`facebook/musicgen-medium`),
loudnorm-normalizes to -16 LUFS stereo MP3 locally, and optionally registers them directly into
`/Users/caozhaorui/workspace/medias/templates/bgm_choices/` with sequential prefixes compatible
with `audio_engine.py`'s `bgmStyle` resolver.

Never run inside unattended daily 09:30 / 10:00 / 18:30 / 19:30 cron pipelines.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_ENGINE_DIR = SCRIPTS_DIR.parent
MEDIAS_DIR = VIDEO_ENGINE_DIR.parent
BGM_CHOICES_DIR = MEDIAS_DIR / "templates" / "bgm_choices"
BGM_MANIFEST_PATH = BGM_CHOICES_DIR / "bgm_manifest.json"
REMOTE_BGM_WORKER = SCRIPTS_DIR / "colab_bgm_worker.py"

sys.path.insert(0, str(SCRIPTS_DIR))
from colab_batch_assets import (  # noqa: E402
    DEFAULT_DRIVE_CACHE_DIR,
    build_gpu_candidates,
    provision_session,
    resolve_colab_bin,
    resolve_hf_token,
    run_cmd,
)

# Voiceover-friendly pure-instrumental presets aligned with audio_engine.py bgmStyle keywords
BGM_PRESETS: list[dict[str, Any]] = [
    {
        "style": "Minimal_Lofi_Tech",
        "tag": "minimal_lofi_tech",
        "bpm": 88,
        "prompt": "minimalist tech lofi instrumental background bed, soft warm analog electric piano chords, subtle muted kick and brushed hi-hat groove, gentle sub bass, clean mid-range space for spoken voiceover, 88 bpm, strictly no vocals, no speech, no harsh lead melody, studio mastered",
    },
    {
        "style": "Chill_Beat_Tech",
        "tag": "chill_beat_tech",
        "bpm": 96,
        "prompt": "chill electronic tech beat instrumental, crisp soft downtempo drums, mellow pluck arpeggio, airy ambient pads, calm focus mood for explainer video narration, 96 bpm, strictly no vocals, no singing, clean balanced mix",
    },
    {
        "style": "Upbeat_Tech",
        "tag": "upbeat_tech",
        "bpm": 116,
        "prompt": "modern upbeat technology corporate instrumental, light sparkling synth marimba pulse, clean tight electronic beat, optimistic curious mood, voiceover friendly mix with open midrange, 116 bpm, strictly no vocals, no sudden drops",
    },
    {
        "style": "Synthwave_Pulse",
        "tag": "synthwave_pulse",
        "bpm": 108,
        "prompt": "subtle dark synthwave pulse instrumental, warm analog bassline sequence, soft retro arpeggios, restrained snare and kick, sleek hardware documentary vibe, 108 bpm, strictly no vocals, no screaming lead synth",
    },
    {
        "style": "Tech_House_Drive",
        "tag": "tech_house_drive",
        "bpm": 120,
        "prompt": "minimal deep tech house instrumental groove, smooth four-on-the-floor pulse, soft filtered chord stabs, crisp light percussion, modern engineering podcast backdrop, 120 bpm, strictly no vocals, no crowd noise",
    },
    {
        "style": "Dark_Ambient_Tech",
        "tag": "dark_ambient_tech",
        "bpm": 82,
        "prompt": "subtle investigative dark tech ambient bed, warm low analog drone, delicate clockwork ticking pulse, glassy soft harmonic shimmer, suspenseful yet calm storytelling mood, 82 bpm, strictly no vocals, no jump scares",
    },
    {
        "style": "Cyberpunk_Glitch",
        "tag": "cyberpunk_glitch",
        "bpm": 112,
        "prompt": "restrained futuristic micro-glitch electronic instrumental, tight clean percussive clicks, deep velvet bass pulse, minimal cool pads, sleek cybersecurity explainer mood, 112 bpm, strictly no vocals, no harsh distortion",
    },
    {
        "style": "Energetic_Tech",
        "tag": "energetic_tech",
        "bpm": 124,
        "prompt": "clean energetic science explainer instrumental, bright muted synth ostinato, tight rhythmic claps and soft bass, forward momentum without overpowering narration, 124 bpm, strictly no vocals, consistent steady energy",
    },
]


def next_bgm_prefix(bgm_dir: Path = BGM_CHOICES_DIR) -> int:
    max_num = 9
    if bgm_dir.is_dir():
        for mp3 in bgm_dir.glob("*.mp3"):
            m = re.match(r"^(\d+)_", mp3.name)
            if m:
                max_num = max(max_num, int(m.group(1)))
    return max_num + 1


def build_bgm_plan(
    *,
    limit: int = 8,
    styles: list[str] | None = None,
    duration_sec: float = 60.0,
    start_prefix: int | None = None,
    bgm_dir: Path = BGM_CHOICES_DIR,
) -> dict[str, Any]:
    prefix = start_prefix if start_prefix is not None else next_bgm_prefix(bgm_dir)
    wanted = {s.strip().lower() for s in (styles or []) if s.strip()}
    candidates = [
        p for p in BGM_PRESETS
        if not wanted or p["tag"] in wanted or p["style"].lower() in wanted
    ]
    if not candidates:
        candidates = list(BGM_PRESETS)

    items: list[dict[str, Any]] = []
    for idx in range(limit):
        preset = candidates[idx % len(candidates)]
        seq = prefix + idx
        track_id = f"{seq:02d}_{preset['style']}_Colab"
        items.append(
            {
                "id": track_id,
                "style": preset["tag"],
                "bpm": preset["bpm"],
                "duration_sec": duration_sec,
                "prompt": preset["prompt"],
            }
        )
    return {"plannedCount": len(items), "items": items}


def normalize_wav_to_mp3(src_wav: Path, dst_mp3: Path) -> float:
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(dst_mp3),
        ],
        check=True,
    )
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(dst_mp3),
        ],
        text=True,
    ).strip()
    return round(float(out), 2)


def register_bgm_outputs(
    extracted_dir: Path,
    *,
    bgm_dir: Path = BGM_CHOICES_DIR,
    manifest_path: Path = BGM_MANIFEST_PATH,
    model_id: str = "facebook/musicgen-medium",
) -> int:
    remote_manifest = extracted_dir / "out_bgm" / "remote_bgm_manifest.json"
    if not remote_manifest.is_file():
        raise FileNotFoundError(f"Missing remote_bgm_manifest.json in {extracted_dir}")
    items = json.loads(remote_manifest.read_text(encoding="utf-8")).get("items", [])

    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"tracks": []}
    tracks = list(manifest.get("tracks", []))
    imported = 0
    for item in items:
        src = extracted_dir / "out_bgm" / item["remote_rel_path"]
        if not src.is_file():
            continue
        dst = bgm_dir / f"{item['id']}.mp3"
        dur = normalize_wav_to_mp3(src, dst)
        tracks = [t for t in tracks if t.get("id") != item["id"]]
        tracks.append(
            {
                "id": item["id"],
                "file": dst.name,
                "style": item.get("style"),
                "bpm": item.get("bpm"),
                "durationSec": dur,
                "source": f"colab:{model_id}",
                "qc_status": item.get("qc_status", "PASS"),
            }
        )
        imported += 1
        print(f"[OK] Imported BGM -> {dst} ({dur}s, qc={item.get('qc_status')})")
    manifest["tracks"] = tracks
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return imported


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate original instrumental BGM tracks offline on Google Colab Pro")
    parser.add_argument("--limit", type=int, default=8, help="Number of BGM tracks to generate (default: 8)")
    parser.add_argument("--styles", default="", help="Comma-separated style tags (e.g. minimal_lofi_tech,upbeat_tech)")
    parser.add_argument("--duration", type=float, default=60.0, help="Target track length in seconds (default: 60)")
    parser.add_argument("--model", default="facebook/musicgen-medium", help="HuggingFace MusicGen model ID")
    parser.add_argument("--gpu", default="L4", help="Colab Pro GPU type: T4, L4, A100 (default: L4)")
    parser.add_argument("--fallback-gpus", default=None, help="Comma-separated fallback GPUs on 503 error")
    parser.add_argument("--session", default="media-bgm", help="Colab session name (default: media-bgm)")
    parser.add_argument("--drive-cache", action="store_true", help="Mount Google Drive to cache MusicGen weights")
    parser.add_argument("--drive-cache-dir", default=DEFAULT_DRIVE_CACHE_DIR, help="Remote HF cache directory on Drive")
    parser.add_argument("--register", action="store_true", help="Normalize to -16 LUFS MP3 and save to templates/bgm_choices/")
    parser.add_argument("--dry-run", action="store_true", help="Print plan & Colab commands without spinning up GPU")
    args = parser.parse_args()

    styles = [s.strip() for s in args.styles.split(",") if s.strip()]
    plan = build_bgm_plan(limit=args.limit, styles=styles, duration_sec=args.duration)
    print(f"[BGM-PLAN] Prepared {plan['plannedCount']} tracks:")
    for it in plan["items"]:
        print(f"  - {it['id']} ({it['style']}, {it['bpm']} BPM, {it['duration_sec']}s)")

    colab = resolve_colab_bin()
    gpus = build_gpu_candidates(args.gpu, args.fallback_gpus)
    with tempfile.TemporaryDirectory(prefix="colab_bgm_") as td:
        tmp_path = Path(td)
        plan_path = tmp_path / "bgm_plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        local_archive = tmp_path / "out_bgm.tar.gz"

        started = False
        try:
            provision_session(colab=colab, session=args.session, gpus=gpus, dry_run=args.dry_run)
            started = True
            if args.drive_cache:
                run_cmd([colab, "drivemount", "-s", args.session, "/content/drive"], dry_run=args.dry_run)
            run_cmd([colab, "install", "-s", args.session, "transformers", "accelerate", "sentencepiece"], dry_run=args.dry_run)
            run_cmd([colab, "upload", "-s", args.session, str(plan_path), "/content/bgm_plan.json"], dry_run=args.dry_run)
            run_cmd([colab, "upload", "-s", args.session, str(REMOTE_BGM_WORKER), "/content/colab_bgm_worker.py"], dry_run=args.dry_run)
            exec_cmd = [
                colab,
                "exec",
                "-s",
                args.session,
                "--timeout",
                "0",
                "-f",
                str(REMOTE_BGM_WORKER),
                "--env",
                f"COLAB_BGM_MODEL={args.model}",
            ]
            hf_token = resolve_hf_token()
            if hf_token:
                exec_cmd.extend(["--env", f"HF_TOKEN={hf_token}"])
            if args.drive_cache:
                exec_cmd.extend(["--env", f"COLAB_DRIVE_CACHE={args.drive_cache_dir}"])
            run_cmd(exec_cmd, dry_run=args.dry_run)
            run_cmd([colab, "download", "-s", args.session, "/content/out_bgm.tar.gz", str(local_archive)], dry_run=args.dry_run)
        finally:
            if started:
                try:
                    run_cmd([colab, "stop", "-s", args.session], dry_run=args.dry_run)
                except Exception as exc:
                    print(f"[WARN] Failed to stop Colab session '{args.session}': {exc}", file=sys.stderr)

        if args.dry_run:
            return 0

        with tarfile.open(local_archive, "r:gz") as tar:
            tar.extractall(tmp_path)
        if args.register:
            register_bgm_outputs(tmp_path, model_id=args.model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
