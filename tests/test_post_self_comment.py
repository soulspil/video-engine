from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import post_self_comment as psc  # noqa: E402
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
    def __init__(self, eval_seq, attrs=None):
        self.eval_seq = list(eval_seq)
        self.attrs = attrs or {}
        self.clicks = []
        self.typed = []
        self.gotos = []
        self.url = ""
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
        val = self.eval_seq.pop(0)
        return val(arg) if callable(val) else val


class TestPostSelfComment(unittest.TestCase):
    def test_extract_pgc_id_accepts_raw_and_urls(self):
        self.assertEqual(psc.extract_pgc_id("7722429218797945382"), "7722429218797945382")
        self.assertEqual(
            psc.extract_pgc_id("https://www.toutiao.com/article/7722429218797945382/"),
            "7722429218797945382",
        )
        self.assertEqual(
            psc.extract_pgc_id("https://www.toutiao.com/item/7722429218797945382/?log=1"),
            "7722429218797945382",
        )

    def test_resolve_platforms_infers_from_ids(self):
        self.assertEqual(psc.resolve_platforms("", pgc_id="123", post_url=""), ["toutiao"])
        self.assertEqual(psc.resolve_platforms("", pgc_id="", post_url="https://www.youtube.com/post/abc"), ["youtube"])
        self.assertEqual(
            psc.resolve_platforms("", pgc_id="123", post_url="https://www.youtube.com/post/abc"),
            ["toutiao", "youtube"],
        )
        self.assertEqual(psc.resolve_platforms("both", pgc_id="123", post_url="https://www.youtube.com/post/abc"), ["toutiao", "youtube"])

    def test_skip_review_check_goes_straight_to_article_page(self):
        page = _FakePage(
            eval_seq=[
                False,  # captcha check on article page
                {"hasInput": True, "already": False, "hasLoginBtn": False},
                False,  # captcha check after click
                {"taEmpty": True, "found": True, "toastOk": False},
            ],
            attrs={("button.submit-btn", "class"): "submit-btn"},
        )
        res = self_comment.post_toutiao_self_comment(
            page,
            "7722429218797945382",
            "补个小习惯：问完大事再补一句。",
            skip_review_check=True,
        )
        self.assertEqual(res["status"], "COMMENTED")
        self.assertEqual(page.gotos, ["https://www.toutiao.com/article/7722429218797945382/"])
        self.assertEqual(res["attempts"], 0)

    def test_cli_dry_run_reads_html_comment_and_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            md = tmp_dir / "article-1500.md"
            md.write_text(
                "# 测试文章\n\n<!-- SELF_COMMENT: 这是一条测试自评。 -->\n\n正文\n",
                encoding="utf-8",
            )
            (tmp_dir / "toutiao-synced-article-1500.json").write_text(
                json.dumps({"finalize": {"pgc_id": "7722429218797945382"}}),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(ENGINE / "post_self_comment.py"), "--md", str(md), "--dry-run"],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "DRY_RUN")
            self.assertEqual(data["platforms"], ["toutiao"])
            self.assertEqual(data["pgc_id"], "7722429218797945382")
            self.assertEqual(data["comment"], "这是一条测试自评。")
            self.assertEqual(data["source"], "html_comment")

    def test_resolve_platforms_supports_all_douyin_baijiahao(self):
        self.assertEqual(
            psc.resolve_platforms("all", pgc_id="", post_url=""),
            ["toutiao", "youtube", "douyin", "baijiahao"],
        )
        self.assertEqual(
            psc.resolve_platforms("douyin,baijiahao", pgc_id="", post_url=""),
            ["douyin", "baijiahao"],
        )
        self.assertEqual(
            psc.resolve_platforms("", pgc_id="", post_url="", baijiahao_url="https://baijiahao.baidu.com/s?id=123"),
            ["baijiahao"],
        )

    def test_baijiahao_self_comment_posts_and_confirms(self):
        page = _FakePage(
            eval_seq=[
                False,  # captcha
                {"hasInput": True, "already": False},
                False,  # captcha after click
                {"taEmpty": True, "found": True, "toastOk": False},
            ],
            attrs={("span.send", "class"): "send"},
        )
        res = self_comment.post_baijiahao_self_comment(
            page,
            "https://baijiahao.baidu.com/s?id=1885358734050381797",
            "补个小习惯：问完大事再补一句。",
        )
        self.assertEqual(res["status"], "COMMENTED")
        self.assertTrue(res["confirmed"])
        self.assertEqual(page.typed, ["补个小习惯：问完大事再补一句。"])

    def test_douyin_self_comment_posts_on_matching_work(self):
        page = _FakePage(
            eval_seq=[
                False,  # captcha
                "AI竟推翻了46%的原答案？。遇到拿不准的租房扣款",  # current selected work title
                {"hasInput": True, "already": False},
                False,  # captcha after click
                {"edEmpty": True, "found": True, "toastOk": False},
            ],
        )
        res = self_comment.post_douyin_self_comment(
            page,
            "补个小习惯：问完大事再补一句。",
            title="只问一句“你确定吗”，AI竟推翻了46%的原答案？",
        )
        self.assertEqual(res["status"], "COMMENTED")
        self.assertTrue(res["confirmed"])
        self.assertEqual(page.typed, ["补个小习惯：问完大事再补一句。"])


if __name__ == "__main__":
    unittest.main()
