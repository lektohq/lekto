"""The retention dates of the documents kept in line with their periods
(`domain.retention_periods`, `.knowledge/plans/retention.md`).

- A done document (green, out of processing) gets the date the periods of its type, the type's
  groups and its tags give it (`Retainer.keep`); one in processing, yellow or red keeps the one
  it had. A date set by hand stays.
- A person's change of a done document computes it in the same transaction (`retain`, from
  `documents`); every other change of a document that may move it (the lane it ends in, its
  type, tags, date, fields, when it came in, a restore) queues `COMPUTE_JOB` (`on_event`).
- A period set, changed or removed at a type, a type group or a tag, a type put into other
  groups or a tag nested elsewhere queues `SOURCE_JOB` (`master_data`): it computes the
  documents of the source anew, a page at a time, and those whose date came from it. A type or
  tag is deleted only once no document has it.
- Before a period is saved, `outlook` tells how many documents it holds for and how many of
  them it would leave expired: a period sets no rule off by itself. It reads, a page at a time,
  only what the computation needs (`DocumentRepository.retention_bases`), not the documents.
- Only a changed date is written (`document.updated` with `retention`).
"""

import logging
from collections.abc import Iterable, Mapping
from copy import copy
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import CHANGE_FIELDS, CUSTOM_FIELDS, DOCUMENT_DATE, TAGS
from lekto.core.domain.classification import DOCUMENT_TYPE as TYPE_FIELD
from lekto.core.domain.documents import RECEIPT, Document
from lekto.core.domain.errors import NotFoundError, ValidationError
from lekto.core.domain.events import (
    DocumentEvent,
    DocumentRestored,
    DocumentUpdated,
    DomainEvent,
    LaneChanged,
)
from lekto.core.domain.ids import DocumentId, DocumentTypeId, FieldId, TagId
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import DocumentType, TagScope
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.reasons import Action
from lekto.core.domain.retention import Retention
from lekto.core.domain.retention_periods import (
    Retainable,
    RetentionBasis,
    RetentionPeriod,
    RetentionSource,
    retained,
    sources,
)
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import check_date_field
from lekto.core.domain.tag_tree import TagTree
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import DocumentFilter, DocumentPosition
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import admin_only, require_admin
from lekto.core.services._jobs import LEASE, JobRunner, document_payload, payload_document

log = logging.getLogger(__name__)

COMPUTE_JOB = "retention.compute"
"""Compute one document's retention date (`document_payload`)."""
SOURCE_JOB = "retention.source"
"""Compute the retention dates of a type's, a type group's or a tag's documents anew."""
SUBSCRIBER = "retention"
"""The event bus subscriber that follows a changed document to its retention date."""
PAGE = 500
"""Documents computed in one transaction by `SOURCE_JOB`, and read at once by `outlook`."""
_RETRY = RetryPolicy(max_attempts=5, delay=timedelta(minutes=1))

_MOVING = frozenset(
    {
        CHANGE_FIELDS[TYPE_FIELD],
        CHANGE_FIELDS[TAGS],
        CHANGE_FIELDS[DOCUMENT_DATE],
        CUSTOM_FIELDS,
        RECEIPT,
    }
)
"""What of a document `DocumentUpdated` names that may move its retention date."""


@dataclass(frozen=True)
class HeldSource:
    """A period that holds for a document, with the day it gives it (`KEPT_FOR_GOOD` for good;
    None while the document lacks its base date)."""

    source: RetentionSource
    until: date | None


@dataclass(frozen=True)
class RetentionView:
    """A document's retention date, where it comes from: every period that holds for it with
    its day (the latest of them holds, unless a person set the date), and whether it is done
    (only a done document gets the date of its periods)."""

    retention: Retention | None
    done: bool
    sources: tuple[HeldSource, ...]


@dataclass(frozen=True)
class Outlook:
    """What a period at a type or a tag would mean, before it is saved: the documents in use it
    holds for, and those of them done whose date of the periods would be today or before (a
    date set by hand stays and does not count)."""

    documents: int
    expired: int


