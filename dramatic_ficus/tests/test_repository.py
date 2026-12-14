import asyncio
import sqlite3

import pytest

from app.database.repository import PlantRepository
from app.domain import EventType, PlantNotFoundError, ValidationError

pytestmark = pytest.mark.asyncio


async def test_register_update_identity_preserve_state(repository, clock):
    original = await repository.register(9, 19, "Анна", None, 60, 3, clock())
    await repository.change_humidity(9, absolute=17, event_type=EventType.HUMIDITY_SET, now=clock())
    await repository.change_drama(9, 5, clock())
    await repository.record_notification(9, 17, "Пить!", clock())
    await repository.set_notification_enabled(9, False, now=clock())
    clock.advance(100)
    plant = await repository.register(9, 29, "Аня", "anna", 60, 3, clock())
    assert (plant.chat_id, plant.display_name, plant.username) == (29, "Аня", "anna")
    assert (plant.humidity, plant.drama_level, plant.notification_enabled) == (17, 5, True)
    assert (plant.last_notification_at, plant.last_notified_humidity) == (original.created_at, 17)
    assert (plant.created_at, plant.updated_at) == (original.created_at, clock())
    assert await repository.list_all() == [plant]
    assert [event.type for event in await repository.list_events(9)] == [
        EventType.NOTIFICATION_SENT, EventType.DRAMA_CHANGED, EventType.HUMIDITY_SET, EventType.REGISTERED,
    ]
    clock.advance(100)
    assert await repository.register(9, 29, "Аня", "anna", 60, 3, clock()) == plant


async def test_isolation_and_persistence(database, repository, clock):
    await repository.register(2, 20, "Б", None, 60, 3, clock())
    await repository.register(1, 10, "А", None, 60, 3, clock())
    updated = await repository.change_humidity(
        1, delta=-20, event_type=EventType.DRIED, now=clock(),
    )
    await database.close()
    await database.open()
    first, second = await PlantRepository(database).list_all()
    assert first == updated and first.humidity == 40
    assert (second.telegram_user_id, second.humidity) == (2, 60)
    assert (await repository.list_events(1, 1))[0].type is EventType.DRIED
    assert (await repository.list_events(2, 1))[0].type is EventType.REGISTERED


async def test_transaction_rolls_back_state_if_event_insert_fails(database, repository, clock):
    original = await repository.register(1, 10, "А", None, 60, 3, clock())
    async with database.transaction() as connection:
        await connection.execute(
            """CREATE TRIGGER reject_dry BEFORE INSERT ON events
            WHEN NEW.event_type = 'dried' BEGIN SELECT RAISE(ABORT, 'test'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError):
        await repository.change_humidity(1, delta=-20, event_type=EventType.DRIED, now=clock())
    assert await repository.get(1) == original
    assert len(await repository.list_events(1)) == 1


async def test_cancelled_transaction_unblocks_reader_and_rolls_back(database, repository, clock):
    await repository.register(1, 10, "А", None, 60, 3, clock())
    written = asyncio.Event()

    async def mutate():
        async with database.transaction() as connection:
            await connection.execute("UPDATE plants SET humidity = ? WHERE telegram_user_id = ?", (1, 1))
            written.set()
            await asyncio.Future()

    task = asyncio.create_task(mutate())
    await asyncio.wait_for(written.wait(), 1)
    reader = asyncio.create_task(repository.get(1))
    await asyncio.sleep(0)
    assert not reader.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await asyncio.wait_for(reader, 1)).humidity == 60


async def test_concurrent_deltas_no_lost_updates(repository, clock):
    await repository.register(1, 10, "А", None, 60, 3, clock())
    await asyncio.gather(*(
        repository.change_humidity(1, delta=-20, event_type=EventType.DRIED, now=clock())
        for _ in range(2)
    ))
    assert (await repository.get(1)).humidity == 20
    history = await repository.list_events(1, 2)
    assert [(event.old_value, event.new_value) for event in history] == [(40, 20), (60, 40)]
    assert history[0].id > history[1].id


async def test_no_op_invalid_inputs_and_unknown_user(repository, clock):
    plant = await repository.register(1, 10, "А", None, 60, 3, clock())
    clock.advance(100)
    assert await repository.change_drama(1, 3, clock()) == plant
    assert await repository.change_humidity(
        1, absolute=60, event_type=EventType.HUMIDITY_SET, now=clock(),
    ) == plant
    assert len(await repository.list_events(1, 100)) == 1
    for limit in (0, 101, True, "2"):
        with pytest.raises(ValidationError):
            await repository.list_events(1, limit)
    with pytest.raises(ValidationError):
        await repository.change_humidity(1, absolute=20, delta=0, event_type=EventType.DRIED, now=clock())
    assert await repository.get(999) is None
    with pytest.raises(PlantNotFoundError):
        await repository.list_events(999)
    with pytest.raises(PlantNotFoundError):
        await repository.change_humidity(999, delta=-20, event_type=EventType.DRIED, now=clock())
