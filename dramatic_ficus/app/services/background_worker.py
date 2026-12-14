import asyncio
import logging

from app.config import Settings
from app.services.notification_service import NotificationService
from app.services.plant_service import PlantService

logger = logging.getLogger(__name__)


class BackgroundWorker:
    def __init__(
        self, plant_service: PlantService, notification_service: NotificationService, settings: Settings,
    ) -> None:
        self.plant_service = plant_service
        self.notification_service = notification_service
        self.settings = settings

    async def run_drying(self) -> None:
        while True:
            await asyncio.sleep(self.settings.drying_interval_seconds)
            try:
                await self.plant_service.dry_all()
            except Exception:
                logger.exception("Ошибка цикла естественного высыхания")

    async def run_notifications(self) -> None:
        while True:
            try:
                await self.notification_service.check_all()
            except Exception as error:
                logger.error("Ошибка цикла уведомлений (%s)", type(error).__name__)
            await asyncio.sleep(self.settings.check_interval_seconds)
