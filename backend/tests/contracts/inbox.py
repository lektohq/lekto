"""Contract of the inbox repository (`InboxRepository`): seen marks per user, confirmations, the
tabs of an inbox, and the cleanup. The rule itself is `domain.inbox.inbox_state`; the suite
checks that an adapter selects by it."""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, replace
from datetime import timedelta
from uuid import UUID

import pytest

from lekto.core.domain.classification import (
    CONTACT,
    DOCUMENT_TYPE,
    FieldCheck,
    checks_to_json,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ConflictError
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import DocumentId, TagId, UserId, new_id
from lekto.core.domain.inbox import (
    DONE_PERIOD,
    OPEN_TABS,
    Confirmation,
    InboxGroup,
    InboxTab,
    left_at,
)
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reasons import written
from lekto.core.domain.spaces import Space
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.domain.users import User
from lekto.core.ports.repository import (
    DocumentFilter,
    FacetBy,
    InboxCriterion,
    InboxEntry,
    InboxPosition,
    Within,
)
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from tests import builders
from tests.builders import FAILED, NOW, UNCERTAIN, VIA
from tests.conditions import all_
from tests.contracts.unit_of_work import owner_with_space, store_documents

LATER = NOW + timedelta(hours=1)
LAST = NOW + timedelta(hours=2)
SINCE = LAST - DONE_PERIOD
LONG_AGO = SINCE - timedelta(days=1)


def green(owner: User, space: Space, *, new: bool = True) -> Document:
    """Green from its first run, new since `NOW` unless not `new`."""
    document = builders.processed(owner, space)
    assert document.new_at == NOW
    if not new:
        document.new_at = None
    return document


def asking_result(*fields: str) -> NodeResult:
    """An uncertain result that leaves `fields` open (and one more check OK)."""
    checks = [
        FieldCheck(
            field=field, outcome=Outcome.UNCERTAIN, confidence=0.3, reasons=(written("unsure"),)
        )
        for field in fields
    ]
    checks.append(FieldCheck(field="document_date", outcome=Outcome.OK, confidence=1.0))
    return NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written(", ".join(fields)),),
        output={"fields": checks_to_json(checks)},
    )


@dataclass
class Inbox:
    """An owner's documents in every state, oldest first; another owner's new one."""

    owner: User
    other: User
    documents: dict[str, Document]

    def ids(self, *names: str) -> list[DocumentId]:
        """The ids of the documents `names`, newest first as the inbox lists them."""
        return sorted((self.documents[name].id for name in names), reverse=True)


async def inbox(uow_factory: UnitOfWorkFactory) -> Inbox:
    owner, space = await owner_with_space(uow_factory)
    other, others = await owner_with_space(uow_factory)
    documents = {
        "processing": builders.document(owner, space),
        "yellow": builders.processed(owner, space, {Node.JUDGE: UNCERTAIN}),
        "red": builders.processed(owner, space, {Node.OCR: FAILED}),
        "new": green(owner, space),
        "seen": green(owner, space),
        "seen_long_ago": green(owner, space),
        "new_again": green(owner, space),
        "confirmed": green(owner, space, new=False),
        "confirmed_long_ago": green(owner, space, new=False),
        "filed": green(owner, space, new=False),
        "other": green(other, others),
    }
    documents["seen_long_ago"].new_at = LONG_AGO - timedelta(days=1)
    documents["new_again"].new_at = LATER
    await store_documents(uow_factory, *documents.values())
    async with uow_factory() as uow:
        await uow.inbox.mark_seen(owner.id, documents["seen"].id, LATER)
        await uow.inbox.mark_seen(owner.id, documents["seen_long_ago"].id, LONG_AGO)
        await uow.inbox.mark_seen(owner.id, documents["new_again"].id, NOW)
        await uow.inbox.record_confirmation(
            documents["confirmed"].id, Confirmation(other.id, LATER)
        )
        await uow.inbox.record_confirmation(
            documents["confirmed_long_ago"].id, Confirmation(owner.id, LONG_AGO)
        )
        await uow.commit()
    return Inbox(owner, other, documents)


