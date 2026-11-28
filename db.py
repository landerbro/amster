"""Хранилище отзывов на sqlite.

Раньше отзывы дописывались в com.txt: файл терялся при рестарте контейнера,
ломался на кодировке и не давал ни выборки, ни статистики. Теперь это
нормальная таблица.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id      INTEGER NOT NULL,
    username   TEXT,
    name       TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reviews_created_at ON reviews (created_at DESC);
"""


@dataclass(frozen=True, slots=True)
class Review:
    id: int
    tg_id: int
    username: str | None
    name: str
    text: str
    created_at: datetime

    @property
    def created_at_local(self) -> str:
        return self.created_at.astimezone().strftime("%d.%m.%Y %H:%M")


class ReviewStorage:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    async def init(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._path) as conn:
            await conn.executescript(SCHEMA)
            await conn.commit()

    async def add(
        self,
        *,
        tg_id: int,
        username: str | None,
        name: str,
        text: str,
        created_at: datetime | None = None,
    ) -> int:
        created_at = created_at or datetime.now(UTC)
        created_at_iso = created_at.astimezone(UTC).isoformat(timespec="seconds")
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(
                "INSERT INTO reviews (tg_id, username, name, text, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (tg_id, username, name, text, created_at_iso),
            )
            await conn.commit()
            return int(cursor.lastrowid or 0)

    async def last(self, limit: int = 10) -> list[Review]:
        async with aiosqlite.connect(self._path) as conn:
            conn.row_factory = aiosqlite.Row
            async with conn.execute(
                "SELECT id, tg_id, username, name, text, created_at"
                " FROM reviews ORDER BY id DESC LIMIT ?",
                (limit,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [self._to_review(row) for row in rows]

    async def count(self) -> int:
        async with (
            aiosqlite.connect(self._path) as conn,
            conn.execute("SELECT COUNT(*) FROM reviews") as cursor,
        ):
            row = await cursor.fetchone()
        return int(row[0]) if row else 0

    async def as_csv(self) -> bytes:
        reviews = await self.last(limit=1_000_000)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "created_at", "tg_id", "username", "name", "text"])
        for review in reversed(reviews):
            writer.writerow(
                [
                    review.id,
                    review.created_at.isoformat(timespec="seconds"),
                    review.tg_id,
                    review.username or "",
                    review.name,
                    review.text,
                ]
            )
        # BOM, чтобы Excel не показывал кракозябры вместо кириллицы.
        return buffer.getvalue().encode("utf-8-sig")

    @staticmethod
    def _to_review(row: aiosqlite.Row) -> Review:
        return Review(
            id=row["id"],
            tg_id=row["tg_id"],
            username=row["username"],
            name=row["name"],
            text=row["text"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
