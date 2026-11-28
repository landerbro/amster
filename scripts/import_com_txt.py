"""Разовый перенос старых отзывов из com.txt в sqlite.

com.txt — файл 2021 года: кодировка cp1251, блоки через пустую строку:

    Время: 2021-06-20 02:58:55.192912
    имя гостя: Иван
    отзыв: Всё вкусно

Запуск: uv run python scripts/import_com_txt.py [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import BASE_DIR, Settings  # noqa: E402
from db import ReviewStorage  # noqa: E402

FIELD_TIME = "Время:"
FIELD_NAME = "имя гостя:"
FIELD_TEXT = "отзыв:"


def parse_legacy(path: Path) -> list[dict[str, str | datetime]]:
    raw = path.read_text(encoding="cp1251", errors="replace")
    records: list[dict[str, str | datetime]] = []

    for block in raw.split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue

        record: dict[str, str | datetime] = {"name": "", "text": "", "created_at": ""}
        for line in lines:
            if line.startswith(FIELD_TIME):
                stamp = line[len(FIELD_TIME) :].strip()
                try:
                    record["created_at"] = datetime.fromisoformat(stamp)
                except ValueError:
                    record["created_at"] = ""
            elif line.startswith(FIELD_NAME):
                record["name"] = line[len(FIELD_NAME) :].strip()
            elif line.startswith(FIELD_TEXT):
                record["text"] = line[len(FIELD_TEXT) :].strip()

        if record["text"]:
            records.append(record)

    return records


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BASE_DIR / "com.txt")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.source.exists():
        raise SystemExit(f"Нет файла {args.source}")

    records = parse_legacy(args.source)
    print(f"Найдено отзывов: {len(records)}")
    for record in records[:5]:
        print(f"  · {record['name'] or '—'}: {record['text'][:50]}")

    if args.dry_run:
        print("--dry-run: в базу ничего не пишу.")
        return

    settings = Settings.from_env()
    storage = ReviewStorage(settings.db_path)
    await storage.init()

    for record in records:
        await storage.add(
            tg_id=0,
            username=None,
            name=str(record["name"]) or "гость",
            text=str(record["text"]),
            created_at=record["created_at"] or None,  # type: ignore[arg-type]
        )

    print(f"Готово, всего в базе: {await storage.count()}")


if __name__ == "__main__":
    asyncio.run(main())
