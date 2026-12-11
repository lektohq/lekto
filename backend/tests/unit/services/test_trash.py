"""The trash (`TrashService`, `domain.trash`): deleting lays a document there, read only;
editors restore it, admins delete it for good, the cleanup when its time is up. A file that lies
there and comes in again is held red until a person decides.

Why it is built so: `.knowledge/plans/trash.md`."""

from datetime import timedelta

import pytest

from lekto.adapters.outbound.memory import fake_pdf
from lekto.adapters.outbound.memory.unit_of_work import MemoryDocumentRepository
from lekto.core.domain.bulk import BulkAction, BulkKind
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import (
    ConflictError,
    DuplicateDocumentError,
    InvalidTransitionError,
    NotFoundError,
    PermissionDeniedError,
)
from lekto.core.domain.events import DocumentDeleted, DocumentRestored
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.pipeline import Lane, Node, Outcome, ProcessingStatus
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.trash import KEPT_AT_ZERO
from lekto.core.domain.users import Role, Settle, Settlement, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.bulk import BulkService, Selection
from lekto.core.services.inbox import open_nodes
from lekto.core.services.objects import original_key, page_key
from lekto.core.services.trash import TrashService
from tests import builders
from tests.builders import incoming
from tests.unit.services.support import STACK, TRASH_DAYS, World, part, received

SCAN = fake_pdf(2, "scan")
OTHER = fake_pdf(2, "other")


async def test_the_trash_lists_what_the_caller_may_read(world: World) -> None:
    owner, reader, stranger = await world.user(), await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    shared = await world.spaces.create(
        Actor(owner.id), "Household", members={reader.id: SpaceRole.READ}
    )
    documents = []
    for number in range(3):
        document = await world.pipeline().receive(
            Actor(owner.id), incoming(f"%PDF-1.7 {number}".encode()), filename="a.pdf"
        )
        documents.append(document)
    await world.drain()
    for document in documents:
        await world.documents.move(Actor(owner.id), document.id, shared.id)
        world.clock.advance(timedelta(minutes=1))
        await world.documents.delete(Actor(owner.id), document.id)
    trash = world.trash

    first = await trash.query(Actor(owner.id), limit=2)
    assert [view.document.id for view in first.items] == [documents[2].id, documents[1].id]
    assert first.next is not None
    rest = await trash.query(Actor(owner.id), after=first.next, limit=2)
    assert [view.document.id for view in rest.items] == [documents[0].id]
    assert rest.next is None
    assert await trash.count(Actor(owner.id)) == 3
    # Readers see the green ones there, as before.
    green = {document.id for document in documents if await _lane(world, document) is Lane.GREEN}
    assert {view.document.id for view in (await trash.query(Actor(reader.id))).items} == green
    assert await trash.count(Actor(stranger.id)) == 0
    assert await trash.count(Actor(admin.id), all_users=True) == 3
    with pytest.raises(PermissionDeniedError):
        await trash.count(Actor(owner.id), all_users=True)
    # Out of every list and count.
    listed = await world.documents.query(Actor(owner.id), DocumentFilter())
    assert not {item.document.id for item in listed} & {document.id for document in documents}


async def test_counting_the_trash_of_all_users_takes_the_counting_right(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    counting = Actor(admin.id, frozenset({TokenRight.DOCUMENTS_COUNT, TokenRight.ADMIN_COUNT_ALL}))
    assert await world.documents.count(counting, DocumentFilter(), all_users=True) == 0
    assert await world.trash.count(counting, all_users=True) == 0
    listing = Actor(admin.id, frozenset({TokenRight.DOCUMENTS_READ, TokenRight.ADMIN_COUNT_ALL}))
    with pytest.raises(PermissionDeniedError):
        await world.trash.query(listing, all_users=True)


async def _lane(world: World, document: Document) -> Lane | None:
    async with world.uow() as uow:
        found = await uow.documents.find_with_trash(document.id)
    assert found is not None
    return found.lane


async def _other(world: World, owner: User) -> Document:
    """Another document of `owner`, processed."""
    other = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 other"), filename="other.pdf"
    )
    await world.drain()
    return other


