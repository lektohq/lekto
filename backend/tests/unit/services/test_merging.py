"""Merging documents (`EditingService` with `documents`, `domain.editing`): the part that
replaces makes the next version of the target; the other documents go to the trash, their
versions become the target's, their relations name it; a merge without that part is refused.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from datetime import timedelta

import pytest

from lekto.adapters.outbound.memory import fake_pdf
from lekto.core.domain.documents import MAX_DOCUMENT_PAGES, Document
from lekto.core.domain.editing import MAX_MERGED
from lekto.core.domain.errors import (
    ConcurrencyError,
    DuplicateDocumentError,
    InvalidTransitionError,
    NotFoundError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.relations import RelationOrigin, RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import User
from lekto.core.domain.versions import MOVED, VersionKind
from lekto.core.services import editing
from lekto.core.services.objects import archive_key, derivative_keys, original_key, page_key
from tests import builders
from tests.builders import HOUR, incoming
from tests.unit.services.support import STACK, TRASH_DAYS, World, part, received

SCAN = fake_pdf(2, "the forgotten page and its blank back")


async def two(world: World) -> tuple[User, Document, Document]:
    """A user's stack of three pages and their scan of two, both processed."""
    owner, stack = await received(world)
    scan = await world.arrive(owner, SCAN, filename="scan_0412.pdf")
    return owner, stack, scan


async def relation(world: World, newer: Document, older: Document) -> None:
    async with world.uow() as uow:
        await uow.document_relations.put(
            builders.relation(newer, older, origin=RelationOrigin.PERSON, state=RelationState.SET)
        )
        await uow.commit()


async def test_a_merge_that_makes_a_document_too_long_leaves_both_as_they_are(world: World) -> None:
    owner, stack = await received(world)
    long = await world.arrive(
        owner, fake_pdf(MAX_DOCUMENT_PAGES - 2, "nearly the longest"), filename="long.pdf"
    )
    before = world.object_store.keys()
    every = [(1, page) for page in range(1, MAX_DOCUMENT_PAGES - 1)]
    with pytest.raises(ValidationError) as refused:
        await world.editing.edit(
            Actor(owner.id), stack.id, [part(1, 2, 3, *every, replaces=True)], documents=[long.id]
        )
    assert refused.value.reason == because(
        ReasonCode.EDIT_TOO_MANY_PAGES, pages=MAX_DOCUMENT_PAGES + 1, max=MAX_DOCUMENT_PAGES
    )
    assert world.object_store.keys() == before
    for document in (stack, long):
        async with world.uow() as uow:
            now = await uow.documents.get(document.id)
            versions = await uow.document_versions.of_document(document.id)
        assert now.sha256 == document.sha256 and now.trash is None
        assert len(versions) <= 1


async def test_merging_makes_one_document_of_two(world: World) -> None:
    owner, stack, scan = await two(world)
    world.clock.advance(HOUR)
    # The scan is source 1: two pages of the stack, the scan's first; the rest goes.
    result = await world.editing.edit(
        Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
    )
    assert not result.deleted and result.merged == (scan.id,)
    (merged,) = (view.document for view in result.documents)
    assert merged.id == stack.id
    assert merged.processing.new_version and merged.processing.due() == (Node.SEPARATE,)
    with pytest.raises(InvalidTransitionError, match="lies in the trash"):
        await world.documents.get(Actor(owner.id), scan.id)
    trashed = (await world.documents.view(Actor(owner.id), scan.id)).document.trash
    assert trashed is not None and trashed.reason is TrashReason.MERGED
    assert trashed.detail == {"document": str(stack.id), "title": merged.title}
    async with world.uow() as uow:
        versions = await uow.document_versions.of_document(stack.id)
    assert [(version.number, version.kind) for version in versions] == [
        (1, VersionKind.RECEIVED),
        (2, VersionKind.RECEIVED),
        (3, VersionKind.MERGED),
    ]
    moved, made = versions[1], versions[2]
    assert moved.sha256 == scan.sha256 and moved.original_filename == "scan_0412.pdf"
    assert moved.detail[MOVED] == {"document": str(scan.id), "title": "scan_0412", "version": 1}
    assert made.sha256 == merged.sha256 and made.created_by == owner.id
    assert made.detail["from"] == 1
    assert made.detail["documents"] == [
        {"document": str(stack.id), "title": "stack", "version": 1},
        {"document": str(scan.id), "title": "scan_0412", "version": 2},
    ]
    # Once its time in the trash is up, the scan's derivatives go, its original stays: a
    # version of the stack now.
    service = world.maintenance()
    await service.schedule()
    world.clock.advance(timedelta(days=TRASH_DAYS, hours=1))
    await builders.drain(service)
    assert await world.object_store.exists(original_key(scan.sha256))
    assert not await world.object_store.exists(page_key(scan.id, 1))
    with pytest.raises(DuplicateDocumentError) as duplicate:
        await world.pipeline().receive(Actor(owner.id), incoming(SCAN), filename="again.pdf")
    assert (duplicate.value.existing, duplicate.value.version) == (stack.id, 2)


