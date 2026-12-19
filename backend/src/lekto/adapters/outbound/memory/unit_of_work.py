"""In-memory unit of work: changes are buffered and applied to the database on commit.

Behaves like a database transaction with read-committed isolation and optimistic locking:
reads see committed data plus the unit's own changes; commit checks that every row written
still has the version it had when the unit first touched it, that uniqueness holds, and that
every reference points to a row, after removing what goes with a removed one
(`references.REFERENCES`, as the SQL schema's foreign keys). Why it is built so:
`.knowledge/architecture/lekto-reasons-memory.md`.
"""

import asyncio
import copy
import dataclasses
from collections import Counter
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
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
    DOCUMENT_FACTS,
    DOCUMENT_RELATIONS,
    DOCUMENT_TYPES,
    DOCUMENT_VERSIONS,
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
    FactsRow,
    MemoryDatabase,
    RelationRow,
    SeenMark,
    Table,
    VersionRow,
    relation_row_id,
    version_row_id,
)
from lekto.adapters.outbound.memory.date_events import MemoryDateEventMarkRepository
from lekto.adapters.outbound.memory.identity import (
    MemoryApiTokenRepository,
    MemoryCredentialRepository,
    MemoryExternalIdentityRepository,
    MemoryKnownDeviceRepository,
    MemoryLoginFailureRepository,
    MemorySessionRepository,
)
from lekto.adapters.outbound.memory.inbox import MemoryInboxRepository, SeenKey
from lekto.adapters.outbound.memory.instance import MemoryInstanceRepository
from lekto.adapters.outbound.memory.intake_folders import (
    MemoryFolderOriginRepository,
    MemoryFolderRecordRepository,
    MemoryFolderRuleRepository,
    MemoryFolderSightingRepository,
    MemoryIntakeFolderRepository,
)
from lekto.adapters.outbound.memory.lenses import MemoryLensRepository
from lekto.adapters.outbound.memory.mail_records import (
    MemoryMailOriginRepository,
    MemoryMailRecordRepository,
)
from lekto.adapters.outbound.memory.mail_rules import MemoryMailRuleRepository
from lekto.adapters.outbound.memory.mailboxes import MemoryMailboxRepository
from lekto.adapters.outbound.memory.ordering import Rank, rank
from lekto.adapters.outbound.memory.processing_facts import MemoryProcessingFacts, VerdictKey
from lekto.adapters.outbound.memory.push import (
    MemoryPushDeviceRepository,
    MemoryPushPreferencesRepository,
)
from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete, Reference
from lekto.adapters.outbound.memory.rows import _REMOVED, MemoryRepository, _copy
from lekto.adapters.outbound.memory.rules import (
    MemoryBulkOperationRepository,
    MemoryRuleApplicationRepository,
    MemoryRuleRepository,
)
from lekto.adapters.outbound.memory.tasks import MemoryTaskRepository
from lekto.adapters.outbound.memory.webhooks import MemoryWebhookRepository
from lekto.core.domain.aggregates import FieldSum, add_up, summand
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactState,
    check_decided,
    check_found,
    fact_tokens,
    merged,
    reading_order,
    withdrawn,
)
from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.entity import Identified
from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.events import DomainEvent
from lekto.core.domain.fields import FieldDefinition, FieldValue
from lekto.core.domain.first_runs import FieldVerdict, FirstRun
from lekto.core.domain.folder_intake import FolderOrigin
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    JobId,
    ProposalId,
    RoleId,
    SpaceId,
    TagId,
    UserId,
    ends_with,
    new_id,
)
from lekto.core.domain.inbox import Confirmation
from lekto.core.domain.jobs import FinishedJob, Job, JobCount, JobOverview, JobState, JobStatus
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.mail_intake import MailOrigin
from lekto.core.domain.master_data import Contact, DocumentType, MasterData, Tag, TagScope
from lekto.core.domain.open_identifiers import Sighting
from lekto.core.domain.periods import Period
from lekto.core.domain.permissions import Reach
from lekto.core.domain.pipeline import NodeRun
from lekto.core.domain.profiles import Profile
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus, proposal_key
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.relations import Relation, RelationState, ordered
from lekto.core.domain.retention_periods import RetentionBasis
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rule_conditions import Facts, FolderOf, MailOf
from lekto.core.domain.spaces import Space
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import User
from lekto.core.domain.validation import name_key, require_utc
from lekto.core.domain.verdict import KnownLabels, known_space
from lekto.core.domain.versions import DocumentVersion
from lekto.core.ports.event_bus import Outbox
from lekto.core.ports.job_queue import JobQueue
from lekto.core.ports.repository import (
    NEWEST_FIRST,
    ContactRepository,
    CountBy,
    DateColumn,
    DateSource,
    DocumentFactRepository,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
    DocumentRelationRepository,
    DocumentRepository,
    DocumentTypeRepository,
    DocumentVersionRepository,
    FacetBy,
    FieldDefinitionRepository,
    FilterView,
    InboxCriterion,
    ProcessingLog,
    ProfileRepository,
    ProposalRepository,
    RoleRepository,
    SpaceRepository,
    TagRepository,
    TrashPosition,
    UserRepository,
    Within,
)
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
        self._log: list[NodeRun] = []
        self._events: list[DomainEvent] = []
        self._jobs: dict[JobId, Job] = {}
        self._job_base: dict[JobId, Job | None] = {}
        self._purged_jobs: set[JobId] = set()
        self._signals: set[tuple[Channel, str | None]] = set()  # sent after the commit
        self._held: asyncio.Lock | None = None
        # The inbox's marks this unit wrote; None removes one.
        self._seen: dict[SeenKey, SeenMark | None] = {}
        self._confirmations: dict[DocumentId, Confirmation | None] = {}
        # The processing facts this unit wrote.
        self._first_runs: dict[DocumentId, FirstRun] = {}
        self._verdicts: dict[VerdictKey, FieldVerdict] = {}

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
        self._settle_touches()
        self._check_versions()
        self._check_uniqueness()
        self._check_jobs()
        self._cascade()
        self._check_references()
        for table_name, writes in self._writes.items():
            rows = self._db.tables.setdefault(table_name, {})
            for id, row in writes.items():
                if row is _REMOVED:
                    rows.pop(id, None)
                else:
                    rows[id] = row
        self._db.processing_log.extend(self._log)
        removed = {
            id for id, row in self._writes.get(DOCUMENTS.name, {}).items() if row is _REMOVED
        }
        self._db.processing_log[:] = [
            entry for entry in self._db.processing_log if entry.document_id not in removed
        ]
        self._commit_inbox(removed)
        self._commit_facts(removed)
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

    def _commit_inbox(self, removed: set[UUID]) -> None:
        """Apply the inbox's marks; those of removed documents go with them."""
        for key, mark in self._seen.items():
            if mark is None:
                self._db.seen.pop(key, None)
            else:
                self._db.seen[key] = mark
        for document, confirmation in self._confirmations.items():
            if confirmation is None:
                self._db.confirmations.pop(document, None)
            else:
                self._db.confirmations[document] = confirmation
        for key in [key for key in self._db.seen if key[1] in removed]:
            del self._db.seen[key]
        for id in removed:
            self._db.confirmations.pop(DocumentId(id), None)

    def _commit_facts(self, removed: set[UUID]) -> None:
        """Add the processing facts, first write winning; those of removed documents go with
        them."""
        for document, run in self._first_runs.items():
            self._db.first_runs.setdefault(document, run)
        for key, verdict in self._verdicts.items():
            self._db.verdicts.setdefault(key, verdict)
        for id in removed:
            self._db.first_runs.pop(DocumentId(id), None)
        for key in [key for key in self._db.verdicts if key[0] in removed]:
            del self._db.verdicts[key]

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

    def _settle_touches(self) -> None:
        """The rows only touched as the commit writes them: the committed row with the touched
        timestamps moved forward, or none if it is gone (`_touch`)."""
        for (name, id), fields in self._touched.items():
            committed = self._db.tables.get(name, {}).get(id)
            if committed is None:
                del self._writes[name][id]
                continue
            changed = _copy(committed)
            for name_of, value in fields.items():
                current = getattr(changed, name_of)
                if current is None or current < value:
                    setattr(changed, name_of, value)
            self._writes[name][id] = changed

    def _write[E: Identified[UUID]](self, table: Table[E], id: UUID, row: E | None) -> None:
        self._check_open()
        key = (table.name, id)
        self._touched.pop(key, None)  # written as a whole: the version counts
        if key not in self._base_versions:
            committed = self._db.tables.get(table.name, {}).get(id)
            # Rows that only insert (`Identified`) have no version: None, as absent ones.
            self._base_versions[key] = getattr(committed, "version", None)
        self._tables[table.name] = table
        self._writes.setdefault(table.name, {})[id] = row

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

    def _cascade(self) -> None:
        """Remove the rows that refer to a row this unit removed where the foreign key cascades
        (`OnDelete.CASCADE`), also those other units committed meanwhile, as the database does
        on the removal. Without a base version: a cascade conflicts with no change."""
        gone = self._removed()
        while gone:
            more: dict[str, set[UUID]] = {}
            for reference in REFERENCES:
                ids = gone.get(reference.target.name)
                if not ids or reference.on_delete is not OnDelete.CASCADE:
                    continue
                for row in self._rows(reference.table):
                    if not ids.isdisjoint(reference.ids(row)):
                        self._tables[reference.table.name] = reference.table
                        self._writes.setdefault(reference.table.name, {})[row.id] = _REMOVED
                        more.setdefault(reference.table.name, set()).add(row.id)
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
        documents = {row.id for row in self._rows(DOCUMENTS)} | removed.get(DOCUMENTS.name, set())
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


