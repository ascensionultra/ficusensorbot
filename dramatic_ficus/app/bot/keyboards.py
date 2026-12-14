from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

STATUS_BUTTON = "🌿 Состояние"
DRAMA_BUTTON = "🎭 Уровень драмы"
HELP_BUTTON = "ℹ️ Помощь"


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=label) for label in (STATUS_BUTTON, DRAMA_BUTTON, HELP_BUTTON)]],
        resize_keyboard=True,
    )


def drama_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text=str(level), callback_data=f"drama:{level}")
            for level in range(1, 6)
        ]],
    )
