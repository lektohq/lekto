"""The inbox's tabs, summary and seen through the services: what becomes
new, who sees what, how a document leaves the inbox.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from datetime import timedelta

import pytest

from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.errors import NotFoundError, PermissionDeniedError, ValidationError
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.inbox import DONE_PERIOD, Departure, Done, InboxGroup, InboxTab
from lekto.core.domain.master_data import Assignment, Contact
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.inbox import InboxItem
from lekto.core.services.pipeline import MetadataResult
from tests.builders import FAILED, NOW, OK, UNCERTAIN, Returns, incoming
from tests.unit.services.rules_support import Classifies
from tests.unit.services.support import World

MINUTE = timedelta(minutes=1)


async def contact(world: World, name: str) -> Contact:
    admin = await world.user(role=Role.ADMIN)
    return await world.master_data.create_contact(Actor(admin.id), name)


def tabs(items: list[InboxItem]) -> list[tuple[str, InboxTab]]:
    return [(item.document.title, item.state.tab) for item in items]


async def test_a_document_green_by_itself_is_new_until_its_owner_sees_it(world: World) -> None:
    owner = await world.user()
    pipeline = world.pipeline()
    received = await pipeline.receive(Actor(owner.id), incoming(b"%PDF-1.7 a"), filename="a.pdf")
    (item,) = await world.inbox.items(Actor(owner.id))
    assert (item.state.tab, item.open, item.access) == (
        InboxTab.PROCESSING,
        (),
        SpaceRole.EDIT,
    )
    summary = await world.inbox.summary(Actor(owner.id))
    assert (summary.counts[InboxTab.PROCESSING], summary.open, summary.worst_lane) == (1, 1, None)
    # The groups are counted only where they are asked for.
    assert summary.groups == {}
    grouped = await world.inbox.summary(Actor(owner.id), grouped=True)
    assert grouped.counts == summary.counts
    assert {group: count for group, count in grouped.groups.items() if count} == {
        InboxGroup.PROCESSING: 1
    }

    await world.drain(pipeline)
    (item,) = await world.inbox.items(Actor(owner.id))
    assert (item.document.id, item.state.tab, item.document.new_at) == (
        received.id,
        InboxTab.NEW,
        NOW,
    )
    assert (await world.inbox.summary(Actor(owner.id))).worst_lane is Lane.GREEN

    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), received.id)
    assert await world.inbox.items(Actor(owner.id)) == []
    (done,) = await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)
    assert done.state.done == Done(Departure.SEEN, NOW + MINUTE, owner.id)
    summary = await world.inbox.summary(Actor(owner.id))
    assert (summary.open, summary.counts[InboxTab.DONE], summary.worst_lane) == (0, 1, None)

    await world.inbox.mark_unseen(Actor(owner.id), received.id)  # new again
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("a", InboxTab.NEW)]


async def test_the_order_of_a_long_inbox_ends_and_says_how_many_there_are(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first `ORDER_LIMIT` of what is open; seen ones are none of it."""
    owner = await world.user()
    yellow = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    seen, older, newer = [(await world.arrive(owner)).id for _ in range(3)]
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), seen)
    everything = (
        (yellow.id, InboxTab.REVIEW),
        (newer, InboxTab.NEW),
        (older, InboxTab.NEW),
    )
    for limit in (2, 3, 4):
        monkeypatch.setattr("lekto.core.services.inbox.ORDER_LIMIT", limit)
        order = await world.inbox.order(Actor(owner.id))
        assert (order.places, order.total) == (everything[:limit], 3), limit


async def test_seen_changes_nothing_but_the_inbox(world: World) -> None:
    owner = await world.user()
    document = await world.arrive(owner)
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    after = await world.documents.get(Actor(owner.id), document.id)
    assert after == document  # not confirmed, same lane, same version
    assert world.events()[-1].occurred_at == NOW  # no event


async def test_reading_through_the_api_sets_nothing(world: World) -> None:
    owner = await world.user()
    document = await world.arrive(owner)
    await world.documents.view(Actor(owner.id), document.id)
    await world.documents.get(Actor(owner.id), document.id)
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("a", InboxTab.NEW)]