class MemoryNamedRepository[K: UUID, E: MasterData](MemoryRepository[K, E]):
    async def find_by_name(self, name: str) -> E | None:
        key = name_key(name)
        return next((_copy(row) for row in self._all() if name_key(row.name) == key), None)


class MemoryContactRepository(MemoryNamedRepository[ContactId, Contact], ContactRepository):
    async def remove_identifiers_of(self, user: UserId) -> None:
        for contact in self._all():
            if any(item.user_id == user for item in contact.identifiers):
                updated = _copy(contact)
                updated.identifiers = [item for item in contact.identifiers if item.user_id != user]
                updated.version += 1
                self._uow._write(self._table, contact.id, updated)

    async def find_by_identifier(self, kind: IdentifierKind, value: str) -> Contact | None:
        key = (kind, value)
        return next(
            (_copy(row) for row in self._all() if any(item.key == key for item in row.identifiers)),
            None,
        )


class MemoryDocumentTypeRepository(
    MemoryNamedRepository[DocumentTypeId, DocumentType], DocumentTypeRepository
):
    pass


class MemoryFieldDefinitionRepository(
    MemoryNamedRepository[FieldId, FieldDefinition], FieldDefinitionRepository
):
    pass


class MemoryProfileRepository(MemoryRepository[UserId, Profile], ProfileRepository):
    pass


class MemoryTagRepository(MemoryNamedRepository[TagId, Tag], TagRepository):
    async def find_by_name(self, name: str, scope: TagScope = TagScope.DOCUMENT) -> Tag | None:
        key = name_key(name)
        return next(
            (_copy(row) for row in self._all() if row.scope is scope and name_key(row.name) == key),
            None,
        )


class MemoryUserRepository(MemoryRepository[UserId, User], UserRepository):
    """Reads with each user what their roles give (`User.granted`), as the SQL adapter does."""

    async def find(self, id: UserId) -> User | None:
        found = await super().find(id)
        return None if found is None else self._granted(found)

    async def list_all(self) -> list[User]:
        return [self._granted(user) for user in await super().list_all()]

    async def find_by_username(self, username: str) -> User | None:
        key = name_key(username)
        found = next((_copy(row) for row in self._all() if name_key(row.username) == key), None)
        return None if found is None else self._granted(found)

    def _granted(self, user: User) -> User:
        roles = (self._uow._row(ROLES, id) for id in user.roles)
        user.granted = frozenset(
            right for role in roles if role is not None for right in role.rights
        )
        return user


