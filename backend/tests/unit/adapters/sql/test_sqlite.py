"""The SQL adapters on SQLite pass every contract suite and the SQL suites.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import ast
import asyncio
import importlib
import inspect
import pkgutil
import re
from collections.abc import Awaitable, Callable
from decimal import Decimal
from types import ModuleType

import pytest
from sqlalchemy import event, text

from lekto.adapters.outbound import sql as sql_package
from lekto.adapters.outbound.sql import Database, SqlUnitOfWork, SqlUnitOfWorkFactory
from lekto.adapters.outbound.sql import database as sql_database
from lekto.adapters.outbound.sql import repositories as sql_repositories
from lekto.adapters.outbound.sql import tables as t
from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.fields import FieldType, Money
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import ApiTokenId, DocumentId, RuleId, TagId, new_id
from lekto.core.ports.repository import DateEventMark, DateSource
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import NOW
from tests.contracts.cascades import AddedAgainContract, CascadeContract
from tests.contracts.date_events import DateEventMarkRepositoryContract
from tests.contracts.event_bus import EventBusContract
from tests.contracts.identity import IdentityRepositoriesContract
from tests.contracts.inbox import Inbox, InboxRepositoryContract, inbox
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
from tests.contracts.rules import RuleRepositoriesContract, global_rule, simple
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
    amount = builders.field("a", FieldType.AMOUNT)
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


SQL_MODULES = 20
"""Fewer modules than this below the adapter's package, and the search reads the wrong one."""


def _sql_modules() -> list[ModuleType]:
    """Every module below `lekto.adapters.outbound.sql`."""
    modules = [
        importlib.import_module(info.name)
        for info in pkgutil.walk_packages(sql_package.__path__, f"{sql_package.__name__}.")
        if ".migrations" not in info.name  # the revisions run only under Alembic
    ]
    assert len(modules) >= SQL_MODULES, [module.__name__ for module in modules]
    return modules


def _chunked_queries() -> set[str]:
    """`module.function` of every function below the adapter that calls `chunks`."""
    return {
        f"{module.__name__.rsplit('.', 1)[1]}.{function.name}"
        for module in _sql_modules()
        for function in ast.walk(ast.parse(inspect.getsource(module)))
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for call in ast.walk(function)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "chunks"
    }


@pytest.fixture
def one_key_per_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every query that takes its keys a few at a time (`chunks`) takes one: two keys run the
    second round."""
    monkeypatch.setattr(sql_repositories, "KEYS_PER_QUERY", 1)


def test_only_the_helper_holds_the_number_of_keys() -> None:
    """A module of its own number would cut by hand, past the fixture."""
    holders = [module for module in _sql_modules() if "KEYS_PER_QUERY" in vars(module)]
    assert holders == [sql_repositories]


type ChunkedQuery = Callable[[SqlUnitOfWork, Inbox], Awaitable[object]]


def _two(scene: Inbox) -> list[DocumentId]:
    return [scene.documents["seen"].id, scene.documents["new_again"].id]


CHUNKED: dict[str, tuple[str, ChunkedQuery]] = {
    "repositories._children": (
        "contact_aliases",
        lambda uow, scene: uow.contacts._children(
            t.contact_aliases, "contact_id", [new_id(), new_id()]
        ),
    ),
    "documents.find_many": ("documents", lambda uow, scene: uow.documents.find_many(_two(scene))),
    "documents.count_tagged": (
        "document_tags",
        lambda uow, scene: uow.documents.count_tagged(
            {new_id(): [TagId(new_id())], new_id(): [TagId(new_id())]}, scene.owner.id
        ),
    ),
    "inbox.seen": (
        "inbox_seen",
        lambda uow, scene: uow.inbox.seen(scene.owner.id, _two(scene)),
    ),
    "inbox.mark_all_seen": (
        "inbox_seen",
        lambda uow, scene: uow.inbox.mark_all_seen(scene.owner.id, editor=scene.owner.id, at=NOW),
    ),
    "facts.of_documents": (
        "document_facts",
        lambda uow, scene: uow.document_facts.of_documents(_two(scene)),
    ),
    "facts.contacts_of": (
        "document_facts",
        lambda uow, scene: uow.document_facts.contacts_of(
            [(IdentifierKind.CUSTOMER_NUMBER, "1"), (IdentifierKind.CUSTOMER_NUMBER, "2")]
        ),
    ),
    "relations.of_documents": (
        "document_relations",
        lambda uow, scene: uow.document_relations.of_documents(_two(scene)),
    ),
    "rules.date_marks": (
        "rule_date_marks",
        lambda uow, scene: uow.rules.date_marks(RuleId(new_id()), _two(scene)),
    ),
    "date_events.add": (
        "date_event_marks",
        lambda uow, scene: uow.date_event_marks.add(
            [DateEventMark(id, DateSource(), NOW.date()) for id in _two(scene)]
        ),
    ),
    "users._entities": ("user_roles", lambda uow, scene: uow.users.list_all()),
    "rules._entities": ("rule_versions", lambda uow, scene: uow.rules.list_all()),
    "push.remove_for_tokens": (
        "push_devices",
        lambda uow, scene: uow.push_devices.remove_for_tokens(
            [ApiTokenId(new_id()), ApiTokenId(new_id())]
        ),
    ),
}
"""Each chunked query by the function that cuts: the table it reads or writes, and a call with
two keys; there are two users and two rules."""


def test_every_chunked_query_has_a_case() -> None:
    assert _chunked_queries() == set(CHUNKED)


@pytest.mark.usefixtures("one_key_per_query")
@pytest.mark.parametrize("name", CHUNKED)
async def test_every_chunked_query_runs_a_round_for_each_key(database: Database, name: str) -> None:
    table, query = CHUNKED[name]
    scene = await inbox(SqlUnitOfWorkFactory(database))
    async with SqlUnitOfWork(database) as uow:
        for rule in ("First", "Second"):
            await uow.rules.add(global_rule(scene.owner, simple(rule)))
        await uow.commit()
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    reads = re.compile(rf"(FROM|INTO) {table}\b")
    async with SqlUnitOfWork(database) as uow:
        event.listen(database.engine.sync_engine, "before_cursor_execute", record)
        await query(uow, scene)
        event.remove(database.engine.sync_engine, "before_cursor_execute", record)
    assert sum(1 for statement in statements if reads.search(statement)) == 2, statements


async def test_the_child_rows_of_more_parents_than_a_statement_takes(database: Database) -> None:
    """SQLite takes 32,766 parameters in one statement."""
    one, two = (builders.contact(name, aliases=[name[0]]) for name in ("Nord", "Sud"))
    async with SqlUnitOfWork(database) as uow:
        await uow.contacts.add(one)
        await uow.contacts.add(two)
        ids = [one.id, *(new_id() for _ in range(33_000)), two.id, one.id]
        rows = await uow.contacts._children(t.contact_aliases, "contact_id", ids)
    assert {id: [row.name for row in found] for id, found in rows.items()} == {
        one.id: ["N"],
        two.id: ["S"],
    }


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


@pytest.mark.usefixtures("one_key_per_query")
class TestSqlitePushDevicesOneKeyPerQuery(PushDeviceRepositoryContract):
    pass


class TestSqlitePushPreferences(PushPreferencesRepositoryContract):
    pass
