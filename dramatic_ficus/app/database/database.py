import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._connection: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def open(self) -> None:
        if self._connection is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        connection = aiosqlite.connect(self.path, isolation_level=None)
        try:
            await connection
            connection.row_factory = aiosqlite.Row
            await connection.execute_fetchall("PRAGMA foreign_keys = ON")
            await connection.execute_fetchall("PRAGMA busy_timeout = 5000")
            if str(self.path) != ":memory:":
                await connection.execute_fetchall("PRAGMA journal_mode = WAL")
            async with connection.executescript(schema):
                pass
        except BaseException:
            await connection.close()
            raise
        self._connection = connection

    async def close(self) -> None:
        async with self._lock:
            if self._connection is not None:
                await self._connection.close()
                self._connection = None

    @asynccontextmanager
    async def read(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self._lock:
            if self._connection is None:
                raise RuntimeError("База данных не открыта")
            yield self._connection

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self.read() as connection:
            try:
                async with connection.execute("BEGIN IMMEDIATE"):
                    pass
                yield connection
            except BaseException:
                await connection.rollback()
                raise
            else:
                try:
                    # Once queued, a SQLite commit must finish before the lock is released.
                    commit = asyncio.create_task(connection.commit())
                    await asyncio.shield(commit)
                except asyncio.CancelledError:
                    await commit
                    raise
                except BaseException:
                    await connection.rollback()
                    raise
