"""Сценарий опроса: имя → отзыв → уведомление админу + сохранение в базу.

Роутер собирается фабрикой, чтобы не держать настройки и хранилище в
глобальных переменных.
"""

from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, FSInputFile, Message

from config import Settings
from db import Review, ReviewStorage

logger = logging.getLogger(__name__)

NAME_LIMIT = 64
REVIEW_LIMIT = 1000
PAGE_SIZE = 10

GREETING = (
    "Доброго времени суток. Уделите, пожалуйста, пару минут своего времени "
    "на наш маленький опрос.\n"
    "В подарок вы получите бесплатный кофе ;)\n"
    "Для начала отправьте ваше имя."
)
ASK_REVIEW = "Оставьте, пожалуйста, небольшой отзыв: что понравилось, а что можно улучшить?"
THANKS = "Благодарим за ваш отзыв!"
ONLY_TEXT = "Пожалуйста, ответьте обычным текстом — стикеры и картинки я не читаю :)"
CANCELLED = "Опрос отменён. Начать заново — /start."
NOTHING_TO_CANCEL = "Мы и не начинали. Начать опрос — /start."


class Survey(StatesGroup):
    name = State()
    review = State()


def _escape(value: str) -> str:
    return html.escape(value, quote=False)


def _clip(value: str, limit: int) -> str:
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _format_review(review: Review, *, with_date: bool = True) -> str:
    author = _escape(review.name)
    if review.username:
        author += f" (@{_escape(review.username)})"
    head = f"#{review.id}"
    if with_date:
        head += f" · {review.created_at_local}"
    return f"<b>{head}</b> — {author}\n{_escape(review.text)}"


def build_router(settings: Settings, storage: ReviewStorage) -> Router:
    router = Router(name="survey")
    # В группах и каналах бот молчит: отзывы и админка — только в личке.
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    is_admin = F.from_user.id == settings.admin_id

    # --- сценарий опроса -------------------------------------------------

    @router.message(CommandStart())
    async def start(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer(GREETING)
        await state.set_state(Survey.name)

    @router.message(Command("cancel"), StateFilter("*"))
    async def cancel(message: Message, state: FSMContext) -> None:
        if await state.get_state() is None:
            await message.answer(NOTHING_TO_CANCEL)
            return
        await state.clear()
        await message.answer(CANCELLED)

    @router.message(Survey.name, ~F.text)
    @router.message(Survey.review, ~F.text)
    async def not_text(message: Message) -> None:
        await message.answer(ONLY_TEXT)

    @router.message(Survey.name, F.text, ~F.text.startswith("/"))
    async def collect_name(message: Message, state: FSMContext) -> None:
        name = _clip(message.text or "", NAME_LIMIT)
        if not name:
            await message.answer("Имя не может быть пустым. Как вас зовут?")
            return
        await state.update_data(name=name)
        await message.answer(ASK_REVIEW)
        await state.set_state(Survey.review)

    @router.message(Survey.review, F.text, ~F.text.startswith("/"))
    async def collect_review(message: Message, state: FSMContext, bot: Bot) -> None:
        text = _clip(message.text or "", REVIEW_LIMIT)
        if not text:
            await message.answer("Пустой отзыв не сохраню. Напишите пару слов, пожалуйста.")
            return

        data = await state.get_data()
        name = data.get("name") or message.from_user.full_name
        username = message.from_user.username

        review_id = await storage.add(
            tg_id=message.from_user.id,
            username=username,
            name=name,
            text=text,
        )
        await state.clear()

        total = await storage.count()
        await _notify_admin(
            bot,
            f"<b>Новый отзыв #{review_id}</b> (всего: {total})\n"
            f"Имя гостя: {_escape(name)}\n"
            f"Отзыв: {_escape(text)}",
        )

        try:
            await message.answer_photo(
                FSInputFile(settings.thanks_photo),
                caption=THANKS,
            )
        except (TelegramAPIError, FileNotFoundError):
            logger.warning("Не получилось отправить thx.jpg", exc_info=True)
            await message.answer(THANKS)

    # --- админские команды ----------------------------------------------

    @router.message(Command("reviews"), is_admin)
    async def show_reviews(message: Message, command: Command) -> None:
        limit = PAGE_SIZE
        raw = (command.args or "").strip()
        if raw.isdigit():
            limit = max(1, min(int(raw), 100))

        reviews = await storage.last(limit=limit)
        if not reviews:
            await message.answer("Отзывов пока нет.")
            return

        total = await storage.count()
        header = f"<b>Последние {len(reviews)} из {total}</b>"
        body = "\n\n".join(_format_review(review) for review in reviews)
        for chunk in _split(header + "\n\n" + body):
            await message.answer(chunk)

    @router.message(Command("export"), is_admin)
    async def export(message: Message) -> None:
        if await storage.count() == 0:
            await message.answer("Экспортировать нечего — отзывов нет.")
            return
        await message.answer_document(
            BufferedInputFile(await storage.as_csv(), filename="reviews.csv"),
            caption="Все отзывы в csv",
        )

    @router.message(F.text.startswith("/"))
    async def unknown_command(message: Message) -> None:
        await message.answer(
            "Не знаю такую команду.\n/start — пройти опрос\n/cancel — прервать опрос"
        )

    async def _notify_admin(bot: Bot, text: str) -> None:
        try:
            await bot.send_message(settings.admin_id, text)
        except TelegramAPIError:
            logger.warning("Не смог отправить уведомление админу", exc_info=True)

    return router


def _split(text: str, limit: int = 4000) -> list[str]:
    """Режем длинный текст по пустым строкам, чтобы влезть в лимит сообщения."""
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        if len(current) + len(block) + 2 > limit and current:
            chunks.append(current.rstrip())
            current = ""
        current += block + "\n\n"
    if current.strip():
        chunks.append(current.rstrip())
    return chunks
