from datetime import datetime, timezone

import aiosqlite

from app.config import DEFAULT_HISTORY_LIMIT, MAX_HISTORY_LIMIT
from app.database.database import Database
from app.domain import (
    HEALTHY_MIN,
    Event,
    EventType,
    PlantNotFoundError,
    PlantState,
    ValidationError,
    clamp_humidity,
    validate_drama,
    validate_humidity,
)


def _timestamp(now: datetime) -> str:
    if now.utcoffset() is None:
        raise ValueError("Время должно содержать часовой пояс")
    return now.astimezone(timezone.utc).isoformat(timespec="microseconds")


class PlantRepository:
    def __init__(self, database: Database, *, healthy_min: int = HEALTHY_MIN) -> None:
        self.database = database
        self.healthy_min = healthy_min

    async def get(self, user_id: int) -> PlantState | None:
        async with self.database.read() as connection:
            return await self._get(connection, user_id)

    async def list_all(self) -> list[PlantState]:
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall("SELECT * FROM plants ORDER BY telegram_user_id")
            return [self._row_to_plant(row) for row in rows]

    async def register(
        self, user_id: int, chat_id: int, display_name: str, username: str | None,
        initial_humidity: int, initial_drama: int, now: datetime,
    ) -> PlantState:
        validate_humidity(initial_humidity)
        validate_drama(initial_drama)
        timestamp = _timestamp(now)
        async with self.database.transaction() as connection:
            plant = await self._get(connection, user_id)
            if plant is None:
                await connection.execute(
                    """INSERT INTO plants
                       (telegram_user_id, chat_id, display_name, username, humidity,
                        drama_level, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (user_id, chat_id, display_name, username, initial_humidity,
                     initial_drama, timestamp, timestamp),
                )
                await self._insert_event(
                    connection, user_id, EventType.REGISTERED, None, initial_humidity, None, timestamp
                )
            elif (plant.chat_id, plant.display_name, plant.username, plant.notification_enabled) != (
                chat_id, display_name, username, True,
            ):
                await connection.execute(
                    """UPDATE plants SET chat_id = ?, display_name = ?, username = ?,
                       notification_enabled = 1, updated_at = ? WHERE telegram_user_id = ?""",
                    (chat_id, display_name, username, timestamp, user_id),
                )
            else:
                return plant
            return await self._require(connection, user_id)

    async def change_humidity(
        self, user_id: int, *, absolute: int | None = None, delta: int | None = None,
        event_type: EventType, now: datetime,
    ) -> PlantState:
        if (absolute is None) == (delta is None):
            raise ValidationError("Укажите одно значение влажности или её изменение")
        if absolute is not None:
            validate_humidity(absolute)
        if delta is not None and type(delta) is not int:
            raise ValidationError("Изменение влажности должно быть целым числом")
        async with self.database.transaction() as connection:
            plant = await self._require(connection, user_id)
            value = clamp_humidity(plant.humidity + delta) if delta is not None else absolute
            if value == plant.humidity:
                return plant
            timestamp = _timestamp(now)
            await connection.execute(
                """UPDATE plants SET humidity = ?, updated_at = ?,
                   last_notified_humidity = CASE WHEN ? >= ? THEN NULL ELSE last_notified_humidity END
                   WHERE telegram_user_id = ?""",
                (value, timestamp, value, self.healthy_min, user_id),
            )
            await self._insert_event(connection, user_id, event_type, plant.humidity, value, None, timestamp)
            return await self._require(connection, user_id)

    async def change_drama(self, user_id: int, level: int, now: datetime) -> PlantState:
        validate_drama(level)
        async with self.database.transaction() as connection:
            plant = await self._require(connection, user_id)
            if plant.drama_level == level:
                return plant
            timestamp = _timestamp(now)
            await connection.execute(
                "UPDATE plants SET drama_level = ?, updated_at = ? WHERE telegram_user_id = ?",
                (level, timestamp, user_id),
            )
            await self._insert_event(
                connection, user_id, EventType.DRAMA_CHANGED, plant.drama_level, level, None, timestamp
            )
            return await self._require(connection, user_id)

    async def list_events(self, user_id: int, limit: int = DEFAULT_HISTORY_LIMIT) -> list[Event]:
        if type(limit) is not int or not 1 <= limit <= MAX_HISTORY_LIMIT:
            raise ValidationError(f"Лимит истории должен быть от 1 до {MAX_HISTORY_LIMIT}")
        async with self.database.read() as connection:
            await self._require(connection, user_id)
            rows = await connection.execute_fetchall(
                "SELECT * FROM events WHERE telegram_user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
            return [self._row_to_event(row) for row in rows]

    async def record_notification(
        self, user_id: int, sent_humidity: int, text: str, now: datetime,
    ) -> None:
        validate_humidity(sent_humidity)
        timestamp = _timestamp(now)
        async with self.database.transaction() as connection:
            plant = await self._require(connection, user_id)
            marker = sent_humidity if plant.humidity < self.healthy_min else None
            await connection.execute(
                """UPDATE plants SET last_notification_at = ?, last_notified_humidity = ?,
                   updated_at = MAX(updated_at, ?) WHERE telegram_user_id = ?""",
                (timestamp, marker, timestamp, user_id),
            )
            await self._insert_event(
                connection, user_id, EventType.NOTIFICATION_SENT, None, sent_humidity, text, timestamp
            )

    async def set_notification_enabled(
        self, user_id: int, enabled: bool, *, now: datetime | None = None,
    ) -> None:
        async with self.database.transaction() as connection:
            plant = await self._require(connection, user_id)
            if plant.notification_enabled != enabled:
                await connection.execute(
                    """UPDATE plants SET notification_enabled = ?, updated_at = ?
                       WHERE telegram_user_id = ?""",
                    (int(enabled), _timestamp(now or datetime.now(timezone.utc)), user_id),
                )

    @staticmethod
    async def _get(connection: aiosqlite.Connection, user_id: int) -> PlantState | None:
        async with connection.execute(
            "SELECT * FROM plants WHERE telegram_user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return PlantRepository._row_to_plant(row) if row is not None else None

    @staticmethod
    async def _require(connection: aiosqlite.Connection, user_id: int) -> PlantState:
        plant = await PlantRepository._get(connection, user_id)
        if plant is None:
            raise PlantNotFoundError()
        return plant

    @staticmethod
    def _row_to_plant(row: aiosqlite.Row) -> PlantState:
        last_notification = row["last_notification_at"]
        return PlantState(
            telegram_user_id=row["telegram_user_id"], chat_id=row["chat_id"],
            display_name=row["display_name"], username=row["username"],
            humidity=row["humidity"], drama_level=row["drama_level"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            last_notification_at=datetime.fromisoformat(last_notification) if last_notification else None,
            last_notified_humidity=row["last_notified_humidity"],
            notification_enabled=bool(row["notification_enabled"]),
        )

    @staticmethod
    def _row_to_event(row: aiosqlite.Row) -> Event:
        return Event(
            id=row["id"], telegram_user_id=row["telegram_user_id"], type=EventType(row["event_type"]),
            old_value=row["old_value"], new_value=row["new_value"], message=row["message"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    @staticmethod
    async def _insert_event(
        connection: aiosqlite.Connection, user_id: int, event_type: EventType,
        old_value: int | None, new_value: int | None, message: str | None, timestamp: str,
    ) -> None:
        await connection.execute(
            """INSERT INTO events (telegram_user_id, event_type, old_value, new_value, message,
               created_at) VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, event_type.value, old_value, new_value, message, timestamp),
        )
