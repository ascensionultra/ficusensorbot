from datetime import datetime, timedelta

from app.domain import HEALTHY_MIN, PlantState


class AntiSpamService:
    def __init__(self, cooldown_seconds: int, *, healthy_min: int = HEALTHY_MIN) -> None:
        self.cooldown = timedelta(seconds=cooldown_seconds)
        self.healthy_min = healthy_min

    def should_notify(self, plant: PlantState, now: datetime) -> bool:
        if not plant.notification_enabled or plant.humidity >= self.healthy_min:
            return False
        if plant.last_notification_at and now - plant.last_notification_at < self.cooldown:
            return False
        return plant.last_notified_humidity != plant.humidity