async def test_reprocessing_makes_it_new_again_only_if_the_metadata_changed(
    world: World,
) -> None:
    owner = await world.user()
    acme = await contact(world, "ACME")
    document = await world.arrive(owner)
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)

    world.clock.advance(MINUTE)
    unchanged = world.pipeline()
    await unchanged.reprocess_from(Actor(owner.id), document.id, Node.JUDGE)
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("a", InboxTab.PROCESSING)]
    await world.drain(unchanged)
    assert await world.inbox.items(Actor(owner.id)) == []  # seen, and nothing changed

    world.clock.advance(MINUTE)
    changed = world.pipeline({Node.JUDGE: Classifies(contact=acme.id)})
    await changed.reprocess_from(Actor(owner.id), document.id, Node.JUDGE)
    await world.drain(changed)
    (item,) = await world.inbox.items(Actor(owner.id))
    assert (item.state.tab, item.document.contact_id) == (InboxTab.NEW, acme.id)
    assert item.document.new_at == NOW + 3 * MINUTE


@pytest.mark.parametrize("by", [Role.USER, Role.ADMIN])
async def test_a_confirmed_document_is_new_for_no_one(world: World, by: Role) -> None:
    """Confirming out of yellow, by the owner or an admin: it leaves every inbox, new for no
    one, and done tells who confirmed it."""
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    confirming = owner if by is Role.USER else admin
    yellow = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    (item,) = await world.inbox.items(Actor(owner.id), tab=InboxTab.REVIEW)
    assert [open.node for open in item.open] == [Node.JUDGE]
    assert (await world.inbox.summary(Actor(owner.id))).worst_lane is Lane.YELLOW

    world.clock.advance(MINUTE)
    pipeline = world.pipeline()
    await pipeline.confirm(
        Actor(confirming.id), yellow.id, DocumentChanges(), accept_suggestions=True
    )
    await world.drain(pipeline)

    expected = Done(Departure.CONFIRMED, NOW + MINUTE, confirming.id)
    for viewer, all_users in ((owner, False), (admin, True)):
        assert await world.inbox.items(Actor(viewer.id), all_users=all_users) == []
        (done,) = await world.inbox.items(Actor(viewer.id), tab=InboxTab.DONE, all_users=all_users)
        assert (done.document.lane, done.document.new_at, done.state.done) == (
            Lane.GREEN,
            None,
            expected,
        )


async def test_a_retry_from_red_ending_green_by_itself(world: World) -> None:
    """Red documents stand under intervene; a retry that ends green by itself makes them new,
    also with their metadata unchanged."""
    owner = await world.user()
    acme = await contact(world, "ACME")
    filing = await world.arrive(owner, pipeline=world.pipeline({Node.FILE: Returns(FAILED)}))
    reading = await world.arrive(owner, pipeline=world.pipeline({Node.OCR: Returns(FAILED)}))
    assert [item.state.tab for item in await world.inbox.items(Actor(owner.id))] == [
        InboxTab.INTERVENE,
        InboxTab.INTERVENE,
    ]
    assert (await world.inbox.summary(Actor(owner.id))).worst_lane is Lane.RED

    world.clock.advance(MINUTE)
    pipeline = world.pipeline({Node.JUDGE: Classifies(contact=acme.id)})
    for document in (filing, reading):
        await pipeline.retry(Actor(owner.id), document.id)
    await world.drain(pipeline)
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("a", InboxTab.NEW)] * 2
    filed = await world.documents.get(Actor(owner.id), filing.id)
    assert (filed.lane, filed.contact_id, filed.new_at) == (Lane.GREEN, None, NOW + MINUTE)


async def test_a_yellow_document_reprocessed_green_by_itself_is_new(world: World) -> None:
    owner = await world.user()
    yellow = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    world.clock.advance(MINUTE)
    pipeline = world.pipeline()
    await pipeline.reprocess_from(Actor(owner.id), yellow.id, Node.JUDGE)
    await world.drain(pipeline)
    (item,) = await world.inbox.items(Actor(owner.id))
    assert (item.document.id, item.state.tab, item.document.new_at) == (
        yellow.id,
        InboxTab.NEW,
        NOW + MINUTE,
    )


