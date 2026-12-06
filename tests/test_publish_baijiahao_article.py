from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import publish_article_all  # noqa: E402
from publish_baijiahao_article import (  # noqa: E402
    MAX_TITLE_CHARS,
    parse_article_for_baijiahao,
    resolve_cover_plan,
)

FIXTURE_MD = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "article"
    / "2026-11-20"
    / "article-1200.md"
)


class TestParseBaijiahaoArticle(unittest.TestCase):
    def test_parse_fixture_strips_hashtags_by_default(self):
        parsed = parse_article_for_baijiahao(FIXTURE_MD)
        self.assertEqual(parsed["title"], "测试标题：动态解析")
        self.assertLessEqual(len(parsed["title"]), MAX_TITLE_CHARS)
        self.assertEqual(len(parsed["image_paths"]), 2)
        self.assertEqual(parsed["missing_images"], [])
        self.assertIn("#测试话题", [f"#{t}" for t in parsed["tags"]])
        html_joined = "".join(v for k, v in parsed["segments"] if k == "html")
        self.assertNotIn("#测试话题", html_joined)

    def test_parse_can_keep_hashtags(self):
        parsed = parse_article_for_baijiahao(FIXTURE_MD, keep_hashtags=True)
        html_joined = "".join(v for k, v in parsed["segments"] if k == "html")
        self.assertIn("#测试话题", html_joined)

    def test_title_trim_64_chars(self):
        long_title = "这是一个超过六十四字的测试标题用来验证百家号自动裁剪逻辑是否能够精准截断在安全字符数以内避免提交时触发平台字数超限校验"
        parsed = parse_article_for_baijiahao(FIXTURE_MD, title_override=long_title)
        self.assertLessEqual(len(parsed["title"]), MAX_TITLE_CHARS)
        self.assertGreaterEqual(len(parsed["title"]), 2)


class TestCoverPlanAndRegistry(unittest.TestCase):
    def test_cover_plan_auto_triple_and_single(self):
        mode, covers = resolve_cover_plan(["a.png", "b.png", "c.png", "d.png"], cover_mode="auto")
        self.assertEqual(mode, "triple")
        self.assertEqual(len(covers), 3)

        mode2, covers2 = resolve_cover_plan(["a.png", "b.png"], cover_mode="auto")
        self.assertEqual(mode2, "single")
        self.assertEqual(len(covers2), 1)

    def test_publish_article_all_includes_baijiahao(self):
        names = [name for name, _, _ in publish_article_all.PLATFORM_SPECS]
        self.assertIn("baijiahao", names)
        spec = dict((n, s) for n, s, _ in publish_article_all.PLATFORM_SPECS)
        self.assertTrue(spec["baijiahao"].is_file())

    def test_ai_declaration_enabled_by_default_in_dry_run(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(ENGINE / "publish_baijiahao_article.py"),
                "--md",
                str(FIXTURE_MD),
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        import json

        data = json.loads(proc.stdout)
        self.assertTrue(data["ai_declaration"])

        proc_off = subprocess.run(
            [
                sys.executable,
                str(ENGINE / "publish_baijiahao_article.py"),
                "--md",
                str(FIXTURE_MD),
                "--no-ai-declaration",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data_off = json.loads(proc_off.stdout)
        self.assertFalse(data_off["ai_declaration"])


if __name__ == "__main__":
    unittest.main()
