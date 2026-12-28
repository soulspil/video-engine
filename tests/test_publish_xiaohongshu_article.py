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

import publish_article_all  # noqa: E402
import publish_xiaohongshu_article as pub_xhs  # noqa: E402
import render_xhs_cards  # noqa: E402

MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR"
    b"\x00\x00\x03 \x00\x00\x01\xc2"
    b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"
)


class TestXiaohongshuPublisher(unittest.TestCase):
    def test_trim_title_fits_20_chars(self) -> None:
        long_title = "你的电脑可能已经连续加班30天了：每天点的关机其实是在假关机"
        trimmed = pub_xhs.trim_xhs_title(long_title)
        self.assertLessEqual(len(trimmed), pub_xhs.MAX_TITLE_CHARS)
        self.assertGreaterEqual(len(trimmed), 6)

        q_title = "晃一下就跳广告？关掉手机这1个权限就行，再也不怕走路误触跳转到购物软件"
        trimmed_q = pub_xhs.trim_xhs_title(q_title)
        self.assertEqual(trimmed_q, "晃一下就跳广告？")

    def test_parse_article_for_xhs_and_render_cards(self) -> None:
        sample = """# 报销单总对不上数？1 个表格公式加 3 步提示词搞定

## 拿餐饮小票实测一下

拿几张反光的餐饮小票试了一下，手机里的 AI 助手识别快，但偶尔会把小数点看串。

![对比图](images/1700-01-sample.png)
▲ 输入小票原图与输出字段对比

## 直接复制的校验公式与提示词

在表格校验列填入 `=IF(F2+G2=H2,"正常","异常")`，一秒就能标出算错的行。

> 请提取这张【单据类型】中的金额、税额和日期，缺项标“待核对”，不要自己猜。

你平时贴票最怕遇到哪种奇葩单据？

#AI实用派 #表格公式 #报销技巧 #办公提效
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            img_dir = root / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            (img_dir / "1700-01-sample.png").write_bytes(MINIMAL_PNG)
            md_path = root / "article-1700.md"
            md_path.write_text(sample, encoding="utf-8")

            meta = pub_xhs.parse_article_for_xhs(md_path)
            self.assertLessEqual(len(meta["title"]), 20)
            self.assertLessEqual(len(meta["note"]), pub_xhs.MAX_NOTE_CHARS)
            self.assertEqual(meta["tags"][:4], ["AI实用派", "表格公式", "报销技巧", "办公提效"])
            self.assertEqual(len(meta["tags"]), pub_xhs.MAX_TAGS)
            self.assertEqual(len(set(meta["tags"])), len(meta["tags"]))
            self.assertNotIn("![对比图]", meta["note"])
            self.assertNotIn("▲ 输入小票原图", meta["note"])

            rendered = render_xhs_cards.render_article_to_xhs_cards(md_path, theme="warm")
            self.assertGreaterEqual(rendered["card_count"], 2)
            self.assertEqual(rendered["dimensions"], "1242x1656")
            for p in rendered["cards"]:
                self.assertTrue(Path(p).is_file())

    def test_publish_article_all_includes_xiaohongshu(self) -> None:
        names = [name for name, _, _ in publish_article_all.PLATFORM_SPECS]
        self.assertEqual(names, ["toutiao", "youtube", "douyin", "baijiahao"])
        self.assertTrue((ENGINE / "publish_xiaohongshu_article.py").is_file())

    def test_dry_run_and_missing_cookie_returns_login_required(self) -> None:
        fixture = ENGINE / "tests" / "fixtures" / "article" / "2026-11-20" / "article-1200.md"
        with tempfile.TemporaryDirectory() as tmpdir:
            cards_dir = Path(tmpdir) / "cards"
            cards_dir.mkdir()
            (cards_dir / "01-cover.png").write_bytes(MINIMAL_PNG)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE / "publish_xiaohongshu_article.py"),
                    "--md",
                    str(fixture),
                    "--cards-dir",
                    str(cards_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(proc.stdout)
            self.assertTrue(data["dry_run"])
            self.assertEqual(data["mode"], "draft_only")
            self.assertEqual(data["platform"], "xiaohongshu")
            self.assertEqual(data["card_count"], 1)

            with patch.object(pub_xhs, "check_account_cookie", return_value=(False, "cookie missing")):
                with patch.object(
                    sys,
                    "argv",
                    [
                        "publish_xiaohongshu_article.py",
                        "--md",
                        str(fixture),
                        "--cards-dir",
                        str(cards_dir),
                    ],
                ):
                    rc = pub_xhs.main()
                    self.assertEqual(rc, 2)

    def test_delete_receipt_after_publish(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = Path(tmpdir) / "article-0930.md"
            md_path.write_text("# title\n", encoding="utf-8")
            receipt = pub_xhs.receipt_path_for(md_path)
            receipt.write_text("{}", encoding="utf-8")
            with patch.object(
                sys,
                "argv",
                ["publish_xiaohongshu_article.py", "--md", str(md_path), "--delete-receipt"],
            ):
                rc = pub_xhs.main()
            self.assertEqual(rc, 0)
            self.assertFalse(receipt.exists())

    def test_live_run_saves_draft_instead_of_publishing(self) -> None:
        fixture = ENGINE / "tests" / "fixtures" / "article" / "2026-11-20" / "article-1200.md"
        with tempfile.TemporaryDirectory() as tmpdir:
            cards_dir = Path(tmpdir) / "cards"
            cards_dir.mkdir()
            (cards_dir / "01-cover.png").write_bytes(MINIMAL_PNG)
            captured: dict[str, object] = {}

            def _fake_delegate(payload: dict, timeout: int | None) -> int:
                captured["payload"] = payload
                captured["timeout"] = timeout
                return 0

            with patch.object(pub_xhs, "check_account_cookie", return_value=(True, "valid")):
                with patch.object(pub_xhs, "_needs_patchright_delegation", return_value=True):
                    with patch.object(pub_xhs, "_delegate_to_sau_worker", side_effect=_fake_delegate):
                        with patch.object(
                            sys,
                            "argv",
                            [
                                "publish_xiaohongshu_article.py",
                                "--md",
                                str(fixture),
                                "--cards-dir",
                                str(cards_dir),
                                "--timeout",
                                "120",
                            ],
                        ):
                            rc = pub_xhs.main()

            self.assertEqual(rc, 0)
            payload = captured["payload"]
            self.assertIsInstance(payload, dict)
            assert isinstance(payload, dict)
            self.assertEqual(payload["action"], "save_draft")
            self.assertEqual(payload["card_count"], 1)
            self.assertNotIn("upload-note", json.dumps(payload))
            self.assertEqual(captured["timeout"], 120)
            self.assertIn("xiaohongshu-playwright", str(payload["profile_dir"]))


if __name__ == "__main__":
    unittest.main()
