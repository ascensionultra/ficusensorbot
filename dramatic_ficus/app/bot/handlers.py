import logging
import re

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, ErrorEvent, Message

from app.bot.keyboards import DRAMA_BUTTON, HELP_BUTTON, STATUS_BUTTON, drama_keyboard, main_keyboard
from app.domain import DomainError, PlantNotFoundError, PlantState, PlantStatus, get_status
from app.services.plant_service import PlantService

logger = logging.getLogger(__name__)
START_PROMPT = "Сначала отправь /start, чтобы познакомиться с фикусом."
HELP_TEXT = (
    "/start — познакомиться с фикусом и включить уведомления\n"
    "/status — посмотреть влажность и состояние\n"
    "/drama — выбрать тон сообщений\n"
    "/help — открыть помощь\n\n"
    "Влажность меняет датчик, который оператор управляет из локальной панели."
)


def format_status(plant: PlantState, status: PlantStatus | None = None) -> str:
    labels = {
        PlantStatus.HEALTHY: "Здоров",
        PlantStatus.THIRSTY: "Хочет пить",
        PlantStatus.CRITICAL: "Критическое состояние",
    }
    label = labels[status or get_status(plant.humidity)]
    return f"🌿 Влажность: {plant.humidity}%\nСостояние: {label}\nУровень драмы: {plant.drama_level}/5"


def create_router(plant_service: PlantService) -> Router:
    router = Router()
    router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        user = message.from_user
        if user is None:
            return
        plant = await plant_service.register_user(user.id, message.chat.id, user.full_name, user.username)
        text = format_status(plant, plant_service.status(plant))
        await message.answer(f"Привет! Я твой фикус.\n\n{text}", reply_markup=main_keyboard())

    @router.message(Command("status"))
    @router.message(F.text == STATUS_BUTTON)
    async def status(message: Message) -> None:
        plant = await plant_service.get_plant(message.from_user.id)
        await message.answer(format_status(plant, plant_service.status(plant)))

    @router.message(Command("drama"))
    @router.message(F.text == DRAMA_BUTTON)
    async def drama(message: Message) -> None:
        plant = await plant_service.get_plant(message.from_user.id)
        await message.answer(
            f"Уровень драмы: {plant.drama_level}/5. Выбери тон сообщений.\n"
            "1 — факты, 2 — лёгкое недовольство, 3 — эмоции, "
            "4 — драматический упрёк, 5 — театральная трагедия.",
            reply_markup=drama_keyboard(),
        )

    @router.callback_query()
    async def change_drama(callback: CallbackQuery) -> None:
        match = re.fullmatch(r"drama:([1-5])", callback.data or "")
        if match is None:
            await callback.answer("Неверный уровень драмы. Выбери число от 1 до 5.", show_alert=True)
            return
        plant = await plant_service.set_drama(callback.from_user.id, int(match[1]))
        await callback.answer("Уровень выбран")
        if isinstance(callback.message, Message):
            await callback.message.answer(f"Уровень драмы: {plant.drama_level}/5.")

    @router.message(Command("help"))
    @router.message(F.text == HELP_BUTTON)
    async def help_message(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @router.message()
    async def fallback(message: Message) -> None:
        await message.answer("Выбери пункт меню или отправь /help.")

    @router.errors()
    async def report_error(event: ErrorEvent) -> None:
        error = event.exception
        if isinstance(error, PlantNotFoundError):
            text = START_PROMPT
        elif isinstance(error, DomainError):
            text = str(error)
        else:
            logger.error("Ошибка обработки Telegram-события (%s)", type(error).__name__)
            text = "Не удалось выполнить действие. Попробуй ещё раз."
        try:
            if event.update.callback_query is not None:
                await event.update.callback_query.answer(text, show_alert=True)
            elif event.update.message is not None:
                await event.update.message.answer(text)
        except Exception as delivery_error:
            logger.warning("Не удалось ответить в Telegram (%s)", type(delivery_error).__name__)

    return router
