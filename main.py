"""Точка входа: собираем бота, базу и роутеры, уходим в long polling."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage

from config import ConfigError, Settings
from db import ReviewStorage
from handlers import build_router

logger = logging.getLogger(__name__)

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        logger.error("%s", exc)
        raise SystemExit(1) from exc

    storage = ReviewStorage(settings.db_path)
    await storage.init()

    bot = Bot(
        settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(build_router(settings, storage))

    try:
        await bot.send_message(settings.admin_id, "Бот запущен")
    except TelegramAPIError:
        logger.warning("Не смог сообщить админу о запуске", exc_info=True)

    try:
        await dispatcher.start_polling(
            bot,
            allowed_updates=dispatcher.resolve_used_update_types(),
        )
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        sys.exit(0)
