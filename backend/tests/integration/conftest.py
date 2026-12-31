import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from lekto.adapters.outbound.sql import Database, migrate
from lekto.composition.settings import Settings, load_settings
from lekto.core.ports.object_store import ObjectStore
from tests import probes
from tests.builders import SECRET_KEY, TRUSTED_PROXY
from tests.integration.services import (
    folder_store,
    new_database,
    s3_test_store,
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    """The configuration from the environment: in the devcontainer, the compose services. Test
    values fill in the secret key and the trusted proxies the API requires."""
    os.environ.setdefault("LEKTO_SECRET_KEY", SECRET_KEY)
    os.environ.setdefault("LEKTO_API_FORWARDED_ALLOW_IPS", TRUSTED_PROXY)
    return load_settings()


# The services: each fixture is the one place that skips a test when its service is not
# configured or does not answer. The CI checks that nothing skipped.


@pytest.fixture(scope="session")
def postgres_settings(settings: Settings) -> Settings:
    if settings.db_type != "postgres" or settings.db_host is None:
        pytest.skip("LEKTO_DB_TYPE is not postgres")
    if not probes.postgres_answers(settings.db_host, settings.db_port):
        pytest.skip(f"Postgres not reachable at {settings.db_host}:{settings.db_port}")
    return settings


@pytest.fixture(scope="session")
def s3_settings(settings: Settings) -> Settings:
    if settings.storage_type != "s3" or settings.storage_s3_endpoint_url is None:
        pytest.skip("LEKTO_STORAGE_TYPE is not s3")
    if probes.http_status(str(settings.storage_s3_endpoint_url)) is None:
        pytest.skip(f"S3 endpoint not reachable at {settings.storage_s3_endpoint_url}")
    return settings


@pytest.fixture(scope="session")
def meilisearch_settings(settings: Settings) -> Settings:
    if settings.meilisearch_url is None:
        pytest.skip("LEKTO_MEILISEARCH_URL is not set")
    if probes.meilisearch_health(str(settings.meilisearch_url)) is None:
        pytest.skip(f"Meilisearch not reachable at {settings.meilisearch_url}")
    return settings


@pytest.fixture(scope="session")
def greenmail() -> tuple[str, int, str]:
    """GreenMail's IMAP host and port and the base URL of its API (`TEST_IMAP_URL`,
    `TEST_GREENMAIL_URL`)."""
    imap_url, api_url = os.environ.get("TEST_IMAP_URL"), os.environ.get("TEST_GREENMAIL_URL")
    if not imap_url or not api_url:
        pytest.skip("TEST_IMAP_URL or TEST_GREENMAIL_URL is not set")
    imap = urlsplit(imap_url)
    host, port = imap.hostname or "", imap.port or 143
    if not probes.imap_greeting(host, port):
        pytest.skip(f"No IMAP server at {host}:{port}")
    return host, port, api_url.rstrip("/")


# The two set-ups of the end-to-end tests: SQLite with the filesystem, Postgres with S3 (Garage).
@pytest.fixture(params=["sqlite+filesystem", "postgres+s3"])
async def stores(
    request: pytest.FixtureRequest, tmp_path: Path
) -> AsyncIterator[tuple[Database, ObjectStore]]:
    if request.param == "sqlite+filesystem":
        database = Database.sqlite(tmp_path / "lekto.db")
        await migrate(database)
        yield database, folder_store(tmp_path / "objects")
        await database.dispose()
        return
    settings: Settings = request.getfixturevalue("postgres_settings")
    s3: Settings = request.getfixturevalue("s3_settings")
    async with _postgres_and_s3(settings, s3) as made:
        yield made


@pytest.fixture
async def postgres_and_s3(
    postgres_settings: Settings, s3_settings: Settings
) -> AsyncIterator[tuple[Database, ObjectStore]]:
    """The second of the two set-ups alone."""
    async with _postgres_and_s3(postgres_settings, s3_settings) as made:
        yield made


@asynccontextmanager
async def _postgres_and_s3(
    settings: Settings, s3: Settings
) -> AsyncIterator[tuple[Database, ObjectStore]]:
    """A migrated Postgres database of its own and a store of its own on S3."""
    async with new_database(settings, migrated=True) as database, s3_test_store(s3) as store:
        yield database, store


@pytest.fixture
def object_store(stores: tuple[Database, ObjectStore]) -> ObjectStore:
    return stores[1]
