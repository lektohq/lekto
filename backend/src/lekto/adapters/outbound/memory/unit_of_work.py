"""In-memory unit of work: changes are buffered and applied to the database on commit.

Behaves like a database transaction with read-committed isolation and optimistic locking:
reads see committed data plus the unit's own changes; commit checks that every row written
still has the version it had when the unit first touched it, that uniqueness holds, and that
every reference points to a row. What goes with a removed row goes at once
(`references.REFERENCES`, as the SQL schema's foreign keys). Why it is built so:
`.knowledge/architecture/lekto-reasons-memory.md`.
"""

import asyncio
from collections.abc import Hashable, Iterable
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self, cast
from uuid import UUID

from lekto.adapters.outbound.memory.classifier_models import MemoryClassifierModelRepository
from lekto.adapters.outbound.memory.database import (
    API_TOKENS,
    BULK_OPERATIONS,
    CLASSIFIER_MODELS,
    CONTACTS,
    CREDENTIALS,
    DOCUMENT_TYPES,
    DOCUMENTS,
    EXTERNAL_IDENTITIES,
    FIELDS,
    FOLDER_ORIGINS,
    FOLDER_RECORDS,
    FOLDER_RULES,
    FOLDER_SIGHTINGS,
    INTAKE_FOLDERS,
    KNOWN_DEVICES,
    LENSES,
    LOGIN_FAILURES,
    MAIL_ORIGINS,
    MAIL_RECORDS,
    MAIL_RULES,
    MAILBOXES,
    PROFILES,
    PROPOSALS,
    PUSH_DEVICES,
    PUSH_PREFERENCES,
    ROLES,
    RULE_APPLICATIONS,
    RULES,
    SESSIONS,
    SPACES,
    TAGS,
    TASKS,
    USERS,
    WEBHOOKS,
    MemoryDatabase,
    Table,
)
from lekto.adapters.outbound.memory.date_events import MemoryDateEventMarkRepository
from lekto.adapters.outbound.memory.documents import MemoryDocumentRepository, MemoryProcessingLog
from lekto.adapters.outbound.memory.facts import MemoryDocumentFactRepository
from lekto.adapters.outbound.memory.identity import (
    MemoryApiTokenRepository,
    MemoryCredentialRepository,
    MemoryExternalIdentityRepository,
    MemoryKnownDeviceRepository,
    MemoryLoginFailureRepository,
    MemorySessionRepository,
)
from lekto.adapters.outbound.memory.inbox import MemoryInboxRepository
from lekto.adapters.outbound.memory.instance import MemoryInstanceRepository
from lekto.adapters.outbound.memory.intake_folders import (
    MemoryFolderOriginRepository,
    MemoryFolderRecordRepository,
    MemoryFolderRuleRepository,
    MemoryFolderSightingRepository,
    MemoryIntakeFolderRepository,
)
from lekto.adapters.outbound.memory.job_queue import MemoryJobQueue
from lekto.adapters.outbound.memory.lenses import MemoryLensRepository
from lekto.adapters.outbound.memory.mail_records import (
    MemoryMailOriginRepository,
    MemoryMailRecordRepository,
)
from lekto.adapters.outbound.memory.mail_rules import MemoryMailRuleRepository
from lekto.adapters.outbound.memory.mailboxes import MemoryMailboxRepository
from lekto.adapters.outbound.memory.master_data import (
    MemoryContactRepository,
    MemoryDocumentTypeRepository,
    MemoryFieldDefinitionRepository,
    MemoryTagRepository,
)
from lekto.adapters.outbound.memory.processing_facts import MemoryProcessingFacts
from lekto.adapters.outbound.memory.proposals import MemoryProposalRepository
from lekto.adapters.outbound.memory.push import (
    MemoryPushDeviceRepository,
    MemoryPushPreferencesRepository,
)
from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete, Reference
from lekto.adapters.outbound.memory.relations import MemoryDocumentRelationRepository
from lekto.adapters.outbound.memory.rows import _REMOVED, _copy
from lekto.adapters.outbound.memory.rules import (
    MemoryBulkOperationRepository,
    MemoryRuleApplicationRepository,
    MemoryRuleRepository,
)
from lekto.adapters.outbound.memory.spaces import MemorySpaceRepository
from lekto.adapters.outbound.memory.tasks import MemoryTaskRepository
from lekto.adapters.outbound.memory.users import (
    MemoryProfileRepository,
    MemoryRoleRepository,
    MemoryUserRepository,
)
from lekto.adapters.outbound.memory.versions import MemoryDocumentVersionRepository
from lekto.adapters.outbound.memory.webhooks import MemoryWebhookRepository
from lekto.core.domain.entity import Identified
from lekto.core.domain.errors import ConcurrencyError, ConflictError
from lekto.core.domain.events import DomainEvent
from lekto.core.domain.ids import (
    JobId,
)
from lekto.core.domain.jobs import Job
from lekto.core.domain.pipeline import NodeRun
from lekto.core.ports.event_bus import Outbox
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.ports.wakeup import Channel


