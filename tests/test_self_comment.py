from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import self_comment  # noqa: E402


class _FakeLocator:
    def __init__(self, page, selector: str):
        self.page = page
        self.selector = selector

    @property
    def first(self):
        return self

    def scroll_into_view_if_needed(self, timeout=5000):
        return None

    def click(self, timeout=5000):
        self.page.clicks.append(self.selector)

    def wait_for(self, state="visible", timeout=10000):
        return None

    def get_attribute(self, name: str):
        return self.page.attrs.get((self.selector, name))

    def evaluate(self, script: str):
        return None


class _FakeKeyboard:
    def __init__(self, page):
        self.page = page

    def insert_text(self, text: str):
        self.page.typed.append(text)

    def type(self, text: str, delay=0):
        self.page.typed.append(text)

    def press(self, key: str):
        return None


class _FakeMouse:
    def wheel(self, dx: int, dy: int):
        return None


class _FakePage:
    def __init__(self, eval_seq, url="https://www.youtube.com/post/abc", attrs=None):
        self.eval_seq = list(eval_seq)
        self.url = url
        self.attrs = attrs or {}
        self.clicks = []
        self.typed = []
        self.gotos = []
        self.keyboard = _FakeKeyboard(self)
        self.mouse = _FakeMouse()

    def goto(self, url: str, wait_until="domcontentloaded", timeout=45000):
        self.gotos.append(url)
        self.url = url

    def wait_for_timeout(self, ms: int):
        return None

    def locator(self, selector: str):
        return _FakeLocator(self, selector)

    def evaluate(self, script: str, arg=None):
        if not self.eval_seq:
            raise AssertionError(f"Unexpected evaluate call: {script[:80]}")
        val = self.eval_seq.pop(0)
        return val(arg) if callable(val) else val


