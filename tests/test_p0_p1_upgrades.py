"""Unit tests verifying P0 / P1 / P2 video-engine upgrades."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from PIL import Image

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import storyboard_lint  # noqa: E402


class TestP0P1P2Upgrades(unittest.TestCase):
    def test_manifest_has_duration_sec_and_upscaled_image_bank(self) -> None:
        manifest_path = VIDEO_ENGINE_DIR / "public" / "assets" / "static_bank" / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))

        for key in ("broll_bank", "intro_bg"):
            items = data.get(key, [])
            self.assertGreater(len(items), 0, f"{key} should not be empty")
            for item in items:
                dur = item.get("durationSec")
                self.assertIsInstance(dur, (int, float), f"{item['id']} missing durationSec")
                self.assertGreater(float(dur), 1.0)

        image_items = data.get("image_bank", [])
        self.assertGreaterEqual(len(image_items), 50)
        for item in image_items:
            p = VIDEO_ENGINE_DIR / "public" / item["path"]
            self.assertTrue(p.is_file(), f"Missing image_bank file: {p}")
            with Image.open(p) as im:
                self.assertGreaterEqual(im.width, 1080, f"{item['id']} width too small: {im.size}")
                self.assertGreaterEqual(im.height, 1920, f"{item['id']} height too small: {im.size}")

    def test_data_trend_chart_in_registry_and_storyboard_lint(self) -> None:
        reg_path = VIDEO_ENGINE_DIR / "src" / "remotion" / "registry.json"
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        names = {c["name"] for c in reg["components"]}
        self.assertIn("DataTrendChart", names)
        self.assertIn("SettingsSpecCard", names)
        self.assertEqual(len(names), 12)
        self.assertIn("DataTrendChart", storyboard_lint.DEFAULT_TEMPLATES)
        self.assertIn("DataTrendChart", storyboard_lint.HIGH_DENSITY_NON_LIST_TEMPLATES)

        sb = {
            "episodeId": "2026-12-06-1900",
            "title": "快充功率衰减曲线拆解",
            "videoConfig": {
                "width": 1080,
                "height": 1920,
                "fps": 30,
                "introMs": 500,
                "introBgVideo": "assets/static_bank/intro_bg/intro_hd_hardware_reveal.mp4",
                "subtitleBottomOffset": 310,
                "platformPreset": "zh-only",
            },
            "audioConfig": {"bgmVolume": 0.1},
            "scenes": [
                {
                    "sceneId": "scene_01",
                    "chapter": "痛点",
                    "visualTemplate": "HookImpact",
                    "narration": "百瓦快充为啥后段突然变慢？",
                    "visualDirection": "Beat 1 痛点砸字，Beat 2 警示徽章弹出。",
                    "onScreenText": ["快充后段掉速"],
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                    "subtitles": [{"zh": "百瓦快充为啥后段突然变慢？", "en": "Why fast charging slows down?", "highlights": ["后段"]}],
                },
                {
                    "sceneId": "scene_02",
                    "chapter": "原理",
                    "zone1Title": "电量过八十功率腰斩",
                    "visualTemplate": "DataTrendChart",
                    "narration": "电量过八十功率直接腰斩。",
                    "visualDirection": "Beat 1 曲线渐进绘制，Beat 2 峰值与阈值红线脉冲高亮。",
                    "onScreenText": ["80% 后功率腰斩"],
                    "templateProps": {
                        "title": "恒流恒压快充功率曲线",
                        "variant": "line",
                        "unit": "W",
                        "thresholdValue": 40,
                        "thresholdLabel": "保护阈值",
                        "points": [
                            {"label": "10%", "value": 96, "highlight": True, "note": "恒流峰值"},
                            {"label": "50%", "value": 82},
                            {"label": "80%", "value": 38, "tone": "red"},
                            {"label": "95%", "value": 14},
                        ],
                    },
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                    "subtitles": [{"zh": "电量过八十功率直接腰斩", "en": "Power drops by half past 80%", "highlights": ["腰斩"]}],
                },
                {
                    "sceneId": "scene_03",
                    "chapter": "原理",
                    "zone1Title": "芯片主动降压护电池",
                    "visualTemplate": "DiagramFlow",
                    "narration": "芯片主动降压护住电芯寿命。",
                    "visualDirection": "Beat 1 节点依次点亮，Beat 2 光束连线流转。",
                    "onScreenText": ["芯片降压护电芯"],
                    "templateProps": {
                        "nodes": [
                            {"label": "恒流快充", "sublabel": "低电量满速"},
                            {"label": "恒压涓流", "sublabel": "高电量限流"},
                        ]
                    },
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "soft_whoosh", "trigger": "scene_start"}],
                    "subtitles": [{"zh": "芯片主动降压护住电芯寿命", "en": "Chip lowers current to protect cells", "highlights": ["降压"]}],
                },
                {
                    "sceneId": "scene_03b",
                    "chapter": "原理",
                    "zone1Title": "温度电压双保险",
                    "visualTemplate": "VisualMetaphor",
                    "narration": "温度和电压双保险，锁死快充风险。",
                    "visualDirection": "Beat 1 暗黑剪报底板切入，Beat 2 三条剪报依次定格贴入。",
                    "onScreenText": ["温压双保险"],
                    "asset": {
                        "required": True,
                        "type": "icon_3d",
                        "path": "assets/static_bank/icons_3d/icon_battery_charge.png",
                    },
                    "templateProps": {
                        "metaphorType": "dark_collage",
                        "metricLabel": "温压双保险锁死风险",
                        "collageTag": "原理剪报",
                        "collageItems": ["实时测温防过热", "电压触顶降电流", "延长电芯循环寿命"],
                    },
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                    "subtitles": [{"zh": "温度和电压双保险锁死风险", "en": "Temp and voltage safeguards lock out risks", "highlights": ["双保险"]}],
                },
                {
                    "sceneId": "scene_04",
                    "chapter": "避坑",
                    "zone1Title": "日常充到八十更稳",
                    "visualTemplate": "ActionCard",
                    "narration": "日常充到八十拔掉更护电池。",
                    "visualDirection": "Beat 1 清单打勾，Beat 2 互动收束。",
                    "onScreenText": ["日常充到八十"],
                    "templateProps": {"steps": ["开启80%充电上限", "睡前不开极速模式"]},
                    "pauseAfterMs": 400,
                    "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                    "subtitles": [{"zh": "日常充到八十拔掉更护电池", "en": "Unplug around 80% daily", "highlights": ["八十"]}],
                },
            ],
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.load_allowed_templates(reg_path))
        linter.validate(sb)
        self.assertEqual(linter.errors, [], f"Unexpected errors: {linter.errors}")

    def test_package_json_has_no_dead_gsap_or_remotion_bits(self) -> None:
        pkg = json.loads((VIDEO_ENGINE_DIR / "package.json").read_text(encoding="utf-8"))
        deps = pkg.get("dependencies", {})
        self.assertNotIn("gsap", deps)
        self.assertNotIn("remotion-bits", deps)
        self.assertNotIn("HyperFrames", pkg.get("description", ""))
        self.assertNotIn("GSAP", pkg.get("description", ""))

    def test_dark_collage_broll_script_dry_run(self) -> None:
        script = VIDEO_ENGINE_DIR / "scripts" / "generate_dark_collage_broll.py"
        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--id",
                "collage_test_chip",
                "--concept",
                "silicon chip routing packets",
                "--tags",
                "chip,ai,hardware",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["mode"], "dry_run")
        self.assertIn("#1C1F26", out["prompts"]["end_frame_prompt"])


if __name__ == "__main__":
    unittest.main()
