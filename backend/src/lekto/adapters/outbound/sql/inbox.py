"""The inbox in SQL: the seen marks (`inbox_seen`) and confirmations (`inbox_confirmations`),
and the inbox's queries. `domain.inbox.inbox_state` is written here once more, as conditions on
the documents joined with the viewer's mark and the document's confirmation. Under the open
tabs the documents are joined with their questions as well (`document_questions`): a document
under review is listed once per question, and every entry is sorted by its group
(`domain.inbox.InboxGroup`) first."""

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    FromClause,
    Row,
    Select,
    and_,
    case,
    delete,
    false,
    func,
    or_,
    select,
)

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.documents import SqlDocumentRepository
from lekto.adapters.outbound.sql.purging import delete_in_batches
from lekto.adapters.outbound.sql.repositories import KEYS_PER_QUERY, via_columns
from lekto.adapters.outbound.sql.spaces import member_space_ids
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.inbox import Confirmation, InboxGroup, InboxTab
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.spaces import SpaceRole
from lekto.core.ports.repository import InboxEntry, InboxPosition, InboxRepository

_documents, _seen, _confirmations = t.documents, t.inbox_seen, t.inbox_confirmations
_questions = t.document_questions


class SqlInboxRepository(InboxRepository):
    def __init__(self, transaction: Transaction, documents: SqlDocumentRepository) -> None:
        self._tx = transaction
        self._documents = documents  # reads the documents of the rows

    async def query(
        self,
        viewer: UserId,
        *,
        editor: UserId | None,
        tab: InboxTab | None,
        since: datetime,
        after: InboxPosition | None = None,
        limit: int,
        grouped: bool = False,
    ) -> list[InboxEntry]:
        wanted = _open() if tab is None else _conditions(since)[tab]
        criteria = [wanted, *_whose(editor)]
        id_ = _documents.c.id
        if tab is InboxTab.DONE:  # by when they left, newest first, ties by id
            statement = _entry_rows(viewer)
            left = _left_at()
            order = [left.desc(), id_.desc()]
            if after is not None:
                assert after.left_at is not None, "a position under done names when it left"
                criteria.append(
                    or_(left < after.left_at, and_(left == after.left_at, id_ < after.id))
                )
        elif grouped:  # once in each group, by group, then newest first
            statement = _grouped_rows(viewer)
            rank = _rank()
            order = [rank.asc(), id_.desc()]
            if after is not None:
                assert after.group is not None, "a grouped position names its group"
                at = after.group.rank
                criteria.append(or_(rank > at, and_(rank == at, id_ < after.id)))
        else:
            statement = _entry_rows(viewer)
            order = [id_.desc()]
            if after is not None:
                criteria.append(id_ < after.id)
        rows = (await self._tx.read(statement.where(*criteria).order_by(*order).limit(limit))).all()
        return await self._entries(rows)

    async def entry(self, viewer: UserId, document: DocumentId) -> InboxEntry | None:
        rows = (
            await self._tx.read(
                _entry_rows(viewer).where(_documents.c.id == document, *_whose(None))
            )
        ).all()
        found = await self._entries(rows)
        return found[0] if found else None

    async def _entries(self, rows: Sequence[Row[Any]]) -> list[InboxEntry]:
        documents = await self._documents._entities(rows)
        return [
            InboxEntry(
                document,
                row.inbox_seen_at,
                None
                if row.inbox_confirmed_by is None
                else Confirmation(
                    UserId(row.inbox_confirmed_by),
                    row.inbox_confirmed_at,
                    ViaToken.stored(row.inbox_confirmed_via_id, row.inbox_confirmed_via_name),
                ),
                bool(row.inbox_seen_silent),
                ViaToken.stored(row.inbox_seen_via_id, row.inbox_seen_via_name),
                None if (group := row._mapping.get("inbox_group")) is None else InboxGroup(group),
            )
            for document, row in zip(documents, rows, strict=True)
        ]

    async def count(
        self, viewer: UserId, *, editor: UserId | None, since: datetime
    ) -> dict[InboxTab, int]:
        conditions = _conditions(since)
        statement = (
            select(
                *(
                    func.count(case((condition, 1))).label(tab.value)
                    for tab, condition in conditions.items()
                )
            )
            .select_from(_joined(viewer))
            .where(or_(*conditions.values()), *_whose(editor))
        )
        row = (await self._tx.read(statement)).one()
        return {tab: int(row._mapping[tab.value]) for tab in conditions}

    async def count_groups(self, viewer: UserId, *, editor: UserId | None) -> dict[InboxGroup, int]:
        group = _group()
        statement = (
            select(group.label("inbox_group"), func.count().label("entries"))
            .select_from(_with_questions(viewer))
            .where(_open(), *_whose(editor))
            .group_by(group)
        )
        counts = dict.fromkeys(InboxGroup, 0)
        for row in await self._tx.read(statement):
            counts[InboxGroup(row.inbox_group)] = int(row.entries)
        return counts

    async def seen(
        self, viewer: UserId, documents: Collection[DocumentId]
    ) -> dict[DocumentId, datetime]:
        ids = sorted(set(documents))
        found: dict[DocumentId, datetime] = {}
        for start in range(0, len(ids), KEYS_PER_QUERY):
            statement = select(_seen.c.document_id, _seen.c.seen_at).where(
                _seen.c.user_id == viewer,
                _seen.c.document_id.in_(ids[start : start + KEYS_PER_QUERY]),
            )
            found.update(
                (DocumentId(row.document_id), row.seen_at) for row in await self._tx.read(statement)
            )
        return found

    async def mark_seen(
        self,
        viewer: UserId,
        document: DocumentId,
        at: datetime,
        *,
        silent: bool = False,
        via: ViaToken | None = None,
    ) -> None:
        await self._mark([document], viewer, at, silent=silent, via=via)

    async def mark_all_seen(
        self, viewer: UserId, *, editor: UserId | None, at: datetime, via: ViaToken | None = None
    ) -> int:
        statement = (
            select(_documents.c.id).select_from(_joined(viewer)).where(_new(), *_whose(editor))
        )
        new = [DocumentId(row.id) for row in await self._tx.read(statement)]
        for start in range(0, len(new), KEYS_PER_QUERY):
            await self._mark(new[start : start + KEYS_PER_QUERY], viewer, at, via=via)
        return len(new)

    async def unmark_seen(self, viewer: UserId, document: DocumentId) -> None:
        await self._tx.write(
            delete(_seen).where(_seen.c.user_id == viewer, _seen.c.document_id == document)
        )

    async def record_confirmation(self, document: DocumentId, confirmation: Confirmation) -> None:
        statement = self._tx.database.insert(_confirmations).values(
            document_id=document,
            confirmed_by=confirmation.by,
            confirmed_at=confirmation.at,
            **via_columns(confirmation.via),
        )
        await self._tx.write(
            statement.on_conflict_do_update(
                index_elements=[_confirmations.c.document_id],
                set_={
                    name: statement.excluded[name]
                    for name in ("confirmed_by", "confirmed_at", "via_token_id", "via_token_name")
                },
            )
        )

    async def purge(self, *, before: datetime) -> int:
        confirmations = await delete_in_batches(
            self._tx.write, _confirmations, _confirmations.c.confirmed_at < before
        )
        # A mark tells nothing once its document became new again after it, or is new for no
        # one: a later `new_at` is later still.
        telling_nothing = (
            select(_documents.c.id)
            .where(
                _documents.c.id == _seen.c.document_id,
                or_(_documents.c.new_at.is_(None), _documents.c.new_at > _seen.c.seen_at),
            )
            .exists()
        )
        marks = await delete_in_batches(
            self._tx.write, _seen, _seen.c.seen_at < before, telling_nothing
        )
        return confirmations + marks

    async def remove_for_user(self, user: UserId) -> int:
        result = await self._tx.write(delete(_seen).where(_seen.c.user_id == user))
        return int(result.rowcount)

    async def _mark(
        self,
        documents: list[DocumentId],
        viewer: UserId,
        at: datetime,
        *,
        silent: bool = False,
        via: ViaToken | None = None,
    ) -> None:
        """Upsert the marks of `viewer` on `documents` with `at`."""
        if not documents:
            return
        statement = self._tx.database.insert(_seen)
        statement = statement.on_conflict_do_update(
            index_elements=[_seen.c.user_id, _seen.c.document_id],
            set_={
                name: statement.excluded[name]
                for name in ("seen_at", "silent", "via_token_id", "via_token_name")
            },
        )
        await self._tx.write(
            statement,
            [
                {
                    "user_id": viewer,
                    "document_id": id,
                    "seen_at": at,
                    "silent": silent,
                    **via_columns(via),
                }
                for id in documents
            ],
        )


