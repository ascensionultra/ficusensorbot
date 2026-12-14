import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter

from app.domain import NotificationCandidate
from app.services.anti_spam_service import AntiSpamService
from app.services.drama_service import DramaService
from app.services.plant_service import PlantService, utc_now

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    async def send(self, chat_id: int, text: str) -> None: ...


class NotificationService:
    def __init__(
        self, plant_service: PlantService, drama_service: DramaService, anti_spam: AntiSpamService,
        notifier: Notifier, clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.plant_service = plant_service
        self.drama_service = drama_service
        self.anti_spam = anti_spam
        self.notifier = notifier
        self.clock = clock
        self._retry_after: dict[int, datetime] = {}
        self._check_lock = asyncio.Lock()

    async def check_all(self) -> None:
        async with self._check_lock:
            for plant in await self.plant_service.list_plants():
                user_id = plant.telegram_user_id
                try:
                    await self._check_one(user_id)
                except Exception as error:
                    logger.error("Ошибка проверки уведомления пользователя %s (%s)", user_id, type(error).__name__)

    async def _check_one(self, user_id: int) -> bool:
        plant = await self.plant_service.get_plant(user_id)
        retry_after = self._retry_after.get(user_id)
        now = self.clock()
        if retry_after is not None:
            if now < retry_after:
                return False
            del self._retry_after[user_id]
        if not self.anti_spam.should_notify(plant, now):
            return False

        candidate = NotificationCandidate(
            user_id, plant.chat_id, plant.humidity, plant.drama_level, self.plant_service.status(plant),
        )
        phrase = self.drama_service.choose_message(candidate.status, candidate.drama_level)
        text = f"🌱 Фикус — влажность: {candidate.humidity}%\n{phrase}"
        try:
            await self.notifier.send(candidate.chat_id, text)
        except TelegramForbiddenError:
            logger.info("Уведомления отключены для пользователя %s", user_id)
            await self.plant_service.disable_notifications(user_id)
            return False
        except TelegramRetryAfter as error:
            self._retry_after[user_id] = self.clock() + timedelta(seconds=error.retry_after)
            logger.warning("Telegram отложил уведомление пользователя %s на %s с", user_id, error.retry_after)
            return False
        except (TelegramAPIError, OSError) as error:
            self._retry_after[user_id] = self.clock() + timedelta(seconds=30)
            logger.warning("Не доставлено уведомление пользователя %s (%s)", user_id, type(error).__name__)
            return False

        await self.plant_service.mark_notification_sent(user_id, candidate.humidity, text)
        return True
