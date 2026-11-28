"""Настройки бота.

Всё, что зависит от окружения (токен, ваш telegram id, пути), читается из
переменных окружения / файла .env. В коде секретов нет.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class ConfigError(RuntimeError):
    """Не хватает обязательной настройки."""


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(
            f"Не задана переменная окружения {name}. "
            "Скопируйте .env.example в .env и заполните значения."
        )
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_id: int
    db_path: Path
    thanks_photo: Path

    @classmethod
    def from_env(cls) -> Settings:
        raw_admin = _require("ADMIN_ID")
        try:
            admin_id = int(raw_admin)
        except ValueError as exc:
            raise ConfigError("ADMIN_ID должен быть числом — это ваш telegram user id.") from exc

        return cls(
            bot_token=_require("BOT_TOKEN"),
            admin_id=admin_id,
            db_path=Path(os.getenv("DB_PATH") or BASE_DIR / "amster.db"),
            thanks_photo=Path(os.getenv("THANKS_PHOTO") or BASE_DIR / "thx.jpg"),
        )