def _joined(viewer: UserId) -> FromClause:
    """The documents with the viewer's seen mark and their confirmation, where there is one."""
    return _documents.outerjoin(
        _seen, and_(_seen.c.document_id == _documents.c.id, _seen.c.user_id == viewer)
    ).outerjoin(_confirmations, _confirmations.c.document_id == _documents.c.id)


def _whose(editor: UserId | None) -> list[ColumnElement[bool]]:
    """The documents in use (not in the trash) in the spaces `editor` edits (None: every
    one)."""
    in_use = _documents.c.trashed_at.is_(None)
    if editor is None:
        return [in_use]
    return [in_use, _documents.c.space_id.in_(member_space_ids(editor, SpaceRole.EDIT))]


def _entry_rows(viewer: UserId) -> Select[Any]:
    """The documents with the viewer's seen mark and their confirmation, as entries read them."""
    return select(
        _documents,
        _seen.c.seen_at.label("inbox_seen_at"),
        _seen.c.silent.label("inbox_seen_silent"),
        _seen.c.via_token_id.label("inbox_seen_via_id"),
        _seen.c.via_token_name.label("inbox_seen_via_name"),
        _confirmations.c.confirmed_by.label("inbox_confirmed_by"),
        _confirmations.c.confirmed_at.label("inbox_confirmed_at"),
        _confirmations.c.via_token_id.label("inbox_confirmed_via_id"),
        _confirmations.c.via_token_name.label("inbox_confirmed_via_name"),
    ).select_from(_joined(viewer))


