"""`LEKTO_DB_SSL_MODE` reaches the connections: the Postgres of the devcontainer and CI speaks
no TLS, so a mode that does not insist connects and one that does is refused."""

import pytest
from sqlalchemy import text

from lekto.composition.database import tls_of
from lekto.composition.settings import Settings
from tests.integration.services import postgres


@pytest.mark.parametrize("mode", ["disable", "prefer"])
async def test_a_mode_that_does_not_insist_connects(postgres_settings: Settings, mode: str) -> None:
    database = postgres(postgres_settings, tls=tls_of(mode, None))
    try:
        async with database.engine.connect() as connection:
            assert (await connection.execute(text("SELECT 1"))).scalar() == 1
        listener = await database.connect_raw()
        await listener.close()
    finally:
        await database.dispose()


@pytest.mark.parametrize("mode", ["require", "verify-full"])
async def test_a_mode_that_insists_is_refused_without_tls(
    postgres_settings: Settings, mode: str
) -> None:
    database = postgres(postgres_settings, tls=tls_of(mode, None))
    try:
        with pytest.raises(Exception, match=r"(?i)ssl|tls"):
            async with database.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        with pytest.raises(Exception, match=r"(?i)ssl|tls"):
            await database.connect_raw()
    finally:
        await database.dispose()
