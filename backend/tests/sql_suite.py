"""Tests of the SQL adapter beyond the port contracts, run on SQLite and on Postgres.

Test modules subclass the suites and provide the fixtures `database` (migrated, empty),
`uow_factory`, `event_bus_factory` and, for the migration suite, `empty_database`.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, insert, inspect, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from lekto.adapters.outbound.memory import ManualClock
from lekto.adapters.outbound.sql import Database, SqlUnitOfWorkFactory, migrate, schema_state
from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.migrations import alembic_config, downgrade
from lekto.adapters.outbound.sql.migrations.versions import v0067_json_empty_as_null as v0067
from lekto.adapters.outbound.sql.migrations.versions import v0095_fewer_fact_kinds as v0095
from lekto.adapters.outbound.sql.types import UtcDateTime, json_type
from lekto.core.domain.bulk import BulkAction, BulkKind, BulkOperation
from lekto.core.domain.classification import CHECKS, FieldCheck, field_key
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.configuration import ConfigurationView
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.events import DomainEvent
from lekto.core.domain.fields import FieldDefinition, FieldType, Money, field_to_json
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.identity import (
    ApiToken,
    Credential,
    ExternalIdentity,
    KnownDevice,
    LoginMethod,
    Session,
    TokenScope,
)
from lekto.core.domain.ids import ContactId, DocumentTypeId, RuleId, UserId, WebhookId, new_id
from lekto.core.domain.intake import Fallback
from lekto.core.domain.jobs import Job
from lekto.core.domain.mail import MailAction, MailStep
from lekto.core.domain.mail_rules import (
    MailCondition,
    MailField,
    MailOperator,
    MailRule,
    MailRuleChanges,
)
from lekto.core.domain.master_data import Contact
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import NODES, Node, NodeResult, NodeRun, Outcome
from lekto.core.domain.profiles import Profile
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus
from lekto.core.domain.push import PushPreferences
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import ADMIN_RIGHTS, ROLE_RIGHTS, Actor, TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rules import ForceReview, RuleScope
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.templates import WEBHOOK_NAMES, TemplateValue, unknown_values
from lekto.core.domain.users import Role
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services.rules.running import provenance
from lekto.core.services.users import UserService
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.event_bus import EventBusFactory, Recorder, publish, received
from tests.contracts.intake_folders import a_folder
from tests.contracts.lenses import a_lens
from tests.contracts.mail_records import a_mailbox
from tests.contracts.mailboxes import a_mailbox as mailbox_with
from tests.contracts.push import a_device
from tests.contracts.rules import application, space_rule
from tests.contracts.unit_of_work import owner_with_space
from tests.contracts.webhooks import a_webhook
from tests.service_suite import ServicesOverPersistence

LEASE = timedelta(minutes=5)
DECLINED = Identifier(IdentifierKind.IBAN, "DE02120300000000202051")

SQL_SUITES = frozenset(
    {
        "AddedAgainContract",
        "CascadeContract",
        "DateEventMarkRepositoryContract",
        "EventBusContract",
        "FolderIntakeChannelContract",
        "FolderRecordRepositoryContract",
        "FolderRuleRepositoryContract",
        "FolderSightingRepositoryContract",
        "IdentityRepositoriesContract",
        "InboxRepositoryContract",
        "IntakeFolderRepositoryContract",
        "JobQueueContract",
        "LensRepositoryContract",
        "MailIntakeChannelContract",
        "MailOriginRepositoryContract",
        "MailRecordRepositoryContract",
        "MailRuleRepositoryContract",
        "MailboxRepositoryContract",
        "ProcessingFactsContract",
        "PushDeviceRepositoryContract",
        "PushPreferencesRepositoryContract",
        "RuleRepositoriesContract",
        "TaskRepositoryContract",
        "UnitOfWorkContract",
        "WakeupContract",
        "WebhookRepositoryContract",
        "SqlAdapterSuite",
        "MigrationSuite",
    }
)
"""The suites the SQL adapter runs, on SQLite (`tests/unit/adapters/sql/test_sqlite.py`) and on
Postgres (`tests/integration/adapters/sql/test_postgres.py`) alike; `test_contract_coverage`
checks that both run each."""

GOING_WITH_A_DELETED_USER = frozenset(
    {
        ("api_tokens", "user_id"),
        ("bulk_operations", "user_id"),
        ("contact_identifiers", "user_id"),
        ("credentials", "user_id"),
        ("external_identities", "user_id"),
        ("inbox_seen", "user_id"),
        ("intake_folders", "fallback_user_id"),
        ("known_devices", "user_id"),
        ("lenses", "owner_id"),
        ("mailboxes", "fallback_user_id"),
        ("push_devices", "user_id"),
        ("push_preferences", "user_id"),
        ("rule_applications", "user_id"),
        ("sessions", "user_id"),
        ("space_members", "user_id"),
        ("spaces", "personal_of"),
        ("user_aliases", "user_id"),
        ("user_declined_identifiers", "user_id"),
        ("user_identifiers", "user_id"),
        ("user_profiles", "user_id"),
        ("user_roles", "user_id"),
        ("webhooks", "owner_id"),
    }
)
"""The foreign keys on `users.id` whose rows `UserService.delete_user` removes, or empties: a
mailbox and a folder stay, without the fallback user."""

STAYING_WITH_A_DELETED_USER = {
    ("documents", "uploaded_by"): "history: who uploaded the document",
    ("document_versions", "created_by"): "history: who made the version",
    ("document_relations", "decided_by"): "history: who decided the relation",
    ("proposals", "decided_by"): "history: who rejected or created the proposal",
    ("proposal_documents", "user_id"): "who proposed the name there: its setting skips them",
}
"""The foreign keys on `users.id` whose rows stay when the user is deleted, and why."""


class SqlAdapterSuite(ServicesOverPersistence):
    """The SQL adapter's own tests, and those of services over persistence."""

    # --- types ----------------------------------------------------------------------------------

    async def test_decimals_keep_their_exact_value_and_scale(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        number = FieldDefinition.create(name="n", data_type=FieldType.NUMBER, now=NOW)
        amount = FieldDefinition.create(name="a", data_type=FieldType.AMOUNT, now=NOW)
        precise = Decimal("12345678901234567890.123456789012345678")
        money = Money(Decimal("0.10"), "EUR")
        document = builders.document(owner, space)
        document.apply_changes(
            DocumentChanges(fields={number.id: precise, amount.id: money}),
            {number.id: number, amount.id: amount},
            NOW,
        )
        async with uow_factory() as uow:
            await uow.fields.add(number)
            await uow.fields.add(amount)
            await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            stored = (await uow.documents.get(document.id)).fields
        assert str(stored[number.id]) == str(precise)
        stored_money = stored[amount.id]
        assert isinstance(stored_money, Money)
        assert str(stored_money.amount) == "0.10"  # scale kept, no binary float

    async def test_a_user_keeps_the_choice_of_the_shortcuts_of_one_key(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        user = builders.user("erika")
        async with uow_factory() as uow:
            await uow.users.add(user)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.users.get(user.id)
            assert stored.character_keys
            stored.character_keys = False
            await uow.users.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert not (await uow.users.get(user.id)).character_keys

    async def test_a_model_s_period_is_its_own_in_whatever_order_its_keys_come_back(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Postgres gives `jsonb` back with its keys sorted (`end` before `start`): the rules
        still see the period as the model's value and do not overwrite it."""
        owner, space = await owner_with_space(uow_factory)
        when = FieldDefinition.create(name="Zeitraum", data_type=FieldType.PERIOD, now=NOW)
        period = Period.month(2026, 1)
        document = builders.document(owner, space)
        document.apply_changes(DocumentChanges(fields={when.id: period}), {when.id: when}, NOW)
        check = FieldCheck(
            field=field_key(when.id),
            outcome=Outcome.OK,
            confidence=0.9,
            value=field_to_json(period),
        )
        entry = NodeRun(
            document_id=document.id,
            node=Node.FIELDS,
            run=1,
            result=NodeResult(
                outcome=Outcome.OK, model_version="model-1", output={CHECKS: [check.to_json()]}
            ),
            pipeline_version="0.1.0",
            started_at=NOW,
            duration=timedelta(0),
        )
        async with uow_factory() as uow:
            await uow.fields.add(when)
            await uow.documents.add(document)
            await uow.processing_log.append(entry)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.documents.get(document.id)
            log = await uow.processing_log.list_for(document.id)
        assert provenance(log, stored).model_values == {field_key(when.id): field_to_json(period)}

    async def test_timestamps_are_utc_with_microseconds(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        moment = datetime(2026, 3, 29, 1, 30, 15, 123456, tzinfo=UTC)
        async with uow_factory() as uow:
            id = await uow.jobs.enqueue("test", {}, run_at=moment)
            await uow.commit()
        assert id is not None
        async with uow_factory() as uow:
            job = await uow.jobs.get(id)
        assert job.run_at == moment
        assert job.run_at.tzinfo is UTC

    async def test_due_jobs_compare_as_instants(self, uow_factory: UnitOfWorkFactory) -> None:
        """Comparisons in SQL follow time, also across days, months and microseconds."""
        times = [
            datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(2027, 1, 1, tzinfo=UTC),
            datetime(2027, 1, 1, 0, 0, 0, 1, tzinfo=UTC),
        ]
        async with uow_factory() as uow:
            for moment in reversed(times):
                await uow.jobs.enqueue("test", {}, run_at=moment)
            await uow.commit()
        claimed: list[datetime] = []
        for now in times:
            async with uow_factory() as uow:
                job = await uow.jobs.claim(now=now, lease=LEASE)
                assert job is not None
                claimed.append(job.run_at)
                assert await uow.jobs.claim(now=now, lease=LEASE) is None
                await uow.commit()
        assert claimed == times

    # --- mail rules -----------------------------------------------------------------------------

    async def test_a_mail_rule_that_cannot_be_read_comes_paused(
        self, database: Database, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A stored rule whose conditions or steps cannot be read any more (a limit tightened
        without a revision) comes paused with the reason, without them, next to the readable
        rules; it takes a change only with both anew, and then reads as stored."""
        mailbox = await a_mailbox(uow_factory)
        person = UserId(new_id())
        condition = MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Rechnung")

        def rule(name: str, priority: int) -> MailRule:
            return MailRule.create(
                mailbox_id=mailbox.id,
                changes=MailRuleChanges(
                    name=name,
                    priority=priority,
                    user_id=person,
                    conditions=Group(mode="all", items=(condition,)),
                    after=(MailStep(MailAction.READ),),
                ),
                now=NOW,
            )

        bad_tree, bad_step, good = rule("Tree", 3), rule("Step", 2), rule("Good", 1)
        async with uow_factory() as uow:
            for item in (bad_tree, bad_step, good):
                await uow.mail_rules.add(item)
            await uow.commit()
        async with database.writing() as connection:
            rules = t.mail_rules
            await connection.execute(
                sa.update(rules)
                .where(rules.c.id == bad_tree.id)
                .values(conditions={"all": [{"field": "subject", "op": "nope", "value": "x"}]})
            )
            await connection.execute(
                sa.update(rules).where(rules.c.id == bad_step.id).values(steps=[{"action": "nope"}])
            )

        async with uow_factory() as uow:
            listed = await uow.mail_rules.of_mailbox(mailbox.id)
            stored = {item.name: item for item in listed}
        assert [item.name for item in listed] == ["Tree", "Step", "Good"]
        for name, place in (("Tree", "conditions.all[0]"), ("Step", "after[0]")):
            paused = stored[name]
            assert (paused.enabled, paused.conditions, paused.after) == (False, None, ())
            assert paused.disabled_reason is not None
            assert paused.disabled_reason.code is ReasonCode.MAIL_RULE_UNREADABLE
            assert place in str(paused.disabled_reason.params["detail"])
        assert stored["Good"].enabled and stored["Good"].conditions is not None

        with pytest.raises(ValidationError, match="anew"):
            stored["Tree"].change(MailRuleChanges(name="Gas"), now=NOW + HOUR)
        async with uow_factory() as uow:
            fixed = await uow.mail_rules.get(bad_tree.id)
            fixed.change(
                MailRuleChanges(conditions=None, after=(MailStep(MailAction.TRASH),)),
                now=NOW + HOUR,
            )
            await uow.mail_rules.update(fixed)
            await uow.commit()
        async with uow_factory() as uow:
            read = await uow.mail_rules.get(bad_tree.id)
        assert (read.enabled, read.disabled_reason) == (False, None)
        assert (read.conditions, read.after) == (None, (MailStep(MailAction.TRASH),))

    async def test_an_empty_json_value_is_sql_null(
        self, database: Database, uow_factory: UnitOfWorkFactory
    ) -> None:
        """What a repository writes as `None` into a JSON column is SQL NULL, which `IS NULL`
        finds (revision 0067), not the JSON `null`."""
        mailbox = await a_mailbox(uow_factory)
        rule = MailRule.create(
            mailbox_id=mailbox.id,
            changes=MailRuleChanges(name="Every", user_id=UserId(new_id())),
            now=NOW,
        )
        async with uow_factory() as uow:
            await uow.mail_rules.add(rule)
            await uow.commit()
        rules, boxes = t.mail_rules, t.mailboxes
        async with database.reading() as connection:
            found = await _read_all(
                connection,
                select(rules.c.id).where(
                    rules.c.conditions.is_(None), rules.c.disabled_reason.is_(None)
                ),
            )
            found += await _read_all(
                connection,
                select(boxes.c.id).where(
                    boxes.c.error.is_(None),
                    boxes.c.skipped.is_(None),
                    boxes.c.step_failed.is_(None),
                ),
            )
        assert found == [(rule.id,), (mailbox.id,)]

    async def test_a_lens_stored_before_the_states_leaves_out_hidden_documents(
        self, database: Database, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A lens whose filter has none of the states `hidden`, `expired`, `resubmitted` is
        read with hidden documents left out, and the others as none."""
        owner = await builders.seed_user(uow_factory)
        lens = a_lens(owner)
        async with uow_factory() as uow:
            await uow.lenses.add(lens)
            await uow.commit()
        async with database.writing() as connection:
            await connection.execute(
                sa.update(t.lenses).where(t.lenses.c.id == lens.id).values(filter={})
            )
        async with uow_factory() as uow:
            stored = (await uow.lenses.get(lens.id)).filter
        assert (stored.hidden, stored.expired, stored.resubmitted) == (False, None, None)

    # --- instance -------------------------------------------------------------------------------

    async def test_a_worker_view_of_another_shape_counts_as_none(
        self, database: Database, uow_factory: UnitOfWorkFactory
    ) -> None:
        """The view another version of the worker kept, of a shape this one does not read (a
        key missing, a value of another type, no JSON object), counts as none, without an
        error; a key more is left alone."""
        setting = {
            "name": "log_level",
            "key": "log.level",
            "section": "log",
            "role": "both",
            "secret": False,
            "default": "INFO",
            "value": "DEBUG",
            "is_set": True,
            "source": "file",
            "secret_file": None,
        }
        view = {"host": "worker-1", "version": "0.21.0", "config_file": None, "settings": [setting]}
        others: list[object] = [
            "a text",
            [view],
            {key: value for key, value in view.items() if key != "settings"},
            {**view, "version": 21},
            {**view, "settings": {"log_level": setting}},
            {**view, "settings": [{key: v for key, v in setting.items() if key != "is_set"}]},
            {**view, "settings": [{**setting, "is_set": "true"}]},
            {**view, "settings": [{**setting, "role": "admin"}]},
            {**view, "settings": [{**setting, "source": "secret"}]},
            {**view, "settings": ["log_level"]},
        ]
        async with uow_factory() as uow:
            await uow.instance.id()  # the row
            await uow.commit()

        async def kept(data: object) -> ConfigurationView | None:
            async with database.writing() as connection:
                await connection.execute(
                    sa.update(t.instance).values(
                        worker_configuration=data, worker_configuration_at=NOW
                    )
                )
            async with uow_factory() as uow:
                return await uow.instance.worker_configuration()

        for other in others:
            assert await kept(other) is None, other
        assert await kept({**view, "time_zone": 1}) is None
        more = await kept({**view, "pid": 7, "settings": [{**setting, "note": "new"}]})
        assert more is not None
        assert [one.current.value for one in more.settings] == ["DEBUG"]
        # Kept before the time zone: the worker counted in UTC.
        assert more.time_zone is None
        zoned = await kept({**view, "time_zone": "Europe/Berlin"})
        assert zoned is not None and zoned.time_zone == "Europe/Berlin"

    # --- concurrency ----------------------------------------------------------------------------

    async def test_many_workers_claim_every_job_exactly_once(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async with uow_factory() as uow:
            enqueued = {await uow.jobs.enqueue("test", {"n": n}, run_at=NOW) for n in range(30)}
            await uow.commit()

        async def worker() -> list[Job]:
            claimed: list[Job] = []
            while True:
                async with uow_factory() as uow:
                    job = await uow.jobs.claim(now=NOW, lease=LEASE)
                    await uow.commit()
                if job is None:
                    return claimed
                claimed.append(job)
                async with uow_factory() as uow:
                    await uow.jobs.complete(job, now=NOW)
                    await uow.commit()

        results = await asyncio.gather(*(worker() for _ in range(6)))
        claimed = [job.id for jobs in results for job in jobs]
        assert None not in enqueued
        assert sorted(claimed) == sorted(id for id in enqueued if id)  # each job exactly once

    async def test_concurrent_duplicate_originals_conflict_in_the_database(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Both units find no duplicate, then both add the same original: the unique index
        rejects one of them."""
        owner, space = await owner_with_space(uow_factory)
        both_checked = asyncio.Barrier(2)

        async def add() -> Document:
            document = builders.document(owner, space, content="same")
            async with uow_factory() as uow:
                assert await uow.documents.find_by_sha256(document.sha256) is None
                async with asyncio.timeout(10):
                    await both_checked.wait()
                await uow.documents.add(document)
                await uow.commit()
            return document

        results = await asyncio.gather(add(), add(), return_exceptions=True)
        assert len([r for r in results if isinstance(r, Document)]) == 1
        assert len([r for r in results if isinstance(r, ConflictError)]) == 1

    # --- events ---------------------------------------------------------------------------------

    async def test_handlers_may_write_while_dispatching(
        self, uow_factory: UnitOfWorkFactory, event_bus_factory: Callable[[], EventBus]
    ) -> None:
        """Handlers run outside of the dispatcher's transactions: on SQLite, a handler that
        writes must not wait for the write lock of its own dispatcher."""
        bus = event_bus_factory()

        async def index(event: DomainEvent) -> None:
            async with uow_factory() as uow:
                await uow.jobs.enqueue("index", {"event": str(event.id)}, run_at=NOW)
                await uow.commit()

        bus.subscribe("index", index)
        await publish(uow_factory, received(1), received(2))
        assert await bus.dispatch() == 2
        async with uow_factory() as uow:
            assert await uow.jobs.claim(now=NOW, lease=LEASE, kinds=["index"]) is not None

    async def test_events_of_unknown_type_are_skipped(
        self,
        uow_factory: UnitOfWorkFactory,
        event_bus_factory: Callable[[], EventBus],
        database: Database,
    ) -> None:
        """An event type written by a newer version is skipped, not retried forever."""
        bus = event_bus_factory()
        recorder = Recorder()
        bus.subscribe("test", recorder)
        await bus.dispatch()  # creates the subscription
        async with database.writing() as connection:
            await connection.execute(
                insert(t.outbox).values(
                    event_id=new_id(),
                    type="document.from_the_future",
                    occurred_at=NOW,
                    payload={},
                    recorded_at=datetime.now(UTC),
                )
            )
        known = received(1)
        await publish(uow_factory, known)
        assert await bus.dispatch() == 1
        assert await bus.dispatch() == 0
        assert recorder.received == [known]
        async with database.reading() as connection:
            assert (await connection.execute(select(t.event_retries))).all() == []

    async def test_failed_deliveries_are_kept_per_subscriber(
        self,
        uow_factory: UnitOfWorkFactory,
        event_bus_factory: EventBusFactory,
        database: Database,
    ) -> None:
        clock = ManualClock(NOW)
        bus = event_bus_factory(
            clock=clock, retry=replace(builders.EVENT_RETRY, delay=timedelta(seconds=10))
        )
        failing = Recorder(failures=3)
        bus.subscribe("failing", failing)
        await publish(uow_factory, received(1))
        await bus.dispatch()
        clock.advance(timedelta(seconds=10))
        await bus.dispatch()
        async with database.reading() as connection:
            rows = (await connection.execute(select(t.event_retries))).all()
        assert [(row.subscriber, row.attempts) for row in rows] == [("failing", 2)]
        assert "handler failed" in rows[0].last_error
        assert rows[0].retry_at == NOW + timedelta(seconds=30)

    async def test_enqueue_with_dedup_key_many_times(self, uow_factory: UnitOfWorkFactory) -> None:
        """Postgres plans a prepared statement generically from its sixth run on; the partial
        index of the dedup key must still match then."""
        for number in range(12):
            async with uow_factory() as uow:
                assert await uow.jobs.enqueue("test", {}, run_at=NOW, dedup_key=f"k{number}")
                assert (
                    await uow.jobs.enqueue("test", {}, run_at=NOW, dedup_key=f"k{number}") is None
                )
                await uow.commit()

    async def test_dispatch_logs_at_info_level(
        self,
        uow_factory: UnitOfWorkFactory,
        event_bus_factory: EventBusFactory,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Log records do not use reserved field names."""
        caplog.set_level(logging.INFO)
        bus = event_bus_factory()
        recorder = Recorder()
        bus.subscribe("index", recorder)
        await publish(uow_factory, received(1))
        assert await bus.dispatch() == 1
        assert any(record.message == "event subscription created" for record in caplog.records)

    # --- deleted users --------------------------------------------------------------------------

    async def test_a_removed_profile_leaves_no_rows(
        self, uow_factory: UnitOfWorkFactory, database: Database
    ) -> None:
        """Aliases and identifiers hang on the user, who stays: they go with the profile."""
        erika = builders.user()
        iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
        async with uow_factory() as uow:
            await uow.users.add(erika)
            await uow.profiles.add(
                Profile(
                    id=erika.id,
                    aliases=["Erika M."],
                    identifiers=[iban],
                    declined=[DECLINED],
                    version=1,
                )
            )
            await uow.commit()
        async with uow_factory() as uow:
            await uow.profiles.remove(erika.id)
            await uow.commit()
        async with database.reading() as connection:
            for table in (t.user_aliases, t.user_identifiers, t.user_declined_identifiers):
                assert (await connection.execute(select(table))).all() == [], table.name

    async def test_deleting_a_user_leaves_no_row_that_hangs_on_them(
        self, uow_factory: UnitOfWorkFactory, database: Database
    ) -> None:
        """Every foreign key on `users.id` either goes with a deleted user (`delete_user` removes
        its rows) or stays, named in `STAYING_WITH_A_DELETED_USER` with why; a new one must be
        added to one of them."""
        keys = {
            (table.name, key.parent.name)
            for table in t.metadata.sorted_tables
            for key in table.foreign_keys
            if key.column.table is t.users
        }
        assert not GOING_WITH_A_DELETED_USER & set(STAYING_WITH_A_DELETED_USER)
        assert keys == GOING_WITH_A_DELETED_USER | set(STAYING_WITH_A_DELETED_USER)

        admin = await builders.seed_user(uow_factory, role=Role.ADMIN)
        erika = await builders.seed_user(uow_factory)
        shared = builders.space(admin, readers=[erika])
        document = builders.processed(admin, shared)
        history = builders.processed(erika, shared)  # uploaded by her
        version = DocumentVersion(
            document_id=history.id,
            number=1,
            sha256=history.sha256,
            original_filename="scan.pdf",
            media_type="application/pdf",
            kind=VersionKind.RECEIVED,
            created_at=NOW,
            created_by=erika.id,
        )
        relation = Relation(
            newer=history.id,
            older=document.id,
            origin=RelationOrigin.PERSON,
            state=RelationState.SET,
            created_at=NOW,
            decided_by=erika.id,
            decided_at=NOW,
        )
        proposal = Proposal.create(
            kind=ProposalKind.TAG,
            name="Insurance",
            document=history.id,
            user=erika.id,
            now=NOW,
        )
        proposal.reject(erika.id, "Spelt otherwise", NOW)
        rule = space_rule(admin, shared.id)
        number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=erika.id)
        iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
        token, _ = ApiToken.issue(user_id=erika.id, name="cli", rights=frozenset(), now=NOW)
        device, _ = KnownDevice.issue(user_id=erika.id, now=NOW)
        session, _ = Session.start(
            user_id=erika.id, method=LoginMethod.PASSWORD, now=NOW, max_age=HOUR
        )
        async with uow_factory() as uow:
            await uow.spaces.add(shared)
            await uow.documents.add(document)
            await uow.documents.add(history)
            await uow.document_versions.add(version)
            await uow.document_relations.put(relation)
            await uow.proposals.add(proposal)
            await uow.rules.add(rule)
            await uow.rule_applications.add(application(rule, erika))
            await uow.contacts.add(Contact.create(name="Employer", now=NOW, identifiers=[number]))
            await uow.profiles.add(
                Profile(
                    id=erika.id,
                    aliases=["Erika M."],
                    identifiers=[iban],
                    declined=[DECLINED],
                    version=1,
                )
            )
            await uow.credentials.add(Credential(user_id=erika.id, password_hash="hash"))
            await uow.api_tokens.add(token)
            await uow.known_devices.add(device)
            await uow.sessions.add(session)
            await uow.external_identities.add(
                ExternalIdentity.link(issuer="https://idp", subject="s", user_id=erika.id, now=NOW)
            )
            await uow.push_devices.add(a_device(erika.id))
            await uow.push_preferences.save(PushPreferences(id=erika.id))
            await uow.lenses.add(a_lens(erika))
            await uow.webhooks.add(a_webhook(erika))
            await uow.mailboxes.add(
                mailbox_with(fallback=Fallback.EVERYTHING, fallback_user_id=erika.id)
            )
            await uow.intake_folders.add(
                a_folder(fallback=Fallback.EVERYTHING, fallback_user_id=erika.id)
            )
            await uow.inbox.mark_seen(erika.id, document.id, NOW)
            role = CustomRole.create(name="Contacts", rights=[TokenRight.MANAGE_CONTACTS], now=NOW)
            await uow.roles.add(role)
            member = await uow.users.get(erika.id)
            member.roles = frozenset({role.id})
            await uow.users.update(member)
            await uow.bulk_operations.add(
                BulkOperation.create(
                    user_id=erika.id,
                    action=BulkAction(kind=BulkKind.DELETE),
                    documents=(document.id,),
                    now=NOW,
                )
            )
            await uow.commit()

        async def rows(keys: Iterable[tuple[str, str]]) -> dict[tuple[str, str], int]:
            async with database.reading() as connection:
                return {
                    (table, column): (
                        await connection.execute(
                            select(sa.func.count())
                            .select_from(t.metadata.tables[table])
                            .where(t.metadata.tables[table].c[column] == erika.id)
                        )
                    ).scalar_one()
                    for table, column in sorted(keys)
                }

        going, staying = GOING_WITH_A_DELETED_USER, STAYING_WITH_A_DELETED_USER
        empty = [key for key, count in (await rows(going)).items() if count == 0]
        assert empty == [], empty  # each table holds a row of hers
        kept = await rows(staying)
        none = [key for key, count in kept.items() if count == 0]
        assert none == [], none  # and so does each table whose rows stay
        await UserService(uow_factory, ManualClock(NOW)).delete_user(Actor(admin.id), erika.id)
        left = [key for key, count in (await rows(going)).items() if count]
        assert left == [], left
        assert await rows(staying) == kept


class MigrationSuite:
    """Needs the fixtures `empty_database` and `model_database`: two databases without
    schema."""

    async def test_upgrade_creates_the_schema_on_an_empty_database(
        self, empty_database: Database
    ) -> None:
        await migrate(empty_database)
        await migrate(empty_database)  # already up to date: nothing to do
        async with empty_database.reading() as connection:
            names = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
        assert set(names) == {*t.metadata.tables, "alembic_version"}

    async def test_schema_state_tells_outdated_current_and_newer(
        self, empty_database: Database
    ) -> None:
        assert await schema_state(empty_database) == "outdated"  # nothing there yet
        await migrate(empty_database, "0001")
        assert await schema_state(empty_database) == "outdated"  # older
        await migrate(empty_database)
        assert await schema_state(empty_database) == "current"
        async with empty_database.writing() as connection:
            await connection.exec_driver_sql("UPDATE alembic_version SET version_num = '0000'")
        assert await schema_state(empty_database) == "newer"  # not a revision of this version

    async def test_no_revision_runs_on_sqlite_with_foreign_keys_on(
        self, empty_database: Database
    ) -> None:
        """Whatever Alembic is run by, up or down: building `webhooks` anew (0043) with foreign
        keys on would take the deliveries that refer to it. Postgres changes it in place."""
        await migrate(empty_database, "0042")
        user, webhook = new_id(), new_id()
        hook = {"id": webhook, "owner_id": user, "url": "https://example.org/hook", "secret": b"s"}
        delivery = {"id": new_id(), "webhook_id": webhook, "event_id": new_id()}
        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                (
                    _before_0043(t.webhooks),
                    hook | {"event_types": [], "active": True, "failed_streak": 0},
                ),
                (
                    _before_0043(t.webhook_deliveries),
                    delivery | {"event_type": "document.filed", "attempt": 1, "duration_ms": 1},
                ),
            ],
        )

        async def run(operation: Callable[..., None], revision: str) -> None:
            """Alembic on a connection as `Database` opens it, without `migrate`."""
            async with empty_database.writing() as connection:
                await connection.run_sync(lambda sync: operation(alembic_config(sync), revision))

        async def state() -> tuple[str, int]:
            async with empty_database.reading() as connection:
                version = await connection.scalar(
                    sa.text("SELECT version_num FROM alembic_version")
                )
                deliveries = await connection.scalar(
                    sa.text("SELECT count(*) FROM webhook_deliveries")
                )
            return str(version), int(deliveries or 0)

        for operation, through_lekto, revision in (
            (command.upgrade, migrate, "0043"),
            (command.downgrade, downgrade, "0042"),
        ):
            before = await state()
            if empty_database.is_sqlite:
                with pytest.raises(RuntimeError, match="run them with foreign keys off"):
                    await run(operation, revision)
                assert await state() == before
                await through_lekto(empty_database, revision)
            else:
                await run(operation, revision)
            assert await state() == (revision, 1)

    async def test_attributes_become_fields_and_back(self, empty_database: Database) -> None:
        """Revision 0007 moves definitions, their types and values and renames stored names by
        their place; text a person wrote stays. The downgrade restores them."""
        await migrate(empty_database, "0006")
        ids = {name: new_id() for name in ("user", "space", "document", "field", "type", "rule")}
        field, document = str(ids["field"]), str(ids["document"])
        check = {"field": f"attribute:{field}", "outcome": "ok", "reason": "attribute"}
        condition = {"field": "attribute", "op": "is", "value": "x", "attribute_id": field}
        text = {"field": "text", "op": "contains", "value": "attribute"}
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
            (t.document_types, {"id": ids["type"], "name": "Invoice", "name_key": "invoice"}),
            (_OLD["definitions"], {"id": ids["field"], "name": "Due", "name_key": "due"}),
            (_OLD["types"], {"attribute_id": ids["field"], "document_type_id": ids["type"]}),
            (
                _drawer(_before_0009(t.documents)),
                {
                    "id": ids["document"],
                    "owner_id": ids["user"],
                    "drawer_id": ids["space"],
                    "processing_step": "apply_rules",
                    "processing_outcomes": {**_OK_UP_TO_CLASSIFY, "extract_attributes": "ok"},
                },
            ),
            (_OLD["values"], {"document_id": ids["document"], "attribute_id": ids["field"]}),
            (
                _before_0009(t.processing_log),
                {
                    "document_id": ids["document"],
                    "step": "extract_attributes",
                    "input": {"prompt": "extract-1"},
                    "output": {"answer": {"attributes": {"a1": "attributes"}}, "fields": [check]},
                },
            ),
            (t.rules, {"id": ids["rule"], "scope": "global", "current_version": 1}),
            (
                t.rule_versions,
                {
                    "rule_id": ids["rule"],
                    "number": 1,
                    "conditions": {"all": [condition, text], "negate": False},
                    "actions": [
                        {"type": "set_attribute", "attribute_id": field, "value": "x"},
                        {"type": "set_title", "title": "set_attribute"},
                    ],
                },
            ),
            (
                _before_0041(t.jobs),
                {
                    "id": new_id(),
                    "kind": "pipeline.step",
                    "payload": {"document_id": document, "step": "extract_attributes", "run": 1},
                    "dedup_key": f"{document}:1:extract_attributes",
                },
            ),
            (
                t.outbox,
                {
                    "event_id": new_id(),
                    "type": "document.updated",
                    "payload": {"document_id": document, "fields": ["title", "attributes"]},
                },
            ),
        ]
        await _insert(empty_database, rows)
        before = await _stored(empty_database, old=True)

        await migrate(empty_database, "0015")  # 0016 renames the nodes it reads
        after = await _stored(empty_database, old=False)
        assert after["definition"] == (ids["field"], "Due", "date")
        assert after["scope"] == (ids["field"], ids["type"])
        assert after["value"] == (ids["document"], ids["field"], "text", "Monday")
        assert after["document"] == ("apply_rules", {**_OK_UP_TO_CLASSIFY, "extract_fields": "ok"})
        assert after["log"] == (
            "extract_fields",
            {
                "answer": {"fields": {"a1": "attributes"}},
                "fields": [{**check, "field": f"field:{field}"}],
            },
        )
        assert after["rule"] == (
            {
                "all": [{"field": "field", "op": "is", "value": "x", "field_id": field}, text],
                "negate": False,
            },
            [
                {"type": "set_field", "field_id": field, "value": "x"},
                {"type": "set_title", "title": "set_attribute"},
            ],
        )
        assert after["job"] == (
            {"document_id": document, "node": "extract_fields", "run": 1},
            f"{document}:1:extract_fields",
        )
        assert after["event"] == {"document_id": document, "fields": ["title", "fields"]}

        await downgrade(empty_database, "0006")
        restored = await _stored(empty_database, old=True)
        # The answer's key stays `fields`.
        before["log"][1]["answer"] = {"fields": {"a1": "attributes"}}
        assert restored == before

    async def test_steps_become_nodes_and_back(self, empty_database: Database) -> None:
        """Revision 0009 renames the columns, the job kind, the payload keys and the event type
        `document.step_completed` wherever it is stored; the downgrade restores them."""
        await migrate(empty_database, "0008")
        ids = {name: new_id() for name in ("user", "space", "document", "webhook")}
        document = str(ids["document"])
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
            (
                _drawer(_before_0009(t.documents)),
                {
                    "id": ids["document"],
                    "owner_id": ids["user"],
                    "drawer_id": ids["space"],
                    "processing_step": "ocr",
                    "processing_outcomes": {"receive": "ok"},
                },
            ),
            (
                _before_0009(t.processing_log),
                {"document_id": ids["document"], "step": "receive", "input": {}, "output": {}},
            ),
            (
                _before_0041(t.jobs),
                {
                    "id": new_id(),
                    "kind": "pipeline.step",
                    "payload": {"document_id": document, "step": "ocr", "run": 1},
                    "dedup_key": f"{document}:1:ocr",
                },
            ),
            (
                t.outbox,
                {
                    "event_id": new_id(),
                    "type": "document.step_completed",
                    "payload": {"document_id": document, "step": "receive", "run": 1},
                },
            ),
            (
                t.webhooks,
                {
                    "id": ids["webhook"],
                    "owner_id": ids["user"],
                    "url": "https://example.org/hook",
                    "event_types": ["document.step_completed", "document.filed"],
                    "secret": b"s",
                    "active": True,
                    "failed_streak": 0,
                },
            ),
            (
                t.webhook_deliveries,
                {
                    "id": new_id(),
                    "webhook_id": ids["webhook"],
                    "event_id": new_id(),
                    "event_type": "document.step_completed",
                    "attempt": 1,
                    "duration_ms": 1,
                },
            ),
        ]
        await _insert(empty_database, rows)
        before = await _node_names(empty_database, old=True)

        await migrate(empty_database)
        after = await _node_names(empty_database, old=False)
        assert after == {
            "document": "ocr",
            "log": "receive",
            "job": ("pipeline.node", {"document_id": document, "node": "ocr", "run": 1}),
            "event": (
                "document.node_completed",
                {"document_id": document, "node": "receive", "run": 1},
            ),
            "webhook": ["document.node_completed", "document.filed"],
            "delivery": "document.node_completed",
        }

        await downgrade(empty_database, "0008")
        assert await _node_names(empty_database, old=True) == before
        assert before["job"][0] == "pipeline.step"

    async def test_the_current_node_and_the_outcomes_become_node_states_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0010 turns the current node and the outcomes into the state of every node,
        with the times of the latest log entry; `pages` is skipped. The downgrade derives the
        current node and the outcomes again."""
        await migrate(empty_database, "0009")
        ids = {name: new_id() for name in ("user", "space", "a", "b", "c", "d")}
        second, third = NOW + timedelta(seconds=1), NOW + timedelta(seconds=3)
        rules_ok = {**_OK_UP_TO_CLASSIFY, "extract_fields": "ok", "apply_rules": "ok"}
        documents = {
            "a": ("processing", "parse", {"receive": "ok", "ocr": "ok"}),
            "b": ("failed", "ocr", {"receive": "ok", "ocr": "failed"}),
            "c": ("review", "file", {**rules_ok, "classify": "uncertain"}),
            "d": ("completed", None, {**rules_ok, "file": "ok"}),
        }
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
        ]
        for name, (status, current, outcomes) in documents.items():
            rows.append(
                (
                    _drawer(_before_0010(t.documents)),
                    {
                        "id": ids[name],
                        "owner_id": ids["user"],
                        "drawer_id": ids["space"],
                        "sha256": name * 64,
                        "processing_status": status,
                        "processing_node": current,
                        "processing_outcomes": outcomes,
                        "updated_at": third,
                    },
                )
            )
        log = {
            "document_id": ids["a"],
            "input": {},
            "output": {},
            "started_at": NOW,
            "duration_us": 1_000_000,
        }
        rows += [
            (t.processing_log, {**log, "node": "receive"}),
            (t.processing_log, {**log, "node": "ocr", "run": 1, "started_at": NOW}),
            (t.processing_log, {**log, "node": "ocr", "run": 2, "started_at": second}),
            (
                t.processing_log,
                {**log, "node": "ocr", "run": 3, "model_version": "person", "started_at": third},
            ),
            (t.processing_log, {**log, "document_id": ids["d"], "node": "apply_rules"}),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["d"],
                    "node": "apply_rules",
                    "model_version": "rules:apply",
                    "started_at": third,
                },
            ),
        ]
        await _insert(empty_database, rows)

        await migrate(empty_database, "0015")  # 0016 renames the nodes it reads

        def done(outcome: str, started: datetime, finished: datetime) -> dict[str, Any]:
            return {
                "status": "done",
                "outcome": outcome,
                "started_at": started.isoformat(),
                "finished_at": finished.isoformat(),
            }

        waiting = {"status": "waiting", "outcome": None, "started_at": None, "finished_at": None}
        skipped = {**waiting, "status": "skipped"}
        states = await _node_states(empty_database, ids)
        assert states["a"] == {
            "receive": done("ok", NOW, second),
            "ocr": done(
                "ok", second, second + timedelta(seconds=1)
            ),  # the latest run, not the person
            "pages": skipped,
            **dict.fromkeys(
                ("parse", "classify", "extract_fields", "apply_rules", "file"), waiting
            ),
        }
        assert states["b"] == {
            "receive": done("ok", third, third),  # no log entry: the document's updated_at
            "ocr": done("failed", third, third),
            "pages": skipped,
            **dict.fromkeys(
                ("parse", "classify", "extract_fields", "apply_rules", "file"), waiting
            ),
        }
        assert states["c"]["classify"] == done("uncertain", third, third)
        assert (states["c"]["file"], states["c"]["pages"]) == (waiting, skipped)
        assert states["d"]["file"] == done("ok", third, third)
        assert states["d"]["apply_rules"] == done("ok", NOW, second)  # not the rule applied later
        assert states["d"]["pages"] == skipped
        assert all(state["status"] != "waiting" for state in states["d"].values())
        assert [row.processing_status for row in await _document_rows(empty_database)] == [
            "processing",
            "failed",
            "review",
            "completed",
        ]

        # A node a worker is at becomes the current node of the old schema.
        running = {**states["a"]["classify"], "status": "running", "started_at": third.isoformat()}
        async with empty_database.writing() as connection:
            await connection.execute(
                t.documents.update()
                .where(t.documents.c.id == ids["a"])
                .values(processing_nodes={**states["a"], "classify": running})
            )
        documents["a"] = ("processing", "classify", documents["a"][2])

        await downgrade(empty_database, "0009")
        restored = {
            name: (row.processing_node, row.processing_outcomes)
            for name, row in zip(
                documents, await _document_rows(empty_database, old=True), strict=True
            )
        }
        assert restored == {
            name: (current, outcomes) for name, (_, current, outcomes) in documents.items()
        }

    async def test_the_confirmation_is_read_from_the_log(self, empty_database: Database) -> None:
        """Revision 0014 takes the latest confirmation by a person (in the inbox, or a change
        beyond the title) or the source system; a later model run at `classify` undoes it."""
        await migrate(empty_database, "0013")
        ids = {name: new_id() for name in ("user", "space", "inbox", "change", "title", "model")}
        later = NOW + timedelta(minutes=5)
        documents = sa.table(
            "documents",
            *(
                sa.column(c.name, c.type)
                for c in _before_0033(t.documents).c
                if c.name not in {"confirmed_at", "space_id", "topic_id"}
            ),
            sa.column("drawer_id", sa.Uuid()),
        )
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
        ]
        for number, name in enumerate(("inbox", "change", "title", "model")):
            values = {
                "id": ids[name],
                "owner_id": ids["user"],
                "drawer_id": ids["space"],
                "sha256": str(number) * 64,
                "processing_nodes": {},
            }
            rows.append((documents, values))
        log = {"input": {}, "output": {}, "started_at": NOW}
        change = {"changed": ["contact"], "tags_added": [], "tags_removed": []}
        rows += [
            (t.processing_log, {**log, "document_id": ids["inbox"], "node": "classify"}),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["inbox"],
                    "node": "classify",
                    "model_version": "person",
                    "started_at": later,
                },
            ),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["change"],
                    "node": "apply_rules",
                    "model_version": "rules:change",
                    "input": change,
                },
            ),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["title"],
                    "node": "apply_rules",
                    "model_version": "rules:change",
                    "input": {**change, "changed": ["title"]},
                },
            ),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["model"],
                    "node": "classify",
                    "model_version": "imported",
                },
            ),
            (
                t.processing_log,
                {
                    **log,
                    "document_id": ids["model"],
                    "node": "classify",
                    "model_version": "qwen3:8b",
                    "started_at": later,
                },
            ),
        ]
        await _insert(empty_database, rows)

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            found = dict(
                (
                    await connection.execute(select(t.documents.c.id, t.documents.c.confirmed_at))
                ).all()
            )
        assert found == {
            ids["inbox"]: later,
            ids["change"]: NOW,
            ids["title"]: None,
            ids["model"]: None,
        }
        await downgrade(empty_database, "0013")
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_columns("documents")}
            )
            kept = set((await connection.execute(sa.text("SELECT id FROM documents"))).scalars())
        assert "confirmed_at" not in columns
        assert len(kept) == len(found)

    async def test_signals_come_before_the_judge_and_back(self, empty_database: Database) -> None:
        """Revision 0016 renames `classify` and `extract_fields` in the node states, the log,
        the jobs and the events; the signals are skipped where the judge ran, waiting where it
        waits, with jobs once the text is parsed. The downgrade restores the old graph."""
        await migrate(empty_database, "0015")
        ids = {name: new_id() for name in ("user", "space", "done", "parsed", "early")}

        def state(status: str, outcome: str | None = None) -> dict[str, Any]:
            return {"status": status, "outcome": outcome, "started_at": None, "finished_at": None}

        ok = state("done", "ok")
        before = ("receive", "ocr", "pages", "parse")
        after = ("classify", "extract_fields", "apply_rules", "file")
        graphs = {
            "done": {**dict.fromkeys(before, ok), **dict.fromkeys(after, ok)},
            "parsed": {**dict.fromkeys(before, ok), **dict.fromkeys(after, state("waiting"))},
            "early": {
                "receive": ok,
                "pages": ok,
                **dict.fromkeys(("ocr", "parse", *after), state("waiting")),
            },
        }
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
        ]
        for number, (name, graph) in enumerate(graphs.items()):
            values = {
                "id": ids[name],
                "owner_id": ids["user"],
                "drawer_id": ids["space"],
                "sha256": str(number) * 64,
                "processing_nodes": graph,
            }
            rows.append((_drawer(_before_0021(t.documents)), values))
        parsed = str(ids["parsed"])
        rows += [
            (
                t.processing_log,
                {"document_id": ids["done"], "node": "classify", "input": {}, "output": {}},
            ),
            (
                _before_0041(t.jobs),
                {
                    "id": new_id(),
                    "kind": "pipeline.node",
                    "payload": {"document_id": parsed, "node": "classify", "run": 1},
                    "dedup_key": f"{parsed}:1:classify",
                    "status": "queued",
                },
            ),
            (
                t.outbox,
                {
                    "event_id": new_id(),
                    "type": "document.node_completed",
                    "payload": {"document_id": parsed, "node": "extract_fields", "run": 1},
                },
            ),
        ]
        await _insert(empty_database, rows)

        async def stored() -> tuple[dict[Any, Any], list[Any], list[Any], list[Any]]:
            async with empty_database.reading() as connection:
                documents = (
                    await connection.execute(
                        select(t.documents.c.id, t.documents.c.processing_nodes)
                    )
                ).all()
                log = (await connection.execute(select(t.processing_log.c.node))).all()
                jobs = (
                    await connection.execute(
                        select(t.jobs.c.dedup_key).where(t.jobs.c.status == "queued")
                    )
                ).all()
                events = (await connection.execute(select(t.outbox.c.payload))).all()
            return (
                {id: nodes for id, nodes in documents},
                [row[0] for row in log],
                sorted(row[0] for row in jobs),
                [row[0]["node"] for row in events],
            )

        await migrate(empty_database)
        nodes, log, jobs, events = await stored()
        assert nodes[ids["done"]]["judge"] == ok and nodes[ids["done"]]["fields"] == ok
        assert {nodes[ids["done"]][signal]["status"] for signal in _SIGNALS} == {"skipped"}
        assert {nodes[ids["parsed"]][signal]["status"] for signal in _SIGNALS} == {"waiting"}
        assert {nodes[ids["early"]][signal]["status"] for signal in _SIGNALS} == {"waiting"}
        assert "classify" not in nodes[ids["parsed"]]
        assert (log, events) == (["judge"], ["fields"])
        assert jobs == sorted(f"{parsed}:1:{signal}" for signal in _SIGNALS)

        await downgrade(empty_database, "0015")
        nodes, log, jobs, events = await stored()
        assert set(nodes[ids["parsed"]]) == set(graphs["parsed"])
        assert nodes[ids["done"]] == graphs["done"]
        assert (log, events, jobs) == (["classify"], ["extract_fields"], [f"{parsed}:1:classify"])

    async def test_rule_templates_become_liquid_and_back(self, empty_database: Database) -> None:
        """Revision 0018 writes the placeholders of title templates in Liquid, doing what they
        did, and keeps text values and reasons that would read as templates as written; the
        downgrade turns them back."""
        await migrate(empty_database, "0017")
        user, rule, text, day = new_id(), new_id(), new_id(), new_id()
        old_actions: list[Any] = [
            {
                "type": "set_title",
                "template": "{contact} Lohn {document_date:YYYY-MM} ({filename})",
            },
            {"type": "set_title", "template": "100% {document_type}"},
            {"type": "force_review", "reason": "check {{x}}"},
            {"type": "set_field", "field_id": str(text), "value": "Nr. {% 1 %}"},
            {"type": "set_field", "field_id": str(day), "value": "2026-01-01"},
            {"type": "add_tags", "tag_ids": []},
        ]
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": user, "username": "a", "username_key": "a", "role": "admin"}),
            (
                t.field_definitions,
                {"id": text, "name": "Nr", "name_key": "nr", "data_type": "text"},
            ),
            (t.field_definitions, {"id": day, "name": "Tag", "name_key": "tag"}),
            (
                _before_0033(t.rules),
                {"id": rule, "scope": "user", "owner_id": user, "current_version": 1},
            ),
            (
                t.rule_versions,
                {"rule_id": rule, "number": 1, "conditions": {"all": []}, "actions": old_actions},
            ),
        ]
        await _insert(empty_database, rows)

        async def stored() -> list[Any]:
            async with empty_database.reading() as connection:
                return list((await connection.execute(select(t.rule_versions.c.actions))).one()[0])

        await migrate(empty_database)
        actions = await stored()
        title = actions[0]["template"]
        assert title == (
            "{{ contact | default: '' }} Lohn "
            "{% if document_date %}{{ document_date | date: '%Y-%m' }}{% endif %} ({{ filename }})"
        )
        assert actions[1]["template"] == "100% {{ document_type | default: '' }}"
        assert actions[2]["reason"] == "{% raw %}check {{x}}{% endraw %}"
        assert actions[3]["value"] == "{% raw %}Nr. {% 1 %}{% endraw %}"
        assert actions[4:] == old_actions[4:]
        # As before: a missing value leaves its gap, the date is written as it was.
        values: dict[str, TemplateValue] = {"filename": "scan", "document_date": date(2026, 3, 31)}
        assert " ".join(builders.TEMPLATES.render(title, values).split()) == "Lohn 2026-03 (scan)"
        assert builders.TEMPLATES.render(actions[2]["reason"], {}) == "check {{x}}"

        await downgrade(empty_database, "0017")
        assert await stored() == old_actions

    async def test_title_patterns_become_rules_of_their_types_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0019 writes title patterns in Liquid (a field by its key) and gives each
        type with one a global rule that sets the title; the downgrade removes the rules and
        writes the old placeholders again."""
        await migrate(empty_database, "0018")
        payslip, letter, field = new_id(), new_id(), new_id()
        old = "Lohn {contact} {document_date:YYYY-MM} {field:LA Brutto}"
        rows: list[tuple[sa.Table, dict[str, Any]]] = [
            (
                t.document_types,
                {"id": payslip, "name": "Lohn", "name_key": "lohn", "title_pattern": old},
            ),
            (t.document_types, {"id": letter, "name": "Brief", "name_key": "brief"}),
            (
                t.field_definitions,
                {"id": field, "name": "LA Brutto", "name_key": "la brutto", "data_type": "amount"},
            ),
        ]
        await _insert(empty_database, rows)

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            patterns = dict(
                (
                    await connection.execute(
                        select(t.document_types.c.id, t.document_types.c.title_pattern)
                    )
                ).all()
            )
            (link,) = (await connection.execute(select(t.title_pattern_rules))).all()
            (version,) = (
                (await connection.execute(select(_before_0033(t.rule_versions)))).mappings().all()
            )
            (rule,) = (await connection.execute(select(t.rules))).mappings().all()
        new = "Lohn {{ contact }} {{ document_date | date: '%Y-%m' }} {{ field.la_brutto }}"
        assert patterns == {payslip: new, letter: None}
        assert link.document_type_id == payslip and link.rule_id == rule["id"]
        assert rule["id"].version == 7  # time-ordered, as every id
        assert (rule["scope"], rule["space_id"], rule["enabled"]) == ("global", None, True)
        assert version["name"] == "Lohn" and version["actions"] == [
            {"type": "set_title", "template": new}
        ]
        assert version["conditions"] == {
            "all": [{"field": "document_type", "op": "is", "value": str(payslip)}]
        }
        uow = SqlUnitOfWorkFactory(empty_database)
        async with uow() as unit:
            loaded = await unit.rules.get(rule["id"])
        assert loaded.managed_by == payslip and loaded.definition.actions[0].type == "set_title"

        await downgrade(empty_database, "0018")
        async with empty_database.reading() as connection:
            restored = (
                await connection.execute(
                    select(t.document_types.c.title_pattern).where(t.document_types.c.id == payslip)
                )
            ).scalar_one()
            remaining = (
                await connection.execute(select(sa.func.count()).select_from(t.rules))
            ).scalar_one()
        assert (restored, remaining) == (old, 0)

    async def test_two_fields_with_one_key_stop_revision_0019(
        self, empty_database: Database
    ) -> None:
        await migrate(empty_database, "0018")
        await _insert(
            empty_database,
            [
                (t.field_definitions, {"id": new_id(), "name": name, "name_key": name.casefold()})
                for name in ("LA Brutto", "LA_Brutto")
            ],
        )
        with pytest.raises(RuntimeError, match=r"would both be field\.la_brutto"):
            await migrate(empty_database)

    async def test_titles_get_their_sort_key_and_back(self, empty_database: Database) -> None:
        """Revision 0023 fills the sort key of every title, case and accents aside."""
        await migrate(empty_database, "0022")
        ids = {name: new_id() for name in ("user", "space", "letter", "invoice")}
        documents = _before_0021(t.documents)
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (_OLD["drawers"], {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"}),
        ]
        for number, (name, title) in enumerate(
            (("letter", "Ärztebrief Straße 5"), ("invoice", " INVOICE "))
        ):
            values = {
                "id": ids[name],
                "owner_id": ids["user"],
                "drawer_id": ids["space"],
                "sha256": str(number) * 64,
                "title": title,
                "processing_nodes": {},
            }
            rows.append((_drawer(documents), values))
        await _insert(empty_database, rows)

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            keys = dict(
                (await connection.execute(select(t.documents.c.id, t.documents.c.title_key))).all()
            )
        assert keys == {ids["letter"]: "arztebrief strasse 5", ids["invoice"]: "invoice"}
        await downgrade(empty_database, "0022")
        async with empty_database.reading() as connection:
            assert len((await connection.execute(select(documents.c.id))).all()) == 2

    async def test_drawers_become_spaces_and_back(self, empty_database: Database) -> None:
        """Revision 0024 renames the tables and the names Lekto stores; the rows that refer to
        a document stay, and so does text a person wrote. The downgrade restores all of it."""
        await migrate(empty_database, "0023")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {
            name: new_id()
            for name in ("user", "other", "default", "shared", "document", "type", "rule")
        }
        ids |= {name: new_id() for name in ("text", "number", "tag")}
        user, shared, document = str(ids["user"]), str(ids["shared"]), str(ids["document"])
        template = (
            "{{ drawer }}: drawer {% if drawer %}{{ drawer | upcase }}{% endif %}"
            " {% raw %}{{ drawer }}{% endraw %} {{ 'drawer' }} {{ field.drawer }}"
        )
        renamed = (
            "{{ space }}: drawer {% if space %}{{ space | upcase }}{% endif %}"
            " {% raw %}{{ drawer }}{% endraw %} {{ 'drawer' }} {{ field.drawer }}"
        )
        actions = [
            {"type": "set_drawer", "drawer_id": shared},
            {"type": "set_title", "template": template},
            {"type": "set_field", "field_id": str(ids["text"]), "value": "{{ drawer }}"},
            {"type": "set_field", "field_id": str(ids["number"]), "value": "{{ drawer }}"},
            {"type": "force_review", "reason": "Check {{ drawer }}"},
        ]
        log: dict[str, tuple[str | None, dict[str, Any], dict[str, Any]]] = {
            "person:drawer": (
                "person:drawer",
                {"trigger": "change", "actor": user, "drawer_id": shared},
                {"changed": ["drawer"]},
            ),
            "person": (
                "person",
                {"actor": user},
                {
                    "drawer_id": shared,
                    "changed": ["drawer", "title"],
                    "accepted": ["drawer"],
                    "entered": [],
                    "kept": ["drawer"],
                },
            ),
            "file": (None, {}, {"fields": [{"field": "drawer", "reason": "the drawer stays"}]}),
            "apply_rules": (
                None,
                {},
                {
                    "fields": [{"field": "drawer", "outcome": "ok"}],
                    "rules": [
                        {
                            "applied": [{"field": "drawer", "value": shared}],
                            "notes": [{"field": "drawer", "message": "drawer 'x' is gone"}],
                        }
                    ],
                },
            ),
        }
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (t.users, {"id": ids["other"], "username": "b", "username_key": "b", "role": "user"}),
            (_OLD["drawers"], {"id": ids["default"], "owner_id": ids["user"], "name_key": "d"}),
            (
                _OLD["drawers"],
                {
                    "id": ids["shared"],
                    "owner_id": ids["user"],
                    "name": "Shared",
                    "name_key": "shared",
                    "is_default": False,
                },
            ),
            (
                _OLD["shares"],
                {"drawer_id": ids["shared"], "user_id": ids["other"], "level": "read"},
            ),
            (
                _drawer(_before_0021(t.documents)),
                {"id": ids["document"], "owner_id": ids["user"], "drawer_id": ids["shared"]},
            ),
            (t.tags, {"id": ids["tag"], "name": "T", "name_key": "t"}),
            (t.document_tags, {"document_id": ids["document"], "tag_id": ids["tag"]}),
            (
                t.field_definitions,
                {"id": ids["text"], "name": "A", "name_key": "a", "data_type": "text"},
            ),
            (
                t.field_definitions,
                {"id": ids["number"], "name": "B", "name_key": "b", "data_type": "number"},
            ),
            (
                t.document_fields,
                {"document_id": ids["document"], "field_id": ids["text"], "kind": "text"},
            ),
            (
                t.document_types,
                {"id": ids["type"], "name": "L", "name_key": "l", "title_pattern": template},
            ),
            (
                _before_0033(t.rules),
                {"id": ids["rule"], "scope": "user", "owner_id": ids["user"], "current_version": 1},
            ),
            (
                t.rule_versions,
                {"rule_id": ids["rule"], "number": 1, "conditions": {}, "actions": actions},
            ),
            (
                t.outbox,
                {
                    "event_id": new_id(),
                    "type": "document.filed",
                    "payload": {"document_id": document, "drawer_id": shared},
                },
            ),
        ]
        rows += [
            (
                t.processing_log,
                {
                    "document_id": ids["document"],
                    "node": node,
                    "model_version": version,
                    "input": input_,
                    "output": output,
                },
            )
            for node, (version, input_, output) in log.items()
        ]
        await _insert(empty_database, rows)

        async def stored(old: bool) -> dict[str, Any]:
            spaces = _OLD["drawers"] if old else _before_0033(t.spaces)
            shares = _OLD["shares"] if old else _SHARES
            documents = _drawer(_before_0021(t.documents)) if old else t.documents
            space_column = documents.c.drawer_id if old else documents.c.space_id
            async with empty_database.reading() as connection:
                return {
                    "spaces": sorted(
                        await _read_all(connection, select(spaces.c.id, spaces.c.is_default))
                    ),
                    "shares": await _read_all(connection, select(shares)),
                    "document": await _read_all(connection, select(documents.c.id, space_column)),
                    "tags": await _read_all(connection, select(t.document_tags)),
                    "fields": await _read_all(connection, select(t.document_fields.c.field_id)),
                    "pattern": await _read_all(
                        connection, select(t.document_types.c.title_pattern)
                    ),
                    "actions": await _read_all(connection, select(t.rule_versions.c.actions)),
                    "event": await _read_all(connection, select(t.outbox.c.payload)),
                    "log": {
                        row.node: (row.model_version, row.input, row.output)
                        for row in (
                            await connection.execute(select(_before_0038(t.processing_log)))
                        ).all()
                    },
                }

        before = await stored(old=True)
        await migrate(empty_database, "0024")
        after = await stored(old=False)
        assert after["spaces"] == before["spaces"]
        assert after["shares"] == [(ids["shared"], ids["other"], "read")]
        assert after["document"] == [(ids["document"], ids["shared"])]
        assert (after["tags"], after["fields"]) == (before["tags"], before["fields"])
        assert after["pattern"] == [(renamed,)]
        assert after["actions"] == [
            (
                [
                    {"type": "set_space", "space_id": shared},
                    {"type": "set_title", "template": renamed},
                    {"type": "set_field", "field_id": str(ids["text"]), "value": "{{ space }}"},
                    {"type": "set_field", "field_id": str(ids["number"]), "value": "{{ drawer }}"},
                    {"type": "force_review", "reason": "Check {{ space }}"},
                ],
            )
        ]
        assert after["event"] == [({"document_id": document, "space_id": shared},)]
        assert after["log"] == {
            "person:drawer": (
                "person:space",
                {"trigger": "change", "actor": user, "space_id": shared},
                {"changed": ["space"]},
            ),
            "person": (
                "person",
                {"actor": user},
                {
                    "space_id": shared,
                    "changed": ["space", "title"],
                    "accepted": ["space"],
                    "entered": [],
                    "kept": ["space"],
                },
            ),
            "file": (None, {}, {"fields": [{"field": "space", "reason": "the drawer stays"}]}),
            "apply_rules": (
                None,
                {},
                {
                    "fields": [{"field": "space", "outcome": "ok"}],
                    "rules": [
                        {
                            "applied": [{"field": "space", "value": shared}],
                            "notes": [{"field": "space", "message": "drawer 'x' is gone"}],
                        }
                    ],
                },
            ),
        }

        await downgrade(empty_database, "0023")
        assert await stored(old=True) == before
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_a_template_that_uses_space_stops_revision_0024(
        self, empty_database: Database
    ) -> None:
        await migrate(empty_database, "0023")
        pattern = "{% for space in tags %}{{ drawer }}{% endfor %}"
        values = {"id": new_id(), "name": "L", "name_key": "l", "title_pattern": pattern}
        await _insert(empty_database, [(t.document_types, values)])
        with pytest.raises(RuntimeError, match=r"uses 'space' already"):
            await migrate(empty_database)

    async def test_tags_get_scopes_and_groups_and_back(self, empty_database: Database) -> None:
        """Revision 0026 keeps every tag (a document tag, proposed, shown, at the top) and every
        row that refers to one; the downgrade drops the groups and the nesting, and the schema
        is that of 0025 again."""
        await migrate(empty_database, "0025")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "space", "first", "second", "tax", "paid")}
        ids |= {name: new_id() for name in ("contact", "type", "group", "type_group", "child")}
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (
                _before_0033(t.spaces),
                {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"},
            ),
            (t.tags, {"id": ids["tax"], "name": "Tax", "name_key": "tax"}),
            (t.tags, {"id": ids["paid"], "name": "Paid", "name_key": "paid"}),
            (t.contacts, {"id": ids["contact"], "name": "Nord", "name_key": "nord"}),
            (t.document_types, {"id": ids["type"], "name": "Invoice", "name_key": "invoice"}),
        ]
        for number, document in enumerate(("first", "second")):
            values = {"id": ids[document], "owner_id": ids["user"], "space_id": ids["space"]}
            rows.append((_before_0033(t.documents), values | {"sha256": str(number) * 64}))
        rows += [
            (t.document_tags, {"document_id": ids["first"], "tag_id": ids["tax"]}),
            (t.document_tags, {"document_id": ids["first"], "tag_id": ids["paid"]}),
            (t.document_tags, {"document_id": ids["second"], "tag_id": ids["tax"]}),
        ]
        await _insert(empty_database, rows)
        flat = sa.table(
            "tags",
            sa.column("id", sa.Uuid()),
            sa.column("name", sa.Text()),
            sa.column("name_key", sa.Text()),
            sa.column("created_at", UtcDateTime()),
        )

        async def stored(table: sa.TableClause | sa.Table) -> dict[str, Any]:
            async with empty_database.reading() as connection:
                return {
                    "tags": sorted(await _read_all(connection, select(table))),
                    "document_tags": sorted(await _read_all(connection, select(t.document_tags))),
                }

        before = await stored(flat)
        await migrate(empty_database)
        after = await stored(t.tags)
        assert after["document_tags"] == before["document_tags"]
        assert {row[:4] for row in after["tags"]} == {
            (ids["paid"], "Paid", "paid", "document"),
            (ids["tax"], "Tax", "tax", "document"),
        }
        assert {row[4:7] for row in after["tags"]} == {(None, "auto", True)}

        # Groups, a contact group named like a document tag, and a nested tag.
        new_rows: list[tuple[sa.Table, dict[str, Any]]] = [
            (t.tags, {"id": ids["group"], "name": "Tax", "name_key": "tax", "scope": "contact"}),
            (
                t.tags,
                {"id": ids["type_group"], "name": "B", "name_key": "b", "scope": "document_type"},
            ),
            (t.tags, {"id": ids["child"], "name": "C", "name_key": "c", "parent_id": ids["tax"]}),
            (t.contact_groups, {"contact_id": ids["contact"], "tag_id": ids["group"]}),
            (
                t.document_type_groups,
                {"document_type_id": ids["type"], "tag_id": ids["type_group"]},
            ),
            (t.document_tags, {"document_id": ids["second"], "tag_id": ids["child"]}),
        ]
        await _insert(empty_database, new_rows)
        same = {"id": new_id(), "name": "tax", "name_key": "tax", "scope": "contact"}
        with pytest.raises(sa.exc.IntegrityError):
            await _insert(empty_database, [(t.tags, same)])

        await downgrade(empty_database, "0025")
        child = (ids["child"], "C", "c", NOW)
        assert await stored(flat) == {
            "tags": sorted([*before["tags"], child]),
            "document_tags": sorted([*before["document_tags"], (ids["second"], ids["child"])]),
        }
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_topics_come_and_go_with_revision_0027(self, empty_database: Database) -> None:
        """Revision 0027 keeps every document, identifier and the rows that refer to them,
        without a topic; the downgrade drops the topics and the columns again, and the schema is
        that of 0026."""
        await migrate(empty_database, "0026")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "space", "first", "second", "tax", "contact")}
        ids |= {name: new_id() for name in ("insurance", "health", "type")}
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "admin"}),
            (
                _before_0033(t.spaces),
                {"id": ids["space"], "owner_id": ids["user"], "name_key": "d"},
            ),
            (t.tags, {"id": ids["tax"], "name": "Tax", "name_key": "tax"}),
            (t.contacts, {"id": ids["contact"], "name": "Nord", "name_key": "nord"}),
            (t.document_types, {"id": ids["type"], "name": "Invoice", "name_key": "invoice"}),
        ]
        for number, document in enumerate(("first", "second")):
            values = {"id": ids[document], "owner_id": ids["user"], "space_id": ids["space"]}
            values |= {"contact_id": ids["contact"], "document_type_id": ids["type"]}
            rows.append(
                (
                    _before_0033(t.documents),
                    values | {"sha256": str(number) * 64, "title": document},
                )
            )
        rows += [
            (t.document_tags, {"document_id": ids["first"], "tag_id": ids["tax"]}),
            (_DOCUMENT_IDENTIFIERS, {"document_id": ids["first"], "kind": "iban", "value": "X"}),
            (
                t.contact_identifiers,
                {"contact_id": ids["contact"], "kind": "iban", "value": "X", "source": "manual"},
            ),
            (
                t.contact_identifiers,
                {"contact_id": ids["contact"], "kind": "vat_id", "value": "Y", "source": "learned"},
            ),
        ]
        await _insert(empty_database, rows)
        documents = sa.table(
            "documents",
            *(sa.column(name) for name in ("id", "owner_id", "space_id", "sha256", "title")),
            *(sa.column(name) for name in ("contact_id", "document_type_id", "processing_nodes")),
        )
        identifiers = sa.table(
            "contact_identifiers",
            *(sa.column(c) for c in ("contact_id", "kind", "value", "source")),
        )

        queries = {
            "documents": select(documents),
            "identifiers": select(identifiers),
            "document_tags": select(t.document_tags),
            "document_identifiers": select(_DOCUMENT_IDENTIFIERS),
            "tags": select(t.tags.c.id, t.tags.c.scope),
        }

        async def stored() -> dict[str, list[tuple[Any, ...]]]:
            async with empty_database.reading() as connection:
                return {
                    name: sorted(tuple(map(str, row)) for row in await _read_all(connection, query))
                    for name, query in queries.items()
                }

        before = await stored()
        await migrate(empty_database, "0032")  # 0033 takes the owner away
        assert await stored() == before
        async with empty_database.reading() as connection:
            topics = await connection.execute(select(t.documents.c.topic_id))
            assert {row[0] for row in topics} == {None}
            topics = await connection.execute(select(t.contact_identifiers.c.topic_id))
            assert {row[0] for row in topics} == {None}

        topic: dict[str, Any] = {"scope": "topic"}
        new_rows: list[tuple[sa.Table, dict[str, Any]]] = [
            (t.tags, {"id": ids["insurance"], "name": "Tax", "name_key": "tax", **topic}),
            (
                t.tags,
                {"id": ids["health"], "name": "H", "name_key": "h", "parent_id": ids["insurance"]}
                | topic,
            ),
            (t.contact_topics, {"contact_id": ids["contact"], "tag_id": ids["health"]}),
        ]
        await _insert(empty_database, new_rows)
        async with empty_database.writing() as connection:
            await connection.execute(
                t.documents.update()
                .where(t.documents.c.id == ids["first"])
                .values(topic_id=ids["health"])
            )
            await connection.execute(
                t.contact_identifiers.update()
                .where(t.contact_identifiers.c.kind == "iban")
                .values(topic_id=ids["health"])
            )
        with pytest.raises(sa.exc.IntegrityError):
            async with empty_database.writing() as connection:
                await connection.execute(
                    t.documents.update()
                    .where(t.documents.c.id == ids["second"])
                    .values(topic_id=new_id())
                )

        await downgrade(empty_database, "0026")
        assert await stored() == before
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_icons_colours_and_logos_come_and_go_with_revision_0028(
        self, empty_database: Database
    ) -> None:
        """Revision 0028 keeps every tag, document type and contact as it is, without icon,
        colour or logo; the downgrade drops them again, and the schema is that of 0027."""
        await migrate(empty_database, "0027")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("tag", "topic", "type", "contact", "other")}
        rows: list[tuple[sa.Table, dict[str, Any]]] = [
            (t.tags, {"id": ids["tag"], "name": "Tax", "name_key": "tax"}),
            (t.tags, {"id": ids["topic"], "name": "Car", "name_key": "car", "scope": "topic"}),
            (t.document_types, {"id": ids["type"], "name": "Invoice", "name_key": "invoice"}),
            (t.contacts, {"id": ids["contact"], "name": "Nord", "name_key": "nord"}),
            (t.contacts, {"id": ids["other"], "name": "Süd", "name_key": "süd"}),
            (t.contact_topics, {"contact_id": ids["contact"], "tag_id": ids["topic"]}),
        ]
        await _insert(empty_database, rows)
        columns = ("id", "name", "name_key", "created_at", "version")
        tables = {
            name: sa.table(name, *(sa.column(column) for column in columns))
            for name in ("tags", "document_types", "contacts")
        }

        async def stored() -> dict[str, list[tuple[Any, ...]]]:
            async with empty_database.reading() as connection:
                found = {
                    name: sorted(
                        tuple(str(value) for value in row)
                        for row in (await connection.execute(select(table))).all()
                    )
                    for name, table in tables.items()
                }
                found["contact_topics"] = sorted(
                    tuple(map(str, row))
                    for row in (await connection.execute(select(t.contact_topics))).all()
                )
                return found

        before = await stored()
        await migrate(empty_database)
        assert await stored() == before
        looks = (
            t.tags.c.icon,
            t.tags.c.color,
            t.document_types.c.icon,
            t.contacts.c.logo_source,
            t.contacts.c.logo_failed_domains,
        )
        async with empty_database.reading() as connection:
            for column in looks:
                assert {row[0] for row in await connection.execute(select(column))} == {None}
        async with empty_database.writing() as connection:
            await connection.execute(
                t.tags.update()
                .where(t.tags.c.id == ids["tag"])
                .values(icon="calculator", color="#b45309")
            )
            await connection.execute(t.document_types.update().values(icon="receipt"))
            await connection.execute(
                t.contacts.update()
                .where(t.contacts.c.id == ids["contact"])
                .values(logo_source="fetched", logo_domain="nord.example", logo_stored_at=NOW)
            )
            await connection.execute(
                t.contacts.update()
                .where(t.contacts.c.id == ids["other"])
                .values(logo_failed_domains="sued.example a.example", logo_failed_at=NOW)
            )

        await downgrade(empty_database, "0027")
        assert await stored() == before
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_the_indexes_of_revision_0029_come_and_go(self, empty_database: Database) -> None:
        await migrate(empty_database, "0028")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            indexes = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_indexes("documents")}
            )
        assert {"ix_documents_lane", "ix_documents_contact_id"} <= indexes
        await downgrade(empty_database, "0028")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_nothing_is_new_after_revision_0030_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0030 leaves every document as it is and new for no one; the downgrade
        drops what the inbox keeps, and the schema is that of 0029."""
        await migrate(empty_database, "0029")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "space", "green", "yellow")}
        rows: list[tuple[sa.TableClause, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "u", "username_key": "u", "role": "user"}),
            (
                _before_0033(t.spaces),
                {"id": ids["space"], "owner_id": ids["user"], "name_key": "n"},
            ),
            *(
                (
                    _before_0030(t.documents),
                    {
                        "id": ids[lane],
                        "owner_id": ids["user"],
                        "space_id": ids["space"],
                        "sha256": lane.ljust(64, "0"),
                        "lane": lane,
                        "processing_status": "completed",
                    },
                )
                for lane in ("green", "yellow")
            ),
        ]
        await _insert(empty_database, rows)
        old = _before_0030(t.documents)

        async def stored() -> list[tuple[Any, ...]]:
            async with empty_database.reading() as connection:
                return sorted(await _read_all(connection, select(old)))

        before = await stored()
        await migrate(empty_database, "0032")  # 0033 takes the owner away
        assert await stored() == before
        inbox = (t.documents.c.new_at, t.documents.c.processing_baseline)
        async with empty_database.reading() as connection:
            assert set(await _read_all(connection, select(*inbox))) == {(None, None)}
            decided = select(t.documents.c.processing_decided)
            assert set(await _read_all(connection, decided)) == {(False,)}
            assert await _read_all(connection, select(_before_0033(t.inbox_seen))) == []
            confirmations = select(_before_0054(t.inbox_confirmations))
            assert await _read_all(connection, confirmations) == []
        async with empty_database.writing() as connection:
            await connection.execute(
                t.documents.update()
                .where(t.documents.c.id == ids["green"])
                .values(new_at=NOW, processing_baseline="0" * 64, processing_decided=True)
            )
            await connection.execute(
                insert(t.inbox_seen).values(
                    user_id=ids["user"], document_id=ids["green"], seen_at=NOW
                )
            )
            await connection.execute(
                insert(t.inbox_confirmations).values(
                    document_id=ids["yellow"], confirmed_by=ids["user"], confirmed_at=NOW
                )
            )

        await downgrade(empty_database, "0029")
        assert await stored() == before
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_spaces_get_members_and_back(self, empty_database: Database) -> None:
        """Revision 0033: default spaces become personal ones (a user without one gets one),
        owners and shares become members, names collide no more, the owner of a document is
        who uploaded it, user rules belong to their owner's personal space, and `owner` in templates
        is `uploaded_by`. The downgrade restores owners, shares and names."""
        await migrate(empty_database, "0032")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        names = ("alice", "bob", "carol", "alice_home", "bob_home", "taxes", "bobs_taxes")
        ids = {name: new_id() for name in names}
        ids |= {name: new_id() for name in ("kept", "rule", "global", "type")}
        ids |= {name: new_id() for name in ("bobs", "alices")}
        spaces = _before_0033(t.spaces)
        documents = _before_0033(t.documents)
        rules = _before_0033(t.rules)
        user = {"role": "user"}
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            *(
                (
                    t.users,
                    {"id": ids[name], "username": name, "username_key": name, "created_at": at}
                    | user,
                )
                for name, at in (
                    ("alice", NOW),
                    ("bob", NOW + timedelta(seconds=1)),
                    ("carol", NOW + timedelta(seconds=2)),
                )
            ),
            (spaces, {"id": ids["alice_home"], "owner_id": ids["alice"], "name_key": "default"}),
            (spaces, {"id": ids["bob_home"], "owner_id": ids["bob"], "name_key": "default"}),
            (
                spaces,
                {
                    "id": ids["taxes"],
                    "owner_id": ids["alice"],
                    "name": "Taxes",
                    "name_key": "taxes",
                    "is_default": False,
                },
            ),
            (
                spaces,
                {
                    "id": ids["bobs_taxes"],
                    "owner_id": ids["bob"],
                    "name": "taxes",
                    "name_key": "taxes",
                    "is_default": False,
                    "created_at": NOW + timedelta(hours=1),
                },
            ),
            (_SHARES, {"space_id": ids["taxes"], "user_id": ids["bob"], "level": "read"}),
            (_SHARES, {"space_id": ids["taxes"], "user_id": ids["carol"], "level": "read_write"}),
            (
                documents,
                {"id": ids["kept"], "owner_id": ids["alice"], "space_id": ids["alice_home"]},
            ),
            (
                documents,
                {
                    "id": ids["bobs"],
                    "owner_id": ids["bob"],
                    "space_id": ids["taxes"],
                    "sha256": "e" * 64,
                },
            ),
            (
                documents,
                {
                    "id": ids["alices"],
                    "owner_id": ids["alice"],
                    "space_id": ids["taxes"],
                    "sha256": "f" * 64,
                },
            ),
            (
                t.document_types,
                {
                    "id": ids["type"],
                    "name": "L",
                    "name_key": "l",
                    "title_pattern": "{{ owner }}: {{ title }}",
                },
            ),
            (rules, {"id": ids["rule"], "scope": "user", "owner_id": ids["bob"]}),
            (rules, {"id": ids["global"], "scope": "global"}),
            *(
                (
                    t.rule_versions,
                    {
                        "rule_id": ids[rule],
                        "number": 1,
                        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
                        "actions": [{"type": "force_review", "reason": "From {{ owner }}"}],
                    },
                )
                for rule in ("rule", "global")
            ),
            (
                t.processing_log,
                {
                    "document_id": ids["kept"],
                    "node": "apply_rules",
                    "model_version": "rules",
                    "input": {},
                    "output": {"rules": [{"rule_id": str(ids["rule"]), "scope": "user"}]},
                },
            ),
        ]
        await _insert(
            empty_database,
            [
                (table, {"current_version": 1} | values) if table is rules else (table, values)
                for table, values in rows
            ],
        )

        await migrate(empty_database)
        uow = SqlUnitOfWorkFactory(empty_database)
        async with uow() as unit:
            stored: dict[UUID, Space] = {space.id: space for space in await unit.spaces.list_all()}
            carol_home = await unit.spaces.get_personal(UserId(ids["carol"]))
            rule = await unit.rules.get(RuleId(ids["rule"]))
            everyone = await unit.rules.get(RuleId(ids["global"]))
            kind = await unit.document_types.get(DocumentTypeId(ids["type"]))
        async with empty_database.reading() as connection:
            placed = await _read_all(
                connection,
                select(t.documents.c.id, t.documents.c.space_id, t.documents.c.uploaded_by),
            )
        located = {id: space for id, space, _ in placed}
        uploaders = {id: uploader for id, _, uploader in placed}
        edit, read = SpaceRole.EDIT, SpaceRole.READ
        assert {space.id: (space.name, space.personal_of) for space in stored.values()} == {
            ids["alice_home"]: ("Personal", ids["alice"]),
            ids["bob_home"]: ("Personal", ids["bob"]),
            carol_home.id: ("Personal", ids["carol"]),
            ids["taxes"]: ("Taxes", None),
            ids["bobs_taxes"]: ("taxes (bob)", None),
        }
        assert stored[ids["taxes"]].members == {
            ids["alice"]: edit,
            ids["bob"]: read,
            ids["carol"]: edit,
        }
        assert stored[ids["bobs_taxes"]].members == {ids["bob"]: edit}
        assert carol_home.members == {ids["carol"]: edit}
        assert located == {
            ids["kept"]: ids["alice_home"],
            ids["bobs"]: ids["taxes"],
            ids["alices"]: ids["taxes"],
        }
        assert uploaders == {
            ids["kept"]: ids["alice"],
            ids["bobs"]: ids["bob"],
            ids["alices"]: ids["alice"],
        }
        assert (rule.scope, rule.space_id) == (RuleScope.SPACE, ids["bob_home"])
        assert (everyone.scope, everyone.space_id) == (RuleScope.GLOBAL, None)
        # Every version names the space its rule belongs to.
        assert (rule.current.space_id, everyone.current.space_id) == (ids["bob_home"], None)
        assert rule.definition.actions == (ForceReview("From {{ uploaded_by }}"),)
        assert kind.title_pattern == "{{ uploaded_by }}: {{ title }}"
        async with empty_database.reading() as connection:
            (output,) = (await connection.execute(select(t.processing_log.c.output))).scalars()
        assert output["rules"][0]["scope"] == "space"

        await downgrade(empty_database, "0032")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            owned = {
                row.id: (row.owner_id, row.name, row.is_default)
                for row in await connection.execute(select(spaces))
            }
            shares = set(await _read_all(connection, select(_SHARES)))
            owners = dict(await _read_all(connection, select(documents.c.id, documents.c.owner_id)))
            rule_owner, rule_scope = (
                await connection.execute(
                    select(rules.c.owner_id, rules.c.scope).where(rules.c.id == ids["rule"])
                )
            ).one()
            pattern = (
                await connection.execute(
                    select(t.document_types.c.title_pattern).where(
                        t.document_types.c.id == ids["type"]
                    )
                )
            ).scalar_one()
            (output,) = (await connection.execute(select(t.processing_log.c.output))).scalars()
        assert owned == {
            ids["alice_home"]: (ids["alice"], "Default", True),
            ids["bob_home"]: (ids["bob"], "Default", True),
            carol_home.id: (ids["carol"], "Default", True),
            ids["taxes"]: (ids["alice"], "Taxes", False),
            ids["bobs_taxes"]: (ids["bob"], "taxes (bob)", False),
        }
        assert shares == {
            (ids["taxes"], ids["bob"], "read"),
            (ids["taxes"], ids["carol"], "read_write"),
        }
        assert owners == {
            ids["kept"]: ids["alice"],
            ids["bobs"]: ids["bob"],
            ids["alices"]: ids["alice"],
        }
        assert (rule_owner, rule_scope) == (ids["bob"], "user")
        assert pattern == "{{ owner }}: {{ title }}"
        assert output["rules"][0]["scope"] == "user"

    async def test_a_document_without_uploader_belongs_to_its_space_s_owner_on_the_way_back(
        self, empty_database: Database
    ) -> None:
        """Going back, a document whose uploader is gone is owned by its space's owner."""
        await migrate(empty_database)
        uow = SqlUnitOfWorkFactory(empty_database)
        editor = await builders.seed_user(uow)
        shared = builders.space(editor, "Shared")
        orphan = builders.document(None, shared, content="orphan")
        async with uow() as unit:
            await unit.spaces.add(shared)
            await unit.documents.add(orphan)
            await unit.commit()
        await downgrade(empty_database, "0032")
        documents = _before_0033(t.documents)
        async with empty_database.reading() as connection:
            owner = (
                await connection.execute(
                    select(documents.c.owner_id).where(documents.c.id == orphan.id)
                )
            ).scalar_one()
        assert owner == editor.id

    async def test_chosen_names_stay_and_nothing_old_turns_new(
        self, empty_database: Database
    ) -> None:
        """Revision 0033 in place and built anew: names that collide get the owner's username,
        shortened to fit, never taking a name another space keeps; a space of one's own named
        "Personal" or "Default" is no obstacle. A document new for its owner is seen by the
        other editors of its space. Going back, a document is owned by its uploader only while
        they are a member of its space."""
        await migrate(empty_database, "0032")
        names: tuple[str, ...] = ("alice", "bob", "dave", "alice_home", "bob_home", "taxes")
        names += ("alice_personal", "bobs_taxes", "bobs_own", "long", "bobs_long")
        names += ("daves_default", "shared", "solo")
        ids = {name: new_id() for name in names}
        ids |= {name: new_id() for name in ("new", "old", "read_only", "foreign")}
        spaces = _before_0033(t.spaces)
        documents = _before_0033(t.documents)
        user = {"role": "user"}
        later = {"is_default": False, "created_at": NOW + timedelta(hours=1)}
        latest = {"is_default": False, "created_at": NOW + timedelta(hours=2)}
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            *(
                (
                    t.users,
                    {"id": ids[name], "username": name, "username_key": name, "created_at": at}
                    | user,
                )
                for name, at in (
                    ("alice", NOW),
                    ("bob", NOW + timedelta(seconds=1)),
                    ("dave", NOW + timedelta(seconds=2)),
                )
            ),
            (spaces, {"id": ids["alice_home"], "owner_id": ids["alice"], "name_key": "default"}),
            (spaces, {"id": ids["bob_home"], "owner_id": ids["bob"], "name_key": "default"}),
            *(
                (spaces, {"id": ids[key], "owner_id": ids[owner], "name": name} | extra)
                for key, owner, name, extra in (
                    ("alice_personal", "alice", "Personal", later),
                    ("taxes", "alice", "Taxes", later),
                    ("bobs_taxes", "bob", "taxes", latest),
                    ("bobs_own", "bob", "Taxes (bob)", latest | {"created_at": NOW}),
                    ("long", "alice", "L" * 200, later),
                    ("bobs_long", "bob", "l" * 200, latest),
                    ("daves_default", "dave", "Default", later),
                    ("shared", "alice", "Shared", later),
                    ("solo", "alice", "Solo", later),
                )
            ),
            (_SHARES, {"space_id": ids["taxes"], "user_id": ids["bob"], "level": "read_write"}),
            (_SHARES, {"space_id": ids["shared"], "user_id": ids["bob"], "level": "read"}),
            *(
                (
                    documents,
                    {"id": ids[key], "owner_id": ids[owner], "space_id": ids[space]}
                    | {"sha256": sha * 64, "new_at": new_at},
                )
                for key, owner, space, sha, new_at in (
                    ("new", "alice", "taxes", "a", NOW),
                    ("old", "alice", "taxes", "b", None),
                    ("read_only", "bob", "shared", "c", None),
                    ("foreign", "bob", "solo", "d", None),
                )
            ),
        ]
        await _insert(
            empty_database,
            [
                (table, values | {"name_key": values["name"].casefold()})
                if table is spaces and "name" in values
                else (table, values)
                for table, values in rows
            ],
        )

        await migrate(empty_database)
        uow = SqlUnitOfWorkFactory(empty_database)
        async with uow() as unit:
            stored: dict[UUID, Space] = {space.id: space for space in await unit.spaces.list_all()}
            daves_home = await unit.spaces.get_personal(UserId(ids["dave"]))
        async with empty_database.reading() as connection:
            seen = set(
                await _read_all(
                    connection,
                    select(
                        t.inbox_seen.c.user_id, t.inbox_seen.c.document_id, t.inbox_seen.c.silent
                    ),
                )
            )
        named = {key: stored[ids[key]].name for key in names if ids[key] in stored}
        assert named == {
            "alice_home": "Personal",
            "bob_home": "Personal",
            "alice_personal": "Personal",
            "taxes": "Taxes",
            "bobs_taxes": "taxes (bob 2)",
            "bobs_own": "Taxes (bob)",
            "long": "L" * 200,
            "bobs_long": "l" * 194 + " (bob)",
            "daves_default": "Default",
            "shared": "Shared",
            "solo": "Solo",
        }
        assert (daves_home.name, daves_home.personal_of) == ("Personal", ids["dave"])
        assert stored[ids["alice_personal"]].personal_of is None
        assert seen == {(ids["bob"], ids["new"], True)}  # silently: not done for him either

        await downgrade(empty_database, "0032")
        async with empty_database.reading() as connection:
            owners = dict(await _read_all(connection, select(documents.c.id, documents.c.owner_id)))
        assert owners == {
            ids["new"]: ids["alice"],
            ids["old"]: ids["alice"],
            ids["read_only"]: ids["bob"],
            ids["foreign"]: ids["alice"],
        }

    async def test_the_way_back_stops_where_0_4_could_not_load_it(
        self, empty_database: Database
    ) -> None:
        """A shared personal space and a global rule that files into a space stop the
        downgrade, with what to change first."""
        await migrate(empty_database)
        uow = SqlUnitOfWorkFactory(empty_database)
        owner = await builders.seed_user(uow)
        other = await builders.seed_user(uow)
        rule = new_id()
        async with uow() as unit:
            home = await unit.spaces.get_personal(owner.id)
            home.set_member(other.id, SpaceRole.READ)
            await unit.spaces.update(home)
            await unit.commit()
        await _insert(
            empty_database,
            [
                (t.rules, {"id": rule, "scope": "global", "current_version": 1}),
                (
                    t.rule_versions,
                    {
                        "rule_id": rule,
                        "number": 1,
                        "name": "Away",
                        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
                        "actions": [{"type": "set_space", "space_id": str(home.id)}],
                    },
                ),
            ],
        )
        with pytest.raises(RuntimeError) as stopped:
            await downgrade(empty_database, "0032")
        assert f"personal space of {owner.username} is shared" in str(stopped.value)
        assert "global rule 'Away'" in str(stopped.value)
        assert "set_space" in str(stopped.value)

    async def test_decided_spaces_are_kept_and_spaces_described(
        self, empty_database: Database
    ) -> None:
        """Revision 0034: a person's decisions on the space (an inbox confirmation, a move, a
        space chosen on upload) and a document taken over from another system have a decided
        space, at the latest decision; a metadata confirmation alone decides nothing, and
        rules that filed the document after the decision make it undecided again. Spaces get
        a description. The downgrade drops both columns."""
        await migrate(empty_database, "0033")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        names = ("user", "home", "confirmed", "inbox", "moved", "migrated", "refiled", "kept")
        ids = {name: new_id() for name in (*names, "plain")}
        documents = _before_0034(t.documents)
        filed = {"rules": [{"applied": [{"field": "space", "old": "a", "new": "b"}]}]}
        tagged = {"rules": [{"applied": [{"field": "tags", "old": None, "new": "t"}]}]}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["user"], "username": "u", "username_key": "u", "role": "user"},
                ),
                (
                    _before_0034(t.spaces),
                    {
                        "id": ids["home"],
                        "name": "Personal",
                        "name_key": "personal",
                        "personal_of": ids["user"],
                    },
                ),
                *(
                    (
                        documents,
                        {
                            "id": ids[name],
                            "uploaded_by": ids["user"],
                            "space_id": ids["home"],
                            "sha256": str(number) * 64,
                            "confirmed_at": confirmed,
                            "channel": channel,
                        },
                    )
                    for number, (name, confirmed, channel) in enumerate(
                        (
                            ("confirmed", NOW, "api"),
                            ("inbox", NOW, "api"),
                            ("moved", None, "api"),
                            ("migrated", NOW, "migration"),
                            ("refiled", NOW, "api"),
                            ("kept", NOW, "api"),
                            ("plain", None, "api"),
                        )
                    )
                ),
                *(
                    (
                        t.processing_log,
                        {
                            "document_id": ids[name],
                            "node": "apply_rules",
                            "model_version": version,
                            "input": {},
                            "output": output,
                            "run": 1,
                            "outcome": "ok",
                            "pipeline_version": "test",
                            "started_at": NOW + timedelta(hours=hours),
                        },
                    )
                    for name, version, hours, output in (
                        ("confirmed", "rules:change", 1, {}),
                        ("inbox", "person", 1, {}),
                        ("moved", "person:space", 1, {}),
                        ("moved", "person:space", 3, {}),
                        ("refiled", "person", 1, {}),
                        ("refiled", "rules", 2, filed),
                        ("kept", "person", 1, {}),
                        ("kept", "rules", 2, tagged),
                    )
                ),
            ],
        )

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            decided = dict(
                (
                    await connection.execute(
                        select(t.documents.c.id, t.documents.c.space_confirmed_at)
                    )
                ).all()
            )
            described = (await connection.execute(select(t.spaces.c.description))).scalars().all()
        assert decided == {
            ids["confirmed"]: None,
            ids["inbox"]: NOW + timedelta(hours=1),
            ids["moved"]: NOW + timedelta(hours=3),
            ids["migrated"]: NOW,
            ids["refiled"]: None,
            ids["kept"]: NOW + timedelta(hours=1),
            ids["plain"]: None,
        }
        assert described == [None]

        await downgrade(empty_database, "0033")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_users_get_profiles_and_back(self, empty_database: Database) -> None:
        """Revision 0035: users get display names and profiles, a contact's identifier may name
        a user; the identifiers of contacts stay. The downgrade drops all of it."""
        await migrate(empty_database, "0034")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("erika", "bob", "contact", "topic")}
        await _insert(
            empty_database,
            [
                *(
                    (
                        _before_0035(t.users),
                        {"id": ids[name], "username": name, "username_key": name, "role": "user"},
                    )
                    for name in ("erika", "bob")
                ),
                (t.contacts, {"id": ids["contact"], "name": "Insurer", "name_key": "insurer"}),
                (
                    t.tags,
                    {"id": ids["topic"], "name": "Health", "name_key": "health", "scope": "topic"},
                ),
                (
                    _before_0035(t.contact_identifiers),
                    {
                        "contact_id": ids["contact"],
                        "kind": "customer_number",
                        "value": "K4711",
                        "source": "manual",
                        "topic_id": ids["topic"],
                    },
                ),
            ],
        )

        await migrate(empty_database)
        await _insert(
            empty_database,
            [
                (t.user_profiles, {"user_id": ids["erika"], "email": "a@b.example", "version": 1}),
                *(  # an alias is private: two users may have the same
                    (
                        t.user_aliases,
                        {"user_id": ids[name], "name": "Ann", "name_key": "ann", "position": 0},
                    )
                    for name in ("erika", "bob")
                ),
                *(
                    (
                        t.user_identifiers,
                        {"user_id": ids[name], "kind": "iban", "value": "DE89370400440532013000"},
                    )
                    for name in ("erika", "bob")  # a joint account
                ),
            ],
        )
        async with empty_database.writing() as connection:
            await connection.execute(
                t.users.update()
                .where(t.users.c.id == ids["erika"])
                .values(display_name="Erika", display_name_key="erika")
            )
            await connection.execute(t.contact_identifiers.update().values(user_id=ids["erika"]))
        with pytest.raises(sa.exc.IntegrityError):
            async with empty_database.writing() as connection:
                await connection.execute(
                    t.users.update()
                    .where(t.users.c.id == ids["bob"])
                    .values(display_name="ERIKA", display_name_key="erika")
                )
        async with empty_database.reading() as connection:
            identifiers = await _read_all(
                connection,
                select(
                    t.contact_identifiers.c.value,
                    t.contact_identifiers.c.topic_id,
                    t.contact_identifiers.c.user_id,
                ),
            )
        assert identifiers == [("K4711", ids["topic"], ids["erika"])]

        await downgrade(empty_database, "0034")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            before = _before_0035(t.contact_identifiers)
            kept = await _read_all(connection, select(before.c.value, before.c.topic_id))
        assert kept == [("K4711", ids["topic"])]

    async def test_documents_keep_the_lane_of_their_first_run(
        self, empty_database: Database
    ) -> None:
        """Revision 0036: a document whose first run stopped has its lane as the first lane,
        one still in it none; for one that ran again the log of its first run tells (filed
        before all else, then failed, uncertain), without what a person or a change set off and
        without a text read again; where it tells nothing, the first lane stays unknown. The
        downgrade drops it."""
        await migrate(empty_database, "0035")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        states = {
            "running": (1, "processing", None),
            "green": (1, "completed", "green"),
            "yellow": (1, "review", "yellow"),
            "red": (1, "failed", "red"),
            "confirmed": (2, "completed", "green"),
            "retried": (2, "completed", "green"),
            "reprocessed": (2, "review", "yellow"),
            "changed": (2, "completed", "green"),
            "reparsed": (2, "completed", "green"),
            "settled": (2, "review", "yellow"),
            "caught_up": (2, "completed", "green"),
            "unknown": (3, "completed", "green"),
        }
        ids = {name: new_id() for name in (*states, "user", "home")}
        entries = [
            ("confirmed", 1, "judge", "uncertain", None, {}),
            ("confirmed", 2, "apply_rules", "ok", "person", {}),
            ("confirmed", 2, "file", "ok", None, {}),
            ("retried", 1, "ocr", "failed", None, {}),
            ("retried", 2, "file", "ok", None, {}),
            ("reprocessed", 1, "judge", "ok", None, {}),
            ("reprocessed", 1, "file", "ok", None, {}),
            ("reprocessed", 2, "judge", "uncertain", None, {}),
            ("changed", 1, "apply_rules", "uncertain", "rules:change", {}),
            ("changed", 1, "file", "ok", None, {}),
            ("reparsed", 1, "file", "ok", None, {}),
            ("reparsed", 1, "parse", "failed", None, {"reparse": True}),
            # The space rules settled the uncertain judge, so the first run was filed.
            ("settled", 1, "judge", "uncertain", None, {}),
            ("settled", 1, "apply_rules", "ok", None, {}),
            ("settled", 1, "file", "ok", None, {}),
            ("settled", 2, "judge", "uncertain", None, {}),
            # Rendering the pages again failed after the first run was filed.
            ("caught_up", 1, "file", "ok", None, {}),
            ("caught_up", 1, "pages", "failed", None, {}),
            ("unknown", 1, "receive", "ok", None, {}),
        ]
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["user"], "username": "u", "username_key": "u", "role": "user"},
                ),
                (
                    t.spaces,
                    {
                        "id": ids["home"],
                        "name": "Personal",
                        "name_key": "personal",
                        "personal_of": ids["user"],
                    },
                ),
                *(
                    (
                        _before_0036(t.documents),
                        {
                            "id": ids[name],
                            "space_id": ids["home"],
                            "sha256": format(number, "064x"),
                            "processing_run": run,
                            "processing_status": status,
                            "lane": lane,
                        },
                    )
                    for number, (name, (run, status, lane)) in enumerate(states.items())
                ),
                *(
                    (
                        t.processing_log,
                        {
                            "document_id": ids[name],
                            "run": run,
                            "node": node,
                            "outcome": outcome,
                            "model_version": version,
                            "input": input,
                            "output": {},
                        },
                    )
                    for name, run, node, outcome, version, input in entries
                ),
            ],
        )

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            first = dict(
                (await connection.execute(select(t.documents.c.id, t.documents.c.first_lane))).all()
            )
        assert first == {
            ids["running"]: None,
            ids["green"]: "green",
            ids["yellow"]: "yellow",
            ids["red"]: "red",
            ids["confirmed"]: "yellow",
            ids["retried"]: "red",
            ids["reprocessed"]: "green",
            ids["changed"]: "green",
            ids["reparsed"]: "green",
            ids["settled"]: "green",
            ids["caught_up"]: "green",
            ids["unknown"]: None,
        }

        await downgrade(empty_database, "0035")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_the_coalesce_key_of_revision_0037_comes_and_goes(
        self, empty_database: Database
    ) -> None:
        """Revision 0037: jobs get a coalesce key; those queued before have none. The
        downgrade drops it and keeps the jobs."""
        await migrate(empty_database, "0036")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        job = new_id()
        await _insert(
            empty_database,
            [(_before_0037(t.jobs), {"id": job, "kind": "search.index", "payload": {}})],
        )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            keys = (await connection.execute(select(t.jobs.c.id, t.jobs.c.coalesce_key))).all()
        assert [tuple(row) for row in keys] == [(job, None)]
        await downgrade(empty_database, "0036")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            assert (
                await connection.execute(select(_before_0037(t.jobs).c.id))
            ).scalars().all() == [job]

    async def test_the_reasons_of_revision_0038_come_and_go(self, empty_database: Database) -> None:
        """Revision 0038: log entries get their reasons with codes; the downgrade drops them."""
        await migrate(empty_database, "0037")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {
                    item["name"] for item in sa.inspect(sync).get_columns("processing_log")
                }
            )
        assert {"reason", "reasons"} <= columns
        await downgrade(empty_database, "0037")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_the_reasons_of_disabled_rules_of_revision_0039_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0039: a rule disabled automatically keeps why with its code; the downgrade
        drops it."""
        await migrate(empty_database, "0038")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_columns("rules")}
            )
        assert {"disabled_reason", "disabled_reasons"} <= columns
        await downgrade(empty_database, "0038")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_private_identifiers_of_revision_0040_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0040: identifiers keep their rows, a learned one without the spaces it was
        learned in until the next training; a user's numbers go with them. The downgrade drops
        the spaces and lets a deleted user's numbers name nobody again."""
        await migrate(empty_database, "0039")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("erika", "bob", "contact")}
        before = _before_0040(t.contact_identifiers)
        number = {"contact_id": ids["contact"], "kind": "customer_number", "source": "manual"}
        await _insert(
            empty_database,
            [
                *(
                    (
                        t.users,
                        {"id": ids[name], "username": name, "username_key": name, "role": "user"},
                    )
                    for name in ("erika", "bob")
                ),
                (t.contacts, {"id": ids["contact"], "name": "Insurer", "name_key": "insurer"}),
                (before, number | {"value": "K4711", "user_id": ids["erika"]}),
                (before, number | {"value": "K0815", "user_id": ids["bob"]}),
                (before, number | {"value": "K1", "source": "learned"}),
            ],
        )

        await migrate(empty_database)
        identifiers = t.contact_identifiers
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(identifiers.c.value, identifiers.c.user_id, identifiers.c.learned_in),
            )
        assert sorted(rows, key=str) == sorted(
            [("K4711", ids["erika"], None), ("K0815", ids["bob"], None), ("K1", None, None)],
            key=str,
        )
        async with empty_database.writing() as connection:
            await connection.execute(sa.delete(t.users).where(t.users.c.id == ids["erika"]))
        async with empty_database.reading() as connection:
            kept = await _read_all(connection, select(identifiers.c.value))
        assert sorted(kept) == [("K0815",), ("K1",)]

        await downgrade(empty_database, "0039")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
        async with empty_database.writing() as connection:
            await connection.execute(sa.delete(t.users).where(t.users.c.id == ids["bob"]))
        async with empty_database.reading() as connection:
            kept = await _read_all(connection, select(before.c.value, before.c.user_id))
        assert sorted(kept) == [("K0815", None), ("K1", None)]

    async def test_the_job_times_of_revision_0041_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0041: jobs keep when they started and finished and what they did; those
        from before have none. The downgrade drops the three and keeps the jobs."""
        await migrate(empty_database, "0040")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        job = new_id()
        await _insert(
            empty_database,
            [
                (
                    _before_0041(t.jobs),
                    {
                        "id": job,
                        "kind": "search.index",
                        "payload": {},
                        "status": "done",
                        "attempts": 1,
                        "run_at": NOW,
                    },
                )
            ],
        )
        await migrate(empty_database)
        jobs = t.jobs
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(jobs.c.id, jobs.c.started_at, jobs.c.finished_at, jobs.c.result),
            )
        assert rows == [(job, None, None, None)]
        await downgrade(empty_database, "0040")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            assert (
                await connection.execute(select(_before_0041(t.jobs).c.id))
            ).scalars().all() == [job]

    async def test_revision_0042_reads_first_runs_and_verdicts_from_the_log(
        self, empty_database: Database
    ) -> None:
        """Revision 0042: the first run of each document whose first lane is known, from the
        log of its run 1 up to its stop; the verdicts of people on documents of the web and the
        API, by the log and the values the documents hold now. The downgrade drops both."""
        await migrate(empty_database, "0041")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        names: tuple[str, ...] = ("green", "yellow", "red", "unknown", "unreceived")
        names += ("confirmed", "reprocessed", "moved", "uploaded", "early", "migrated", "tagged")
        names += ("kept", "stays", "topical", "ruled", "asked", "stale", "catching", "running")
        ids = {name: new_id() for name in (*names, "user", "home", "other", "c1", "c2", "tag")}
        ids |= {name: new_id() for name in ("auto", "topic", "field")}
        c1, c2 = str(ids["c1"]), str(ids["c2"])
        second = timedelta(seconds=1)

        def checks(*items: dict[str, Any]) -> dict[str, Any]:
            return {"fields": list(items)}

        candidates = [
            {"value": c1, "label": "C1", "sources": [{"signal": "signal_llm", "names": True}]},
            {
                "value": c2,
                "label": "C2",
                "sources": [{"signal": "signal_classifier", "names": True}],
            },
        ]
        unsure_contact = {
            "field": "contact",
            "outcome": "uncertain",
            "suggestion": c1,
            "candidates": candidates,
        }
        sure_contact = {"field": "contact", "outcome": "ok", "value": c1, "candidates": candidates}
        unsure_date = {"field": "document_date", "outcome": "uncertain", "suggestion": None}
        sure_date = {"field": "document_date", "outcome": "ok", "value": "2026-09-01"}
        tags = {"field": "tags", "outcome": "ok", "value": []}
        home, other = str(ids["home"]), str(ids["other"])
        stays = {  # the judge was sure it lies right: no value, but the classifier named it
            "field": "space",
            "outcome": "ok",
            "value": None,
            "candidates": [
                {
                    "value": home,
                    "label": "Home",
                    "sources": [{"signal": "signal_classifier", "names": True}],
                }
            ],
        }
        asked = {"field": "space", "outcome": "uncertain", "suggestion": other}
        topical = {
            "field": "topic",
            "outcome": "ok",
            "value": None,
            "suggestion": str(ids["topic"]),
        }
        tagged_auto = {
            "field": "tags",
            "outcome": "ok",
            "value": [],
            "suggestion": [str(ids["auto"])],
        }
        amount = {"field": f"field:{ids['field']}", "outcome": "ok", "value": "12.50"}
        change = {"trigger": "change", "actor": str(ids["user"])}
        # (document, run, node, outcome, version, input, output, started after NOW, duration)
        entries: list[tuple[str, int, str, str, str | None, dict[str, Any], dict[str, Any]]] = []
        times: list[tuple[timedelta, timedelta]] = []

        def log(
            name: str,
            run: int,
            node: str,
            outcome: str = "ok",
            version: str | None = None,
            input: dict[str, Any] | None = None,
            output: dict[str, Any] | None = None,
            *,
            at: timedelta = timedelta(0),
            took: timedelta = second,
        ) -> None:
            entries.append((name, run, node, outcome, version, input or {}, output or {}))
            times.append((at, took))

        log("green", 1, "receive")
        log("green", 1, "ocr", at=10 * second, took=5 * second)
        log("green", 1, "file", at=30 * second, took=2 * second)
        log("green", 1, "parse", input={"reparse": True}, at=timedelta(days=1))
        log("green", 1, "pages", at=timedelta(days=2))  # a catch-up after the stop
        log("yellow", 1, "receive")
        log("yellow", 1, "judge", "uncertain", at=5 * second)
        log("yellow", 1, "apply_rules", at=9 * second)
        log("yellow", 2, "apply_rules", version="person", at=timedelta(hours=1))
        log("red", 1, "receive")
        log("red", 1, "ocr", "failed", at=2 * second, took=3 * second)
        log("red", 1, "pages", at=2 * second, took=8 * second)  # ran on after the failure
        log("unknown", 1, "receive")
        log("unreceived", 1, "file")
        # Confirmed in the inbox: the suggested contact entered, a date added.
        log("confirmed", 1, "receive")
        log(
            "confirmed",
            1,
            "judge",
            "uncertain",
            "llm",
            output=checks(unsure_contact, unsure_date, tags),
        )
        log("confirmed", 1, "apply_rules", at=2 * second)
        entered = {"accepted": [], "entered": ["contact", "document_date"], "kept": []}
        log("confirmed", 2, "judge", version="person", output=entered, at=timedelta(hours=1))
        log(
            "confirmed",
            2,
            "apply_rules",
            version="person",
            output={
                "accepted": [],
                "entered": [],
                "kept": [],
                "changed": ["contact", "document_date"],
                "corrected": ["contact", "document_date"],
            },
            at=timedelta(hours=1),
        )
        log("confirmed", 2, "file", at=timedelta(hours=1))
        # Changed in the document view, then processed again: the new value is not known.
        log("reprocessed", 1, "receive")
        log("reprocessed", 1, "judge", version="llm", output=checks(sure_contact, sure_date))
        log("reprocessed", 1, "file", at=second)
        record = {"changed": ["contact"], "corrected": ["contact"]}
        log(
            "reprocessed",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, **record},
            at=timedelta(hours=1),
        )
        log(
            "reprocessed",
            2,
            "judge",
            version="llm",
            output=checks(sure_contact),
            at=timedelta(hours=2),
        )
        moving = {"trigger": "move", "actor": str(ids["user"]), "space_id": str(ids["other"])}
        log("moved", 1, "receive")
        log("moved", 1, "file", at=second)
        log("moved", 1, "apply_rules", version="person:space", input=moving, at=timedelta(hours=1))
        upload = {"trigger": "upload", "actor": str(ids["user"]), "space_id": str(ids["home"])}
        log("uploaded", 1, "apply_rules", version="person:space", input=upload)
        log("uploaded", 1, "receive")
        log("uploaded", 1, "file", at=second)
        log(
            "uploaded",
            1,
            "apply_rules",
            version="person:space",
            input=moving,
            at=timedelta(hours=1),
        )
        # A date set while the first run ran, before it stopped.
        log("early", 1, "receive")
        log(
            "early",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, "changed": ["document_date"]},
            at=second,
        )
        log("early", 1, "file", at=2 * second)
        log("migrated", 1, "receive")
        log("migrated", 1, "file", at=second)
        log(
            "migrated",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, **record},
            at=timedelta(hours=1),
        )
        status = {"changed": ["tags"], "tags_added": [str(ids["tag"])], "tags_removed": []}
        log("tagged", 1, "receive")
        log("tagged", 1, "file", at=second)
        log(
            "tagged",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, **status},
            at=timedelta(hours=1),
        )

        # Kept in the inbox: the contact the automation set stays, judged against its signals.
        log("kept", 1, "receive")
        log("kept", 1, "judge", "uncertain", "llm", output=checks(sure_contact, unsure_date))
        log("kept", 1, "apply_rules", at=2 * second)
        log(
            "kept",
            2,
            "judge",
            version="person",
            output={"accepted": [], "entered": ["document_date"], "kept": ["contact"]},
            at=timedelta(hours=1),
        )
        log(
            "kept",
            2,
            "apply_rules",
            version="person",
            output={"accepted": [], "entered": [], "kept": [], "changed": ["document_date"]},
            at=timedelta(hours=1),
        )
        # The space the judge left where it lay, confirmed: taken, the classifier's hit counted.
        log("stays", 1, "receive")
        log("stays", 1, "judge", "uncertain", "llm", output=checks(unsure_date, stays))
        log("stays", 1, "apply_rules", at=2 * second)
        log(
            "stays",
            2,
            "apply_rules",
            version="person",
            output={"accepted": [], "entered": ["document_date"], "kept": []},
            at=timedelta(hours=1),
        )
        # A topic and a tag the judge suggested beside its OK checks, taken at the confirmation.
        log("topical", 1, "receive")
        log(
            "topical",
            1,
            "judge",
            "uncertain",
            "llm",
            output=checks(unsure_date, topical, tagged_auto, amount),
        )
        log("topical", 1, "apply_rules", at=2 * second)
        log(
            "topical",
            2,
            "apply_rules",
            version="person",
            output={
                "accepted": [],
                "entered": ["document_date", "topic", "tags"],
                "kept": [],
                "changed": ["document_date", "topic", "tags"],
                "corrected": ["topic", "tags"],
            },
            at=timedelta(hours=1),
        )
        # A tag a person added in the document view, then one a rule applied: the value now is
        # not the person's any more; `corrected` tells.
        log("ruled", 1, "receive")
        log("ruled", 1, "judge", version="llm", output=checks(sure_contact, tags))
        log("ruled", 1, "file", at=second)
        log(
            "ruled",
            1,
            "apply_rules",
            version="rules:change",
            input={
                **change,
                "changed": ["tags"],
                "corrected": ["tags"],
                "tags_added": [str(ids["auto"])],
                "tags_removed": [],
            },
            at=timedelta(hours=1),
        )
        log(
            "ruled",
            1,
            "apply_rules",
            version="rules:apply",
            input={"trigger": "apply", "actor": str(ids["user"])},
            output={
                "rules": [
                    {
                        "rule_id": str(new_id()),
                        "applied": [{"field": "tags", "old": None, "new": str(ids["tag"])}],
                        "notes": [],
                    }
                ]
            },
            at=timedelta(hours=2),
        )
        # Chosen on upload, but the judge asked about the space: the answer is a verdict.
        log("asked", 1, "apply_rules", version="person:space", input=upload)
        log("asked", 1, "receive")
        log("asked", 1, "judge", "uncertain", "llm", output=checks(asked))
        log("asked", 1, "apply_rules", at=2 * second)
        log(
            "asked",
            2,
            "judge",
            version="person",
            output={"accepted": ["space"], "entered": [], "kept": []},
            at=timedelta(hours=1),
        )
        log(
            "asked",
            2,
            "apply_rules",
            version="person",
            output={"accepted": [], "entered": [], "kept": [], "space_id": other},
            at=timedelta(hours=1),
        )
        # No receiving in the log (from before the graph): the stop is not known, the run is
        # over (its first lane is), so a change in run 1 is judged, not early.
        log("stale", 1, "judge", version="llm", output=checks(sure_contact, sure_date))
        log("stale", 1, "file", at=second)
        log(
            "stale",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, "changed": ["document_date"], "corrected": ["document_date"]},
            at=timedelta(hours=1),
        )
        # Yellow, with pages rendered two days later (`render-pages`, in run 1): not the stop.
        log("catching", 1, "receive")
        log("catching", 1, "judge", "uncertain", at=5 * second)
        log("catching", 1, "pages", at=timedelta(days=2))
        # Still in its first run: a change now comes before the stop.
        log("running", 1, "receive")
        log(
            "running",
            1,
            "apply_rules",
            version="rules:change",
            input={**change, "changed": ["document_date"]},
            at=second,
        )

        lanes: dict[str, str | None] = {"green": "green", "yellow": "yellow", "red": "red"}
        lanes["unreceived"] = "green"
        lanes |= dict.fromkeys(("kept", "stays", "topical", "ruled", "asked", "stale"), "green")
        lanes |= {"catching": "yellow", "running": None}
        lanes |= dict.fromkeys(("confirmed", "reprocessed", "moved", "uploaded"), "green")
        lanes |= dict.fromkeys(("early", "migrated", "tagged"), "green")
        holds: dict[str, dict[str, Any]] = {
            "confirmed": {"contact_id": ids["c1"], "document_date": date(2026, 10, 1)},
            "kept": {"contact_id": ids["c1"], "document_date": date(2026, 10, 1)},
            "stays": {"document_date": date(2026, 10, 1)},
            "topical": {"document_date": date(2026, 10, 1), "topic_id": ids["topic"]},
            "ruled": {"contact_id": ids["c1"]},
            "asked": {"space_id": ids["other"]},
            "stale": {"contact_id": ids["c1"], "document_date": date(2026, 9, 2)},
            "reprocessed": {"contact_id": ids["c1"], "document_date": date(2026, 9, 1)},
            "moved": {"space_id": ids["other"]},
            "uploaded": {"space_id": ids["other"]},
        }
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["user"], "username": "u", "username_key": "u", "role": "user"},
                ),
                (
                    t.spaces,
                    {
                        "id": ids["home"],
                        "name": "Personal",
                        "name_key": "personal",
                        "personal_of": ids["user"],
                    },
                ),
                (t.spaces, {"id": ids["other"], "name": "Other", "name_key": "other"}),
                (t.contacts, {"id": ids["c1"], "name": "C1", "name_key": "c1"}),
                (t.contacts, {"id": ids["c2"], "name": "C2", "name_key": "c2"}),
                (
                    t.tags,
                    {
                        "id": ids["tag"],
                        "name": "to pay",
                        "name_key": "to pay",
                        "assignment": "manual",
                    },
                ),
                (t.tags, {"id": ids["auto"], "name": "invoice", "name_key": "invoice"}),
                (
                    t.tags,
                    {"id": ids["topic"], "name": "work", "name_key": "work", "scope": "topic"},
                ),
                *(
                    (
                        t.documents,
                        {
                            "id": ids[name],
                            "space_id": ids["home"],
                            "sha256": format(number, "064x"),
                            "processing_status": "completed",
                            "lane": lanes.get(name),
                            "first_lane": "yellow"
                            if name in ("confirmed", "kept", "stays", "topical", "asked")
                            else lanes.get(name),
                            "processing_run": 2
                            if name in ("confirmed", "kept", "stays", "topical", "asked", "yellow")
                            else 1,
                            "channel": "migration" if name == "migrated" else "web",
                            **holds.get(name, {}),
                        },
                    )
                    for number, name in enumerate(names)
                ),
                *(
                    (
                        t.processing_log,
                        {
                            "document_id": ids[name],
                            "run": run,
                            "node": node,
                            "outcome": outcome,
                            "model_version": version,
                            "input": input,
                            "output": output,
                            "started_at": NOW + at,
                            "duration_us": took // timedelta(microseconds=1),
                        },
                    )
                    for (name, run, node, outcome, version, input, output), (at, took) in zip(
                        entries, times, strict=True
                    )
                ),
                (t.document_tags, {"document_id": ids["topical"], "tag_id": ids["auto"]}),
                (t.document_tags, {"document_id": ids["ruled"], "tag_id": ids["auto"]}),
                (t.document_tags, {"document_id": ids["ruled"], "tag_id": ids["tag"]}),
            ],
        )

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            runs = {
                row.document_id: (row.started_at, row.stopped_at, row.steps)
                for row in await connection.execute(select(t.first_runs))
            }
            verdicts = {
                (row.document_id, row.field): (
                    row.verdict,
                    row.decision,
                    row.signal_llm,
                    row.signal_classifier,
                )
                for row in await connection.execute(select(_before_0054(t.field_verdicts)))
            }
        micros = 1_000_000
        assert runs == {
            ids["green"]: (
                NOW,
                NOW + 32 * second,
                {"receive": micros, "ocr": 5 * micros, "file": 2 * micros},
            ),
            ids["yellow"]: (
                NOW,
                NOW + 10 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["red"]: (NOW, NOW + 5 * second, {"receive": micros, "ocr": 3 * micros}),
            ids["confirmed"]: (
                NOW,
                NOW + 3 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["reprocessed"]: (
                NOW,
                NOW + 2 * second,
                {"receive": micros, "judge": micros, "file": micros},
            ),
            ids["moved"]: (NOW, NOW + 2 * second, {"receive": micros, "file": micros}),
            ids["uploaded"]: (NOW, NOW + 2 * second, {"receive": micros, "file": micros}),
            ids["early"]: (NOW, NOW + 3 * second, {"receive": micros, "file": micros}),
            ids["migrated"]: (NOW, NOW + 2 * second, {"receive": micros, "file": micros}),
            ids["tagged"]: (NOW, NOW + 2 * second, {"receive": micros, "file": micros}),
            ids["kept"]: (
                NOW,
                NOW + 3 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["stays"]: (
                NOW,
                NOW + 3 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["topical"]: (
                NOW,
                NOW + 3 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["ruled"]: (
                NOW,
                NOW + 2 * second,
                {"receive": micros, "judge": micros, "file": micros},
            ),
            ids["asked"]: (
                NOW,
                NOW + 3 * second,
                {"receive": micros, "judge": micros, "apply_rules": micros},
            ),
            ids["catching"]: (NOW, NOW + 6 * second, {"receive": micros, "judge": micros}),
        }
        assert verdicts == {
            (ids["yellow"], "space"): ("taken", "inbox", None, None),
            (ids["confirmed"], "contact"): ("accepted", "inbox", True, False),
            (ids["confirmed"], "document_date"): ("added", "inbox", None, None),
            (ids["confirmed"], "space"): ("taken", "inbox", None, None),
            (ids["reprocessed"], "contact"): ("corrected", "change", None, None),
            (ids["reprocessed"], "document_date"): ("taken", "change", None, None),
            (ids["moved"], "space"): ("corrected", "move", None, None),
            (ids["early"], "document_date"): ("early", "change", None, None),
            (ids["kept"], "contact"): ("taken", "inbox", True, False),
            (ids["kept"], "document_date"): ("added", "inbox", None, None),
            (ids["kept"], "space"): ("taken", "inbox", None, None),
            (ids["stays"], "document_date"): ("added", "inbox", None, None),
            (ids["stays"], "space"): ("taken", "inbox", None, True),
            (ids["topical"], "document_date"): ("added", "inbox", None, None),
            (ids["topical"], "topic"): ("accepted", "inbox", None, None),
            (ids["topical"], "tags"): ("accepted", "inbox", None, None),
            (ids["topical"], "space"): ("taken", "inbox", None, None),
            (ids["topical"], f"field:{ids['field']}"): ("taken", "inbox", None, None),
            (ids["ruled"], "contact"): ("taken", "change", True, False),
            (ids["ruled"], "tags"): ("added", "change", None, None),
            (ids["asked"], "space"): ("accepted", "inbox", None, None),
            (ids["stale"], "contact"): ("taken", "change", True, False),
            (ids["stale"], "document_date"): ("corrected", "change", None, None),
            (ids["running"], "document_date"): ("early", "change", None, None),
        }

        await downgrade(empty_database, "0041")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_webhook_headers_of_revision_0043_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0043: webhooks keep their secret and get no headers; a webhook may go
        unsigned. The downgrade drops the headers and the unsigned webhooks with their
        deliveries."""
        await migrate(empty_database, "0042")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "signed", "unsigned")}
        webhook = {
            "owner_id": ids["user"],
            "name": "n8n",
            "url": "https://example.org/hook",
            "event_types": ["*"],
            "active": True,
            "failed_streak": 0,
            "created_at": NOW,
            "updated_at": NOW,
            "version": 1,
        }
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {
                        "id": ids["user"],
                        "username": "erika",
                        "username_key": "erika",
                        "role": "user",
                    },
                ),
                (_before_0043(t.webhooks), webhook | {"id": ids["signed"], "secret": b"s"}),
            ],
        )

        await migrate(empty_database)
        webhooks = t.webhooks
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(
                    webhooks.c.id, webhooks.c.secret, webhooks.c.header_names, webhooks.c.headers
                ),
            )
        assert rows == [(ids["signed"], b"s", [], None)]
        delivery = {
            "event_id": new_id(),
            "event_type": "document.filed",
            "attempt": 1,
            "started_at": NOW,
            "duration_ms": 1,
            "outcome": "delivered",
        }
        await _insert(
            empty_database,
            [
                (
                    webhooks,
                    webhook
                    | {
                        "id": ids["unsigned"],
                        "secret": None,
                        "header_names": ["X"],
                        "headers": b"h",
                    },
                ),
                (t.webhook_deliveries, delivery | {"id": new_id(), "webhook_id": ids["signed"]}),
                (t.webhook_deliveries, delivery | {"id": new_id(), "webhook_id": ids["unsigned"]}),
            ],
        )

        await downgrade(empty_database, "0042")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            kept = await _read_all(connection, select(_before_0043(webhooks).c.id))
            delivered = await _read_all(connection, select(t.webhook_deliveries.c.webhook_id))
        assert kept == [(ids["signed"],)]
        assert delivered == [(ids["signed"],)]

    async def test_webhook_bodies_of_revision_0044_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0044: webhooks stay thin; the downgrade drops the body and its template."""
        await migrate(empty_database, "0043")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "webhook")}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {
                        "id": ids["user"],
                        "username": "erika",
                        "username_key": "erika",
                        "role": "user",
                    },
                ),
                (
                    _before_0044(t.webhooks),
                    {
                        "id": ids["webhook"],
                        "owner_id": ids["user"],
                        "name": "n8n",
                        "url": "https://example.org/hook",
                        "event_types": ["*"],
                        "header_names": [],
                        "active": True,
                        "failed_streak": 0,
                        "created_at": NOW,
                        "updated_at": NOW,
                        "version": 1,
                    },
                ),
            ],
        )
        await migrate(empty_database)
        webhooks = t.webhooks
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection, select(webhooks.c.id, webhooks.c.body, webhooks.c.body_template)
            )
        assert rows == [(ids["webhook"], "thin", None)]
        await downgrade(empty_database, "0043")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_tasks_of_revision_0045_come_and_go(self, empty_database: Database) -> None:
        """Revision 0045: existing webhooks take 4 tasks at a time; the tasks have a table of
        their own; the downgrade drops both."""
        await migrate(empty_database, "0044")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "webhook")}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {
                        "id": ids["user"],
                        "username": "erika",
                        "username_key": "erika",
                        "role": "user",
                    },
                ),
                (
                    _before_0045(t.webhooks),
                    {
                        "id": ids["webhook"],
                        "owner_id": ids["user"],
                        "name": "n8n",
                        "url": "https://example.org/hook",
                        "event_types": ["*"],
                        "header_names": [],
                        "body": "thin",
                        "active": True,
                        "failed_streak": 0,
                        "created_at": NOW,
                        "updated_at": NOW,
                        "version": 1,
                    },
                ),
            ],
        )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rows = await _read_all(connection, select(t.webhooks.c.id, t.webhooks.c.max_open_tasks))
            tasks = await _read_all(connection, select(t.tasks.c.id))
        assert (rows, tasks) == ([(ids["webhook"], 4)], [])
        await downgrade(empty_database, "0044")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_model_calls_of_revision_0046_come_and_go(self, empty_database: Database) -> None:
        """Revision 0046: existing webhooks serve as no model call; existing tasks keep an empty
        context; the downgrade drops the columns."""
        await migrate(empty_database, "0045")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "webhook", "task")}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {
                        "id": ids["user"],
                        "username": "erika",
                        "username_key": "erika",
                        "role": "user",
                    },
                ),
                (
                    _before_0046(t.webhooks),
                    {
                        "id": ids["webhook"],
                        "owner_id": ids["user"],
                        "name": "n8n",
                        "url": "https://example.org/hook",
                        "event_types": [],
                        "header_names": [],
                        "body": "thin",
                        "max_open_tasks": 4,
                        "active": True,
                        "failed_streak": 0,
                        "created_at": NOW,
                        "updated_at": NOW,
                        "version": 1,
                    },
                ),
                (
                    _before_0046(t.tasks),
                    {
                        "id": ids["task"],
                        "kind": "rule.ask",
                        "document_id": new_id(),
                        "node": "apply_rules",
                        "run": 1,
                        "webhook_id": ids["webhook"],
                        "owner_id": ids["user"],
                        "timeout_seconds": 300,
                        "status": "queued",
                        "created_at": NOW,
                        "version": 1,
                    },
                ),
            ],
        )
        await migrate(empty_database)
        webhooks, tasks = t.webhooks, t.tasks
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(webhooks.c.model_call, webhooks.c.model_call_timeout_seconds),
            )
            contexts = await _read_all(connection, select(tasks.c.context))
        assert (rows, contexts) == ([(None, None)], [({},)])
        await downgrade(empty_database, "0045")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_document_identifiers_become_facts_with_revision_0047_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0047: each identifier a document showed becomes its fact, with the role of
        its kind, as found by the patterns of the text; the downgrade keeps kind and value of
        every fact but those a person rejected."""
        await migrate(empty_database, "0046")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        ids = {name: new_id() for name in ("user", "space", "document")}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {
                        "id": ids["user"],
                        "username": "erika",
                        "username_key": "erika",
                        "role": "user",
                    },
                ),
                (
                    t.spaces,
                    {
                        "id": ids["space"],
                        "name": "Erika",
                        "name_key": "erika",
                        "personal_of": ids["user"],
                        "created_at": NOW,
                        "version": 1,
                    },
                ),
                (
                    t.documents,
                    {
                        "id": ids["document"],
                        "space_id": ids["space"],
                        "sha256": "0" * 64,
                        "title": "Rechnung",
                    },
                ),
                *(
                    (_DOCUMENT_IDENTIFIERS, {"document_id": ids["document"], "kind": k, "value": v})
                    for k, v in (("iban", "DE02120300000000202051"), ("tax_id", "12345678995"))
                ),
            ],
        )
        await migrate(empty_database, "0095")
        facts = _FACTS_UNTIL_0096
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(
                    facts.c.kind,
                    facts.c.role,
                    facts.c.origins,
                    facts.c.written,
                    facts.c.position,
                    facts.c.state,
                ).order_by(facts.c.kind),
            )
        assert rows == [
            ("iban", "contact", "pattern", None, None, "found"),
            ("tax_id", "person", "pattern", None, None, "found"),
        ]
        async with empty_database.writing() as connection:
            await connection.execute(
                sa.update(facts).where(facts.c.kind == "tax_id").values(state="rejected")
            )
        await downgrade(empty_database, "0046")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            kept = await _read_all(
                connection, select(_DOCUMENT_IDENTIFIERS.c.kind, _DOCUMENT_IDENTIFIERS.c.value)
            )
        assert kept == [("iban", "DE02120300000000202051")]

    async def test_relate_comes_before_the_rules_with_revision_0050_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0050: a document whose rules ran has `relate` skipped; one whose rules wait
        has it waiting, its rules' job dropped and one for `relate` once its fields are read.
        The downgrade drops the node and gives the waiting rules their job again."""
        await migrate(empty_database, "0049")
        ids = {name: new_id() for name in ("user", "space", "done", "waiting")}

        def state(status: str, outcome: str | None = None) -> dict[str, Any]:
            return {"status": status, "outcome": outcome, "started_at": None, "finished_at": None}

        ok = state("done", "ok")
        before = ("receive", "ocr", "pages", "parse", *_SIGNALS, "judge", "fields")
        graphs = {
            "done": {**dict.fromkeys(before, ok), "apply_rules": ok, "file": ok},
            "waiting": {
                **dict.fromkeys(before, ok),
                "apply_rules": state("waiting"),
                "file": state("waiting"),
            },
        }
        waiting = str(ids["waiting"])
        rows: list[tuple[sa.TableClause | sa.Table, dict[str, Any]]] = [
            (t.users, {"id": ids["user"], "username": "a", "username_key": "a", "role": "user"}),
            (
                t.spaces,
                {
                    "id": ids["space"],
                    "name": "A",
                    "name_key": "a",
                    "personal_of": ids["user"],
                    "created_at": NOW,
                    "version": 1,
                },
            ),
            *(
                (
                    t.documents,
                    {
                        "id": ids[name],
                        "space_id": ids["space"],
                        "sha256": str(number) * 64,
                        "title": name,
                        "processing_nodes": graph,
                    },
                )
                for number, (name, graph) in enumerate(graphs.items())
            ),
            (
                t.jobs,
                {
                    "id": new_id(),
                    "kind": "pipeline.node",
                    "payload": {"document_id": waiting, "node": "apply_rules", "run": 1},
                    "dedup_key": f"{waiting}:1:apply_rules",
                    "status": "queued",
                    "attempts": 0,
                    "run_at": NOW,
                },
            ),
        ]
        await _insert(empty_database, rows)

        async def stored() -> tuple[dict[Any, Any], list[Any]]:
            async with empty_database.reading() as connection:
                documents = (
                    await connection.execute(
                        select(t.documents.c.id, t.documents.c.processing_nodes)
                    )
                ).all()
                jobs = (
                    await connection.execute(
                        select(t.jobs.c.dedup_key).where(t.jobs.c.status == "queued")
                    )
                ).all()
            return {id: nodes for id, nodes in documents}, sorted(row[0] for row in jobs)

        await migrate(empty_database)
        nodes, jobs = await stored()
        assert nodes[ids["done"]]["relate"]["status"] == "skipped"
        assert nodes[ids["waiting"]]["relate"]["status"] == "waiting"
        assert jobs == [f"{waiting}:1:relate"]

        await downgrade(empty_database, "0049")
        nodes, jobs = await stored()
        assert nodes[ids["done"]] == graphs["done"]
        assert nodes[ids["waiting"]] == graphs["waiting"]
        assert jobs == [f"{waiting}:1:apply_rules"]

    async def test_tax_numbers_name_nobody_after_revision_0055(
        self, empty_database: Database
    ) -> None:
        """Revision 0055: a learned tax number names nobody and keeps its spaces; one a user
        entered as theirs is dropped. Other numbers keep their user; the downgrade changes
        nothing."""
        await migrate(empty_database, "0054")
        ids = {name: new_id() for name in ("erika", "contact", "space")}
        number = {"contact_id": ids["contact"], "kind": "tax_number"}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["erika"], "username": "a", "username_key": "a", "role": "user"},
                ),
                (t.contacts, {"id": ids["contact"], "name": "Insurer", "name_key": "insurer"}),
                (
                    t.contact_identifiers,
                    number
                    | {
                        "value": "6420000010",
                        "source": "learned",
                        "user_id": ids["erika"],
                        "learned_in": [str(ids["space"])],
                    },
                ),
                (
                    t.contact_identifiers,
                    number | {"value": "03148103084", "source": "manual", "user_id": ids["erika"]},
                ),
                (t.contact_identifiers, number | {"value": "2713100040", "source": "manual"}),
                (
                    t.contact_identifiers,
                    number
                    | {
                        "kind": "customer_number",
                        "value": "K4711",
                        "source": "learned",
                        "user_id": ids["erika"],
                    },
                ),
            ],
        )

        async def stored() -> list[tuple[Any, ...]]:
            identifiers = t.contact_identifiers
            async with empty_database.reading() as connection:
                return sorted(
                    await _read_all(
                        connection,
                        select(
                            identifiers.c.value, identifiers.c.user_id, identifiers.c.learned_in
                        ),
                    ),
                    key=str,
                )

        expected = sorted(
            [
                ("6420000010", None, [str(ids["space"])]),
                ("2713100040", None, None),
                ("K4711", ids["erika"], None),
            ],
            key=str,
        )
        await migrate(empty_database, "0055")  # 0072 drops tax numbers from contacts
        assert await stored() == expected

        await downgrade(empty_database, "0054")
        assert await stored() == expected

    async def test_one_contract_number_after_revision_0071(self, empty_database: Database) -> None:
        """Revision 0071: policy, membership and loan numbers become contract numbers
        everywhere; where a value stands twice, the one a person decided stays."""
        await migrate(empty_database, "0070")
        ids = {
            name: new_id()
            for name in ("erika", "space", "insurer", "club", "document", "rule", "lens")
        }
        identifier = {"contact_id": ids["insurer"]}
        fact = {"document_id": ids["document"], "role": "target", "origins": "pattern"}
        condition = {"field": "fact", "op": "is", "value": "111111", "fact_kind": "policy_number"}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["erika"], "username": "a", "username_key": "a", "role": "user"},
                ),
                (
                    t.spaces,
                    {
                        "id": ids["space"],
                        "name": "A",
                        "name_key": "a",
                        "personal_of": ids["erika"],
                        "created_at": NOW,
                        "version": 1,
                    },
                ),
                (t.contacts, {"id": ids["insurer"], "name": "Insurer", "name_key": "insurer"}),
                (t.contacts, {"id": ids["club"], "name": "Club", "name_key": "club"}),
                # Entered at the insurer as a policy, learned at the club as a contract.
                (
                    t.contact_identifiers,
                    identifier | {"kind": "policy_number", "value": "111111", "source": "manual"},
                ),
                (
                    t.contact_identifiers,
                    {
                        "contact_id": ids["club"],
                        "kind": "contract_number",
                        "value": "111111",
                        "source": "learned",
                    },
                ),
                (
                    t.contact_identifiers,
                    identifier | {"kind": "loan_number", "value": "222222", "source": "learned"},
                ),
                (
                    t.user_identifiers,
                    {"user_id": ids["erika"], "kind": "membership_number", "value": "333333"},
                ),
                (
                    t.user_identifiers,
                    {"user_id": ids["erika"], "kind": "contract_number", "value": "333333"},
                ),
                (t.documents, {"id": ids["document"], "space_id": ids["space"]}),
                (
                    _FACTS_UNTIL_0096,
                    fact | {"kind": "policy_number", "value": "444444", "state": "corrected"},
                ),
                (
                    _FACTS_UNTIL_0096,
                    fact | {"kind": "contract_number", "value": "444444", "state": "found"},
                ),
                (t.rules, {"id": ids["rule"], "scope": "global", "current_version": 1}),
                (
                    t.rule_versions,
                    {
                        "rule_id": ids["rule"],
                        "number": 1,
                        "triggers": [],
                        "conditions": {"all": [condition], "negate": False},
                        "actions": [],
                    },
                ),
                (
                    t.lenses,
                    {
                        "id": ids["lens"],
                        "owner_id": ids["erika"],
                        "name": "L",
                        "name_key": "l",
                        "position": 0,
                        "filter": {"facts": [{"kind": "membership_number", "value": "333333"}]},
                        "grouping": "none",
                        "layout": "list",
                        "card_field_ids": [],
                    },
                ),
            ],
        )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            contacts = await _read_all(
                connection,
                select(
                    t.contact_identifiers.c.contact_id,
                    t.contact_identifiers.c.kind,
                    t.contact_identifiers.c.value,
                    t.contact_identifiers.c.source,
                ),
            )
            users = await _read_all(
                connection, select(t.user_identifiers.c.kind, t.user_identifiers.c.value)
            )
            facts = await _read_all(
                connection,
                select(
                    _FACTS_UNTIL_0096.c.kind, _FACTS_UNTIL_0096.c.value, _FACTS_UNTIL_0096.c.state
                ),
            )
            (conditions,) = (await connection.execute(select(t.rule_versions.c.conditions))).one()
            (lens,) = (await connection.execute(select(t.lenses.c.filter))).one()
        assert sorted(contacts, key=str) == sorted(
            [
                (ids["insurer"], "contract_number", "111111", "manual"),
                (ids["insurer"], "contract_number", "222222", "learned"),
            ],
            key=str,
        )
        assert users == [("contract_number", "333333")]
        assert facts == [("contract_number", "444444", "corrected")]
        assert conditions["all"][0]["fact_kind"] == "contract_number"
        assert lens["facts"] == [{"kind": "contract_number", "value": "333333"}]

    async def test_fewer_contact_kinds_after_revision_0072(self, empty_database: Database) -> None:
        """Revision 0072: a contact keeps its customer, contract and personnel numbers and
        the domains a person entered; the rest of its identifiers go, and VAT IDs and creditor IDs
        lose their holders."""
        await migrate(empty_database, "0071")
        ids = {name: new_id() for name in ("erika", "space", "utility", "document")}
        at = {"contact_id": ids["utility"]}
        fact = {"document_id": ids["document"], "role": "contact", "origins": "pattern"}
        held = {"holder": "sender", "holder_name": None, "holder_source": "rule"}
        await _insert(
            empty_database,
            [
                (
                    t.users,
                    {"id": ids["erika"], "username": "a", "username_key": "a", "role": "user"},
                ),
                (
                    t.spaces,
                    {
                        "id": ids["space"],
                        "name": "A",
                        "name_key": "a",
                        "personal_of": ids["erika"],
                        "created_at": NOW,
                        "version": 1,
                    },
                ),
                (t.contacts, {"id": ids["utility"], "name": "Utility", "name_key": "utility"}),
                *(
                    (t.contact_identifiers, at | {"kind": kind, "value": value, "source": source})
                    for kind, value, source in (
                        ("customer_number", "K4711", "manual"),
                        ("contract_number", "V778899", "learned"),
                        ("personnel_number", "12345", "rejected"),
                        ("email_domain", "utility.example", "manual"),
                        ("email_domain", "portal.example", "learned"),
                        ("iban", "DE89370400440532013000", "manual"),
                        ("vat_id", "DE123456789", "learned"),
                        ("tax_number", "2713100040", "rejected"),
                        ("meter_number", "1ABC0123456789", "manual"),
                    )
                ),
                (t.documents, {"id": ids["document"], "space_id": ids["space"]}),
                (_FACTS_UNTIL_0096, fact | held | {"kind": "vat_id", "value": "DE123456789"}),
                (
                    _FACTS_UNTIL_0096,
                    fact | held | {"kind": "iban", "value": "DE89370400440532013000"},
                ),
            ],
        )
        await migrate(empty_database, "0072")  # 0095 drops VAT IDs
        async with empty_database.reading() as connection:
            kept = await _read_all(
                connection,
                select(t.contact_identifiers.c.kind, t.contact_identifiers.c.value),
            )
            holders = await _read_all(
                connection, select(_FACTS_UNTIL_0096.c.kind, _FACTS_UNTIL_0096.c.holder)
            )
        assert sorted(kept) == [
            ("contract_number", "V778899"),
            ("customer_number", "K4711"),
            ("email_domain", "utility.example"),
            ("personnel_number", "12345"),
        ]
        assert sorted(holders) == [("iban", "sender"), ("vat_id", None)]

    async def test_fewer_fact_kinds_after_revision_0095(self, empty_database: Database) -> None:
        """Revision 0095: the facts of the gone kinds leave the documents, the merged kinds take
        the new one (a person's decision stays); rules lose conditions on gone kinds and are
        disabled, or deleted when none is left; lenses lose such criteria; Lekto's undecided
        relations by a gone kind go; the documents touched get a new version."""
        await migrate(empty_database, "0094")
        names = ("erika", "space", "a", "b", "c", "kept", "emptied", "lens")
        ids = {name: new_id() for name in names}
        fact = {"document_id": ids["a"], "role": "contact", "origins": "pattern", "state": "found"}

        def condition(kind: str) -> dict[str, Any]:
            return {"field": "fact", "op": "exists", "fact_kind": kind}

        def version(rule: str, *kinds: str) -> dict[str, Any]:
            conditions = {"all": [condition(kind) for kind in kinds]}
            return {"rule_id": ids[rule], "number": 1, "conditions": conditions, "actions": []}

        def relation(newer: str, older: str, kind: str) -> dict[str, Any]:
            return {
                "newer_id": ids[newer],
                "older_id": ids[older],
                "origin": "lekto",
                "state": "set",
                "evidence": {"kind": "fact", "fact_kind": kind, "value": "X1"},
            }

        await _insert(
            empty_database,
            [
                (t.users, _user(ids["erika"])),
                (
                    t.spaces,
                    {"id": ids["space"], "name": "A", "name_key": "a", "personal_of": ids["erika"]},
                ),
                *(
                    (t.documents, {"id": ids[name], "space_id": ids["space"], "sha256": c * 64})
                    for name, c in (("a", "a"), ("b", "b"), ("c", "c"))
                ),
                (_FACTS_UNTIL_0096, fact | {"kind": "mandate_reference", "value": "M1"}),
                (_FACTS_UNTIL_0096, fact | {"kind": "vat_id", "value": "DE123456789"}),
                (
                    _FACTS_UNTIL_0096,
                    fact | {"kind": "our_reference", "value": "AZ12", "state": "corrected"},
                ),
                (_FACTS_UNTIL_0096, fact | {"kind": "file_reference", "value": "AZ12"}),
                (_FACTS_UNTIL_0096, fact | {"kind": "claim_number", "value": "S99"}),
                (_FACTS_UNTIL_0096, fact | {"kind": "credit_note_number", "value": "G1"}),
                (_FACTS_UNTIL_0096, fact | {"kind": "invoice_number", "value": "R1"}),
                (t.rules, {"id": ids["kept"], "scope": "global", "current_version": 1}),
                (t.rules, {"id": ids["emptied"], "scope": "global", "current_version": 1}),
                (t.rule_versions, version("kept", "vat_id", "ticket_number")),
                (t.rule_versions, version("emptied", "mandate_reference")),
                (
                    t.lenses,
                    {
                        "id": ids["lens"],
                        "owner_id": ids["erika"],
                        "name": "L",
                        "name_key": "l",
                        "position": 0,
                        "filter": {
                            "facts": [
                                {"kind": "tax_number", "value": "123"},
                                {"kind": "ticket_number", "value": "T1"},
                            ]
                        },
                        "grouping": "none",
                        "layout": "list",
                        "card_field_ids": [],
                    },
                ),
                (t.document_relations, relation("a", "b", "mandate_reference")),
                (t.document_relations, relation("c", "b", "claim_number")),
            ],
        )
        await migrate(empty_database, "0095")
        async with empty_database.reading() as connection:
            facts = await _read_all(
                connection,
                select(
                    _FACTS_UNTIL_0096.c.kind, _FACTS_UNTIL_0096.c.value, _FACTS_UNTIL_0096.c.state
                ),
            )
            rules = await _read_all(
                connection,
                select(
                    t.rules.c.id,
                    t.rules.c.enabled,
                    t.rules.c.disabled_reasons,
                    t.rules.c.deleted_at,
                ),
            )
            (kept,) = (
                await connection.execute(
                    select(t.rule_versions.c.conditions).where(
                        t.rule_versions.c.rule_id == ids["kept"]
                    )
                )
            ).one()
            (lens,) = (await connection.execute(select(t.lenses.c.filter))).one()
            relations = [
                (newer, evidence["fact_kind"])
                for newer, evidence in await _read_all(
                    connection,
                    select(t.document_relations.c.newer_id, t.document_relations.c.evidence),
                )
            ]
            versions = dict(
                await _read_all(connection, select(t.documents.c.id, t.documents.c.version))
            )
        assert sorted(facts) == [
            ("file_reference", "AZ12", "corrected"),
            ("file_reference", "S99", "found"),
            ("invoice_number", "G1", "found"),
            ("invoice_number", "R1", "found"),
        ]
        reason = [{"code": "rule_fact_kind_gone", "params": {"kind": "vat_id"}}]
        by_rule = {rule: rest for rule, *rest in rules}
        assert by_rule[ids["kept"]] == [False, reason, None]
        assert by_rule[ids["emptied"]][:2] == [
            False,
            [{"code": "rule_fact_kind_gone", "params": {"kind": "mandate_reference"}}],
        ]
        assert by_rule[ids["emptied"]][2] is not None
        assert kept == {"all": [condition("file_reference")]}
        assert lens["facts"] == [{"kind": "file_reference", "value": "T1"}]
        assert relations == [(ids["c"], "file_reference")]
        assert versions == {ids["a"]: 2, ids["b"]: 1, ids["c"]: 1}

    async def test_facts_lose_their_role_with_revision_0096_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0096: facts lose their role; conditions lose `fact_role`, a rule that asked
        for a number the document refers to is disabled; templates write `facts.<kind>`; a
        lens's criterion with only a role goes; `thread` evidence becomes `fact`. The downgrade
        gives the column back."""
        await migrate(empty_database, "0095")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        await migrate(empty_database, "0096")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await downgrade(empty_database, "0095")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
        names = ("erika", "space", "a", "b", "referring", "owning", "lens")
        ids = {name: new_id() for name in names}

        def version(rule: str, role: str) -> dict[str, Any]:
            condition = {"field": "fact", "op": "present", "fact_kind": "invoice_number"}
            title = {"type": "set_title", "template": "{{ facts.refers.invoice_number }}"}
            return {
                "rule_id": ids[rule],
                "number": 1,
                "conditions": {"all": [condition | {"fact_role": role}]},
                "actions": [title],
            }

        await _insert(
            empty_database,
            [
                (t.users, _user(ids["erika"])),
                (
                    t.spaces,
                    {"id": ids["space"], "name": "A", "name_key": "a", "personal_of": ids["erika"]},
                ),
                *(
                    (t.documents, {"id": ids[name], "space_id": ids["space"], "sha256": c * 64})
                    for name, c in (("a", "a"), ("b", "b"))
                ),
                (
                    _FACTS_UNTIL_0096,
                    {
                        "document_id": ids["a"],
                        "kind": "invoice_number",
                        "value": "R1",
                        "role": "refers",
                        "origins": "pattern",
                        "state": "found",
                    },
                ),
                (t.rules, {"id": ids["referring"], "scope": "global", "current_version": 1}),
                (t.rules, {"id": ids["owning"], "scope": "global", "current_version": 1}),
                (t.rule_versions, version("referring", "refers")),
                (t.rule_versions, version("owning", "own")),
                (
                    t.lenses,
                    {
                        "id": ids["lens"],
                        "owner_id": ids["erika"],
                        "name": "L",
                        "name_key": "l",
                        "position": 0,
                        "filter": {
                            "facts": [
                                {"kind": None, "value": None, "role": "person"},
                                {"kind": "invoice_number", "value": "R1", "role": "refers"},
                                {"kind": "invoice_number", "value": "R1", "role": "own"},
                            ]
                        },
                        "grouping": "none",
                        "layout": "list",
                        "card_field_ids": [],
                    },
                ),
                (
                    t.document_relations,
                    {
                        "newer_id": ids["b"],
                        "older_id": ids["a"],
                        "origin": "lekto",
                        "state": "set",
                        "evidence": {"kind": "thread", "fact_kind": "file_reference"},
                    },
                ),
            ],
        )
        await migrate(empty_database, "0096")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            facts = await _read_all(
                connection, select(t.document_facts.c.kind, t.document_facts.c.value)
            )
            rules = dict(await _read_all(connection, select(t.rules.c.id, t.rules.c.enabled)))
            versions = dict(
                await _read_all(
                    connection,
                    select(t.rule_versions.c.rule_id, t.rule_versions.c.conditions),
                )
            )
            (actions,) = (
                await connection.execute(
                    select(t.rule_versions.c.actions).where(
                        t.rule_versions.c.rule_id == ids["owning"]
                    )
                )
            ).one()
            (lens,) = (await connection.execute(select(t.lenses.c.filter))).one()
            (evidence,) = (await connection.execute(select(t.document_relations.c.evidence))).one()
        assert facts == [("invoice_number", "R1")]
        assert rules == {ids["referring"]: False, ids["owning"]: True}
        condition = {"field": "fact", "op": "present", "fact_kind": "invoice_number"}
        assert versions[ids["owning"]] == {"all": [condition]}
        assert actions == [{"type": "set_title", "template": "{{ facts.invoice_number }}"}]
        assert lens["facts"] == [{"kind": "invoice_number", "value": "R1"}]
        assert evidence == {"kind": "fact", "fact_kind": "file_reference"}
        await downgrade(empty_database, "0095")
        async with empty_database.reading() as connection:
            roles = await _read_all(connection, select(_FACTS_UNTIL_0096.c.role))
        assert roles == [("own",)]

    async def test_revision_0099_writes_the_templates_with_the_kinds_lekto_knows(
        self, empty_database: Database
    ) -> None:
        """Revision 0099, from 0.21.0 on: every template (rule actions of every version, webhook
        bodies, title patterns) writes the new kind for a merged one and `facts.<kind>` for
        `facts.refers.<kind>`; a type's pattern and its rule's template stay the same. An enabled
        rule whose current version writes a gone kind is disabled and says why; one disabled
        before or deleted keeps its state and reason, and the templates of a gone kind stay."""
        await migrate(empty_database, "0094")
        names = ("erika", "field", "merged", "gone", "earlier", "off", "deleted", "hook")
        ids = {name: new_id() for name in (*names, "notice", "notice_rule", "old", "old_rule")}
        deleted = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        reason = [{"code": "rule_disabled_deleted", "params": {"kind": "contact", "name": "X"}}]
        condition = {"all": [{"field": "fact", "op": "present", "fact_kind": "iban"}]}

        def title(template: str) -> dict[str, Any]:
            return {"type": "set_title", "template": template}

        def version(rule: str, number: int, *actions: dict[str, Any]) -> dict[str, Any]:
            return {
                "rule_id": ids[rule],
                "number": number,
                "conditions": condition,
                "actions": list(actions),
            }

        def rule(name: str, current: int = 1, **values: Any) -> dict[str, Any]:
            return {"id": ids[name], "scope": "global", "current_version": current} | values

        notice = "Mahnung zu {{ facts.refers.invoice_number }} ({{ facts.credit_note_number }})"
        kept = "{% raw %}{{ facts.claim_number }}{% endraw %} {{ 'facts.claim_number' }}"
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["erika"])),
                (t.rules, rule("merged", 2)),
                (t.rule_versions, version("merged", 1, title("G {{ facts.credit_note_number }}"))),
                (
                    t.rule_versions,
                    version(
                        "merged",
                        2,
                        title("{{ facts['claim_number'] | upcase }} " + kept),
                        {"type": "force_review", "reason": "{{ facts.refers.ticket_number }}"},
                        {"type": "set_field", "field_id": str(ids["field"]), "value": "x"},
                        {
                            "type": "set_field",
                            "field_id": str(ids["field"]),
                            "value": "{{ facts.our_reference | default: '-' }}",
                        },
                    ),
                ),
                (t.rules, rule("gone")),
                (t.rule_versions, version("gone", 1, title("{{ facts.refers.vat_id }}"))),
                (t.rules, rule("earlier", 2)),
                (t.rule_versions, version("earlier", 1, title("{{ facts.tax_number }}"))),
                (t.rule_versions, version("earlier", 2, title("{{ facts.iban }}"))),
                (t.rules, rule("off", enabled=False)),
                (t.rule_versions, version("off", 1, title("{{ facts.vat_id }}"))),
                (
                    t.rules,
                    rule(
                        "deleted",
                        enabled=False,
                        deleted_at=deleted,
                        disabled_reason="contact 'X' was deleted",
                        disabled_reasons=reason,
                    ),
                ),
                (t.rule_versions, version("deleted", 1, title("{{ facts.vat_id }}"))),
                (
                    t.webhooks,
                    {
                        "id": ids["hook"],
                        "owner_id": ids["erika"],
                        "name": "W",
                        "url": "https://hooks.example.org/x",
                        "event_types": [],
                        "body": "template",
                        "active": True,
                        "failed_streak": 0,
                        "body_template": (
                            '{"az": "{{ facts.claim_number }}", '
                            '"r": "{{ facts.refers.invoice_number }}", "g": "{{ facts.vat_id }}"}'
                        ),
                    },
                ),
                *(
                    row
                    for type_, rule_, pattern in (
                        ("notice", "notice_rule", notice),
                        ("old", "old_rule", "{{ facts.mandate_reference }}"),
                    )
                    for row in (
                        (
                            t.document_types,
                            {
                                "id": ids[type_],
                                "name": type_,
                                "name_key": type_,
                                "title_pattern": pattern,
                            },
                        ),
                        (t.rules, rule(rule_)),
                        (t.rule_versions, version(rule_, 1, title(pattern))),
                        (
                            t.title_pattern_rules,
                            {"document_type_id": ids[type_], "rule_id": ids[rule_]},
                        ),
                    )
                ),
            ],
        )
        await migrate(empty_database, "0099")
        async with empty_database.reading() as connection:
            actions = {
                (rule_id, number): actions
                for rule_id, number, actions in await _read_all(
                    connection,
                    select(
                        t.rule_versions.c.rule_id,
                        t.rule_versions.c.number,
                        t.rule_versions.c.actions,
                    ),
                )
            }
            rules = {
                rule_id: rest
                for rule_id, *rest in await _read_all(
                    connection,
                    select(
                        t.rules.c.id,
                        t.rules.c.enabled,
                        t.rules.c.disabled_reasons,
                        t.rules.c.deleted_at,
                    ),
                )
            }
            ((body,),) = await _read_all(connection, select(t.webhooks.c.body_template))
            patterns = dict(
                await _read_all(
                    connection, select(t.document_types.c.id, t.document_types.c.title_pattern)
                )
            )

        assert actions[(ids["merged"], 1)] == [title("G {{ facts.invoice_number }}")]
        assert actions[(ids["merged"], 2)] == [
            title("{{ facts.file_reference | upcase }} " + kept),
            {"type": "force_review", "reason": "{{ facts.file_reference }}"},
            {"type": "set_field", "field_id": str(ids["field"]), "value": "x"},
            {
                "type": "set_field",
                "field_id": str(ids["field"]),
                "value": "{{ facts.file_reference | default: '-' }}",
            },
        ]
        assert body == (
            '{"az": "{{ facts.file_reference }}", '
            '"r": "{{ facts.invoice_number }}", "g": "{{ facts.vat_id }}"}'
        )
        rewritten = "Mahnung zu {{ facts.invoice_number }} ({{ facts.invoice_number }})"
        assert patterns[ids["notice"]] == rewritten
        assert actions[(ids["notice_rule"], 1)] == [title(rewritten)]
        assert patterns[ids["old"]] == "{{ facts.mandate_reference }}"
        assert actions[(ids["old_rule"], 1)] == [title("{{ facts.mandate_reference }}")]
        assert actions[(ids["gone"], 1)] == [title("{{ facts.vat_id }}")]

        def gone(kind: str) -> list[dict[str, Any]]:
            return [{"code": "rule_template_fact_kind_gone", "params": {"kind": kind}}]

        assert {name: rules[ids[name]] for name in (*names[2:7], "notice_rule", "old_rule")} == {
            "merged": [True, None, None],
            "gone": [False, gone("vat_id"), None],
            "earlier": [True, None, None],
            "off": [False, None, None],
            "deleted": [False, reason, deleted],
            "notice_rule": [True, None, None],
            "old_rule": [False, gone("mandate_reference"), None],
        }

    async def test_revision_0099_writes_the_condition_steps_as_the_conditions_of_0095_and_0096(
        self, empty_database: Database
    ) -> None:
        """Revision 0099, from 0.21.0 on: the conditions of a rule's condition steps lose a gone
        kind (a step left without any has none) and `fact_role`, a merged kind takes the new one,
        in every version; an enabled rule whose current version lost one or asked for a number
        the document refers to is disabled and says why. Every rule can be read after it."""
        await migrate(empty_database, "0094")
        names = ("merged", "gone", "refers", "earlier", "off")
        ids = {name: new_id() for name in names}
        head = {"all": [{"field": "fact", "op": "present", "fact_kind": "iban"}]}
        title = {"type": "set_title", "template": "T"}

        def fact(kind: str, **more: Any) -> dict[str, Any]:
            return {"field": "fact", "op": "present", "fact_kind": kind, **more}

        def step(*items: dict[str, Any]) -> dict[str, Any]:
            return {"type": "condition", "conditions": {"all": list(items)}}

        def version(rule: str, number: int, *actions: dict[str, Any]) -> dict[str, Any]:
            return {
                "rule_id": ids[rule],
                "number": number,
                "conditions": head,
                "actions": [*actions, title],
            }

        def rule(name: str, current: int = 1, **values: Any) -> dict[str, Any]:
            return {"id": ids[name], "scope": "global", "current_version": current} | values

        await _insert(
            empty_database,
            [
                (t.rules, rule("merged")),
                (
                    t.rule_versions,
                    version(
                        "merged",
                        1,
                        step(
                            fact("claim_number", fact_role="thread"),
                            {"any": [fact("credit_note_number"), fact("iban")]},
                        ),
                    ),
                ),
                (t.rules, rule("gone")),
                (t.rule_versions, version("gone", 1, step(fact("vat_id")))),
                (t.rules, rule("refers")),
                (
                    t.rule_versions,
                    version("refers", 1, step(fact("invoice_number", fact_role="refers"))),
                ),
                (t.rules, rule("earlier", 2)),
                (t.rule_versions, version("earlier", 1, step(fact("iban"), fact("tax_number")))),
                (t.rule_versions, version("earlier", 2)),
                (t.rules, rule("off", enabled=False)),
                (t.rule_versions, version("off", 1, step(fact("vat_id")))),
            ],
        )
        await migrate(empty_database, "0099")
        async with empty_database.reading() as connection:
            actions = {
                (rule_id, number): actions
                for rule_id, number, actions in await _read_all(
                    connection,
                    select(
                        t.rule_versions.c.rule_id,
                        t.rule_versions.c.number,
                        t.rule_versions.c.actions,
                    ),
                )
            }
            rules = {
                rule_id: rest
                for rule_id, *rest in await _read_all(
                    connection, select(t.rules.c.id, t.rules.c.enabled, t.rules.c.disabled_reasons)
                )
            }
        assert actions[(ids["merged"], 1)] == [
            step(
                fact("file_reference"),
                {"any": [fact("invoice_number"), fact("iban")]},
            ),
            title,
        ]
        assert actions[(ids["gone"], 1)] == [{"type": "condition", "conditions": None}, title]
        assert actions[(ids["refers"], 1)] == [step(fact("invoice_number")), title]
        assert actions[(ids["earlier"], 1)] == [step(fact("iban")), title]

        def why(code: str, kind: str) -> list[dict[str, Any]]:
            return [{"code": code, "params": {"kind": kind}}]

        assert {name: rules[ids[name]] for name in names} == {
            "merged": [True, None],
            "gone": [False, why("rule_fact_kind_gone", "vat_id")],
            "refers": [False, why("rule_fact_role_gone", "invoice_number")],
            "earlier": [True, None],
            "off": [False, None],
        }
        await migrate(empty_database)  # the current code reads the current tables
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            read = await uow.rules.list_for(spaces=None, include_global=True)
            for name in names:
                await uow.rules.versions(RuleId(ids[name]))
        assert {item.id for item in read} == {RuleId(ids[name]) for name in names}

    async def test_revision_0099_keeps_a_condition_step_it_leaves_without_conditions(
        self, empty_database: Database
    ) -> None:
        """Revision 0099, from 0.21.0 on: a condition step whose every condition names a gone
        kind stays, without conditions, in an earlier version as in the current one: the version
        holds for no document instead of running the actions behind the step for every one. The
        downgrade takes the step out; the rule stays disabled."""
        await migrate(empty_database, "0094")
        rule = new_id()
        head = {"all": [{"field": "fact", "op": "present", "fact_kind": "iban"}]}
        gone = {"all": [{"field": "fact", "op": "present", "fact_kind": "vat_id"}]}
        title = {"type": "set_title", "template": "T"}
        review = {"type": "force_review", "reason": "R"}

        def version(number: int, *actions: dict[str, Any]) -> dict[str, Any]:
            return {"rule_id": rule, "number": number, "conditions": head, "actions": list(actions)}

        def step(conditions: dict[str, Any] | None) -> dict[str, Any]:
            return {"type": "condition", "conditions": conditions}

        await _insert(
            empty_database,
            [
                (t.rules, {"id": rule, "scope": "global", "current_version": 2}),
                (t.rule_versions, version(1, step(gone), review)),
                (t.rule_versions, version(2, title, step(gone), review)),
            ],
        )
        await migrate(empty_database, "0099")

        async def stored() -> tuple[dict[int, Any], list[Any]]:
            async with empty_database.reading() as connection:
                versions = await _read_all(
                    connection,
                    select(t.rule_versions.c.number, t.rule_versions.c.actions).where(
                        t.rule_versions.c.rule_id == rule
                    ),
                )
                (state,) = await _read_all(
                    connection,
                    select(t.rules.c.enabled, t.rules.c.disabled_reasons).where(
                        t.rules.c.id == rule
                    ),
                )
            return dict(versions), list(state)

        why = [{"code": "rule_fact_kind_gone", "params": {"kind": "vat_id"}}]
        assert await stored() == (
            {1: [step(None), review], 2: [title, step(None), review]},
            [False, why],
        )
        await migrate(empty_database)  # the current code reads the current tables
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            versions = await uow.rules.versions(RuleId(rule))
        assert [item.definition.conditions_dropped for item in versions] == [True, True]
        assert [
            [getattr(action, "conditions", "-") for action in item.definition.actions]
            for item in versions
        ] == [[None, "-"], ["-", None, "-"]]

        await downgrade(empty_database, "0098")
        assert await stored() == ({1: [review], 2: [title, review]}, [False, why])

    async def test_revision_0099_reads_a_version_0095_left_without_conditions_as_dropped(
        self, empty_database: Database
    ) -> None:
        """Revision 0099, from 0.21.0 on: a version whose every condition 0095 dropped has none
        (NULL), the earlier version of a rule as the current one of a rule 0095 deleted; both
        rules and all their versions can be read. The downgrade writes the empty group back."""
        await migrate(empty_database, "0094")
        earlier, deleted = new_id(), new_id()
        gone = {"all": [{"field": "fact", "op": "present", "fact_kind": "vat_id"}]}
        kept = {"all": [{"field": "fact", "op": "present", "fact_kind": "iban"}]}

        def version(rule: UUID, number: int, conditions: dict[str, Any]) -> dict[str, Any]:
            actions = [{"type": "set_title", "template": "T"}]
            return {"rule_id": rule, "number": number, "conditions": conditions, "actions": actions}

        await _insert(
            empty_database,
            [
                (t.rules, {"id": earlier, "scope": "global", "current_version": 2}),
                (t.rule_versions, version(earlier, 1, gone)),
                (t.rule_versions, version(earlier, 2, kept)),
                (t.rules, {"id": deleted, "scope": "global", "current_version": 1}),
                (t.rule_versions, version(deleted, 1, gone)),
            ],
        )
        await migrate(empty_database, "0099")

        async def stored() -> dict[tuple[UUID, int], Any]:
            async with empty_database.reading() as connection:
                return {
                    (rule_id, number): conditions
                    for rule_id, number, conditions in await _read_all(
                        connection,
                        select(
                            t.rule_versions.c.rule_id,
                            t.rule_versions.c.number,
                            t.rule_versions.c.conditions,
                        ),
                    )
                }

        assert await stored() == {(earlier, 1): None, (earlier, 2): kept, (deleted, 1): None}
        await migrate(empty_database)  # the current code reads the current tables
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            versions = await uow.rules.versions(RuleId(earlier))
            first = await uow.rules.get_version(RuleId(earlier), 1)
            gone_rule = await uow.rules.get(RuleId(deleted))
            left = await uow.rules.versions(RuleId(deleted))
        assert [item.definition.conditions is None for item in versions] == [True, False]
        assert first.definition.conditions is None
        assert gone_rule.deleted_at is not None
        assert gone_rule.definition.conditions is None
        assert [item.definition.name for item in left] == [gone_rule.definition.name]

        await downgrade(empty_database, "0098")
        assert await stored() == {
            (earlier, 1): {"all": []},
            (earlier, 2): kept,
            (deleted, 1): {"all": []},
        }

    async def test_revision_0099_switches_off_the_webhooks_whose_body_writes_a_gone_kind(
        self, empty_database: Database
    ) -> None:
        """Revision 0099, from 0.21.0 on: an active webhook whose body (`template`) writes a gone
        kind, after its template is written anew, is switched off and says why; its body stays.
        One switched off before keeps its reason; the others stay on."""
        await migrate(empty_database, "0094")
        owner = new_id()
        names = ("gone", "merged", "failing", "thin")
        ids = {name: new_id() for name in names}
        failing = {"code": "webhook_failing", "params": {}}

        def hook(name: str, body: str | None, **values: Any) -> dict[str, Any]:
            return {
                "id": ids[name],
                "owner_id": owner,
                "name": name,
                "url": "https://hooks.example.org/x",
                "event_types": [],
                "body": "thin" if body is None else "template",
                "body_template": body,
                "active": True,
                "failed_streak": 0,
            } | values

        await _insert(
            empty_database,
            [
                (t.users, _user(owner)),
                (t.webhooks, hook("gone", '{"n": "{{ facts.refers.tax_number }}"}')),
                (t.webhooks, hook("merged", '{"n": "{{ facts.claim_number }}"}')),
                (
                    t.webhooks,
                    hook(
                        "failing",
                        '{"n": "{{ facts.vat_id }}"}',
                        active=False,
                        failed_streak=5,
                        disabled_reason=failing,
                    ),
                ),
                (t.webhooks, hook("thin", None)),
            ],
        )
        await migrate(empty_database, "0099")
        async with empty_database.reading() as connection:
            hooks = {
                id: rest
                for id, *rest in await _read_all(
                    connection,
                    select(
                        t.webhooks.c.id,
                        t.webhooks.c.active,
                        t.webhooks.c.disabled_reason,
                        t.webhooks.c.body_template,
                    ),
                )
            }

        gone = {"code": "webhook_template_fact_kind_gone", "params": {"kind": "tax_number"}}
        assert {name: hooks[ids[name]] for name in names} == {
            "gone": [False, gone, '{"n": "{{ facts.tax_number }}"}'],
            "merged": [True, None, '{"n": "{{ facts.file_reference }}"}'],
            "failing": [False, failing, '{"n": "{{ facts.vat_id }}"}'],
            "thin": [True, None, None],
        }
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            webhook = await uow.webhooks.get(WebhookId(ids["gone"]))
        assert webhook.disabled_reason == because(
            ReasonCode.WEBHOOK_TEMPLATE_FACT_KIND_GONE, kind="tax_number"
        )

    async def test_after_the_upgrade_no_live_template_names_a_value_templates_do_not_know(
        self, empty_database: Database
    ) -> None:
        """From 0.21.0 (revision 0094) on, with every kind of fact a template could name then, as
        `facts.<kind>` and `facts.refers.<kind>`, in every place: after the upgrade the templates
        of the enabled rules, of the title patterns whose rule is enabled and of the active
        webhooks name nothing templates do not know (`templates.unknown_values`); only the rules
        and the webhooks of a gone kind are switched off."""
        await migrate(empty_database, "0094")
        owner, field = new_id(), str(new_id())
        paths = [
            path
            for kind in _TEMPLATE_KINDS_OF_0_21
            for path in (f"facts.{kind}", f"facts.refers.{kind}")
        ]
        rules = {path: new_id() for path in paths}
        typed = {path: (new_id(), new_id()) for path in paths}
        rows: list[tuple[sa.TableClause, Mapping[str, Any]]] = [(t.users, _user(owner))]
        for path in paths:
            template = f"{{{{ {path} }}}}"
            steps = [
                {"type": "set_title", "template": template},
                {"type": "force_review", "reason": template},
                {"type": "set_field", "field_id": field, "value": template},
            ]
            type_id, type_rule = typed[path]
            title = [{"type": "set_title", "template": template}]
            condition = {"all": [{"field": "title", "op": "contains", "value": "x"}]}
            rows += [
                (t.rules, {"id": rules[path], "scope": "global", "current_version": 1}),
                (
                    t.rule_versions,
                    {
                        "rule_id": rules[path],
                        "number": 1,
                        "conditions": condition,
                        "actions": steps,
                    },
                ),
                (
                    t.webhooks,
                    {
                        "id": new_id(),
                        "owner_id": owner,
                        "name": path,
                        "url": "https://hooks.example.org/x",
                        "event_types": [],
                        "body": "template",
                        "active": True,
                        "failed_streak": 0,
                        "body_template": f'{{"value": "{template}"}}',
                    },
                ),
                (
                    t.document_types,
                    {"id": type_id, "name": path, "name_key": path, "title_pattern": template},
                ),
                (t.rules, {"id": type_rule, "scope": "global", "current_version": 1}),
                (
                    t.rule_versions,
                    {
                        "rule_id": type_rule,
                        "number": 1,
                        "conditions": condition,
                        "actions": title,
                    },
                ),
                (t.title_pattern_rules, {"document_type_id": type_id, "rule_id": type_rule}),
            ]
        await _insert(empty_database, rows)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            enabled = dict(await _read_all(connection, select(t.rules.c.id, t.rules.c.enabled)))
            actions = dict(
                await _read_all(
                    connection, select(t.rule_versions.c.rule_id, t.rule_versions.c.actions)
                )
            )
            hooks = await _read_all(
                connection,
                select(t.webhooks.c.name, t.webhooks.c.active, t.webhooks.c.body_template),
            )
            patterns = dict(
                await _read_all(
                    connection, select(t.document_types.c.id, t.document_types.c.title_pattern)
                )
            )

        def unknown(template: str) -> list[str]:
            return unknown_values(builders.TEMPLATES.check(template), set(), WEBHOOK_NAMES)

        live = [
            action.get("template") or action.get("reason") or action.get("value")
            for rule_id, items in actions.items()
            if enabled[rule_id]
            for action in items
        ]
        live += [patterns[type_id] for type_id, type_rule in typed.values() if enabled[type_rule]]
        live += [body for _, active, body in hooks if active]
        assert [path for template in live for path in unknown(template)] == []
        off = {path for path in paths if not enabled[rules[path]]}
        assert off == {path for path in paths if path.rpartition(".")[2] in v0095.GONE}
        assert off == {path for path in paths if not enabled[typed[path][1]]}
        assert off == {name for name, active, _ in hooks if not active}

    async def test_users_stay_deleted_from_revision_0100(self, empty_database: Database) -> None:
        """Revision 0100: `users.deleted_at`, null for every user there is; the downgrade drops
        it and keeps a deleted user as a deactivated one, with an empty personal space."""
        await migrate(empty_database, "0099")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        erika, inactive = new_id(), new_id()
        await _insert(
            empty_database,
            [
                (t.users, _user(erika)),
                (
                    t.users,
                    {**_user(inactive), "username": "b", "username_key": "b", "active": False},
                ),
            ],
        )
        await migrate(empty_database, "0100")
        async with empty_database.reading() as connection:
            states = await _read_all(
                connection,
                select(t.users.c.active, t.users.c.deleted_at).order_by(t.users.c.username),
            )
        assert states == [(True, None), (False, None)]
        async with empty_database.writing() as connection:
            await connection.execute(
                sa.update(t.users).where(t.users.c.id == erika).values(active=False, deleted_at=NOW)
            )
        await downgrade(empty_database, "0099")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
            users = sa.table(
                "users", sa.column("id", sa.Uuid()), sa.column("username"), sa.column("active")
            )
            assert await _read_all(
                connection, select(users.c.id, users.c.active).order_by(users.c.username)
            ) == [(erika, False), (inactive, False)]
            spaces = await _read_all(
                connection,
                select(
                    t.spaces.c.name,
                    t.spaces.c.name_key,
                    t.spaces.c.personal_of,
                    t.spaces.c.version,
                    t.space_members.c.user_id,
                    t.space_members.c.role,
                ).join(t.space_members),
            )
        assert spaces == [("Personal", "personal", erika, 1, erika, "edit")]

    async def test_template_fields_from_revision_0101(self, empty_database: Database) -> None:
        """Revision 0101: `field_definitions.template`, null for every field there is; the
        downgrade drops it and keeps a template field as one set by hand."""
        await migrate(empty_database, "0100")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        read, computed = new_id(), new_id()
        await _insert(
            empty_database,
            [
                (t.field_definitions, {"id": read, "name": "Brutto", "name_key": "brutto"}),
                (t.field_definitions, {"id": computed, "name": "Netto", "name_key": "netto"}),
            ],
        )
        await migrate(empty_database, "0101")
        fields = t.field_definitions
        async with empty_database.writing() as connection:
            rows = await _read_all(
                connection,
                select(fields.c.name, fields.c.assignment, fields.c.template).order_by(
                    fields.c.name
                ),
            )
            assert rows == [("Brutto", "auto", None), ("Netto", "auto", None)]
            await connection.execute(
                sa.update(fields)
                .where(fields.c.id == computed)
                .values(assignment="template", template="{{ field.brutto }}")
            )
        await downgrade(empty_database, "0100")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
            old = sa.table("field_definitions", sa.column("name"), sa.column("assignment"))
            assert await _read_all(
                connection, select(old.c.name, old.c.assignment).order_by(old.c.name)
            ) == [("Brutto", "auto"), ("Netto", "manual")]

    async def test_dates_reviews_and_notices_from_revision_0102(
        self, empty_database: Database
    ) -> None:
        """Revision 0102: the rules' date and since when they wait for it, the last run of the
        dates, the marks, the reviews of documents and the notices of people; none for what
        there is (`notices` empty). The kind `rule` is on for whoever saved preferences with a kind
        on. The downgrade drops them, and the kind."""
        await migrate(empty_database, "0101")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        user, silent = new_id(), new_id()
        old = _before_0102(t.push_preferences)
        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                (t.users, {**_user(silent), "username": "b", "username_key": "b"}),
                (old, {"user_id": user, "kinds": ["waiting"], "titles": True, "pending": []}),
                (old, {"user_id": silent, "kinds": [], "titles": True, "pending": []}),
            ],
        )
        await migrate(empty_database, "0102")
        preferences = t.push_preferences
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection,
                select(preferences.c.user_id, preferences.c.kinds, preferences.c.notices),
            )
        assert {row[0]: (row[1], row[2]) for row in rows} == {
            user: (["rule", "waiting"], []),
            silent: ([], []),  # whoever switched everything off keeps it so
        }
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {
                    table: {item["name"] for item in sa.inspect(sync).get_columns(table)}
                    for table in (
                        "rules",
                        "rule_versions",
                        "instance",
                        "documents",
                        "push_preferences",
                        "rule_date_marks",
                    )
                }
            )
        assert "dates_since" in columns["rules"] and "date" in columns["rule_versions"]
        assert {"rule_date_day", "rule_date_at"} <= columns["instance"]
        assert "reviews" in columns["documents"] and "notices" in columns["push_preferences"]
        assert columns["rule_date_marks"] == {"rule_id", "document_id", "day", "pending"}
        # A rule with the trigger `date` and the action `notify`, which the version before cannot
        # read: the downgrade does not refuse it (revision 0105 does, for every version after).
        dated = new_id()
        await _insert(
            empty_database,
            _rule_rows(
                dated,
                {
                    "name": "Dated",
                    "triggers": ["date"],
                    "conditions": {"all": []},
                    "actions": [{"type": "notify", "title": "Due", "text": "Look"}],
                    "date": {"base": "document_date"},
                },
            ),
        )
        await downgrade(empty_database, "0101")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
            rows = await _read_all(connection, select(old.c.user_id, old.c.kinds))
            kept = await _read_all(
                connection,
                select(t.rule_versions.c.triggers, t.rule_versions.c.actions).where(
                    t.rule_versions.c.rule_id == dated
                ),
            )
        assert {row[0]: row[1] for row in rows} == {user: ["waiting"], silent: []}
        assert [(row[0], row[1][0]["type"]) for row in kept] == [(["date"], "notify")]  # stays

    async def test_the_marks_of_the_dates_stay_and_the_event_gets_its_own_from_revision_0103(
        self, empty_database: Database
    ) -> None:
        """Revision 0103: the marks of deleted rules go, the others stay; no index on their day.
        The marks of `document.date_reached`, none yet. The downgrade drops them and puts the
        index back."""
        await migrate(empty_database, "0102")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        names = ("user", "space", "document", "deleted", "kept")
        ids = {name: new_id() for name in names}
        day = date(2026, 10, 7)
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (t.spaces, {"id": ids["space"], "name": "A", "name_key": "a"}),
                (t.documents, {"id": ids["document"], "space_id": ids["space"]}),
                (
                    t.rules,
                    {"id": ids["deleted"], "scope": "global", "current_version": 1}
                    | {"enabled": False, "deleted_at": NOW},
                ),
                (t.rules, {"id": ids["kept"], "scope": "global", "current_version": 1}),
                *(
                    (
                        t.rule_date_marks,
                        {"rule_id": ids[rule], "document_id": ids["document"], "day": on}
                        | {"pending": on > day},
                    )
                    for rule, on in (
                        ("deleted", day),
                        ("deleted", day + timedelta(days=1)),
                        ("kept", day),
                    )
                ),
            ],
        )
        await migrate(empty_database, "0103")
        marks = t.rule_date_marks
        async with empty_database.reading() as connection:
            assert await _read_all(connection, select(marks.c.rule_id, marks.c.day)) == [
                (ids["kept"], day)
            ]
            indexes = await connection.run_sync(
                lambda sync: {
                    table: {item["name"] for item in sa.inspect(sync).get_indexes(table)}
                    for table in (marks.name, "date_event_marks")
                }
            )
            events = t.date_event_marks
            assert await _read_all(connection, select(events)) == []
        assert indexes == {
            "rule_date_marks": {"ix_rule_date_marks_document_id"},
            "date_event_marks": {"ix_date_event_marks_day"},
        }
        await _insert(
            empty_database,
            [(events, {"document_id": ids["document"], "source": "document_date", "day": day})],
        )
        await downgrade(empty_database, "0102")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before

    async def test_the_index_of_the_trash_covers_only_the_trash_from_revision_0104(
        self, empty_database: Database
    ) -> None:
        """Revision 0104: `ix_documents_trashed_at` is partial, so a search among the documents
        in use goes by the index of what it searches for, and the trash still by its own. The
        downgrade puts the index over all documents back."""
        await migrate(empty_database, "0103")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
            assert "NOT NULL" not in await _index_definition(connection, empty_database)
        await migrate(empty_database, "0104")
        async with empty_database.reading() as connection:
            definition = await _index_definition(connection, empty_database)
            assert "trashed_at IS NOT NULL" in definition
            if empty_database.is_sqlite:
                in_use = "SELECT id FROM documents WHERE trashed_at IS NULL AND "
                plans = {
                    name: await _plan(connection, statement)
                    for name, statement in (
                        ("dated", in_use + "document_date >= '2026-01-01'"),
                        ("added", in_use + "created_at >= '2026-01-01'"),
                        ("trash", "SELECT id FROM documents WHERE trashed_at IS NOT NULL"),
                    )
                }
                assert "ix_documents_document_date_id" in plans["dated"]
                assert "ix_documents_created_at_id" in plans["added"]
                assert "ix_documents_trashed_at" in plans["trash"]
        await downgrade(empty_database, "0103")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
            assert "NOT NULL" not in await _index_definition(connection, empty_database)

    async def test_resubmission_retention_and_hidden_from_revision_0105(
        self, empty_database: Database
    ) -> None:
        """Revision 0105: the resubmission, retention date and state hidden of a document, the
        retention period of a type and a tag, all null. The downgrade refuses while a rule
        counts from one of the dates or hides, has a version with one of the new conditions,
        steps, bases or the trash; then the documents a rule put into the trash are deleted
        ones, the marks of the two dates, the states of the lenses and the two events of the
        webhooks and the outbox, the jobs of the retention dates and the subscription that
        follows the documents to them are gone."""
        await migrate(empty_database, "0104")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        names = ("user", "space", "document", "rule", "lens", "hook")
        ids = {name: new_id() for name in names}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (t.spaces, {"id": ids["space"], "name": "A", "name_key": "a"}),
                (_before_0105(t.documents), {"id": ids["document"], "space_id": ids["space"]}),
            ],
        )
        await migrate(empty_database, "0105")
        documents = t.documents
        async with empty_database.reading() as connection:
            (row,) = await _read_all(
                connection,
                select(
                    documents.c.resubmission_on, documents.c.retain_until, documents.c.hidden_at
                ),
            )
            indexes = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_indexes("documents")}
            )
        assert row == (None, None, None)
        assert {
            "ix_documents_resubmission_on",
            "ix_documents_retain_until",
            "ix_documents_hidden_at",
        } <= indexes
        await _insert(
            empty_database,
            [
                (t.rules, {"id": ids["rule"], "scope": "global", "current_version": 1}),
                (
                    t.rule_versions,
                    {
                        "rule_id": ids["rule"],
                        "number": 1,
                        "name": "Abgelaufen",
                        "conditions": {"all": []},
                        "actions": [{"type": "hide"}],
                        "date": {"base": "retention"},
                    },
                ),
                (
                    t.lenses,
                    {
                        "id": ids["lens"],
                        "owner_id": ids["user"],
                        "name": "L",
                        "name_key": "l",
                        "position": 0,
                        "filter": {
                            "in_inbox": None,
                            "hidden": None,
                            "expired": True,
                            "resubmitted": False,
                        },
                        "grouping": "none",
                        "layout": "list",
                        "card_field_ids": [],
                    },
                ),
                (
                    t.webhooks,
                    {
                        "id": ids["hook"],
                        "owner_id": ids["user"],
                        "name": "W",
                        "url": "https://hooks.example.org/x",
                        "event_types": ["document.created", "document.hidden"],
                        "body": "event",
                        "active": True,
                        "failed_streak": 0,
                    },
                ),
                *(
                    (
                        t.date_event_marks,
                        {"document_id": ids["document"], "source": source, "day": NOW.date()},
                    )
                    for source in ("document_date", "resubmission", "retention")
                ),
                *(
                    (
                        t.outbox,
                        {"event_id": new_id(), "type": event, "payload": {}}
                        | {"occurred_at": NOW, "recorded_at": NOW},
                    )
                    for event in ("document.created", "document.hidden", "document.unhidden")
                ),
                *(
                    (
                        t.jobs,
                        {"id": new_id(), "kind": kind, "payload": {}, "status": status}
                        | {"attempts": 0, "run_at": NOW},
                    )
                    for kind, status in (
                        ("retention.compute", "queued"),
                        ("retention.compute", "done"),
                        ("retention.source", "failed"),
                        ("pipeline.node", "queued"),
                    )
                ),
                *(
                    (t.event_subscriptions, {"name": name, "position": 0, "created_at": NOW})
                    for name in ("retention", "index")
                ),
            ],
        )
        async with empty_database.reading() as connection:
            (seq,) = (
                await connection.execute(
                    select(t.outbox.c.seq).where(t.outbox.c.type == "document.created")
                )
            ).one()
        await _insert(
            empty_database,
            [
                (
                    t.event_retries,
                    {"subscriber": name, "seq": seq, "attempts": 1, "last_error": "failed"},
                )
                for name in ("retention", "index")
            ],
        )
        async with empty_database.writing() as connection:
            await connection.execute(
                documents.update()
                .where(documents.c.id == ids["document"])
                .values(trashed_at=NOW, trash_reason="rule", hidden_at=NOW)
            )
        with pytest.raises(RuntimeError, match="delete them first: Abgelaufen"):
            await downgrade(empty_database, "0104")
        async with empty_database.writing() as connection:
            await connection.execute(
                t.rules.update().where(t.rules.c.id == ids["rule"]).values(deleted_at=NOW)
            )
        # Each of these has one new thing and nothing else: the downgrade refuses every one.
        trash = {"type": "trash"}
        hidden = {"field": "hidden", "op": "is", "value": True}
        for name, version in (
            ("conditions", {"conditions": {"all": [{"any": [hidden]}]}}),
            ("step", {"actions": [{"type": "condition", "conditions": {"all": [hidden]}}]}),
            ("trash", {"actions": [trash]}),
            ("base", {"date": {"base": "resubmission"}}),
            ("hidden-condition", {"conditions": {"all": [hidden]}}),
        ):
            rule = new_id()
            old = {"name": name, "actions": [], "conditions": {"all": []}}
            await _insert(empty_database, _rule_rows(rule, old | version))
            with pytest.raises(RuntimeError, match=f"delete them first: {name}$"):
                await downgrade(empty_database, "0104")
            async with empty_database.writing() as connection:
                await connection.execute(
                    t.rules.update().where(t.rules.c.id == rule).values(deleted_at=NOW)
                )
        await downgrade(empty_database, "0104")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before
            (lens,) = (await connection.execute(select(t.lenses.c.filter))).one()
            (kinds,) = (await connection.execute(select(t.webhooks.c.event_types))).one()
            (reason,) = (await connection.execute(select(documents.c.trash_reason))).one()
            marks = await _read_all(connection, select(t.date_event_marks.c.source))
            events = await _read_all(connection, select(t.outbox.c.type))
            jobs = await _read_all(connection, select(t.jobs.c.kind))
            subscribed = await _read_all(connection, select(t.event_subscriptions.c.name))
            retries = await _read_all(connection, select(t.event_retries.c.subscriber))
        assert lens == {"in_inbox": None}
        assert kinds == ["document.created"]
        assert reason == "deleted"
        assert marks == [("document_date",)]
        assert events == [("document.created",)]
        assert jobs == [("pipeline.node",)]
        assert subscribed == [("index",)]
        assert retries == [("index",)]

    async def test_the_downgrade_of_revision_0105_takes_the_new_conditions_out_of_the_lenses(
        self, empty_database: Database
    ) -> None:
        """A lens' conditions on the resubmission, the retention date and the state hidden go, so
        that it finds more, never less: from an `all` group alone, an `any` group and a negated
        group with one go whole, a group left empty with them, and none left is none; the others
        stay."""
        await migrate(empty_database, "0105")
        user, mixed, only_new, old = new_id(), new_id(), new_id(), new_id()
        kept = {"field": "document_date", "op": "present"}
        tags = {"field": "tags", "op": "is", "value": ["invoice"]}

        def lens(id: UUID, name: str, conditions: Any) -> tuple[sa.TableClause, dict[str, Any]]:
            filter = {"in_inbox": None, "conditions": conditions}
            return t.lenses, {
                "id": id,
                "owner_id": user,
                "name": name,
                "name_key": name,
                "position": 0,
                "filter": filter,
                "grouping": "none",
                "layout": "list",
                "card_field_ids": [],
            }

        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                lens(
                    mixed,
                    "mixed",
                    {
                        "all": [
                            {"field": "retention", "op": "present"},
                            kept,
                            {"any": [tags, {"field": "hidden", "op": "is", "value": True}]},
                            {"any": [tags, {"all": [{"field": "resubmission", "op": "present"}]}]},
                            {"all": [{"field": "resubmission", "op": "missing"}], "not": True},
                            {
                                "all": [{"field": "resubmission", "op": "present"}, tags],
                                "not": True,
                            },
                            {
                                "all": [{"any": [tags, {"field": "hidden", "op": "is"}]}],
                                "not": True,
                            },
                            {"all": [{"field": "resubmission", "op": "present"}, tags]},
                            {"all": [tags, kept], "not": True},
                            {"any": [tags, kept]},
                        ]
                    },
                ),
                lens(
                    only_new,
                    "only-new",
                    {"all": [{"any": [{"field": "hidden", "op": "is", "value": False}]}]},
                ),
                lens(old, "old", {"all": [kept]}),
            ],
        )
        await downgrade(empty_database, "0104")
        async with empty_database.reading() as connection:
            filters = dict(await _read_all(connection, select(t.lenses.c.id, t.lenses.c.filter)))
        assert filters[mixed]["conditions"] == {
            "all": [
                kept,
                {"all": [tags]},
                {"all": [tags, kept], "not": True},
                {"any": [tags, kept]},
            ]
        }
        assert filters[only_new]["conditions"] is None
        assert filters[old]["conditions"] == {"all": [kept]}

    async def test_the_downgrade_of_revision_0105_deletes_the_deleted_rules_it_cannot_leave(
        self, empty_database: Database
    ) -> None:
        """A rule deleted with a version of a new base, action or condition goes with its
        versions, date marks, applications and the link of a title pattern, as the version
        before reads none of them; a deleted rule with old versions only stays."""
        await migrate(empty_database, "0105")
        names = ("user", "space", "document", "type", "new", "old", "kept")
        ids = {name: new_id() for name in names}
        older = {"name": "Older", "actions": [], "conditions": {"all": []}}
        newer = older | {"name": "Newer", "actions": [{"type": "hide"}]}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (t.spaces, {"id": ids["space"], "name": "A", "name_key": "a"}),
                (t.documents, {"id": ids["document"], "space_id": ids["space"]}),
                (t.document_types, {"id": ids["type"], "name": "T", "name_key": "t"}),
                *_rule_rows(ids["new"], older, newer, deleted=True),
                *_rule_rows(ids["old"], older, deleted=True),
                *_rule_rows(ids["kept"], older),
                *(
                    (
                        t.rule_date_marks,
                        {"rule_id": ids[rule], "document_id": ids["document"]}
                        | {"day": date(2026, 12, 15), "pending": False},
                    )
                    for rule in ("new", "old")
                ),
                *(
                    (
                        t.rule_applications,
                        {"id": new_id(), "rule_id": ids[rule], "rule_version": 1}
                        | {"user_id": ids["user"], "documents": [], "accept_conflicts": []}
                        | {"position": 0, "applied": 0, "unchanged": 0, "skipped": []},
                    )
                    for rule in ("new", "old")
                ),
                (t.title_pattern_rules, {"document_type_id": ids["type"], "rule_id": ids["new"]}),
            ],
        )
        await downgrade(empty_database, "0104")
        async with empty_database.reading() as connection:
            remaining = {
                table.name: {row[0] for row in await _read_all(connection, select(column))}
                for table, column in (
                    (t.rules, t.rules.c.id),
                    (t.rule_versions, t.rule_versions.c.rule_id),
                    (t.rule_date_marks, t.rule_date_marks.c.rule_id),
                    (t.rule_applications, t.rule_applications.c.rule_id),
                    (t.title_pattern_rules, t.title_pattern_rules.c.rule_id),
                )
            }
        assert remaining == {
            "rules": {ids["old"], ids["kept"]},
            "rule_versions": {ids["old"], ids["kept"]},
            "rule_date_marks": {ids["old"]},
            "rule_applications": {ids["old"]},
            "title_pattern_rules": set(),
        }

    async def test_the_downgrade_of_revision_0105_deletes_the_finished_bulk_actions_it_cannot_leave(
        self, empty_database: Database
    ) -> None:
        """A bulk action to resubmit, hide or show documents stops the downgrade while it is
        queued or running, and goes once it is done or failed; the others stay."""
        await migrate(empty_database, "0105")
        user = new_id()
        await _insert(empty_database, [(t.users, _user(user))])

        async def add(kind: str, status: str) -> UUID:
            id = new_id()
            await _insert(
                empty_database,
                [
                    (
                        t.bulk_operations,
                        {"id": id, "user_id": user, "action": {"kind": kind}, "status": status}
                        | {"documents": [], "position": 0, "changed": 0, "unchanged": 0}
                        | {"skipped": []},
                    )
                ],
            )
            return id

        kept = [await add("confirm", "queued"), await add("hide", "done")]
        gone = [await add("resubmit", "failed"), await add("unhide", "done")]
        for status in ("queued", "running"):
            running = await add("hide", status)
            with pytest.raises(RuntimeError, match=r"1 bulk actions .* wait for them to finish"):
                await downgrade(empty_database, "0104")
            async with empty_database.writing() as connection:
                await connection.execute(
                    t.bulk_operations.delete().where(t.bulk_operations.c.id == running)
                )
        async with empty_database.writing() as connection:
            await connection.execute(
                t.bulk_operations.update()
                .where(t.bulk_operations.c.id == kept[1])
                .values(status="done")
            )
        await downgrade(empty_database, "0104")
        bulk = sa.table(
            "bulk_operations", sa.column("id", sa.Uuid()), sa.column("action", json_type())
        )
        async with empty_database.reading() as connection:
            left = dict(await _read_all(connection, select(bulk.c.id, bulk.c.action)))
        assert left == {kept[0]: {"kind": "confirm"}}
        assert gone[0] not in left

    async def test_the_downgrade_of_revision_0105_leaves_no_name_the_version_before_does_not_know(
        self, empty_database: Database
    ) -> None:
        """Filled with every new name that stands in a JSON column or a text, on head, no table
        holds one of them after the downgrade."""
        await migrate(empty_database, "0105")
        names = ("user", "space", "document", "rule", "lens", "hook", "bulk")
        ids = {name: new_id() for name in names}
        new_conditions = [
            {"field": field, "op": "present"} for field in ("resubmission", "retention", "hidden")
        ]
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (t.spaces, {"id": ids["space"], "name": "A", "name_key": "a"}),
                (t.documents, {"id": ids["document"], "space_id": ids["space"]}),
                *_rule_rows(
                    ids["rule"],
                    {
                        "name": "Gone",
                        "actions": [
                            {"type": "set_resubmission"},
                            {"type": "hide"},
                            {"type": "trash"},
                            {"type": "condition", "conditions": {"all": new_conditions}},
                        ],
                        "conditions": {"all": [{"any": new_conditions}]},
                        "date": {"base": "resubmission"},
                    },
                    deleted=True,
                ),
                (
                    t.lenses,
                    {
                        "id": ids["lens"],
                        "owner_id": ids["user"],
                        "name": "L",
                        "name_key": "l",
                        "position": 0,
                        "filter": {
                            "in_inbox": None,
                            "hidden": False,
                            "expired": True,
                            "resubmitted": False,
                            "conditions": {"all": [{"any": new_conditions}]},
                        },
                        "grouping": "none",
                        "layout": "list",
                        "card_field_ids": [],
                    },
                ),
                (
                    t.webhooks,
                    {
                        "id": ids["hook"],
                        "owner_id": ids["user"],
                        "name": "W",
                        "url": "https://hooks.example.org/x",
                        "event_types": ["document.hidden", "document.unhidden"],
                        "body": "event",
                        "active": True,
                        "failed_streak": 0,
                    },
                ),
                *(
                    (
                        t.bulk_operations,
                        {"id": new_id(), "user_id": ids["user"], "action": {"kind": kind}}
                        | {"status": "done", "documents": [], "position": 0, "changed": 0}
                        | {"unchanged": 0, "skipped": []},
                    )
                    for kind in ("resubmit", "hide", "unhide")
                ),
                *(
                    (
                        t.date_event_marks,
                        {"document_id": ids["document"], "source": source}
                        | {"day": date(2026, 12, 15)},
                    )
                    for source in ("resubmission", "retention")
                ),
                *(
                    (
                        t.outbox,
                        {"event_id": new_id(), "type": event, "payload": {"state": "hidden"}}
                        | {"occurred_at": NOW, "recorded_at": NOW},
                    )
                    for event in ("document.hidden", "document.unhidden")
                ),
            ],
        )
        new = {
            "resubmission",
            "retention",
            "hidden",
            "expired",
            "resubmitted",
            "set_resubmission",
            "hide",
            "unhide",
            "resubmit",
            "trash",
            "document.hidden",
            "document.unhidden",
        }
        async with empty_database.reading() as connection:
            assert new <= await connection.run_sync(_strings)
        await downgrade(empty_database, "0104")
        async with empty_database.reading() as connection:
            assert new & await connection.run_sync(_strings) == set()

    async def test_no_alias_is_its_contact_s_line_of_the_prompt_from_revision_0106(
        self, empty_database: Database
    ) -> None:
        """Revision 0106: an alias that begins with the name of its own contact, on one line as
        the prompt writes it, and ` (also written as: ` goes, nested or not; the beginning is
        compared exactly (`%` and `_` match only themselves, case counts). A contact that lost
        one gets a new version, the aliases it keeps keep their positions. An alias with the
        marker after another contact's name stays, as do contacts and types named so. The
        downgrade changes nothing, and upgrading again neither."""
        await migrate(empty_database, "0105")
        keys = ("nord", "stadtwerke", "energie", "spaced", "named", "type")
        ids = {name: new_id() for name in keys}
        nord, energie = "Nord Versicherungsgruppe", "Muster_Energie 100%"
        line = f"{nord} (also written as: Nord Krankenversicherung AG)"
        names = {
            "nord": (nord, 4),
            "stadtwerke": ("Stadtwerke Musterstadt GmbH", 3),
            "energie": (energie, 1),
            "spaced": ("Muster  Versicherung\tSüd", 2),
            "named": (f"{nord} (also written as: Nord KV)", 1),
        }
        # Per contact its aliases in their order, and whether each stays.
        aliases = {
            "nord": [
                ("Nord Krankenversicherung AG", True),
                (line, False),
                (f"{nord} (also written as: Nord Krankenversicherung AG; {line})", False),
                ("Nord KV", True),
                # The name without the marker, and the line after another name.
                (f"{nord} (Nord KV)", True),
                (f"Muster Sparkasse (also written as: {line})", True),
            ],
            "stadtwerke": [
                ("Stadtwerke Musterstadt", True),
                ("Stadtwerke Musterstadt GmbH Netz", True),
                (f"{nord} (also written as: Stadtwerke Musterstadt)", True),
            ],
            "energie": [
                ("Muster-Energie 100% (also written as: Muster Energie)", True),
                ("Muster_Energie 1000% (also written as: Muster Energie)", True),
                ("muster_energie 100% (also written as: ME)", True),
                (f"{energie} (also written as: Muster Energie)", False),
            ],
            # The name as the prompt writes it, on one line.
            "spaced": [
                ("Muster Versicherung Süd (also written as: MVS)", False),
                ("MVS", True),
            ],
        }
        await _insert(
            empty_database,
            [
                *(
                    (
                        t.contacts,
                        {"id": ids[key], "name": name, "name_key": name.casefold()}
                        | {"version": version},
                    )
                    for key, (name, version) in names.items()
                ),
                *(
                    (
                        t.contact_aliases,
                        {"contact_id": ids[key], "name": alias, "name_key": alias.casefold()}
                        | {"position": position},
                    )
                    for key, listed in aliases.items()
                    for position, (alias, _) in enumerate(listed)
                ),
                (
                    t.document_types,
                    {"id": ids["type"], "name": "Rechnung (also written as: Invoice)"}
                    | {"name_key": "rechnung (also written as: invoice)"},
                ),
            ],
        )
        kept = sorted(
            (ids[key], alias, position)
            for key, listed in aliases.items()
            for position, (alias, stays) in enumerate(listed)
            if stays
        )
        versions = {"nord": 5, "stadtwerke": 3, "energie": 2, "spaced": 3, "named": 1}

        async def stored() -> tuple[list[tuple[Any, ...]], dict[str, int], list[str]]:
            rows = t.contact_aliases
            async with empty_database.reading() as connection:
                left = await _read_all(
                    connection, select(rows.c.contact_id, rows.c.name, rows.c.position)
                )
                contacts = dict(
                    await _read_all(connection, select(t.contacts.c.id, t.contacts.c.version))
                )
                types = await _read_all(connection, select(t.document_types.c.name))
            by_key = {key: contacts[ids[key]] for key in names}
            return sorted(left), by_key, [name for (name,) in types]

        await migrate(empty_database, "0106")
        assert await stored() == (kept, versions, ["Rechnung (also written as: Invoice)"])
        await downgrade(empty_database, "0105")
        assert await stored() == (kept, versions, ["Rechnung (also written as: Invoice)"])
        await migrate(empty_database)
        assert await stored() == (kept, versions, ["Rechnung (also written as: Invoice)"])
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            contact = await uow.contacts.get(ContactId(ids["nord"]))
        assert contact.version == 5
        assert contact.aliases == [alias for alias, stays in aliases["nord"] if stays]

    async def test_revision_0107_makes_room_for_roles_and_renames_the_rights_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0107: tables for roles and who has them, none made; stored rights may what
        they may now: `admin:mailboxes` and `admin:private_webhooks` become rights of roles, one
        with `admin:manage` gets every right of a role but `manage:private_webhooks`; none
        (every right) stays none. The downgrade takes the rights of roles out again and drops
        the tables."""
        await migrate(empty_database, "0106")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        user = new_id()
        stored = {
            new_id(): ["documents:read", "admin:mailboxes"],
            new_id(): ["admin:private_webhooks", "webhooks:write"],
            new_id(): ["admin:manage", "master_data:write"],
            new_id(): ["documents:upload"],
        }
        operation, rule, application_id = new_id(), new_id(), new_id()
        operations = sa.table(
            "bulk_operations",
            sa.column("id", sa.Uuid()),
            sa.column("user_id", sa.Uuid()),
            sa.column("action", json_type()),
            sa.column("status", sa.Text()),
            sa.column("documents", json_type()),
            sa.column("position", sa.Integer()),
            sa.column("changed", sa.Integer()),
            sa.column("unchanged", sa.Integer()),
            sa.column("skipped", json_type()),
            sa.column("rights", json_type()),
            sa.column("created_at", UtcDateTime()),
            sa.column("version", sa.Integer()),
        )
        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                *_rule_rows(rule, {"name": "Rule", "actions": [], "conditions": {"all": []}}),
                (
                    t.rule_applications,
                    {"id": application_id, "rule_id": rule, "rule_version": 1}
                    | {"user_id": user, "documents": [], "accept_conflicts": []}
                    | {"position": 0, "applied": 0, "unchanged": 0, "skipped": []}
                    | {"rights": ["admin:mailboxes", "documents:read"]},
                ),
                *(
                    (
                        t.api_tokens,
                        {"id": id, "user_id": user, "name": id.hex, "rights": rights}
                        | {"token_hash": id.hex},
                    )
                    for id, rights in stored.items()
                ),
                (
                    operations,
                    {"id": operation, "user_id": user, "action": {}, "status": "done"}
                    | {"documents": [], "position": 0, "changed": 0, "unchanged": 0}
                    | {"skipped": [], "rights": None, "created_at": NOW, "version": 1},
                ),
            ],
        )

        async def rights() -> tuple[dict[UUID, list[str]], Any, Any]:
            async with empty_database.reading() as connection:
                tokens = dict(
                    await _read_all(connection, sa.select(t.api_tokens.c.id, t.api_tokens.c.rights))
                )
                bulk = await _read_all(connection, sa.select(operations.c.rights))
                applied = await _read_all(connection, sa.select(t.rule_applications.c.rights))
            return tokens, bulk, applied

        await migrate(empty_database, "0107")
        tokens, bulk, applied = await rights()
        managed = sorted(
            right.value for right in ROLE_RIGHTS if right is not TokenRight.MANAGE_PRIVATE_WEBHOOKS
        )
        ids = list(stored)
        assert tokens == {
            ids[0]: ["documents:read", "manage:intake"],
            ids[1]: ["manage:private_webhooks", "webhooks:write"],
            ids[2]: sorted(["admin:manage", "master_data:write", *managed]),
            ids[3]: ["documents:upload"],
        }
        assert bulk == [(None,)]
        assert applied == [(["documents:read", "manage:intake"],)]
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            assert await uow.roles.list_all() == []
            assert (await uow.users.get(UserId(user))).roles == frozenset()
        await downgrade(empty_database, "0106")
        tokens, bulk, applied = await rights()
        assert applied == [(["admin:mailboxes", "documents:read"],)]
        assert tokens == {
            ids[0]: ["admin:mailboxes", "documents:read"],
            ids[1]: ["admin:private_webhooks", "webhooks:write"],
            ids[2]: ["admin:mailboxes", "admin:manage", "master_data:write"],
            ids[3]: ["documents:upload"],
        }
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0108_keeps_proposals_and_tells_of_them_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0108: tables for proposals and their documents, none made; the kind
        `proposals` is on for whoever saved preferences with a kind on. The downgrade drops the
        tables, and the kind."""
        await migrate(empty_database, "0107")
        async with empty_database.reading() as connection:
            before = await connection.run_sync(_schema)
        user, silent = new_id(), new_id()
        preferences = t.push_preferences
        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                (t.users, {**_user(silent), "username": "b", "username_key": "b"}),
                *(
                    (
                        preferences,
                        {"user_id": id, "kinds": kinds, "titles": True, "pending": []}
                        | {"notices": [], "version": 1},
                    )
                    for id, kinds in ((user, ["waiting", "rule"]), (silent, []))
                ),
            ],
        )

        async def kinds() -> dict[UUID, list[str]]:
            async with empty_database.reading() as connection:
                rows = await _read_all(
                    connection, select(preferences.c.user_id, preferences.c.kinds)
                )
            return {row[0]: row[1] for row in rows}

        await migrate(empty_database, "0108")
        assert await kinds() == {user: ["proposals", "rule", "waiting"], silent: []}
        async with SqlUnitOfWorkFactory(empty_database)() as uow:
            assert await uow.proposals.list_by_status(ProposalStatus.OPEN) == []
        await downgrade(empty_database, "0107")
        assert await kinds() == {user: ["rule", "waiting"], silent: []}
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == before

    async def test_mail_rules_get_the_tree_with_revision_0062_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0062: a mail rule's list and `any` become the top group of the tree every
        rule has, no conditions NULL; the downgrade turns a plain tree back and drops a rule
        with subgroups or `not`."""
        await migrate(empty_database, "0061")
        mailbox, plain, every, nested = new_id(), new_id(), new_id(), new_id()
        old = sa.table(
            "mail_rules",
            sa.column("id", sa.Uuid()),
            sa.column("mailbox_id", sa.Uuid()),
            *(sa.column(name) for name in ("name", "priority", "any")),
            sa.column("conditions", json_type()),
            *(sa.column(name) for name in ("parts", "after", "enabled")),
            sa.column("created_at", UtcDateTime()),
            sa.column("updated_at", UtcDateTime()),
            sa.column("version", sa.Integer()),
        )
        sender = {"field": "sender", "op": "ends_with", "value": "@stadtwerke.example"}
        rule = {"mailbox_id": mailbox, "parts": "all", "after": "nothing"}
        await _insert(
            empty_database,
            [
                (t.mailboxes, _MAILBOX | {"id": mailbox}),
                (
                    old,
                    rule
                    | {
                        "id": plain,
                        "name": "Plain",
                        "any": True,
                        "conditions": [
                            sender,
                            {"field": "attachments", "op": "present", "value": None},
                        ],
                    },
                ),
                (old, rule | {"id": every, "name": "Every", "any": False, "conditions": []}),
            ],
        )
        await migrate(empty_database, "0062")
        rules = sa.table(  # as revision 0062 left it
            "mail_rules",
            sa.column("id", sa.Uuid()),
            sa.column("mailbox_id", sa.Uuid()),
            *(sa.column(name) for name in ("name", "priority", "parts", "after", "enabled")),
            sa.column("conditions", json_type()),
            sa.column("created_at", UtcDateTime()),
            sa.column("updated_at", UtcDateTime()),
            sa.column("version", sa.Integer()),
        )

        async def trees() -> dict[Any, Any]:
            async with empty_database.reading() as connection:
                rows = await _read_all(connection, select(rules.c.id, rules.c.conditions))
            return dict(rows)

        assert await trees() == {
            plain: {"any": [sender, {"field": "attachments", "op": "present"}]},
            every: None,
        }
        await _insert(
            empty_database,
            [
                (
                    rules,
                    rule
                    | {
                        "id": nested,
                        "name": "Nested",
                        "conditions": {"all": [sender], "not": True},
                    },
                )
            ],
        )

        await downgrade(empty_database, "0061")
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection, select(old.c.id, old.c.any, old.c.conditions).order_by(old.c.name)
            )
        assert rows == [
            (every, False, []),
            (
                plain,
                True,
                [sender, {"field": "attachments", "op": "present", "value": None}],
            ),
        ]

    async def test_mail_rules_get_steps_with_revision_0064_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0064: a mail rule's one action becomes its list of steps (`nothing` none,
        `move` with its folder); the downgrade takes the last step that was an action before."""
        await migrate(empty_database, "0063")
        mailbox = new_id()
        before = sa.table(
            "mail_rules",
            sa.column("id", sa.Uuid()),
            sa.column("mailbox_id", sa.Uuid()),
            *(sa.column(name) for name in ("name", "priority", "parts", "after", "move_to")),
            sa.column("enabled", sa.Boolean()),
            sa.column("created_at", UtcDateTime()),
            sa.column("updated_at", UtcDateTime()),
            sa.column("version", sa.Integer()),
        )
        ids = {after: new_id() for after in ("nothing", "read", "move", "trash")}
        rule = {"mailbox_id": mailbox, "parts": "all", "priority": 1}
        await _insert(
            empty_database,
            [
                (t.mailboxes, _MAILBOX | {"id": mailbox}),
                *(
                    (
                        before,
                        rule
                        | {
                            "id": id_,
                            "name": after,
                            "after": after,
                            "move_to": "Erledigt" if after == "move" else None,
                        },
                    )
                    for after, id_ in ids.items()
                ),
            ],
        )
        await migrate(empty_database)
        rules = t.mail_rules
        async with empty_database.reading() as connection:
            steps = dict(await _read_all(connection, select(rules.c.name, rules.c.steps)))
        assert steps == {
            "nothing": [],
            "read": [{"action": "read"}],
            "move": [{"action": "move", "value": "Erledigt"}],
            "trash": [{"action": "trash"}],
        }
        async with empty_database.writing() as connection:
            await connection.execute(
                sa.update(rules)
                .where(rules.c.id == ids["read"])
                .values(steps=[{"action": "flag", "value": "red"}, {"action": "read"}])
            )

        await downgrade(empty_database, "0063")
        async with empty_database.reading() as connection:
            rows = await _read_all(
                connection, select(before.c.name, before.c.after, before.c.move_to)
            )
        assert sorted(rows) == [
            ("move", "move", "Erledigt"),
            ("nothing", "nothing", None),
            ("read", "read", None),
            ("trash", "trash", None),
        ]
        if empty_database.sqlite_path is None:  # SQLite keeps the default the fill needed
            async with empty_database.reading() as connection:
                columns = await connection.run_sync(
                    lambda sync: {
                        item["name"]: item["default"]
                        for item in sa.inspect(sync).get_columns("mail_rules")
                    }
                )
            assert columns["after"] is None

    async def test_revision_0075_gives_a_switched_off_webhook_its_reason_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0075: the word `failing` of a webhook Lekto switched off becomes a reason
        with its code; one switched by a person keeps none. The downgrade
        writes the word back and restores the schema."""
        await migrate(empty_database, "0074")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        user, failing, active = new_id(), new_id(), new_id()
        old = sa.table(
            "webhooks",
            *(
                sa.column(c.name, sa.Text() if c.name == "disabled_reason" else c.type)
                for c in t.webhooks.c
            ),
        )
        hook = {
            "owner_id": user,
            "name": "Hook",
            "url": "https://example.org/hook",
            "event_types": [],
            "failed_streak": 0,
        }
        await _insert(
            empty_database,
            [
                (t.users, {"id": user, "username": "a", "username_key": "a", "role": "admin"}),
                (old, hook | {"id": failing, "active": False, "disabled_reason": "failing"}),
                (old, hook | {"id": active, "active": True, "disabled_reason": None}),
            ],
        )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rows = await connection.execute(select(t.webhooks.c.id, t.webhooks.c.disabled_reason))
            found = {id: reason for id, reason in rows.all()}
        assert found == {failing: {"code": "webhook_failing", "params": {}}, active: None}
        await downgrade(empty_database, "0074")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            rows = await connection.execute(select(old.c.id, old.c.disabled_reason))
            back = {id: reason for id, reason in rows.all()}
        assert back == {failing: "failing", active: None}

    async def test_the_reasons_of_deliveries_of_revision_0076_come_and_go(
        self, empty_database: Database
    ) -> None:
        """Revision 0076: a delivery Lekto did not send keeps why with its code; the downgrade
        drops it."""
        await migrate(empty_database, "0075")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {
                    item["name"] for item in sa.inspect(sync).get_columns("webhook_deliveries")
                }
            )
        assert "reason" in columns
        await downgrade(empty_database, "0075")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0077_gives_every_document_its_first_version_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0077: every document gets its first version, its original as it came in,
        by who uploaded it (none for a document without uploader); the downgrade forgets the
        versions and keeps the documents."""
        await migrate(empty_database, "0076")
        ids = {name: new_id() for name in ("user", "space", "uploaded", "mailed")}
        documents = _before_0077(t.documents)
        document = {"space_id": ids["space"], "created_at": NOW}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (
                    t.spaces,
                    {
                        "id": ids["space"],
                        "name": "A",
                        "name_key": "a",
                        "personal_of": ids["user"],
                    },
                ),
                (
                    documents,
                    document
                    | {
                        "id": ids["uploaded"],
                        "sha256": "1" * 64,
                        "original_filename": "scan.pdf",
                        "media_type": "application/pdf",
                        "uploaded_by": ids["user"],
                    },
                ),
                (
                    documents,
                    document
                    | {
                        "id": ids["mailed"],
                        "sha256": "2" * 64,
                        "original_filename": "photo.jpg",
                        "media_type": "image/jpeg",
                        "uploaded_by": None,
                    },
                ),
            ],
        )
        await migrate(empty_database, "0077")
        versions = t.document_versions
        async with empty_database.reading() as connection:
            rows = await connection.execute(
                select(
                    versions.c.document_id,
                    versions.c.number,
                    versions.c.sha256,
                    versions.c.original_filename,
                    versions.c.media_type,
                    versions.c.kind,
                    versions.c.created_at,
                    versions.c.created_by,
                    versions.c.detail,
                )
            )
            found = {row[0]: tuple(row[1:]) for row in rows.all()}
        assert found == {
            ids["uploaded"]: (
                1,
                "1" * 64,
                "scan.pdf",
                "application/pdf",
                "received",
                NOW,
                ids["user"],
                {},
            ),
            ids["mailed"]: (1, "2" * 64, "photo.jpg", "image/jpeg", "received", NOW, None, {}),
        }
        await downgrade(empty_database, "0076")
        async with empty_database.reading() as connection:
            kept = await connection.execute(select(documents.c.id, documents.c.sha256))
            assert dict(kept.all()) == {ids["uploaded"]: "1" * 64, ids["mailed"]: "2" * 64}
            tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
        assert "document_versions" not in tables

    async def test_revision_0078_adds_separate_skipped_and_takes_it_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0078: every document gets `separate` skipped. The downgrade drops the node
        from the states, the log, the jobs and the undelivered events; a document whose
        `separate` had not run gets jobs for OCR and the page images (not a second one it has);
        a version of a stack's first part counts as edited."""
        await migrate(empty_database, "0077")
        ids = {name: new_id() for name in ("user", "space", "before", "stack", "queued", "event")}

        def state(status: str, outcome: str | None = None) -> dict[str, Any]:
            return {"status": status, "outcome": outcome, "started_at": None, "finished_at": None}

        ok, waiting = state("done", "ok"), state("waiting")
        later = ("ocr", "pages", "parse", *_SIGNALS, "judge", "fields", "relate", "apply_rules")
        done = {"receive": ok, **dict.fromkeys(later, ok), "file": ok}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (
                    t.spaces,
                    {
                        "id": ids["space"],
                        "name": "A",
                        "name_key": "a",
                        "personal_of": ids["user"],
                    },
                ),
                (
                    t.documents,
                    {"id": ids["before"], "space_id": ids["space"], "processing_nodes": done},
                ),
            ],
        )

        async def nodes() -> dict[Any, Any]:
            async with empty_database.reading() as connection:
                rows = await connection.execute(
                    select(t.documents.c.id, t.documents.c.processing_nodes)
                )
                return {id: graph for id, graph in rows.all()}

        await migrate(empty_database, "0078")
        assert await nodes() == {ids["before"]: {**done, "separate": state("skipped")}}

        # Two stacks whose `separate` waits, one of them with its OCR queued already; what the
        # node left in the log, the jobs and the events; the versions of a split stack.
        stacked = {"receive": ok, "separate": waiting, **dict.fromkeys(later, waiting)}
        stacked["file"] = waiting
        stack, queued = str(ids["stack"]), str(ids["queued"])

        def job(document: str, node: str) -> dict[str, Any]:
            return {
                "id": new_id(),
                "kind": "pipeline.node",
                "payload": {"document_id": document, "node": node, "run": 1},
                "dedup_key": f"{document}:1:{node}",
            }

        def event(node: str) -> dict[str, Any]:
            payload = {"document_id": stack, "node": node, "run": 1}
            return {"event_id": new_id(), "type": "document.node_started", "payload": payload}

        version = {"document_id": ids["before"], "media_type": "application/pdf"}
        await _insert(
            empty_database,
            [
                *(
                    (
                        t.documents,
                        {
                            "id": ids[name],
                            "space_id": ids["space"],
                            "sha256": str(number) * 64,
                            "processing_nodes": stacked,
                        },
                    )
                    for number, name in enumerate(("stack", "queued"), start=1)
                ),
                (t.jobs, job(stack, "separate")),
                (t.jobs, job(queued, "ocr")),
                (t.outbox, event("separate")),
                (t.outbox, event("receive")),
                *(
                    (
                        t.processing_log,
                        {"document_id": ids["before"], "node": node, "input": {}, "output": {}},
                    )
                    for node in ("receive", "separate")
                ),
                *(
                    (
                        t.document_versions,
                        version
                        | {"number": number, "sha256": name * 64, "original_filename": name}
                        | {"kind": kind},
                    )
                    for number, name, kind in ((1, "a", "received"), (2, "b", "separated"))
                ),
            ],
        )

        await downgrade(empty_database, "0077")
        assert await nodes() == {
            ids["before"]: done,
            ids["stack"]: {node: s for node, s in stacked.items() if node != "separate"},
            ids["queued"]: {node: s for node, s in stacked.items() if node != "separate"},
        }
        async with empty_database.reading() as connection:
            jobs = await _read_all(
                connection, select(t.jobs.c.dedup_key).where(t.jobs.c.status == "queued")
            )
            events = await _read_all(connection, select(t.outbox.c.payload))
            log = await _read_all(connection, select(t.processing_log.c.node))
            kinds = await _read_all(
                connection, select(t.document_versions.c.number, t.document_versions.c.kind)
            )
        assert sorted(key for (key,) in jobs) == sorted(
            [f"{stack}:1:ocr", f"{stack}:1:pages", f"{queued}:1:ocr", f"{queued}:1:pages"]
        )
        assert [payload["node"] for (payload,) in events] == ["receive"]
        assert [node for (node,) in log] == ["receive"]
        assert sorted(kinds) == [(1, "received"), (2, "edited")]

    async def test_revision_0079_drops_versions_nobody_checked_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0079: sessions, API tokens, known devices, external identities and failed
        sign-ins lose their `version`, keeping their rows; the downgrade gives it back at 1, on
        SQLite by copying the table, as the earlier revisions made it."""
        await migrate(empty_database, "0078")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        async with empty_database.writing() as connection:
            await connection.exec_driver_sql(
                "INSERT INTO login_failures (key, failures, first_failure_at, version) "
                "VALUES ('account:jane', 2, '2026-11-19 08:00:00.000000', 7)"
            )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {
                    table: {item["name"] for item in sa.inspect(sync).get_columns(table)}
                    for table in ("sessions", "login_failures")
                }
            )
            kept = await _read_all(connection, sa.text("SELECT key, failures FROM login_failures"))
        assert "version" not in columns["sessions"] | columns["login_failures"]
        assert kept == [("account:jane", 2)]
        await downgrade(empty_database, "0078")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            back = await _read_all(
                connection, sa.text("SELECT key, failures, version FROM login_failures")
            )
        assert back == [("account:jane", 2, 1)]

    async def test_revision_0081_gives_tokens_the_rights_of_their_scope_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0081: each API token gets the rights of its scope as the presets give them
        now (an admin's with the admin rights, but for uploading); bulk operations and rule
        applications get room for the rights they start with. The downgrade gives each token the
        scope whose rights it holds."""
        await migrate(empty_database, "0080")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        tokens = sa.table(
            "api_tokens",
            *(sa.column(c.name, c.type) for c in t.api_tokens.c if c.name != "rights"),
            sa.column("scope", sa.Text()),
        )
        admin, user = new_id(), new_id()
        scopes = {(admin, scope): new_id() for scope in TokenScope} | {
            (user, scope): new_id() for scope in TokenScope
        }
        await _insert(
            empty_database,
            [
                (t.users, _user(user)),
                (t.users, {"id": admin, "username": "b", "username_key": "b", "role": "admin"}),
                *(
                    (
                        tokens,
                        {
                            "id": id,
                            "user_id": owner,
                            "name": f"{scope.value} {id}",
                            "scope": scope.value,
                            "token_hash": id.hex,
                        },
                    )
                    for (owner, scope), id in scopes.items()
                ),
            ],
        )
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rights = dict(
                await _read_all(connection, sa.select(t.api_tokens.c.id, t.api_tokens.c.rights))
            )
            columns = await connection.run_sync(
                lambda sync: {
                    table: {item["name"] for item in sa.inspect(sync).get_columns(table)}
                    for table in ("api_tokens", "bulk_operations", "rule_applications")
                }
            )
        for (owner, scope), id in scopes.items():
            held = ADMIN_RIGHTS | ROLE_RIGHTS if owner == admin else frozenset()
            assert frozenset(TokenRight(item) for item in rights[id]) == scope.rights(held=held), (
                scope
            )
        assert "scope" not in columns["api_tokens"]
        assert "rights" in columns["bulk_operations"] & columns["rule_applications"]
        await downgrade(empty_database, "0080")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
            back = dict(await _read_all(connection, sa.select(tokens.c.id, tokens.c.scope)))
        assert back == {id: scope.value for (_, scope), id in scopes.items()}

    async def test_revision_0082_gives_webhooks_their_token_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0082: a webhook gets the API token it was created through (none for those
        before); the downgrade drops it."""
        await migrate(empty_database, "0081")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_columns("webhooks")}
            )
        assert "api_token_id" in columns
        await downgrade(empty_database, "0081")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0083_makes_the_instance_id_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0083: the instance gets one random id; the downgrade drops it."""
        await migrate(empty_database, "0082")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rows = await _read_all(connection, sa.select(t.instance.c.key, t.instance.c.id))
        assert len(rows) == 1 and rows[0][0] == 1
        assert UUID(str(rows[0][1])).version == 4
        await downgrade(empty_database, "0082")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0084_keeps_the_last_update_check_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0084: the instance's row gets room for the last look at the releases; the
        id stays; the downgrade drops the room."""
        await migrate(empty_database, "0083")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
            before = await _read_all(connection, sa.text("SELECT id FROM instance"))
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_columns("instance")}
            )
            after = await _read_all(connection, sa.select(t.instance.c.id))
        assert {
            "update_checked_at",
            "latest_version",
            "latest_published_at",
            "latest_url",
        } <= columns
        assert [str(row[0]).replace("-", "") for row in after] == [
            str(row[0]).replace("-", "") for row in before
        ]
        await downgrade(empty_database, "0083")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0087_keeps_the_questions_of_yellow_documents_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0087: a yellow document gets the fields its uncertain nodes left open (the
        checks of each node's latest log entry that are not OK) and its questions; an uncertain
        node that left none, or a log without checks, is other. An entry written beside
        processing (a person changed the document afterwards) is not the node's latest. A
        document that is not yellow gets none. The downgrade drops the table and the open
        fields."""
        await migrate(empty_database, "0086")
        names = ("user", "space", "yellow", "bare", "ruled", "green")
        ids = {name: new_id() for name in names}

        def state(outcome: str) -> dict[str, Any]:
            return {"status": "done", "outcome": outcome, "started_at": None, "finished_at": None}

        ok, uncertain = state("ok"), state("uncertain")
        nodes = ("receive", "separate", "ocr", "pages", "parse", *_SIGNALS, "judge", "fields")
        graphs = {
            "yellow": {**dict.fromkeys(nodes, ok), "judge": uncertain, "fields": uncertain},
            "bare": {**dict.fromkeys(nodes, ok), "ocr": uncertain},
            "ruled": {**dict.fromkeys(nodes, ok), "apply_rules": uncertain},
            "green": dict.fromkeys(nodes, ok),
        }

        def check(field: str, outcome: str) -> dict[str, Any]:
            return {"field": field, "outcome": outcome, "confidence": 0.5}

        field = f"field:{new_id()}"
        log = {"input": {}, "started_at": NOW, "duration_us": 1_000}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (
                    t.spaces,
                    {"id": ids["space"], "name": "A", "name_key": "a", "personal_of": ids["user"]},
                ),
                *(
                    (
                        t.documents,
                        {
                            "id": ids[name],
                            "space_id": ids["space"],
                            "sha256": str(number) * 64,
                            "lane": "green" if name == "green" else "yellow",
                            "processing_nodes": graph,
                        },
                    )
                    for number, (name, graph) in enumerate(graphs.items())
                ),
                # An older entry of the judge; the latest counts.
                (
                    t.processing_log,
                    {
                        **log,
                        "document_id": ids["yellow"],
                        "node": "judge",
                        "output": {"fields": [check("topic", "uncertain")]},
                    },
                ),
                (
                    t.processing_log,
                    {
                        **log,
                        "document_id": ids["yellow"],
                        "node": "judge",
                        "output": {
                            "fields": [
                                check("contact", "uncertain"),
                                check("document_date", "ok"),
                                check("contact", "uncertain"),
                            ]
                        },
                    },
                ),
                (
                    t.processing_log,
                    {
                        **log,
                        "document_id": ids["yellow"],
                        "node": "fields",
                        "output": {"fields": [check(field, "uncertain")]},
                    },
                ),
                (
                    t.processing_log,
                    {**log, "document_id": ids["bare"], "node": "ocr", "output": {}},
                ),
                # A rule asked for a review; what was written beside processing afterwards (a
                # change by a person, a rule applied on request, a space chosen by hand, as
                # named at this revision) stands under the same node and says nothing about it.
                (
                    t.processing_log,
                    {
                        **log,
                        "document_id": ids["ruled"],
                        "node": "apply_rules",
                        "model_version": "rules",
                        "output": {"fields": [check("review", "uncertain")]},
                    },
                ),
                *(
                    (
                        t.processing_log,
                        {
                            **log,
                            "document_id": ids["ruled"],
                            "node": "apply_rules",
                            "model_version": beside,
                            "output": {"changed": ["tags"]},
                        },
                    )
                    for beside in ("rules:change", "rules:apply", "person:space")
                ),
            ],
        )
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)

        async def stored() -> dict[Any, Any]:
            async with empty_database.reading() as connection:
                rows = await connection.execute(
                    select(t.documents.c.id, t.documents.c.processing_nodes)
                )
                return {id: graph for id, graph in rows.all()}

        await migrate(empty_database)
        async with empty_database.reading() as connection:
            questions = (
                await connection.execute(
                    select(t.document_questions.c.document_id, t.document_questions.c.question)
                )
            ).all()
        assert sorted((str(id), question) for id, question in questions) == sorted(
            [
                (str(ids["yellow"]), "contact"),
                (str(ids["yellow"]), "fields"),
                (str(ids["bare"]), "other"),
                (str(ids["ruled"]), "review"),
            ]
        )
        after = await stored()
        assert after[ids["yellow"]]["judge"]["open_fields"] == ["contact"]
        assert after[ids["yellow"]]["fields"]["open_fields"] == [field]
        assert "open_fields" not in after[ids["bare"]]["ocr"]
        assert after[ids["ruled"]]["apply_rules"]["open_fields"] == ["review"]
        assert after[ids["green"]] == graphs["green"]

        await downgrade(empty_database, "0086")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema
        assert await stored() == {ids[name]: graph for name, graph in graphs.items()}

    async def test_revision_0088_keeps_when_a_tag_was_closed_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0088: tags get room for when they were closed, every tag open; the
        downgrade drops it."""
        await migrate(empty_database, "0087")
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            columns = await connection.run_sync(
                lambda sync: {item["name"] for item in sa.inspect(sync).get_columns("tags")}
            )
        assert "closed_at" in columns
        await downgrade(empty_database, "0087")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0090_turns_the_shortcuts_of_one_key_on_for_every_user_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0090: every user has the web UI's shortcuts of a single character key on;
        the downgrade drops the choice."""
        await migrate(empty_database, "0089")
        user = new_id()
        await _insert(empty_database, [(_before_0090(t.users), _user(user))])
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rows = await connection.execute(select(t.users.c.id, t.users.c.character_keys))
            assert rows.all() == [(user, True)]
        await downgrade(empty_database, "0089")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0089_lets_every_run_but_a_migration_s_read_by_setting_and_back(
        self, empty_database: Database
    ) -> None:
        """Revision 0089: the run of every document may have the vision model read as the
        setting says, but that of a migrated one; the downgrade drops it."""
        await migrate(empty_database, "0088")
        names = ("user", "space", "web", "migration")
        ids = {name: new_id() for name in names}
        await _insert(
            empty_database,
            [
                (t.users, _user(ids["user"])),
                (
                    t.spaces,
                    {"id": ids["space"], "name": "A", "name_key": "a", "personal_of": ids["user"]},
                ),
                *(
                    (
                        _before_0089(t.documents),
                        {
                            "id": ids[channel],
                            "space_id": ids["space"],
                            "sha256": str(number) * 64,
                            "channel": channel,
                        },
                    )
                    for number, channel in enumerate(("web", "migration"))
                ),
            ],
        )
        async with empty_database.reading() as connection:
            schema = await connection.run_sync(_schema)
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            rows = await connection.execute(
                select(t.documents.c.id, t.documents.c.processing_vision_by_setting)
            )
            by_setting = {id: value for id, value in rows.all()}
        assert by_setting == {ids["web"]: True, ids["migration"]: False}
        await downgrade(empty_database, "0088")
        async with empty_database.reading() as connection:
            assert await connection.run_sync(_schema) == schema

    async def test_revision_0067_turns_the_json_null_into_null(
        self, empty_database: Database
    ) -> None:
        """Revision 0067: the JSON `null` the column type wrote for an empty value becomes SQL
        NULL in every JSON column that may be empty, which the type writes from then on; the
        downgrade leaves it. The revision names every such column of its schema."""
        await migrate(empty_database, "0066")

        def nullable_json(sync: Connection) -> set[tuple[str, str]]:
            inspector = inspect(sync)
            return {
                (table, column["name"])
                for table in inspector.get_table_names()
                for column in inspector.get_columns(table)
                if isinstance(column["type"], sa.JSON) and column["nullable"]
            }

        async with empty_database.reading() as connection:
            assert await connection.run_sync(nullable_json) == set(v0067.COLUMNS)
        mailbox, every, some = new_id(), new_id(), new_id()
        tree = {"all": [{"field": "subject", "op": "contains", "value": "Rechnung"}]}
        reason = {"code": "mail_rule_type_gone", "params": {}}
        empty = {"error": None, "skipped": None, "step_failed": None}
        rule = {"mailbox_id": mailbox, "parts": "all", "priority": 1, "steps": [], "enabled": True}
        await _insert(
            empty_database,
            [
                (_json_null_before_0067(t.mailboxes), _MAILBOX | empty | {"id": mailbox}),
                (
                    _json_null_before_0067(t.mail_rules),
                    rule
                    | {"id": every, "name": "every", "conditions": None, "disabled_reason": None},
                ),
                (
                    _json_null_before_0067(t.mail_rules),
                    rule
                    | {"id": some, "name": "some", "conditions": tree, "disabled_reason": reason},
                ),
            ],
        )
        boxes, rules = t.mailboxes, t.mail_rules
        columns = [
            boxes.c.error,
            boxes.c.skipped,
            boxes.c.step_failed,
            rules.c.conditions,
            rules.c.disabled_reason,
        ]

        async def empties() -> list[tuple[int, int]]:
            """Per column: the rows with the JSON `null`, the rows with NULL."""
            async with empty_database.reading() as connection:

                async def count(where: Any) -> int:
                    return (
                        await connection.execute(select(sa.func.count()).where(where))
                    ).scalar_one()

                return [
                    (await count(sa.cast(column, sa.Text) == "null"), await count(column.is_(None)))
                    for column in columns
                ]

        assert await empties() == [(1, 0)] * len(columns)
        await migrate(empty_database)
        assert await empties() == [(0, 1)] * len(columns)
        async with empty_database.reading() as connection:
            kept = await _read_all(
                connection,
                select(rules.c.conditions, rules.c.disabled_reason).where(rules.c.id == some),
            )
        assert kept == [(tree, reason)]
        await downgrade(empty_database, "0066")
        assert await empties() == [(0, 1)] * len(columns)

    async def test_migrations_match_the_table_definitions(
        self, empty_database: Database, model_database: Database
    ) -> None:
        """Alembic's comparison, plus the DDL as the database reports it, with the predicates
        of partial indexes and SQLite's AUTOINCREMENT."""
        await migrate(empty_database)
        async with empty_database.reading() as connection:
            differences = await connection.run_sync(_compare)
            migrated = await connection.run_sync(_schema)
        assert differences == []
        async with model_database.writing() as connection:
            await connection.run_sync(t.metadata.create_all)
        async with model_database.reading() as connection:
            modelled = await connection.run_sync(_schema)
        assert migrated == modelled


