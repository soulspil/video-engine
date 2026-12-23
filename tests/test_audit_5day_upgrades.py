"""Unit tests for the 5-day audit upgrades (2026-12-18 ~ 2026-12-23):
1. Per-episode <stem>.en.srt naming (no bare en.srt overwrite on dual-slot days)
2. script_lint.py hard error on Chinese semicolon '；'
3. storyboard_lint.py:
   - bans TerminalLog on phone settings / photo / checklist scenes
   - bans DocZoomFocus on static_bank AI backdrop images
   - detects title count vs list length mismatch
   - detects same-day cross-session image_bank collision
   - validates zh/en numeric & punctuation alignment
4. finalize_video_md.py writeback (stem.en.srt, ffprobe duration/LUFS/TP/LRA, Stage 5B PASS, DISABLED)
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

import audio_engine  # noqa: E402
import finalize_video_md  # noqa: E402
import script_lint  # noqa: E402
import storyboard_lint  # noqa: E402
import upload_youtube  # noqa: E402


def _make_sb() -> dict:
    return {
        "episodeId": "audit-5day-test",
        "title": "测试分镜标题",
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
                "narration": "同样叫护眼屏，差价一千多？",
                "visualDirection": "Beat 1 撞击入场，Beat 2 徽章弹出。",
                "onScreenText": ["差价一千多"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "low_thud", "trigger": "scene_start"}],
                "asset": {
                    "required": True,
                    "type": "image_bank",
                    "path": "assets/static_bank/image_bank/vimg_01.png",
                },
                "templateProps": {"headline": "差价一千多?", "categoryBadge": "原理科普"},
                "subtitles": [
                    {"zh": "同样叫护眼屏", "en": "Both claim eye care"},
                    {"zh": "差价一千多？", "en": "Why the price gap?"},
                ],
            },
            {
                "sceneId": "s2",
                "chapter": "设置",
                "zone1Title": "手机设置路径对照",
                "visualTemplate": "SettingsSpecCard",
                "narration": "看清楚这2项开关就行。",
                "visualDirection": "Beat 1 卡片入场，Beat 2 逐行高亮。",
                "onScreenText": ["看2项开关"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "click", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "title": "显示与亮度开关",
                    "rows": [
                        {"label": "原彩显示", "kind": "toggle", "enabled": True},
                        {"label": "刷新率", "kind": "param", "value": "120Hz"},
                    ],
                },
                "subtitles": [
                    {"zh": "看清楚这2项开关", "en": "Check these 2 toggles"},
                ],
            },
            {
                "sceneId": "s3",
                "chapter": "原理",
                "zone1Title": "曲线变化一览",
                "visualTemplate": "DataTrendChart",
                "narration": "低亮度波动更明显。",
                "visualDirection": "Beat 1 曲线展开，Beat 2 峰值脉冲。",
                "onScreenText": ["低亮度波动"],
                "pauseAfterMs": 300,
                "sfxCues": [{"sound": "pop", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "title": "波动比例",
                    "unit": "%",
                    "points": [{"label": "低", "value": 45}, {"label": "高", "value": 10}],
                },
                "subtitles": [
                    {"zh": "低亮度波动更明显", "en": "More ripple at low brightness"},
                ],
            },
            {
                "sceneId": "s4",
                "chapter": "结论",
                "zone1Title": "官方参数最稳妥",
                "visualTemplate": "CompareSplit",
                "narration": "最稳妥还是查官方参数。",
                "visualDirection": "Beat 1 左侧入场，Beat 2 右侧对比突出。",
                "onScreenText": ["查官方参数"],
                "pauseAfterMs": 400,
                "sfxCues": [{"sound": "ding", "trigger": "scene_start"}],
                "asset": {"required": False, "type": "none"},
                "templateProps": {
                    "leftTitle": "体感判断",
                    "leftMetric": "仅参考",
                    "rightTitle": "官方参数",
                    "rightMetric": "最稳妥",
                },
                "subtitles": [
                    {"zh": "最稳妥查官方参数", "en": "Check official specs"},
                ],
            },
        ],
    }


class TestAudit5DayUpgrades(unittest.TestCase):
    def setUp(self) -> None:
        self.allowed = storyboard_lint.load_allowed_templates(
            VIDEO_ENGINE_DIR / "src" / "remotion" / "registry.json"
        )

    def test_en_srt_filename_isolated_per_slot(self) -> None:
        self.assertEqual(
            audio_engine.resolve_en_srt_filename(Path("/tmp/storyboard-0945.json")),
            "video-0945.en.srt",
        )
        self.assertEqual(
            audio_engine.resolve_en_srt_filename(Path("/tmp/storyboard-1930.json")),
            "video-1930.en.srt",
        )
        self.assertAlmostEqual(audio_engine.VOICE_TARGET_LUFS, -14.5)
        self.assertAlmostEqual(audio_engine.VOICE_TARGET_TP, -1.2)

    def test_script_lint_blocks_chinese_semicolon(self) -> None:
        md = """## 三、口播分镜脚本