class MemoryRoleRepository(MemoryRepository[RoleId, CustomRole], RoleRepository):
    async def find_by_name(self, name: str) -> CustomRole | None:
        key = name_key(name)
        return next((_copy(row) for row in self._all() if name_key(row.name) == key), None)

    async def remove(self, id: RoleId) -> None:
        """Takes the role from its users without a new version of them, as the SQL schema's
        cascade does."""
        await self.get(id)
        for user in self._uow._rows(USERS):
            if id in user.roles:
                changed = _copy(user)
                changed.roles = user.roles - {id}
                self._uow._write(USERS, user.id, changed)
        self._uow._write(self._table, id, None)


class MemoryProposalRepository(MemoryRepository[ProposalId, Proposal], ProposalRepository):
    async def find_by_name(self, kind: ProposalKind, name: str) -> Proposal | None:
        key = proposal_key(name)
        return next(
            (_copy(row) for row in self._all() if row.kind is kind and row.key == key), None
        )

    async def list_for_document(self, document: DocumentId) -> list[Proposal]:
        return [_copy(row) for row in self._all() if row.at(document) is not None]

    async def list_by_status(self, status: ProposalStatus) -> list[Proposal]:
        return [_copy(row) for row in self._all() if row.status is status]


class MemorySpaceRepository(MemoryRepository[SpaceId, Space], SpaceRepository):
    async def get_personal(self, user: UserId) -> Space:
        for row in self._all():
            if row.personal_of == user:
                return _copy(row)
        raise NotFoundError("personal space of user", user)

    async def personal_ids(self) -> dict[UserId, SpaceId]:
        return {row.personal_of: row.id for row in self._all() if row.personal_of is not None}

    async def find_by_name(self, name: str) -> Space | None:
        key = name_key(name)
        return next(
            (
                _copy(row)
                for row in self._all()
                if row.personal_of is None and name_key(row.name) == key
            ),
            None,
        )

    async def list_accessible(self, user: UserId) -> list[Space]:
        return [_copy(row) for row in self._all() if user in row.members]

    async def remove(self, id: SpaceId) -> None:
        """With its rules, as the SQL schema's ON DELETE CASCADE."""
        await self.get(id)
        self._uow._check_unreferenced(self._table, id)
        await self._uow.rules.remove_for_space(id)
        self._uow._write(self._table, id, _REMOVED)


