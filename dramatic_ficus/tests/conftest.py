from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.config import PROJECT_ROOT, Settings
from app.database.database import Database
from app.database.repository import PlantRepository
from app.services.plant_service import PlantService


@dataclass
class FakeClock:
    now: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []
        self.attempted: list[int] = []
        self.errors: dict[int, Exception] = {}

    async def send(self, chat_id: int, text: str) -> None:
        self.attempted.append(chat_id)
        if chat_id in self.errors:
            raise self.errors[chat_id]
        self.sent.append((chat_id, text))


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def notifier():
    return FakeNotifier()


@pytest.fixture
def settings(tmp_path):
    return Settings("", tmp_path / "runtime" / "test.db", PROJECT_ROOT / "app/data/drama_pool.json")


@pytest_asyncio.fixture
async def database(settings):
    db = Database(settings.db_path)
    await db.open()
    try:
        yield db
    finally:
        await db.close()


@pytest.fixture
def repository(database):
    return PlantRepository(database)


@pytest.fixture
def plants(repository, settings, clock):
    return PlantService(repository, settings, clock)