async def test_editors_restore_a_document_as_it_was(world: World) -> None:
    owner, document = await received(world)
    reader = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Office", members={reader.id: SpaceRole.READ}
    )
    await world.documents.move(Actor(owner.id), document.id, shared.id)
    before = await world.documents.get(Actor(owner.id), document.id)
    with pytest.raises(InvalidTransitionError, match="does not lie in the trash"):
        await world.trash.restore(Actor(owner.id), document.id)
    await world.documents.delete(Actor(owner.id), document.id)
    world.database.outbox.clear()
    with pytest.raises((PermissionDeniedError, NotFoundError)):
        await world.trash.restore(Actor(reader.id), document.id)

    view = await world.trash.restore(Actor(owner.id), document.id)
    assert view.document.trash is None
    restored = await world.documents.get(Actor(owner.id), document.id)
    assert (restored.title, restored.space_id, restored.lane) == (
        before.title,
        before.space_id,
        before.lane,
    )
    (event,) = world.events()
    assert isinstance(event, DocumentRestored)
    assert await world.trash.count(Actor(owner.id)) == 0
    # Its file is one in use again.
    with pytest.raises(DuplicateDocumentError):
        await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")


async def test_a_document_trashed_while_processed_runs_again_on_restoring(world: World) -> None:
    owner = await world.user()
    document = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 busy"), filename="busy.pdf"
    )
    await world.documents.delete(Actor(owner.id), document.id)
    # Its jobs find it gone and end.
    await world.drain()
    view = await world.documents.view(Actor(owner.id), document.id)
    assert view.document.processing.status is ProcessingStatus.PROCESSING

    await world.trash.restore(Actor(owner.id), document.id)
    restored = await world.documents.get(Actor(owner.id), document.id)
    assert restored.processing.run == view.document.processing.run + 1
    await world.drain()
    done = await world.documents.get(Actor(owner.id), document.id)
    assert done.processing.status is not ProcessingStatus.PROCESSING
    assert done.lane is not None


async def test_restoring_refuses_a_file_that_came_in_again(world: World) -> None:
    owner, document = await received(world)
    await world.documents.delete(Actor(owner.id), document.id)
    held = await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")
    await world.drain()
    await world.pipeline().take_in(Actor(owner.id), held.id)
    await world.drain()
    with pytest.raises(DuplicateDocumentError) as duplicate:
        await world.trash.restore(Actor(owner.id), document.id)
    assert duplicate.value.existing == held.id


async def test_a_file_in_the_trash_comes_in_red(world: World) -> None:
    owner, document = await received(world)
    stranger = await world.user()
    await world.documents.delete(Actor(owner.id), document.id)

    held = await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")
    assert held.processing.outcome(Node.RECEIVE) is Outcome.FAILED
    assert held.lane is Lane.RED and held.held_for_trash
    assert held.processing.due() == ()
    assert await world.drain() == 0  # no node runs, no model is asked
    async with world.uow() as uow:
        log = await uow.processing_log.list_for(held.id)
    (open_node,) = open_nodes(held, log)
    assert open_node.node is Node.RECEIVE
    assert [(r.code, r.params) for r in open_node.reasons] == [
        (ReasonCode.FILE_IN_TRASH, {"id": str(document.id)})
    ]
    with pytest.raises(InvalidTransitionError):
        await world.pipeline().retry(Actor(owner.id), held.id)
    # One who cannot read the document in the trash learns nothing of it.
    await world.trash.discard(Actor(owner.id), held.id)
    unseen = await world.pipeline().receive(
        Actor(stranger.id), incoming(STACK), filename="mine.pdf"
    )
    async with world.uow() as uow:
        log = await uow.processing_log.list_for(unseen.id)
    (open_node,) = open_nodes(unseen, log)
    assert [r.code for r in open_node.reasons] == [ReasonCode.FILE_IN_TRASH_UNSEEN]