[画面意图: 演示对比]
夜里晃眼；沾水也失灵。
[留白0.3秒给对比动画]
"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "script-semi.md"
            p.write_text(md, encoding="utf-8")
            res = script_lint.lint_script(
                p, VIDEO_ENGINE_DIR / "lexicons" / "Sensitive-lexicon" / "Vocabulary"
            )
        self.assertEqual(res["verdict"], "FAIL")
        self.assertTrue(any("分号" in e for e in res["errors"]), msg=res["errors"])

    def test_storyboard_bans_terminallog_for_phone_settings(self) -> None:
        sb = _make_sb()
        sb["scenes"][1]["visualTemplate"] = "TerminalLog"
        sb["scenes"][1]["templateProps"] = {"title": "手机设置路径", "lines": ["打开设置"]}
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("TerminalLog" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_storyboard_bans_doczoomfocus_on_static_bank(self) -> None:
        sb = _make_sb()
        sb["scenes"][1]["visualTemplate"] = "DocZoomFocus"
        sb["scenes"][1]["asset"] = {
            "required": True,
            "type": "image_bank",
            "path": "assets/static_bank/image_bank/vimg_05.png",
            "focusTarget": "设置开关",
        }
        sb["scenes"][1]["templateProps"] = {"zoomScale": 2.0, "calloutLabel": "设置开关"}
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("悬空红黄标框" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_storyboard_catches_title_count_mismatch(self) -> None:
        sb = _make_sb()
        sb["scenes"][1]["zone1Title"] = "认准 2 个标签"
        sb["scenes"][1]["templateProps"]["rows"].append(
            {"label": "避坑项", "kind": "status", "status": "bad", "badge": "别买"}
        )
        linter = storyboard_lint.Linter(allowed_templates=self.allowed)
        linter.validate(sb)
        self.assertTrue(
            any("标题数字与列表条数矛盾" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_storyboard_catches_same_day_image_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sb1 = _make_sb()
            sb2 = _make_sb()
            p1 = td_p / "storyboard-0945.json"
            p2 = td_p / "storyboard-1930.json"
            p1.write_text(json.dumps(sb1, ensure_ascii=False), encoding="utf-8")
            p2.write_text(json.dumps(sb2, ensure_ascii=False), encoding="utf-8")
            linter = storyboard_lint.Linter(allowed_templates=self.allowed)
            linter.validate(sb2, storyboard_path=p2)
        self.assertTrue(
            any("同日跨场次撞图拦截" in e["message"] for e in linter.errors),
            msg=linter.errors,
        )

    def test_en_srt_alignment_warns_missing_number_and_question_mark(self) -> None:
        issues = storyboard_lint.validate_en_srt_alignment(
            ["只看这3个指标？"], ["Check these metrics"]
        )
        self.assertEqual(len(issues), 2, msg=issues)

    def test_finalize_video_md_writeback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            mp4 = td_p / "video-0945.mp4"
            mp4.write_bytes(b"")
            srt = td_p / "video-0945.en.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
            md = td_p / "video-0945.md"
            md.write_text(
                "- **外挂英文字幕**：`en.srt`\n"
                "- **时长 / 规格**：50.00s（1500 帧）\n"
                "- **本期 BGM**：成片实测响度 `-14.6 LUFS`\n"
                "- **成片自检核验**：待 Stage 5B 终审确认。\n"
                "- **快手（Kuaishou）**：`SKIPPED`\n"
                "- 暂不支持自动挂载外挂字幕\n",
                encoding="utf-8",
            )
            out = finalize_video_md.update_video_md(
                md,
                mp4,
                {"duration_s": 51.23, "frames": 1537, "lufs": -14.5, "tp_db": -1.25, "lra_lu": 4.8},
                stage5b_status="PASS",
                captions_mounted=True,
            )
        self.assertIn("video-0945.en.srt", out)
        self.assertIn("51.23s（1537 帧）", out)
        self.assertIn("TP -1.25 dBTP", out)
        self.assertIn("LRA 4.80 LU", out)
        self.assertIn("Stage 5B 终审已 PASS", out)
        self.assertIn("`DISABLED`", out)
        self.assertIn("已自动挂载 `video-0945.en.srt`", out)

    def test_upload_youtube_reads_srt_end_seconds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            srt = Path(td) / "video-0945.en.srt"
            srt.write_text(
                "1\n00:00:00,000 --> 00:00:02,500\nHello\n\n"
                "2\n00:00:03,000 --> 00:00:49,250\nDone\n",
                encoding="utf-8",
            )
            self.assertAlmostEqual(upload_youtube._read_srt_end_seconds(srt), 49.25)


if __name__ == "__main__":
    unittest.main()
