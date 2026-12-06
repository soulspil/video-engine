from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
ROOT = ENGINE.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT))

from upload_bilibili_article import (  # noqa: E402
    DEFAULT_CATEGORY,
    data_uri_for_image,
    dropped_tags,
    figure_html,
    load_cookie_map,
    parse_article_for_column,
    resolve_article_slot,
    substitute_image_markers,
)

FIXTURE_MD = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "article"
    / "2026-11-20"
    / "article-1200.md"
)
FIXTURE_IMG = FIXTURE_MD.parent / "images" / "1200-01.png"


class TestCookieAndDefaults(unittest.TestCase):
    def test_default_category_is_digital(self):
        self.assertEqual(DEFAULT_CATEGORY, 26)

    def test_load_cookie_map_from_sau_shape(self):
        path = Path(tempfile.mkdtemp()) / "c.json"
        path.write_text(
            json.dumps(
                {
                    "cookie_info": {
                        "cookies": [
                            {"name": "SESSDATA", "value": "s%2F"},
                            {"name": "bili_jct", "value": "jct"},
                            {"name": "DedeUserID", "value": "123"},
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )
        m = load_cookie_map(path)
        self.assertEqual(m["SESSDATA"], "s%2F")
        self.assertEqual(m["bili_jct"], "jct")


class TestDataUriAndFigure(unittest.TestCase):
    def test_data_uri_prefix(self):
        uri = data_uri_for_image(FIXTURE_IMG)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        self.assertGreater(len(uri), len("data:image/png;base64,"))

    def test_figure_html_whitelist(self):
        frag = figure_html("https://i0.hdslb.com/x.png", "图注")
        self.assertIn("<figure", frag)
        self.assertIn("<img src=", frag)
        self.assertIn("<figcaption", frag)
        self.assertIn("图注", frag)
        self.assertEqual(dropped_tags(frag), [])


class TestParseArticle(unittest.TestCase):
    def test_parse_title_headings_images_hashtags(self):
        parsed = parse_article_for_column(FIXTURE_MD)
        self.assertEqual(parsed["title"], "测试标题：动态解析")
        self.assertEqual(len(parsed["image_paths"]), 2)
        self.assertTrue(parsed["image_paths"][0].name.endswith("1200-01.png"))
        html_body = parsed["content_html"]
        self.assertIn("<strong>小节</strong>", html_body)
        self.assertIn("应被忽略的图注", html_body)
        self.assertIn("<!--BILI_IMG:", html_body)
        self.assertIn("#测试话题", html_body)
        self.assertIn("#科技观察哨", html_body)
        self.assertNotIn("![", html_body)
        self.assertEqual(parsed["missing_images"], [])
        self.assertEqual(parsed["dropped_tags"], [])

    def test_substitute_markers(self):
        parsed = parse_article_for_column(FIXTURE_MD)
        mapping = {
            p: f"https://example.com/{p.name}" for p in parsed["image_paths"]
        }
        out = substitute_image_markers(parsed["content_html"], mapping)
        self.assertNotIn("<!--BILI_IMG:", out)
        self.assertIn("https://example.com/1200-01.png", out)
        self.assertIn("<figure", out)
        self.assertEqual(dropped_tags(out), [])


class TestResolveSlot(unittest.TestCase):
    def test_md_skips_slot(self):
        md, slot_key = resolve_article_slot(md=FIXTURE_MD, now=None)
        self.assertEqual(md, FIXTURE_MD.resolve())
        self.assertIsNone(slot_key)


if __name__ == "__main__":
    unittest.main()