async def test_a_held_document_is_taken_in(world: World) -> None:
    owner, document = await received(world)
    await world.documents.delete(Actor(owner.id), document.id)
    held = await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")
    other = await _other(world, owner)
    with pytest.raises(InvalidTransitionError, match="only a document whose file lies"):
        await world.pipeline().take_in(Actor(owner.id), other.id)

    view = await world.pipeline().take_in(Actor(owner.id), held.id)
    assert view.document.processing.status is ProcessingStatus.PROCESSING
    assert view.document.processing.outcome(Node.RECEIVE) is Outcome.OK
    await world.drain()
    taken = await world.documents.get(Actor(owner.id), held.id)
    assert taken.lane is not None and taken.lane is not Lane.RED
    # The old one stays in the trash until its time.
    assert (await world.documents.view(Actor(owner.id), document.id)).document.trash is not None


async def test_a_held_document_is_discarded_or_gives_way_to_the_old_one(world: World) -> None:
    owner, document = await received(world)
    await world.documents.delete(Actor(owner.id), document.id)
    held = await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")
    await world.trash.discard(Actor(owner.id), held.id)
    with pytest.raises(NotFoundError):
        await world.documents.view(Actor(owner.id), held.id)
    assert DocumentDeleted.type in world.event_types()
    with pytest.raises(InvalidTransitionError):
        await world.trash.discard(Actor(owner.id), document.id)

    again = await world.pipeline().receive(Actor(owner.id), incoming(STACK), filename="again.pdf")
    other = await _other(world, owner)
    with pytest.raises(InvalidTransitionError, match="only a document whose file lies"):
        await world.trash.restore(Actor(owner.id), document.id, replacing=other.id)
    await world.trash.restore(Actor(owner.id), document.id, replacing=again.id)
    with pytest.raises(NotFoundError):
        await world.documents.view(Actor(owner.id), again.id)
    assert (await world.documents.get(Actor(owner.id), document.id)).trash is None
    service = world.maintenance()
    while await service.run_next_job():
        pass
    assert await world.object_store.exists(original_key(document.sha256))


async def test_only_admins_delete_for_good(world: World) -> None:
    owner, document = await received(world)
    admin = await world.user(role=Role.ADMIN)
    with pytest.raises(InvalidTransitionError, match="does not lie in the trash"):
        await world.trash.purge(Actor(admin.id), document.id)
    await world.documents.delete(Actor(owner.id), document.id)
    with pytest.raises(PermissionDeniedError, match="only admins"):
        await world.trash.purge(Actor(owner.id), document.id)
    world.database.outbox.clear()
    assert await world.trash.purge(Actor(admin.id), document.id) == 1
    (event,) = world.events()
    assert isinstance(event, DocumentDeleted)
    assert owner.id in event.readers
    with pytest.raises(NotFoundError):
        await world.trash.purge(Actor(admin.id), document.id)
    service = world.maintenance()
    while await service.run_next_job():
        pass
    assert not await world.object_store.exists(original_key(document.sha256))
    assert not await world.object_store.exists(page_key(document.id, 1))


async def test_the_cleanup_deletes_what_lay_there_long_enough(world: World) -> None:
    owner, document = await received(world)
    later = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 later"), filename="later.pdf"
    )
    await world.drain()
    await world.documents.delete(Actor(owner.id), document.id)
    world.clock.advance(timedelta(days=2))
    await world.documents.delete(Actor(owner.id), later.id)
    world.clock.advance(timedelta(days=TRASH_DAYS - 1))

    assert await world.trash.purge_due(world.clock.now()) == 1
    assert await world.trash.count(Actor(owner.id)) == 1
    world.clock.advance(timedelta(days=1))
    assert await world.trash.purge_due(world.clock.now()) == 1
    assert await world.trash.count(Actor(owner.id)) == 0


