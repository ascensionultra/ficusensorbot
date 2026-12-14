import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.background_worker import BackgroundWorker

pytestmark = pytest.mark.asyncio


async def test_worker_first_tick_and_retry_after_error(settings, monkeypatch):
    sleeps = asyncio.Queue()
    releases = asyncio.Queue()
    fake_plant = SimpleNamespace(dry_all=AsyncMock(side_effect=[RuntimeError("test"), None]))
    fake_notify = SimpleNamespace(check_all=AsyncMock())

    async def controlled_sleep(delay):
        await sleeps.put(delay)
        await releases.get()

    monkeypatch.setattr("app.services.background_worker.asyncio", SimpleNamespace(sleep=controlled_sleep))
    worker = BackgroundWorker(fake_plant, fake_notify, settings)
    task = asyncio.create_task(worker.run_drying())
    try:
        assert await asyncio.wait_for(sleeps.get(), 1) == settings.drying_interval_seconds
        fake_plant.dry_all.assert_not_called()
        await releases.put(None)
        assert await asyncio.wait_for(sleeps.get(), 1) == settings.drying_interval_seconds
        await releases.put(None)
        assert await asyncio.wait_for(sleeps.get(), 1) == settings.drying_interval_seconds
        assert fake_plant.dry_all.await_count == 2
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_notification_starts_immediately_and_cancels(settings, monkeypatch):
    reached = asyncio.Event()
    fake_plant = SimpleNamespace(dry_all=AsyncMock())
    fake_notify = SimpleNamespace(check_all=AsyncMock())

    async def controlled_sleep(delay):
        assert delay == settings.check_interval_seconds
        reached.set()
        await asyncio.Future()

    monkeypatch.setattr("app.services.background_worker.asyncio", SimpleNamespace(sleep=controlled_sleep))
    task = asyncio.create_task(BackgroundWorker(fake_plant, fake_notify, settings).run_notifications())
    try:
        await asyncio.wait_for(reached.wait(), 1)
        fake_notify.check_all.assert_awaited_once()
        fake_plant.dry_all.assert_not_called()
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
