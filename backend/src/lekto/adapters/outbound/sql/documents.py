"""Documents with their field values, and the processing log (why:
`.knowledge/architecture/lekto-reasons-sql.md`)."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Float,
    FromClause,
    Row,
    Select,
    String,
    Table,
    and_,
    case,
    cast,
    delete,
    distinct,
    false,
    func,
    insert,
    not_,
    or_,
    select,
    true,
)

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.conditions import among as among_ids
from lekto.adapters.outbound.sql.conditions import checks_criterion
from lekto.adapters.outbound.sql.inbox_tabs import open_tabs
from lekto.adapters.outbound.sql.repositories import (
    SqlRepository,
    Values,
    chunks,
    reason_column,
    stored_reasons,
)
from lekto.adapters.outbound.sql.spaces import member_space_ids, visible_to
from lekto.adapters.outbound.sql.tables import ValueKind
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.aggregates import FieldSum, add_up
from lekto.core.domain.documents import (
    Channel,
    Document,
    RuleReview,
    Sha256,
    is_done,
    reviews_from_json,
    reviews_to_json,
)
from lekto.core.domain.fields import FieldType, FieldValue, Money, Url
from lekto.core.domain.filters import Without
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
)
from lekto.core.domain.inbox import questions
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import (
    Lane,
    Node,
    NodeResult,
    NodeRun,
    NodeState,
    NodeStatus,
    Outcome,
    Processing,
    ProcessingStatus,
)
from lekto.core.domain.reasons import read_reason, reasons_to_json
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.retention_periods import RetentionBasis
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.domain.verdict import KnownLabels, known_space
from lekto.core.ports.repository import (
    MICROSECOND,
    NEWEST_FIRST,
    CountBy,
    DateColumn,
    DateSource,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
    DocumentRepository,
    FacetBy,
    InboxCriterion,
    ProcessingLog,
    SortKey,
    TrashPosition,
)


class SqlDocumentRepository(SqlRepository[DocumentId, Document], DocumentRepository):
    kind = "document"
    table = t.documents

    async def find_many(
        self, ids: Collection[DocumentId], *, with_trash: bool = False
    ) -> dict[DocumentId, Document]:
        keys = list(dict.fromkeys(ids))
        found: dict[DocumentId, Document] = {}
        for chunk in chunks(keys):
            loaded = await self._load(
                self.table.c.id.in_(chunk), trash=None if with_trash else False
            )
            found |= {item.id: item for item in loaded}
        return found

    async def field_values(self, field: FieldId) -> dict[DocumentId, FieldValue]:
        values = t.document_fields
        rows = await self._tx.read(select(values).where(values.c.field_id == field))
        return {DocumentId(row.document_id): _field_value(row) for row in rows}

    async def find_by_sha256(self, sha256: Sha256) -> Document | None:
        found = await self._load(t.documents.c.sha256 == sha256.hex)
        return found[0] if found else None

    async def find_with_trash(self, id: DocumentId) -> Document | None:
        found = await self._load(t.documents.c.id == id, trash=None)
        return found[0] if found else None

    async def find_in_trash(self, id: DocumentId) -> Document | None:
        found = await self._load(t.documents.c.id == id, trash=True)
        return found[0] if found else None

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> Document | None:
        found = await self._load(t.documents.c.sha256 == sha256.hex, trash=True)
        return min(found, key=lambda document: document.id) if found else None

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
        documents = t.documents
        criteria: list[ColumnElement[bool]] = [] if user is None else [visible_to(user)]
        if space is not None:
            criteria.append(documents.c.space_id == space)
        if ids is not None:
            criteria.extend(_matching(DocumentFilter(ids=ids), None))
        if after is not None:
            criteria.append(
                or_(
                    documents.c.trashed_at < after.at,
                    and_(documents.c.trashed_at == after.at, documents.c.id < after.id),
                )
            )
        statement = (
            select(documents)
            .where(_IN_TRASH, *criteria)
            .order_by(documents.c.trashed_at.desc(), documents.c.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return await self._entities((await self._tx.read(statement)).all())

    async def count_trash(
        self, user: UserId | None, *, space: SpaceId | None = None, field: FieldId | None = None
    ) -> int:
        criteria: list[ColumnElement[bool]] = [] if user is None else [visible_to(user)]
        if space is not None:
            criteria.append(t.documents.c.space_id == space)
        if field is not None:
            criteria += _of_values(DocumentFilter(field=field))
        statement = select(func.count()).select_from(t.documents).where(_IN_TRASH, *criteria)
        return int((await self._tx.read(statement)).scalar_one())

    async def dated(
        self,
        source: DateSource,
        first: date,
        last: date,
        *,
        spaces: Collection[SpaceId] | None,
    ) -> list[tuple[DocumentId, date]]:
        documents = t.documents
        if source.field_id is None:
            column = _DATE_COLUMNS[source.column]
            statement = select(documents.c.id, column.label("day")).where(_IN_USE)
        else:
            values = t.document_fields
            column = values.c.value_date_end if source.end else values.c.value_date
            statement = (
                select(documents.c.id, column.label("day"))
                .select_from(values.join(documents, documents.c.id == values.c.document_id))
                .where(values.c.field_id == source.field_id, _IN_USE)
            )
        statement = statement.where(column >= first, column <= last)
        if spaces is not None:
            statement = statement.where(documents.c.space_id.in_(list(spaces)))
        rows = await self._tx.read(statement.order_by(documents.c.id))
        return [(DocumentId(row.id), row.day) for row in rows]

    async def retained_by(self, source: UUID) -> list[DocumentId]:
        documents = t.documents
        rows = await self._tx.read(
            select(documents.c.id).where(_IN_USE, documents.c.retention_source_id == source)
        )
        return [DocumentId(row.id) for row in rows]

    async def added(
        self, start: datetime, end: datetime, *, spaces: Collection[SpaceId] | None
    ) -> list[tuple[DocumentId, datetime]]:
        documents = t.documents
        statement = select(documents.c.id, documents.c.created_at).where(
            _IN_USE, documents.c.created_at >= start, documents.c.created_at < end
        )
        if spaces is not None:
            statement = statement.where(documents.c.space_id.in_(list(spaces)))
        rows = await self._tx.read(statement.order_by(documents.c.id))
        return [(DocumentId(row.id), row.created_at) for row in rows]

    async def trash_due(self, before: datetime, *, limit: int) -> list[Document]:
        documents = t.documents
        statement = (
            select(documents)
            .where(_IN_TRASH, documents.c.trashed_at <= before)
            .order_by(documents.c.trashed_at, documents.c.id)
            .limit(limit)
        )
        return await self._entities((await self._tx.read(statement)).all())

    async def merged_in_trash(self) -> dict[DocumentId, DocumentId]:
        # Their detail is read here, not by the database: the same on every dialect.
        documents = t.documents
        rows = await self._tx.read(
            select(
                documents.c.id,
                documents.c.trashed_at,
                documents.c.trashed_by,
                documents.c.trash_reason,
                documents.c.trash_detail,
            ).where(_IN_TRASH, documents.c.trash_reason == TrashReason.MERGED.value)
        )
        found: dict[DocumentId, DocumentId] = {}
        for row in rows:
            trash = _trash(row)
            assert trash is not None  # in the trash
            found |= {DocumentId(row.id): into for into in trash.into()}
        return found

    async def field_in_use(
        self,
        field: FieldId,
        *,
        values: Collection[str] | None = None,
        outside_types: Collection[DocumentTypeId] | None = None,
    ) -> bool:
        documents, values_table = t.documents, t.document_fields
        statement = (
            select(values_table.c.document_id)
            .join(documents, documents.c.id == values_table.c.document_id)
            .where(values_table.c.field_id == field)
        )
        if values is not None:
            statement = statement.where(values_table.c.value_text.in_(list(values)))
        if outside_types is not None:
            statement = statement.where(
                or_(
                    documents.c.document_type_id.is_(None),
                    documents.c.document_type_id.not_in(list(outside_types)),
                )
            )
        found = await self._tx.read(statement.limit(1))
        return found.first() is not None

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
        return await self._query(user, filter, order=order, after=after, limit=limit, offset=offset)

    async def query(
        self,
        filter: DocumentFilter,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        return await self._query(None, filter, order=order, after=after, limit=limit, offset=offset)

    async def ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        *,
        order: DocumentOrder = NEWEST_FIRST,
        limit: int,
    ) -> list[DocumentId]:
        statement = await self._listed(
            select(t.documents.c.id), user, filter, order=order, limit=limit
        )
        return [DocumentId(id) for id in (await self._tx.read(statement)).scalars()]

    async def ages(
        self, filter: DocumentFilter, *, limit: int
    ) -> list[tuple[DocumentId, date | None, datetime]]:
        documents = t.documents
        statement = (
            select(documents.c.id, documents.c.document_date, documents.c.created_at)
            .where(*_criteria(None, filter))
            .limit(limit)
        )
        return [
            (DocumentId(row.id), row.document_date, row.created_at)
            for row in (await self._tx.read(statement)).all()
        ]

    async def retention_bases(
        self,
        filter: DocumentFilter,
        fields: Collection[FieldId],
        *,
        after: DocumentId | None = None,
        limit: int,
    ) -> list[RetentionBasis]:
        documents = t.documents
        criteria = _criteria(None, filter)
        if after is not None:
            criteria.append(documents.c.id > after)
        rows = (
            await self._tx.read(
                select(
                    documents.c.id,
                    documents.c.document_type_id,
                    documents.c.document_date,
                    documents.c.created_at,
                    documents.c.lane,
                    documents.c.processing_status,
                    documents.c.retention_origin,
                )
                .where(*criteria)
                .order_by(documents.c.id)
                .limit(limit)
            )
        ).all()
        ids = [row.id for row in rows]
        tags = await self._children(t.document_tags, "document_id", ids)
        values: dict[UUID, dict[FieldId, FieldValue]] = defaultdict(dict)
        if ids and fields:
            table = t.document_fields
            statement = select(table).where(
                table.c.document_id.in_(ids), table.c.field_id.in_(list(fields))
            )
            for value in (await self._tx.read(statement)).all():
                values[value.document_id][FieldId(value.field_id)] = _field_value(value)
        return [
            RetentionBasis(
                id=DocumentId(row.id),
                document_type_id=(
                    None if row.document_type_id is None else DocumentTypeId(row.document_type_id)
                ),
                tag_ids=frozenset(TagId(tag.tag_id) for tag in tags[row.id]),
                document_date=row.document_date,
                fields=values[row.id],
                created_at=row.created_at,
                done=is_done(
                    None if row.lane is None else Lane(row.lane),
                    ProcessingStatus(row.processing_status),
                ),
                by_hand=row.retention_origin == RetentionOrigin.MANUAL,
            )
            for row in rows
        ]

    async def count(self, filter: DocumentFilter, user: UserId | None) -> int:
        statement = select(func.count()).select_from(t.documents).where(*_criteria(user, filter))
        return int((await self._tx.read(statement)).scalar_one())

    async def matching_ids(
        self,
        filter: DocumentFilter,
        user: UserId | None,
        among: Collection[DocumentId],
        *,
        with_trash: bool = False,
    ) -> set[DocumentId]:
        if not among:
            return set()
        statement = select(t.documents.c.id).where(
            among_ids(t.documents.c.id, among), *_criteria(user, filter, with_trash=with_trash)
        )
        return {DocumentId(id) for id in (await self._tx.read(statement)).scalars()}

    async def count_grouped(
        self, filter: DocumentFilter, user: UserId | None, by: FacetBy
    ) -> dict[UUID | date | None, int]:
        documents = t.documents
        column = {
            FacetBy.CONTACT: documents.c.contact_id,
            FacetBy.DOCUMENT_TYPE: documents.c.document_type_id,
            FacetBy.TOPIC: documents.c.topic_id,
            FacetBy.DOCUMENT_DATE: documents.c.document_date,
        }[by]
        statement = (
            select(column.label("key"), func.count().label("documents"))
            .where(*_criteria(user, filter))
            .group_by(column)
        )
        rows = (await self._tx.read(statement)).all()
        return {row.key: int(row.documents) for row in rows}

    async def sum_fields(
        self, filter: DocumentFilter, user: UserId | None, fields: Collection[FieldId]
    ) -> list[FieldSum]:
        # Added up here, not by SQL `SUM`: SQLite holds the decimals as text and would add them
        # as floating point numbers.
        values = t.document_fields
        statement = select(
            values.c.field_id, values.c.value_currency, values.c.value_decimal
        ).where(
            values.c.field_id.in_(list(fields)),
            values.c.value_decimal.is_not(None),
            values.c.document_id.in_(select(t.documents.c.id).where(*_criteria(user, filter))),
        )
        return add_up(
            (FieldId(row.field_id), row.value_currency, row.value_decimal)
            for row in (await self._tx.read(statement)).all()
        )

    async def count_by(self, by: CountBy, user: UserId | None) -> dict[UUID, int]:
        documents = t.documents
        criteria = _criteria(user)
        column: ColumnElement[Any]
        source: FromClause = documents

        def joined(table: Table) -> FromClause:
            return table.join(documents, documents.c.id == table.c.document_id)

        match by:
            case CountBy.CONTACT:
                column = documents.c.contact_id
            case CountBy.DOCUMENT_TYPE:
                column = documents.c.document_type_id
            case CountBy.TOPIC:
                column = documents.c.topic_id
            case CountBy.TAG:
                column = t.document_tags.c.tag_id
                source = joined(t.document_tags)
            case CountBy.FIELD:
                column = t.document_fields.c.field_id
                source = joined(t.document_fields)
        if source is documents:  # a document may have no contact, type or topic
            criteria.append(column.is_not(None))
        statement = (
            select(column.label("key"), func.count().label("documents"))
            .select_from(source)
            .where(*criteria)
            .group_by(column)
        )
        rows = (await self._tx.read(statement)).all()
        return {row.key: int(row.documents) for row in rows}

    async def count_tagged(
        self,
        sets: Mapping[UUID, Collection[TagId]],
        user: UserId | None,
        filter: DocumentFilter | None = None,
    ) -> dict[UUID, int]:
        """One query per `KEYS_PER_QUERY` keys: each a count of the distinct documents among the
        rows of the key's tags."""
        documents, tags = t.documents, t.document_tags
        criteria = _criteria(user, filter)
        keys = list(sets)
        counts: dict[UUID, int] = {}
        for batch in chunks(keys):
            columns = [
                func.count(
                    distinct(case((tags.c.tag_id.in_(sorted(sets[key])), tags.c.document_id)))
                ).label(f"key_{number}")
                for number, key in enumerate(batch)
            ]
            statement = (
                select(*columns)
                .select_from(tags.join(documents, documents.c.id == tags.c.document_id))
                .where(*criteria)
            )
            row = (await self._tx.read(statement)).one()
            counts.update(
                (key, int(row[number])) for number, key in enumerate(batch) if row[number]
            )
        return counts

    async def _query(
        self,
        user: UserId | None,
        filter: DocumentFilter,
        *,
        order: DocumentOrder,
        after: DocumentPosition | None,
        limit: int,
        offset: int = 0,
    ) -> list[Document]:
        statement = await self._listed(
            select(t.documents), user, filter, order=order, after=after, limit=limit, offset=offset
        )
        return await self._entities((await self._tx.read(statement)).all())

    async def _listed(
        self,
        statement: Select[Any],
        user: UserId | None,
        filter: DocumentFilter,
        *,
        order: DocumentOrder,
        after: DocumentPosition | None = None,
        limit: int,
        offset: int = 0,
    ) -> Select[Any]:
        """`statement` on the documents table for the documents of a list, in its order."""
        numeric = False
        if order.key is SortKey.FIELD:
            definitions = t.field_definitions
            kind = (
                await self._tx.read(
                    select(definitions.c.data_type).where(definitions.c.id == order.field)
                )
            ).scalar_one_or_none()
            numeric = kind in {FieldType.NUMBER, FieldType.AMOUNT}
        sorting, behind = _sorting(order, after, numeric=numeric)
        criteria = _criteria(user, filter)
        if behind is not None:
            criteria.append(behind)
        return statement.where(*criteria).order_by(*sorting).offset(offset).limit(limit)

    async def count_all(self) -> int:
        statement = select(func.count()).select_from(t.documents).where(_IN_USE)
        return int((await self._tx.read(statement)).scalar_one())

    async def count_confirmed(self, *, after: datetime | None = None) -> int:
        decided = (t.documents.c.confirmed_at, t.documents.c.space_confirmed_at)
        if after is None:
            criterion = or_(*(column.is_not(None) for column in decided))
        else:
            criterion = or_(*(column > after for column in decided))
        statement = select(func.count()).select_from(t.documents).where(criterion, _IN_USE)
        return int((await self._tx.read(statement)).scalar_one())

    async def confirmed_labels(self, reader: UserId) -> KnownLabels:
        documents, tags = t.documents, t.document_tags
        confirmed = and_(documents.c.confirmed_at.is_not(None), _IN_USE)
        readable = visible_to(reader)

        async def values(column: ColumnElement[Any], source: FromClause) -> list[UUID]:
            statement = (
                select(column)
                .select_from(source)
                .where(confirmed, readable, column.is_not(None))
                .distinct()
            )
            return [row[0] for row in await self._tx.read(statement)]

        tagged = documents.join(tags, tags.c.document_id == documents.c.id)
        spaces = t.spaces
        placed = documents.join(spaces, spaces.c.id == documents.c.space_id)
        own = await self._tx.read(select(spaces.c.id).where(spaces.c.personal_of == reader))
        reader_space = own.scalar_one_or_none()
        decided = (
            await self._tx.read(
                select(documents.c.space_id, spaces.c.personal_of, documents.c.uploaded_by)
                .select_from(placed)
                .where(confirmed, documents.c.space_confirmed_at.is_not(None), readable)
                .distinct()
            )
        ).all()
        return KnownLabels(
            spaces=frozenset(
                known_space(
                    SpaceId(row.space_id),
                    None if row.personal_of is None else UserId(row.personal_of),
                    None if row.uploaded_by is None else UserId(row.uploaded_by),
                    None if reader_space is None else SpaceId(reader_space),
                )
                for row in decided
            ),
            contacts=frozenset(map(ContactId, await values(documents.c.contact_id, documents))),
            document_types=frozenset(
                map(DocumentTypeId, await values(documents.c.document_type_id, documents))
            ),
            tags=frozenset(map(TagId, await values(tags.c.tag_id, tagged))),
            topics=frozenset(map(TagId, await values(documents.c.topic_id, documents))),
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
        documents = t.documents
        criteria: list[ColumnElement[bool]] = []
        if uploaded_by is not None:
            criteria.append(documents.c.uploaded_by == uploaded_by)
        if space is not None:
            criteria.append(documents.c.space_id == space)
        if contact is not None:
            criteria.append(documents.c.contact_id == contact)
        if document_type is not None:
            criteria.append(documents.c.document_type_id == document_type)
        if topic is not None:
            criteria.append(documents.c.topic_id == topic)
        if tag is not None:
            tags = t.document_tags
            criteria.append(
                documents.c.id.in_(select(tags.c.document_id).where(tags.c.tag_id == tag))
            )
        if field is not None:
            values = t.document_fields
            criteria.append(
                documents.c.id.in_(select(values.c.document_id).where(values.c.field_id == field))
            )
        if sha256 is not None:
            criteria.append(documents.c.sha256 == sha256.hex)
        if not criteria:
            raise ValueError("exists needs at least one criterion")
        found = await self._tx.read(select(documents.c.id).where(*criteria).limit(1))
        return found.first() is not None

    async def _load(
        self, where: ColumnElement[bool], *, trash: bool | None = False
    ) -> list[Document]:
        """The documents that meet `where`: those in use (`trash` False, what every lookup
        sees unless it asks), those in the trash (True) or both (None)."""
        kept = {False: _IN_USE, True: _IN_TRASH, None: true()}[trash]
        rows = (await self._tx.read(select(self.table).where(where, kept))).all()
        return await self._entities(rows)

    async def _entities(self, rows: Sequence[Row[Any]]) -> list[Document]:
        ids = [row.id for row in rows]
        tags = await self._children(t.document_tags, "document_id", ids)
        fields = await self._children(t.document_fields, "document_id", ids)
        return [
            Document(
                id=DocumentId(row.id),
                uploaded_by=None if row.uploaded_by is None else UserId(row.uploaded_by),
                space_id=SpaceId(row.space_id),
                sha256=Sha256(row.sha256),
                title=row.title,
                original_filename=row.original_filename,
                media_type=row.media_type,
                contact_id=None if row.contact_id is None else ContactId(row.contact_id),
                document_type_id=(
                    None if row.document_type_id is None else DocumentTypeId(row.document_type_id)
                ),
                topic_id=None if row.topic_id is None else TagId(row.topic_id),
                tag_ids={TagId(tag.tag_id) for tag in tags[row.id]},
                fields={FieldId(value.field_id): _field_value(value) for value in fields[row.id]},
                document_date=row.document_date,
                channel=Channel(row.channel),
                lane=None if row.lane is None else Lane(row.lane),
                first_lane=None if row.first_lane is None else Lane(row.first_lane),
                page_count=row.page_count,
                confirmed_at=row.confirmed_at,
                space_confirmed_at=row.space_confirmed_at,
                new_at=row.new_at,
                trash=_trash(row),
                reviews=_reviews(row.reviews),
                resubmission=_resubmission(row),
                retention=_retention(row),
                hidden=_hidden(row),
                processing=Processing(
                    status=ProcessingStatus(row.processing_status),
                    run=row.processing_run,
                    nodes={
                        Node(node): _node_state(state)
                        for node, state in row.processing_nodes.items()
                    },
                    vision=row.processing_vision,
                    vision_by_setting=row.processing_vision_by_setting,
                    new_version=row.processing_new_version,
                    baseline=row.processing_baseline,
                    decided=row.processing_decided,
                ),
                created_at=row.created_at,
                updated_at=row.updated_at,
                version=row.version,
            )
            for row in rows
        ]

    def _values(self, entity: Document) -> Values:
        processing = entity.processing
        return {
            "id": entity.id,
            "uploaded_by": entity.uploaded_by,
            "space_id": entity.space_id,
            "sha256": entity.sha256.hex,
            "title": entity.title,
            "title_key": sort_key(entity.title),
            "original_filename": entity.original_filename,
            "media_type": entity.media_type,
            "contact_id": entity.contact_id,
            "document_type_id": entity.document_type_id,
            "topic_id": entity.topic_id,
            "document_date": entity.document_date,
            "channel": entity.channel.value,
            "lane": None if entity.lane is None else entity.lane.value,
            "first_lane": None if entity.first_lane is None else entity.first_lane.value,
            "page_count": entity.page_count,
            "confirmed_at": entity.confirmed_at,
            "space_confirmed_at": entity.space_confirmed_at,
            "new_at": entity.new_at,
            "processing_status": processing.status.value,
            "processing_run": processing.run,
            "processing_nodes": {
                node.value: _node_json(state) for node, state in processing.nodes.items()
            },
            "processing_vision": processing.vision,
            "processing_vision_by_setting": processing.vision_by_setting,
            "processing_new_version": processing.new_version,
            "processing_baseline": processing.baseline,
            "processing_decided": processing.decided,
            **_trash_values(entity.trash),
            "reviews": reviews_to_json(entity.reviews),
            **_resubmission_values(entity.resubmission),
            **_retention_values(entity.retention),
            **_hidden_values(entity.hidden),
            "created_at": entity.created_at,
            "updated_at": entity.updated_at,
            "version": entity.version,
        }

    async def _write_children(self, entity: Document) -> None:
        await self._insert_many(
            t.document_tags,
            [{"document_id": entity.id, "tag_id": tag_id} for tag_id in entity.tag_ids],
        )
        await self._insert_many(
            t.document_fields,
            [
                {"document_id": entity.id, "field_id": field_id, **_value_columns(value)}
                for field_id, value in entity.fields.items()
            ],
        )
        await self._insert_many(
            t.document_questions,
            [
                {"document_id": entity.id, "question": question.value}
                for question in questions(entity)
            ],
        )

    async def _delete_children(self, id: UUID) -> None:
        for table in (t.document_tags, t.document_fields, t.document_questions):
            await self._tx.write(delete(table).where(table.c.document_id == id))


_IN_USE = t.documents.c.trashed_at.is_(None)
_DATE_COLUMNS = {
    DateColumn.DOCUMENT_DATE: t.documents.c.document_date,
    DateColumn.RESUBMISSION: t.documents.c.resubmission_on,
    DateColumn.RETENTION: t.documents.c.retain_until,
}
_IN_TRASH = t.documents.c.trashed_at.is_not(None)


def _reviews(value: list[dict[str, Any]] | None) -> tuple[RuleReview, ...]:
    """The reviews as stored, each with its reason as `read_reason` reads it."""
    return reviews_from_json(
        [{**item, "reason": reason_column(read_reason(item.get("reason")))} for item in value or ()]
    )


def _trash(row: Row[Any]) -> Trash | None:
    if row.trashed_at is None:
        return None
    return Trash(
        at=row.trashed_at,
        by=None if row.trashed_by is None else UserId(row.trashed_by),
        reason=TrashReason(row.trash_reason),
        detail=row.trash_detail or {},
    )


def _trash_values(trash: Trash | None) -> Values:
    if trash is None:
        return {"trashed_at": None, "trashed_by": None, "trash_reason": None, "trash_detail": None}
    return {
        "trashed_at": trash.at,
        "trashed_by": trash.by,
        "trash_reason": trash.reason.value,
        "trash_detail": trash.detail or None,
    }


def _resubmission(row: Row[Any]) -> Resubmission | None:
    if row.resubmission_on is None:
        return None
    return Resubmission(
        day=row.resubmission_on,
        note=row.resubmission_note or "",
        at=row.resubmission_at,
        by=None if row.resubmission_by is None else UserId(row.resubmission_by),
        rule_id=None if row.resubmission_rule_id is None else RuleId(row.resubmission_rule_id),
    )


def _resubmission_values(resubmission: Resubmission | None) -> Values:
    if resubmission is None:
        return dict.fromkeys(
            (
                "resubmission_on",
                "resubmission_note",
                "resubmission_at",
                "resubmission_by",
                "resubmission_rule_id",
            )
        )
    return {
        "resubmission_on": resubmission.day,
        "resubmission_note": resubmission.note or None,
        "resubmission_at": resubmission.at,
        "resubmission_by": resubmission.by,
        "resubmission_rule_id": resubmission.rule_id,
    }


def _retention(row: Row[Any]) -> Retention | None:
    if row.retain_until is None:
        return None
    return Retention(
        until=row.retain_until,
        origin=RetentionOrigin(row.retention_origin),
        source_id=row.retention_source_id,
        by=None if row.retention_by is None else UserId(row.retention_by),
        at=row.retention_at,
    )


def _retention_values(retention: Retention | None) -> Values:
    if retention is None:
        return dict.fromkeys(
            (
                "retain_until",
                "retention_origin",
                "retention_source_id",
                "retention_by",
                "retention_at",
            )
        )
    return {
        "retain_until": retention.until,
        "retention_origin": retention.origin.value,
        "retention_source_id": retention.source_id,
        "retention_by": retention.by,
        "retention_at": retention.at,
    }


def _hidden(row: Row[Any]) -> Hidden | None:
    if row.hidden_at is None:
        return None
    return Hidden(
        at=row.hidden_at,
        by=None if row.hidden_by is None else UserId(row.hidden_by),
        rule_id=None if row.hidden_rule_id is None else RuleId(row.hidden_rule_id),
        rule_version=row.hidden_rule_version,
    )


def _hidden_values(hidden: Hidden | None) -> Values:
    if hidden is None:
        return dict.fromkeys(("hidden_at", "hidden_by", "hidden_rule_id", "hidden_rule_version"))
    return {
        "hidden_at": hidden.at,
        "hidden_by": hidden.by,
        "hidden_rule_id": hidden.rule_id,
        "hidden_rule_version": hidden.rule_version,
    }


_EMPTY_VALUE: Values = {
    "value_text": None,
    "value_decimal": None,
    "value_currency": None,
    "value_date": None,
    "value_date_end": None,
    "value_boolean": None,
}


def _value_columns(value: FieldValue) -> Values:
    """The columns of `document_fields` that hold a field value."""
    match value:
        case bool():
            columns: Values = {"kind": ValueKind.BOOLEAN, "value_boolean": value}
        case Money(amount=amount, currency=currency):
            columns = {"kind": ValueKind.MONEY, "value_decimal": amount, "value_currency": currency}
        case Decimal():
            columns = {"kind": ValueKind.DECIMAL, "value_decimal": value}
        case Url(value=url):
            columns = {"kind": ValueKind.URL, "value_text": url}
        case str():
            columns = {"kind": ValueKind.TEXT, "value_text": value}
        case Period(start=start, end=end):
            columns = {"kind": ValueKind.PERIOD, "value_date": start, "value_date_end": end}
        case date():  # datetime is no field value
            columns = {"kind": ValueKind.DATE, "value_date": value}
    return {**_EMPTY_VALUE, **columns}


def _field_value(row: Row[Any]) -> FieldValue:
    match row.kind:
        case ValueKind.BOOLEAN:
            return bool(row.value_boolean)
        case ValueKind.MONEY:
            return Money(row.value_decimal, row.value_currency)
        case ValueKind.DECIMAL:
            return row.value_decimal  # type: ignore[no-any-return]
        case ValueKind.URL:
            return Url(row.value_text)
        case ValueKind.TEXT:
            return row.value_text  # type: ignore[no-any-return]
        case ValueKind.DATE:
            return row.value_date  # type: ignore[no-any-return]
        case ValueKind.PERIOD:
            return Period(row.value_date, row.value_date_end)
    raise ValueError(f"unknown field value kind {row.kind!r}")


class SqlProcessingLog(ProcessingLog):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def append(self, run: NodeRun) -> None:
        result = run.result
        await self._tx.write(
            insert(t.processing_log).values(
                document_id=run.document_id,
                node=run.node.value,
                run=run.run,
                outcome=result.outcome.value,
                reason=result.reason,
                reasons=reasons_to_json(result.reasons),
                confidence=result.confidence,
                model_version=result.model_version,
                input=result.input,
                output=result.output,
                pipeline_version=run.pipeline_version,
                started_at=run.started_at,
                duration_us=run.duration // MICROSECOND,
            )
        )

    async def list_for(self, document: DocumentId) -> list[NodeRun]:
        log = t.processing_log
        rows = await self._tx.read(
            select(log).where(log.c.document_id == document).order_by(log.c.seq)
        )
        return [_node_run(row) for row in rows]

    async def newest(self, model_version: str, *, limit: int) -> list[NodeRun]:
        log = t.processing_log
        rows = await self._tx.read(
            select(log)
            .where(log.c.model_version == model_version)
            .order_by(log.c.seq.desc())
            .limit(limit)
        )
        return [_node_run(row) for row in rows]


def _node_run(row: Row[Any]) -> NodeRun:
    return NodeRun(
        document_id=DocumentId(row.document_id),
        node=Node(row.node),
        run=row.run,
        result=NodeResult(
            outcome=Outcome(row.outcome),
            reasons=stored_reasons(row.reasons, row.reason),
            confidence=row.confidence,
            model_version=row.model_version,
            input=row.input,
            output=row.output,
        ),
        pipeline_version=row.pipeline_version,
        started_at=row.started_at,
        duration=row.duration_us * MICROSECOND,
    )


def _node_json(state: NodeState) -> dict[str, Any]:
    data: dict[str, Any] = {
        "status": state.status.value,
        "outcome": None if state.outcome is None else state.outcome.value,
        "started_at": _iso(state.started_at),
        "finished_at": _iso(state.finished_at),
    }
    if state.deadline is not None:
        data["deadline"] = _iso(state.deadline)
    if state.open_fields:
        data["open_fields"] = list(state.open_fields)
    return data


def _node_state(data: dict[str, Any]) -> NodeState:
    outcome = data.get("outcome")
    return NodeState(
        status=NodeStatus(data["status"]),
        outcome=None if outcome is None else Outcome(outcome),
        started_at=_from_iso(data.get("started_at")),
        finished_at=_from_iso(data.get("finished_at")),
        deadline=_from_iso(data.get("deadline")),
        open_fields=tuple(data.get("open_fields", ())),
    )


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _from_iso(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def _criteria(
    user: UserId | None, filter: DocumentFilter | None = None, *, with_trash: bool = False
) -> list[ColumnElement[bool]]:
    """What a document must meet: one `user` may read (None: any) that matches `filter`, not in
    the trash unless `with_trash`; the same for every query and count of documents."""
    return [
        *([] if with_trash else [_IN_USE]),
        *([] if user is None else [visible_to(user)]),
        *([] if filter is None else _matching(filter, user)),
    ]


def _matching(filter: DocumentFilter, user: UserId | None) -> list[ColumnElement[bool]]:
    """The criteria of `filter` on the documents table; `user`: whose documents a relation of a
    condition may refer to (None: anyone's). ValueError for conditions, `expired` or `resubmitted`
    the core did not prepare: never asked without them."""
    if (
        filter.conditions is not None
        or filter.expired is not None
        or filter.resubmitted is not None
    ):
        raise ValueError("the core prepares a filter's conditions before it asks")
    criteria = [
        *_of_ids(filter),
        *_of_master_data(filter),
        *_of_tags(filter),
        *_of_groups(filter),
        *_of_states(filter),
        *_of_days(filter),
        *_of_values(filter),
    ]
    if filter.checks is not None:
        criteria.append(checks_criterion(filter.checks, user, lambda inner: _matching(inner, user)))
    return criteria


def _of_ids(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """The documents by their ids, or the ends of them."""
    if filter.ids is None:
        return []
    id_ = t.documents.c.id
    # The id as 32 hex digits on both databases.
    hex = func.replace(cast(id_, String), "-", "")
    whole = [UUID(hex=reference) for reference in filter.ids if len(reference) == 32]
    ends = [hex.like(f"%{reference}") for reference in sorted(filter.ids) if len(reference) < 32]
    return [or_(id_.in_(sorted(whole)), *ends)]


def _of_master_data(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """The contact, the document type, the topic and the space."""
    documents, without = t.documents, filter.without
    criteria = [
        *_one_of(
            documents.c.contact_id, filter.contacts, Without.CONTACT in without, filter.not_contacts
        ),
        *_one_of(
            documents.c.document_type_id,
            filter.document_types,
            Without.DOCUMENT_TYPE in without,
            filter.not_document_types,
        ),
        *_one_of(documents.c.topic_id, filter.topics, Without.TOPIC in without, filter.not_topics),
    ]
    if filter.not_spaces:
        criteria.append(documents.c.space_id.not_in(sorted(filter.not_spaces)))
    if filter.spaces is not None:
        criteria.append(documents.c.space_id.in_(sorted(filter.spaces)))
    return criteria


def _of_tags(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """One tag of each set, or none at all with `Without.TAGS`; none of `not_tags`."""
    id_, tags = t.documents.c.id, t.document_tags

    def tagged(chosen: Collection[TagId]) -> Select[Any]:
        return select(tags.c.document_id).where(tags.c.tag_id.in_(sorted(chosen)))

    criteria: list[ColumnElement[bool]] = []
    if filter.not_tags:
        criteria.append(id_.not_in(tagged(filter.not_tags)))
    held = [id_.in_(tagged(tag_set)) for tag_set in filter.tags]
    if Without.TAGS not in filter.without:
        return [*criteria, *held]
    untagged = id_.not_in(select(tags.c.document_id))
    return [*criteria, or_(and_(*held), untagged) if held else untagged]


def _of_groups(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """The groups the contact and the document type are in."""
    documents = t.documents
    criteria: list[ColumnElement[bool]] = []
    for column, chosen, excluded, owner in (
        (
            documents.c.contact_id,
            filter.contact_groups,
            filter.not_contact_groups,
            t.contact_groups.c.contact_id,
        ),
        (
            documents.c.document_type_id,
            filter.document_type_groups,
            filter.not_document_type_groups,
            t.document_type_groups.c.document_type_id,
        ),
    ):
        group = owner.table.c.tag_id
        for group_set in chosen:
            criteria.append(column.in_(select(owner).where(group.in_(sorted(group_set)))))
        if excluded:
            outside = column.not_in(select(owner).where(group.in_(sorted(excluded))))
            criteria.append(or_(column.is_(None), outside))
    return criteria


def _of_states(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """What stands of a document: confirmed, dated, labelled, its lane, open in an inbox,
    hidden."""
    documents = t.documents
    criteria: list[ColumnElement[bool]] = []
    if filter.confirmed is not None:
        criteria.append(_present(documents.c.confirmed_at, filter.confirmed))
    if filter.dated:
        criteria += [
            documents.c.contact_id.is_not(None),
            documents.c.document_type_id.is_not(None),
            documents.c.document_date.is_not(None),
        ]
    if filter.labelled is not None:
        labelled = or_(
            documents.c.confirmed_at.is_not(None), documents.c.space_confirmed_at.is_not(None)
        )
        criteria.append(labelled if filter.labelled else not_(labelled))
    if filter.lanes is not None:
        lanes = [documents.c.lane.in_([lane.value for lane in filter.lanes if lane is not None])]
        if None in filter.lanes:
            lanes.append(documents.c.lane.is_(None))
        criteria.append(or_(*lanes))
    if filter.inbox is not None:
        in_inbox = _open_in_inbox(filter.inbox)
        criteria.append(in_inbox if filter.inbox.open else not_(in_inbox))
    if filter.hidden is not None:
        criteria.append(_present(documents.c.hidden_at, filter.hidden))
    return criteria


def _present(column: ColumnElement[Any], wanted: bool) -> ColumnElement[bool]:
    """Whether `column` has a value, or (not `wanted`) none."""
    return column.is_not(None) if wanted else column.is_(None)


def _of_days(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """The document date, the end of the retention and the resubmission."""
    documents = t.documents
    criteria: list[ColumnElement[bool]] = []
    if (dates := filter.document_dates) is not None:
        criteria.append(documents.c.document_date.between(dates.start, dates.end))
    if filter.expiry is not None:
        until = documents.c.retain_until
        expired = and_(until.is_not(None), until <= filter.expiry.day)
        criteria.append(expired if filter.expiry.expired else not_(expired))
    if filter.resubmission is not None:
        seen = [documents.c.resubmission_on.is_not(None)]
        if filter.resubmission.spaces is not None:
            seen.append(documents.c.space_id.in_(sorted(filter.resubmission.spaces)))
        criteria.append(and_(*seen) if filter.resubmission.set else not_(and_(*seen)))
    return criteria


def _of_values(filter: DocumentFilter) -> list[ColumnElement[bool]]:
    """The facts found on a document and the value of a field."""
    id_, facts, fields = t.documents.c.id, t.document_facts, t.document_fields
    criteria: list[ColumnElement[bool]] = []
    for criterion in filter.facts:
        wanted = [t.fact_counts, facts.c.kind == criterion.kind.value]
        if criterion.value is not None:
            wanted.append(facts.c.value == criterion.value)
        criteria.append(id_.in_(select(facts.c.document_id).where(*wanted)))
    if filter.field is not None:
        wanted = [fields.c.field_id == filter.field]
        if (days := filter.field_values) is not None:
            # A date is its day: its end is its start.
            wanted += [
                fields.c.kind.in_([ValueKind.DATE.value, ValueKind.PERIOD.value]),
                fields.c.value_date <= days.end,
                func.coalesce(fields.c.value_date_end, fields.c.value_date) >= days.start,
            ]
        criteria.append(id_.in_(select(fields.c.document_id).where(*wanted)))
    return criteria


def _one_of(
    column: ColumnElement[Any],
    chosen: frozenset[UUID] | None,
    without: bool,
    excluded: frozenset[UUID],
) -> list[ColumnElement[bool]]:
    """The criteria on a column of one value: one of `chosen` (None: any), or none with
    `without`; never one of `excluded` (a document without one stays)."""
    criteria: list[ColumnElement[bool]] = []
    if chosen is not None:
        one = column.in_(sorted(chosen))
        criteria.append(or_(one, column.is_(None)) if without else one)
    elif without:
        criteria.append(column.is_(None))
    if excluded:
        criteria.append(or_(column.is_(None), column.not_in(sorted(excluded))))
    return criteria


def _open_in_inbox(criterion: InboxCriterion) -> ColumnElement[bool]:
    """Whether the document stands open in the criterion's inbox (`inbox_tabs.open_tabs`), with a
    tab under it, on the documents table; without `everyone` only in the spaces the viewer edits.
    Never NULL: its negation holds for every other document."""
    documents, seen = t.documents, t.inbox_seen
    seen_since_new = (
        select(seen.c.document_id)
        .where(
            seen.c.document_id == documents.c.id,
            seen.c.user_id == criterion.viewer,
            seen.c.seen_at >= documents.c.new_at,
        )
        .exists()
    )
    tabs = open_tabs(not_(seen_since_new))
    # One tab alone is NULL for a document without a lane (in processing); all together are not.
    in_inbox = (
        or_(*tabs.values())
        if criterion.tab is None
        else func.coalesce(tabs[criterion.tab], false())
    )
    if criterion.everyone:
        return in_inbox
    edited = member_space_ids(criterion.viewer, SpaceRole.EDIT)
    return and_(in_inbox, documents.c.space_id.in_(edited))


def _sorting(
    order: DocumentOrder, after: DocumentPosition | None, *, numeric: bool = False
) -> tuple[list[ColumnElement[Any]], ColumnElement[bool] | None]:
    """The ORDER BY of `order`, and the criterion for the rows after `after` in it. Ties go
    by id; documents without a date (a value of the field, which is a number or an amount if
    `numeric`, else a date or a period) come last in both directions, so the criterion for a
    position with a value also takes every row without one."""
    documents = t.documents
    id_ = documents.c.id
    ascending = order.ascending

    def beyond(column: ColumnElement[Any], value: object) -> ColumnElement[bool]:
        return column > value if ascending else column < value

    def direction(column: ColumnElement[Any]) -> ColumnElement[Any]:
        return column.asc() if ascending else column.desc()

    def past(column: ColumnElement[Any], value: object, id: DocumentId) -> ColumnElement[bool]:
        return or_(beyond(column, value), and_(column == value, beyond(id_, id)))

    def of_each(
        column: ColumnElement[Any],
    ) -> tuple[list[ColumnElement[Any]], ColumnElement[bool] | None]:
        """By a column every document has a value in."""
        behind = None if after is None else past(column, after.value, after.id)
        return [direction(column), direction(id_)], behind

    def of_some(
        column: ColumnElement[Any], mark: object
    ) -> tuple[list[ColumnElement[Any]], ColumnElement[bool] | None]:
        """By a column a document may have no value in; `mark`: the value of `after`."""
        behind = None
        if after is not None and after.value is None:
            behind = and_(column.is_(None), beyond(id_, after.id))
        elif after is not None:
            behind = or_(past(column, mark, after.id), column.is_(None))
        return [column.is_(None).asc(), direction(column), direction(id_)], behind

    match order.key:
        case SortKey.ARRIVAL:
            return [direction(id_)], None if after is None else beyond(id_, after.id)
        case SortKey.CREATED:
            return of_each(documents.c.created_at)
        case SortKey.TITLE:
            return of_each(documents.c.title_key)
        case SortKey.DOCUMENT_DATE:
            return of_some(documents.c.document_date, None if after is None else after.value)
        case SortKey.FIELD:
            # The cursor's value as the database reads it: a tie compares equal.
            mark = None if after is None else _sort_value(order.field, after.id, numeric=numeric)
            return of_some(_sort_value(order.field, id_, numeric=numeric), mark)


def _sort_value(
    field: FieldId | None, document: ColumnElement[Any] | UUID, *, numeric: bool
) -> ColumnElement[Any]:
    """The value of `field` that a document sorts by: its day (a period's first) or its number
    (an amount's value, as a float on both databases)."""
    values = t.document_fields
    column: ColumnElement[Any] = (
        cast(values.c.value_decimal, Float) if numeric else values.c.value_date
    )
    return (
        select(column)
        .where(values.c.document_id == document, values.c.field_id == field)
        .scalar_subquery()
    )