async def test_the_cleanup_reads_once_a_batch_which_documents_were_merged_into_which(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, stack = await received(world)
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    other = await _other(world, owner)
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    for document in (stack, other):
        await world.documents.delete(Actor(owner.id), document.id)
    world.clock.advance(timedelta(days=TRASH_DAYS))
    reads = 0
    read = MemoryDocumentRepository.merged_in_trash

    async def counted(self: MemoryDocumentRepository) -> dict[DocumentId, DocumentId]:
        nonlocal reads
        reads += 1
        return await read(self)

    monkeypatch.setattr(MemoryDocumentRepository, "merged_in_trash", counted)
    assert await world.trash.purge_due(world.clock.now()) == 3
    assert reads == 1
    assert await world.trash.count(Actor(owner.id)) == 0


async def test_at_zero_days_the_trash_keeps_a_document_two_hours(world: World) -> None:
    trash = TrashService(world.uow, world.clock, days=0)
    assert trash.kept == KEPT_AT_ZERO == timedelta(hours=2)
    owner, document = await received(world)
    await world.documents.delete(Actor(owner.id), document.id)
    world.clock.advance(timedelta(hours=1))
    assert await trash.purge_due(world.clock.now()) == 0
    world.clock.advance(timedelta(hours=1))
    assert await trash.purge_due(world.clock.now()) == 1


async def test_a_merged_document_takes_its_versions_back(world: World) -> None:
    owner, stack = await received(world)
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    await world.drain()
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    merged = await world.documents.get(Actor(owner.id), stack.id)

    await world.trash.restore(Actor(owner.id), scan.id)
    async with world.uow() as uow:
        theirs = await uow.document_versions.of_document(scan.id)
        ours = await uow.document_versions.of_document(stack.id)
    assert [(version.number, version.sha256) for version in theirs] == [(1, scan.sha256)]
    assert "moved" not in theirs[0].detail
    assert [version.number for version in ours] == [1, 3]
    # The target keeps its pages and current version.
    kept = await world.documents.get(Actor(owner.id), stack.id)
    assert (kept.sha256, kept.page_count) == (merged.sha256, merged.page_count)
    assert (await world.documents.get(Actor(owner.id), scan.id)).sha256 == scan.sha256


async def test_a_merged_document_waits_for_its_target_and_goes_with_it(world: World) -> None:
    owner, stack = await received(world)
    admin = await world.user(role=Role.ADMIN)
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    await world.drain()
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    await world.documents.delete(Actor(owner.id), stack.id)
    with pytest.raises(InvalidTransitionError, match="restore that one first"):
        await world.trash.restore(Actor(owner.id), scan.id)

    assert await world.trash.purge(Actor(admin.id), stack.id) == 2
    assert await world.trash.count(Actor(owner.id)) == 0
    service = world.maintenance()
    while await service.run_next_job():
        pass
    assert not await world.object_store.exists(original_key(scan.sha256))


async def _chain(world: World) -> tuple[User, Document, Document, Document]:
    """`scan` merged into `stack`, then `stack` into `other`: the owner and the three."""
    owner, stack = await received(world)
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    other = await world.pipeline().receive(Actor(owner.id), incoming(OTHER), filename="o.pdf")
    await world.drain()
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    await world.editing.edit(
        Actor(owner.id), other.id, [part(1, 2, (1, 1), replaces=True)], documents=[stack.id]
    )
    await world.drain()
    return owner, scan, stack, other


@pytest.mark.parametrize("stack_first", [True, False], ids=["stack first", "scan first"])
async def test_each_merged_document_restores_after_a_chain_of_merges(
    world: World, stack_first: bool
) -> None:
    owner, scan, stack, other = await _chain(world)
    merged = await world.documents.get(Actor(owner.id), other.id)

    if stack_first:
        await world.trash.restore(Actor(owner.id), stack.id)
        # Its versions of scan stay with other, which scan names from now on.
        assert dict((await world.documents.view(Actor(owner.id), scan.id)).into) == {
            other.id: merged.title
        }
        await world.trash.restore(Actor(owner.id), scan.id)
    else:
        # Scan takes its versions back from other, where stack went with them.
        await world.trash.restore(Actor(owner.id), scan.id)
        await world.trash.restore(Actor(owner.id), stack.id)

    async with world.uow() as uow:
        versions = {
            document.id: [
                (version.number, version.sha256, "moved" in version.detail)
                for version in await uow.document_versions.of_document(document.id)
            ]
            for document in (scan, stack, other)
        }
    assert versions[scan.id] == [(1, scan.sha256, False)]
    assert [(number, moved) for number, _, moved in versions[stack.id]] == [(1, False), (3, False)]
    assert versions[stack.id][0][1] == stack.sha256
    assert [number for number, _, _ in versions[other.id]] == [1, 5]
    for document in (scan, stack):
        assert (await world.documents.get(Actor(owner.id), document.id)).trash is None


async def test_a_chain_of_merges_waits_for_the_document_that_holds_the_versions(
    world: World,
) -> None:
    owner, scan, stack, other = await _chain(world)
    admin = await world.user(role=Role.ADMIN)
    await world.trash.restore(Actor(owner.id), stack.id)
    await world.documents.delete(Actor(owner.id), other.id)
    with pytest.raises(InvalidTransitionError) as refused:
        await world.trash.restore(Actor(owner.id), scan.id)
    title = (await world.documents.view(Actor(owner.id), other.id)).document.title
    assert refused.value.reason == because(ReasonCode.MERGED_INTO_TRASHED, title=title)
    # Scan goes for good with the one that holds its versions.
    assert await world.trash.purge(Actor(admin.id), other.id) == 2
    assert await world.trash.count(Actor(owner.id)) == 0


async def test_a_split_document_comes_back_beside_its_parts(world: World) -> None:
    owner, document = await received(world)
    result = await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3)])
    await world.trash.restore(Actor(owner.id), document.id)
    assert (await world.documents.get(Actor(owner.id), document.id)).sha256 == document.sha256
    for view in result.documents:
        assert (await world.documents.get(Actor(owner.id), view.document.id)).trash is None


