"""Unit tests for v2.1 short-video pipeline lints (14-char lines, 3-zone, high-density components, highlights, en.srt)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import audio_engine  # noqa: E402
import script_lint  # noqa: E402
import storyboard_lint  # noqa: E402


def _make_v21_storyboard() -> dict:
    return {
        "episodeId": "v21-unit-test",
        "title": "AI 生成密码撞车实测",
        "videoConfig": {
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "introMs": 0,
            "introBgVideo": "assets/static_bank/intro_bg/intro_obsidian_beam.mp4",
            "subtitleBottomOffset": 310,
            "platformPreset": "zh-only",
        },
        "audioConfig": {"bgmVolume": 0.1},
        "scenes": [
            {
                "sceneId": "s1",
                "chapter": "痛点",
                "visualTemplate": "HeroMetric",
                "narration": "让AI写密码，撞车率高达36%。",
                "visualDirection": "Beat 1 数字滚轮冲到36%，Beat 2 高危徽章脉冲弹出。",
                "onScreenText": ["撞车率36%"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                "templateProps": {"value": 36, "unit": "%", "label": "重复撞车率"},
                "subtitles": [
                    {
                        "zh": "让AI写密码",
                        "en": "Asking AI to write passwords",
                        "highlights": [{"word": "密码", "style": "pop_yellow"}],
                    },
                    {
                        "zh": "撞车率高达36%",
                        "en": "Hits a 36% collision rate",
                        "highlights": [{"word": "36%", "style": "pill_red"}],
                    },
                ],
            },
            {
                "sceneId": "s2",
                "chapter": "原理",
                "zone1Title": "只会高频凑数",
                "visualTemplate": "EvidenceCard",
                "narration": "它没有骰子，只会高频凑数。",
                "visualDirection": "Beat 1 展示对比样本，Beat 2 荧光笔扫过并红框脉冲。",
                "onScreenText": ["概率高频凑数"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                "templateProps": {"title": "样本实证"},
                "subtitles": [
                    {
                        "zh": "它没有骰子",
                        "en": "It has no true random dice",
                        "highlights": [],
                    },
                    {
                        "zh": "只会高频凑数",
                        "en": "It only picks frequent patterns",
                        "highlights": [{"word": "凑数", "style": "pop_yellow"}],
                    },
                ],
            },
            {
                "sceneId": "s3",
                "chapter": "解法",
                "zone1Title": "直接调用安全库",
                "visualTemplate": "DiagramFlow",
                "asset": {
                    "required": True,
                    "type": "image_bank",
                    "path": "assets/static_bank/image_bank/vimg_01_privacy_shield.png",
                },
                "narration": "写段脚本，直接用安全库。",
                "visualDirection": "Beat 1-3 逐节点推进流转并触发 Lottie 动效。",
                "onScreenText": ["调用安全库"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                "templateProps": {
                    "title": "加密生成链路",
                    "nodes": [{"label": "安全库", "icon": "lock"}],
                },
                "subtitles": [
                    {
                        "zh": "写段脚本直接用安全库",
                        "en": "Script your system security library",
                        "highlights": [{"word": "安全库", "style": "pill_accent"}],
                    }
                ],
            },
            {
                "sceneId": "s4",
                "chapter": "避坑",
                "visualTemplate": "TerminalLog",
                "narration": "本地跑一遍，密码才安全。",
                "visualDirection": "Beat 1 打字机流式输出，Beat 2 弹出 PASS 徽章。",
                "onScreenText": ["本地跑一遍"],
                "pauseAfterMs": 360,
                "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                "templateProps": {"lines": [{"text": "PASS", "status": "PASS"}]},
                "subtitles": [
                    {
                        "zh": "本地跑一遍密码才安全",
                        "en": "Run locally for safe passwords",
                        "highlights": [{"word": "安全", "style": "pop_yellow"}],
                    }
                ],
            },
        ],
    }


class TestV21PipelineLints(unittest.TestCase):
    def test_v21_storyboard_passes_with_zero_errors(self) -> None:
        sb = _make_v21_storyboard()
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(sb)
        self.assertEqual(linter.errors, [], msg=linter.errors)
        non_scene_count_warns = [w for w in linter.warnings if "建议 45 秒科普拆为 6~8 幕" not in w["message"]]
        self.assertEqual(non_scene_count_warns, [], msg=non_scene_count_warns)

    def test_rejects_over_14_char_line_and_excess_highlights(self) -> None:
        sb = _make_v21_storyboard()
        sb["scenes"][0]["subtitles"][0]["zh"] = "这是一行超过十四个汉字的超级长字幕测试"
        sb["scenes"][0]["subtitles"][1]["highlights"] = [
            {"word": "撞车", "style": "pop_yellow"},
            {"word": "高达", "style": "pill_red"},
            {"word": "36%", "style": "pill_accent"},
        ]
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(sb)
        msgs = [e["message"] for e in linter.errors]
        self.assertTrue(any("> 14" in m for m in msgs), msg=msgs)
        self.assertTrue(any("highlights 最多 2 个" in m for m in msgs), msg=msgs)

    def test_rejects_missing_high_density_components(self) -> None:
        sb = _make_v21_storyboard()
        sb["scenes"][0]["visualTemplate"] = "HookImpact"
        sb["scenes"][0]["templateProps"] = {"headline": "撞车率36%"}
        sb["scenes"][1]["visualTemplate"] = "CompareSplit"
        sb["scenes"][1]["templateProps"] = {
            "leftTitle": "A",
            "leftMetric": "1",
            "rightTitle": "B",
            "rightMetric": "2",
        }
        sb["scenes"][2]["visualTemplate"] = "ActionCard"
        sb["scenes"][2]["templateProps"] = {"steps": ["步骤一", "步骤二"], "headerLabel": "实操"}
        sb["scenes"][3]["visualTemplate"] = "CompareSplit"
        sb["scenes"][3]["templateProps"] = {
            "leftTitle": "C",
            "leftMetric": "3",
            "rightTitle": "D",
            "rightMetric": "4",
        }
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(sb)
        msgs = [e["message"] for e in linter.errors]
        self.assertTrue(any("至少包含 2 个非列表类高密度组件" in m for m in msgs), msg=msgs)

    def test_script_lint_enforces_14_char_line_limit(self) -> None:
        content = """# 测试

## 三、口播分镜脚本

[画面意图: 痛点展示]
这句超过十四个字肯定要报错拦截。
[留白0.4秒]
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "script-1900.md"
            p.write_text(content, encoding="utf-8")
            res = script_lint.lint_script(
                p,
                VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary",
            )
            self.assertTrue(any("超 14 字字幕上限" in e for e in res["errors"]), msg=res["errors"])

    def test_export_en_srt_utf8_no_bom_and_comma_ms(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vm = {
                "lines": [
                    {"start_ms": 1200, "end_ms": 3600, "en": "hello world,"},
                    {"start_ms": 3900, "end_ms": 5400, "en": "second line."},
                ]
            }
            srt_path = audio_engine.export_en_srt(vm, Path(td))
            raw = srt_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            txt = raw.decode("utf-8")
            self.assertIn("00:00:01,200 --> 00:00:03,600\nHello world\n", txt)
            self.assertIn("00:00:03,900 --> 00:00:05,400\nSecond line\n", txt)