class MemoryDocumentRepository(MemoryRepository[DocumentId, Document], DocumentRepository):
    async def remove(self, id: DocumentId) -> None:
        """With its versions, as the SQL schema's ON DELETE CASCADE; one in the trash too."""
        if await self.find_with_trash(id) is None:
            raise NotFoundError("document", id)
        self._uow._check_unreferenced(self._table, id)
        self._uow._write(self._table, id, _REMOVED)
        for row in self._uow._rows(DOCUMENT_VERSIONS):
            if row.version.document_id == id:
                self._uow._write(DOCUMENT_VERSIONS, row.id, _REMOVED)
        # Out of its proposals without a new version of them, as the schema's cascade does.
        for proposal in self._uow._rows(PROPOSALS):
            if proposal.at(id) is not None:
                kept = _copy(proposal)
                kept.documents = tuple(item for item in kept.documents if item.document_id != id)
                self._uow._write(PROPOSALS, proposal.id, kept)

    def _all(self) -> list[Document]:
        """The documents in use: what every lookup sees unless it asks for the trash."""
        return [row for row in super()._all() if row.trash is None]

    def _trash(self) -> list[Document]:
        return [row for row in super()._all() if row.trash is not None]

    async def find(self, id: DocumentId) -> Document | None:
        found = await super().find(id)
        return found if found is not None and found.trash is None else None

    async def find_with_trash(self, id: DocumentId) -> Document | None:
        return await super().find(id)

    async def find_in_trash(self, id: DocumentId) -> Document | None:
        found = await super().find(id)
        return found if found is not None and found.trash is not None else None

    async def list_all(self) -> list[Document]:
        return [_copy(row) for row in self._all()]

    async def find_many(
        self, ids: Collection[DocumentId], *, with_trash: bool = False
    ) -> dict[DocumentId, Document]:
        wanted = set(ids)
        rows = super()._all() if with_trash else self._all()
        return {row.id: _copy(row) for row in rows if row.id in wanted}

    async def field_values(self, field: FieldId) -> dict[DocumentId, FieldValue]:
        return {
            row.id: value for row in super()._all() if (value := row.fields.get(field)) is not None
        }

    async def find_by_sha256(self, sha256: Sha256) -> Document | None:
        return next((_copy(row) for row in self._all() if row.sha256 == sha256), None)

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> Document | None:
        found = sorted(
            (row for row in self._trash() if row.sha256 == sha256), key=lambda row: row.id
        )
        return _copy(found[0]) if found else None

    async def query_trash(
        self,
        user: UserId | None,
        *,
        space: SpaceId | None = None,
        ids: frozenset[str] | None = None,
        after: TrashPosition | None = None,
        offset: int = 0,
        limit: int,
    ) -> list[Document]:
        rows = [
            row
            for row in await self._trash_of(user)
            if space in (None, row.space_id) and (ids is None or ends_with(row.id, ids))
        ]
        ordered = sorted(rows, key=lambda row: (_trashed_at(row), row.id), reverse=True)
        if after is not None:
            ordered = [row for row in ordered if (_trashed_at(row), row.id) < (after.at, after.id)]
        return ordered[offset : offset + limit]

    async def count_trash(self, user: UserId | None, *, space: SpaceId | None = None) -> int:
        rows = await self._trash_of(user)
        return sum(space is None or row.space_id == space for row in rows)

    async def dated(
        self,
        source: DateSource,
        first: date,
        last: date,
        *,
        spaces: Collection[SpaceId] | None,
    ) -> list[tuple[DocumentId, date]]:
        found: list[tuple[DocumentId, date]] = []
        for row in self._all():
            if spaces is not None and row.space_id not in spaces:
                continue
            value = (
                _own_date(row, source.column)
                if source.field_id is None
                else row.fields.get(source.field_id)
            )
            if isinstance(value, Period):
                value = value.end if source.end else value.start
            if isinstance(value, date) and first <= value <= last:
                found.append((row.id, value))
        return sorted(found)

    async def retained_by(self, source: UUID) -> list[DocumentId]:
        return sorted(
            row.id
            for row in self._all()
            if row.retention is not None and row.retention.source_id == source
        )

    async def added(
        self, start: datetime, end: datetime, *, spaces: Collection[SpaceId] | None
    ) -> list[tuple[DocumentId, datetime]]:
        return sorted(
            (row.id, row.created_at)
            for row in self._all()
            if (spaces is None or row.space_id in spaces) and start <= row.created_at < end
        )

    async def trash_due(self, before: datetime, *, limit: int) -> list[Document]:
        due = [row for row in self._trash() if _trashed_at(row) <= before]
        return [_copy(row) for row in sorted(due, key=lambda row: (_trashed_at(row), row.id))][
            :limit
        ]

    async def merged_in_trash(self) -> dict[DocumentId, DocumentId]:
        return {
            row.id: into
            for row in self._trash()
            if row.trash is not None and row.trash.reason is TrashReason.MERGED
            for into in row.trash.into()
        }

    async def _trash_of(self, user: UserId | None) -> list[Document]:
        if user is None:
            return [_copy(row) for row in self._trash()]
        reach = Reach.of(user, await self._uow.spaces.list_accessible(user))
        return [_copy(row) for row in self._trash() if reach.allows(row)]

    async def _visible_to(self, user: UserId) -> list[Document]:
        """The documents within the user's reach, as `query_visible` reads them."""
        reach = Reach.of(user, await self._uow.spaces.list_accessible(user))
        return [_copy(row) for row in self._all() if reach.allows(row)]

    async def field_in_use(
        self,
        field: FieldId,
        *,
        values: Collection[str] | None = None,
        outside_types: Collection[DocumentTypeId] | None = None,
    ) -> bool:
        return any(
            field in row.fields
            and (values is None or row.fields[field] in set(values))
            and (outside_types is None or row.document_type_id not in set(outside_types))
            for row in super()._all()
        )

    async def query_visible(
        self,
        user: UserId,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        visible = await self._visible_to(user)
        return _query(
            visible,
            filter,
            await self._groups(filter, user),
            order=order,
            after=after,
            limit=limit,
            offset=offset,
        )

    async def query(
        self,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        every = [_copy(row) for row in self._all()]
        return _query(
            every,
            filter,
            await self._groups(filter, None),
            order=order,
            after=after,
            limit=limit,
            offset=offset,
        )

    async def ages(
        self, filter: DocumentFilter, *, limit: int
    ) -> list[tuple[DocumentId, date | None, datetime]]:
        found = await self._matching(filter, None)
        return [(item.id, item.document_date, item.created_at) for item in found[:limit]]

    async def retention_bases(
        self,
        filter: DocumentFilter,
        fields: Collection[FieldId],
        *,
        after: DocumentId | None = None,
        limit: int,
    ) -> list[RetentionBasis]:
        wanted = set(fields)
        found = sorted(await self._matching(filter, None), key=lambda item: item.id)
        return [
            RetentionBasis(
                id=item.id,
                document_type_id=item.document_type_id,
                tag_ids=frozenset(item.tag_ids),
                document_date=item.document_date,
                fields={id: value for id, value in item.fields.items() if id in wanted},
                created_at=item.created_at,
                done=item.done,
                by_hand=item.retention is not None and item.retention.manual,
            )
            for item in found
            if after is None or item.id > after
        ][:limit]

    async def _matching(self, filter: DocumentFilter, user: UserId | None) -> list[Document]:
        documents = (
            [_copy(row) for row in self._all()] if user is None else await self._visible_to(user)
        )
        groups = await self._groups(filter, user)
        return [document for document in documents if filter.matches(groups.view(document))]

    async def count(self, filter: DocumentFilter, user: UserId | None) -> int:
        return len(await self._matching(filter, user))

    async def matching_ids(
        self, filter: DocumentFilter, user: UserId | None, among: Collection[DocumentId]
    ) -> set[DocumentId]:
        wanted = set(among)
        return {item.id for item in await self._matching(filter, user) if item.id in wanted}

    async def count_grouped(
        self, filter: DocumentFilter, user: UserId | None, by: FacetBy
    ) -> dict[UUID | date | None, int]:
        attribute = {
            FacetBy.CONTACT: "contact_id",
            FacetBy.DOCUMENT_TYPE: "document_type_id",
            FacetBy.TOPIC: "topic_id",
            FacetBy.DOCUMENT_DATE: "document_date",
        }[by]
        counts: dict[UUID | date | None, int] = {}
        for document in await self._matching(filter, user):
            key = getattr(document, attribute)
            counts[key] = counts.get(key, 0) + 1
        return counts

    async def sum_fields(
        self, filter: DocumentFilter, user: UserId | None, fields: Collection[FieldId]
    ) -> list[FieldSum]:
        return add_up(
            value
            for document in await self._matching(filter, user)
            for field in dict.fromkeys(fields)
            if (value := summand(document, field)) is not None
        )

    async def _groups(self, filter: DocumentFilter, user: UserId | None) -> _Groups:
        groups = _Groups(
            {row.id: row.group_ids for row in self._uow._rows(CONTACTS)},
            {row.id: row.group_ids for row in self._uow._rows(DOCUMENT_TYPES)},
            {row.id: fact_tokens(row.facts) for row in self._uow._rows(DOCUMENT_FACTS)},
            _inboxes(filter, self._uow.inbox.open_for),
        )
        if filter.checks is None:
            return groups
        return replace(
            groups,
            conditions=True,
            kept_facts={row.id: tuple(row.facts) for row in self._uow._rows(DOCUMENT_FACTS)},
            referred=await self._referred(user),
            mails={row.document_id: row for row in await self._uow.mail_origins.list_all()},
            folders={row.document_id: row for row in await self._uow.folder_origins.list_all()},
        )

    async def _referred(self, user: UserId | None) -> dict[UUID, list[DocumentTypeId | None]]:
        """The types of the documents each refers to by a set relation, the direction as
        their dates are now, those in use within `user`'s reach (None: anyone's)."""
        in_use = {row.id: row for row in self._all()}
        reach = in_use if user is None else {item.id for item in await self._visible_to(user)}
        referred: dict[UUID, list[DocumentTypeId | None]] = {}
        for row in self._uow._rows(DOCUMENT_RELATIONS):
            relation = row.relation
            first, second = in_use.get(relation.newer), in_use.get(relation.older)
            if relation.state is not RelationState.SET or first is None or second is None:
                continue
            newer, older = ordered(
                (first.id, first.document_date, first.created_at),
                (second.id, second.document_date, second.created_at),
            )
            if older in reach:
                referred.setdefault(newer, []).append(in_use[older].document_type_id)
        return referred

    async def count_tagged(
        self,
        sets: Mapping[UUID, Collection[TagId]],
        user: UserId | None,
        filter: DocumentFilter | None = None,
    ) -> dict[UUID, int]:
        documents = await self._matching(filter or DocumentFilter(), user)
        counts = {
            key: sum(bool(document.tag_ids & set(tags)) for document in documents)
            for key, tags in sets.items()
        }
        return {key: count for key, count in counts.items() if count}

    async def count_by(self, by: CountBy, user: UserId | None) -> dict[UUID, int]:
        documents = (
            [_copy(row) for row in self._all()] if user is None else await self._visible_to(user)
        )
        counts: dict[UUID, int] = {}
        for document in documents:
            match by:
                case CountBy.CONTACT:
                    keys: Collection[UUID] = [document.contact_id] if document.contact_id else []
                case CountBy.DOCUMENT_TYPE:
                    keys = [document.document_type_id] if document.document_type_id else []
                case CountBy.TOPIC:
                    keys = [document.topic_id] if document.topic_id else []
                case CountBy.TAG:
                    keys = document.tag_ids
                case CountBy.FIELD:
                    keys = document.fields.keys()
            for key in keys:
                counts[key] = counts.get(key, 0) + 1
        return counts

    async def count_all(self) -> int:
        return len(self._all())

    async def count_confirmed(self, *, after: datetime | None = None) -> int:
        def decided(at: datetime | None) -> bool:
            return at is not None and (after is None or at > after)

        return sum(
            decided(row.confirmed_at) or decided(row.space_confirmed_at) for row in self._all()
        )

    async def confirmed_labels(self, reader: UserId) -> KnownLabels:
        readable = await self._visible_to(reader)
        confirmed = [row for row in readable if row.confirmed_at is not None]
        spaces = {space.id: space for space in self._uow._rows(SPACES)}
        own = next((space.id for space in spaces.values() if space.personal_of == reader), None)
        decided = frozenset(
            known_space(row.space_id, spaces[row.space_id].personal_of, row.uploaded_by, own)
            for row in confirmed
            if row.space_confirmed_at is not None and row.space_id in spaces
        )
        return KnownLabels(
            spaces=decided,
            contacts=frozenset(row.contact_id for row in confirmed if row.contact_id is not None),
            document_types=frozenset(
                row.document_type_id for row in confirmed if row.document_type_id is not None
            ),
            tags=frozenset(tag for row in confirmed for tag in row.tag_ids),
            topics=frozenset(row.topic_id for row in confirmed if row.topic_id is not None),
        )

    async def exists(
        self,
        *,
        uploaded_by: UserId | None = None,
        space: SpaceId | None = None,
        contact: ContactId | None = None,
        document_type: DocumentTypeId | None = None,
        tag: TagId | None = None,
        topic: TagId | None = None,
        field: FieldId | None = None,
        sha256: Sha256 | None = None,
    ) -> bool:
        criteria = (uploaded_by, space, contact, document_type, tag, topic, field, sha256)
        if all(value is None for value in criteria):
            raise ValueError("exists needs at least one criterion")
        return any(
            (uploaded_by is None or row.uploaded_by == uploaded_by)
            and (space is None or row.space_id == space)
            and (contact is None or row.contact_id == contact)
            and (document_type is None or row.document_type_id == document_type)
            and (tag is None or tag in row.tag_ids)
            and (topic is None or row.topic_id == topic)
            and (field is None or field in row.fields)
            and (sha256 is None or row.sha256 == sha256)
            for row in super()._all()
        )


def _trashed_at(document: Document) -> datetime:
    assert document.trash is not None
    return document.trash.at


class MemoryProcessingLog(ProcessingLog):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def append(self, run: NodeRun) -> None:
        self._uow._check_open()
        self._uow._log.append(copy.deepcopy(run))

    async def list_for(self, document: DocumentId) -> list[NodeRun]:
        self._uow._check_open()
        if self._uow._row(DOCUMENTS, document) is _REMOVED:
            return []
        entries = [*self._uow._db.processing_log, *self._uow._log]
        return [copy.deepcopy(entry) for entry in entries if entry.document_id == document]

    async def newest(self, model_version: str, *, limit: int) -> list[NodeRun]:
        self._uow._check_open()
        entries = [*self._uow._db.processing_log, *self._uow._log]
        found = [
            entry
            for entry in reversed(entries)
            if entry.result.model_version == model_version
            and self._uow._row(DOCUMENTS, entry.document_id) is not _REMOVED
        ]
        return [copy.deepcopy(entry) for entry in found[:limit]]


class MemoryDocumentVersionRepository(DocumentVersionRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def add(self, version: DocumentVersion) -> None:
        self._uow._check_open()
        id = version_row_id(version.document_id, version.number)
        if self._uow._row(DOCUMENT_VERSIONS, id) not in (None, _REMOVED):
            raise self._uow._violated(f"document version already exists: {version.number}")
        self._uow._write(DOCUMENT_VERSIONS, id, VersionRow(id, copy.deepcopy(version)))

    async def of_document(self, document: DocumentId) -> list[DocumentVersion]:
        self._uow._check_open()
        found = [
            copy.deepcopy(row.version)
            for row in self._uow._rows(DOCUMENT_VERSIONS)
            if row.version.document_id == document
        ]
        return sorted(found, key=lambda item: item.number)

    async def find_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        self._uow._check_open()
        return next(
            (
                copy.deepcopy(row.version)
                for row in self._uow._rows(DOCUMENT_VERSIONS)
                if row.version.sha256 == sha256 and not row.trashed
            ),
            None,
        )

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        self._uow._check_open()
        found = sorted(
            (
                row.version
                for row in self._uow._rows(DOCUMENT_VERSIONS)
                if row.version.sha256 == sha256 and row.trashed
            ),
            key=lambda version: (version.document_id, version.number),
        )
        return copy.deepcopy(found[0]) if found else None

    async def mark_trashed(self, document: DocumentId, trashed: bool) -> None:
        self._uow._check_open()
        for row in self._uow._rows(DOCUMENT_VERSIONS):
            if row.version.document_id == document:
                self._uow._write(
                    DOCUMENT_VERSIONS, row.id, dataclasses.replace(row, trashed=trashed)
                )

    async def move(self, version: DocumentVersion, to: DocumentVersion) -> None:
        self._uow._check_open()
        id = version_row_id(version.document_id, version.number)
        if self._uow._row(DOCUMENT_VERSIONS, id) in (None, _REMOVED):
            raise NotFoundError("document version", f"{version.document_id}/{version.number}")
        self._uow._write(DOCUMENT_VERSIONS, id, _REMOVED)
        await self.add(to)


class MemoryDocumentRelationRepository(DocumentRelationRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    def _live(self) -> list[Relation]:
        """The relations whose documents are both there (the database cascades), copied."""
        return [
            copy.deepcopy(row.relation)
            for row in self._uow._rows(DOCUMENT_RELATIONS)
            if self._uow._row(DOCUMENTS, row.relation.newer) is not _REMOVED
            and self._uow._row(DOCUMENTS, row.relation.older) is not _REMOVED
        ]

    async def of_document(self, document: DocumentId) -> list[Relation]:
        return await self.of_documents([document])

    async def of_documents(self, documents: Collection[DocumentId]) -> list[Relation]:
        self._uow._check_open()
        wanted = set(documents)
        found = [item for item in self._live() if item.newer in wanted or item.older in wanted]
        return sorted(found, key=lambda item: (item.created_at, item.key), reverse=True)

    async def find(self, newer: DocumentId, older: DocumentId) -> Relation | None:
        self._uow._check_open()
        return next((item for item in self._live() if item.key == (newer, older)), None)

    async def put(self, relation: Relation) -> None:
        self._uow._check_open()
        id = relation_row_id(relation.newer, relation.older)
        current = self._uow._row(DOCUMENT_RELATIONS, id)
        version = 1 if current is _REMOVED else current.version + 1
        self._uow._write(DOCUMENT_RELATIONS, id, RelationRow(id, copy.deepcopy(relation), version))

    async def remove(self, newer: DocumentId, older: DocumentId) -> None:
        self._uow._check_open()
        id = relation_row_id(newer, older)
        if self._uow._row(DOCUMENT_RELATIONS, id) is not _REMOVED:
            self._uow._write(DOCUMENT_RELATIONS, id, _REMOVED)


class MemoryDocumentFactRepository(DocumentFactRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def of_document(self, document: DocumentId) -> list[DocumentFact]:
        self._uow._check_open()
        if self._uow._row(DOCUMENTS, document) is _REMOVED:
            return []  # its facts go with it, as the database cascades
        row = self._uow._row(DOCUMENT_FACTS, document)
        return [] if row is _REMOVED else list(row.facts)

    async def of_documents(
        self, documents: Collection[DocumentId]
    ) -> dict[DocumentId, list[DocumentFact]]:
        found = {id: await self.of_document(id) for id in documents}
        return {id: facts for id, facts in found.items() if facts}

    async def replace_found(self, document: DocumentId, found: Collection[DocumentFact]) -> None:
        self._uow._check_open()
        check_found(found)
        self._keep(document, lambda kept: merged(kept, found))

    async def decide(self, document: DocumentId, fact: DocumentFact) -> None:
        self._uow._check_open()
        check_decided(fact)
        self._keep(
            document,
            lambda kept: sorted(
                [item for item in kept if item.key != fact.key] + [fact], key=reading_order
            ),
        )

    async def withdraw(self, document: DocumentId, key: tuple[IdentifierKind, str]) -> None:
        self._uow._check_open()

        def change(kept: tuple[DocumentFact, ...]) -> list[DocumentFact]:
            facts = []
            for fact in kept:
                if fact.key != key or not fact.state.by_person:
                    facts.append(fact)
                elif (found := withdrawn(fact)) is not None:
                    facts.append(found)
            return facts

        self._keep(document, change)

    def _keep(
        self,
        document: DocumentId,
        change: Callable[[tuple[DocumentFact, ...]], Iterable[DocumentFact]],
    ) -> None:
        current = self._uow._row(DOCUMENT_FACTS, document)
        kept = () if current is _REMOVED else current.facts
        version = 1 if current is _REMOVED else current.version + 1
        facts = tuple(change(kept))
        self._uow._write(
            DOCUMENT_FACTS, document, FactsRow(id=document, facts=facts, version=version)
        )

    async def contacts_of(
        self, identifiers: Collection[tuple[IdentifierKind, str]]
    ) -> dict[tuple[IdentifierKind, str], frozenset[ContactId]]:
        self._uow._check_open()
        wanted = set(identifiers)
        found: dict[tuple[IdentifierKind, str], set[ContactId]] = {}
        for document in self._uow._rows(DOCUMENTS):
            if document.confirmed_at is None or document.contact_id is None or document.trash:
                continue
            row = self._uow._row(DOCUMENT_FACTS, document.id)
            shown = {
                fact.key
                for fact in (() if row is _REMOVED else row.facts)
                if fact.state is not FactState.REJECTED
            }
            for key in wanted & shown:
                found.setdefault(key, set()).add(document.contact_id)
        return {key: frozenset(contacts) for key, contacts in found.items()}

    async def sightings(self, kinds: Collection[IdentifierKind]) -> list[Sighting]:
        self._uow._check_open()
        wanted = set(kinds)
        seen = []
        for document in self._uow._rows(DOCUMENTS):
            if document.confirmed_at is None or document.contact_id is None or document.trash:
                continue
            row = self._uow._row(DOCUMENT_FACTS, document.id)
            for fact in () if row is _REMOVED else row.facts:
                if fact.kind in wanted and fact.state is not FactState.REJECTED:
                    dated = document.document_date or document.created_at.date()
                    space = self._uow._row(SPACES, document.space_id)
                    owner = None if space is _REMOVED or space is None else space.personal_of
                    seen.append(Sighting(document.id, document.contact_id, dated, fact, owner))
        return seen


class MemoryOutbox(Outbox):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def add(self, events: Iterable[DomainEvent]) -> None:
        self._uow._check_open()
        events = list(events)
        self._uow._events.extend(events)
        if events:
            self._uow._signals.add((Channel.EVENTS, None))


class MemoryJobQueue(JobQueue):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def enqueue(
        self,
        kind: str,
        payload: Mapping[str, JsonValue],
        *,
        run_at: datetime,
        dedup_key: str | None = None,
        coalesce_key: str | None = None,
    ) -> JobId | None:
        if dedup_key is not None and coalesce_key is not None:
            raise ValueError("a job has a dedup key or a coalesce key, not both")
        if dedup_key is not None and any(
            job.dedup_key == dedup_key and job.status.is_active for job in self._all()
        ):
            return None
        if coalesce_key is not None and any(
            job.coalesce_key == coalesce_key for job in self._all()
        ):
            return None
        job = Job(
            id=JobId(new_id()),
            kind=kind,
            payload=copy.deepcopy(dict(payload)),
            dedup_key=dedup_key,
            coalesce_key=coalesce_key,
            status=JobStatus.QUEUED,
            attempts=0,
            run_at=require_utc(run_at, "run_at"),
        )
        self._write(job, queued=True)
        return job.id

    async def hasten(self, dedup_key: str, *, run_at: datetime) -> bool:
        queued = [
            job
            for job in self._all()
            if job.dedup_key == dedup_key and job.status is JobStatus.QUEUED
        ]
        if not queued:
            return False
        (job,) = queued
        if job.run_at > require_utc(run_at, "run_at"):
            self._write(dataclasses.replace(job, run_at=run_at), queued=True)
        return True

    async def claim(
        self, *, now: datetime, lease: timedelta, kinds: Collection[str] | None = None
    ) -> Job | None:
        due = [job for job in self._all() if (at := _due_at(job, kinds)) is not None and at <= now]
        if not due:
            return None
        job = min(due, key=lambda job: (job.run_at, job.id))
        claimed = dataclasses.replace(
            job,
            status=JobStatus.RUNNING,
            attempts=job.attempts + 1,
            locked_until=now + lease,
            coalesce_key=None,
            started_at=now,
        )
        self._write(claimed)
        return copy.deepcopy(claimed)

    async def next_due(self, *, kinds: Collection[str] | None = None) -> datetime | None:
        times = [due for job in self._all() if (due := _due_at(job, kinds)) is not None]
        return min(times, default=None)

    async def extend(self, job: Job, *, until: datetime) -> None:
        current = await self._claimed(job)
        self._write(dataclasses.replace(current, locked_until=require_utc(until, "until")))

    async def complete(self, job: Job, *, now: datetime, result: JsonObject | None = None) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.DONE,
                locked_until=None,
                finished_at=require_utc(now, "now"),
                result=copy.deepcopy(dict(result)) if result is not None else None,
            )
        )

    async def reschedule(self, job: Job, *, run_at: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.QUEUED,
                run_at=require_utc(run_at, "run_at"),
                locked_until=None,
                last_error=error,
            ),
            queued=True,
        )

    async def release(self, job: Job, *, run_at: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.QUEUED,
                releases=current.releases + 1,
                run_at=require_utc(run_at, "run_at"),
                locked_until=None,
                last_error=error,
            ),
            queued=True,
        )

    async def fail(self, job: Job, *, now: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.FAILED,
                locked_until=None,
                last_error=error,
                finished_at=require_utc(now, "now"),
            )
        )

    async def retry(self, job: JobId, *, now: datetime) -> Job:
        current = await self.get(job)
        if current.status is not JobStatus.FAILED:
            raise ConflictError(because(ReasonCode.JOB_NOT_FAILED))
        if current.dedup_key is not None and any(
            other.dedup_key == current.dedup_key and other.status.is_active for other in self._all()
        ):
            raise ConflictError(because(ReasonCode.JOB_ALREADY_QUEUED))
        queued = dataclasses.replace(
            current,
            status=JobStatus.QUEUED,
            run_at=require_utc(now, "now"),
            attempts=0,
            releases=0,
            locked_until=None,
            started_at=None,
            finished_at=None,
            result=None,
        )
        self._write(queued, queued=True)
        return copy.deepcopy(queued)

    async def overview(self, *, now: datetime) -> JobOverview:
        counts = Counter((job.kind, job.state(now)) for job in self._all())
        started = [job.started_at for job in self._all() if job.started_at is not None]
        return JobOverview(
            counts=tuple(
                JobCount(kind, state, count) for (kind, state), count in sorted(counts.items())
            ),
            last_started=max(started, default=None),
        )

    async def find(
        self,
        *,
        now: datetime,
        states: Collection[JobState],
        kind: str | None = None,
        offset: int = 0,
        limit: int,
    ) -> list[Job]:
        found = [
            job
            for job in self._all()
            if job.state(now) in states and (kind is None or job.kind == kind)
        ]
        found.sort(key=lambda job: _job_order(job, now))
        return copy.deepcopy(found[offset : offset + limit])

    async def finished(
        self, *, since: datetime, kinds: Collection[str] | None = None, limit: int | None = None
    ) -> list[FinishedJob]:
        done = [
            job
            for job in self._all()
            if job.status is JobStatus.DONE
            and job.started_at is not None
            and job.finished_at is not None
            and job.finished_at >= since
            and (kinds is None or job.kind in kinds)
        ]
        done.sort(key=lambda job: (job.finished_at, job.id))
        if limit is not None:
            done = done[max(0, len(done) - limit) :]
        return [
            FinishedJob(
                kind=job.kind,
                run_at=job.run_at,
                started_at=job.started_at,
                finished_at=job.finished_at,
                result=copy.deepcopy(job.result),
            )
            for job in done
            if job.started_at is not None and job.finished_at is not None
        ]

    async def _claimed(self, job: Job) -> Job:
        current = await self.get(job.id)
        if current.status is not JobStatus.RUNNING or current.attempts != job.attempts:
            raise ConcurrencyError(f"job {job.id} is no longer held by this claim")
        return current

    async def get(self, job: JobId) -> Job:
        self._uow._check_open()
        found = self._uow._jobs.get(job) or self._uow._db.jobs.get(job)
        if found is None or job in self._uow._purged_jobs:
            raise NotFoundError("job", job)
        return copy.deepcopy(found)

    async def purge(self, *, before: datetime) -> int:
        finished = [
            job.id
            for job in self._all()
            if job.status in {JobStatus.DONE, JobStatus.FAILED} and job.run_at < before
        ]
        self._uow._purged_jobs.update(finished)
        return len(finished)

    def _all(self) -> list[Job]:
        self._uow._check_open()
        jobs = {**self._uow._db.jobs, **self._uow._jobs}
        return [job for id, job in jobs.items() if id not in self._uow._purged_jobs]

    def _write(self, job: Job, *, queued: bool = False) -> None:
        """`queued`: the job becomes queued, which the commit signals (`Wakeup`)."""
        self._uow._check_open()
        if job.id not in self._uow._job_base:
            self._uow._job_base[job.id] = self._uow._db.jobs.get(job.id)
        self._uow._jobs[job.id] = job
        if queued:
            self._uow._signals.add((Channel.JOBS, job.kind))


