from aiogram import Bot


class TelegramNotifier:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def send(self, chat_id: int, text: str) -> None:
        await self.bot.send_message(chat_id, text, parse_mode=None)
