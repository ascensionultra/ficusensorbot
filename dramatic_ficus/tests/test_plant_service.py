import pytest

from app.domain import EventType, PlantNotFoundError, ValidationError

pytestmark = pytest.mark.asyncio


async def test_clamping_and_validation(plants):
    await plants.register_user(1, 10, "А")
    await plants.set_humidity(1, 95)
    assert (await plants.water(1)).humidity == 100
    with pytest.raises(ValidationError):
        await plants.set_humidity(1, 101)
    await plants.set_humidity(1, 5)
    assert (await plants.dry(1)).humidity == 0
    assert [event.type for event in await plants.get_history(1)] == [
        EventType.DRIED, EventType.HUMIDITY_SET, EventType.WATERED, EventType.HUMIDITY_SET, EventType.REGISTERED,
    ]


async def test_dry_all_drama_and_dry_floor(plants):
    await plants.register_user(1, 10, "А")
    await plants.register_user(2, 20, "Б")
    await plants.set_humidity(2, 0)
    assert (await plants.set_drama(1, 5)).humidity == 60
    await plants.dry_all()
    assert [(plant.humidity, plant.drama_level) for plant in await plants.list_plants()] == [(59, 5), (0, 3)]
    assert (await plants.get_history(1, 1))[0].type is EventType.NATURAL_DRYING
    assert (await plants.get_history(2, 1))[0].type is EventType.HUMIDITY_SET


async def test_recovery_resets_marker_but_keeps_time(plants, clock):
    await plants.register_user(1, 10, "А")
    await plants.set_humidity(1, 20)
    await plants.mark_notification_sent(1, 20, "Пить!")
    clock.advance(2)
    recovered = await plants.water(1)
    assert recovered.last_notified_humidity is None
    assert recovered.last_notification_at < recovered.updated_at
    with pytest.raises(PlantNotFoundError):
        await plants.get_plant(2)