async def test_seen_is_per_user(world: World) -> None:
    """The owner's inbox and an admin's of every user hold the same new document; each sees it
    on their own."""
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    document = await world.arrive(owner)
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    assert await world.inbox.items(Actor(owner.id)) == []
    (item,) = await world.inbox.items(Actor(admin.id), all_users=True)
    assert item.state.tab is InboxTab.NEW
    assert await world.inbox.items(Actor(admin.id)) == []  # the admin's own inbox

    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(admin.id), document.id)
    (done,) = await world.inbox.items(Actor(admin.id), tab=InboxTab.DONE, all_users=True)
    assert done.state.done == Done(Departure.SEEN, NOW + 2 * MINUTE, admin.id)
    await world.inbox.mark_unseen(Actor(owner.id), document.id)
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("a", InboxTab.NEW)]
    assert await world.inbox.items(Actor(admin.id), all_users=True) == []


async def test_reading_a_space_never_brings_a_document_into_an_inbox(world: World) -> None:
    owner, reader, editor = await world.user(), await world.user(), await world.user()
    shared = await world.spaces.create(Actor(owner.id), "Shared")
    await world.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    await world.spaces.set_member(Actor(owner.id), shared.id, editor.id, SpaceRole.EDIT)
    pipeline = world.pipeline()
    received = await world.arrive(owner, pipeline=pipeline, filename="s.pdf", space=shared.id)
    assert await world.documents.get(Actor(reader.id), received.id)
    await world.inbox.mark_seen(Actor(reader.id), received.id)  # nothing to see for them
    async with world.uow() as uow:
        assert await uow.inbox.seen(reader.id, [received.id]) == {}
    assert await world.inbox.items(Actor(reader.id)) == []
    assert (await world.inbox.summary(Actor(reader.id))).open == 0
    assert tabs(await world.inbox.items(Actor(owner.id))) == [("s", InboxTab.NEW)]
    assert tabs(await world.inbox.items(Actor(editor.id))) == [
        ("s", InboxTab.NEW)
    ]  # every editor's


async def test_seeing_it_again_keeps_when_it_left(world: World) -> None:
    """The web UI reports seen on every open: once seen since it became new, the time stays."""
    owner = await world.user()
    document = await world.arrive(owner)
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    (done,) = await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)
    assert done.state.done == Done(Departure.SEEN, NOW + MINUTE, owner.id)
    world.clock.advance(DONE_PERIOD - 2 * MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    world.clock.advance(2 * MINUTE)
    assert (
        await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE) == []
    )  # gone once its time is over


async def test_metadata_a_person_sets_during_the_run_is_their_decision(world: World) -> None:
    """Set by its owner while processing runs, taken over from the source system, or tags set
    by hand alone: the run ends green, and the document is not new."""
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    acme = await world.master_data.create_contact(Actor(admin.id), "ACME")
    paid = await world.master_data.create_tag(Actor(admin.id), "Paid", assignment=Assignment.MANUAL)
    pipeline = world.pipeline()
    by_hand = []
    for number, change in enumerate(
        (DocumentChanges(contact_id=acme.id), DocumentChanges(tag_ids=frozenset({paid.id})))
    ):
        content = f"%PDF-1.7 by hand {number}".encode()
        received = await pipeline.receive(Actor(owner.id), incoming(content), filename="h.pdf")
        await world.documents.change_metadata(Actor(owner.id), received.id, change)
        by_hand.append(received.id)
    imported = MetadataResult(OK, DocumentChanges(contact_id=acme.id), confirms=True)
    taken_over = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(imported)}))
    await world.drain(pipeline)
    for id in (*by_hand, taken_over.id):
        document = await world.documents.get(Actor(owner.id), id)
        assert (document.lane, document.new_at) == (Lane.GREEN, None)
    assert await world.inbox.items(Actor(owner.id)) == []


async def test_a_deleted_users_seen_marks_go(world: World) -> None:
    owner = await world.user()
    admin, other = await world.user(role=Role.ADMIN), await world.user(role=Role.ADMIN)
    document = await world.arrive(owner)
    await world.inbox.mark_seen(Actor(admin.id), document.id)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    await world.users.delete_user(Actor(other.id), admin.id)
    assert list(world.database.seen) == [(owner.id, document.id)]