@dataclass(frozen=True)
class Retainer:
    """The master data a retention date is computed from, read once for many documents."""

    types: Mapping[DocumentTypeId, DocumentType]
    tags: TagTree
    zone: ZoneInfo

    @classmethod
    async def load(cls, uow: UnitOfWork, zone: ZoneInfo) -> Retainer:
        types = {item.id: item for item in await uow.document_types.list_all()}
        return cls(types, TagTree.of(await uow.tags.list_all()), zone)

    @property
    def fields(self) -> frozenset[FieldId]:
        """The fields a period of a type or a tag counts from: the values `retention` reads."""
        periods = [item.retention for item in self.types.values()]
        periods += [item.retention for item in self.tags.tags.values()]
        return frozenset(
            period.field_id
            for period in periods
            if period is not None and period.field_id is not None
        )

    def retention(self, document: Retainable) -> Retention | None:
        """The date the periods give `document` as it is now."""
        type_ = (
            None if document.document_type_id is None else self.types.get(document.document_type_id)
        )
        return retained(
            sources(type_, document.tag_ids, self.tags),
            document.document_date,
            document.fields,
            document.created_at,
            self.zone,
        )

    def view(self, document: Document) -> RetentionView:
        """`document`'s date and each period that holds for it, with the day it gives."""
        type_ = (
            None if document.document_type_id is None else self.types.get(document.document_type_id)
        )
        held = tuple(
            HeldSource(
                source,
                source.period.until(
                    document.document_date, document.fields, document.created_at, self.zone
                ),
            )
            for source in sources(type_, document.tag_ids, self.tags)
        )
        return RetentionView(document.retention, document.done, held)

    def keep(self, document: Document, now: datetime) -> bool:
        """Give a done document in use the date of the periods (`Document.keep`); whether it
        changed. One not done, or in the trash, keeps its own."""
        if not document.done or document.trash is not None:
            return False
        before = document.retention
        document.keep(self.retention(document), now)
        return document.retention != before

    def expired(self, bases: Iterable[RetentionBasis], today: date) -> int:
        """How many of `bases` the periods leave expired on `today`: of those done, without a
        date by hand (it stays), those whose date of the periods is `today` or before."""
        count = 0
        for basis in bases:
            if not basis.done or basis.by_hand:
                continue
            retention = self.retention(basis)
            if retention is not None and retention.expired(today):
                count += 1
        return count

    def with_period(
        self,
        period: RetentionPeriod | None,
        *,
        document_type: DocumentTypeId | None = None,
        tag: TagId | None = None,
    ) -> Retainer:
        """As if the type or the tag had `period`; ValidationError for a tag that takes none.
        NotFoundError for one that does not exist."""
        if document_type is not None:
            if document_type not in self.types:
                raise NotFoundError("document type", document_type)
            kind = copy(self.types[document_type])
            kind.set_retention(period)
            return replace(self, types={**self.types, document_type: kind})
        if tag is None:
            raise ValueError("a type or a tag")
        if tag not in self.tags:
            raise NotFoundError("tag", tag)
        held = copy(self.tags.get(tag))
        held.set_retention(period)
        return replace(self, tags=TagTree.of([*self.tags.tags.values(), held]))


async def check_period_field(uow: UnitOfWork, period: RetentionPeriod | None) -> None:
    """ValidationError unless the field `period` counts from exists and holds its date: a date
    field, or a period field with the day it names (`rules.check_date_field`)."""
    field_id = None if period is None else period.field_id
    if period is None or period.block is None or field_id is None:
        return
    field = await uow.fields.find(field_id)
    if field is None:
        raise ValidationError(f"retention: field {field_id} does not exist")
    try:
        check_date_field(period.block, field)
    except ValidationError as error:
        raise ValidationError(f"retention: {error}") from error


async def retain(uow: UnitOfWork, document: Document, zone: ZoneInfo, now: datetime) -> None:
    """Give `document` the retention date of its periods now, if it is done (`Retainer.keep`);
    the caller stores it."""
    if document.done and document.trash is None:
        (await Retainer.load(uow, zone)).keep(document, now)


