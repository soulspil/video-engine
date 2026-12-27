from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from publish_article_all import _extract_last_json, _run_platform, convert_html_to_markdown  # noqa: E402

SAMPLE_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class TestConvertHtmlToMarkdown(unittest.TestCase):
    def test_converts_article_html_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img_path = root / "img_1.jpg"
            img_path.write_bytes(SAMPLE_PNG)
            html_path = root / "index.html"
            html_path.write_text(
                """<!DOCTYPE html>
<html><head><title>网页标题</title></head>
<body>
  <article>
    <header>
      <span class="tag">AI 前沿</span>
      <h1>主标题：测试转换</h1>
      <div class="meta">2026 年 12 月 1 日</div>
    </header>
    <p>第一段带 <strong>加粗</strong> 和 <em>斜体</em> 以及 <a href="https://example.com">链接文本</a>。</p>
    <h2>一、第一节</h2>
    <figure>
      <img src="img_1.jpg" alt="图片描述" />
      <figcaption>图注说明文字。</figcaption>
    </figure>
    <ul>
      <li><strong>要点一：</strong>内容说明</li>
      <li>要点二</li>
    </ul>
    <blockquote><p>引用总结。</p></blockquote>
  </article>
</body></html>""",
                encoding="utf-8",
            )
            out_md = root / "article.md"
            convert_html_to_markdown(html_path, out_md)
            md_text = out_md.read_text(encoding="utf-8")

            self.assertTrue(md_text.startswith("# 主标题：测试转换\n"))
            self.assertNotIn("2026 年 12 月 1 日", md_text)
            self.assertIn("**加粗**", md_text)
            self.assertIn("**斜体**", md_text)
            self.assertNotIn("https://example.com", md_text)
            self.assertIn("链接文本", md_text)
            self.assertIn("## 一、第一节", md_text)
            self.assertIn("![图片描述](img_1.jpg)\n▲ 图注说明文字。", md_text)
            self.assertIn("- **要点一：**内容说明", md_text)
            self.assertIn("> 引用总结。", md_text)
            self.assertTrue(md_text.rstrip().endswith("#AI前沿"))

    def test_extracts_data_uri_images(self):
        b64 = base64.b64encode(SAMPLE_PNG).decode("ascii")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            html_path = root / "post.html"
            html_path.write_text(
                f"""<html><body><article>
<h1>嵌入式图片测试</h1>
<figure><img src="data:image/png;base64,{b64}" alt="内嵌图" /><figcaption>内嵌说明</figcaption></figure>
</article></body></html>""",
                encoding="utf-8",
            )
            out_md = root / "post.md"
            created: list[Path] = []
            convert_html_to_markdown(
                html_path, out_md, tags=["测试", "AI"], created_files=created
            )
            md_text = out_md.read_text(encoding="utf-8")
            extracted = (root / "html_img_1.png").resolve()
            self.assertTrue(extracted.is_file())
            self.assertEqual(created, [extracted])
            self.assertIn("![内嵌图](html_img_1.png)\n▲ 内嵌说明", md_text)
            self.assertTrue(md_text.rstrip().endswith("#测试 #AI"))


class TestPublishArticleAllHtmlCli(unittest.TestCase):
    def test_missing_both_md_and_html_fails(self):
        proc = subprocess.run(
            [sys.executable, str(ENGINE / "publish_article_all.py")],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "ERROR")

    def test_html_dry_run_all_four_platforms_without_leaving_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx in range(1, 4):
                (root / f"img_{idx}.jpg").write_bytes(SAMPLE_PNG)
            html_path = root / "index.html"
            html_path.write_text(
                """<!DOCTYPE html><html><body><article>
<header><span class="tag">科技观察</span><h1>超长原始标题用于验证抖音标题覆盖参数是否生效超过三十个字</h1></header>
<p>这是第一段正文内容，用来测试摘要提取。</p>
<figure><img src="img_1.jpg" alt="图一" /><figcaption>图一说明</figcaption></figure>
<figure><img src="img_2.jpg" alt="图二" /><figcaption>图二说明</figcaption></figure>
<figure><img src="img_3.jpg" alt="图三" /><figcaption>图三说明</figcaption></figure>
</article></body></html>""",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE / "publish_article_all.py"),
                    "--html",
                    str(html_path),
                    "--douyin-title",
                    "短标题测试覆盖参数",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["status"], "SUCCESS")
            self.assertEqual(summary["source_html"], str(html_path.resolve()))
            for plat in ("toutiao", "youtube", "douyin", "baijiahao"):
                self.assertIn(summary["platforms"][plat]["status"], ("SUCCESS", "DRY_RUN"))
            self.assertFalse((root / "article.md").exists())
            self.assertEqual(list(root.glob(".dryrun_*")), [])