async def test_seen_needs_read_access_and_counts_for_new_documents_only(world: World) -> None:
    owner, stranger = await world.user(), await world.user()
    yellow = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    for mark in (world.inbox.mark_seen, world.inbox.mark_unseen):
        with pytest.raises(NotFoundError):
            await mark(Actor(stranger.id), yellow.id)
    await world.inbox.mark_seen(Actor(owner.id), yellow.id)  # new for no one: nothing to see
    async with world.uow() as uow:
        assert await uow.inbox.seen(owner.id, [yellow.id]) == {}


async def test_done_lasts_as_long_as_its_period(world: World) -> None:
    owner = await world.user()
    document = await world.arrive(owner)
    await world.inbox.mark_seen(Actor(owner.id), document.id)
    world.clock.advance(DONE_PERIOD)
    assert len(await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)) == 1
    world.clock.advance(MINUTE)
    assert await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE) == []
    assert await world.inbox.items(Actor(owner.id)) == []  # and it stays seen


async def test_all_as_seen_marks_what_is_new(world: World) -> None:
    owner, other = await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    first, second = await world.arrive(owner), await world.arrive(owner)
    await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    theirs = await world.arrive(other)
    world.clock.advance(MINUTE)
    assert await world.inbox.mark_all_seen(Actor(owner.id)) == 2
    assert [item.state.tab for item in await world.inbox.items(Actor(owner.id))] == [
        InboxTab.REVIEW
    ]
    done = await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)
    assert [item.document.id for item in done] == [second.id, first.id]
    assert await world.inbox.mark_all_seen(Actor(admin.id), all_users=True) == 3
    assert [item.document.id for item in await world.inbox.items(Actor(other.id))] == [theirs.id]


async def test_every_users_inbox_is_for_admins(world: World) -> None:
    user = await world.user()
    with pytest.raises(PermissionDeniedError, match="only admins"):
        await world.inbox.items(Actor(user.id), all_users=True)
    with pytest.raises(PermissionDeniedError, match="only admins"):
        await world.inbox.summary(Actor(user.id), all_users=True)
    with pytest.raises(PermissionDeniedError, match="only admins"):
        await world.inbox.mark_all_seen(Actor(user.id), all_users=True)


async def test_pages_of_the_inbox(world: World) -> None:
    owner = await world.user()
    documents = [await world.arrive(owner) for _ in range(3)]
    first = await world.inbox.items(Actor(owner.id), limit=2)
    rest = await world.inbox.items(Actor(owner.id), after=first[-1].document.id, limit=2)
    assert [item.document.id for item in [*first, *rest]] == [
        document.id for document in reversed(documents)
    ]


async def test_done_goes_by_when_documents_left(world: World) -> None:
    """Newest first by when they left the inbox, not by arrival; the pages
    stay in that order. A page after a document that is no longer done cannot be told."""
    owner = await world.user()
    older, newer, confirmed = (
        await world.arrive(owner),
        await world.arrive(owner),
        await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)})),
    )
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), newer.id)
    world.clock.advance(MINUTE)
    await world.pipeline().confirm(Actor(owner.id), confirmed.id, DocumentChanges())
    await world.drain()
    world.clock.advance(MINUTE)
    await world.inbox.mark_seen(Actor(owner.id), older.id)
    done = await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE)
    expected = [older.id, confirmed.id, newer.id]
    assert [item.document.id for item in done] == expected
    assert [item.state.done.at for item in done if item.state.done] == [
        NOW + 3 * MINUTE,
        NOW + 2 * MINUTE,
        NOW + MINUTE,
    ]
    found, after = [], None
    while page := await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE, after=after, limit=1):
        found.append(page[0].document.id)
        after = page[0].document.id
    assert found == expected
    await world.inbox.mark_unseen(Actor(owner.id), older.id)
    with pytest.raises(ValidationError, match="cursor"):
        await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE, after=older.id)


