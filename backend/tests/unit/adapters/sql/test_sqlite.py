"""The SQL adapters on SQLite pass every contract suite and the SQL suites.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import asyncio
import importlib
import pkgutil
from decimal import Decimal
from types import ModuleType

import pytest
from sqlalchemy import text

from lekto.adapters.outbound import sql as sql_package
from lekto.adapters.outbound.sql import Database, SqlUnitOfWorkFactory
from lekto.adapters.outbound.sql import database as sql_database
from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import NOW
from tests.contracts.cascades import AddedAgainContract, CascadeContract
from tests.contracts.date_events import DateEventMarkRepositoryContract
from tests.contracts.event_bus import EventBusContract
from tests.contracts.identity import IdentityRepositoriesContract
from tests.contracts.inbox import InboxRepositoryContract
from tests.contracts.intake_channel import (
    FolderIntakeChannelContract,
    MailIntakeChannelContract,
)
from tests.contracts.intake_folders import (
    FolderRecordRepositoryContract,
    FolderRuleRepositoryContract,
    FolderSightingRepositoryContract,
    IntakeFolderRepositoryContract,
)
from tests.contracts.job_queue import JobQueueContract
from tests.contracts.lenses import LensRepositoryContract
from tests.contracts.mail_records import (
    MailOriginRepositoryContract,
    MailRecordRepositoryContract,
    MailRuleRepositoryContract,
)
from tests.contracts.mailboxes import MailboxRepositoryContract
from tests.contracts.processing_facts import ProcessingFactsContract
from tests.contracts.push import PushDeviceRepositoryContract, PushPreferencesRepositoryContract
from tests.contracts.rules import RuleRepositoriesContract
from tests.contracts.tasks import TaskRepositoryContract
from tests.contracts.unit_of_work import UnitOfWorkContract, owner_with_space
from tests.contracts.wakeup import WakeupContract
from tests.contracts.webhooks import WebhookRepositoryContract
from tests.sql_suite import MigrationSuite, SqlAdapterSuite


class TestSqliteUnitOfWork(UnitOfWorkContract):
    pass


class TestSqliteCascades(CascadeContract):
    pass


class TestSqliteAddedAgain(AddedAgainContract):
    pass


class TestSqliteInboxRepository(InboxRepositoryContract):
    pass


class TestSqliteProcessingFacts(ProcessingFactsContract):
    pass


class TestSqliteJobQueue(JobQueueContract):
    pass


class TestSqliteRuleRepositories(RuleRepositoriesContract):
    pass


class TestSqliteDateEventMarkRepository(DateEventMarkRepositoryContract):
    pass


class TestSqliteWebhookRepository(WebhookRepositoryContract):
    pass


class TestSqliteTaskRepository(TaskRepositoryContract):
    pass


class TestSqliteLensRepository(LensRepositoryContract):
    pass


class TestSqliteMailIntakeChannel(MailIntakeChannelContract):
    pass


class TestSqliteFolderIntakeChannel(FolderIntakeChannelContract):
    pass


class TestSqliteMailboxRepository(MailboxRepositoryContract):
    pass


class TestSqliteMailRecordRepository(MailRecordRepositoryContract):
    pass


class TestSqliteMailOriginRepository(MailOriginRepositoryContract):
    pass


class TestSqliteMailRuleRepository(MailRuleRepositoryContract):
    pass


class TestSqliteIntakeFolderRepository(IntakeFolderRepositoryContract):
    pass


class TestSqliteFolderRuleRepository(FolderRuleRepositoryContract):
    pass


class TestSqliteFolderRecordRepository(FolderRecordRepositoryContract):
    pass


class TestSqliteFolderSightingRepository(FolderSightingRepositoryContract):
    pass


class TestSqliteIdentityRepositories(IdentityRepositoriesContract):
    pass


class TestSqliteEventBus(EventBusContract):
    pass


class TestSqliteWakeup(WakeupContract):
    pass


class TestSqliteAdapter(SqlAdapterSuite):
    pass


class TestSqliteMigrations(MigrationSuite):
    pass


async def test_connections_use_wal_and_foreign_keys(database: Database) -> None:
    async with database.reading() as connection:
        assert (await connection.exec_driver_sql("PRAGMA journal_mode")).scalar() == "wal"
        assert (await connection.exec_driver_sql("PRAGMA foreign_keys")).scalar() == 1
        assert (await connection.exec_driver_sql("PRAGMA busy_timeout")).scalar() == 15000


async def test_decimals_and_timestamps_are_stored_as_exact_text(
    database: Database, uow_factory: UnitOfWorkFactory
) -> None:
    """SQLite has no decimal or timezone types: decimals are their exact text, timestamps UTC
    text of fixed width (so text order is time order)."""
    owner, space = await owner_with_space(uow_factory)
    amount = FieldDefinition.create(name="a", data_type=FieldType.AMOUNT, now=NOW)
    document = builders.document(owner, space)
    document.apply_changes(
        DocumentChanges(fields={amount.id: Money(Decimal("-12.30"), "CHF")}),
        {amount.id: amount},
        NOW,
    )
    async with uow_factory() as uow:
        await uow.fields.add(amount)
        await uow.documents.add(document)
        await uow.commit()
    async with database.reading() as connection:
        value = await connection.execute(
            text("SELECT value_decimal, typeof(value_decimal) FROM document_fields")
        )
        created = await connection.execute(text("SELECT created_at FROM documents"))
        assert tuple(value.one()) == ("-12.30", "text")
        assert created.scalar() == "2026-10-06 12:00:00.000000"


async def test_a_second_writing_unit_in_the_same_task_fails_at_once(
    uow_factory: UnitOfWorkFactory,
) -> None:
    """It does not wait for its own write lock."""
    async with uow_factory() as outer:
        await outer.users.add(builders.user("outer"))
        async with uow_factory() as inner:
            await inner.users.find_by_username("outer")  # reading is fine
            with pytest.raises(RuntimeError, match="already has an open write transaction"):
                await inner.users.add(builders.user("inner"))
        await outer.commit()

    async with uow_factory() as after:  # the lock was released with the commit
        await after.users.add(builders.user("after"))
        await after.commit()


async def test_other_tasks_wait_for_the_writer(uow_factory: UnitOfWorkFactory) -> None:
    order: list[str] = []
    writing = asyncio.Event()

    async def write(name: str, hold: float) -> None:
        async with uow_factory() as uow:
            await uow.users.add(builders.user(name))
            order.append(f"{name} writes")
            writing.set()
            await asyncio.sleep(hold)
            await uow.commit()
            order.append(f"{name} committed")

    first = asyncio.create_task(write("first", 0.2))
    await writing.wait()  # the first holds the write lock
    await write("second", 0)
    await first
    assert order == ["first writes", "first committed", "second writes", "second committed"]


async def test_a_failed_unit_releases_the_task(uow_factory: UnitOfWorkFactory) -> None:
    with pytest.raises(ValueError, match="boom"):
        async with uow_factory() as uow:
            await uow.users.add(builders.user("a"))
            raise ValueError("boom")
    async with uow_factory() as uow:
        await uow.users.add(builders.user("b"))
        await uow.commit()


async def test_a_writer_held_up_past_the_busy_timeout_meets_a_concurrent_change(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process holds the write lock past the busy timeout: a ConcurrencyError, not the
    driver's OperationalError."""
    assert database.sqlite_path is not None
    short = (*sql_database._SQLITE_PRAGMAS[:-1], "PRAGMA busy_timeout=50")
    monkeypatch.setattr(sql_database, "_SQLITE_PRAGMAS", short)
    other, late = Database.sqlite(database.sqlite_path), Database.sqlite(database.sqlite_path)
    try:
        async with other.engine.connect() as holder:
            await holder.exec_driver_sql("BEGIN IMMEDIATE")  # as another process would
            with pytest.raises(ConcurrencyError):
                async with SqlUnitOfWorkFactory(late)() as uow:
                    await uow.users.add(builders.user("late"))
            await holder.rollback()
        async with SqlUnitOfWorkFactory(late)() as uow:  # the lock is free again
            await uow.users.add(builders.user("late"))
            await uow.commit()
    finally:
        await other.dispose()
        await late.dispose()


