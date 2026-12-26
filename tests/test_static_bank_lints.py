"""Unit tests for static_bank asset validation in storyboard_lint.py."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import storyboard_lint  # noqa: E402


def _make_base_storyboard() -> dict:
    return {
        "episodeId": "2026-11-30-1900",
        "title": "AI 推理机制拆解",
        "videoConfig": {
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "introMs": 500,
            "introBgVideo": "assets/static_bank/intro_bg/intro_obsidian_beam.mp4",
            "introTitleTop": "大模型到底",
            "introTitleHighlight": "怎么数数字",
            "subtitleBottomOffset": 390,
            "platformPreset": "bilingual",
        },
        "audioConfig": {"bgmVolume": 0.1},
        "scenes": [
            {
                "sceneId": "scene_01",
                "chapter": "痛点",
                "visualTemplate": "HookImpact",
                "narration": "让 AI 数清字数真这么难吗？",
                "visualDirection": "Beat 1 标题撞击入场，Beat 2 报错弹窗弹出。",
                "onScreenText": ["AI 数不清字数"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "让 AI 数清字数真这么难吗？",
                        "en": "Is counting words really this hard for AI?",
                        "highlights": ["数清字数"],
                    }
                ],
            },
            {
                "sceneId": "scene_02",
                "chapter": "原理",
                "zone1Title": "拆成词块去预测",
                "visualTemplate": "VisualMetaphor",
                "narration": "它只把整句话，拆成词块去预测。",
                "visualDirection": "Beat 1 动态底图切入，Beat 2 词块拆解浮现。",
                "onScreenText": ["按词块预测"],
                "asset": {
                    "required": True,
                    "type": "broll_video",
                    "path": "assets/static_bank/broll_bank/neural_pulse.mp4",
                },
                "templateProps": {
                    "metaphorType": "token_split",
                    "metricLabel": "词块拆解机制",
                },
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "soft_whoosh", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "它只把整句话拆成词块去预测",
                        "en": "It splits sentences into token chunks instead",
                        "highlights": ["词块"],
                    }
                ],
            },
            {
                "sceneId": "scene_03",
                "chapter": "原理",
                "zone1Title": "代码计数一次就准",
                "visualTemplate": "CompareSplit",
                "narration": "用代码工具计数一次就能准。",
                "visualDirection": "Beat 1 左侧误区卡片入场，Beat 2 右侧方案胜出。",
                "onScreenText": ["代码计数更稳"],
                "templateProps": {
                    "leftTitle": "纯靠提示",
                    "leftMetric": "易飘",
                    "rightTitle": "工具计数",
                    "rightMetric": "精准",
                    "winnerSide": "right",
                },
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "用代码工具计数一次就能准",
                        "en": "Tool-based counting hits the exact target",
                        "highlights": ["代码工具"],
                    }
                ],
            },
            {
                "sceneId": "scene_04",
                "chapter": "避坑",
                "zone1Title": "算力校验稳妥兜底",
                "visualTemplate": "VisualMetaphor",
                "narration": "加个算力芯片校验就稳了。",
                "visualDirection": "Beat 1 背景脉动流转，Beat 2 3D 芯片图标悬浮点亮。",
                "onScreenText": ["芯片校验兜底"],
                "asset": {
                    "required": True,
                    "type": "icon_3d",
                    "path": "assets/static_bank/icons_3d/icon_gpu_chip.png",
                },
                "templateProps": {
                    "metaphorType": "chip_verify",
                    "metricLabel": "算力校验稳态",
                    "brollVideoPath": "assets/static_bank/broll_bank/chip_circuit.mp4",
                },
                "pauseAfterMs": 350,
                "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "加个算力芯片校验就稳了",
                        "en": "Adding a compute check keeps output accurate",
                        "highlights": ["算力芯片"],
                    }
                ],
            },
        ],
    }


class TestStaticBankLints(unittest.TestCase):
    def test_broll_video_and_icon_3d_png_pass(self) -> None:
        data = _make_base_storyboard()
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        self.assertEqual(linter.errors, [], f"Unexpected errors: {linter.errors}")

    def test_jpg_on_visual_metaphor_is_rejected(self) -> None:
        for asset_type in ("none", "ui_mockup", "icon_3d", "broll_video"):
            data = _make_base_storyboard()
            data["scenes"][1]["asset"] = {
                "required": True,
                "type": asset_type,
                "path": "assets/photo_real_rice.jpg",
            }
            linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
            linter.validate(data)
            self.assertGreater(
                len(linter.errors),
                0,
                f"Expected .jpg asset to fail for type={asset_type}",
            )

    def test_non_static_bank_path_is_rejected(self) -> None:
        data = _make_base_storyboard()
        data["scenes"][1]["asset"] = {
            "required": True,
            "type": "broll_video",
            "path": "assets/random_clip.mp4",
        }
        data["scenes"][3]["asset"] = {
            "required": True,
            "type": "icon_3d",
            "path": "assets/random_icon.png",
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        error_paths = {e["path"] for e in linter.errors}
        self.assertIn("$.scenes[1].asset.path", error_paths)
        self.assertIn("$.scenes[3].asset.path", error_paths)

    def test_intro_bg_video_rejects_jpg_and_outside_paths(self) -> None:
        data = _make_base_storyboard()
        data["videoConfig"]["introBgVideo"] = "video-intro-bg.jpg"
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        self.assertTrue(
            any(e["path"] == "$.videoConfig.introBgVideo" for e in linter.errors)
        )

    def test_image_bank_png_passes_in_middle_scenes(self) -> None:
        data = _make_base_storyboard()
        data["scenes"][1]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_09_context_window.png",
        }
        data["scenes"][2]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_01_privacy_shield.png",
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        self.assertEqual(linter.errors, [], f"Unexpected errors: {linter.errors}")
        self.assertTrue(
            any("相邻两幕连续使用 image_bank" in w["message"] for w in linter.warnings)
        )

    def test_image_bank_rejected_in_s01_and_intro(self) -> None:
        data = _make_base_storyboard()
        data["videoConfig"]["introBgVideo"] = "assets/static_bank/image_bank/vimg_01_privacy_shield.png"
        data["scenes"][0]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_01_privacy_shield.png",
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        error_paths = {e["path"] for e in linter.errors}
        self.assertIn("$.videoConfig.introBgVideo", error_paths)
        # S01 HookImpact now explicitly permits image_bank full-bleed backdrop
        self.assertNotIn("$.scenes[0].asset", error_paths)

    def test_image_bank_duplicate_and_invalid_paths_rejected(self) -> None:
        data = _make_base_storyboard()
        data["scenes"][1]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_09_context_window.png",
        }
        data["scenes"][3]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_09_context_window.png",
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(data)
        self.assertTrue(any("重复使用相同 image_bank" in e["message"] for e in linter.errors))

        data2 = _make_base_storyboard()
        data2["scenes"][1]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/random_bg.png",
        }
        linter2 = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter2.validate(data2)
        self.assertTrue(
            any(e["path"] == "$.scenes[1].asset.path" for e in linter2.errors)
        )


if __name__ == "__main__":
    unittest.main()
