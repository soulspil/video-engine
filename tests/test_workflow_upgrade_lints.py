"""Unit tests for the workflow upgrade rules:
1. SettingsSpecCard validation & AI UI text-risk warning in storyboard_lint.py
2. Empirical anti-absolutism & boundary/official fallback warnings in script_lint.py
3. Comparison video quick self-check guidance warning in script_lint.py
4. AI asset prompt guards in flow_plan.py / scan_static_bank_gaps.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import script_lint  # noqa: E402
import storyboard_lint  # noqa: E402
from scripts import flow_plan, scan_static_bank_gaps  # noqa: E402


def _make_base_storyboard(settings_rows: list[dict] | None = None) -> dict:
    rows = settings_rows if settings_rows is not None else [
        {"label": "原彩显示", "kind": "toggle", "enabled": True},
        {"label": "刷新率", "kind": "param", "value": "120Hz", "status": "ok"},
        {"label": "低频护眼", "kind": "status", "status": "warn", "badge": "按机型"},
    ]
    return {
        "episodeId": "upgrade-unit-test",
        "title": "两款屏幕规格对比自查",
        "videoConfig": {
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "introMs": 0,
            "subtitleBottomOffset": 310,
            "platformPreset": "zh-only",
            "themePreset": "cyber_real",
        },
        "audioConfig": {"bgmVolume": 0.1},
        "scenes": [
            {
                "sceneId": "s1",
                "chapter": "痛点",
                "zone1Title": "买新机屏幕怎么选",
                "visualTemplate": "HookImpact",
                "narration": "同样叫护眼屏，差价一千多，到底差在哪？",
                "visualDirection": "Beat 1 痛点标题撞击入场，Beat 2 疑问徽章弹出并微推镜头。",
                "onScreenText": ["差价一千多"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                "asset": {
                    "required": True,
                    "type": "image_bank",
                    "path": "assets/static_bank/image_bank/vimg_01.png",
                },
                "templateProps": {
                    "headline": "差价一千多差在哪？",
                    "badge": "别只看宣传词",
                },
                "subtitles": [
                    {
                        "zh": "同样叫护眼屏",
                        "en": "Both claim to protect your eyes",
                        "highlights": [{"word": "护眼屏", "style": "pop_yellow"}],
                    },
                    {
                        "zh": "差价一千多差在哪？",
                        "en": "Why is there a big price gap?",
                        "highlights": [{"word": "一千多", "style": "pill_red"}],
                    },
                ],
            },
            {
                "sceneId": "s2",
                "chapter": "自查",
                "zone1Title": "设置页参数对照",
                "visualTemplate": "SettingsSpecCard",
                "narration": "多半看调光方式，但部分机型会混用，最稳妥还是查官方参数。",
                "visualDirection": "Beat 1 暗色设置卡片入场，Beat 2 逐行高亮开关与刷新率参数，Beat 3 弹出底部自查路径。",
                "onScreenText": ["查官方参数"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "title": "屏幕显示与调光参数",
                    "platformTag": "iOS / 安卓",
                    "rows": rows,
                    "highlightSequence": [
                        {"row": 0, "startRatio": 0.1},
                        {"row": 1, "startRatio": 0.45},
                    ],
                    "footerNote": "快速确认：设置 → 显示与亮度，或查官网规格表",
                },
                "subtitles": [
                    {
                        "zh": "多半看调光方式",
                        "en": "It mostly depends on dimming tech",
                        "highlights": [{"word": "调光方式", "style": "pop_yellow"}],
                    },
                    {
                        "zh": "部分机型会混用",
                        "en": "Some models mix both approaches",
                        "highlights": [{"word": "混用", "style": "pill_accent"}],
                    },
                    {
                        "zh": "最稳妥查官方参数",
                        "en": "Always double check official specs",
                        "highlights": [{"word": "官方参数", "style": "pill_red"}],
                    },
                ],
            },
            {
                "sceneId": "s3",
                "chapter": "原理",
                "zone1Title": "核心指标实测对比",
                "visualTemplate": "HeroMetric",
                "narration": "八成用户只看宣传词，忽略实际参数。",
                "visualDirection": "Beat 1 环形仪表盘冲至80%，Beat 2 提示徽章弹出。",
                "onScreenText": ["别只看宣传词"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "value": 80,
                    "unit": "%",
                    "label": "容易忽略的细节",
                    "badge": "实测观察",
                },
                "subtitles": [
                    {
                        "zh": "八成用户只看宣传词",
                        "en": "Most users only check marketing claims",
                        "highlights": [{"word": "宣传词", "style": "pop_yellow"}],
                    },
                    {
                        "zh": "忽略实际参数",
                        "en": "And overlook the actual specs",
                        "highlights": [{"word": "参数", "style": "pill_accent"}],
                    },
                ],
            },
            {
                "sceneId": "s4",
                "chapter": "对比",
                "zone1Title": "方案差异一目了然",
                "visualTemplate": "CompareSplit",
                "narration": "低亮度敏感人群，先看官方规格表再下手。",
                "visualDirection": "Beat 1 左侧卡片入场，Beat 2 右侧对比卡片滑入高亮结论。",
                "onScreenText": ["先查规格表"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "leftTitle": "经验自检",
                    "leftMetric": "仅作倾向",
                    "rightTitle": "官方规格表",
                    "rightMetric": "最稳兜底",
                    "winnerSide": "right",
                    "winnerLabel": "推荐核验",
                },
                "subtitles": [
                    {
                        "zh": "低亮度敏感人群",
                        "en": "If you are sensitive at low brightness",
                        "highlights": [{"word": "低亮度", "style": "pop_yellow"}],
                    },
                    {
                        "zh": "先看官方规格表再买",
                        "en": "Check official specs before buying",
                        "highlights": [{"word": "规格表", "style": "pill_accent"}],
                    },
                ],
            },
        ],
    }


class TestWorkflowUpgradeLints(unittest.TestCase):
    def setUp(self) -> None:
        self.registry_path = VIDEO_ENGINE_DIR / "src" / "remotion" / "registry.json"
        self.allowed = storyboard_lint.load_allowed_templates(self.registry_path)

    def test_settings_spec_card_registered_and_passes(self) -> None:
        self.assertIn("SettingsSpecCard", self.allowed)
        sb = _make_base_storyboard()
        # Add a middle scene doc/image? Notice s2 is SettingsSpecCard (not image_bank/broll), add asset image_bank on s2
        sb["scenes"][1]["asset"] = {
            "required": False,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_02.png",
        }
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertEqual(linter.errors, [], msg=linter.errors)

    def test_settings_spec_card_requires_non_empty_rows(self) -> None:
        sb = _make_base_storyboard(settings_rows=[])
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("SettingsSpecCard 必须提供非空 rows" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_settings_spec_card_rejects_highlight_jump_without_sequence(self) -> None:
        sb = _make_base_storyboard()
        sb["scenes"][1]["templateProps"].pop("highlightSequence", None)
        sb["scenes"][1]["templateProps"]["highlightRow"] = 2
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("未配 highlightSequence" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_ai_ui_text_risk_warns_on_image_bank_non_ui_template(self) -> None:
        sb = _make_base_storyboard()
        sb["scenes"][0]["visualDirection"] = "Beat 1 展示高清屏幕文字与手机设置页界面，Beat 2 推镜强调。"
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("AI 素材防乱码提示" in w["message"] for w in linter.warnings),
            msg=linter.warnings,
        )

    def test_script_lint_warns_on_absolute_empirical_and_missing_self_check(self) -> None:
        md = """## 三、口播分镜脚本
