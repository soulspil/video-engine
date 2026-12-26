"""Unit tests for TTS clause phrasing guards, highlight anti-gluing, and Whisper QA back-check."""

from __future__ import annotations

import json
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


def _make_minimal_storyboard(narration: str, zh_sub: str, highlights: list[str], extra_sub_zh: str = "它看两眼就夸规范") -> dict:
    return {
        "episodeId": "20261201-test",
        "title": "AI 审合同防踩坑",
        "videoConfig": {
            "width": 1080,
            "height": 1920,
            "platformPreset": "bilingual",
            "subtitleBottomOffset": 390,
        },
        "audioConfig": {
            "bgmVolume": 0.1,
        },
        "scenes": [
            {
                "sceneId": "scene_01",
                "chapter": "痛点",
                "visualTemplate": "HookImpact",
                "narration": narration,
                "visualDirection": "Beat 1 卡片砸入，Beat 2 红框告警。",
                "onScreenText": ["原件别直接发"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": zh_sub,
                        "en": "Do not send raw contracts to AI",
                        "highlights": highlights,
                    },
                    {
                        "zh": extra_sub_zh,
                        "en": "It praises it after two quick glances",
                        "highlights": ["夸规范"],
                    },
                ],
            },
            {
                "sceneId": "scene_02",
                "chapter": "脱敏",
                "visualTemplate": "ChatDemo",
                "narration": "先改名字，删证件号。",
                "visualDirection": "Beat 1 对话框展开，Beat 2 高亮脱敏。",
                "onScreenText": ["先脱敏再发送"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "先改名字删证件号",
                        "en": "Mask real names and IDs first",
                        "highlights": ["证件号"],
                    }
                ],
            },
            {
                "sceneId": "scene_03",
                "chapter": "指令",
                "visualTemplate": "ActionCard",
                "narration": "再发指令，单方立场。",
                "visualDirection": "Beat 1 指令卡入场，Beat 2 标红输出。",
                "onScreenText": ["锁定单方立场"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "再发指令单方立场",
                        "en": "Lock AI to your side only",
                        "highlights": ["立场"],
                    }
                ],
            },
            {
                "sceneId": "scene_04",
                "chapter": "兜底",
                "visualTemplate": "HeroMetric",
                "narration": "大额合同，找律师看。",
                "visualDirection": "Beat 1 仪表盘展示风险率，Beat 2 提示律师复核。",
                "onScreenText": ["大额找律师"],
                "templateProps": {"value": 100, "unit": "%", "label": "大额复核覆盖"},
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                "subtitles": [
                    {
                        "zh": "大额合同找律师看",
                        "en": "Have a lawyer review major contracts",
                        "highlights": ["律师"],
                    }
                ],
            },
        ],
    }


