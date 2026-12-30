"""In-memory repository of the documents with their queries, and the processing log."""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.adapters.outbound.memory.database import (
    CONTACTS,
    DOCUMENT_FACTS,
    DOCUMENT_RELATIONS,
    DOCUMENT_TYPES,
    DOCUMENTS,
    SPACES,
)
from lekto.adapters.outbound.memory.ordering import Rank, rank
from lekto.adapters.outbound.memory.private_copy import private
from lekto.adapters.outbound.memory.rows import _REMOVED, MemoryRepository, _copy
from lekto.core.domain.aggregates import FieldSum, add_up, summand
from lekto.core.domain.document_facts import (
    DocumentFact,
    fact_tokens,
)
from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.fields import FieldValue
from lekto.core.domain.folder_intake import FolderOrigin
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
    ends_with,
)
from lekto.core.domain.mail_intake import MailOrigin
from lekto.core.domain.periods import Period
from lekto.core.domain.permissions import Reach
from lekto.core.domain.pipeline import NodeRun
from lekto.core.domain.relations import RelationState, ordered
from lekto.core.domain.retention_periods import RetentionBasis
from lekto.core.domain.rule_conditions import Facts, FolderOf, MailOf
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.verdict import KnownLabels, known_space
from lekto.core.ports.repository import (
    NEWEST_FIRST,
    Check,
    CountBy,
    DateColumn,
    DateSource,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
    DocumentRepository,
    FacetBy,
    FilterView,
    InboxCriterion,
    ProcessingLog,
    TrashPosition,
    Within,
)

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


class MemoryDocumentRepository(MemoryRepository[DocumentId, Document], DocumentRepository):
    async def remove(self, id: DocumentId) -> None:
        """One in the trash too."""
        if await self.find_with_trash(id) is None:
            raise NotFoundError("document", id)
        self._uow._check_unreferenced(self._table, id)
        self._uow._write(self._table, id, _REMOVED)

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

    async def count_trash(
        self, user: UserId | None, *, space: SpaceId | None = None, field: FieldId | None = None
    ) -> int:
        rows = await self._trash_of(user)
        return sum(
            (space is None or row.space_id == space)
            and (field is None or row.fields.get(field) is not None)
            for row in rows
        )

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

    async def ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        limit: int,
    ) -> list[DocumentId]:
        found = await self._matching(filter, user)
        return [item.id for item in sorted(found, key=lambda item: _rank(item, order))[:limit]]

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

    async def _matching(
        self, filter: DocumentFilter, user: UserId | None, *, with_trash: bool = False
    ) -> list[Document]:
        documents = (
            [_copy(row) for row in self._all()] if user is None else await self._visible_to(user)
        )
        if with_trash:
            documents += await self._trash_of(user)
        groups = await self._groups(filter, user)
        return [document for document in documents if filter.matches(groups.view(document))]

    async def count(self, filter: DocumentFilter, user: UserId | None) -> int:
        return len(await self._matching(filter, user))

    async def matching_ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        among: Collection[DocumentId],
        *,
        with_trash: bool = False,
    ) -> set[DocumentId]:
        wanted = set(among)
        found = await self._matching(filter, user, with_trash=with_trash)
        return {item.id for item in found if item.id in wanted}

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
            referred=await self._referred(user, _zone_of(filter)),
            mails={row.document_id: row for row in await self._uow.mail_origins.list_all()},
            folders={row.document_id: row for row in await self._uow.folder_origins.list_all()},
        )

    async def _referred(
        self, user: UserId | None, zone: ZoneInfo | None
    ) -> dict[UUID, list[DocumentTypeId | None]]:
        """The types of the documents each refers to by a set relation, the direction as
        their dates are now in `zone`, those in use within `user`'s reach (None: anyone's).
        Nothing without a zone: no condition asks for them."""
        if zone is None:
            return {}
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
                zone,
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
    """The log is a list, not a table of `REFERENCES`: of a document this unit removed, the
    cascade takes the entries the unit wrote before; the reads leave out the committed ones, and
    the commit drops them."""

    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def append(self, run: NodeRun) -> None:
        self._uow._check_open()
        self._uow._log.append(private(run))

    async def list_for(self, document: DocumentId) -> list[NodeRun]:
        self._uow._check_open()
        if self._uow._row(DOCUMENTS, document) is _REMOVED:
            return []
        entries = [*self._uow._db.processing_log, *self._uow._log]
        return [private(entry) for entry in entries if entry.document_id == document]

    async def newest(self, model_version: str, *, limit: int) -> list[NodeRun]:
        self._uow._check_open()
        entries = [*self._uow._db.processing_log, *self._uow._log]
        found = [
            entry
            for entry in reversed(entries)
            if entry.result.model_version == model_version
            and self._uow._row(DOCUMENTS, entry.document_id) is not _REMOVED
        ]
        return [private(entry) for entry in found[:limit]]


@dataclass(frozen=True)
class _Groups:
    """The groups of each contact and document type."""

    contacts: Mapping[UUID, frozenset[TagId]]
    document_types: Mapping[UUID, frozenset[TagId]]
    facts: Mapping[UUID, frozenset[str]] = field(default_factory=dict)  # `fact_tokens`
    # The documents open in each inbox the filter and its lenses ask (`InboxCriterion.inbox`).
    open_in: Mapping[InboxCriterion, Collection[DocumentId]] | None = None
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
) -> dict[InboxCriterion, Collection[DocumentId]] | None:
    """The documents open in each inbox `filter` and the lenses of its conditions ask; None
    where none asks."""
    asked: set[InboxCriterion] = set()

    def gather(each: DocumentFilter) -> None:
        if each.inbox is not None:
            asked.add(each.inbox.inbox)
        for item in each.checks.conditions() if each.checks is not None else ():
            if isinstance(item, Within) and item.filter is not None:
                gather(item.filter)

    gather(filter)
    return {inbox: open_for(inbox) for inbox in asked} or None


def _zone_of(filter: DocumentFilter) -> ZoneInfo | None:
    """The zone in which the conditions of `filter` and its lenses on the relations count, one
    for all (`Check.zone`); None where none asks."""
    for item in filter.checks.conditions() if filter.checks is not None else ():
        zone = (
            item.zone
            if isinstance(item, Check)
            else None
            if item.filter is None
            else _zone_of(item.filter)
        )
        if zone is not None:
            return zone
    return None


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


def _own_date(document: Document, column: DateColumn) -> date | None:
    """A date of the document's own (`DateSource.column`)."""
    match column:
        case DateColumn.DOCUMENT_DATE:
            return document.document_date
        case DateColumn.RESUBMISSION:
            return document.resubmission_day
        case DateColumn.RETENTION:
            return document.retain_until
