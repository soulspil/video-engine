"""Unit tests for publish_video_all.py (parallel Stage 6+7 runner)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import publish_video_all as pva  # noqa: E402


SAMPLE_VIDEO_MD = """# 多平台发布清单：2026-12-26 科技观察哨（1930 场次）

- **对应成片**：[video-1930.mp4](file:///tmp/video-1930.mp4)
- **外挂英文字幕（`en.srt` 路径）**：`/tmp/en.srt`
- **时长 / 规格**：42.00s（1260 帧）· 1080×1920 竖屏 · 30fps

---

## 五、多平台发布记录

- **外挂英文字幕（`en.srt`）**：`/tmp/en.srt`
"""


class TestPublishVideoAll(unittest.TestCase):
    def test_detect_baijiahao_cover_timeout_alert(self) -> None:
        alerts = pva._detect_alerts(
            "baijiahao",
            "uploading...\n[ALERT] 自定义封面控件「选择封面」超时 12s，已自动回退系统生成封面\n",
            None,
        )
        self.assertEqual(len(alerts), 1)
        self.assertIn("选择封面", alerts[0])

    def test_update_publish_section_and_slot_isolated_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video_1930 = root / "video-1930.mp4"
            md_1930 = root / "video-1930.md"
            srt_1930 = root / "video-1930.en.srt"
            video_1930.write_bytes(b"mp4")
            md_1930.write_text(SAMPLE_VIDEO_MD, encoding="utf-8")
            srt_1930.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")

            # Another slot's deliverables in the same day directory must remain untouched
            video_1000 = root / "video-1000.mp4"
            md_1000 = root / "video-1000.md"
            topic_1000 = root / "topic-1000.md"
            video_1000.write_bytes(b"mp4")
            md_1000.write_text("# morning\n", encoding="utf-8")
            topic_1000.write_text("# morning topic\n", encoding="utf-8")

            # Slot 1930 intermediates
            (root / "audio-1930").mkdir()
            (root / "audio-1930" / "master_audio.mp3").write_bytes(b"mp3")
            (root / "qc_frames-1930").mkdir()
            (root / "topic-1930.md").write_text("# topic\n", encoding="utf-8")
            (root / "script-1930.md").write_text("# script\n", encoding="utf-8")
            (root / "storyboard-1930.json").write_text("{}", encoding="utf-8")
            (root / "youtube-meta-1930.json").write_text("{}", encoding="utf-8")
            (root / "youtube-uploaded-1930.json").write_text('{"id":"abc123"}', encoding="utf-8")
            (root / "douyin-uploaded-1930.json").write_text('{"status":"FAILED"}', encoding="utf-8")
            # Legacy un-suffixed dir must NOT be deleted while slot 1000 exists
            (root / "assets").mkdir()

            fake_engine = root / "engine"
            fake_engine.mkdir()
            (fake_engine / "public-1930").mkdir()
            (fake_engine / "public").mkdir()

            results = {
                "youtube": {
                    "platform": "youtube",
                    "status": "SUCCESS",
                    "url": "https://youtube.com/shorts/abc123",
                    "captions_mounted": True,
                    "alerts": [],
                },
                "douyin": {
                    "platform": "douyin",
                    "status": "SKIPPED",
                    "alerts": [],
                },
                "baijiahao": {
                    "platform": "baijiahao",
                    "status": "SUCCESS",
                    "schedule": "immediate",
                    "alerts": ["[ALERT] 自定义封面超时，已回退系统封面"],
                },
            }
            pva.update_publish_section(md_1930, srt_1930, results, ["youtube", "douyin", "baijiahao"])
            md_txt = md_1930.read_text(encoding="utf-8")
            self.assertIn("https://youtube.com/shorts/abc123", md_txt)
            self.assertIn("`SKIPPED`", md_txt)
            self.assertIn("`[ALERT]`", md_txt)
            self.assertIn("video-1930.en.srt", md_txt)

            pva.cleanup_slot_intermediates(video_1930, "1930", results, keep_receipts=False, engine_dir=fake_engine)
            self.assertTrue(video_1930.is_file())
            self.assertTrue(md_1930.is_file())
            self.assertTrue(srt_1930.is_file())
            self.assertFalse((root / "audio-1930").exists())
            self.assertFalse((root / "qc_frames-1930").exists())
            self.assertFalse((root / "topic-1930.md").exists())
            self.assertFalse((root / "youtube-uploaded-1930.json").exists())
            # SKIPPED/non-SUCCESS receipt preserved for debugging
            self.assertTrue((root / "douyin-uploaded-1930.json").is_file())
            # Morning slot and shared engine dir preserved
            self.assertTrue(video_1000.is_file())
            self.assertTrue(md_1000.is_file())
            self.assertTrue(topic_1000.is_file())
            self.assertTrue((root / "assets").is_dir())
            self.assertFalse((fake_engine / "public-1930").exists())
            self.assertTrue((fake_engine / "public").is_dir())

    def test_run_platform_handles_exit_2_as_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "video-1930.mp4"
            md = root / "video-1930.md"
            video.write_bytes(b"mp4")
            md.write_text("# test\n", encoding="utf-8")
            stub = root / "stub_skip.py"
            stub.write_text(
                "import sys\n"
                "sys.stderr.write('SKIPPED: cookie expired\\nRun once:\\n  sau douyin login --account default --headed\\n')\n"
                "sys.exit(2)\n",
                encoding="utf-8",
            )
            res = pva._run_platform(
                "douyin", stub, "douyin-meta-{sid}.json", "douyin-uploaded-{sid}.json",
                video, md, "1930", None, "public", True, 30, False
            )
            self.assertEqual(res["status"], "SKIPPED")
            self.assertEqual(res["exit_code"], 2)
            self.assertIn("login", res.get("login_cmd", ""))

    def test_finalize_video_md_backfills_topic_track_before_cleanup(self) -> None:
        import finalize_video_md
        import topic_dedup

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video_1930 = root / "video-1930.mp4"
            md_1930 = root / "video-1930.md"
            topic_1930 = root / "topic-1930.md"
            video_1930.write_bytes(b"mp4")
            md_1930.write_text(
                "# 多平台发布清单\n\n"
                "- **本期 BGM 记录**：`02.mp3`\n"
                "- **下期埋钩待填**：无\n",
                encoding="utf-8",
            )
            topic_1930.write_text(
                "# 选题立项卡\n- **📌 选题类型**：池1C AI 反常识翻车与实用冷知识（晚场 AI）\n",
                encoding="utf-8",
            )
            finalize_video_md.update_video_md(
                md_1930,
                video_1930,
                {"duration_s": 42.0, "frames": 1260, "lufs": -14.5, "tp_db": -1.3, "lra_lu": 2.1},
                stage5b_status="PASS",
            )
            pva.cleanup_slot_intermediates(video_1930, "1930", {}, keep_receipts=False, engine_dir=root / "engine")
            self.assertFalse(topic_1930.exists())
            parsed_track = topic_dedup.extract_track_from_text(md_1930.read_text(encoding="utf-8"))
            self.assertIn("池1C", parsed_track)


if __name__ == "__main__":
    unittest.main()