class InboxRepositoryContract:
    async def test_the_inbox_holds_the_spaces_a_user_edits(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        editor = await builders.seed_user(uow_factory)
        reader = await builders.seed_user(uow_factory)
        other = await builders.seed_user(uow_factory)
        shared = builders.space(editor, readers=[reader], editors=[other])
        async with uow_factory() as uow:
            await uow.spaces.add(shared)
            await uow.commit()
        yellow = builders.processed(editor, shared, {Node.JUDGE: UNCERTAIN})
        new = green(reader, shared)
        await store_documents(uow_factory, yellow, new)
        async with uow_factory() as uow:
            for user in (editor, other):
                found = await uow.inbox.query(
                    user.id, editor=user.id, tab=None, since=SINCE, limit=9
                )
                assert {entry.document.id for entry in found} == {yellow.id, new.id}
            mine = await uow.inbox.query(
                reader.id, editor=reader.id, tab=None, since=SINCE, limit=9
            )
            assert mine == []
            counts = await uow.inbox.count(reader.id, editor=reader.id, since=SINCE)
            assert sum(counts.values()) == 0

    async def test_seen_marks_are_per_user(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        admin = await builders.seed_user(uow_factory)
        document = green(owner, space)
        await store_documents(uow_factory, document)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, document.id, NOW)
            assert await uow.inbox.seen(owner.id, [document.id]) == {document.id: NOW}
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner.id, [document.id]) == {document.id: NOW}
            assert await uow.inbox.seen(admin.id, [document.id]) == {}
            await uow.inbox.mark_seen(owner.id, document.id, LATER)  # replaces
            await uow.inbox.mark_seen(admin.id, document.id, LAST)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner.id, [document.id]) == {document.id: LATER}
            assert await uow.inbox.seen(admin.id, [document.id, DocumentId(new_id())]) == {
                document.id: LAST
            }
            await uow.inbox.unmark_seen(owner.id, document.id)
            await uow.inbox.unmark_seen(owner.id, document.id)  # never mind
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner.id, [document.id]) == {}
            assert await uow.inbox.seen(admin.id, [document.id]) == {document.id: LAST}
            assert await uow.inbox.seen(admin.id, []) == {}

    async def test_a_document_in_the_trash_has_no_entry(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = green(owner, space)
        await store_documents(uow_factory, document)
        async with uow_factory() as uow:
            assert await uow.inbox.entry(owner.id, document.id) is not None
            stored = await uow.documents.get(document.id)
            stored.put_in_trash(Trash(at=NOW, by=owner.id, reason=TrashReason.DELETED))
            await uow.documents.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.entry(owner.id, document.id) is None
            assert await uow.inbox.entry(owner.id, DocumentId(new_id())) is None

    async def test_marks_and_confirmations_keep_their_api_token(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Through which API token a person saw or confirmed a document; a later mark or
        confirmation in the web UI replaces it."""
        owner, space = await owner_with_space(uow_factory)
        seen, confirmed = green(owner, space), green(owner, space)
        await store_documents(uow_factory, seen, confirmed)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, seen.id, NOW, via=VIA)
            await uow.inbox.record_confirmation(confirmed.id, Confirmation(owner.id, NOW, VIA))
            await uow.commit()

        async def entries() -> tuple[InboxEntry | None, InboxEntry | None]:
            async with uow_factory() as uow:
                return await uow.inbox.entry(owner.id, seen.id), await uow.inbox.entry(
                    owner.id, confirmed.id
                )

        marked, decided = await entries()
        assert marked is not None and marked.seen_via == VIA
        assert decided is not None and decided.confirmation == Confirmation(owner.id, NOW, VIA)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, seen.id, LATER)
            await uow.inbox.record_confirmation(confirmed.id, Confirmation(owner.id, LATER))
            await uow.commit()
        marked, decided = await entries()
        assert marked is not None and marked.seen_via is None
        assert decided is not None and decided.confirmation == Confirmation(owner.id, LATER)

    async def test_marks_are_stored_on_commit_only(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = green(owner, space)
        await store_documents(uow_factory, document)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, document.id, NOW)
            await uow.inbox.record_confirmation(document.id, Confirmation(owner.id, NOW))
            await uow.rollback()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner.id, [document.id]) == {}
            (entry,) = await uow.inbox.query(
                owner.id, editor=owner.id, tab=InboxTab.NEW, since=SINCE, limit=5
            )
            assert entry.confirmation is None

    async def test_the_tabs_of_an_owners_inbox(self, uow_factory: UnitOfWorkFactory) -> None:
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        expected = {
            InboxTab.NEW: scene.ids("new", "new_again"),
            InboxTab.REVIEW: scene.ids("yellow"),
            InboxTab.INTERVENE: scene.ids("red"),
            InboxTab.PROCESSING: scene.ids("processing"),
            InboxTab.DONE: scene.ids("seen", "confirmed"),
        }
        async with uow_factory() as uow:
            for tab, ids in expected.items():
                entries = await uow.inbox.query(owner, editor=owner, tab=tab, since=SINCE, limit=50)
                assert [entry.document.id for entry in entries] == ids, tab
            every = await uow.inbox.query(owner, editor=owner, tab=None, since=SINCE, limit=50)
            assert [entry.document.id for entry in every] == scene.ids(
                "processing", "yellow", "red", "new", "new_again"
            )
            counts = await uow.inbox.count(owner, editor=owner, since=SINCE)
        assert counts == {tab: len(ids) for tab, ids in expected.items()}

    async def test_entries_carry_what_the_state_is_decided_by(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        async with uow_factory() as uow:
            done = await uow.inbox.query(
                owner, editor=owner, tab=InboxTab.DONE, since=SINCE, limit=9
            )
            again = await uow.inbox.query(
                owner, editor=owner, tab=InboxTab.NEW, since=SINCE, limit=9
            )
        by_id = {entry.document.id: entry for entry in [*done, *again]}
        seen = by_id[scene.documents["seen"].id]
        assert (seen.seen_at, seen.confirmation) == (LATER, None)
        assert seen.document == scene.documents["seen"]
        confirmed = by_id[scene.documents["confirmed"].id]
        assert (confirmed.seen_at, confirmed.confirmation) == (
            None,
            Confirmation(scene.other.id, LATER),
        )
        assert by_id[scene.documents["new_again"].id].seen_at == NOW

    async def test_a_silent_mark_keeps_a_document_from_being_new_but_not_done(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A move marks it for who knew it: not new, not done either, until
        they see it."""
        owner, space = await owner_with_space(uow_factory)
        moved = green(owner, space)
        await store_documents(uow_factory, moved)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, moved.id, LATER, silent=True)
            await uow.commit()
        async with uow_factory() as uow:
            counts = await uow.inbox.count(owner.id, editor=owner.id, since=SINCE)
            assert (counts[InboxTab.NEW], counts[InboxTab.DONE]) == (0, 0)
            entry = await uow.inbox.entry(owner.id, moved.id)
            assert entry is not None and (entry.seen_at, entry.silent) == (LATER, True)
            assert await uow.inbox.seen(owner.id, [moved.id]) == {moved.id: LATER}
            await uow.inbox.mark_seen(owner.id, moved.id, LAST)  # now they look at it
            await uow.commit()
        async with uow_factory() as uow:
            done = await uow.inbox.query(
                owner.id, editor=owner.id, tab=InboxTab.DONE, since=SINCE, limit=9
            )
            assert [(item.document.id, item.seen_at, item.silent) for item in done] == [
                (moved.id, LAST, False)
            ]

    async def test_admins_see_every_users_inbox_with_their_own_seen(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        scene = await inbox(uow_factory)
        admin = await builders.seed_user(uow_factory)
        async with uow_factory() as uow:
            new = await uow.inbox.query(
                admin.id, editor=None, tab=InboxTab.NEW, since=SINCE, limit=50
            )
            assert [entry.document.id for entry in new] == scene.ids(
                "new", "seen", "seen_long_ago", "new_again", "other"
            )
            done = await uow.inbox.query(
                admin.id, editor=None, tab=InboxTab.DONE, since=SINCE, limit=50
            )
            assert [entry.document.id for entry in done] == scene.ids("confirmed")
            counts = await uow.inbox.count(admin.id, editor=None, since=SINCE)
            assert counts[InboxTab.NEW] == 5
            order = await uow.inbox.order(admin.id, editor=None, limit=50)
            assert [id for id, group in order if group is InboxGroup.NEW] == [
                entry.document.id for entry in new
            ]
            # Another user's inbox is theirs: nothing of the owner's.
            other = scene.other.id
            theirs = await uow.inbox.count(other, editor=other, since=SINCE)
            assert theirs == {**dict.fromkeys(InboxTab, 0), InboxTab.NEW: 1}
            assert await uow.inbox.order(other, editor=other, limit=50) == [
                (scene.documents["other"].id, InboxGroup.NEW)
            ]

    async def test_the_document_filter_holds_what_stands_open_in_an_inbox(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """`DocumentFilter.inbox` selects as the open tabs do (.knowledge/plans/inbox-filter.md):
        a user's own inbox in the spaces they edit, every user's with `everyone`, new by the
        viewer's seen; its negation the rest."""
        scene = await inbox(uow_factory)
        owner, other = scene.owner.id, scene.other.id
        admin = (await builders.seed_user(uow_factory)).id
        mine = scene.ids("processing", "yellow", "red", "new", "new_again")
        everyones = scene.ids(
            "processing", "yellow", "red", "new", "seen", "seen_long_ago", "new_again", "other"
        )
        every = {document.id for document in scene.documents.values()}

        def wanted(viewer: UserId, *, everyone: bool, open: bool = True) -> DocumentFilter:
            return DocumentFilter(inbox=InboxCriterion(viewer, everyone=everyone, open=open))

        async with uow_factory() as uow:
            documents = uow.documents
            found = await documents.query_visible(owner, wanted(owner, everyone=False), limit=50)
            assert {document.id for document in found} == set(mine)
            rest = await documents.query_visible(
                owner, wanted(owner, everyone=False, open=False), limit=50
            )
            assert {document.id for document in rest} == every - set(mine) - {
                scene.documents["other"].id
            }
            found = await documents.query(wanted(admin, everyone=True), limit=50)
            assert {document.id for document in found} == set(everyones)
            rest = await documents.query(wanted(admin, everyone=True, open=False), limit=50)
            assert {document.id for document in rest} == every - set(everyones)
            # Without `everyone` only the spaces the viewer edits: the other owner's one.
            assert await documents.count(wanted(other, everyone=False), None) == 1
            for viewer, everyone, expected in ((owner, False, mine), (admin, True, everyones)):
                editor = None if everyone else viewer
                counts = await uow.inbox.count(viewer, editor=editor, since=SINCE)
                assert sum(counts.values()) - counts[InboxTab.DONE] == len(expected)
                criteria = wanted(viewer, everyone=everyone)
                assert await documents.count(criteria, None) == len(expected)
                grouped = await documents.count_grouped(criteria, None, FacetBy.CONTACT)
                assert sum(grouped.values()) == len(expected)

    async def test_the_document_filter_holds_what_stands_under_one_tab(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """With a tab `DocumentFilter.inbox` selects the documents the inbox lists under it,
        the hidden ones too; its negation the rest."""
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        async with uow_factory() as uow:
            hidden = await uow.documents.get(scene.documents["yellow"].id)
            hidden.hide(Hidden(at=LAST, by=owner))
            await uow.documents.update(hidden)
            await uow.commit()
        every = {document.id for document in scene.documents.values()}
        async with uow_factory() as uow:
            for editor in (owner, None):
                for tab in OPEN_TABS:
                    listed = await uow.inbox.query(
                        owner, editor=editor, tab=tab, since=SINCE, limit=50
                    )
                    expected = {entry.document.id for entry in listed}
                    assert expected, tab
                    for open, documents in ((True, expected), (False, every - expected)):
                        criterion = InboxCriterion(owner, everyone=editor is None, open=open)
                        found = await uow.documents.query(
                            DocumentFilter(inbox=replace(criterion, tab=tab)), limit=50
                        )
                        assert {document.id for document in found} == documents, (tab, open)

    async def test_a_lens_among_the_conditions_asks_its_own_inbox(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A lens among a filter's conditions (`Within`) asks its inbox as a filter of its own
        would, also beside another inbox the filter itself asks."""
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        admin = (await builders.seed_user(uow_factory)).id
        mine = set(scene.ids("processing", "yellow", "red", "new", "new_again"))
        every = {document.id for document in scene.documents.values()}

        def within(inside: bool, *, open: bool = True) -> DocumentFilter:
            lens = DocumentFilter(inbox=InboxCriterion(owner, everyone=False, open=open))
            return DocumentFilter(checks=all_(Within(filter=lens, inside=inside)))

        async with uow_factory() as uow:

            async def ids(filter: DocumentFilter) -> set[DocumentId]:
                return {document.id for document in await uow.documents.query(filter, limit=50)}

            assert await ids(within(True)) == mine
            assert await ids(within(False)) == every - mine
            assert await ids(within(True, open=False)) == every - mine
            # The admin's view of every inbox leaves out what the admin has seen.
            both = replace(within(False), inbox=InboxCriterion(admin, everyone=True, open=True))
            assert await ids(both) == set(scene.ids("seen", "seen_long_ago", "other"))

    async def test_the_document_filter_goes_by_the_role_the_marks_and_their_time(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Only spaces the viewer edits count without `everyone`; a mark at `new_at` is seen;
        every viewer goes by their own marks, those of the unit not yet committed included;
        the counts by tag and group take the criterion as the list does."""
        owner, space = await owner_with_space(uow_factory)
        editor = await builders.seed_user(uow_factory)
        admin = (await builders.seed_user(uow_factory)).id
        shared = builders.space(editor, readers=[owner])
        paid = builders.tag("paid")
        async with uow_factory() as uow:
            await uow.spaces.add(shared)
            await uow.tags.add(paid)
            await uow.commit()
        new, at_new, admin_seen = (green(owner, space) for _ in range(3))
        read_only = green(editor, shared)
        for document in (new, at_new, admin_seen):
            document.tag_ids = {paid.id}
        await store_documents(uow_factory, new, at_new, admin_seen, read_only)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, at_new.id, NOW)  # exactly when it became new
            await uow.inbox.mark_seen(admin, admin_seen.id, LATER)
            await uow.commit()
        tagged: dict[UUID, Collection[TagId]] = {paid.id: {paid.id}}

        def wanted(viewer: UserId, *, everyone: bool, open: bool = True) -> DocumentFilter:
            return DocumentFilter(inbox=InboxCriterion(viewer, everyone=everyone, open=open))

        async def ids(found: list[Document]) -> set[DocumentId]:
            return {document.id for document in found}

        async with uow_factory() as uow:
            documents = uow.documents
            mine, not_mine = (
                wanted(owner.id, everyone=False),
                wanted(owner.id, everyone=False, open=False),
            )
            assert await ids(await documents.query_visible(owner.id, mine, limit=9)) == {
                new.id,
                admin_seen.id,
            }
            assert await ids(await documents.query_visible(owner.id, not_mine, limit=9)) == {
                at_new.id,
                read_only.id,
            }
            assert await documents.count_tagged(tagged, owner.id, mine) == {paid.id: 2}
            assert await documents.count_tagged(tagged, owner.id, not_mine) == {paid.id: 1}
            grouped = await documents.count_grouped(not_mine, owner.id, FacetBy.DOCUMENT_TYPE)
            assert sum(grouped.values()) == 2
            every = wanted(admin, everyone=True)
            assert await ids(await documents.query(every, limit=9)) == {
                new.id,
                at_new.id,
                read_only.id,
            }
            assert await documents.count_tagged(tagged, None, every) == {paid.id: 2}
            rest = wanted(admin, everyone=True, open=False)
            assert await ids(await documents.query(rest, limit=9)) == {admin_seen.id}
            await uow.inbox.mark_seen(owner.id, new.id, LATER)  # not committed
            assert await documents.count(mine, owner.id) == 1

    async def test_pages_newest_first(self, uow_factory: UnitOfWorkFactory) -> None:
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        open = scene.ids("processing", "yellow", "red", "new", "new_again")
        found: list[DocumentId] = []
        after = None
        async with uow_factory() as uow:
            while True:
                page = await uow.inbox.query(
                    owner, editor=owner, tab=None, since=SINCE, after=after, limit=2
                )
                found += [entry.document.id for entry in page]
                if len(page) < 2:
                    break
                after = InboxPosition(page[-1].document.id)
        assert found == open

    async def test_grouped_by_question_then_newest_first(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Grouped, each open document once in each of its groups, in their order: red, the
        questions of the yellow ones (one without a question named: other), processing, new;
        newest first within a group. Pages go on from a position's group and id; the groups
        are counted as listed."""
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        async with uow_factory() as uow:
            space = await uow.spaces.get(scene.documents["yellow"].space_id)
        asking = builders.processed(
            scene.owner, space, {Node.JUDGE: asking_result(DOCUMENT_TYPE, CONTACT)}
        )
        await store_documents(uow_factory, asking)
        async with uow_factory() as uow:  # the open fields are kept with the document
            loaded = await uow.documents.get(asking.id)
        assert loaded.processing.nodes[Node.JUDGE].open_fields == (DOCUMENT_TYPE, CONTACT)
        documents = scene.documents
        newest_new = scene.ids("new", "new_again")
        expected = [
            (documents["red"].id, InboxGroup.INTERVENE),
            (asking.id, InboxGroup.CONTACT),
            (asking.id, InboxGroup.DOCUMENT_TYPE),
            (documents["yellow"].id, InboxGroup.OTHER),
            (documents["processing"].id, InboxGroup.PROCESSING),
            *((id, InboxGroup.NEW) for id in newest_new),
        ]
        async with uow_factory() as uow:
            listed = await uow.inbox.query(
                owner, editor=owner, tab=None, since=SINCE, limit=20, grouped=True
            )
            assert [(entry.document.id, entry.group) for entry in listed] == expected
            found: list[tuple[DocumentId, InboxGroup | None]] = []
            after = None
            while page := await uow.inbox.query(
                owner, editor=owner, tab=None, since=SINCE, after=after, limit=2, grouped=True
            ):
                found += [(entry.document.id, entry.group) for entry in page]
                after = InboxPosition(page[-1].document.id, group=page[-1].group)
            assert found == expected
            review = await uow.inbox.query(
                owner, editor=owner, tab=InboxTab.REVIEW, since=SINCE, limit=9, grouped=True
            )
            assert [(entry.document.id, entry.group) for entry in review] == expected[1:4]
            counts = await uow.inbox.count_groups(owner, editor=owner)
            assert counts == {
                **dict.fromkeys(InboxGroup, 0),
                InboxGroup.INTERVENE: 1,
                InboxGroup.CONTACT: 1,
                InboxGroup.DOCUMENT_TYPE: 1,
                InboxGroup.OTHER: 1,
                InboxGroup.PROCESSING: 1,
                InboxGroup.NEW: 2,
            }
            # Its order alone: each document once, where it stands first.
            order = [place for place in expected if place != (asking.id, InboxGroup.DOCUMENT_TYPE)]
            assert await uow.inbox.order(owner, editor=owner, limit=20) == order
            assert await uow.inbox.order(owner, editor=owner, limit=3) == order[:3]
            # Not grouped (and done in any case): once each, newest first, no group.
            plain = await uow.inbox.query(owner, editor=owner, tab=None, since=SINCE, limit=20)
            assert [entry.document.id for entry in plain] == sorted(
                {id for id, _ in expected}, reverse=True
            )
            assert {entry.group for entry in plain} == {None}

    async def test_a_decided_document_leaves_its_questions(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Its questions go with the document's yellow: confirmed, it is processed again and
        stands under processing alone."""
        owner, space = await owner_with_space(uow_factory)
        asking = builders.processed(owner, space, {Node.JUDGE: asking_result(CONTACT)})
        await store_documents(uow_factory, asking)
        async with uow_factory() as uow:
            document = await uow.documents.get(asking.id)
            document.confirm(Node.APPLY_RULES, LATER)
            await uow.documents.update(document)
            await uow.commit()
        async with uow_factory() as uow:
            listed = await uow.inbox.query(
                owner.id, editor=owner.id, tab=None, since=SINCE, limit=9, grouped=True
            )
            assert [(entry.document.id, entry.group) for entry in listed] == [
                (asking.id, InboxGroup.PROCESSING)
            ]

    async def test_a_review_of_rules_holds_a_green_document_under_review(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A green document rules asked a review of stands under review in the group review,
        unseen, seen or confirmed before, never new or done; a yellow one gets the question
        review to its own, a red one stays under intervene alone. Confirmed, it is done."""
        owner, space = await owner_with_space(uow_factory)
        fresh, seen, confirmed = green(owner, space), green(owner, space), green(owner, space)
        confirmed.new_at = None
        yellow = builders.processed(owner, space, {Node.JUDGE: UNCERTAIN})
        red = builders.processed(owner, space, {Node.OCR: FAILED})
        for document in (fresh, seen, confirmed, yellow, red):
            document.ask_review([builders.rule_review("check")], NOW)
        await store_documents(uow_factory, fresh, seen, confirmed, yellow, red)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, seen.id, LATER)
            await uow.inbox.record_confirmation(confirmed.id, Confirmation(owner.id, NOW))
            await uow.commit()
        ids = sorted((fresh.id, seen.id, confirmed.id, yellow.id), reverse=True)
        async with uow_factory() as uow:
            assert (await uow.documents.get(seen.id)).reviews == seen.reviews
            tabs: tuple[tuple[InboxTab, list[DocumentId]], ...] = (
                (InboxTab.REVIEW, ids),
                (InboxTab.INTERVENE, [red.id]),
                (InboxTab.NEW, []),
                (InboxTab.DONE, []),
            )
            for tab, expected in tabs:
                entries = await uow.inbox.query(
                    owner.id, editor=owner.id, tab=tab, since=SINCE, limit=9
                )
                assert [entry.document.id for entry in entries] == expected, tab
            counts = await uow.inbox.count(owner.id, editor=owner.id, since=SINCE)
            assert [counts[tab] for tab, _ in tabs] == [4, 1, 0, 0]
            grouped = await uow.inbox.query(
                owner.id, editor=owner.id, tab=None, since=SINCE, limit=9, grouped=True
            )
            assert [(entry.document.id, entry.group) for entry in grouped] == [
                (red.id, InboxGroup.INTERVENE),
                *((id, InboxGroup.REVIEW) for id in ids),
                (yellow.id, InboxGroup.OTHER),
            ]
            groups = await uow.inbox.count_groups(owner.id, editor=owner.id)
            assert (groups[InboxGroup.REVIEW], groups[InboxGroup.OTHER]) == (4, 1)
            assert (groups[InboxGroup.INTERVENE], groups[InboxGroup.NEW]) == (1, 0)
            assert await uow.inbox.order(owner.id, editor=owner.id, limit=9) == [
                (red.id, InboxGroup.INTERVENE),
                *((id, InboxGroup.REVIEW) for id in ids),
            ]
            criterion = DocumentFilter(inbox=InboxCriterion(owner.id, everyone=False, open=True))
            found = await uow.documents.query_visible(owner.id, criterion, limit=9)
            assert {document.id for document in found} == {*ids, red.id}
        async with uow_factory() as uow:
            document = await uow.documents.get(seen.id)
            document.confirm_review(LAST)
            await uow.documents.update(document)
            await uow.inbox.record_confirmation(seen.id, Confirmation(owner.id, LAST))
            await uow.commit()
        async with uow_factory() as uow:
            done = await uow.inbox.query(
                owner.id, editor=owner.id, tab=InboxTab.DONE, since=SINCE, limit=9
            )
            assert [entry.document.id for entry in done] == [seen.id]
            assert (await uow.documents.get(seen.id)).reviews == ()

    async def test_done_goes_by_when_documents_left(self, uow_factory: UnitOfWorkFactory) -> None:
        """Newest first by when they left (`left_at`), ties by id, whenever they arrived; the
        pages after a position (when its document left, and its id) stay stable."""
        owner, space = await owner_with_space(uow_factory)
        first, confirmed, third, fourth = (green(owner, space) for _ in range(4))
        confirmed.new_at = None
        await store_documents(uow_factory, first, confirmed, third, fourth)
        async with uow_factory() as uow:
            await uow.inbox.mark_seen(owner.id, first.id, LAST)
            await uow.inbox.record_confirmation(confirmed.id, Confirmation(owner.id, NOW))
            await uow.inbox.mark_seen(owner.id, third.id, LATER)
            await uow.inbox.mark_seen(owner.id, fourth.id, LATER)
            await uow.commit()
        expected = [first.id, *sorted((third.id, fourth.id), reverse=True), confirmed.id]
        async with uow_factory() as uow:
            done = await uow.inbox.query(
                owner.id, editor=owner.id, tab=InboxTab.DONE, since=SINCE, limit=9
            )
            assert [entry.document.id for entry in done] == expected
            found: list[DocumentId] = []
            after = None
            while page := await uow.inbox.query(
                owner.id, editor=owner.id, tab=InboxTab.DONE, since=SINCE, after=after, limit=1
            ):
                (entry,) = page
                found.append(entry.document.id)
                left = left_at(entry.document, entry.seen_at, entry.confirmation)
                after = InboxPosition(entry.document.id, left)
        assert found == expected

    async def test_an_entry_of_one_document(self, uow_factory: UnitOfWorkFactory) -> None:
        scene = await inbox(uow_factory)
        admin = await builders.seed_user(uow_factory)
        seen, confirmed = scene.documents["seen"], scene.documents["confirmed"]
        async with uow_factory() as uow:
            entry = await uow.inbox.entry(scene.owner.id, seen.id)
            assert entry is not None
            assert (entry.document, entry.seen_at, entry.confirmation) == (seen, LATER, None)
            other = await uow.inbox.entry(admin.id, confirmed.id)  # whoever owns it
            assert other is not None
            assert (other.seen_at, other.confirmation) == (
                None,
                Confirmation(scene.other.id, LATER),
            )
            assert await uow.inbox.entry(scene.owner.id, DocumentId(new_id())) is None

    async def test_all_as_seen_marks_what_is_new_in_the_inbox(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        scene = await inbox(uow_factory)
        owner = scene.owner.id
        admin = await builders.seed_user(uow_factory)
        async with uow_factory() as uow:
            assert await uow.inbox.mark_all_seen(owner, editor=owner, at=LAST) == 2
            await uow.commit()
        async with uow_factory() as uow:
            counts = await uow.inbox.count(owner, editor=owner, since=SINCE)
            assert counts[InboxTab.NEW] == 0
            assert counts[InboxTab.DONE] == 4  # with new and new again
            seen = await uow.inbox.seen(
                owner, [document.id for document in scene.documents.values()]
            )
            assert seen[scene.documents["new_again"].id] == LAST
            assert seen[scene.documents["seen_long_ago"].id] == LONG_AGO  # not new: as it was
            assert scene.documents["other"].id not in seen
            assert await uow.inbox.mark_all_seen(owner, editor=owner, at=LAST) == 0
            # An admin's for every user marks for the admin only.
            assert await uow.inbox.mark_all_seen(admin.id, editor=None, at=LAST) == 5
            await uow.commit()
        async with uow_factory() as uow:
            other = scene.other.id
            assert (await uow.inbox.count(other, editor=other, since=SINCE))[InboxTab.NEW] == 1

    async def test_the_cleanup_removes_what_only_done_needs(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        scene = await inbox(uow_factory)
        owner, documents = scene.owner.id, scene.documents
        ids = [document.id for document in documents.values()]
        async with uow_factory() as uow:
            # Seen before it became new again, and the old confirmation: done with them.
            assert await uow.inbox.purge(before=LATER) == 2
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner, ids) == {
                documents["seen"].id: LATER,
                documents["seen_long_ago"].id: LONG_AGO,  # still tells it is not new
            }
            confirmed = await uow.inbox.query(
                owner, editor=owner, tab=InboxTab.DONE, since=LONG_AGO, limit=9
            )
            # By when they left: seen and confirmed at LATER (ties by id), then long ago.
            assert [entry.document.id for entry in confirmed] == [
                *scene.ids("seen", "confirmed"),
                documents["seen_long_ago"].id,
            ]
            assert await uow.inbox.purge(before=LATER) == 0

    async def test_marks_go_with_their_document_and_user(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        scene = await inbox(uow_factory)
        owner, documents = scene.owner.id, scene.documents
        async with uow_factory() as uow:
            await uow.documents.remove(documents["seen"].id)
            await uow.documents.remove(documents["confirmed"].id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.inbox.seen(owner, [documents["seen"].id]) == {}
            assert (await uow.inbox.count(owner, editor=owner, since=SINCE))[InboxTab.DONE] == 0
            await uow.inbox.record_confirmation(
                documents["filed"].id, Confirmation(scene.other.id, LATER)
            )
            assert await uow.inbox.remove_for_user(owner) == 2
            await uow.commit()
        async with uow_factory() as uow:
            ids = [document.id for document in documents.values()]
            assert await uow.inbox.seen(owner, ids) == {}
            # A confirmation stays with its document, whoever it names.
            done = await uow.inbox.query(
                owner, editor=owner, tab=InboxTab.DONE, since=SINCE, limit=9
            )
            assert [entry.document.id for entry in done] == scene.ids("filed")

    async def test_marks_refer_to_a_document_and_a_user(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = green(owner, space)
        await store_documents(uow_factory, document)
        missing = DocumentId(new_id())
        marks: list[Callable[[UnitOfWork], Awaitable[None]]] = [
            lambda uow: uow.inbox.mark_seen(owner.id, missing, NOW),
            lambda uow: uow.inbox.mark_seen(UserId(new_id()), document.id, NOW),
            lambda uow: uow.inbox.record_confirmation(missing, Confirmation(owner.id, NOW)),
        ]
        for mark in marks:
            with pytest.raises(ConflictError):
                async with uow_factory() as uow:
                    await mark(uow)
                    await uow.commit()

    @pytest.mark.parametrize("kind", ["seen", "confirmation"])
    async def test_marks_of_a_document_another_unit_removes_meanwhile_do_not_stay(
        self, uow_factory: UnitOfWorkFactory, kind: str
    ) -> None:
        """A mark written while its document is there, and the document removed by another
        unit before the mark's unit commits: the commit fails, or the mark goes with the
        document. Each kind of mark alone."""
        owner, space = await owner_with_space(uow_factory)
        document = green(owner, space)
        await store_documents(uow_factory, document)
        marked = asyncio.Event()

        async def mark() -> None:
            with contextlib.suppress(ConflictError):
                async with uow_factory() as uow:
                    if kind == "seen":
                        await uow.inbox.mark_seen(owner.id, document.id, NOW)
                    else:
                        confirmation = Confirmation(owner.id, NOW)
                        await uow.inbox.record_confirmation(document.id, confirmation)
                    marked.set()
                    await asyncio.sleep(0)  # the other unit removes it meanwhile, or waits
                    await uow.commit()

        async def remove() -> None:
            async with asyncio.timeout(10):
                await marked.wait()
            async with uow_factory() as uow:
                await uow.documents.remove(document.id)
                await uow.commit()

        await asyncio.gather(mark(), remove())
        async with uow_factory() as uow:
            assert await uow.inbox.purge(before=LAST + DONE_PERIOD) == 0  # no mark left over

    @pytest.mark.parametrize("tab", [None, *InboxTab])
    async def test_an_empty_inbox(self, uow_factory: UnitOfWorkFactory, tab: InboxTab) -> None:
        owner, _ = await owner_with_space(uow_factory)
        async with uow_factory() as uow:
            assert (
                await uow.inbox.query(owner.id, editor=owner.id, tab=tab, since=SINCE, limit=5)
                == []
            )
            assert await uow.inbox.count(owner.id, editor=owner.id, since=SINCE) == dict.fromkeys(
                InboxTab, 0
            )
            assert await uow.inbox.order(owner.id, editor=owner.id, limit=5) == []
            assert await uow.inbox.mark_all_seen(owner.id, editor=owner.id, at=NOW) == 0