def _due_at(job: Job, kinds: Collection[str] | None) -> datetime | None:
    """When `claim` finds the job: a queued job at `run_at`, a running one when its lease
    ends; None for a finished job or one of another kind."""
    if kinds is not None and job.kind not in kinds:
        return None
    if job.status is JobStatus.QUEUED:
        return job.run_at
    if job.status is JobStatus.RUNNING:
        return job.locked_until
    return None


class MemoryUnitOfWorkFactory:
    """Creates units of work on one shared in-memory database."""

    def __init__(self, database: MemoryDatabase) -> None:
        self._database = database

    def __call__(self) -> MemoryUnitOfWork:
        return MemoryUnitOfWork(self._database)


@dataclass(frozen=True)
class _Groups:
    """The groups of each contact and document type."""

    contacts: Mapping[UUID, frozenset[TagId]]
    document_types: Mapping[UUID, frozenset[TagId]]
    facts: Mapping[UUID, frozenset[str]] = field(default_factory=dict)  # `fact_tokens`
    # The documents open in each inbox the filter and its lenses ask (`InboxCriterion.inbox`).
    open_in: Mapping[tuple[UserId, bool], Collection[DocumentId]] | None = None
    # What a filter's conditions look at, if it has them.
    conditions: bool = False
    kept_facts: Mapping[UUID, tuple[DocumentFact, ...]] = field(default_factory=dict)
    referred: Mapping[UUID, list[DocumentTypeId | None]] = field(default_factory=dict)
    mails: Mapping[UUID, MailOrigin] = field(default_factory=dict)
    folders: Mapping[UUID, FolderOrigin] = field(default_factory=dict)

    def view(self, document: Document) -> FilterView:
        conditions = None
        if self.conditions:
            conditions = Facts.of(
                document,
                kept_facts=self.kept_facts.get(document.id, ()),
                referred_types=self.referred.get(document.id, ()),
                mail=MailOf.of(self.mails.get(document.id)),
                folder=FolderOf.of(self.folders.get(document.id)),
            )
        return FilterView.of(
            document,
            contact_groups=self.contacts.get(document.contact_id or UUID(int=0), frozenset()),
            document_type_groups=self.document_types.get(
                document.document_type_id or UUID(int=0), frozenset()
            ),
            facts=self.facts.get(document.id, frozenset()),
            open_in=None
            if self.open_in is None
            else frozenset(inbox for inbox, ids in self.open_in.items() if document.id in ids),
            conditions=conditions,
        )