async def test_a_merge_names_the_document_whose_pages_are_others_now(world: World) -> None:
    owner, stack, scan = await two(world)
    caller = Actor(owner.id)
    await world.pipeline().new_version(
        caller, scan.id, incoming(fake_pdf(2, "scanned again")), filename="again.pdf"
    )
    await world.drain()
    with pytest.raises(ConcurrencyError) as refused:
        await world.editing.edit(
            caller,
            stack.id,
            [part(1, 2, 3, (1, 1), (1, 2), replaces=True)],
            documents=[scan.id],
            originals={document.id: document.sha256 for document in (stack, scan)},
        )
    async with world.uow() as uow:
        now = await uow.documents.get(scan.id)
    assert refused.value.reason == because(ReasonCode.PAGES_CHANGED_MEANWHILE, document=now.title)
    assert now.trash is None


async def test_the_target_may_be_another_of_them(world: World) -> None:
    owner, stack, scan = await two(world)
    result = await world.editing.edit(
        Actor(owner.id),
        stack.id,
        [part((1, 1), 1, 2, 3, replaces=True), part((1, 2))],
        documents=[scan.id],
        target=scan.id,
    )
    assert result.merged == (stack.id,)
    target, split = (view.document for view in result.documents)
    assert target.id == scan.id and split.id not in (stack.id, scan.id)
    with pytest.raises(InvalidTransitionError, match="lies in the trash"):
        await world.documents.get(Actor(owner.id), stack.id)
    async with world.uow() as uow:
        versions = await uow.document_versions.of_document(scan.id)
    assert [(version.number, version.kind) for version in versions] == [
        (1, VersionKind.RECEIVED),
        (2, VersionKind.RECEIVED),
        (3, VersionKind.MERGED),
    ]
    assert versions[1].sha256 == stack.sha256
    sources = [
        {"document": str(stack.id), "title": "stack", "version": 2},
        {"document": str(scan.id), "title": "scan_0412", "version": 1},
    ]
    # Source 0, the stack's pages, is the scan's version 2 now.
    assert versions[2].detail["from"] == 2
    assert versions[2].detail["documents"] == sources
    # So for the part split off: its pages name their sources as the merged version does.
    async with world.uow() as uow:
        (first,) = await uow.document_versions.of_document(split.id)
    assert first.detail == {
        "pages": [{"source": 1, "page": 2, "rotate": 0}],
        "added": [],
        "document": str(scan.id),
        "title": "scan_0412",
        "version": 2,
        "documents": sources,
    }


async def test_a_merge_needs_a_part_that_continues_the_target(world: World) -> None:
    owner, stack, scan = await two(world)
    before = world.object_store.keys()
    with pytest.raises(ValidationError, match="continues the target"):
        await world.editing.edit(
            Actor(owner.id), stack.id, [part(1, 2, 3), part((1, 1), (1, 2))], documents=[scan.id]
        )
    assert world.object_store.keys() == before
    for document in (stack, scan):
        assert (await world.documents.get(Actor(owner.id), document.id)).sha256 == document.sha256


