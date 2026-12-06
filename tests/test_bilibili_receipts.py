from pathlib import Path

import pytest

from bilibili_receipts import bilibili_receipt_path, receipt_day_from_slot_or_path


def test_day_from_slot_key():
    assert (
        receipt_day_from_slot_or_path(
            "article:2026-12-06:1115", Path("/tmp/x.md")
        )
        == "2026-12-06"
    )


def test_day_from_dated_parent():
    path = Path("/medias/gemini-articles/2026-12-05/index.html")
    assert receipt_day_from_slot_or_path(None, path) == "2026-12-05"


def test_receipt_path_layout(tmp_path: Path):
    out = bilibili_receipt_path(
        tmp_path, day="2026-12-06", kind="article", hhmm="1115"
    )
    assert out == tmp_path / "bilibili" / "2026-12-06" / "bilibili-article-1115.json"


def test_invalid_kind(tmp_path: Path):
    with pytest.raises(ValueError):
        bilibili_receipt_path(tmp_path, day="2026-12-06", kind="video", hhmm="1115")