MODULES_WITH_KEYS_PER_QUERY = 7
"""Fewer modules than this holding `KEYS_PER_QUERY`, and the search reads the wrong package."""


def _modules_with_keys_per_query() -> list[ModuleType]:
    """Every module below `lekto.adapters.outbound.sql` that holds `KEYS_PER_QUERY`."""
    modules = [
        importlib.import_module(info.name)
        for info in pkgutil.walk_packages(sql_package.__path__, f"{sql_package.__name__}.")
        if ".migrations" not in info.name  # the revisions run only under Alembic
    ]
    holders = [module for module in modules if "KEYS_PER_QUERY" in vars(module)]
    assert len(holders) >= MODULES_WITH_KEYS_PER_QUERY, [module.__name__ for module in holders]
    return holders


@pytest.fixture
def one_key_per_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every query that takes its keys a few at a time takes one: two keys run the second
    round."""
    for module in _modules_with_keys_per_query():
        monkeypatch.setattr(module, "KEYS_PER_QUERY", 1)


@pytest.mark.usefixtures("one_key_per_query")
def test_every_module_with_keys_per_query_takes_one_key() -> None:
    assert {
        module.__name__: module.KEYS_PER_QUERY for module in _modules_with_keys_per_query()
    } == {module.__name__: 1 for module in _modules_with_keys_per_query()}


@pytest.mark.usefixtures("one_key_per_query")
class TestSqliteUnitOfWorkOneKeyPerQuery(UnitOfWorkContract):
    pass


@pytest.mark.usefixtures("one_key_per_query")
class TestSqliteInboxOneKeyPerQuery(InboxRepositoryContract):
    pass


@pytest.mark.usefixtures("one_key_per_query")
class TestSqliteAdapterOneKeyPerQuery(SqlAdapterSuite):
    pass


@pytest.mark.usefixtures("one_key_per_query")
class TestSqliteRuleRepositoriesOneKeyPerQuery(RuleRepositoriesContract):
    pass


@pytest.mark.usefixtures("one_key_per_query")
class TestSqliteDateEventMarksOneKeyPerQuery(DateEventMarkRepositoryContract):
    pass


class TestSqlitePushDevices(PushDeviceRepositoryContract):
    pass


class TestSqlitePushPreferences(PushPreferencesRepositoryContract):
    pass
