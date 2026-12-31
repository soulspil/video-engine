"""Unit tests for upgraded Colab offline asset factory scripts."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

VIDEO_ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(VIDEO_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(VIDEO_ENGINE_DIR))

from scripts import colab_batch_assets, colab_remote_worker, scan_static_bank_gaps  # noqa: E402


class TestColabUpgrades(unittest.TestCase):
    def test_prompts_contain_zero_cjk_for_real_chinese_topics(self) -> None:
        topics = [
            "合并单元格的表喂给 AI 为啥老串行",
            "聊久了规矩全忘（长对话/多轮对话后 AI 忘记初始设定与示例规范的防遗忘技巧）",
            "为啥越夸AI，它干活越敷衍？",
            "给 AI 立的规矩越多，为啥反而越容易漏？",
            "手机还有电冬天怎么老关机？",
            "照片打马赛克真能涂严实吗？",
            "对着AI叹气说反话它咋老当真？以前先转成字，语气全被删光了",
            "完全未知的神秘冷门生活现象测试",
        ]
        for topic in topics:
            tags = scan_static_bank_gaps.extract_hook_tags(topic)
            for kind in ("image_bank", "broll_bank", "article_covers"):
                prompt = scan_static_bank_gaps.build_english_visual_prompt(topic, tags, kind)
                self.assertFalse(
                    scan_static_bank_gaps.has_cjk(prompt),
                    f"CJK leaked into {kind} prompt for {topic}: {prompt}",
                )
                self.assertIn("zero text", prompt.lower())
                if kind == "article_covers":
                    self.assertIn("16:9", prompt)
                    self.assertNotIn("#12151C", prompt)
                else:
                    self.assertIn("#12151C", prompt)

    def test_clean_domain_tags_avoids_truncated_fragments(self) -> None:
        tags = scan_static_bank_gaps.extract_hook_tags(
            "聊久了规矩全忘（长对话/多轮对话后 AI 忘记初始设定与示例规范的防遗忘技巧）"
        )
        self.assertTrue(tags)
        for tag in tags:
            self.assertNotIn("（", tag)
            self.assertNotIn("）", tag)
            self.assertNotIn("，", tag)
        self.assertIn("ai", [t.lower() for t in tags])

    def test_quarantine_backfill_detects_missing_ids_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td)
            Image.new("RGB", (64, 64), (20, 20, 20)).save(qdir / "vimg_10_token_blocks.png")
            Image.new("RGB", (64, 64), (20, 20, 20)).save(qdir / "vimg_99_existing.png")
            items = scan_static_bank_gaps.find_quarantine_backfill_items(
                qdir,
                [{"id": "vimg_99_existing"}],
            )
            self.assertEqual([x["id"] for x in items], ["vimg_10_token_blocks"])
            self.assertEqual(items[0]["priority"], "P0_QUARANTINE_REPLACE")
            self.assertFalse(scan_static_bank_gaps.has_cjk(items[0]["prompt"]))
            self.assertIn("garbled_text", items[0]["prompt_patches"])

    def test_article_cover_plan_items_deduplicate_and_stay_natural_daylight(self) -> None:
        articles = [
            {
                "date": "2026-12-30",
                "slot": "0930",
                "title": "AI接单防白嫖，先用3张单锁死边界",
                "specific_tags": ["AI接单", "合同"],
            },
            {
                "date": "2026-12-29",
                "slot": "1830",
                "title": "手机快充发烫怎么办？避开3个充电误区",
                "specific_tags": ["快充", "电池"],
            },
        ]
        items = scan_static_bank_gaps.build_article_cover_plan_items(articles, [{"id": "tech_12_cables_hub"}] * 30, limit=5)
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0]["id"].startswith("acov_31_"))
        self.assertEqual(items[0]["kind"], "article_covers")
        for it in items:
            self.assertFalse(scan_static_bank_gaps.has_cjk(it["prompt"]))
            self.assertIn("Natural daylight", it["prompt"])

    def test_remote_qc_image_and_ocr_gates(self) -> None:
        # Bright image fails dark image_bank QC but passes bright article_covers QC when textured
        bright = Image.new("RGB", (320, 180), (205, 200, 190))
        draw = ImageDraw.Draw(bright)
        for i in range(0, 320, 20):
            draw.rectangle((i, 30, i + 10, 150), fill=(60, 80, 95))
        ok_dark, reasons_dark, _ = colab_remote_worker.evaluate_image_qc(bright, "image_bank")
        self.assertFalse(ok_dark)
        self.assertIn("too_bright", reasons_dark)

        ok_light, reasons_light, _ = colab_remote_worker.evaluate_image_qc(bright, "article_covers")
        self.assertTrue(ok_light, f"Expected daylight textured image to pass article_covers QC, got {reasons_light}")

        # OCR filtering catches high-confidence pseudo-text hits
        hits = colab_remote_worker.detect_text_hits_from_ocr(
            [
                ([[0, 0], [10, 0], [10, 10], [0, 10]], "LOREM", 0.89),
                ([[0, 0], [5, 0], [5, 5], [0, 5]], "A", 0.99),
                ([[0, 0], [5, 0], [5, 5], [0, 5]], "noise", 0.15),
            ]
        )
        self.assertEqual(hits, ["LOREM(0.89)"])
        ok_ocr, reasons_ocr, _ = colab_remote_worker.evaluate_image_qc(bright, "article_covers", ocr_hits=hits)
        self.assertFalse(ok_ocr)
        self.assertIn("garbled_text", reasons_ocr)

    def test_register_assets_updates_both_manifests_with_matching_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_assets = root / "out_assets"
            (out_assets / "image_bank").mkdir(parents=True)
            (out_assets / "article_covers").mkdir(parents=True)
            Image.new("RGB", (64, 64), (20, 20, 20)).save(out_assets / "image_bank" / "vimg_90_ai.png")
            Image.new("RGB", (128, 72), (180, 180, 175)).save(out_assets / "article_covers" / "acov_31_desk.png")
            (out_assets / "remote_manifest.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "vimg_90_ai",
                                "kind": "image_bank",
                                "remote_rel_path": "image_bank/vimg_90_ai.png",
                                "tags": ["ai"],
                                "topic": "test",
                                "source_episode": "2026-12-30-1930",
                                "qc_status": "PASS",
                            },
                            {
                                "id": "acov_31_desk",
                                "kind": "article_covers",
                                "remote_rel_path": "article_covers/acov_31_desk.png",
                                "tags": ["desk", "ai"],
                                "qc_status": "WARN",
                                "qc_reasons": ["garbled_text"],
                                "ocr_hits": ["ABC(0.80)"],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            static_manifest = root / "static_manifest.json"
            static_manifest.write_text(json.dumps({"image_bank": [], "broll_bank": []}), encoding="utf-8")
            covers_dir = root / "covers"
            covers_manifest = covers_dir / "manifest.json"
            covers_dir.mkdir(parents=True)
            covers_manifest.write_text(json.dumps({"covers": []}), encoding="utf-8")

            counts = colab_batch_assets.register_assets(
                root,
                register_manifest=True,
                upscale_images=False,
                static_manifest_path=static_manifest,
                article_covers_dir=covers_dir,
                article_covers_manifest_path=covers_manifest,
            )
            self.assertEqual(counts["image_bank"], 1)
            self.assertEqual(counts["article_covers"], 1)
            self.assertEqual(counts["qc_pass"], 1)
            self.assertEqual(counts["qc_warn"], 1)

            sm = json.loads(static_manifest.read_text(encoding="utf-8"))
            self.assertEqual(sm["image_bank"][0]["path"], "assets/static_bank/image_bank/vimg_90_ai.png")
            cm = json.loads(covers_manifest.read_text(encoding="utf-8"))
            self.assertEqual(cm["covers"][0], {"id": "acov_31_desk", "file": "acov_31_desk.png", "tags": ["desk", "ai"]})


if __name__ == "__main__":
    unittest.main()