def _inboxes(
    filter: DocumentFilter, open_for: Callable[[InboxCriterion], Collection[DocumentId]]
) -> dict[tuple[UserId, bool], Collection[DocumentId]] | None:
    """The documents open in each inbox `filter` and the lenses of its conditions ask; None
    where none asks."""
    asked: dict[tuple[UserId, bool], InboxCriterion] = {}

    def gather(each: DocumentFilter) -> None:
        if each.inbox is not None:
            asked.setdefault(each.inbox.inbox, each.inbox)
        for item in each.checks.conditions() if each.checks is not None else ():
            if isinstance(item, Within) and item.filter is not None:
                gather(item.filter)

    gather(filter)
    return {inbox: open_for(criterion) for inbox, criterion in asked.items()} or None


def _query(
    documents: list[Document],
    filter: DocumentFilter,
    groups: _Groups,
    *,
    order: DocumentOrder,
    after: DocumentPosition | None,
    limit: int,
    offset: int = 0,
) -> list[Document]:
    matching = [document for document in documents if filter.matches(groups.view(document))]
    ranked = sorted(matching, key=lambda document: _rank(document, order))
    if after is not None:
        # The documents after `after`: its rank is the one it had (the cursor's value).
        mark = _rank_of(after, order)
        ranked = [document for document in ranked if _rank(document, order) > mark]
    return ranked[offset : offset + limit]


