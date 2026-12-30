"""Fixtures of every unit test: a clean environment, the logging as it was, the CI held to
what the test reads outside `backend/`, and a migrated SQLite file to copy.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import asyncio
import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from lekto.adapters.outbound.sql import Database, migrate
from tests.builders import SECRET_KEY, TRUSTED_PROXY
from tests.ci_files import OutsideReads, held_to_the_ci
from tests.repository import BACKEND

NOT_ROOT = 1000

outside_reads = OutsideReads()
outside_reads.start()


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The process environment (devcontainer, CI) must not leak into unit tests."""
    for name in list(os.environ):
        if name.upper().startswith("LEKTO_"):
            monkeypatch.delenv(name)
    # Required for the API; tests that check the requirement remove it.
    monkeypatch.setenv("LEKTO_SECRET_KEY", SECRET_KEY)
    monkeypatch.setenv("LEKTO_API_FORWARDED_ALLOW_IPS", TRUSTED_PROXY)
    # Whoever runs pytest, `lekto` runs as a user here; the test of the check for root sets
    # the uid itself.
    monkeypatch.delenv("PUID", raising=False)
    monkeypatch.setattr(os, "geteuid", lambda: NOT_ROOT)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:], root.level = handlers, level
    structlog.reset_defaults()


@pytest.fixture(autouse=True)
def run_by_the_ci(request: pytest.FixtureRequest) -> Iterator[OutsideReads]:
    """A test that reads a file outside `backend/` runs in the CI when that file changes."""
    yield from held_to_the_ci(request.path.relative_to(BACKEND).as_posix(), outside_reads)


@pytest.fixture(scope="session")
def sqlite_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A database file migrated once with the real migrations; tests work on copies."""
    path = tmp_path_factory.mktemp("sqlite") / "template.db"

    async def create() -> None:
        database = Database.sqlite(path)
        try:
            await migrate(database)
        finally:
            await database.dispose()

    asyncio.run(create())
    return path
