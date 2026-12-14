from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from app.domain import Event, EventType, PlantState, PlantStatus


class HumidityInput(BaseModel):
    value: Annotated[int, Field(strict=True, ge=0, le=100)]


class PlantResponse(BaseModel):
    telegram_user_id: int
    display_name: str
    username: str | None
    humidity: int
    drama_level: int
    status: PlantStatus
    updated_at: datetime
    notification_enabled: bool

    @classmethod
    def from_plant(cls, plant: PlantState, status: PlantStatus) -> "PlantResponse":
        return cls(
            telegram_user_id=plant.telegram_user_id, display_name=plant.display_name,
            username=plant.username, humidity=plant.humidity, drama_level=plant.drama_level,
            status=status, updated_at=plant.updated_at, notification_enabled=plant.notification_enabled,
        )


class EventResponse(BaseModel):
    id: int
    type: EventType
    old_value: int | None
    new_value: int | None
    message: str | None
    created_at: datetime

    @classmethod
    def from_event(cls, event: Event) -> "EventResponse":
        return cls(
            id=event.id, type=event.type, old_value=event.old_value, new_value=event.new_value,
            message=event.message, created_at=event.created_at,
        )