def _rank(document: Document, order: DocumentOrder) -> Rank:
    return _rank_of(DocumentPosition.of(document, order), order)


def _rank_of(position: DocumentPosition, order: DocumentOrder) -> Rank:
    return rank(order, position.id, position.value, ties_by_id=True)


_JOB_RANKS = {
    JobState.RUNNING: 0,
    JobState.DUE: 1,
    JobState.PLANNED: 2,
    JobState.FAILED: 3,
    JobState.DONE: 4,
}


def _job_order(job: Job, now: datetime) -> tuple[Any, ...]:
    """The order of `JobQueue.find`: by state, then by when it started (running), is due
    (queued) or finished, latest first (failed, done); then by id."""
    state = job.state(now)
    if state is JobState.RUNNING:
        when = (job.started_at or datetime.max.replace(tzinfo=UTC)).timestamp()
    elif state in {JobState.DUE, JobState.PLANNED}:
        when = job.run_at.timestamp()
    else:
        when = -(job.finished_at.timestamp()) if job.finished_at is not None else float("inf")
    return (_JOB_RANKS[state], when, job.id)


def _own_date(document: Document, column: DateColumn) -> date | None:
    """A date of the document's own (`DateSource.column`)."""
    match column:
        case DateColumn.DOCUMENT_DATE:
            return document.document_date
        case DateColumn.RESUBMISSION:
            return None if document.resubmission is None else document.resubmission.day
        case DateColumn.RETENTION:
            return None if document.retention is None else document.retention.until
