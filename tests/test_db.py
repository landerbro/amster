from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest

from db import ReviewStorage


@pytest.fixture
async def storage(tmp_path: Path) -> ReviewStorage:
    instance = ReviewStorage(tmp_path / "test.db")
    await instance.init()
    return instance


async def test_add_and_read_back(storage: ReviewStorage) -> None:
    review_id = await storage.add(tg_id=1, username="ivan", name="Иван", text="Кофе вкусный")

    assert review_id > 0
    reviews = await storage.last()
    assert len(reviews) == 1
    assert reviews[0].name == "Иван"
    assert reviews[0].text == "Кофе вкусный"
    assert reviews[0].username == "ivan"
    assert reviews[0].created_at.tzinfo is not None


async def test_last_returns_newest_first_and_respects_limit(storage: ReviewStorage) -> None:
    for index in range(5):
        await storage.add(tg_id=index, username=None, name=f"гость {index}", text=f"отзыв {index}")

    reviews = await storage.last(limit=2)
    assert [review.name for review in reviews] == ["гость 4", "гость 3"]
    assert await storage.count() == 5


async def test_add_keeps_explicit_created_at(storage: ReviewStorage) -> None:
    moment = datetime(2021, 6, 20, 2, 58, 55, tzinfo=UTC)
    await storage.add(
        tg_id=0,
        username=None,
        name="гость",
        text="старый отзыв",
        created_at=moment,
    )

    review = (await storage.last())[0]
    assert review.created_at == moment


async def test_csv_export_is_readable(storage: ReviewStorage) -> None:
    await storage.add(tg_id=1, username=None, name="Аня", text="Латте топ; вернусь")

    raw = await storage.as_csv()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM для Excel

    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0]["name"] == "Аня"
    assert rows[0]["text"] == "Латте топ; вернусь"


async def test_init_is_idempotent(tmp_path: Path) -> None:
    storage = ReviewStorage(tmp_path / "same.db")
    await storage.init()
    await storage.init()
    assert await storage.count() == 0
