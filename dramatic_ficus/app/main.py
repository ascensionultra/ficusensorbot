import asyncio
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import AsyncExitStack, contextmanager
from socket import socket

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.utils.token import TokenValidationError

from app.bot.handlers import create_router
from app.bot.notifier import TelegramNotifier
from app.config import Settings
from app.database.database import Database
from app.database.repository import PlantRepository
from app.services.anti_spam_service import AntiSpamService
from app.services.background_worker import BackgroundWorker
from app.services.drama_service import DramaService
from app.services.notification_service import NotificationService
from app.services.plant_service import PlantService
from app.web.routes import create_web_app

logger = logging.getLogger(__name__)


class TokenSafeFormatter(logging.Formatter):
    def __init__(self, token: str) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s — %(message)s")
        self.token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self.token, "[скрыто]")


class LocalServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield

    async def startup(self, sockets: list[socket] | None = None) -> None:
        try:
            await super().startup(sockets=sockets)
        except SystemExit as error:
            raise RuntimeError(f"Не удалось открыть порт {self.config.port}. Проверьте PORT в .env") from error
        if self.started:
            if self.should_exit:
                await self.shutdown(sockets=sockets)
            else:
                logger.info("Панель доступна по адресу http://127.0.0.1:%s", self.config.port)


async def _run_components(
    server: LocalServer, dispatcher: Dispatcher, bot: Bot, worker: BackgroundWorker,
) -> None:
    tasks = {
        "веб-панель": asyncio.create_task(server.serve(), name="веб-панель"),
        "Telegram": asyncio.create_task(dispatcher.start_polling(
            bot, allowed_updates=dispatcher.resolve_used_update_types(), handle_signals=False,
            close_bot_session=False, handle_as_tasks=False, polling_timeout=5,
        ), name="Telegram"),
        "высыхание": asyncio.create_task(worker.run_drying(), name="высыхание"),
        "уведомления": asyncio.create_task(worker.run_notifications(), name="уведомления"),
    }
    try:
        done, _ = await asyncio.wait(tasks.values(), return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            error = task.exception()
            if error is not None:
                raise RuntimeError(f"Компонент «{task.get_name()}» завершился с ошибкой. {error}") from error
        names = ", ".join(sorted(task.get_name() for task in done))
        raise RuntimeError(f"Неожиданно завершились компоненты приложения: {names}")
    finally:
        server.should_exit = True
        tasks["высыхание"].cancel()
        tasks["уведомления"].cancel()
        try:
            if not tasks["Telegram"].done():
                try:
                    await asyncio.wait_for(dispatcher.stop_polling(), timeout=6)
                except (RuntimeError, TimeoutError):
                    tasks["Telegram"].cancel()
            await asyncio.wait((tasks["веб-панель"],), timeout=4)
        finally:
            for task in tasks.values():
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)


async def main() -> None:
    settings = Settings.from_env()
    handler = logging.StreamHandler()
    handler.setFormatter(TokenSafeFormatter(settings.bot_token))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    async with AsyncExitStack() as cleanup:
        database = Database(settings.db_path)
        try:
            await database.open()
        except (sqlite3.Error, OSError):
            raise RuntimeError(f"Не удалось открыть SQLite. Проверьте путь и права записи: {settings.db_path}") from None
        cleanup.push_async_callback(database.close)
        plant_service = PlantService(PlantRepository(database, healthy_min=settings.healthy_min), settings)
        drama_service = DramaService(settings.drama_pool_path)
        drama_service.load()
        anti_spam = AntiSpamService(settings.notification_cooldown_seconds, healthy_min=settings.healthy_min)
        try:
            bot = Bot(settings.bot_token)
        except TokenValidationError:
            raise ValueError("Неверный формат BOT_TOKEN. Проверьте токен в .env") from None
        cleanup.push_async_callback(bot.session.close)
        dispatcher = Dispatcher()
        dispatcher.include_router(create_router(plant_service))
        notifications = NotificationService(plant_service, drama_service, anti_spam, TelegramNotifier(bot))
        worker = BackgroundWorker(plant_service, notifications, settings)
        app = create_web_app(plant_service, settings)
        server = LocalServer(uvicorn.Config(
            app, host=settings.host, port=settings.port, workers=1, reload=False,
            log_config=None, access_log=False, timeout_graceful_shutdown=3,
        ))
        try:
            async with asyncio.timeout(12):
                await bot.me()
        except TelegramUnauthorizedError:
            raise ValueError("Telegram отклонил BOT_TOKEN. Проверьте токен в .env") from None
        except (TelegramAPIError, TimeoutError):
            raise RuntimeError("Не удалось подключиться к Telegram. Проверьте интернет и доступ к API") from None
        await _run_components(server, dispatcher, bot, worker)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Приложение остановлено")
    except (ValueError, RuntimeError, OSError) as error:
        # Component exceptions are already phrased for the operator.
        if logging.getLogger().handlers:
            logger.error("%s", error)
        else:
            print(f"Ошибка запуска. {error}")
        raise SystemExit(1) from None
