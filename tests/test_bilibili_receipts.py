import tempfile
import unittest
from pathlib import Path

from bilibili_receipts import bilibili_receipt_path, receipt_day_from_slot_or_path


class TestBilibiliReceipts(unittest.TestCase):
    def test_day_from_slot_key(self) -> None:
        self.assertEqual(
            receipt_day_from_slot_or_path("article:2026-12-06:1115", Path("/tmp/x.md")),
            "2026-12-06",
        )

    def test_day_from_dated_parent(self) -> None:
        path = Path("/medias/gemini-articles/2026-12-05/index.html")
        self.assertEqual(receipt_day_from_slot_or_path(None, path), "2026-12-05")

    def test_receipt_path_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out = bilibili_receipt_path(tmp_path, day="2026-12-06", kind="article", hhmm="1115")
            self.assertEqual(out, tmp_path / "bilibili" / "2026-12-06" / "bilibili-article-1115.json")

    def test_invalid_kind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with self.assertRaises(ValueError):
                bilibili_receipt_path(tmp_path, day="2026-12-06", kind="video", hhmm="1115")


if __name__ == "__main__":
    unittest.main()