class TestTtsPhrasingAndHighlights(unittest.TestCase):
    def test_script_lint_flags_long_unpunctuated_clauses_and_clears_with_comma(self) -> None:
        bad_clauses = script_lint.find_long_unpunctuated_clauses("租房合同原件发AI，签完才发现退租扣光押金。")
        self.assertEqual(len(bad_clauses), 2)
        self.assertEqual(bad_clauses[0], ("warn", 9, "租房合同原件发AI"))
        self.assertEqual(bad_clauses[1], ("warn", 11, "签完才发现退租扣光押金"))

        err_clauses = script_lint.find_long_unpunctuated_clauses("签完才发现退租直接扣光全部押金。")
        self.assertEqual(err_clauses[0][0], "error")

        good_clauses = script_lint.find_long_unpunctuated_clauses("租房合同原件，发给AI，签完才发现，退租扣光押金。")
        self.assertEqual(good_clauses, [])

    def test_storyboard_lint_rejects_glued_highlights_and_long_narration_clauses(self) -> None:
        sb_bad = _make_minimal_storyboard(
            narration="租房合同原件发AI，它看两眼就夸规范。",
            zh_sub="租房合同原件发AI",
            highlights=["原件发AI"],
        )
        linter = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter.validate(sb_bad)
        err_msgs = [e["message"] for e in linter.errors]
        warn_msgs = [w["message"] for w in linter.warnings]
        self.assertTrue(any("中英文跨词粘连" in m for m in err_msgs), msg=err_msgs)
        self.assertTrue(any("无标点停顿" in m for m in warn_msgs), msg=warn_msgs)

        sb_4zh = _make_minimal_storyboard(
            narration="签完才发现，退租扣光押金。",
            zh_sub="签完才发现退租扣光押金",
            highlights=["扣光押金"],
            extra_sub_zh="还要赔房租",
        )
        linter_4zh = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter_4zh.validate(sb_4zh)
        self.assertTrue(any("4 个汉字" in w["message"] for w in linter_4zh.warnings), msg=linter_4zh.warnings)

        sb_good = _make_minimal_storyboard(
            narration="租房合同原件，直接发AI，它看两眼就夸规范。",
            zh_sub="租房合同原件直接发AI",
            highlights=["原件"],
        )
        linter_ok = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter_ok.validate(sb_good)
        self.assertEqual(linter_ok.errors, [], msg=linter_ok.errors)
        self.assertFalse(any("无标点停顿" in w["message"] or "跨词粘连" in w["message"] for w in linter_ok.warnings))

    def test_audio_engine_phrase_integrity_and_whisper_backcheck(self) -> None:
        issues_bad = audio_engine.check_tts_phrase_integrity("租房合同原件发AI，它看两眼就夸规范。")
        self.assertTrue(any("无标点长意群" in x for x in issues_bad), msg=issues_bad)
        issues_ok = audio_engine.check_tts_phrase_integrity("租房合同原件，直接发AI，它看两眼就夸规范。")
        self.assertEqual(issues_ok, [])

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir)
            (cache_dir / "bad_hash.json").write_text(
                json.dumps(
                    {
                        "tts_backend": "mlx_clone",
                        "transcript": "租房合同员建发AI，它看两眼就夸规范。",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            warn = audio_engine._audit_whisper_transcript(
                "租房合同原件发AI，它看两眼就夸规范。",
                cache_dir,
                "bad_hash",
            )
            self.assertIsNotNone(warn)
            self.assertLess(warn["similarity"], 0.92)

            (cache_dir / "good_hash.json").write_text(
                json.dumps(
                    {
                        "tts_backend": "mlx_clone",
                        "transcript": "租房合同原件，直接发AI，它看两眼就夸规范。",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            ok = audio_engine._audit_whisper_transcript(
                "租房合同原件，直接发AI，它看两眼就夸规范。",
                cache_dir,
                "good_hash",
            )
            self.assertIsNone(ok)

    def test_highlight_disambiguation_reduplication_and_lint(self) -> None:
        idx_with_poly = audio_engine.resolve_highlight_start_idx(
            "它压根不按字数数数",
            "数数",
            raw_narration="它压根不按字数{数|shǔ|蜀}{数|shù|树}。",
        )
        self.assertEqual(idx_with_poly, 7)

        idx_plain = audio_engine.resolve_highlight_start_idx(
            "它压根不按字数数数",
            "数数",
        )
        self.assertEqual(idx_plain, 7)

        # Explicitly overridden occurrence=0 still works when caller asks for it
        idx_occ0 = audio_engine.resolve_highlight_start_idx(
            "它压根不按字数数数",
            "数数",
            occurrence=0,
        )
        self.assertEqual(idx_occ0, 6)

        sb_ambig = _make_minimal_storyboard(
            narration="它压根不按字数数数，这事真离谱。",
            zh_sub="它压根不按字数数数",
            highlights=["数数"],
            extra_sub_zh="这事真离谱",
        )
        linter_ambig = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter_ambig.validate(sb_ambig)
        warn_msgs = [w["message"] for w in linter_ambig.warnings]
        self.assertTrue(any("重叠或重复匹配" in m for m in warn_msgs), msg=warn_msgs)

        sb_disambig = _make_minimal_storyboard(
            narration="它压根不按字数数数，这事真离谱。",
            zh_sub="它压根不按字数数数",
            highlights=[{"word": "数数", "style": "pill_accent", "occurrence": 1}],
            extra_sub_zh="这事真离谱",
        )
        sb_disambig["scenes"][0]["subtitles"][1]["highlights"] = ["离谱"]
        sb_disambig["scenes"][1]["asset"] = {
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_09_context_window.png",
        }
        linter_ok = storyboard_lint.Linter(allowed_templates=storyboard_lint.DEFAULT_TEMPLATES)
        linter_ok.validate(sb_disambig)
        self.assertEqual(linter_ok.errors, [], msg=linter_ok.errors)
        self.assertFalse(any("重叠或重复匹配" in w["message"] for w in linter_ok.warnings))

    def test_detect_mixed_cjk_ascii_pause_and_clause_slur(self) -> None:
        bounds = [
            {"text": "别", "offset_ms": 0.0, "duration_ms": 140.0},
            {"text": "让", "offset_ms": 140.0, "duration_ms": 200.0},
            {"text": "AI", "offset_ms": 340.0, "duration_ms": 320.0},
            {"text": "重", "offset_ms": 660.0, "duration_ms": 320.0},
            {"text": "新", "offset_ms": 980.0, "duration_ms": 220.0},
            {"text": "数", "offset_ms": 1200.0, "duration_ms": 180.0},
            {"text": "贴", "offset_ms": 1380.0, "duration_ms": 240.0},
            {"text": "进", "offset_ms": 1620.0, "duration_ms": 200.0},
            {"text": "WPS", "offset_ms": 2047.0, "duration_ms": 620.0},
            {"text": "文", "offset_ms": 2667.0, "duration_ms": 260.0},
            {"text": "字", "offset_ms": 2927.0, "duration_ms": 240.0},
        ]
        display = "别让AI重新数，贴进WPS文字。"
        pause_warns = audio_engine._detect_abnormal_char_pauses(
            scene_id="S07",
            boundaries=bounds,
            display_text=display,
            alignment_backend="stable-ts+mlx_whisper",
        )
        self.assertTrue(
            any(w["left_token"] == "进" and w["right_token"] == "WPS" and w["gap_ms"] >= 220.0 for w in pause_warns),
            msg=pause_warns,
        )

        slur_warns = audio_engine._detect_clause_slurs(
            scene_id="S07",
            boundaries=bounds,
            display_text=display,
            alignment_backend="stable-ts+mlx_whisper",
            vad_wav=None,
            min_gap_ms=75.0,
        )
        self.assertTrue(
            any(w["punct"] == "，" and w["aligned_gap_ms"] < 75.0 for w in slur_warns),
            msg=slur_warns,
        )


if __name__ == "__main__":
    unittest.main()
