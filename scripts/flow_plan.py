#!/usr/bin/env python3
"""Zero-arg Stage 1 command: audit & prune static_bank -> scan recent topic gaps -> emit Flow / Nano Banana prompts.

Usage (zero arguments required):
  .venv/bin/python3 scripts/flow_plan.py
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
VIDEO_ENGINE_DIR = SCRIPTS_DIR.parent
VENV_PY = VIDEO_ENGINE_DIR / ".venv" / "bin" / "python3"
AUDIT_SCRIPT = SCRIPTS_DIR / "audit_static_bank.py"
SCAN_SCRIPT = SCRIPTS_DIR / "scan_static_bank_gaps.py"
ASSET_PLAN_PATH = SCRIPTS_DIR / "asset_plan.json"
BATCH_META_PATH = SCRIPTS_DIR / "flow_prompts_batch.json"


def resolve_inbox_dir() -> Path:
    parts = VIDEO_ENGINE_DIR.parts
    if len(parts) >= 3 and parts[1] == "Users":
        return Path("/") / parts[1] / parts[2] / "Downloads" / "flow_inbox"
    return Path.home() / "Downloads" / "flow_inbox"


INBOX_DIR = resolve_inbox_dir()
TO_GENERATE_MD = INBOX_DIR / "TO_GENERATE.md"


def resolve_python() -> str:
    return str(VENV_PY) if VENV_PY.is_file() else sys.executable


def clean_flow_prompt(raw: str, is_video: bool) -> str:
    text = re.sub(r"\b4k\b,?\s*", "", raw, flags=re.IGNORECASE).strip()
    suffix = (
        "9:16 vertical, crisp cinematic detail, dark background, focus on hands/hardware macro/mood lighting or shallow depth-of-field blurred screen only, no readable UI menus, no dense parameter tables, strictly zero text, zero letters, zero garbled glyphs, no watermark."
        if is_video
        else "9:16 vertical, ultra-crisp dark obsidian studio aesthetic, dark background, focus on hands/hardware macro/mood lighting or shallow depth-of-field blurred screen only, no readable UI menus, no dense parameter tables, strictly zero text, zero letters, zero garbled glyphs, no watermark."
    )
    if "no watermark" not in text.lower():
        text = text.rstrip(".") + ", " + suffix
    return text


def main() -> int:
    py = resolve_python()

    print("=== [1/3] 全库质检并自动剔除不合格素材 (image_bank + broll_bank + intro_bg + icons_3d) ===")
    subprocess.run(
        [py, str(AUDIT_SCRIPT), "--banks", "image_bank,broll_bank,intro_bg,icons_3d", "--prune"],
        check=True,
    )

    print("\n=== [2/3] 扫描近 30 天选题与下期埋钩缺口 ===")
    subprocess.run(
        [
            py,
            str(SCAN_SCRIPT),
            "--days",
            "30",
            "--limit",
            "10",
            "--kind",
            "both",
            "--out",
            str(ASSET_PLAN_PATH),
        ],
        check=True,
    )

    print("\n=== [3/3] 生成 Google Flow / Nano Banana 待生成清单 ===")
    plan = json.loads(ASSET_PLAN_PATH.read_text(encoding="utf-8"))
    plan_items: list[dict[str, Any]] = plan.get("items") or []

    # Merge into scripts/flow_prompts_batch.json (preserving existing entries)
    existing_items: list[dict[str, Any]] = []
    if BATCH_META_PATH.is_file():
        try:
            existing_items = json.loads(BATCH_META_PATH.read_text(encoding="utf-8")).get("items") or []
        except Exception:
            existing_items = []
    by_id: dict[str, dict[str, Any]] = {
        str(it["id"]): it for it in existing_items if isinstance(it, dict) and it.get("id")
    }

    img_jobs: list[dict[str, Any]] = []
    vid_jobs: list[dict[str, Any]] = []

    for item in plan_items:
        kind = str(item.get("kind") or "broll_bank")
        raw_id = str(item.get("id") or "")
        asset_id = raw_id.replace("colab_broll_", "flow_broll_", 1) if kind == "broll_bank" else raw_id
        is_video = kind != "image_bank"
        prompt = clean_flow_prompt(str(item.get("prompt") or ""), is_video=is_video)

        entry = {
            "id": asset_id,
            "type": "IMG" if not is_video else "B",
            "bank": kind,
            "tags": item.get("tags") or [],
            "topic": item.get("topic") or "",
            "source_episode": item.get("source_episode") or "",
            "priority": item.get("priority") or "",
            "prompt": prompt,
        }
        by_id[asset_id] = entry
        if is_video:
            vid_jobs.append(entry)
        else:
            img_jobs.append(entry)

    BATCH_META_PATH.write_text(
        json.dumps(
            {
                "description": "Metadata & prompt mapping for Google Flow (video) + Nano Banana (image) ingestion",
                "updatedAt": dt.datetime.now().isoformat(timespec="seconds"),
                "items": list(by_id.values()),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        f"# Google Flow / Nano Banana 待补货清单（{dt.date.today().isoformat()}）",
        "",
        f"- 扫描范围：近 30 天共 {plan.get('scannedEpisodes', 0)} 期视频",
        f"- 当前库存：`image_bank={plan.get('existingCounts', {}).get('image_bank', '?')}` / `broll_bank={plan.get('existingCounts', {}).get('broll_bank', '?')}`",
        f"- 本次待补缺口：静图（Nano Banana）**{len(img_jobs)}** 张，动态视频（Flow）**{len(vid_jobs)}** 条",
        f"- 下载目录：`{INBOX_DIR}`（下完后运行 `scripts/flow_ingest.py` 或直接告诉我即可一键入库）",
        "",
    ]

    if vid_jobs:
        lines.append("## 一、动态视频 B-roll（Google Flow，9:16 竖屏 720p/1080p）")
        lines.append("")
        for idx, job in enumerate(vid_jobs, 1):
            lines.append(f"### {idx}. `{job['id']}.mp4` — {job['topic']}")
            lines.append(f"- 来源：{job['source_episode']}（{job['priority']}） | 目标库：`{job['bank']}`")
            lines.append(f"- 标签：`{', '.join(job['tags'])}`")
            lines.append("```text")
            lines.append(job["prompt"])
            lines.append("```")
            lines.append("")

    if img_jobs:
        lines.append("## 二、暗底竖屏静图（Flow / Nano Banana，9:16 竖屏 PNG/JPG）")
        lines.append("")
        for idx, job in enumerate(img_jobs, 1):
            lines.append(f"### {idx}. `{job['id']}.png` — {job['topic']}")
            lines.append(f"- 来源：{job['source_episode']}（{job['priority']}） | 目标库：`image_bank`")
            lines.append(f"- 标签：`{', '.join(job['tags'])}`")
            lines.append("```text")
            lines.append(job["prompt"])
            lines.append("```")
            lines.append("")

    if not vid_jobs and not img_jobs:
        lines.append("当前近 30 天选题已全部被现有素材库覆盖，无需补货。")
        lines.append("")

    TO_GENERATE_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"[DONE] 已更新映射表：{BATCH_META_PATH}")
    print(f"[DONE] 已生成待补货清单：{TO_GENERATE_MD}")
    print(f"[SUMMARY] 待补静图={len(img_jobs)} 张，待补动态视频={len(vid_jobs)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
