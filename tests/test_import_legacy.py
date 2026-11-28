from __future__ import annotations

from datetime import datetime
from pathlib import Path

from scripts.import_com_txt import parse_legacy


def test_parse_legacy_cp1251(tmp_path: Path) -> None:
    source = tmp_path / "com.txt"
    source.write_bytes(
        "Время: 2021-06-20 02:58:55.192912\r\n"
        "имя гостя: Иван\r\n"
        "отзыв: Всё вкусно\r\n"
        "\r\n"
        "Время: 2021-06-21 10:00:00\r\n"
        "имя гостя: Аня\r\n"
        "отзыв: Приду ещё\r\n"
        "\r\n".encode("cp1251")
    )

    records = parse_legacy(source)

    assert len(records) == 2
    assert records[0]["name"] == "Иван"
    assert records[0]["text"] == "Всё вкусно"
    assert records[0]["created_at"] == datetime(2021, 6, 20, 2, 58, 55, 192912)
    assert records[1]["text"] == "Приду ещё"


def test_parse_legacy_skips_blocks_without_review(tmp_path: Path) -> None:
    source = tmp_path / "com.txt"
    source.write_bytes("Время: 2021-06-20 02:58:55\r\nимя гостя: Иван\r\n".encode("cp1251"))

    assert parse_legacy(source) == []