async def test_a_merge_that_fails_leaves_the_target_s_derivatives(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They go only when nothing but the commit is left to fail: here putting the other
    document in the trash fails after the target got its new version."""
    owner, stack, scan = await two(world)
    for key in derivative_keys(stack.id, 3):
        await world.object_store.put(key, b"x", content_type="x")

    async def fails(*_: object, **__: object) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(editing, "put_in_trash", fails)
    with pytest.raises(RuntimeError):
        await world.editing.edit(
            Actor(owner.id), stack.id, [part(1, 2, (1, 1), replaces=True)], documents=[scan.id]
        )
    assert await world.object_store.exists(archive_key(stack.id))
    assert await world.object_store.exists(page_key(stack.id, 3))
    assert (await world.documents.get(Actor(owner.id), stack.id)).sha256 == stack.sha256


async def test_a_merge_takes_a_page_of_every_document(world: World) -> None:
    """One whose pages all left the stack is no part of the merge."""
    owner, stack, scan = await two(world)
    with pytest.raises(ValidationError, match="none of source 1"):
        await world.editing.edit(
            Actor(owner.id), stack.id, [part(1, 2, 3, replaces=True)], documents=[scan.id]
        )
    assert (await world.documents.get(Actor(owner.id), scan.id)).sha256 == scan.sha256


async def test_the_relations_of_a_merged_document_name_the_target(world: World) -> None:
    owner, stack, scan = await two(world)
    pipeline = world.pipeline()
    letter = await pipeline.receive(
        Actor(owner.id), incoming(fake_pdf(1, "letter")), filename="l.pdf"
    )
    reply = await pipeline.receive(
        Actor(owner.id), incoming(fake_pdf(1, "reply")), filename="r.pdf"
    )
    await world.drain()
    await relation(world, scan, stack)  # between the two: goes
    await relation(world, reply, scan)  # moves, in its direction
    await relation(world, scan, letter)  # the stack has it already: stays once
    await relation(world, stack, letter)
    await world.editing.edit(
        Actor(owner.id),
        stack.id,
        [part(1, 2, 3, (1, 1), (1, 2), replaces=True)],
        documents=[scan.id],
    )
    async with world.uow() as uow:
        found = await uow.document_relations.of_document(stack.id)
    assert sorted((item.newer, item.older) for item in found) == sorted(
        [(reply.id, stack.id), (stack.id, letter.id)]
    )
    # Both ends of the relation that moved hear of it, as of any change of relations.
    assert world.relations_told() == {(reply.id, stack.id), (stack.id, reply.id)}


async def test_who_may_merge_and_what(world: World) -> None:
    owner, stack, scan = await two(world)
    stranger = await world.user()
    theirs = await world.pipeline().receive(
        Actor(stranger.id), incoming(fake_pdf(1, "theirs")), filename="theirs.pdf"
    )
    mail = b"From: a@example.org\r\nSubject: Hi\r\n\r\nHello\r\n"
    letter = await world.arrive(owner, mail, filename="m.eml")
    merge = [part(1, (1, 1), replaces=True)]
    with pytest.raises(NotFoundError):  # every document needs the right to edit its pages
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=[theirs.id])
    with pytest.raises(UnsupportedMediaTypeError, match="mail"):
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=[letter.id])
    with pytest.raises(ValidationError, match="each once"):
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=[scan.id, scan.id])
    with pytest.raises(ValidationError, match="each once"):
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=[stack.id])
    with pytest.raises(ValidationError, match="target"):
        await world.editing.edit(
            Actor(owner.id), stack.id, merge, documents=[scan.id], target=theirs.id
        )
    many = [DocumentId(scan.id)] * (MAX_MERGED + 1)
    with pytest.raises(ValidationError, match=f"at most {MAX_MERGED}"):
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=many)
    fresh = await world.pipeline().receive(
        Actor(owner.id), incoming(STACK + b"%"), filename="new.pdf"
    )
    with pytest.raises(InvalidTransitionError):  # still processed
        await world.editing.edit(Actor(owner.id), stack.id, merge, documents=[fresh.id])
    for document in (stack, scan):
        assert (await world.documents.get(Actor(owner.id), document.id)).sha256 == document.sha256