_OLD = {
    "drawers": sa.table(
        "drawers",
        sa.column("id", sa.Uuid()),
        sa.column("owner_id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("name_key", sa.Text()),
        sa.column("is_default", sa.Boolean()),
        sa.column("created_at", UtcDateTime()),
        sa.column("version", sa.Integer()),
    ),
    "shares": sa.table(
        "drawer_shares",
        sa.column("drawer_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("level", sa.Text()),
    ),
    "definitions": sa.table(
        "attribute_definitions",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("name_key", sa.Text()),
        sa.column("data_type", sa.Text()),
        sa.column("is_global", sa.Boolean()),
        sa.column("choices", json_type()),
        sa.column("created_at", UtcDateTime()),
        sa.column("version", sa.Integer()),
    ),
    "types": sa.table(
        "attribute_document_types",
        sa.column("attribute_id", sa.Uuid()),
        sa.column("document_type_id", sa.Uuid()),
    ),
    "values": sa.table(
        "document_attributes",
        sa.column("document_id", sa.Uuid()),
        sa.column("attribute_id", sa.Uuid()),
        sa.column("kind", sa.Text()),
        sa.column("value_text", sa.Text()),
    ),
}
_MAILBOX: dict[str, Any] = {
    "name": "Home",
    "name_key": "home",
    "host": "imap.example.test",
    "port": 993,
    "security": "tls",
    "username": "home",
    "password": b"x",
    "folders": ["INBOX"],
    "interval_seconds": 300,
    "start": "since_setup",
    "fallback": "nothing",
    "mails": 0,
    "documents": 0,
}
_SIGNALS = ("signal_llm", "signal_classifier", "signal_neighbours", "signal_facts")
_OK_UP_TO_CLASSIFY = {"receive": "ok", "ocr": "ok", "parse": "ok", "classify": "ok"}

_TEMPLATE_KINDS_OF_0_21 = (
    "iban",
    "vat_id",
    "customer_number",
    "personnel_number",
    "email_domain",
    "creditor_id",
    "commercial_register",
    "tax_number",
    "contract_number",
    "meter_number",
    "mandate_reference",
    "license_plate",
    "invoice_number",
    "credit_note_number",
    "order_number",
    "file_reference",
    "our_reference",
    "claim_number",
    "ticket_number",
    "your_reference",
    "letter_date",
)
"""The kinds of facts a template of Lekto 0.21.0 could name (`facts.<kind>`), as it named them
then: every kind but a person's."""

_DEFAULTS: dict[str, Any] = {
    "created_at": NOW,
    "updated_at": NOW,
    "occurred_at": NOW,
    "recorded_at": NOW,
    "started_at": NOW,
    "run_at": NOW,
    "version": 1,
    "is_default": True,
    "data_type": "date",
    "is_global": False,
    "choices": [],
    "kind": "text",
    "value_text": "Monday",
    "sha256": "0" * 64,
    "title": "T",
    "original_filename": "t.pdf",
    "media_type": "application/pdf",
    "channel": "api",
    "processing_status": "processing",
    "processing_run": 1,
    "processing_outcomes": {},
    "run": 1,
    "outcome": "ok",
    "pipeline_version": "1",
    "duration_us": 1,
    "enabled": True,
    "name": "N",
    "priority": 1,
    "triggers": ["ingest"],
    "status": "queued",
    "attempts": 0,
    "releases": 0,
}


def _json_null_before_0067(table: sa.Table) -> sa.TableClause:
    """`table` with its JSON columns as the type wrote them before revision 0067: a `None` as
    the JSON `null`."""
    before = sa.JSON().with_variant(JSONB(), "postgresql")
    return sa.table(
        table.name,
        *(
            sa.column(column.name, before if isinstance(column.type, sa.JSON) else column.type)
            for column in table.c
        ),
    )


def _user(id: UUID) -> dict[str, Any]:
    """The row of a user `a`."""
    return {"id": id, "username": "a", "username_key": "a", "role": "user"}


def _rule_rows(
    id: UUID, *versions: Mapping[str, Any], deleted: bool = False
) -> list[tuple[sa.TableClause, Mapping[str, Any]]]:
    """The rows of a rule, deleted or not, with `versions` numbered from 1 (each with at least a
    name and its actions)."""
    rule = {"id": id, "scope": "global", "current_version": len(versions)}
    return [
        (t.rules, rule | ({"enabled": False, "deleted_at": NOW} if deleted else {})),
        *(
            (t.rule_versions, {"rule_id": id, "number": number} | dict(version))
            for number, version in enumerate(versions, 1)
        ),
    ]


def _strings(connection: Connection) -> set[str]:
    """Every string in the tables, the keys and strings of the JSON ones too."""
    found: set[str] = set()

    def collect(value: Any) -> None:
        if isinstance(value, str):
            found.add(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                collect(key)
                collect(item)
        elif isinstance(value, list | tuple):
            for item in value:
                collect(item)

    metadata = sa.MetaData()
    metadata.reflect(connection)
    for table in metadata.tables.values():
        for row in connection.execute(select(table)):
            collect(list(row))
    return found


async def _insert(
    database: Database, rows: Iterable[tuple[sa.TableClause, Mapping[str, Any]]]
) -> None:
    """Write `rows` in one transaction, each with the `_DEFAULTS` its table has columns for."""
    async with database.writing() as connection:
        for table, values in rows:
            defaults = {k: v for k, v in _DEFAULTS.items() if k in table.c}
            await connection.execute(insert(table).values({**defaults, **values}))


async def _read_all(connection: AsyncConnection, query: Any) -> list[tuple[Any, ...]]:
    """The rows of `query` as tuples, in the order the database returns them."""
    return [tuple(row) for row in (await connection.execute(query)).all()]


async def _only_rows(connection: AsyncConnection, *tables: sa.TableClause) -> list[Any]:
    """The one row of each of `tables`."""
    return [(await connection.execute(select(table))).one() for table in tables]


async def _stored(database: Database, *, old: bool) -> dict[str, Any]:
    """The rows of `test_attributes_become_fields_and_back`, under the old or new names."""
    prefix = "attribute" if old else "field"
    id = sa.column(f"{prefix}_id", sa.Uuid())
    definitions = sa.table(
        f"{prefix}_definitions",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("data_type", sa.Text()),
    )
    types = sa.table(f"{prefix}_document_types", id, sa.column("document_type_id", sa.Uuid()))
    values = sa.table(
        "document_attributes" if old else "document_fields",
        sa.column("document_id", sa.Uuid()),
        sa.column(id.name, sa.Uuid()),
        sa.column("kind", sa.Text()),
        sa.column("value_text", sa.Text()),
    )
    documents = _before_0009(t.documents) if old else _lasting(_before_0021(t.documents))
    log_table = _before_0009(t.processing_log) if old else _before_0038(t.processing_log)
    async with database.reading() as connection:
        definition, scope, value = await _only_rows(connection, definitions, types, values)
        document, log = await _only_rows(connection, documents, log_table)
        rule, job, event = await _only_rows(
            connection, _before_0033(t.rule_versions), _before_0037(t.jobs), t.outbox
        )
    return {
        "definition": tuple(definition),
        "scope": tuple(scope),
        "value": tuple(value),
        "document": (
            (document.processing_step, document.processing_outcomes)
            if old
            else _current_and_outcomes(document.processing_nodes)
        ),
        "log": (log.step if old else log.node, log.output),
        "rule": (rule.conditions, rule.actions),
        "job": (job.payload, job.dedup_key),
        "event": event.payload,
    }


async def _node_names(database: Database, *, old: bool) -> dict[str, Any]:
    """The rows of `test_steps_become_nodes_and_back`, under the old or new names."""
    documents = _before_0009(t.documents) if old else _lasting(_before_0021(t.documents))
    log_table = _before_0009(t.processing_log) if old else _before_0038(t.processing_log)
    async with database.reading() as connection:
        document, log = await _only_rows(connection, documents, log_table)
        job, event = await _only_rows(connection, _before_0037(t.jobs), t.outbox)
        webhook, delivery = await _only_rows(
            connection, _before_0043(t.webhooks), _before_0076(t.webhook_deliveries)
        )
    return {
        "document": (
            document.processing_step if old else _current_and_outcomes(document.processing_nodes)[0]
        ),
        "log": log.step if old else log.node,
        "job": (job.kind, job.payload),
        "event": (event.type, event.payload),
        "webhook": webhook.event_types,
        "delivery": delivery.event_type,
    }


async def _node_states(database: Database, ids: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`processing_nodes` of the documents of `ids`, by name."""
    by_id = {id: name for name, id in ids.items()}
    return {
        by_id[row.id]: row.processing_nodes
        for row in await _document_rows(database)
        if row.id in by_id
    }


async def _document_rows(database: Database, *, old: bool = False) -> list[Any]:
    table = _before_0010(t.documents) if old else _lasting(_before_0021(t.documents))
    async with database.reading() as connection:
        return list((await connection.execute(select(table).order_by(table.c.sha256))).all())


def _drawer(table: sa.TableClause) -> sa.TableClause:
    """`table` (documents) with the space column as the revisions before 0024 named it, for
    rows written there; the other helpers leave the column out, so they read at any revision."""
    columns = [sa.column(c.name, c.type) for c in table.c]
    return sa.table(table.name, *columns, sa.column("drawer_id", sa.Uuid()))


# The columns of `documents` revision 0030 added for the inbox.
_INBOX_COLUMNS = frozenset({"new_at", "processing_baseline", "processing_decided"})


def _before_0105(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0105 had it: no resubmission, retention date or state
    hidden of a document, no retention period of a type or tag."""
    added = {
        "documents": {
            column.name
            for column in t.documents.c
            if column.name.startswith(("resubmission_", "retain", "retention_", "hidden_"))
        },
        "document_types": {"retention"},
        "tags": {"retention"},
    }
    return sa.table(
        table.name,
        *(sa.column(c.name, c.type) for c in table.c if c.name not in added.get(table.name, ())),
    )


def _before_0102(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0102 had it: no trigger by a date, no review without
    questions, no bundled notices."""
    added = {
        "documents": {"reviews"},
        "rules": {"dates_since"},
        "rule_versions": {"date"},
        "instance": {"rule_date_day", "rule_date_at"},
        "push_preferences": {"notices"},
    }
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0105(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0094(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0094 had it: no trash."""
    added = {
        "documents": {"trashed_at", "trashed_by", "trash_reason", "trash_detail"},
        "document_versions": {"trashed"},
    }
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0102(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0090(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0090 had it: no choice of the shortcuts of a single
    character key."""
    added = {"users": {"character_keys"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0094(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0089(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0089 had it: no run that may read with the vision model
    as the setting says."""
    added = {"documents": {"processing_vision_by_setting"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0090(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0082(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0082 had it: no token a webhook was created through."""
    added = {"webhooks": {"api_token_id"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0089(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0077(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0077 had it: no run that reads a new version."""
    added = {"documents": {"processing_new_version"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0082(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0076(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0076 had it: no reason of a delivery."""
    added = {"webhook_deliveries": {"reason"}}
    return sa.table(
        table.name,
        *(sa.column(c.name, c.type) for c in table.c if c.name not in added.get(table.name, ())),
    )


def _before_0054(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0054 had it: no API token beside who decided."""
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0077(table).c
            if c.name not in {"via_token_id", "via_token_name"}
        ),
    )


def _before_0046(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0046 had it: no webhook serves as a model call, a task
    keeps no context."""
    added = {"webhooks": {"model_call", "model_call_timeout_seconds"}, "tasks": {"context"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0054(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0045(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0045 had it: no limit of a webhook's open tasks."""
    added = {"webhooks": {"max_open_tasks"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0046(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0044(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0044 had it: no body of a webhook's choice."""
    added = {"webhooks": {"body", "body_template"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0045(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0043(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0043 had it: no headers of a webhook's own."""
    added = {"webhooks": {"header_names", "headers"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0044(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0041(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0041 had it: no times or result of a job."""
    added = {"jobs": {"started_at", "finished_at", "result"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0043(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


_DOCUMENT_IDENTIFIERS = sa.table(
    "document_identifiers",
    sa.column("document_id", sa.Uuid()),
    sa.column("kind", sa.Text()),
    sa.column("value", sa.Text()),
)
"""What a document showed until revision 0047 (then `document_facts`)."""

_FACTS_UNTIL_0096 = sa.table(
    "document_facts",
    *(sa.column(c.name, c.type) for c in t.document_facts.c),
    sa.column("role", sa.Text()),
)
"""The facts of a document until revision 0096 (then without their role)."""


def _before_0040(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0040 had it: no spaces a learned identifier was learned
    in."""
    added = {"contact_identifiers": {"learned_in"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0041(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0038(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0038 had it: no reasons with codes in the log."""
    added = {"processing_log": {"reasons"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0040(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0037(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0037 had it: no coalesce key of a job."""
    added = {"jobs": {"coalesce_key"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0038(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0036(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0036 had it: no first lane of a document."""
    added = {"documents": {"first_lane"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0037(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0035(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0035 had it: no display name of a user, no user named by
    a contact's identifier."""
    added = {"users": {"display_name", "display_name_key"}, "contact_identifiers": {"user_id"}}
    return sa.table(
        table.name,
        *(sa.column(c.name, c.type) for c in table.c if c.name not in added.get(table.name, ())),
    )


def _before_0034(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0034 had it: no description of a space, no decided
    space of a document."""
    added = {"spaces": {"description"}, "documents": {"space_confirmed_at"}}
    return sa.table(
        table.name,
        *(
            sa.column(c.name, c.type)
            for c in _before_0036(table).c
            if c.name not in added.get(table.name, ())
        ),
    )


def _before_0033(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0033 had it: a space with an owner (one of theirs their
    default space), a document and a user rule with an owner."""
    columns = [sa.column(c.name, c.type) for c in _before_0034(table).c]
    if table.name == "spaces":
        columns = [c for c in columns if c.name != "personal_of"]
        columns += [sa.column("owner_id", sa.Uuid()), sa.column("is_default", sa.Boolean())]
    elif table.name == "documents":
        columns = [
            sa.column("owner_id", sa.Uuid()) if c.name == "uploaded_by" else c for c in columns
        ]
    elif table.name == "rules":
        columns = [sa.column("owner_id", sa.Uuid()) if c.name == "space_id" else c for c in columns]
    elif table.name == "rule_versions":
        columns = [c for c in columns if c.name != "space_id"]
    elif table.name == "inbox_seen":
        columns = [c for c in columns if c.name != "silent"]
    return sa.table(table.name, *columns)


def _lasting(table: sa.TableClause) -> sa.TableClause:
    """`table` without the owner, which revision 0033 takes away: what is read after it."""
    return sa.table(
        table.name, *(sa.column(c.name, c.type) for c in table.c if c.name != "owner_id")
    )


_SHARES = sa.table(
    "space_shares",
    sa.column("space_id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("level", sa.Text()),
)
"""The shares of a space before revision 0033."""


def _before_0030(table: sa.Table) -> sa.TableClause:
    """`table` (documents) as the revisions before 0030 had it: nothing for the inbox."""
    return sa.table(
        table.name,
        *(sa.column(c.name, c.type) for c in _before_0033(table).c if c.name not in _INBOX_COLUMNS),
    )


def _before_0021(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0021 had it: no vision reading of the run, no sort key
    of the title (0023), no topic (0027) and nothing for the inbox (0030); without the space
    column (see `_drawer`)."""
    later = {"processing_vision", "title_key", "space_id", "topic_id", *_INBOX_COLUMNS}
    return sa.table(
        table.name,
        *(sa.column(c.name, c.type) for c in _before_0033(table).c if c.name not in later),
    )


def _before_0010(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0010 had it: the current node and the outcomes instead
    of the state of every node, and no page count (0011), confirmation (0014), vision reading
    (0021), sort key of the title (0023), topic (0027) or inbox (0030); without the space
    column (see `_drawer`)."""
    later = {
        "processing_nodes",
        "page_count",
        "confirmed_at",
        "processing_vision",
        "title_key",
        "space_id",
        "topic_id",
        *_INBOX_COLUMNS,
    }
    columns = [sa.column(c.name, c.type) for c in _before_0033(table).c if c.name not in later]
    if table.name == "documents":
        columns.append(sa.column("processing_node", sa.Text()))
        columns.append(sa.column("processing_outcomes", json_type()))
    return sa.table(table.name, *columns)


def _before_0009(table: sa.Table) -> sa.TableClause:
    """`table` as the revisions before 0009 had it: the node columns under their old names."""
    old = {"processing_node": "processing_step", "node": "step"}
    before = _before_0010(table)
    return sa.table(table.name, *(sa.column(old.get(c.name, c.name), c.type) for c in before.c))


def _current_and_outcomes(nodes: dict[str, Any]) -> tuple[str | None, dict[str, str]]:
    """The current node and the outcomes as the revisions before 0010 stored them, derived
    from the state of every node (the way the downgrade does it), in graph order."""
    waiting = [node.value for node in NODES if nodes.get(node.value, {}).get("status") == "waiting"]
    outcomes = {
        name: state["outcome"]
        for name, state in nodes.items()
        if name != "pages" and state["outcome"] is not None
    }
    return (waiting[0] if waiting else None), outcomes


def _compare(connection: Connection) -> list[Any]:
    context = MigrationContext.configure(connection, opts={"compare_type": True})
    return list(compare_metadata(context, t.metadata))


def _schema(connection: Connection) -> set[tuple[Any, ...]]:
    """Tables, columns, constraints and indexes as the database describes them."""
    if connection.dialect.name == "sqlite":
        query = (
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' AND name NOT LIKE '%alembic_version%'"
        )
        return {
            (kind, name, _table_clauses(sql) if kind == "table" else " ".join(sql.split()))
            for kind, name, sql in connection.exec_driver_sql(query)
        }
    queries = [
        "SELECT 'index', indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
        # The constraints but NOT NULL, which the columns hold.
        "SELECT 'constraint', conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE connamespace = 'public'::regnamespace AND contype <> 'n'",
        "SELECT 'column', table_name || '.' || column_name, "
        "concat_ws(' ', data_type, numeric_precision, numeric_scale, character_maximum_length, "
        "is_nullable, column_default) FROM information_schema.columns "
        "WHERE table_schema = 'public'",
    ]
    return {
        tuple(row)
        for query in queries
        for row in connection.exec_driver_sql(query)
        if "alembic_version" not in row[1]
    }


def _table_clauses(sql: str) -> tuple[str, frozenset[str]]:
    """CREATE TABLE as its head and its clauses (split at top-level commas), order ignored;
    the table's name without quotes."""
    head, body = " ".join(sql.split()).split("(", 1)
    head = head.replace('"', "")
    clauses, depth, current = [], 0, ""
    for char in body.rsplit(")", 1)[0]:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if char == "," and depth == 0:
            clauses.append(current.strip())
            current = ""
        else:
            current += char
    return head.strip(), frozenset([*clauses, current.strip()])


async def _index_definition(connection: AsyncConnection, database: Database) -> str:
    """How the database defines `ix_documents_trashed_at`, as it words it."""
    statement = (
        "SELECT sql FROM sqlite_master WHERE name = 'ix_documents_trashed_at'"
        if database.is_sqlite
        else "SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_documents_trashed_at'"
    )
    return str((await connection.execute(sa.text(statement))).scalar_one())


async def _plan(connection: AsyncConnection, statement: str) -> str:
    """SQLite's plan of a statement, its steps in one line."""
    rows = (await connection.execute(sa.text("EXPLAIN QUERY PLAN " + statement))).all()
    return " | ".join(str(row[3]) for row in rows)
