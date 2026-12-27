"""The in-memory inbox: the seen marks and confirmations on tables of the unit of work, and the
inbox's queries by `domain.inbox.inbox_state` (the rule the SQL adapter has in its query
language). Marks are written as the SQL adapter's upserts are: the last write wins, no version
is checked."""

from collections.abc import Collection, Iterator
from datetime import datetime
from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.database import (
    CONFIRMATIONS,
    DOCUMENTS,
    SEEN_MARKS,
    SPACES,
    USERS,
    ConfirmationRow,
    SeenMark,
    SeenRow,
    seen_row_id,
)
from lekto.adapters.outbound.memory.rows import _copy
from lekto.core.domain.documents import Document
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.inbox import (
    OPEN_TABS,
    Confirmation,
    InboxGroup,
    InboxState,
    InboxTab,
    groups,
    inbox_state,
    open_tab,
)
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.validation import require_utc
from lekto.core.ports.repository import InboxCriterion, InboxEntry, InboxPosition, InboxRepository

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork

type SeenKey = tuple[UserId, DocumentId]
type _Found = tuple[Document, InboxState, SeenMark | None, Confirmation | None]


class MemoryInboxRepository(InboxRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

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
        found = [
            (document, state, mark, confirmation)
            for document, state, mark, confirmation in self._states(viewer, editor, since)
            if (state.tab is not InboxTab.DONE if tab is None else state.tab is tab)
        ]
        grouped = grouped and tab is not InboxTab.DONE
        if tab is InboxTab.DONE:  # by when they left, newest first, ties by id
            found.sort(key=lambda item: (_left(item[1]), item[0].id), reverse=True)
        listed: list[tuple[_Found, InboxGroup | None]] = [(item, None) for item in found]
        if grouped:  # once in each group, by group, then newest first (the order `_states` gives)
            listed = [(item, group) for item in found for group in groups(item[0], item[1].tab)]
            listed.sort(key=lambda entry: _rank(entry[1]))
        entries: list[InboxEntry] = []
        for (document, state, mark, confirmation), group in listed:
            if after is not None and not _before(document, state, group, after, tab):
                continue
            entries.append(_entry(document, mark, confirmation, group))
            if len(entries) == limit:
                break
        return entries

    async def order(
        self, viewer: UserId, *, editor: UserId | None, limit: int
    ) -> list[tuple[DocumentId, InboxGroup]]:
        marks = self._marks()
        found = [
            (document.id, groups(document, tab)[0])
            for document in self._documents(editor)
            if (tab := open_tab(document, _at(marks.get((viewer, document.id))))) is not None
        ]
        found.sort(key=lambda place: place[0], reverse=True)  # newest first within a group
        found.sort(key=lambda place: place[1].rank)
        return found[:limit]

    async def entry(self, viewer: UserId, document: DocumentId) -> InboxEntry | None:
        self._uow._check_open()  # before a document that is not there says None
        row = self._uow._row(DOCUMENTS, document)
        if row is None or row.trash is not None:
            return None
        return _entry(
            row, self._marks().get((viewer, document)), self._confirmations().get(document)
        )

    async def count(
        self, viewer: UserId, *, editor: UserId | None, since: datetime
    ) -> dict[InboxTab, int]:
        counts = dict.fromkeys(InboxTab, 0)
        for _, state, _, _ in self._states(viewer, editor, since):
            counts[state.tab] += 1
        return counts

    async def count_groups(self, viewer: UserId, *, editor: UserId | None) -> dict[InboxGroup, int]:
        counts = dict.fromkeys(InboxGroup, 0)
        marks = self._marks()
        for document in self._documents(editor):
            tab = open_tab(document, _at(marks.get((viewer, document.id))))
            if tab is not None:
                for group in groups(document, tab):
                    counts[group] += 1
        return counts

    async def seen(
        self, viewer: UserId, documents: Collection[DocumentId]
    ) -> dict[DocumentId, datetime]:
        wanted = set(documents)
        return {
            document: mark.at
            for (user, document), mark in self._marks().items()
            if user == viewer and document in wanted
        }

    async def mark_seen(
        self,
        viewer: UserId,
        document: DocumentId,
        at: datetime,
        *,
        silent: bool = False,
        via: ViaToken | None = None,
    ) -> None:
        self._marks()  # the unit is open
        self._refer(document)
        if self._uow._row(USERS, viewer) is None:
            raise self._uow._violated(f"seen mark of a user that does not exist: {viewer}")
        mark = SeenMark(require_utc(at, "seen_at"), silent, via)
        id = seen_row_id(viewer, document)
        self._uow._write(SEEN_MARKS, id, SeenRow(id, viewer, document, mark))

    async def mark_all_seen(
        self, viewer: UserId, *, editor: UserId | None, at: datetime, via: ViaToken | None = None
    ) -> int:
        marks = self._marks()
        new = [
            document.id
            for document in self._documents(editor)
            if open_tab(document, _at(marks.get((viewer, document.id)))) is InboxTab.NEW
        ]
        for document in new:
            await self.mark_seen(viewer, document, at, via=via)
        return len(new)

    async def unmark_seen(self, viewer: UserId, document: DocumentId) -> None:
        self._marks()
        self._uow._write(SEEN_MARKS, seen_row_id(viewer, document), None)

    async def record_confirmation(self, document: DocumentId, confirmation: Confirmation) -> None:
        self._confirmations()
        self._refer(document)
        require_utc(confirmation.at, "confirmed_at")
        self._uow._write(CONFIRMATIONS, document, ConfirmationRow(document, confirmation))

    async def purge(self, *, before: datetime) -> int:
        removed = 0
        for document, confirmation in self._confirmations().items():
            if confirmation.at < before:
                self._uow._write(CONFIRMATIONS, document, None)
                removed += 1
        for key, mark in self._marks().items():
            row = self._uow._row(DOCUMENTS, key[1])
            at = mark.at
            if at < before and (row is None or row.new_at is None or row.new_at > at):
                self._uow._write(SEEN_MARKS, seen_row_id(*key), None)
                removed += 1
        return removed

    async def remove_for_user(self, user: UserId) -> int:
        keys = [key for key in self._marks() if key[0] == user]
        for key in keys:
            self._uow._write(SEEN_MARKS, seen_row_id(*key), None)
        return len(keys)

    def _states(
        self, viewer: UserId, editor: UserId | None, since: datetime
    ) -> Iterator[tuple[Document, InboxState, SeenMark | None, Confirmation | None]]:
        """The documents of `editor` that stand in `viewer`'s inbox, newest first, with where."""
        marks, confirmations = self._marks(), self._confirmations()
        for document in sorted(self._documents(editor), key=lambda row: row.id, reverse=True):
            mark = marks.get((viewer, document.id))
            confirmation = confirmations.get(document.id)
            state = inbox_state(
                document,
                viewer=viewer,
                seen_at=_at(mark),
                confirmation=confirmation,
                since=since,
                silent=mark is not None and mark.silent,
                seen_via=None if mark is None else mark.via,
            )
            if state is not None:
                yield document, state, mark, confirmation

    def open_for(self, criterion: InboxCriterion) -> set[DocumentId]:
        """The documents that stand open in the criterion's inbox (`domain.inbox.open_tab`),
        with a tab under it, for the document filter (`DocumentFilter.inbox`)."""
        marks = self._marks()
        viewer = criterion.viewer
        tabs = OPEN_TABS if criterion.tab is None else (criterion.tab,)
        return {
            document.id
            for document in self._documents(None if criterion.everyone else viewer)
            if open_tab(document, _at(marks.get((viewer, document.id)))) in tabs
        }

    def _documents(self, editor: UserId | None) -> list[Document]:
        """The documents in the spaces `editor` edits (None: every one), as the unit sees them
        (not copied)."""
        rows = [row for row in self._uow._rows(DOCUMENTS) if row.trash is None]
        if editor is None:
            return rows
        edited = {
            space.id for space in self._uow._rows(SPACES) if space.role_of(editor) is SpaceRole.EDIT
        }
        return [row for row in rows if row.space_id in edited]

    def _refer(self, document: DocumentId) -> None:
        """ConflictError for a mark of a document that does not exist, as the SQL schema's
        foreign key refuses it."""
        if self._uow._row(DOCUMENTS, document) is None:
            raise self._uow._violated(f"inbox mark of a document that does not exist: {document}")

    def _marks(self) -> dict[SeenKey, SeenMark]:
        """The seen marks committed, with this unit's changes."""
        self._uow._check_open()
        return {(row.user_id, row.document_id): row.mark for row in self._uow._rows(SEEN_MARKS)}

    def _confirmations(self) -> dict[DocumentId, Confirmation]:
        """The confirmations committed, with this unit's changes."""
        self._uow._check_open()
        return {row.id: row.confirmation for row in self._uow._rows(CONFIRMATIONS)}


def _at(mark: SeenMark | None) -> datetime | None:
    return None if mark is None else mark.at


def _entry(
    document: Document,
    mark: SeenMark | None,
    confirmation: Confirmation | None,
    group: InboxGroup | None = None,
) -> InboxEntry:
    return InboxEntry(
        _copy(document),
        _at(mark),
        confirmation,
        mark is not None and mark.silent,
        None if mark is None else mark.via,
        group,
    )


def _rank(group: InboxGroup | None) -> int:
    assert group is not None  # every entry under the open tabs has one
    return group.rank


def _left(state: InboxState) -> datetime:
    assert state.done is not None  # under done
    return state.done.at


def _before(
    document: Document,
    state: InboxState,
    group: InboxGroup | None,
    after: InboxPosition,
    tab: InboxTab | None,
) -> bool:
    """Whether the document, in `group`, comes after `after` in the order of `tab`
    (`group`: grouped)."""
    if tab is not InboxTab.DONE and group is None:
        return document.id < after.id
    if tab is not InboxTab.DONE:
        assert after.group is not None, "a grouped position names its group"
        # A later group, or in the same group an older document.
        return (after.group.rank, document.id) < (_rank(group), after.id)
    assert after.left_at is not None, "a position under done names when its document left"
    return (_left(state), document.id) < (after.left_at, after.id)