def _with_questions(viewer: UserId) -> FromClause:
    """`_joined` with the questions of the documents under review, one row for each."""
    return _joined(viewer).outerjoin(
        _questions, and_(_questions.c.document_id == _documents.c.id, _under_review())
    )


def _grouped_rows(viewer: UserId) -> Select[Any]:
    """The entries under the open tabs, each with its group (`domain.inbox.groups`)."""
    columns = _entry_rows(viewer).selected_columns
    return select(*columns, _group().label("inbox_group")).select_from(_with_questions(viewer))


def _group() -> ColumnElement[Any]:
    """The group of a row of `_with_questions` under the open tabs, by the document's lane: red,
    its question under review (other where a yellow document names none), processing, or new
    (green)."""
    lane = _documents.c.lane
    return case(
        (lane == Lane.RED.value, InboxGroup.INTERVENE.value),
        (lane == Lane.YELLOW.value, func.coalesce(_questions.c.question, InboxGroup.OTHER.value)),
        (lane.is_(None), InboxGroup.PROCESSING.value),
        (_reviewed(), InboxGroup.REVIEW.value),
        else_=InboxGroup.NEW.value,
    )


def _rank() -> ColumnElement[Any]:
    """The place of `_group` in the order of the groups (`InboxGroup.rank`)."""
    return case({group.value: group.rank for group in InboxGroup}, value=_group())


def _left_at() -> ColumnElement[Any]:
    """When a document under done left the inbox, on `_joined` (`domain.inbox.left_at`): the
    viewer's seen while it is new (under done, never a silent one), else its confirmation."""
    return case(
        (_documents.c.new_at.is_not(None), _seen.c.seen_at),
        else_=_confirmations.c.confirmed_at,
    )


def _reviewed() -> ColumnElement[bool]:
    """Green under a review a rule asked for (`Document.under_review`)."""
    return and_(_documents.c.lane == Lane.GREEN.value, _documents.c.reviews.is_not(None))


def _under_review() -> ColumnElement[bool]:
    """The tab review: yellow, or green under a review a rule asked for."""
    return or_(_documents.c.lane == Lane.YELLOW.value, _reviewed())


def _new() -> ColumnElement[bool]:
    """The tab new on `_joined`: green without a review, new, and not seen by the viewer since
    (`domain.inbox.is_unseen`)."""
    new_at, seen_at = _documents.c.new_at, _seen.c.seen_at
    return and_(
        _documents.c.lane == Lane.GREEN.value,
        _documents.c.reviews.is_(None),
        new_at.is_not(None),
        or_(seen_at.is_(None), seen_at < new_at),
    )


def _open_conditions() -> dict[InboxTab, ColumnElement[bool]]:
    """Each open tab as a condition on `_joined` (`domain.inbox.open_tab`)."""
    lane = _documents.c.lane
    return {
        InboxTab.NEW: _new(),
        InboxTab.REVIEW: _under_review(),
        InboxTab.INTERVENE: lane == Lane.RED.value,
        InboxTab.PROCESSING: lane.is_(None),
    }


def _open() -> ColumnElement[bool]:
    """Under any open tab."""
    return or_(*_open_conditions().values())


def _conditions(since: datetime) -> dict[InboxTab, ColumnElement[bool]]:
    """Each tab as a condition on `_joined` (`domain.inbox.inbox_state`); done from `since`."""
    lane, new_at, seen_at = _documents.c.lane, _documents.c.new_at, _seen.c.seen_at
    seen_since_new = and_(
        new_at.is_not(None), seen_at >= new_at, seen_at >= since, _seen.c.silent == false()
    )
    confirmed = and_(new_at.is_(None), _confirmations.c.confirmed_at >= since)
    done = and_(
        lane == Lane.GREEN.value, _documents.c.reviews.is_(None), or_(seen_since_new, confirmed)
    )
    return {**_open_conditions(), InboxTab.DONE: done}
