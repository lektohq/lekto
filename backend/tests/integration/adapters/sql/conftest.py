"""Postgres for the SQL adapter tests: a database of its own per test session, migrated once
with the real migrations and emptied before every test. Skips if Postgres is not configured or
not reachable; the CI checks that the Postgres run did not skip."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import text

from lekto.adapters.outbound.sql import Database
from lekto.adapters.outbound.sql.tables import metadata
from lekto.composition.settings import Settings
from tests.integration.services import (
    create_database,
    drop_database,
    new_database,
    new_database_name,
    postgres,
)
from tests.sql_fixtures import event_bus_factory, uow_factory, wakeup_factory

__all__ = ["event_bus_factory", "uow_factory", "wakeup_factory"]


@pytest.fixture(scope="session")
def test_database_name(postgres_settings: Settings) -> Iterator[str]:
    name = new_database_name(postgres_settings)
    try:
        asyncio.run(create_database(postgres_settings, name, migrated=True))
        yield name
    finally:
        asyncio.run(drop_database(postgres_settings, name))


@pytest.fixture
async def database(postgres_settings: Settings, test_database_name: str) -> AsyncIterator[Database]:
    database = postgres(postgres_settings, test_database_name)
    names = ", ".join(table.name for table in metadata.sorted_tables)
    async with database.engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    yield database
    await database.dispose()


@pytest.fixture
async def empty_database(postgres_settings: Settings) -> AsyncIterator[Database]:
    async with new_database(postgres_settings) as database:
        yield database


@pytest.fixture
async def model_database(postgres_settings: Settings) -> AsyncIterator[Database]:
    async with new_database(postgres_settings) as database:
        yield database
