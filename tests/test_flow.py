"""Сквозные тесты сценария: шлём апдейты в диспетчер, Telegram подменён."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message, Update, User

from config import Settings
from db import ReviewStorage
from handlers import ASK_REVIEW, GREETING, ONLY_TEXT, THANKS, build_router

ADMIN_ID = 424242
GUEST_ID = 7


@dataclass
class Sent:
    messages: list[tuple[int, str]] = field(default_factory=list)
    photos: list[tuple[int, str | None]] = field(default_factory=list)
    documents: list[tuple[int, str | None]] = field(default_factory=list)

    @property
    def texts(self) -> list[str]:
        return [text for _, text in self.messages]


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Sent:
    recorder = Sent()

    async def fake_call(self: Bot, method: object, *args: object, **kwargs: object) -> None:
        name = getattr(method, "__api_method__", "")
        if name == "sendMessage":
            recorder.messages.append((method.chat_id, method.text))  # type: ignore[attr-defined]
        elif name == "sendPhoto":
            recorder.photos.append((method.chat_id, method.caption))  # type: ignore[attr-defined]
        elif name == "sendDocument":
            recorder.documents.append((method.chat_id, method.caption))  # type: ignore[attr-defined]
        return

    monkeypatch.setattr(Bot, "__call__", fake_call)
    return recorder


@dataclass
class Harness:
    bot: Bot
    dispatcher: Dispatcher
    storage: ReviewStorage
    sent: Sent
    message_id: int = 0

    async def say(self, text: str | None, user_id: int = GUEST_ID) -> None:
        self.message_id += 1
        message = Message(
            message_id=self.message_id,
            date=datetime.now(UTC),
            chat=Chat(id=user_id, type="private"),
            from_user=User(id=user_id, is_bot=False, first_name="Гость"),
            text=text,
        )
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self.message_id, message=message)
        )


@pytest.fixture
async def harness(tmp_path: Path, sent: Sent, monkeypatch: pytest.MonkeyPatch) -> Harness:
    photo = tmp_path / "thx.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xd9")
    settings = Settings(
        bot_token="123456:TEST",
        admin_id=ADMIN_ID,
        db_path=tmp_path / "test.db",
        thanks_photo=photo,
    )

    storage = ReviewStorage(settings.db_path)
    await storage.init()

    bot = Bot(settings.bot_token)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(build_router(settings, storage))

    yield Harness(bot=bot, dispatcher=dispatcher, storage=storage, sent=sent)
    await bot.session.close()


async def test_full_survey_flow(harness: Harness) -> None:
    await harness.say("/start")
    assert harness.sent.texts[-1] == GREETING

    await harness.say("Иван")
    assert harness.sent.texts[-1] == ASK_REVIEW

    await harness.say("Кофе вкусный, вернусь")

    reviews = await harness.storage.last()
    assert len(reviews) == 1
    assert reviews[0].name == "Иван"
    assert reviews[0].text == "Кофе вкусный, вернусь"
    assert reviews[0].tg_id == GUEST_ID

    assert harness.sent.photos == [(GUEST_ID, THANKS)]

    # уведомление админу последним сообщением
    chat_id, notification = harness.sent.messages[-1]
    assert chat_id == ADMIN_ID
    assert "Иван" in notification
    assert "Кофе вкусный, вернусь" in notification


async def test_start_restarts_survey_from_any_state(harness: Harness) -> None:
    await harness.say("/start")
    await harness.say("Иван")
    await harness.say("/start")  # раньше это съедалось как имя

    assert harness.sent.texts[-1] == GREETING
    await harness.say("Пётр")
    assert harness.sent.texts[-1] == ASK_REVIEW

    await harness.say("Всё хорошо")
    reviews = await harness.storage.last()
    assert reviews[0].name == "Пётр"


async def test_cancel_and_cancel_without_survey(harness: Harness) -> None:
    await harness.say("/cancel")
    assert "не начинали" in harness.sent.texts[-1]

    await harness.say("/start")
    await harness.say("/cancel")
    assert harness.sent.texts[-1].startswith("Опрос отменён")


async def test_non_text_is_rejected_politely(harness: Harness) -> None:
    await harness.say("/start")
    await harness.say(None)  # стикер/фото — текста нет

    assert harness.sent.texts[-1] == ONLY_TEXT
    assert await harness.storage.count() == 0


async def test_admin_sees_reviews_and_export(harness: Harness) -> None:
    await harness.say("/start", user_id=ADMIN_ID)
    await harness.say("Владелец", user_id=ADMIN_ID)
    await harness.say("Тестовый отзыв", user_id=ADMIN_ID)

    await harness.say("/reviews 5", user_id=ADMIN_ID)
    assert "Тестовый отзыв" in harness.sent.texts[-1]

    await harness.say("/export", user_id=ADMIN_ID)
    assert harness.sent.documents[-1] == (ADMIN_ID, "Все отзывы в csv")


async def test_admin_commands_do_not_leak_to_guests(harness: Harness) -> None:
    await harness.say("/start", user_id=ADMIN_ID)
    await harness.say("Владелец", user_id=ADMIN_ID)
    await harness.say("Секретный отзыв", user_id=ADMIN_ID)
    harness.sent.messages.clear()

    await harness.say("/reviews")
    await harness.say("/export")

    # гостю — только подсказка, ни отзывов, ни файла
    assert len(harness.sent.messages) == 2
    assert all(text.startswith("Не знаю такую команду") for text in harness.sent.texts)
    assert harness.sent.documents == []
