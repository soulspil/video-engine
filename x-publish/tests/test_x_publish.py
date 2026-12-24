from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from x_publish.article import (
    assert_articles_allowed,
    assert_longform_allowed,
    parse_article,
)
from x_publish.config import (
    AppConfig,
    ImageHostConfig,
    VideoConfig,
    VideoHostConfig,
    XApiConfig,
    XLongFormConfig,
)
from x_publish.content_state import (
    build_content_state,
    cover_media_payload,
    detect_article_format,
    parse_article_document,
)
from x_publish.pipeline import resolve_article_source
from x_publish.dedup import decide_platforms
from x_publish.litterbox import (
    FakeUploader,
    LitterboxUploader,
    video_upload_timeout_seconds,
)
from x_publish.logstore import PlatformResult, PublishLog, load_log, save_log
from x_publish.pipeline import apply_results, prepare
from x_publish.slot import find_nearest_slot
from x_publish.video_meta import parse_video
from x_publish.x_articles import FakeXArticlesClient

FIX = ROOT / "tests" / "fixtures"


def _cfg(tmp: Path) -> AppConfig:
    return AppConfig(
        organization_id="org",
        x_channel_id="6af1c32e62b70b94b0cf3ba5",
        tiktok_channel_id="6af1c36c62b70b94b0cf3d62",
        media_root=FIX,
        log_dir=tmp / "logs",
        outbox_dir=tmp / "outbox",
        image_host=ImageHostConfig(),
        video_host=VideoHostConfig(),
        x_long_form=XLongFormConfig(),
        x_api=XApiConfig(bearer_token="test-token"),
        video=VideoConfig(),
    )


class SlotTests(unittest.TestCase):
    def test_upward_nearest(self):
        # 11:00 -> prefer 1030 over 0900
        now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
        slot = find_nearest_slot(FIX, "article", now=now)
        self.assertEqual(slot.hhmm, "1030")

    def test_before_1030_picks_0900(self):
        now = datetime.fromisoformat("2026-11-19T09:30:00+08:00")
        slot = find_nearest_slot(FIX, "article", now=now)
        self.assertEqual(slot.hhmm, "0900")


class ArticleTests(unittest.TestCase):
    def test_cover_first_keeps_all_fixture_images(self):
        md = FIX / "article/2026-11-19/article-1030.md"
        art = parse_article(md)
        self.assertEqual(art.image_paths[0].name, "cover.jpg")
        self.assertEqual(len(art.image_paths), 4)
        self.assertIn("测试图文标题", art.text)
        self.assertNotIn("![", art.text)
        self.assertIn("#测试 #数码科普 #实用技巧", art.text)

    def test_longform_reject(self):
        with self.assertRaises(RuntimeError):
            assert_longform_allowed("hi", "Free", ["Premium", "PremiumPlus"], 25000)

    def test_articles_reject_free_and_live_without_token(self):
        with self.assertRaises(RuntimeError):
            assert_articles_allowed(
                "Free", ["Premium", "PremiumPlus"], live=False, bearer_token=None
            )
        with self.assertRaises(RuntimeError):
            assert_articles_allowed(
                "PremiumPlus",
                ["Premium", "PremiumPlus"],
                live=True,
                bearer_token=None,
            )


