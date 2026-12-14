import asyncio
import json
from dataclasses import replace
from datetime import timedelta

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage

from app.database.repository import PlantRepository
from app.domain import EventType
from app.services.anti_spam_service import AntiSpamService
from app.services.drama_service import DramaService
from app.services.notification_service import NotificationService
from app.services.plant_service import PlantService

pytestmark = pytest.mark.asyncio


@pytest.fixture
def notifications(plants, settings, notifier, clock):
    drama = DramaService(settings.drama_pool_path)
    drama.load()
    return NotificationService(plants, drama, AntiSpamService(60), notifier, clock)


async def test_antispam_boundaries(plants, clock):
    healthy = await plants.register_user(1, 10, "А")
    anti = AntiSpamService(60)
    now = clock()
    dry = replace(healthy, humidity=39)
    assert not anti.should_notify(healthy, now)
    assert not anti.should_notify(replace(dry, notification_enabled=False), now)
    assert anti.should_notify(dry, now)
    assert not anti.should_notify(replace(dry, last_notified_humidity=39), now)
    assert not anti.should_notify(
        replace(dry, last_notification_at=now - timedelta(seconds=59), last_notified_humidity=38), now,
    )
    assert anti.should_notify(
        replace(dry, last_notification_at=now - timedelta(seconds=60), last_notified_humidity=38), now,
    )


async def test_success_healthy_suppression_drama_and_new_delivery(plants, notifications, notifier, clock):
    await plants.register_user(1, 10, "А")
    await plants.register_user(2, 20, "Б")
    await plants.set_humidity(1, 15)
    await notifications.check_all()
    assert [chat for chat, _ in notifier.sent] == [10]
    text = notifier.sent[0][1]
    assert text.startswith("🌱 Фикус — влажность: 15%\n")
    recorded = (await plants.get_history(1, 1))[0]
    assert (recorded.type, recorded.new_value, recorded.message) == (EventType.NOTIFICATION_SENT, 15, text)
    assert (await plants.get_plant(1)).last_notified_humidity == 15
    await plants.set_drama(1, 5)
    clock.advance(60)
    await notifications.check_all()
    assert len(notifier.sent) == 1

    await plants.set_humidity(1, 10)
    await notifications.check_all()
    assert len(notifier.sent) == 2
    pool = json.loads(notifications.drama_service.pool_path.read_text(encoding="utf-8"))
    assert notifier.sent[-1][1].split("\n", 1)[1] in pool["critical"]["5"]

    await plants.set_humidity(1, 40)
    await plants.set_humidity(1, 10)
    await notifications.check_all()
    assert len(notifier.sent) == 2
    clock.advance(60)
    await notifications.check_all()
    assert len(notifier.sent) == 3


async def test_persisted_suppression_after_restart(database, settings, plants, notifications, notifier, clock):
    await plants.register_user(1, 10, "А")
    await plants.set_humidity(1, 25)
    await notifications.check_all()
    clock.advance(1000)
    await database.close()
    await database.open()
    resumed = NotificationService(
        PlantService(PlantRepository(database), settings, clock), notifications.drama_service,
        AntiSpamService(60), notifier, clock,
    )
    await resumed.check_all()
    assert len(notifier.sent) == 1


@pytest.mark.parametrize("wait", [30, 43])
async def test_failures_backoff_and_isolation(plants, notifications, notifier, clock, wait):
    for user in (1, 2):
        await plants.register_user(user, user * 10, str(user))
        await plants.set_humidity(user, 12)
    method = SendMessage(chat_id=10, text="Пить!")
    notifier.errors[10] = (
        TelegramNetworkError(method=method, message="test") if wait == 30
        else TelegramRetryAfter(method=method, message="test", retry_after=wait)
    )
    await notifications.check_all()
    assert notifier.attempted == [10, 20]
    assert [chat for chat, _ in notifier.sent] == [20]
    assert (await plants.get_plant(1)).last_notification_at is None
    assert (await plants.get_history(1, 1))[0].type is EventType.HUMIDITY_SET
    del notifier.errors[10]
    clock.advance(wait - 1)
    await notifications.check_all()
    assert notifier.attempted == [10, 20]
    clock.advance(1)
    await notifications.check_all()
    assert [chat for chat, _ in notifier.sent] == [20, 10]


async def test_blocked_user_can_resume_with_start(plants, notifications, notifier):
    await plants.register_user(1, 10, "А")
    await plants.set_humidity(1, 19)
    notifier.errors[10] = TelegramForbiddenError(method=SendMessage(chat_id=10, text="Пить!"), message="test")
    await notifications.check_all()
    assert not (await plants.get_plant(1)).notification_enabled
    assert (await plants.get_plant(1)).last_notification_at is None
    del notifier.errors[10]
    await notifications.check_all()
    assert notifier.attempted == [10]
    await plants.register_user(1, 10, "А")
    await notifications.check_all()
    assert notifier.attempted == [10, 10]
    assert len(notifier.sent) == 1


async def test_db_is_free_during_send_and_recovery_clears_marker(plants, notifications):
    await plants.register_user(1, 10, "А")
    await plants.set_humidity(1, 12)

    class RecoverDuringSend:
        async def send(self, chat_id, text):
            await plants.set_humidity(1, 65)

    notifications.notifier = RecoverDuringSend()
    await asyncio.wait_for(notifications.check_all(), 1)
    plant = await plants.get_plant(1)
    assert plant.humidity == 65 and plant.last_notified_humidity is None
    assert plant.last_notification_at is not None
    assert (await plants.get_history(1, 1))[0].new_value == 12
