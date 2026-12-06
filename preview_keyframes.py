#!/usr/bin/env python3
"""
preview_keyframes.py - Stage 5A 渲染前关键帧抽检脚本
在执行耗时的 `remotion render` 前，先打包一次并并发抽取每幕中段 PNG 静帧，供视觉 QA 模型检查构图与安全区。

用法:
  python preview_keyframes.py storyboard-1430.json --composition MainVideo --remotion-dir /Users/caozhaorui/workspace/medias/video-engine
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def resolve_npx() -> str:
    npx = shutil.which("npx")
    if not npx:
        raise RuntimeError("未找到 npx，请确认 Node.js 环境已正确安装并在 PATH 中")
    return npx


def resolve_entry_point(remotion_dir: Path, entry_arg: str | None) -> str | None:
    if entry_arg:
        return entry_arg
    for rel_path in ("src/remotion/index.ts", "src/index.ts"):
        if (remotion_dir / rel_path).is_file():
            return rel_path
    return None


def resolve_transition_frames(storyboard: dict[str, Any], cli_value: int | None) -> int:
    if cli_value is not None:
        return cli_value
    vc = storyboard.get("videoConfig")
    if isinstance(vc, dict) and "transitionFrames" in vc:
        val = vc["transitionFrames"]
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    return 12


def estimate_scene_frames(scene: dict[str, Any], fps: int) -> int:
    audio = scene.get("audio")
    pause_ms = int(scene.get("pauseAfterMs") or 350)

    if isinstance(audio, dict):
        if isinstance(audio.get("durationInFrames"), int) and audio["durationInFrames"] > 0:
            return audio["durationInFrames"]
        if isinstance(audio.get("durationMs"), (int, float)) and audio["durationMs"] > 0:
            total_sec = (float(audio["durationMs"]) + pause_ms) / 1000.0
            return max(15, math.ceil(total_sec * fps))
        if isinstance(audio.get("durationSec"), (int, float)) and audio["durationSec"] > 0:
            total_sec = float(audio["durationSec"]) + pause_ms / 1000.0
            return max(15, math.ceil(total_sec * fps))

    narration = str(scene.get("narration") or "")
    est_sec = max(1.5, len(narration) / 4.2) + pause_ms / 1000.0
    return math.ceil(est_sec * fps)


def build_frame_plan(
    storyboard: dict[str, Any],
    ratio: float,
    transition_frames: int,
) -> list[dict[str, Any]]:
    vc = storyboard.get("videoConfig") or {}
    fps = int(vc.get("fps") or 30)
    intro_ms = vc.get("introMs")
    scenes = storyboard.get("scenes") or []
    plan: list[dict[str, Any]] = []

    cursor = 0
    if isinstance(intro_ms, (int, float)) and not isinstance(intro_ms, bool) and intro_ms > 0:
        intro_frames = max(1, round((float(intro_ms) / 1000.0) * fps))
        intro_sample = min(intro_frames - 1, max(1, round(0.2 * fps)))
        plan.append(
            {
                "index": -1,
                "sceneId": "intro_02s",
                "visualTemplate": "FixedIntro",
                "startFrame": 0,
                "endFrame": intro_frames - 1,
                "durationInFrames": intro_frames,
                "sampleFrame": intro_sample,
                "filename": f"00_intro_f{intro_sample}.png",
                "onScreenText": [],
                "subtitles": [],
                "asset": None,
            }
        )
        cursor = intro_frames
    for idx, scene in enumerate(scenes):
        duration = estimate_scene_frames(scene, fps)
        audio = scene.get("audio")
        if isinstance(audio, dict) and isinstance(audio.get("startFrame"), int):
            start_frame = int(audio["startFrame"])
        else:
            start_frame = cursor
        end_frame = start_frame + duration - 1
        offset = min(duration - 1, max(1, int(duration * ratio)))
        sample_frame = start_frame + offset

        plan.append(
            {
                "index": idx,
                "sceneId": scene.get("sceneId") or scene.get("id") or f"S{idx + 1}",
                "visualTemplate": scene.get("visualTemplate") or scene.get("component") or "Unknown",
                "startFrame": start_frame,
                "endFrame": end_frame,
                "durationInFrames": duration,
                "sampleFrame": sample_frame,
                "onScreenText": scene.get("onScreenText", []),
                "subtitles": scene.get("subtitles", []),
                "asset": scene.get("asset"),
            }
        )

        # MainVideo compensates +transition_frames on i>0 sequences so timeline advances sequentially by duration
        cursor = start_frame + duration

    return plan


def run_bundle(npx: str, remotion_dir: Path, entry_point: str | None, bundle_dir: Path) -> None:
    cmd = [npx, "remotion", "bundle"]
    if entry_point:
        cmd.append(entry_point)
    cmd.extend(["--out-dir", str(bundle_dir)])

    print(f"[INFO] 正在执行一次性打包: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=remotion_dir, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f"remotion bundle 失败（退出码 {proc.returncode}）")


def render_single_still(
    npx: str,
    remotion_dir: Path,
    serve_target: str | None,
    composition_id: str,
    props_file: Path,
    out_png: Path,
    item: dict[str, Any],
) -> dict[str, Any]:
    cmd = [npx, "remotion", "still"]
    if serve_target:
        cmd.append(serve_target)
    cmd.extend(
        [
            composition_id,
            str(out_png),
            f"--frame={item['sampleFrame']}",
            f"--props={props_file.resolve()}",
            "--overwrite",
            "--log=error",
        ]
    )

    proc = subprocess.run(cmd, cwd=remotion_dir, capture_output=True, text=True)
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"[{item['sceneId']}] 帧 {item['sampleFrame']} 截图失败: {err_msg}")

    return {
        **item,
        "imagePath": str(out_png.resolve()),
        "imageFile": out_png.name,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 5A：调用 remotion still 为每幕抽取静帧 PNG")
    parser.add_argument("storyboard", type=Path, help="已由 audio_engine.py 回填时长的 storyboard-{HHMM}.json")
    parser.add_argument("--composition", required=True, help="Remotion Composition ID（如 MainVideo）")
    parser.add_argument("--remotion-dir", type=Path, default=Path("."), help="Remotion 项目根目录（含 package.json）")
    parser.add_argument(
        "--entry",
        type=str,
        default=None,
        help="Remotion 入口文件（留空则自动探测 src/remotion/index.ts 或 src/index.ts）",
    )
    parser.add_argument("--props", type=Path, default=None, help="传给 Remotion 的 props JSON（默认直接使用 storyboard 文件）")
    parser.add_argument("--out-dir", type=Path, default=None, help="PNG 输出目录（默认在 storyboard 同级创建 preview/）")
    parser.add_argument("--ratio", type=float, default=0.55, help="每幕抽帧位置比例，默认 0.55")
    parser.add_argument(
        "--transition-frames",
        type=int,
        default=None,
        help="相邻分镜转场重叠帧数（未指定时读取 videoConfig.transitionFrames，默认 12；传 0 则按无重叠计算）",
    )
    parser.add_argument("--workers", type=int, default=3, help="并发截帧数，默认 3")
    parser.add_argument("--no-bundle", action="store_true", help="跳过预打包，直接对源码执行 still（速度较慢）")
    args = parser.parse_args()

    storyboard_path = args.storyboard.resolve()
    if not storyboard_path.exists():
        print(f"[ERROR] 找不到分镜文件: {storyboard_path}", file=sys.stderr)
        return 1

    props_path = args.props.resolve() if args.props else storyboard_path
    if not props_path.exists():
        print(f"[ERROR] 找不到 props 文件: {props_path}", file=sys.stderr)
        return 1

    out_dir = (args.out_dir or (storyboard_path.parent / "preview")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
        npx = resolve_npx()
    except Exception as exc:
        print(f"[ERROR] 初始化失败: {exc}", file=sys.stderr)
        return 1

    transition_frames = resolve_transition_frames(storyboard, args.transition_frames)
    plan = build_frame_plan(storyboard, ratio=args.ratio, transition_frames=transition_frames)
    if not plan:
        print("[ERROR] 分镜 scenes 为空，无法抽帧", file=sys.stderr)
        return 1

    remotion_dir = args.remotion_dir.resolve()
    entry_point = resolve_entry_point(remotion_dir, args.entry)
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="remotion-preview-bundle-") as tmp_dir:
        serve_target: str | None = entry_point
        if not args.no_bundle:
            bundle_dir = Path(tmp_dir) / "bundle"
            try:
                run_bundle(npx, remotion_dir, entry_point, bundle_dir)
            except Exception as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 1
            serve_target = str(bundle_dir)

        print(
            f"[INFO] 开始并发抽取 {len(plan)} 幕关键帧至: {out_dir} "
            f"(transitionFrames={transition_frames}, entry={entry_point or 'auto'})"
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            future_map = {}
            for item in plan:
                filename = item.get("filename") or f"{item['index'] + 1:02d}_{item['sceneId']}_f{item['sampleFrame']}.png"
                out_png = out_dir / filename
                fut = pool.submit(
                    render_single_still,
                    npx,
                    remotion_dir,
                    serve_target,
                    args.composition,
                    props_path,
                    out_png,
                    item,
                )
                future_map[fut] = item["sceneId"]

            for fut in concurrent.futures.as_completed(future_map):
                try:
                    res = fut.result()
                    results.append(res)
                    print(f"[OK]   {res['imageFile']} (frame={res['sampleFrame']}, template={res['visualTemplate']})")
                except Exception as exc:
                    print(f"[ERROR] {exc}", file=sys.stderr)
                    return 1

    results.sort(key=lambda x: x["index"])
    manifest_path = out_dir / "manifest.json"
    manifest_payload = {
        "episodeId": storyboard.get("episodeId"),
        "storyboard": str(storyboard_path),
        "composition": args.composition,
        "transitionFrames": transition_frames,
        "totalScenes": len([r for r in results if r["index"] >= 0]),
        "frames": results,
    }
    manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[DONE] 关键帧抽取完成，清单已写入: {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
