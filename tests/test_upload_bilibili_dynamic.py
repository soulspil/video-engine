from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ENGINE = Path(__file__).resolve().parents[1]
ROOT = ENGINE.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT))

from upload_bilibili_dynamic import (  # noqa: E402
    MAX_DYNAMIC_CHARS,
    assert_dynamic_text,
    load_cookie_map,
    parse_article_for_dynamic,
    resolve_article_slot,
)

FIXTURE_MD = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "article"
    / "2026-11-20"
    / "article-1200.md"
)


class TestDynamicGuards(unittest.TestCase):
    def test_max_chars_constant(self):
        self.assertEqual(MAX_DYNAMIC_CHARS, 1000)

    def test_assert_rejects_empty(self):
        with self.assertRaises(ValueError):
            assert_dynamic_text("   ")

    def test_assert_rejects_over_limit(self):
        with self.assertRaises(ValueError):
            assert_dynamic_text("字" * (MAX_DYNAMIC_CHARS + 1))

    def test_assert_accepts_1000(self):
        text = "字" * MAX_DYNAMIC_CHARS
        self.assertEqual(assert_dynamic_text(text), text)

    def test_load_cookie_map_from_sau_shape(self):
        path = Path(__import__("tempfile").mkdtemp()) / "c.json"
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
        self.assertEqual(m["DedeUserID"], "123")


class TestParseArticle(unittest.TestCase):
    def test_parse_title_images_hashtags(self):
        parsed = parse_article_for_dynamic(FIXTURE_MD, max_images=9)
        self.assertEqual(parsed["title"], "测试标题：动态解析")
        self.assertEqual(len(parsed["image_paths"]), 2)
        self.assertTrue(parsed["image_paths"][0].name.endswith("1200-01.png"))
        self.assertIn("#测试话题", parsed["source_text"])
        self.assertIn("#测试话题", parsed["hashtags"])
        self.assertNotIn("▲", parsed["source_text"])
        self.assertNotIn("![", parsed["source_text"])
        self.assertGreater(parsed["source_char_count"], 0)
        self.assertEqual(parsed["missing_images"], [])

    def test_max_images_cap(self):
        parsed = parse_article_for_dynamic(FIXTURE_MD, max_images=1)
        self.assertEqual(len(parsed["image_paths"]), 1)


class TestResolveSlot(unittest.TestCase):
    def test_resolve_explicit_md(self):
        md, key = resolve_article_slot(md=FIXTURE_MD, now=None)
        self.assertEqual(md, FIXTURE_MD.resolve())
        self.assertIsNone(key)

    def test_resolve_nearest_under_temp_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            day = root / "article" / "2026-11-20"
            day.mkdir(parents=True)
            target = day / "article-1200.md"
            target.write_text(FIXTURE_MD.read_text(encoding="utf-8"), encoding="utf-8")
            (day / "images").mkdir()
            for name in ("1200-01.png", "1200-02.png"):
                src = FIXTURE_MD.parent / "images" / name
                (day / "images" / name).write_bytes(src.read_bytes())
            now = datetime(2026, 11, 20, 12, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
            md, key = resolve_article_slot(md=None, now=now, media_root=root)
            self.assertEqual(md.name, "article-1200.md")
            self.assertEqual(key, "article:2026-11-20:1200")


if __name__ == "__main__":
    unittest.main()