async def test_the_trash_names_what_a_document_went_into_to_its_readers_only(
    world: World,
) -> None:
    # The target lies in the owner's personal space, the merged one in a space of two.
    owner, stack = await received(world)
    colleague = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Shared", members={colleague.id: SpaceRole.EDIT}
    )
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    await world.drain()
    await world.documents.move(Actor(owner.id), scan.id, shared.id)
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    title = (await world.documents.get(Actor(owner.id), stack.id)).title

    [mine] = (await world.trash.query(Actor(owner.id))).items
    assert dict(mine.into) == {stack.id: title}
    assert dict((await world.documents.view(Actor(owner.id), scan.id)).into) == {stack.id: title}
    [theirs] = (await world.trash.query(Actor(colleague.id))).items
    assert theirs.document.id == scan.id
    assert not theirs.into
    assert not (await world.documents.view(Actor(colleague.id), scan.id)).into
    # While the target lies in the trash too, only who may read it hears its title.
    await world.documents.delete(Actor(owner.id), stack.id)
    with pytest.raises(InvalidTransitionError) as refused:
        await world.trash.restore(Actor(colleague.id), scan.id)
    assert refused.value.reason == because(ReasonCode.MERGED_INTO_TRASHED_UNSEEN)
    with pytest.raises(InvalidTransitionError) as refused:
        await world.trash.restore(Actor(owner.id), scan.id)
    assert refused.value.reason == because(ReasonCode.MERGED_INTO_TRASHED, title=title)