async def queue_compute(uow: UnitOfWork, document: DocumentId, now: datetime) -> None:
    """A `COMPUTE_JOB` for the document, once while one waits."""
    await uow.jobs.enqueue(
        COMPUTE_JOB, document_payload(document), run_at=now, coalesce_key=f"{document}:retention"
    )


async def queue_source(
    uow: UnitOfWork,
    now: datetime,
    *,
    document_type: DocumentTypeId | None = None,
    tag: TagId | None = None,
) -> None:
    """A `SOURCE_JOB` for the documents of a type or a tag (a document tag or a type group),
    also one just deleted; once while one waits."""
    if (document_type is None) == (tag is None):
        raise ValueError("a type or a tag")
    payload: JsonObject = (
        {"document_type": str(document_type)} if document_type is not None else {"tag": str(tag)}
    )
    key = f"type:{document_type}" if document_type is not None else f"tag:{tag}"
    await uow.jobs.enqueue(SOURCE_JOB, payload, run_at=now, coalesce_key=f"{key}:retention")


class RetentionService:
    job_kinds = (COMPUTE_JOB, SOURCE_JOB)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self, uow: UnitOfWorkFactory, clock: Clock, *, zone: ZoneInfo, lease: timedelta = LEASE
    ) -> None:
        """`zone`: the time zone of `TZ`, in which the day a document was added is counted."""
        self._uow = uow
        self._clock = clock
        self._zone = zone
        self._lease = lease
        self._jobs = JobRunner(uow, clock)

    # --- the event subscriber ------------------------------------------------------------------

    async def on_event(self, event: DomainEvent) -> None:
        """The event bus subscriber: a change of a document that may move its retention date
        queues `COMPUTE_JOB` for it: its processing ended green, its type, tags, date, fields
        or when it came in changed, or it came back out of the trash."""
        if not isinstance(event, DocumentEvent):
            return
        match event:
            case LaneChanged(new=Lane.GREEN) | DocumentRestored():
                pass
            case DocumentUpdated(fields=fields) if _MOVING & set(fields):
                pass
            case _:
                return
        async with self._uow() as uow:
            await queue_compute(uow, event.document_id, self._clock.now())
            await uow.commit()

    # --- before a period is saved ---------------------------------------------------------------

    async def outlook(
        self,
        actor: Actor,
        period: RetentionPeriod | None,
        *,
        document_type: DocumentTypeId | None = None,
        tag: TagId | None = None,
    ) -> Outlook:
        """What `period` at the type or the tag would mean for its documents today (`Outlook`).
        Admins only; it counts every user's documents, so a token needs `admin:count_all`
        besides `admin:manage`. NotFoundError for a type or tag that does not exist,
        ValidationError for a tag that takes no period or a base field that holds no date."""
        async with self._uow() as uow:
            user = await require_admin(uow, actor, Action.CHANGE_MASTER_DATA)
            admin_only(user, Action.COUNT_ALL_DOCUMENTS, TokenRight.ADMIN_COUNT_ALL)
            await check_period_field(uow, period)
            retainer = (await Retainer.load(uow, self._zone)).with_period(
                period, document_type=document_type, tag=tag
            )
            filter = await _documents_of(uow, document_type, tag)
        today = self._clock.now().astimezone(self._zone).date()
        fields = retainer.fields
        documents = expired = 0
        after: DocumentId | None = None
        while filter is not None:
            async with self._uow() as uow:
                page = await uow.documents.retention_bases(filter, fields, after=after, limit=PAGE)
            documents += len(page)
            expired += retainer.expired(page, today)
            if len(page) < PAGE:
                break
            after = page[-1].id
        return Outlook(documents, expired)

    # --- the jobs ------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Run the most overdue job of `job_kinds`; False if none was due."""
        return await self._jobs.run_next(self.job_kinds, self._lease, self._run)

    async def _run(self, job: Job) -> None:
        if job.kind == SOURCE_JOB:
            await self._source(job)
            return
        try:
            document_id = payload_document(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return

        async def store() -> None:
            async with self._uow() as uow:
                now = self._clock.now()
                changed = await self._compute(uow, document_id, now)
                await uow.jobs.complete(job, now=now, result={"changed": changed})
                await uow.commit()

        try:
            await self._jobs.storing(job, store)
        except Exception as error:
            await self._jobs.failed(
                job,
                error,
                _RETRY,
                "computing a retention date failed",
                document_id=str(document_id),
            )

    async def _compute(self, uow: UnitOfWork, id: DocumentId, now: datetime) -> bool:
        document = await uow.documents.find(id)
        if document is None:
            return False
        retainer = await Retainer.load(uow, self._zone)
        if not retainer.keep(document, now):
            return False
        await uow.documents.update(document)
        await uow.outbox.add(document.pull_events())
        return True

    async def _source(self, job: Job) -> None:
        """Compute anew the documents of the type or tag the job names, and those whose date
        came from it, a page at a time."""
        try:
            document_type, tag = _source_payload(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        source: UUID = document_type if document_type is not None else _given(tag)
        try:
            async with self._uow() as uow:
                filter = await _documents_of(uow, document_type, tag)
                held = set(await uow.documents.retained_by(source))
            changed = await self._pages(filter, held) if filter is not None else 0
            changed += await self._pages(DocumentFilter(), held, only=True)
            async with self._uow() as uow:
                await uow.jobs.complete(job, now=self._clock.now(), result={"changed": changed})
                await uow.commit()
        except Exception as error:
            await self._jobs.failed(job, error, _RETRY, "computing retention dates anew failed")

    async def _pages(
        self, filter: DocumentFilter, held: set[DocumentId], *, only: bool = False
    ) -> int:
        """Compute the documents `filter` matches (with `only`, those of `held` instead) a page
        at a time, each page in a transaction of its own; how many changed. What a page
        computed leaves `held`."""
        changed = 0
        if only:
            ids = sorted(held)
            for start in range(0, len(ids), PAGE):
                async with self._uow() as uow:
                    found = await uow.documents.find_many(ids[start : start + PAGE])
                    changed += await self._store(uow, list(found.values()), held)
                    await uow.commit()
            return changed
        after: DocumentPosition | None = None
        while True:
            async with self._uow() as uow:
                page = await uow.documents.query(filter, after=after, limit=PAGE)
                changed += await self._store(uow, page, held)
                await uow.commit()
            if len(page) < PAGE:
                return changed
            after = DocumentPosition.after(page[-1].id)

    async def _store(self, uow: UnitOfWork, page: list[Document], held: set[DocumentId]) -> int:
        retainer = await Retainer.load(uow, self._zone)
        now = self._clock.now()
        changed = 0
        for document in page:
            held.discard(document.id)
            if retainer.keep(document, now):
                await uow.documents.update(document)
                await uow.outbox.add(document.pull_events())
                changed += 1
        return changed


async def _documents_of(
    uow: UnitOfWork, document_type: DocumentTypeId | None, tag: TagId | None
) -> DocumentFilter | None:
    """The filter of the documents a type's or tag's period holds for (a document tag: with the
    tags below it; a type group: the types in it or in a group below it); None for a source that
    no longer exists."""
    if document_type is not None:
        return DocumentFilter(document_types=frozenset({document_type}))
    assert tag is not None
    tree = TagTree.of(await uow.tags.list_all())
    if tag not in tree:
        return None
    below = tree.with_descendants([tag])
    if tree.get(tag).scope is TagScope.DOCUMENT_TYPE:
        return DocumentFilter(document_type_groups=(below,))
    return DocumentFilter(tags=(below,))


def _given[T](value: T | None) -> T:
    assert value is not None
    return value


def _source_payload(payload: JsonObject) -> tuple[DocumentTypeId | None, TagId | None]:
    if "document_type" in payload:
        return DocumentTypeId(UUID(str(payload["document_type"]))), None
    return None, TagId(UUID(str(payload["tag"])))
