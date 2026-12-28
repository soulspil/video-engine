from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import publish_xiaohongshu_video as pub_xhs_video  # noqa: E402

SAMPLE_MD = """# 多平台发布清单：2026-12-27 科技观察哨（1930 场次）

## 一、推荐标题（适配各平台字数限制）

- **主标题（抖音 / 百家号 / B站 / YouTube 通用）**：
  问简单题别开深度思考！多烧20倍词元还绕弯
- **小红书短标题（严格 ≤ 20 字，核心冲突前置前 10~12 字）**：
  问简单题别开深度思考！多烧20倍词元

## 二、分平台直接复制标签（只留 2~3 个高相关精准词，不堆砌泛标签）

- **抖音（2~3 个精准话题，上传器兼容上限 ≤ 5）**：
  `#DeepSeek #深度思考 #AI技巧`
- **小红书（2~3 个精准话题，放在正文末尾）**：
  `#DeepSeek #深度思考 #AI技巧`

## 三、发布简介与完整口播文案

> 回答“2+3=?”这种极简问题时，长推理模型会多消耗词元。
>
> **参考来源**：
> - 示例来源 https://example.com
"""


class TestXiaohongshuVideoDraft(unittest.TestCase):
    def test_parse_video_md_for_xhs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = Path(tmpdir) / "video-1930.md"
            md_path.write_text(SAMPLE_MD, encoding="utf-8")
            meta = pub_xhs_video.parse_video_md_for_xhs(md_path)
            self.assertLessEqual(len(meta["title"]), 20)
            self.assertEqual(meta["title"], "问简单题别开深度思考！多烧20倍词元")
            self.assertEqual(meta["tags"][:3], ["DeepSeek", "深度思考", "AI技巧"])
            self.assertEqual(len(meta["tags"]), pub_xhs_video.MAX_TAGS)
            self.assertNotIn("参考来源", meta["desc"])
            self.assertNotIn("https://", meta["desc"])
            self.assertIn("2+3", meta["desc"])

    def test_dry_run_and_missing_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            md_path = root / "video-1930.md"
            video_path = root / "video-1930.mp4"
            md_path.write_text(SAMPLE_MD, encoding="utf-8")
            video_path.write_bytes(b"fake-mp4")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE / "publish_xiaohongshu_video.py"),
                    "--md",
                    str(md_path),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(proc.stdout)
            self.assertTrue(data["dry_run"])
            self.assertEqual(data["mode"], "draft_only")
            self.assertEqual(data["kind"], "video")
            self.assertEqual(data["title"], "问简单题别开深度思考！多烧20倍词元")

            missing = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE / "publish_xiaohongshu_video.py"),
                    "--md",
                    str(root / "missing.md"),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(missing.returncode, 0)

    def test_live_run_saves_draft_instead_of_publishing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            md_path = root / "video-1930.md"
            video_path = root / "video-1930.mp4"
            md_path.write_text(SAMPLE_MD, encoding="utf-8")
            video_path.write_bytes(b"fake-mp4")
            captured: dict[str, object] = {}

            def _fake_delegate(payload: dict, timeout: int | None) -> int:
                captured["payload"] = payload
                captured["timeout"] = timeout
                return 0

            with patch.object(pub_xhs_video.xhs, "check_account_cookie", return_value=(True, "valid")):
                with patch.object(pub_xhs_video, "_needs_patchright_delegation", return_value=True):
                    with patch.object(pub_xhs_video, "_delegate_to_sau_worker", side_effect=_fake_delegate):
                        with patch.object(
                            sys,
                            "argv",
                            [
                                "publish_xiaohongshu_video.py",
                                "--md",
                                str(md_path),
                                "--timeout",
                                "180",
                            ],
                        ):
                            rc = pub_xhs_video.main()

            self.assertEqual(rc, 0)
            payload = captured["payload"]
            self.assertIsInstance(payload, dict)
            assert isinstance(payload, dict)
            self.assertEqual(payload["action"], "save_draft")
            self.assertEqual(payload["video"], str(video_path.resolve()))
            self.assertNotIn("upload-video", json.dumps(payload))
            self.assertEqual(captured["timeout"], 180)


if __name__ == "__main__":
    unittest.main()
