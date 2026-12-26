"""Tests ensuring on-screen AI prompt blocks are excluded from spoken word counts and storyboard script matching."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

import script_lint  # noqa: E402
import storyboard_lint  # noqa: E402


SAMPLE_SCRIPT_WITH_PROMPTS = """# 口播测试稿

## 三、口播分镜脚本

[画面意图: 开场痛点对比]
让 AI 写周报总像太空话。
[留白0.4秒给对比动画]

[画面意图: 展示画面提示词，只画不读]
直接抄屏幕上这段提示词约束。

```prompt
请先列出本周完成的 3 件具体事项，每件只写“动作 + 结果数据”，禁止空话形容词。如果缺少数据直接标“待补充”，不要替我编造任何数字。
```

> 画面提示词备选：请以三段式输出，先给结论再给证据，最后列下一步动作。

[画面提示词: 角色：资深编辑；任务：用通俗大白话改写以下段落，保留全部数字。]

你平时用 AI 最头疼写啥？
学会这套提示词写法就够了。
"""


class TestPromptDisplayExclusion(unittest.TestCase):
    def test_script_lint_excludes_fenced_quoted_and_tagged_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            script_path = Path(tmpdir) / "script-1900.md"
            script_path.write_text(SAMPLE_SCRIPT_WITH_PROMPTS, encoding="utf-8")

            spoken, cue_count = script_lint.extract_voiceover(SAMPLE_SCRIPT_WITH_PROMPTS, raw_mode=False)
            spoken_joined = "\n".join(line for _, line in spoken)

            self.assertEqual(cue_count, 2)
            self.assertNotIn("动作 + 结果数据", spoken_joined)
            self.assertNotIn("三段式输出", spoken_joined)
            self.assertNotIn("资深编辑", spoken_joined)
            self.assertIn("直接抄屏幕上这段提示词约束。", spoken_joined)

            result = script_lint.lint_script(
                script_path,
                VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary",
            )
            # Only the 3 spoken lines should be counted (~33 chars, well below 240 and no >15-char line error from the prompt)
            self.assertLess(result["metrics"]["chars_no_punct"], 50)
            self.assertFalse(any("超 15 字字幕上限" in err for err in result["errors"]))

    def test_storyboard_lint_excludes_fenced_and_tagged_prompts_from_script_match(self) -> None:
        extracted = storyboard_lint.extract_spoken_text_from_script(SAMPLE_SCRIPT_WITH_PROMPTS)
        self.assertNotIn("动作 + 结果数据", extracted)
        self.assertNotIn("三段式输出", extracted)
        self.assertNotIn("资深编辑", extracted)
        self.assertIn("直接抄屏幕上这段提示词约束", extracted)

        # Verify ActionCard with promptText passes storyboard_lint cleanly against the script
        storyboard_data = {
            "episodeId": "2026-11-26-1900",
            "title": "用对提示词约束",
            "videoConfig": {
                "width": 1080,
                "height": 1920,
                "subtitleBottomOffset": 310,
                "platformPreset": "zh-only",
            },
            "audioConfig": {"bgmVolume": 0.1},
            "scenes": [
                {
                    "sceneId": "scene_01",
                    "chapter": "痛点",
                    "zone1Title": "写周报总像空话",
                    "visualTemplate": "HookImpact",
                    "narration": "让 AI 写周报总像太空话。",
                    "visualDirection": "Beat 1 大字砸入，Beat 2 红线划掉空话。",
                    "onScreenText": ["AI 周报像空话"],
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                    "subtitles": [
                        {
                            "zh": "让 AI 写周报总像太空话",
                            "en": "AI weekly reports sound empty",
                            "highlights": ["太空话"],
                        }
                    ],
                },
                {
                    "sceneId": "scene_02",
                    "chapter": "解法",
                    "zone1Title": "直接照抄画面约束",
                    "visualTemplate": "ActionCard",
                    "narration": "直接抄屏幕上，这段提示词约束。",
                    "visualDirection": "Beat 1 卡片入场，Beat 2 提示词框高亮展示。",
                    "onScreenText": ["直接抄这段提示词"],
                    "templateProps": {
                        "steps": ["锁定输出格式", "缺数据标待补充"],
                        "promptLabel": "画面提示词 · 直接照抄",
                        "promptText": "请先列出本周完成的 3 件具体事项，每件只写“动作 + 结果数据”，禁止空话形容词。",
                    },
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                    "subtitles": [
                        {
                            "zh": "直接抄屏幕上这段提示词约束",
                            "en": "Copy the prompt shown on screen",
                            "highlights": ["提示词"],
                        }
                    ],
                },
                {
                    "sceneId": "scene_03",
                    "chapter": "对比",
                    "zone1Title": "用AI最头疼写啥",
                    "visualTemplate": "ChatDemo",
                    "asset": {
                        "required": True,
                        "type": "image_bank",
                        "path": "assets/static_bank/image_bank/vimg_09_context_window.png",
                    },
                    "narration": "你平时用 AI 最头疼写啥？",
                    "visualDirection": "Beat 1 左右对照，Beat 2 高亮互动钩子。",
                    "onScreenText": ["你最头疼写啥"],
                    "pauseAfterMs": 300,
                    "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                    "subtitles": [
                        {
                            "zh": "你平时用 AI 最头疼写啥？",
                            "en": "What do you hate writing with AI?",
                            "highlights": ["最头疼"],
                        }
                    ],
                },
                {
                    "sceneId": "scene_04",
                    "chapter": "收尾",
                    "zone1Title": "固定结构一步到位",
                    "visualTemplate": "HeroMetric",
                    "narration": "学会这套，提示词写法就够了。",
                    "visualDirection": "Beat 1 指标卡片展开，Beat 2 高亮关键词收束。",
                    "onScreenText": ["提示词写法"],
                    "templateProps": {"value": 3, "unit": "行", "label": "核心约束句"},
                    "pauseAfterMs": 360,
                    "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                    "subtitles": [
                        {
                            "zh": "学会这套提示词写法就够了",
                            "en": "Master this prompt structure once",
                            "highlights": ["提示词"],
                        }
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            script_path = Path(tmpdir) / "script-1900.md"
            script_path.write_text(SAMPLE_SCRIPT_WITH_PROMPTS, encoding="utf-8")
            linter = storyboard_lint.Linter(
                allowed_templates=storyboard_lint.load_allowed_templates(
                    VIDEO_ENGINE_DIR / "src" / "remotion" / "registry.json"
                )
            )
            linter.validate(storyboard_data, script_path=script_path)
            self.assertEqual(linter.errors, [], f"Unexpected errors: {linter.errors}")

    def test_critical_polyphone_sai_blocked_when_unmarked_and_mapped_when_marked(self) -> None:
        lex_dir = VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary"
        unmarked = SAMPLE_SCRIPT_WITH_PROMPTS.replace(
            "直接抄屏幕上这段提示词约束。",
            "普通背景塞中间。",
        )
        marked = SAMPLE_SCRIPT_WITH_PROMPTS.replace(
            "直接抄屏幕上这段提示词约束。",
            "普通背景{塞|sāi|腮}中间。",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            p_unmarked = Path(tmpdir) / "unmarked.md"
            p_marked = Path(tmpdir) / "marked.md"
            p_unmarked.write_text(unmarked, encoding="utf-8")
            p_marked.write_text(marked, encoding="utf-8")

            res_unmarked = script_lint.lint_script(p_unmarked, lex_dir)
            self.assertTrue(
                any("塞中间" in err for err in res_unmarked["errors"]),
                f"Expected unmarked 塞中间 error, got: {res_unmarked['errors']}",
            )

            res_marked = script_lint.lint_script(p_marked, lex_dir)
            self.assertFalse(
                any("塞" in err for err in res_marked["errors"]),
                f"Unexpected 塞 error after annotation: {res_marked['errors']}",
            )
            self.assertEqual(script_lint.render_tts_text("普通背景{塞|sāi|腮}中间"), "普通背景腮中间")
            self.assertEqual(script_lint.strip_polyphone_marks("普通背景{塞|sāi|腮}中间"), "普通背景塞中间")


if __name__ == "__main__":
    unittest.main()