async def test_a_cursor_of_done_tells_nothing_about_others_documents(world: World) -> None:
    """Another's confirmed document is refused like one that does not exist, as `GET
    /documents` refuses it; an admin of every inbox may name any."""
    owner, other = await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    mine = await world.arrive(owner)
    await world.inbox.mark_seen(Actor(owner.id), mine.id)
    world.clock.advance(MINUTE)
    theirs = await world.arrive(other, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    await world.pipeline().confirm(Actor(other.id), theirs.id, DocumentChanges())
    await world.drain()
    for cursor in (theirs.id, DocumentId(new_id())):
        with pytest.raises(ValidationError, match="cursor"):
            await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE, after=cursor)
    # Within reach: the page after it, of the owner's own and of every inbox alike.
    assert await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE, after=mine.id) == []
    assert (
        await world.inbox.items(Actor(admin.id), tab=InboxTab.DONE, after=theirs.id, all_users=True)
        == []
    )


async def test_lists_say_whether_a_document_stands_in_the_callers_inbox(world: World) -> None:
    """In processing, yellow, red, or new and unseen: in the inbox of its space's editors, and
    in an admin's of every user; never in the inbox of someone who only reads its space."""
    owner, reader = await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    shared = await world.spaces.create(Actor(owner.id), "Shared")
    await world.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    seen, new = await world.arrive(owner), await world.arrive(owner)
    yellow = await world.arrive(owner, pipeline=world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    await world.documents.move(Actor(owner.id), new.id, shared.id)
    await world.inbox.mark_seen(Actor(owner.id), seen.id)
    processing = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 p"), filename="p.pdf"
    )

    async def listed(user: User, *, all_users: bool = False) -> dict[str, bool]:
        names = {seen.id: "seen", new.id: "new", yellow.id: "yellow", processing.id: "processing"}
        views = await world.documents.query(Actor(user.id), DocumentFilter(), all_users=all_users)
        return {names[view.document.id]: view.in_inbox for view in views}

    assert await listed(owner) == {
        "processing": True,
        "yellow": True,
        "new": True,
        "seen": False,
    }
    assert await listed(reader) == {"new": False}
    assert await listed(admin) == {}
    assert await listed(admin, all_users=True) == {
        "processing": True,
        "yellow": True,
        "new": True,
        "seen": True,  # the owner's seen is not the admin's
    }


async def test_a_moved_document_is_new_for_who_could_not_read_it_before(world: World) -> None:
    """Moved into a space, a green document is new for its editors who could not read it
    where it lay; who could keeps their state."""
    owner, partner, admin = (
        await world.user(),
        await world.user(),
        await world.user(role=Role.ADMIN),
    )
    household = await world.spaces.create(Actor(owner.id), "Household")
    await world.spaces.set_member(Actor(owner.id), household.id, partner.id, SpaceRole.EDIT)
    seen, unseen = await world.arrive(owner), await world.arrive(owner)
    await world.inbox.mark_seen(Actor(owner.id), seen.id)
    world.clock.advance(MINUTE)
    for document in (seen, unseen):
        await world.documents.move(Actor(owner.id), document.id, household.id)

    owners = {item.document.id: item.state.tab for item in await world.inbox.items(Actor(owner.id))}
    assert owners == {unseen.id: InboxTab.NEW}  # moving is no seeing
    # Nor is it done for whoever knew it: the move's mark is silent.
    assert await world.inbox.items(Actor(owner.id), tab=InboxTab.DONE) == []
    partners = {
        item.document.id: item.state.tab for item in await world.inbox.items(Actor(partner.id))
    }
    assert partners == {seen.id: InboxTab.NEW, unseen.id: InboxTab.NEW}

    # An admin who moves it from outside the space has seen it.
    personal = await world.personal_space(partner)
    await world.inbox.mark_seen(Actor(partner.id), seen.id)
    await world.spaces.set_member(Actor(partner.id), personal.id, admin.id, SpaceRole.EDIT)
    await world.documents.move(Actor(admin.id), seen.id, personal.id)
    assert await world.inbox.items(Actor(admin.id)) == []
    assert await world.inbox.items(Actor(admin.id), tab=InboxTab.DONE, all_users=True) == []