class ContentStateTests(unittest.TestCase):
    def test_fixture_markdown_to_content_state(self):
        md = FIX / "article/2026-11-19/article-1030.md"
        doc = parse_article_document(md)
        self.assertEqual(doc.title, "测试图文标题：合盖发热")
        self.assertEqual(doc.image_paths[0].name, "cover.jpg")
        self.assertEqual(len(doc.image_paths), 4)
        self.assertTrue(any(b.get("caption") == "封面说明" for b in doc.raw_blocks if b["kind"] == "image"))

        cs = build_content_state(doc, placeholder=True)
        types = [b["type"] for b in cs["blocks"]]
        # X Articles only supports up to header-two; h3+ are clamped.
        self.assertIn("header-two", types)
        self.assertIn("atomic", types)
        self.assertEqual(len(cs["entities"]), 4)
        self.assertEqual(
            cs["entities"][0]["value"]["data"]["media_items"][0]["media_id"],
            "dry-run:cover.jpg",
        )
        cover = cover_media_payload(doc, placeholder=True)
        self.assertEqual(cover["media_id"], "dry-run:cover.jpg")

        # hashtag line present
        hash_blocks = [
            b for b in cs["blocks"] if b.get("data", {}).get("hashtags")
        ]
        self.assertTrue(hash_blocks)
        texts = {h["text"] for h in hash_blocks[0]["data"]["hashtags"]}
        self.assertIn("测试", texts)

    def test_html_comments_stripped_from_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "a.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            md = root / "article.md"
            md.write_text(
                "<!-- 抖音短标题：期末手抄错题太累？AI拍照3步去笔迹归类，旧卷直接打印二刷 -->\n\n"
                "# 标题\n\n"
                "正文一段。\n\n"
                "<!-- mid comment -->\n\n"
                "![图](a.png)\n"
                "▲ 图注\n",
                encoding="utf-8",
            )
            doc = parse_article_document(md)
            texts = [b.get("text", "") for b in doc.raw_blocks if b.get("kind") == "text"]
            joined = "\n".join(texts)
            self.assertNotIn("抖音短标题", joined)
            self.assertNotIn("<!--", joined)
            self.assertNotIn("-->", joined)
            self.assertIn("正文一段。", joined)

    def test_douyin_short_title_blockquote_stripped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "a.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            md = root / "article.md"
            md.write_text(
                "# 标题\n\n"
                "> 抖音短标题：AI做的PPT全页锁死改不了字？这3个坑上台前必查\n\n"
                "正文一段。\n\n"
                "![图](a.png)\n"
                "▲ 图注\n",
                encoding="utf-8",
            )
            doc = parse_article_document(md)
            texts = [b.get("text", "") for b in doc.raw_blocks if b.get("kind") == "text"]
            joined = "\n".join(texts)
            self.assertNotIn("抖音短标题", joined)
            self.assertIn("正文一段。", joined)
            art = parse_article(md)
            self.assertNotIn("抖音短标题", art.text)

            html = root / "article.html"
            html.write_text(
                "<!DOCTYPE html><html><body>"
                '<article id="article-content">'
                "<h1>标题</h1>"
                "<blockquote><p>抖音短标题：AI做的PPT全页锁死改不了字？这3个坑上台前必查</p></blockquote>"
                "<p>正文一段。</p>"
                '<p><img src="a.png" alt="图"/></p>'
                "</article></body></html>",
                encoding="utf-8",
            )
            html_doc = parse_article_document(html)
            html_texts = [
                b.get("text", "")
                for b in html_doc.raw_blocks
                if b.get("kind") == "text"
            ]
            html_joined = "\n".join(html_texts)
            self.assertNotIn("抖音短标题", html_joined)
            self.assertIn("正文一段。", html_joined)

    def test_bold_and_list_quote(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / "a.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            md = root / "article.md"
            md.write_text(
                "# 标题\n\n"
                "有**加粗**文字。\n\n"
                "> 引用一行\n\n"
                "- 列表甲\n"
                "- 列表乙\n\n"
                "![图](a.png)\n"
                "▲ 图注\n",
                encoding="utf-8",
            )
            doc = parse_article_document(md)
            cs = build_content_state(doc, placeholder=True)
            types = [b["type"] for b in cs["blocks"]]
            self.assertIn("blockquote", types)
            self.assertIn("unordered-list-item", types)
            bold_blocks = [
                b for b in cs["blocks"] if b.get("inline_style_ranges")
            ]
            self.assertTrue(bold_blocks)
            self.assertEqual(bold_blocks[0]["inline_style_ranges"][0]["style"], "bold")
            self.assertEqual(cs["entities"][0]["value"]["data"]["caption"], "图注")

    def test_html_document_with_data_uri_and_caption(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1x1 PNG
            png = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
                b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
                b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
                b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            import base64

            b64 = base64.b64encode(png).decode("ascii")
            html = root / "article-1200.html"
            html.write_text(
                "<!DOCTYPE html><html><body>"
                '<article id="article-content">'
                "<h1>HTML 标题</h1>"
                "<p>开场有<strong>加粗</strong>。</p>"
                f'<p><img src="data:image/png;base64,{b64}" alt="图"/></p>'
                "<p>▲ 图注来了</p>"
                "<h2>第二节</h2>"
                "<blockquote>引用句</blockquote>"
                "</article></body></html>",
                encoding="utf-8",
            )
            self.assertEqual(detect_article_format(html), "html")
            doc = parse_article_document(html)
            self.assertEqual(doc.title, "HTML 标题")
            self.assertEqual(len(doc.image_paths), 1)
            self.assertTrue(doc.image_paths[0].is_file())
            img_blocks = [b for b in doc.raw_blocks if b["kind"] == "image"]
            self.assertEqual(img_blocks[0]["caption"], "图注来了")
            cs = build_content_state(doc, placeholder=True)
            types = [b["type"] for b in cs["blocks"]]
            self.assertIn("header-two", types)
            self.assertIn("blockquote", types)
            self.assertIn("atomic", types)
            bold = [b for b in cs["blocks"] if b.get("inline_style_ranges")]
            self.assertTrue(bold)
            self.assertTrue(resolve_article_source(root).samefile(html))

    def test_html_keeps_up_to_article_max_images(self):
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
            b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            figures = []
            for i in range(1, 9):
                name = f"img_{i}.png"
                (root / name).write_bytes(png)
                figures.append(
                    f'<h2>第{i}节</h2>'
                    f'<p><img src="{name}" alt="图{i}" /></p>'
                    f"<p>▲ 图注{i}</p>"
                )
            html = root / "eight.html"
            html.write_text(
                "<!DOCTYPE html><html><body>"
                '<article id="article-content">'
                "<h1>八张图</h1>"
                + "".join(figures)
                + "</article></body></html>",
                encoding="utf-8",
            )
            doc = parse_article_document(html)
            self.assertEqual(len(doc.image_paths), 8)
            self.assertEqual(len(doc.body_images), 8)
            cs = build_content_state(doc, placeholder=True)
            self.assertEqual(len(cs["entities"]), 8)

    def test_html_trailing_tag_spans_kept(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            html = root / "article.html"
            html.write_text(
                "<!DOCTYPE html><html><body>"
                "<article>"
                '<header><span class="tag">AI 操控实测</span>'
                "<h1>标签要带上</h1></header>"
                "<p>正文一段。</p>"
                '<div class="tags" aria-label="文章标签">'
                '<span class="tag">#ChatGPT Skydive</span>'
                '<span class="tag">#OpenAI</span>'
                '<span class="tag">#效率工具</span>'
                "</div>"
                "</article></body></html>",
                encoding="utf-8",
            )
            doc = parse_article_document(html)
            texts = [b.get("text", "") for b in doc.raw_blocks if b.get("kind") == "text"]
            joined = "\n".join(texts)
            self.assertIn("正文一段。", joined)
            self.assertNotIn("AI 操控实测", joined)
            self.assertEqual(texts[-1], "#ChatGPT Skydive #OpenAI #效率工具")
            self.assertTrue(doc.raw_blocks[-1].get("hashtags"))
            cs = build_content_state(doc, placeholder=True)
            hash_blocks = [
                b for b in cs["blocks"] if b.get("data", {}).get("hashtags")
            ]
            self.assertTrue(hash_blocks)
            texts_h = {h["text"] for h in hash_blocks[-1]["data"]["hashtags"]}
            self.assertIn("OpenAI", texts_h)
            self.assertIn("效率工具", texts_h)

    def test_html_prompt_table_and_figcaption_kept(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            png = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
                b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
                b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
                b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            (root / "fig.png").write_bytes(png)
            html = root / "article.html"
            html.write_text(
                "<!DOCTYPE html><html><body><article>"
                "<h1>提示词要带上</h1>"
                "<p>先看场景。</p>"
                "<figure>"
                '<img src="fig.png" alt="示意图">'
                "<figcaption>这是图注。</figcaption>"
                "</figure>"
                '<div class="prompt-label">可直接复制的 Prompt：</div>'
                "<pre><code>请在当前打开的页面里找出问题留言。</code></pre>"
                "<table><thead><tr><th>方案</th><th>月费</th></tr></thead>"
                "<tbody><tr><td>Plus</td><td>$20 / 月</td></tr></tbody></table>"
                "</article></body></html>",
                encoding="utf-8",
            )
            doc = parse_article_document(html)
            texts = [b.get("text", "") for b in doc.raw_blocks if b.get("kind") == "text"]
            markdowns = [
                b.get("markdown", "")
                for b in doc.raw_blocks
                if b.get("kind") == "markdown"
            ]
            joined_md = "\n".join(markdowns)
            self.assertIn("可直接复制的 Prompt：", texts)
            self.assertIn("请在当前打开的页面里找出问题留言。", joined_md)
            self.assertIn("$20 / 月", joined_md)
            img_blocks = [b for b in doc.raw_blocks if b.get("kind") == "image"]
            self.assertEqual(img_blocks[0]["caption"], "这是图注。")
            cs = build_content_state(doc, placeholder=True)
            md_entities = [
                e for e in cs["entities"] if e["value"]["type"] == "markdown"
            ]
            self.assertEqual(len(md_entities), 2)
            self.assertTrue(
                any("```" in e["value"]["data"]["markdown"] for e in md_entities)
            )
            self.assertTrue(
                any("| 方案 | 月费 |" in e["value"]["data"]["markdown"] for e in md_entities)
            )
            captions = [
                e["value"]["data"].get("caption")
                for e in cs["entities"]
                if e["value"]["type"] == "image"
            ]
            self.assertEqual(captions, ["这是图注。"])

    def test_markdown_fence_and_table_become_markdown_entities(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            md = root / "article.md"
            md.write_text(
                "# 标题\n\n"
                "正文一段。\n\n"
                "```text\n"
                "请复制这段提示词。\n"
                "```\n\n"
                "| 方案 | 月费 |\n"
                "| --- | --- |\n"
                "| Plus | $20 / 月 |\n",
                encoding="utf-8",
            )
            doc = parse_article_document(md)
            markdowns = [
                b.get("markdown", "")
                for b in doc.raw_blocks
                if b.get("kind") == "markdown"
            ]
            self.assertEqual(len(markdowns), 2)
            self.assertIn("请复制这段提示词。", markdowns[0])
            self.assertIn("| Plus | $20 / 月 |", markdowns[1])
            cs = build_content_state(doc, placeholder=True)
            md_entities = [
                e for e in cs["entities"] if e["value"]["type"] == "markdown"
            ]
            self.assertEqual(len(md_entities), 2)

    def test_resolve_prefers_md_over_html(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            md = root / "article-0900.md"
            html = root / "article-0900.html"
            md.write_text("# md\n", encoding="utf-8")
            html.write_text("<html><body><h1>h</h1></body></html>", encoding="utf-8")
            self.assertTrue(resolve_article_source(root).samefile(md))
            self.assertTrue(resolve_article_source(html).samefile(html))


class VideoHostTests(unittest.TestCase):
    def test_dry_run_video_uses_uguu_url(self):
        up = LitterboxUploader(ImageHostConfig(), dry_run=True, video_host=VideoHostConfig())
        path = FIX / "video/2026-11-19/video-0945.mp4"
        url = up.upload(path)
        self.assertTrue(url.startswith("https://h.uguu.se/dry-run-"))
        self.assertNotIn("imgdb", url)

    def test_config_loads_video_host(self):
        cfg = AppConfig.from_dict(
            {
                "organizationId": "o",
                "xChannelId": "6af1c32e62b70b94b0cf3ba5",
                "tiktokChannelId": "6af1c36c62b70b94b0cf3d62",
                "mediaRoot": str(FIX),
                "logDir": "/tmp/logs",
                "outboxDir": "/tmp/outbox",
                "videoHost": {
                    "provider": "uguu",
                    "fallbackProvider": "pomf",
                },
            }
        )
        self.assertEqual(cfg.video_host.provider, "uguu")
        self.assertEqual(cfg.video_host.fallback_provider, "pomf")

    def test_upload_timeout_scales_and_primary_is_tighter(self):
        ten_mb = 10 * 1024 * 1024
        primary = video_upload_timeout_seconds(ten_mb, primary=True)
        fallback = video_upload_timeout_seconds(ten_mb, primary=False)
        self.assertEqual(primary, 201)  # max(90, 10*20+1)
        self.assertEqual(fallback, 401)  # max(180, 10*40+1)
        self.assertLess(primary, fallback)
        self.assertEqual(video_upload_timeout_seconds(1024, primary=True), 90)

    def test_video_upload_uses_curl_http11(self):
        up = LitterboxUploader(
            ImageHostConfig(), dry_run=False, video_host=VideoHostConfig()
        )
        path = FIX / "video/2026-11-19/video-0945.mp4"
        calls: list[list[str]] = []

        def fake_run(cmd, capture_output, text, check):
            calls.append(list(cmd))

            class Result:
                returncode = 0
                stdout = json.dumps(
                    {
                        "success": True,
                        "files": [{"url": "https://h.uguu.se/fake.mp4"}],
                    }
                )
                stderr = ""

            return Result()

        import x_publish.litterbox as lb

        original_which = lb.shutil.which
        original_run = lb.subprocess.run
        original_verify = LitterboxUploader.verify_url
        try:
            lb.shutil.which = lambda name: "/usr/bin/curl" if name == "curl" else None
            lb.subprocess.run = fake_run
            LitterboxUploader.verify_url = lambda self, url, expected_size=None: None
            url = up.upload(path)
        finally:
            lb.shutil.which = original_which
            lb.subprocess.run = original_run
            LitterboxUploader.verify_url = original_verify

        self.assertEqual(url, "https://h.uguu.se/fake.mp4")
        self.assertEqual(len(calls), 1)
        self.assertIn("--http1.1", calls[0])
        self.assertIn("-m", calls[0])
        self.assertEqual(calls[0][0], "curl")

    def test_video_failover_to_pomf_when_primary_fails(self):
        up = LitterboxUploader(
            ImageHostConfig(), dry_run=False, video_host=VideoHostConfig()
        )
        path = FIX / "video/2026-11-19/video-0945.mp4"
        hosts: list[str] = []

        def fake_run(cmd, capture_output, text, check):
            hosts.append(cmd[-1])

            class Result:
                pass

            result = Result()
            if "uguu.se" in cmd[-1]:
                result.returncode = 28
                result.stdout = ""
                result.stderr = "curl: (28) timeout"
            else:
                result.returncode = 0
                result.stdout = json.dumps(
                    {
                        "success": True,
                        "files": [{"url": "https://pomf2.lain.la/f/ok.mp4"}],
                    }
                )
                result.stderr = ""
            return result

        import x_publish.litterbox as lb

        original_which = lb.shutil.which
        original_run = lb.subprocess.run
        original_verify = LitterboxUploader.verify_url
        try:
            lb.shutil.which = lambda name: "/usr/bin/curl" if name == "curl" else None
            lb.subprocess.run = fake_run
            LitterboxUploader.verify_url = lambda self, url, expected_size=None: None
            url = up.upload(path)
        finally:
            lb.shutil.which = original_which
            lb.subprocess.run = original_run
            LitterboxUploader.verify_url = original_verify

        self.assertEqual(url, "https://pomf2.lain.la/f/ok.mp4")
        self.assertEqual(len(hosts), 2)
        self.assertIn("uguu.se", hosts[0])
        self.assertIn("pomf", hosts[1])


class VideoCopyTests(unittest.TestCase):
    def test_caption_title_then_intro_and_tags(self):
        md = FIX / "video/2026-11-19/video-0945.md"
        video = FIX / "video/2026-11-19/video-0945.mp4"
        payload = parse_video(md, video, VideoConfig(), duration=58.0)
        self.assertIn("护电池", payload.title)
        self.assertTrue(payload.caption.startswith(payload.title + "\n\n"))
        self.assertIn("优化电池充电", payload.caption)
        self.assertNotIn("参考来源", payload.caption)
        self.assertNotIn("评论区", payload.caption)
        self.assertTrue(any(t.startswith("#") for t in payload.tags))
        self.assertTrue(payload.caption.rstrip().endswith(payload.tags[-1]))

    def test_compact_jianjie_heading_caption(self):
        """Handoff may use ## 简介 / ## 标签 instead of legacy checklist."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            md = tmp / "video-1900.md"
            md.write_text(
                """# AI全自动发稿躺赚？发几篇就零流量，这2道查重墙早盯上你了

## 简介
用AI全自动批量写稿发帖，为什么刚发几篇就直接零流量？本期拆解双层标识新规。

## 标签
#AI实用派 #AI写作 #自媒体防限流 #AI标识新规 #内容创作

## 参考来源
- example
""",
                encoding="utf-8",
            )
            video = tmp / "video-1900.mp4"
            video.write_bytes(b"\x00\x00")
            payload = parse_video(md, video, VideoConfig(), duration=50.0)
            self.assertTrue(payload.title.startswith("AI全自动发稿躺赚"))
            self.assertIn("双层标识新规", payload.caption)
            self.assertNotIn("参考来源", payload.caption)
            self.assertEqual(
                payload.tags,
                ["#AI实用派", "#AI写作", "#自媒体防限流"],
            )
            self.assertTrue(payload.caption.rstrip().endswith(payload.tags[-1]))

    def test_compact_shipinjianjie_heading_caption(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            md = tmp / "video-1900.md"
            md.write_text(
                """# 别再对AI客气了

## 视频简介
跟AI说话越客气，它干活反而越敷衍？

## 标签

`#AI技巧` `#提示词工程` `#效率工具`

## 参考来源
- paper
""",
                encoding="utf-8",
            )
            video = tmp / "video-1900.mp4"
            video.write_bytes(b"\x00\x00")
            payload = parse_video(md, video, VideoConfig(), duration=50.0)
            self.assertIn("越客气", payload.caption)
            self.assertEqual(
                payload.tags,
                ["#AI技巧", "#提示词工程", "#效率工具"],
            )

    def test_duration_limit(self):
        md = FIX / "video/2026-11-19/video-0945.md"
        video = FIX / "video/2026-11-19/video-0945.mp4"
        with self.assertRaises(RuntimeError):
            parse_video(md, video, VideoConfig(), duration=61.0)


class DedupTests(unittest.TestCase):
    def test_date_hhmm_blocks_resubmit(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _cfg(tmp)
            now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
            slot = find_nearest_slot(FIX, "article", now=now)
            log = PublishLog(
                kind="article",
                date="2026-11-19",
                hhmm="1030",
                version="1.0.0",
                content_sha256="x",
                platforms={
                    "x": PlatformResult(
                        platform="x", status="SUCCESS", post_id="p1", work_url="https://x.com/1"
                    )
                },
            )
            save_log(cfg.log_dir, log)
            decisions = decide_platforms(cfg.log_dir, slot, ["x"], log)
            self.assertTrue(decisions[0].skip)
            self.assertIn("1030", decisions[0].reason)


class PipelineTests(unittest.TestCase):
    def test_article_dry_run_and_dedup(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _cfg(tmp)
            now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
            r1 = prepare(
                cfg,
                "article",
                live=False,
                now=now,
                subscription_type="PremiumPlus",
            )
            self.assertFalse(r1.skipped_all)
            self.assertEqual(r1.posts, [])
            self.assertIsNone(r1.article_publish)
            self.assertTrue(r1.outbox_path.is_file())
            out = json.loads(r1.outbox_path.read_text(encoding="utf-8"))
            self.assertEqual(out["kind"], "xArticle")
            self.assertTrue(out["dryRun"])
            self.assertEqual(len(out["contentState"]["entities"]), 4)
            self.assertEqual(len(out["imagePaths"]), 4)

            apply_results(
                cfg,
                "article",
                "2026-11-19",
                "1030",
                [
                    {
                        "platform": "x",
                        "status": "SUCCESS",
                        "postId": "abc",
                        "workUrl": "https://x.com/i/status/1",
                    }
                ],
            )
            r2 = prepare(
                cfg,
                "article",
                live=False,
                now=now,
                subscription_type="PremiumPlus",
            )
            self.assertTrue(r2.skipped_all)
            self.assertEqual(r2.posts, [])

    def test_article_live_with_fake_x_client(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _cfg(tmp)
            now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
            client = FakeXArticlesClient()
            r = prepare(
                cfg,
                "article",
                live=True,
                now=now,
                subscription_type="PremiumPlus",
                x_client=client,
            )
            self.assertFalse(r.dry_run)
            self.assertIsNotNone(r.article_publish)
            assert r.article_publish is not None
            self.assertTrue(r.article_publish.work_url.startswith("https://x.com/i/status/"))
            self.assertEqual(len(client.uploads), 4)
            self.assertEqual(len(client.drafts), 1)
            self.assertEqual(len(client.published), 1)
            log = load_log(r.log_path)
            assert log is not None
            self.assertEqual(log.platforms["x"].status, "SUCCESS")
            self.assertEqual(log.platforms["x"].work_url, r.article_publish.work_url)
            self.assertFalse(r.handoff_path.exists())

    def test_article_live_requires_token(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(Path(td))
            cfg.x_api.bearer_token = ""
            now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
            import os

            old = os.environ.pop("X_BEARER_TOKEN", None)
            try:
                with self.assertRaises(RuntimeError):
                    prepare(
                        cfg,
                        "article",
                        live=True,
                        now=now,
                        subscription_type="PremiumPlus",
                    )
            finally:
                if old is not None:
                    os.environ["X_BEARER_TOKEN"] = old

    def test_video_dry_run_is_x_only(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = _cfg(tmp)
            now = datetime.fromisoformat("2026-11-19T10:00:00+08:00")
            r1 = prepare(
                cfg,
                "video",
                live=False,
                now=now,
                uploader=FakeUploader(),
                video_duration=58.0,
            )
            self.assertEqual(r1.posts, [])
            self.assertIsNotNone(r1.video_publish)
            assert r1.video_publish is not None
            self.assertEqual(r1.video_publish.status, "DRY_RUN")
            outbox = json.loads(r1.outbox_path.read_text(encoding="utf-8"))
            self.assertEqual(outbox["bufferCreatePosts"], [])
            self.assertEqual(outbox["xPublish"]["status"], "DRY_RUN")
            apply_results(
                cfg,
                "video",
                "2026-11-19",
                "0945",
                [
                    {
                        "platform": "x",
                        "status": "SUCCESS",
                        "postId": "x1",
                        "workUrl": "https://x.com/1",
                    }
                ],
            )
            r2 = prepare(
                cfg,
                "video",
                live=False,
                now=now,
                uploader=FakeUploader(),
                video_duration=58.0,
            )
            self.assertTrue(r2.skipped_all)
            self.assertEqual(r2.posts, [])
            skips = {d.platform: d.skip for d in r2.decisions}
            self.assertTrue(skips["x"])

    def test_video_live_posts_x_directly(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(Path(td))
            now = datetime.fromisoformat("2026-11-19T10:00:00+08:00")
            client = FakeXArticlesClient()
            uploader = FakeUploader()
            result = prepare(
                cfg,
                "video",
                live=True,
                now=now,
                uploader=uploader,
                video_duration=58.0,
                x_client=client,
            )
            self.assertEqual(len(client.video_posts), 1)
            self.assertTrue(str(client.video_posts[0][0]).endswith(".mp4"))
            self.assertTrue(client.video_posts[0][1])
            self.assertEqual(result.posts, [])
            self.assertEqual(uploader.uploads, [])
            assert result.video_publish is not None
            self.assertEqual(result.video_publish.status, "SUCCESS")
            self.assertEqual(result.video_publish.post_id, "fake-video-post-1")
            self.assertEqual(
                result.video_publish.work_url,
                "https://x.com/i/status/fake-video-post-1",
            )
            log = load_log(result.log_path)
            assert log is not None
            self.assertEqual(log.platforms["x"].status, "SUCCESS")
            self.assertNotIn("tiktok", log.platforms)
            self.assertFalse(result.handoff_path.exists())

    def test_non_premium_hard_fail(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(Path(td))
            now = datetime.fromisoformat("2026-11-19T11:00:00+08:00")
            with self.assertRaises(RuntimeError):
                prepare(
                    cfg,
                    "article",
                    live=False,
                    now=now,
                    subscription_type="Free",
                )


if __name__ == "__main__":
    unittest.main()
