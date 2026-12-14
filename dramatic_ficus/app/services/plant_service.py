import logging
from collections.abc import Callable
from datetime import datetime, timezone

from app.config import DEFAULT_HISTORY_LIMIT, Settings
from app.database.repository import PlantRepository
from app.domain import (
    Event, EventType, PlantNotFoundError, PlantState, PlantStatus, get_status, validate_drama,
    validate_humidity,
)

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PlantService:
    def __init__(
        self, repository: PlantRepository, settings: Settings, clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.clock = clock

    def status(self, plant: PlantState) -> PlantStatus:
        return get_status(
            plant.humidity, healthy_min=self.settings.healthy_min, thirsty_min=self.settings.thirsty_min,
        )

    async def register_user(
        self, user_id: int, chat_id: int, display_name: str, username: str | None = None,
    ) -> PlantState:
        return await self.repository.register(
            user_id, chat_id, display_name, username,
            self.settings.initial_humidity, self.settings.initial_drama, self.clock(),
        )

    async def get_plant(self, user_id: int) -> PlantState:
        plant = await self.repository.get(user_id)
        if plant is None:
            raise PlantNotFoundError()
        return plant

    async def list_plants(self) -> list[PlantState]:
        return await self.repository.list_all()

    async def set_humidity(self, user_id: int, value: int) -> PlantState:
        validate_humidity(value)
        return await self.repository.change_humidity(
            user_id, absolute=value, event_type=EventType.HUMIDITY_SET, now=self.clock(),
        )

    async def water(self, user_id: int) -> PlantState:
        return await self.repository.change_humidity(
            user_id, delta=self.settings.water_step, event_type=EventType.WATERED, now=self.clock(),
        )

    async def dry(self, user_id: int) -> PlantState:
        return await self.repository.change_humidity(
            user_id, delta=-self.settings.dry_step, event_type=EventType.DRIED, now=self.clock(),
        )

    async def set_drama(self, user_id: int, level: int) -> PlantState:
        validate_drama(level)
        return await self.repository.change_drama(user_id, level, self.clock())

    async def dry_all(self) -> None:
        for plant in await self.list_plants():
            user_id = plant.telegram_user_id
            try:
                await self.repository.change_humidity(
                    user_id, delta=-self.settings.drying_amount,
                    event_type=EventType.NATURAL_DRYING, now=self.clock(),
                )
            except Exception:
                logger.exception("Ошибка естественного высыхания растения %s", user_id)

    async def get_history(self, user_id: int, limit: int = DEFAULT_HISTORY_LIMIT) -> list[Event]:
        return await self.repository.list_events(user_id, limit)

    async def mark_notification_sent(self, user_id: int, humidity: int, text: str) -> None:
        await self.repository.record_notification(user_id, humidity, text, self.clock())

    async def disable_notifications(self, user_id: int) -> None:
        await self.repository.set_notification_enabled(user_id, False, now=self.clock())