async def test_restoring_a_merged_document_takes_editing_the_one_that_holds_its_versions(
    world: World,
) -> None:
    """Who edits a merged document but not the one that holds its versions restores it not: that
    would take versions from a document they may not change. The refusal names that one to its
    readers only, and the other keeps its versions."""
    owner, stack = await received(world)
    colleague = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Shared", members={colleague.id: SpaceRole.EDIT}
    )
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    await world.drain()
    await world.documents.move(Actor(owner.id), scan.id, shared.id)
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    async with world.uow() as uow:
        held = await uow.document_versions.of_document(stack.id)

    with pytest.raises(PermissionDeniedError) as refused:
        await world.trash.restore(Actor(colleague.id), scan.id)
    assert refused.value.reason == because(ReasonCode.MERGED_INTO_UNEDITABLE_UNSEEN)
    office = await world.spaces.create(
        Actor(owner.id), "Office", members={colleague.id: SpaceRole.READ}
    )
    await world.documents.move(Actor(owner.id), stack.id, office.id)
    title = (await world.documents.get(Actor(owner.id), stack.id)).title
    with pytest.raises(PermissionDeniedError) as refused:
        await world.trash.restore(Actor(colleague.id), scan.id)
    assert refused.value.reason == because(ReasonCode.MERGED_INTO_UNEDITABLE, title=title)
    async with world.uow() as uow:
        assert await uow.document_versions.of_document(stack.id) == held
    assert (await world.documents.view(Actor(owner.id), scan.id)).document.trash is not None

    await world.spaces.set_member(Actor(owner.id), office.id, colleague.id, SpaceRole.EDIT)
    await world.trash.restore(Actor(colleague.id), scan.id)
    assert (await world.documents.get(Actor(owner.id), scan.id)).trash is None


async def test_restoring_after_a_chain_of_merges_takes_editing_the_last_one(
    world: World,
) -> None:
    """Merged on, the versions lie with the last document: restoring any of the chain takes
    editing that one, not the one it was merged into."""
    owner, stack = await received(world)
    colleague = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Shared", members={colleague.id: SpaceRole.EDIT}
    )
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    other = await world.pipeline().receive(Actor(owner.id), incoming(OTHER), filename="o.pdf")
    await world.drain()
    for document in (scan, stack):
        await world.documents.move(Actor(owner.id), document.id, shared.id)
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    await world.editing.edit(
        Actor(owner.id), other.id, [part(1, 2, (1, 1), replaces=True)], documents=[stack.id]
    )
    await world.drain()

    for document in (scan, stack):
        with pytest.raises(PermissionDeniedError) as refused:
            await world.trash.restore(Actor(colleague.id), document.id)
        assert refused.value.reason == because(ReasonCode.MERGED_INTO_UNEDITABLE_UNSEEN)
    await world.documents.move(Actor(owner.id), other.id, shared.id)
    await world.trash.restore(Actor(colleague.id), scan.id)
    await world.trash.restore(Actor(colleague.id), stack.id)


async def test_the_trash_names_the_parts_its_reader_may_read(world: World) -> None:
    owner, document = await received(world)
    reader = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Office", members={reader.id: SpaceRole.READ}
    )
    await world.documents.move(Actor(owner.id), document.id, shared.id)
    assert await _lane(world, document) is Lane.GREEN
    result = await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3)])
    parts = {view.document.id: view.document.title for view in result.documents}

    assert dict((await world.documents.view(Actor(owner.id), document.id)).into) == parts
    # The parts run anew: a reader sees them once they are green.
    [seen] = (await world.trash.query(Actor(reader.id))).items
    assert seen.document.id == document.id
    assert not seen.into
    await world.drain()
    [seen] = (await world.trash.query(Actor(reader.id))).items
    assert dict(seen.into) == parts


async def test_a_space_with_documents_in_the_trash_stays(world: World) -> None:
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    office = await world.spaces.create(Actor(owner.id), "Office")
    document = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 office"), filename="a.pdf", space=office.id
    )
    await world.drain()
    with pytest.raises(ConflictError, match="is not empty"):
        await world.spaces.delete(Actor(owner.id), office.id)
    await world.documents.delete(Actor(owner.id), document.id)
    with pytest.raises(ConflictError, match="the trash holds documents"):
        await world.spaces.delete(Actor(owner.id), office.id)
    await world.trash.purge(Actor(admin.id), document.id)
    await world.spaces.delete(Actor(owner.id), office.id)


