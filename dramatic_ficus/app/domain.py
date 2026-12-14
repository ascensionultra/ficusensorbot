from dataclasses import dataclass
from datetime import datetime
from enum import Enum

HEALTHY_MIN = 40
THIRSTY_MIN = 20


class PlantStatus(str, Enum):
    HEALTHY = "healthy"
    THIRSTY = "thirsty"
    CRITICAL = "critical"


class EventType(str, Enum):
    REGISTERED = "registered"
    HUMIDITY_SET = "humidity_set"
    WATERED = "watered"
    DRIED = "dried"
    NATURAL_DRYING = "natural_drying"
    DRAMA_CHANGED = "drama_changed"
    NOTIFICATION_SENT = "notification_sent"


@dataclass(frozen=True, slots=True)
class PlantState:
    telegram_user_id: int
    chat_id: int
    display_name: str
    username: str | None
    humidity: int
    drama_level: int
    created_at: datetime
    updated_at: datetime
    last_notification_at: datetime | None
    last_notified_humidity: int | None
    notification_enabled: bool


@dataclass(frozen=True, slots=True)
class Event:
    id: int
    telegram_user_id: int
    type: EventType
    old_value: int | None
    new_value: int | None
    message: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class NotificationCandidate:
    telegram_user_id: int
    chat_id: int
    humidity: int
    drama_level: int
    status: PlantStatus


class DomainError(Exception):
    pass


class PlantNotFoundError(DomainError):
    def __init__(self) -> None:
        super().__init__("Растение не найдено")


class ValidationError(DomainError):
    pass


def validate_humidity(value: int) -> None:
    if type(value) is not int or not 0 <= value <= 100:
        raise ValidationError("Влажность должна быть целым числом от 0 до 100")


def validate_drama(level: int) -> None:
    if type(level) is not int or not 1 <= level <= 5:
        raise ValidationError("Уровень драмы должен быть целым числом от 1 до 5")


def clamp_humidity(value: int) -> int:
    return min(100, max(0, value))


def get_status(
    humidity: int, *, healthy_min: int = HEALTHY_MIN, thirsty_min: int = THIRSTY_MIN
) -> PlantStatus:
    validate_humidity(humidity)
    if humidity >= healthy_min:
        return PlantStatus.HEALTHY
    if humidity >= thirsty_min:
        return PlantStatus.THIRSTY
    return PlantStatus.CRITICAL