class TestRunPlatformReceiptCleanup(unittest.TestCase):
    def test_cleans_up_success_receipt_but_keeps_failed_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "article-1115.md"
            md_path.write_text("# 标题\n\n正文\n", encoding="utf-8")

            ok_script = root / "ok_pub.py"
            ok_script.write_text(
                "import json, pathlib, sys\n"
                "md = pathlib.Path(sys.argv[sys.argv.index('--md') + 1])\n"
                "snap = md.parent / f'douyin-{md.stem}.json'\n"
                "snap.write_text(json.dumps({'status': 'SUCCESS', 'url': 'https://example.com/ok'}), encoding='utf-8')\n",
                encoding="utf-8",
            )
            res_ok = _run_platform("douyin", ok_script, "douyin-{stem}.json", md_path, True, False, False, 30)
            self.assertEqual(res_ok["status"], "SUCCESS")
            self.assertEqual(res_ok["url"], "https://example.com/ok")
            self.assertNotIn("snapshot", res_ok)
            self.assertFalse((root / "douyin-article-1115.json").exists())

            fail_script = root / "fail_pub.py"
            fail_script.write_text(
                "import json, pathlib, sys\n"
                "md = pathlib.Path(sys.argv[sys.argv.index('--md') + 1])\n"
                "snap = md.parent / f'baijiahao-{md.stem}.json'\n"
                "snap.write_text(json.dumps({'status': 'FAILED'}), encoding='utf-8')\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            res_fail = _run_platform("baijiahao", fail_script, "baijiahao-{stem}.json", md_path, True, False, False, 30)
            self.assertEqual(res_fail["status"], "FAILED")
            self.assertEqual(res_fail["snapshot"], str(root / "baijiahao-article-1115.json"))
            self.assertTrue((root / "baijiahao-article-1115.json").is_file())

    def test_unified_article_receipt_feeds_post_self_comment(self):
        import post_self_comment
        from publish_article_all import write_unified_article_receipt

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "article-0930.md"
            md_path.write_text("# 测试标题\n\n正文\n", encoding="utf-8")
            summary = {
                "status": "SUCCESS",
                "platforms": {
                    "toutiao": {"status": "SUCCESS", "pgc_id": "7723421784044864034", "url": "https://mp.toutiao.com/articles"},
                    "youtube": {"status": "SUCCESS", "post_url": "https://www.youtube.com/post/UgkxTest123"},
                    "baijiahao": {"status": "SUCCESS", "url": "https://baijiahao.baidu.com/s?id=123456"},
                },
            }
            receipt_path = write_unified_article_receipt(md_path, summary)
            self.assertEqual(receipt_path, root / "article-0930.receipt.json")
            self.assertTrue(receipt_path.is_file())
            targets = post_self_comment._read_receipt_targets(md_path)
            self.assertEqual(targets["pgc_id"], "7723421784044864034")
            self.assertEqual(targets["post_url"], "https://www.youtube.com/post/UgkxTest123")
            self.assertEqual(targets["baijiahao_url"], "https://baijiahao.baidu.com/s?id=123456")


class TestDouyinShortTitleIsolation(unittest.TestCase):
    def test_douyin_auto_shortens_long_h1_at_publish_time(self):
        import publish_douyin_article as pda

        long_h1 = "用AI一键生成汇报PPT，临上台想改1个数字却全页锁死？这3个坑别踩"
        short = pda._fit_title_strict(long_h1, 30, auto_shorten=True)
        self.assertLessEqual(len(short), 30)
        self.assertGreaterEqual(len(short), 10)
        with self.assertRaises(ValueError):
            pda._fit_title_strict(long_h1, 30, auto_shorten=False)

    def test_script_lint_rejects_douyin_short_title_in_article(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "draft-1115.md"
            md_path.write_text(
                "# 用AI一键生成汇报PPT，临上台想改1个数字却全页锁死？这3个坑别踩\n\n"
                "> 抖音短标题：AI做的PPT全页锁死改不了字？这3个坑上台前必查\n\n"
                "正文测试段落。\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(ENGINE / "script_lint.py"), "--mode", "article", str(md_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("douyin_title_in_article", proc.stdout + proc.stderr)
            self.assertNotIn("title_too_long", proc.stdout + proc.stderr)


class TestAiDisclosureLine(unittest.TestCase):
    def test_ensure_ai_disclosure_inserts_before_hashtags_and_renders_small_html(self):
        import export_article_html as eah
        import publish_article_all as paa
        import publish_douyin_article as pda

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "article-1115.md"
            md_path.write_text(
                "# 测试主标题：如何避开这个坑\n\n"
                "## 一、核心做法\n\n"
                "这是正文结尾段落。\n\n"
                "#AI实用派 #办公提效 #避坑指南 #效率工具\n",
                encoding="utf-8",
            )
            changed = paa.ensure_ai_disclosure(md_path)
            self.assertTrue(changed)
            updated = md_path.read_text(encoding="utf-8")
            self.assertIn(paa.AI_DISCLOSURE_LINE, updated)
            self.assertTrue(updated.rstrip().endswith("#AI实用派 #办公提效 #避坑指南 #效率工具"))
            # Idempotent on second call
            self.assertFalse(paa.ensure_ai_disclosure(md_path))

            _, inner_html, _, _ = eah.markdown_to_rich_html(updated, root)
            self.assertIn('font-size:12px;color:#9ca3af', inner_html)
            self.assertIn("注：本文含 AI 生成内容，仅供参考。", inner_html)

            douyin_parsed = pda.parse_article_for_douyin(md_path)
            joined_segments = "".join(val for kind, val in douyin_parsed["segments"] if kind == "html")
            self.assertIn("<small>注：本文含 AI 生成内容，仅供参考。</small>", joined_segments)
            self.assertNotIn("注：本文含 AI 生成内容", douyin_parsed["summary"])


class TestSelfCommentDefaultDisabled(unittest.TestCase):
    def test_toutiao_and_youtube_dry_run_skip_self_comment_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "article-1500.md"
            md_path.write_text(
                "# 测试文章\n\n正文段落。\n\n<!-- SELF_COMMENT: 测试自评内容。 -->\n\n#科技科普\n",
                encoding="utf-8",
            )
            tt = subprocess.run(
                [sys.executable, str(ENGINE / "publish_toutiao.py"), "--md", str(md_path), "--direct-playwright", "--dry-run"],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            tt_data = _extract_last_json(tt.stdout)
            self.assertIsNotNone(tt_data)
            self.assertEqual(tt_data["self_comment"]["source"], "disabled")
            self.assertEqual(tt_data["self_comment"]["text"], "")

            yt = subprocess.run(
                [sys.executable, str(ENGINE / "publish_youtube_post.py"), "--md", str(md_path), "--dry-run"],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            yt_data = _extract_last_json(yt.stdout)
            self.assertIsNotNone(yt_data)
            self.assertEqual(yt_data["self_comment"]["source"], "disabled")
            self.assertEqual(yt_data["self_comment"]["text"], "")


if __name__ == "__main__":
    unittest.main()