async def test_a_deleted_user_s_documents_in_the_trash_move_too(world: World) -> None:
    leaving, staying = await world.user(), await world.user()
    admin = await world.user(role=Role.ADMIN)
    document = await world.pipeline().receive(
        Actor(leaving.id), incoming(b"%PDF-1.7 leaving"), filename="a.pdf"
    )
    await world.drain()
    await world.documents.delete(Actor(leaving.id), document.id)
    target = await world.personal_space(staying)
    await world.users.delete_user(
        Actor(admin.id),
        leaving.id,
        {(await world.personal_space(leaving)).id: Settlement(Settle.MOVE_TO, move_to=target.id)},
    )
    moved = (await world.trash.query(Actor(staying.id))).items
    assert [view.document.id for view in moved] == [document.id]
    assert moved[0].document.space_id == target.id
    assert moved[0].document.trash is not None and moved[0].document.trash.by == leaving.id


async def test_bulk_restores_and_admins_delete_for_good(world: World) -> None:
    owner = await world.user()
    admin = await world.user(role=Role.ADMIN)
    first = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 first"), filename="a.pdf"
    )
    second = await world.pipeline().receive(
        Actor(owner.id), incoming(b"%PDF-1.7 second"), filename="b.pdf"
    )
    await world.drain()
    bulk = BulkService(world.uow, world.clock, world.documents, world.pipeline(), None, world.trash)
    deleting = await bulk.start(
        Actor(owner.id), Selection(ids=(first.id, second.id)), BulkAction(BulkKind.DELETE)
    )
    await builders.drain(bulk)
    assert (await bulk.get(Actor(owner.id), deleting.id)).changed == 2
    assert await world.trash.count(Actor(owner.id)) == 2

    with pytest.raises(PermissionDeniedError):
        await bulk.start(Actor(owner.id), Selection(ids=(first.id,)), BulkAction(BulkKind.PURGE))
    restoring = await bulk.start(
        Actor(owner.id), Selection(ids=(first.id,)), BulkAction(BulkKind.RESTORE)
    )
    await builders.drain(bulk)
    assert (await bulk.get(Actor(owner.id), restoring.id)).changed == 1
    purging = await bulk.start(
        Actor(admin.id), Selection(ids=(first.id, second.id)), BulkAction(BulkKind.PURGE)
    )
    await builders.drain(bulk)
    done = await bulk.get(Actor(admin.id), purging.id)
    assert done.changed == 1
    assert [(id, reason.code) for id, reason in done.skipped] == [
        (first.id, ReasonCode.NOT_IN_TRASH)
    ]
    assert await world.trash.count(Actor(owner.id)) == 0


async def test_bulk_skips_a_merged_document_whose_versions_lie_with_one_the_caller_may_not_edit(
    world: World,
) -> None:
    owner, stack = await received(world)
    colleague = await world.user()
    shared = await world.spaces.create(
        Actor(owner.id), "Shared", members={colleague.id: SpaceRole.EDIT}
    )
    scan = await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="scan.pdf")
    await world.drain()
    await world.documents.move(Actor(owner.id), scan.id, shared.id)
    await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    await world.drain()
    bulk = BulkService(world.uow, world.clock, world.documents, world.pipeline(), None, world.trash)
    restoring = await bulk.start(
        Actor(colleague.id), Selection(ids=(scan.id,)), BulkAction(BulkKind.RESTORE)
    )
    await builders.drain(bulk)
    done = await bulk.get(Actor(colleague.id), restoring.id)
    assert done.changed == 0
    assert done.skipped == [(scan.id, because(ReasonCode.MERGED_INTO_UNEDITABLE_UNSEEN))]
    assert (await world.documents.view(Actor(owner.id), scan.id)).document.trash is not None