class TestSelfCommentExtractionAndGeneration(unittest.TestCase):
    def test_override_wins_over_html_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "article-1115.md"
            md.write_text("# 标题\n\n<!-- SELF_COMMENT: 文内注释评论 -->\n\n正文\n", encoding="utf-8")
            text, source = self_comment.extract_or_generate_self_comment(md, override="手动指定评论")
            self.assertEqual(source, "override")
            self.assertEqual(text, "手动指定评论")

    def test_extracts_html_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "article-1115.md"
            md.write_text(
                "# 标题\n\n<!-- SELF_COMMENT: 补充一个小细节：整理收藏夹时先用小样本试最稳。 -->\n\n正文\n",
                encoding="utf-8",
            )
            text, source = self_comment.extract_or_generate_self_comment(md)
            self.assertEqual(source, "html_comment")
            self.assertEqual(text, "补充一个小细节：整理收藏夹时先用小样本试最稳。")

    def test_sanitize_removes_urls_markdown_and_caps_length(self):
        raw = "看看这个 **重点** https://example.com/a b.com `code` " + "很长" * 90
        cleaned = self_comment.sanitize_comment(raw, max_chars=80)
        self.assertNotIn("http", cleaned)
        self.assertNotIn("b.com", cleaned)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("`", cleaned)
        self.assertLessEqual(len(cleaned), 80)

    def test_auto_generate_prompt_article(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "article-1115.md"
            md.write_text(
                "# 收藏夹吃灰？用AI 3步做成速读卡片\n\n"
                "## 一、先拆清步骤\n\n"
                "> 帮我整理【主题】里的【材料】，输出 3 条行动建议。\n\n"
                "#AI实用派 #效率工具\n",
                encoding="utf-8",
            )
            text, source = self_comment.extract_or_generate_self_comment(md)
            self.assertEqual(source, "auto_generated")
            self.assertIn("【】", text)
            self.assertIsNone(self_comment.BANNED_CTA_RE.search(text))
            self.assertLessEqual(len(text), self_comment.MAX_COMMENT_CHARS)


class TestYouTubeSelfComment(unittest.TestCase):
    def test_posts_comment_and_confirms(self):
        page = _FakePage(
            eval_seq=[
                {"hasSimplebox": True, "hasAvatar": True, "signInBtn": False, "threadCount": 0, "already": False},
                {"count": 1, "found": True, "edEmpty": True},
            ]
        )
        res = self_comment.post_youtube_self_comment(page, "https://www.youtube.com/post/abc", "补个实操小贴士：先拿小样本试。")
        self.assertEqual(res["status"], "COMMENTED")
        self.assertTrue(res["confirmed"])
        self.assertEqual(page.typed, ["补个实操小贴士：先拿小样本试。"])

    def test_skips_when_already_commented(self):
        page = _FakePage(
            eval_seq=[
                {"hasSimplebox": True, "hasAvatar": True, "signInBtn": False, "threadCount": 1, "already": True},
            ]
        )
        res = self_comment.post_youtube_self_comment(page, "https://www.youtube.com/post/abc", "补个实操小贴士：先拿小样本试。")
        self.assertEqual(res["status"], "ALREADY_COMMENTED")
        self.assertEqual(page.clicks, [])

    def test_times_out_cleanly(self):
        page = _FakePage(
            eval_seq=[
                {"hasSimplebox": False, "hasAvatar": True, "signInBtn": False, "threadCount": 0, "already": False},
            ]
        )
        res = self_comment.post_youtube_self_comment(
            page, "https://www.youtube.com/post/abc", "测试评论", max_wait_seconds=0, poll_interval=1
        )
        self.assertEqual(res["status"], "TIMEOUT")


class TestToutiaoSelfComment(unittest.TestCase):
    def test_polls_review_then_posts_comment(self):
        page = _FakePage(
            eval_seq=[
                # Poll 1: no captcha, still 审核中
                False,
                {"found": True, "statusText": "审核中", "cardText": "测试 审核中", "href": ""},
                # Poll 2: no captcha, 已发布
                False,
                {"found": True, "statusText": "已发布", "cardText": "测试 已发布", "href": "https://www.toutiao.com/item/123/"},
                # Article page: no captcha, comment box present
                False,
                {"hasInput": True, "already": False, "hasLoginBtn": False},
                # Post-submit confirm
                False,
                {"taEmpty": True, "found": True, "toastOk": False},
            ],
            attrs={("button.submit-btn", "class"): "submit-btn"},
        )
        with mock.patch("time.monotonic", side_effect=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0]):
            res = self_comment.post_toutiao_self_comment(
                page, "123", "补一句容易漏掉的细节：先用小样本试。", max_wait_seconds=300, poll_interval=1
            )
        self.assertEqual(res["status"], "COMMENTED")
        self.assertEqual(res["article_status"], "已发布")
        self.assertEqual(res["attempts"], 2)
        self.assertIn("https://www.toutiao.com/article/123/", page.gotos)
        self.assertEqual(page.typed, ["补一句容易漏掉的细节：先用小样本试。"])

    def test_stops_early_on_rejected_article(self):
        page = _FakePage(
            eval_seq=[
                False,
                {"found": True, "statusText": "未通过", "cardText": "测试 未通过", "href": ""},
            ]
        )
        res = self_comment.post_toutiao_self_comment(page, "123", "测试评论", max_wait_seconds=300, poll_interval=1)
        self.assertEqual(res["status"], "ARTICLE_REJECTED")

    def test_stops_on_captcha(self):
        page = _FakePage(
            eval_seq=[
                False,
                {"found": True, "statusText": "已发布", "cardText": "测试 已发布", "href": ""},
                True,  # captcha on article page
            ]
        )
        res = self_comment.post_toutiao_self_comment(page, "123", "测试评论", max_wait_seconds=300, poll_interval=1)
        self.assertEqual(res["status"], "CAPTCHA_REQUIRED")


class TestSelfCommentIntegration(unittest.TestCase):
    def test_extract_last_json_parses_multiline_youtube_output(self):
        import publish_article_all as paa

        sample = (
            "Saved YouTube post record: /tmp/youtube-post-article-1115.json\n"
            "{\n"
            '  "status": "SUCCESS",\n'
            '  "post_url": "https://www.youtube.com/post/Ugkx123",\n'
            '  "self_comment": {"status": "COMMENTED", "source": "html_comment"}\n'
            "}\n"
        )
        parsed = paa._extract_last_json(sample)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["post_url"], "https://www.youtube.com/post/Ugkx123")
        self.assertEqual(parsed["self_comment"]["status"], "COMMENTED")


if __name__ == "__main__":
    unittest.main()
