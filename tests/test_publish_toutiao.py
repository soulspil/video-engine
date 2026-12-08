from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import publish_toutiao  # noqa: E402
import toutiao_finalize  # noqa: E402


class TestToutiaoHelpers(unittest.TestCase):
    def test_fit_toutiao_title(self):
        self.assertEqual(toutiao_finalize._fit_toutiao_title("短标题测试"), "短标题测试")
        over = "一二三四五六七八九十一二三四五六七八九十一二三四五六七八九，多出来的尾部文字"
        fitted = toutiao_finalize._fit_toutiao_title(over, limit=30)
        self.assertLessEqual(len(fitted), 30)
        self.assertFalse(fitted.endswith(("，", "。", "！", " ")))

    def test_is_auth_api_error(self):
        self.assertTrue(toutiao_finalize._is_auth_api_error({"http_status": 401, "err_no": 0}))
        self.assertTrue(toutiao_finalize._is_auth_api_error({"http_status": 200, "err_no": 10001}))
        self.assertTrue(toutiao_finalize._is_auth_api_error({"http_status": 200, "err_no": 999, "message": "未登录，请重新登录"}))
        self.assertFalse(toutiao_finalize._is_auth_api_error({"http_status": 200, "err_no": 7050, "message": "保存失败"}))
        self.assertFalse(toutiao_finalize._is_auth_api_error(None))

    def test_resolve_chrome_user_agent_excludes_headless(self):
        ua = toutiao_finalize._resolve_chrome_user_agent()
        self.assertIn("Chrome/", ua)
        self.assertNotIn("HeadlessChrome", ua)


class TestPublishToutiaoFallback(unittest.TestCase):
    def _make_md(self, root: Path) -> Path:
        img = root / "cover.png"
        img.write_bytes(b"fake")
        md = root / "article-1115.md"
        md.write_text("# 测试头条标题\n\n![封面](cover.png)\n\n正文内容。\n", encoding="utf-8")
        return md

    def test_fallback_to_direct_when_finalize_draft_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = self._make_md(Path(tmp))
            fake_proc = mock.Mock(returncode=0, stdout="✓ toutiao (草稿)\nhttps://mp.toutiao.com/profile_v4/graphic/publish?pgc_id=123\n", stderr="")
            with (
                mock.patch.object(toutiao_finalize, "_needs_patchright_delegation", return_value=False),
                mock.patch.object(publish_toutiao, "resolve_token", return_value="tok"),
                mock.patch.object(publish_toutiao, "ensure_wechatsync_bridge_daemon", return_value={"connected": True}),
                mock.patch("subprocess.run", return_value=fake_proc),
                mock.patch.object(toutiao_finalize, "finalize_draft", return_value={"status": "PUBLISH_FAILED", "message": "7050"}) as m_fin,
                mock.patch.object(toutiao_finalize, "publish_from_markdown", return_value={"status": "PUBLISHED", "url": "https://mp.toutiao.com/profile_v4/graphic/content"}) as m_dir,
                mock.patch.object(sys, "argv", ["publish_toutiao.py", "--md", str(md), "--headless"]),
            ):
                rc = publish_toutiao.main()
            self.assertEqual(rc, 0)
            m_fin.assert_called_once()
            m_dir.assert_called_once()

    def test_no_fallback_on_login_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = self._make_md(Path(tmp))
            fake_proc = mock.Mock(returncode=0, stdout="✓ toutiao (草稿)\nhttps://mp.toutiao.com/profile_v4/graphic/publish?pgc_id=123\n", stderr="")
            with (
                mock.patch.object(toutiao_finalize, "_needs_patchright_delegation", return_value=False),
                mock.patch.object(publish_toutiao, "resolve_token", return_value="tok"),
                mock.patch.object(publish_toutiao, "ensure_wechatsync_bridge_daemon", return_value={"connected": True}),
                mock.patch("subprocess.run", return_value=fake_proc),
                mock.patch.object(toutiao_finalize, "finalize_draft", return_value={"status": "LOGIN_REQUIRED", "message": "expired"}),
                mock.patch.object(toutiao_finalize, "publish_from_markdown") as m_dir,
                mock.patch.object(sys, "argv", ["publish_toutiao.py", "--md", str(md), "--headless"]),
            ):
                rc = publish_toutiao.main()
            self.assertEqual(rc, 2)
            m_dir.assert_not_called()
            snap = json.loads((md.parent / "toutiao-synced-article-1115.json").read_text(encoding="utf-8"))
            self.assertEqual(snap["finalize"]["status"], "LOGIN_REQUIRED")


if __name__ == "__main__":
    unittest.main()