class MemoryUnitOfWork(UnitOfWork):
    def __init__(self, database: MemoryDatabase) -> None:
        self._db = database
        self._closed = False
        self._failed = False  # a write broke a constraint: only rollback remains
        self._writes: dict[str, dict[UUID, Identified[UUID] | None]] = {}
        self._tables: dict[str, Table[Any]] = {}  # the tables written to, of any kind
        self._base_versions: dict[tuple[str, UUID], int | None] = {}
        # The timestamps only `_touch` moved forward, by row: laid on the row at the commit.
        self._touched: dict[tuple[str, UUID], dict[str, datetime]] = {}
        # The references only `_cascade` emptied, by row: emptied in the row at the commit.
        self._emptied: dict[tuple[str, UUID], list[tuple[Reference, set[UUID]]]] = {}
        self._log: list[NodeRun] = []
        self._events: list[DomainEvent] = []
        self._jobs: dict[JobId, Job] = {}
        self._job_base: dict[JobId, Job | None] = {}
        self._purged_jobs: set[JobId] = set()
        self._signals: set[tuple[Channel, str | None]] = set()  # sent after the commit
        self._held: asyncio.Lock | None = None

        self.users = MemoryUserRepository(self, USERS)
        self.roles = MemoryRoleRepository(self, ROLES)
        self.proposals = MemoryProposalRepository(self, PROPOSALS)
        self.profiles = MemoryProfileRepository(self, PROFILES)
        self.spaces = MemorySpaceRepository(self, SPACES)
        self.contacts = MemoryContactRepository(self, CONTACTS)
        self.document_types = MemoryDocumentTypeRepository(self, DOCUMENT_TYPES)
        self.tags = MemoryTagRepository(self, TAGS)
        self.fields = MemoryFieldDefinitionRepository(self, FIELDS)
        self.documents = MemoryDocumentRepository(self, DOCUMENTS)
        self.processing_log = MemoryProcessingLog(self)
        self.processing_facts = MemoryProcessingFacts(self)
        self.document_facts = MemoryDocumentFactRepository(self)
        self.document_relations = MemoryDocumentRelationRepository(self)
        self.document_versions = MemoryDocumentVersionRepository(self)
        self.inbox = MemoryInboxRepository(self)
        self.rules = MemoryRuleRepository(self, RULES)
        self.rule_applications = MemoryRuleApplicationRepository(self, RULE_APPLICATIONS)
        self.date_event_marks = MemoryDateEventMarkRepository(self)
        self.bulk_operations = MemoryBulkOperationRepository(self, BULK_OPERATIONS)
        self.classifier_models = MemoryClassifierModelRepository(self, CLASSIFIER_MODELS)
        self.webhooks = MemoryWebhookRepository(self, WEBHOOKS)
        self.tasks = MemoryTaskRepository(self, TASKS)
        self.lenses = MemoryLensRepository(self, LENSES)
        self.mailboxes = MemoryMailboxRepository(self, MAILBOXES)
        self.mail_records = MemoryMailRecordRepository(self, MAIL_RECORDS)
        self.mail_origins = MemoryMailOriginRepository(self, MAIL_ORIGINS)
        self.mail_rules = MemoryMailRuleRepository(self, MAIL_RULES)
        self.intake_folders = MemoryIntakeFolderRepository(self, INTAKE_FOLDERS)
        self.folder_rules = MemoryFolderRuleRepository(self, FOLDER_RULES)
        self.folder_records = MemoryFolderRecordRepository(self, FOLDER_RECORDS)
        self.folder_sightings = MemoryFolderSightingRepository(self, FOLDER_SIGHTINGS)
        self.folder_origins = MemoryFolderOriginRepository(self, FOLDER_ORIGINS)
        self.outbox = MemoryOutbox(self)
        self.jobs = MemoryJobQueue(self)
        self.credentials = MemoryCredentialRepository(self, CREDENTIALS)
        self.sessions = MemorySessionRepository(self, SESSIONS)
        self.api_tokens = MemoryApiTokenRepository(self, API_TOKENS)
        self.known_devices = MemoryKnownDeviceRepository(self, KNOWN_DEVICES)
        self.push_devices = MemoryPushDeviceRepository(self, PUSH_DEVICES)
        self.push_preferences = MemoryPushPreferencesRepository(self, PUSH_PREFERENCES)
        self.instance = MemoryInstanceRepository(self)
        self.external_identities = MemoryExternalIdentityRepository(self, EXTERNAL_IDENTITIES)
        self.login_failures = MemoryLoginFailureRepository(self, LOGIN_FAILURES)

    # --- transaction ----------------------------------------------------------------------------

    @property
    def failed(self) -> bool:
        return self._failed

    async def __aenter__(self) -> Self:
        self._check_open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if not self._closed:
            await self.rollback()

    async def lock(self, name: str) -> None:
        self._check_open()
        if self._held is not None:
            raise RuntimeError("a unit of work locks at most one name")
        lock = self._db.locks.setdefault(name, asyncio.Lock())
        await lock.acquire()
        self._held = lock

    def _release(self) -> None:
        if self._held is not None:
            self._held.release()
            self._held = None

    async def commit(self) -> None:
        """Closes the unit, also if the commit fails, as the SQL transaction does."""
        self._check_open()
        try:
            self._commit()
        finally:
            self._closed = True
            self._release()

    def _commit(self) -> None:
        self._settle()
        self._check_versions()
        self._cascade(self._removed(), committing=True)
        self._check_uniqueness()
        self._check_jobs()
        self._check_references()
        for table_name, writes in self._writes.items():
            rows = self._db.tables.setdefault(table_name, {})
            keeps_first = self._tables[table_name].keeps_first
            for id, row in writes.items():
                if row is _REMOVED:
                    rows.pop(id, None)
                elif keeps_first:
                    rows.setdefault(id, row)
                else:
                    rows[id] = row
        self._db.processing_log.extend(self._log)
        removed = {
            id for id, row in self._writes.get(DOCUMENTS.name, {}).items() if row is _REMOVED
        }
        self._db.processing_log[:] = [
            entry for entry in self._db.processing_log if entry.document_id not in removed
        ]
        self._db.outbox.extend(self._events)
        recorded_at = datetime.now(UTC)
        self._db.recorded_at.update((event.id, recorded_at) for event in self._events)
        self._db.jobs.update(self._jobs)
        for id in self._purged_jobs:
            self._db.jobs.pop(id, None)
        self._closed = True
        for channel, kind in sorted(self._signals, key=lambda signal: (signal[0], signal[1] or "")):
            for listener in self._db.listeners:
                listener(channel, kind)

    async def rollback(self) -> None:
        if self._closed:
            raise RuntimeError("the unit of work is closed")
        self._closed = True
        self._release()

    def _check_open(self) -> None:
        """RuntimeError if the unit is closed, or a write of it failed (`_violated`)."""
        if self._closed:
            raise RuntimeError("the unit of work is closed")
        if self._failed:
            raise RuntimeError("a write of this unit of work failed; it can only roll back")

    def _violated(self, message: str) -> ConflictError:
        """The error of a write that breaks a constraint of the SQL schema (a key, a foreign
        key, a unique index); the unit fails with it, as the database's transaction does: only
        rollback remains."""
        self._failed = True
        return ConflictError(message)

    def _check_versions(self) -> None:
        for (table_name, id), base in self._base_versions.items():
            committed = self._db.tables.get(table_name, {}).get(id)
            if getattr(committed, "version", None) != base:
                raise ConcurrencyError(f"{table_name} {id} was changed concurrently")

    def _check_uniqueness(self) -> None:
        for table_name in self._writes:
            self._unique_or_fail(self._tables[table_name], self._rows(self._tables[table_name]))

    def _check_jobs(self) -> None:
        """ConcurrencyError if a job this unit changed was changed meanwhile. A job this unit
        added whose key another unit's job took meanwhile (an active one's `dedup_key`, a queued
        one's `coalesce_key`) is dropped, the rest commits: SQL's insert with ON CONFLICT DO
        NOTHING waits for the other unit and adds nothing. A job changed here whose key
        another took is a ConflictError, as the unique index refuses the update."""
        for id, base in self._job_base.items():
            if self._db.jobs.get(id) != base:
                raise ConcurrencyError(f"job {id} was changed concurrently")
        for job in list(self._jobs.values()):
            if not any(self._takes(other, job) for other in self._db.jobs.values()):
                continue
            if self._job_base.get(job.id) is not None:  # changed here, not added
                raise ConflictError(f"another job holds the key of job {job.id}")
            del self._jobs[job.id]

    def _takes(self, other: Job, job: Job) -> bool:
        """Whether another unit's job `other` holds the key of the added `job`."""
        if other.id in self._jobs or other.id in self._purged_jobs:
            return False
        deduplicated = job.dedup_key is not None and job.status.is_active
        if deduplicated and other.dedup_key == job.dedup_key and other.status.is_active:
            return True
        return job.coalesce_key is not None and other.coalesce_key == job.coalesce_key

    # --- rows -----------------------------------------------------------------------------------
    # A table holds rows of its own kind only: those of `Table[E]` are `E`.

    def _rows[E: Identified[UUID]](self, table: Table[E]) -> list[E]:
        """Committed rows with this unit's changes applied (not copied)."""
        committed = self._db.tables.get(table.name, {})
        writes = self._writes.get(table.name, {})
        rows = [writes.get(id, row) for id, row in committed.items()]
        rows += [row for id, row in writes.items() if id not in committed]
        return cast(list[E], [row for row in rows if row is not _REMOVED])

    def _row[E: Identified[UUID]](self, table: Table[E], id: UUID) -> E | None:
        writes = self._writes.get(table.name, {})
        row = writes[id] if id in writes else self._db.tables.get(table.name, {}).get(id)
        return cast(E | None, row)

    def _touch[E: Identified[UUID]](
        self, table: Table[E], id: UUID, field: str, value: datetime, row: E
    ) -> None:
        """Move `field` of the row `id` forward to `value` (`row`: the row with it, which this
        unit reads from now on). No change: no base version; on a row this unit did not write
        otherwise, the commit lays the timestamp on the row as it then is, and on none if
        another unit removed it meanwhile, as SQL's update of no row."""
        self._check_open()
        key = (table.name, id)
        if key not in self._base_versions:
            self._touched.setdefault(key, {})[field] = value
        self._tables[table.name] = table
        self._writes.setdefault(table.name, {})[id] = row

    def _settle(self) -> None:
        """The rows only touched or with a reference only emptied as the commit writes them: the
        committed row with the touched timestamps moved forward (`_touch`) and without those
        references (`_cascade`), or none if it is gone."""
        for name, id in self._touched.keys() | self._emptied.keys():
            committed = self._db.tables.get(name, {}).get(id)
            if committed is None:
                del self._writes[name][id]
                continue
            changed = _copy(committed)
            for name_of, value in self._touched.get((name, id), {}).items():
                current = getattr(changed, name_of)
                if current is None or current < value:
                    setattr(changed, name_of, value)
            for reference, ids in self._emptied.get((name, id), []):
                if reference.empty is not None and not ids.isdisjoint(reference.ids(changed)):
                    changed = reference.empty(changed, ids)
            self._writes[name][id] = changed

    def _write[E: Identified[UUID]](self, table: Table[E], id: UUID, row: E | None) -> None:
        self._check_open()
        key = (table.name, id)
        self._touched.pop(key, None)  # written as a whole: the version counts
        if key not in self._base_versions:
            # Of a row with an emptied reference the version read, not one committed since.
            rows = self._writes if self._emptied.pop(key, None) else self._db.tables
            # Rows that only insert (`Identified`) have no version: None, as absent ones.
            self._base_versions[key] = getattr(rows.get(table.name, {}).get(id), "version", None)
        self._tables[table.name] = table
        self._writes.setdefault(table.name, {})[id] = row
        if row is _REMOVED:
            self._cascade({table.name: {id}})

    def _check_unreferenced[E: Identified[UUID]](self, table: Table[E], id: UUID) -> None:
        """ConflictError if a row refers to the row `id` of `table`: the SQL schema's foreign
        keys without a cascade refuse its removal so (`OnDelete.RESTRICT`)."""
        for reference in REFERENCES:
            if reference.target.name != table.name or reference.on_delete is not OnDelete.RESTRICT:
                continue
            if any(id in reference.ids(row) for row in self._rows(reference.table)):
                raise self._violated(f"a {reference.table.name} still refers to {table.name} {id}")

    def _removed(self) -> dict[str, set[UUID]]:
        """The ids of the rows this unit removed, by table."""
        removed: dict[str, set[UUID]] = {}
        for name, writes in self._writes.items():
            ids = {id for id, row in writes.items() if row is _REMOVED}
            if ids:
                removed[name] = ids
        return removed

    def _cascade(self, gone: dict[str, set[UUID]], *, committing: bool = False) -> None:
        """Remove the rows that refer to a row of `gone` (removed ids, by table) where the
        foreign key cascades (`OnDelete.CASCADE`), and empty the reference where it is set to
        null (`OnDelete.SET_NULL`), as the database does on the removal: at once, so that this
        unit does not read them any more, and again when `committing`, for those other units
        committed meanwhile; a row this unit wrote after the removal stays then, for
        `_check_references` to refuse. Without a base version: a cascade conflicts with no
        change."""
        while gone:
            if DOCUMENTS.name in gone and not committing:
                documents = gone[DOCUMENTS.name]
                self._log[:] = [run for run in self._log if run.document_id not in documents]
            more: dict[str, set[UUID]] = {}
            for reference in REFERENCES:
                ids = gone.get(reference.target.name)
                if not ids or reference.on_delete is OnDelete.RESTRICT:
                    continue
                name = reference.table.name
                for row in self._rows(reference.table):
                    key = (name, row.id)
                    if ids.isdisjoint(reference.ids(row)):
                        continue
                    if committing and key in self._base_versions:
                        continue
                    self._tables[name] = reference.table
                    if reference.empty is not None:
                        self._writes.setdefault(name, {})[row.id] = reference.empty(row, ids)
                        if key not in self._base_versions:
                            self._emptied.setdefault(key, []).append((reference, ids))
                        continue
                    self._touched.pop(key, None)
                    self._emptied.pop(key, None)
                    self._writes.setdefault(name, {})[row.id] = _REMOVED
                    more.setdefault(name, set()).add(row.id)
            gone = more

    def _check_references(self) -> None:
        """ConflictError if a row this unit wrote refers to a row that does not exist (any
        more), or a row refers to one this unit removed, or a processing log entry to no
        document: the SQL schema's foreign keys refuse such a commit."""
        removed = self._removed()
        existing: dict[str, set[UUID]] = {}

        def exists(reference: Reference, id: UUID) -> bool:
            name = reference.target.name
            if name not in existing:
                existing[name] = {row.id for row in self._rows(reference.target)}
            return id in existing[name]

        for reference in REFERENCES:
            if reference.target.name in removed:
                rows: Iterable[Identified[UUID]] = self._rows(reference.table)
            else:
                written = self._writes.get(reference.table.name, {}).values()
                rows = [row for row in written if row is not _REMOVED]
            for row in rows:
                for id in reference.ids(row):
                    if id is not None and not exists(reference, id):
                        raise ConflictError(
                            f"{reference.table.name} {row.id} refers to "
                            f"{reference.target.name} {id}, which does not exist"
                        )
        documents = {row.id for row in self._rows(DOCUMENTS)}
        for run in self._log:
            if run.document_id not in documents:
                raise ConflictError(f"a processing log entry refers to document {run.document_id}")

    def _unique_or_fail[E: Identified[UUID]](self, table: Table[E], rows: Iterable[E]) -> None:
        seen: set[Hashable] = set()
        for row in rows:
            for key in table.unique_keys(row):
                if key in seen:
                    raise self._violated(f"{table.name} already exists: {key}")
                seen.add(key)


class MemoryOutbox(Outbox):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def add(self, events: Iterable[DomainEvent]) -> None:
        self._uow._check_open()
        events = list(events)
        self._uow._events.extend(events)
        if events:
            self._uow._signals.add((Channel.EVENTS, None))


class MemoryUnitOfWorkFactory:
    """Creates units of work on one shared in-memory database."""

    def __init__(self, database: MemoryDatabase) -> None:
        self._database = database

    def __call__(self) -> MemoryUnitOfWork:
        return MemoryUnitOfWork(self._database)
