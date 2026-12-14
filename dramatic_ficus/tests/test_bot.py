from datetime import datetime, timezone

import pytest
import pytest_asyncio
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from app.bot.handlers import create_router

pytestmark = pytest.mark.asyncio


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        return True

    async def stream_content(self, *args, **kwargs):
        for chunk in ():
            yield chunk


@pytest_asyncio.fixture
async def telegram(plants):
    session = FakeSession()
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router(plants))
    async with Bot("12345:FakeToken", session=session).context() as bot:
        async def feed(*, user_id=1, chat_id=1, chat_type="private", text=None, data=None):
            user = User(id=user_id, first_name="Анна", last_name="Петрова", username="anna", is_bot=False)
            message = Message(
                message_id=1, date=datetime(2026, 1, 1, tzinfo=timezone.utc), text=text,
                chat=Chat(id=chat_id, type=chat_type), from_user=user,
            )
            if data is None:
                update = Update(update_id=1, message=message)
            else:
                callback = CallbackQuery(id="callback", from_user=user, chat_instance="chat", data=data, message=message)
                update = Update(update_id=1, callback_query=callback)
            session.calls.clear()
            await dispatcher.feed_update(bot, update)
            return list(session.calls)

        yield feed


async def test_start_status_repeat_preserves_state(telegram, plants):
    welcome, = await telegram(text="/start")
    assert isinstance(welcome, SendMessage)
    assert "60%" in welcome.text and welcome.reply_markup is not None
    assert (await plants.get_plant(1)).display_name == "Анна Петрова"
    await plants.set_humidity(1, 23)
    await plants.set_drama(1, 4)
    for text in ("/status", "🌿 Состояние", "/start"):
        reply, = await telegram(text=text)
        assert "23%" in reply.text and "Хочет пить" in reply.text and "4/5" in reply.text
    assert len(await plants.get_history(1)) == 3


async def test_drama_controls_and_caller_id(telegram, plants):
    await plants.register_user(1, 1, "А")
    await plants.register_user(2, 2, "Б")
    reply, = await telegram(text="/drama")
    assert [button.callback_data for button in reply.reply_markup.inline_keyboard[0]] == [
        "drama:1", "drama:2", "drama:3", "drama:4", "drama:5",
    ]
    ack, confirmation = await telegram(user_id=2, chat_id=1, data="drama:5")
    assert isinstance(ack, AnswerCallbackQuery) and isinstance(confirmation, SendMessage)
    assert "5/5" in confirmation.text
    assert (await plants.get_plant(2)).drama_level == 5
    assert (await plants.get_plant(1)).drama_level == 3


@pytest.mark.parametrize("data", ["drama:0", "drama:6", "drama:05", "drama:5:123", "drama:5\n", "drama"])
async def test_invalid_callback_answers(telegram, data):
    ack, = await telegram(data=data)
    assert isinstance(ack, AnswerCallbackQuery) and ack.show_alert
    assert "Неверный уровень" in ack.text


async def test_missing_user_group_ignored_and_no_humidity_command(telegram, plants):
    status, = await telegram(text="/status")
    ack, = await telegram(data="drama:5")
    assert "/start" in status.text and "/start" in ack.text
    assert await telegram(text="/start", chat_type="group", chat_id=-5) == []
    assert await telegram(data="drama:3", chat_type="group", chat_id=-5) == []
    assert await plants.list_plants() == []
    await telegram(text="/start")
    fallback, = await telegram(text="/water")
    assert "/help" in fallback.text and (await plants.get_plant(1)).humidity == 60
    help_reply, = await telegram(text="ℹ️ Помощь")
    assert "локальной панели" in help_reply.text