[画面意图: 对比两个方案差异]
两款方案对比下来，差距真大。
[留白0.3秒给对比动画]
你肉眼看一眼，百分百是硬件问题。
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "script-test.md"
            p.write_text(md, encoding="utf-8")
            res = script_lint.lint_script(p, VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary")
        warns = "\n".join(res["warnings"])
        self.assertIn("经验判断禁绝对化提示", warns)
        self.assertIn("官方兜底核验提示", warns)
        self.assertIn("对比类快速自查提示", warns)

    def test_script_lint_clean_when_hedged_with_fallback_and_self_check(self) -> None:
        md = """## 三、口播分镜脚本
[画面意图: 展示规格差异和自查入口]
两款方案区别在哪？
[留白0.3秒给对比动画]
多半是调光方式不同，
但特定条件下也可能混用。
快速确认自己属于哪一种，
去系统设置里看型号，
最稳妥还是查官方参数。
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "script-clean.md"
            p.write_text(md, encoding="utf-8")
            res = script_lint.lint_script(p, VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary")
        warns = "\n".join(res["warnings"])
        self.assertNotIn("经验判断禁绝对化提示", warns)
        self.assertNotIn("经验自检边界提示", warns)
        self.assertNotIn("官方兜底核验提示", warns)
        self.assertNotIn("对比类快速自查提示", warns)

    def test_ai_prompt_helpers_forbid_ui_menus_and_garbled_glyphs(self) -> None:
        img_prompt = flow_plan.clean_flow_prompt("matte black smartphone held in hand", is_video=False)
        self.assertIn("no readable UI menus", img_prompt)
        self.assertIn("zero garbled glyphs", img_prompt)
        self.assertIn("zero pseudo-text", scan_static_bank_gaps.DARK_IMAGE_STYLE_SUFFIX)
        self.assertIn("zero pseudo-text", scan_static_bank_gaps.DARK_BROLL_STYLE_SUFFIX)
        self.assertIn("blurred screens only", scan_static_bank_gaps.DARK_IMAGE_STYLE_SUFFIX)

    def test_registry_has_12_templates(self) -> None:
        reg = json.loads(self.registry_path.read_text(encoding="utf-8"))
        names = [c["name"] for c in reg["components"]]
        self.assertEqual(len(names), 12)
        self.assertIn("SettingsSpecCard", names)


if __name__ == "__main__":
    unittest.main()
