"""Editing a document's pages (`EditingService`, `domain.editing`): the part that replaces the
document is its next version, every other part a new document in its space, the document gone
without one; added files bring their pages but are no originals of their own; all of it in one
transaction, and every result waits in the inbox."""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from lekto.adapters.outbound.memory import FakePageComposer, FakePageRenderer, fake_pdf
from lekto.core.domain.documents import MAX_DOCUMENT_PAGES, Channel, Document, Sha256
from lekto.core.domain.editing import MAX_ADDED, EditPart, PagePick
from lekto.core.domain.errors import (
    ConcurrencyError,
    InvalidTransitionError,
    NotFoundError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from lekto.core.domain.pipeline import Lane, Node, ProcessingHistory
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import Role, User
from lekto.core.domain.versions import VersionKind
from lekto.core.ports.composer import PageSource
from lekto.core.services._intake import SPLIT_FROM
from lekto.core.services.editing import AddedFile, EditingService
from lekto.core.services.objects import original_key, page_key
from tests import builders
from tests.builders import HOUR, incoming
from tests.unit.services.flows import mailed
from tests.unit.services.support import (
    CONFIRMED_ON,
    STACK,
    TRASH_DAYS,
    CancelledCommit,
    World,
    confirmed,
    held_as_a_new_version,
    part,
    received,
)

FORGOTTEN = fake_pdf(2, "forgotten pages")
MEANWHILE = fake_pdf(1, "put in its place meanwhile")


def added(data: bytes, name: str = "forgotten.pdf") -> AddedFile:
    return AddedFile(incoming(data), name)


async def test_a_part_replaces_the_document_and_the_others_become_new_documents(
    world: World,
) -> None:
    owner, document = await received(world)
    world.clock.advance(HOUR)
    result = await world.editing.edit(
        Actor(owner.id), document.id, [part(1, 2, replaces=True), part((0, 3, 90))]
    )
    assert not result.deleted
    edited, new = (view.document for view in result.documents)
    assert edited.id == document.id
    assert edited.sha256 != document.sha256 and edited.original_filename == "stack.pdf"
    assert edited.processing.new_version and edited.processing.due() == (Node.SEPARATE,)
    # The new one lies in the same space, came in as the document did, and a person chose
    # its space; it runs from the start and ends in the inbox too.
    assert (new.space_id, new.uploaded_by, new.channel) == (
        document.space_id,
        owner.id,
        document.channel,
    )
    assert new.created_at == document.created_at and new.space_confirmed_at is not None
    assert new.original_filename == "stack (2).pdf" and new.processing.new_version
    async with world.uow() as uow:
        versions = await uow.document_versions.of_document(document.id)
        (first,) = await uow.document_versions.of_document(new.id)
        log = await uow.processing_log.list_for(new.id)
    assert [(item.number, item.kind) for item in versions] == [
        (1, VersionKind.RECEIVED),
        (2, VersionKind.EDITED),
    ]
    assert versions[1].detail == {
        "from": 1,
        "pages": [
            {"source": 0, "page": 1, "rotate": 0},
            {"source": 0, "page": 2, "rotate": 0},
        ],
        "added": [],
        "split_off": [str(new.id)],
    }
    assert (first.kind, first.created_by, first.sha256) == (VersionKind.SPLIT, owner.id, new.sha256)
    assert first.detail == {
        "pages": [{"source": 0, "page": 3, "rotate": 90}],
        "added": [],
        "document": str(document.id),
        "title": document.title,
        "version": 1,
    }
    receive = ProcessingHistory(log).latest(Node.RECEIVE)
    assert receive is not None and receive.result.output[SPLIT_FROM] == str(document.id)
    # Each part is a file of its own pages; the original of version 1 stays.
    turned = await world.object_store.get(original_key(new.sha256))
    assert turned.count(b"% fake page") == 1 and turned.rstrip().endswith(b"%%EOF")
    assert b" 3 90\n" in turned
    assert await world.object_store.get(original_key(document.sha256)) == STACK
    assert not await world.object_store.exists(page_key(document.id, 1))


async def test_pages_split_off_a_mailed_document_keep_its_mail(world: World) -> None:
    """As the parts of a stack do (`_intake.store_part`)."""
    owner = await world.user()
    document = await world.pipeline().receive(
        Actor(owner.id), incoming(STACK), filename="stack.pdf", channel=Channel.MAIL
    )
    origin = await mailed(world, document, "stack.pdf")
    await world.drain()
    result = await world.editing.edit(
        Actor(owner.id), document.id, [part(1, 2, replaces=True), part(3)]
    )
    _, new = (view.document for view in result.documents)
    assert new.channel is Channel.MAIL
    async with world.uow() as uow:
        assert await uow.mail_origins.find(new.id) == replace(origin, document_id=new.id)


async def test_the_parts_are_made_in_one_go(world: World) -> None:
    """The composer gets them all at once, to open each file once however many there are."""
    composer = FakePageComposer()
    world.swap(composer=composer)
    owner, document = await received(world)
    parts = [part(1, replaces=True), part(2, (1, 1)), part(3)]
    await world.editing.edit(Actor(owner.id), document.id, parts, [added(FORGOTTEN)])
    assert composer.calls == [[list(item.pages) for item in parts]]


async def test_pages_split_off_a_migrated_document_are_read_as_set(world: World) -> None:
    """Only the run that migrates a document never has the vision language model read by
    itself (`Processing.vision_by_setting`): a person's edit starts runs that follow the
    setting, the new documents' as the edited one's, though they came in as it did."""
    admin = await world.user(role=Role.ADMIN)
    migrated = await world.arrive(admin, STACK, filename="stack.pdf", channel=Channel.MIGRATION)
    assert not migrated.processing.vision_by_setting
    result = await world.editing.edit(
        Actor(admin.id), migrated.id, [part(1, 2, replaces=True), part(3)]
    )
    edited, new = (view.document for view in result.documents)
    assert new.channel is Channel.MIGRATION
    assert edited.processing.vision_by_setting and new.processing.vision_by_setting


async def test_without_a_part_that_replaces_it_the_document_goes_to_the_trash(
    world: World,
) -> None:
    owner, document = await received(world)
    result = await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3)])
    assert result.deleted
    first, second = (view.document for view in result.documents)
    assert document.id not in (first.id, second.id)
    trashed = (await world.documents.view(Actor(owner.id), document.id)).document.trash
    assert trashed is not None
    assert trashed.reason is TrashReason.SPLIT
    assert trashed.detail == {
        "documents": [{"id": str(new.id), "title": new.title} for new in (first, second)]
    }
    assert "document.trashed" in world.event_types()
    service = world.maintenance()
    await service.schedule()
    await builders.drain(service)
    assert await world.object_store.exists(original_key(document.sha256))
    # Once its time in the trash is up, its original goes; the parts are originals of their own.
    world.clock.advance(timedelta(days=TRASH_DAYS, hours=1))
    await builders.drain(service)
    assert not await world.object_store.exists(original_key(document.sha256))
    for new in (first, second):
        assert await world.object_store.exists(original_key(new.sha256))
        async with world.uow() as uow:
            (version,) = await uow.document_versions.of_document(new.id)
        assert version.detail["document"] == str(document.id)


async def test_added_files_bring_their_pages_but_are_no_originals(world: World) -> None:
    owner, document = await received(world)
    forgotten = added(FORGOTTEN)
    result = await world.editing.edit(
        Actor(owner.id),
        document.id,
        [part(1, (1, 1), (1, 2, 180), 2, 3, replaces=True)],
        [forgotten],
    )
    (edited,) = (view.document for view in result.documents)
    stored = await world.object_store.get(original_key(edited.sha256))
    assert stored.count(b"% fake page") == 5
    async with world.uow() as uow:
        versions = await uow.document_versions.of_document(document.id)
        assert await uow.document_versions.find_by_sha256(forgotten.file.sha256) is None
    assert versions[-1].detail["added"] == ["forgotten.pdf"]
    assert not await world.object_store.exists(original_key(forgotten.file.sha256))
    # The added file may come in as a document of its own.
    await world.pipeline().receive(Actor(owner.id), incoming(FORGOTTEN), filename="forgotten.pdf")


@pytest.mark.parametrize(
    ("parts", "files", "message"),
    [
        ([], 0, "at least one"),
        ([part(1, 2, 3, replaces=True)], 0, "nothing changed"),
        ([part(1, replaces=True), part(2, replaces=True)], 0, "at most one replaces"),
        ([part(1, 2), part(2)], 0, "page 2 of source 0 twice"),
        ([part(4)], 0, "source 0 has 3 pages, not 4"),
        ([part((2, 1))], 1, "no source 2"),
        ([part(1)], MAX_ADDED + 1, f"at most {MAX_ADDED}"),
    ],
)
async def test_parts_must_fit_the_pages(
    world: World, parts: list[EditPart], files: int, message: str
) -> None:
    owner, document = await received(world)
    before = world.object_store.keys()
    extra = [added(fake_pdf(1, f"file {number}")) for number in range(files)]
    with pytest.raises(ValidationError, match=message):
        await world.editing.edit(Actor(owner.id), document.id, parts, extra)
    assert world.object_store.keys() == before
    assert (await world.documents.get(Actor(owner.id), document.id)).sha256 == document.sha256


async def test_a_document_longer_than_lekto_reads_can_be_edited_but_not_made_longer(
    world: World,
) -> None:
    owner = await world.user()
    pages = MAX_DOCUMENT_PAGES + 2
    document = await world.arrive(owner, fake_pdf(pages, "a whole folder"), filename="folder.pdf")
    before = world.object_store.keys()
    every = [*range(1, pages + 1)]
    with pytest.raises(ValidationError) as refused:
        await world.editing.edit(
            Actor(owner.id), document.id, [part(*every, (1, 1), replaces=True)], [added(FORGOTTEN)]
        )
    assert refused.value.reason == because(
        ReasonCode.EDIT_TOO_MANY_PAGES, pages=pages + 1, max=pages
    )
    assert world.object_store.keys() == before
    result = await world.editing.edit(
        Actor(owner.id), document.id, [part(*every[1:], replaces=True)]
    )
    (edited,) = (view.document for view in result.documents)
    assert edited.id == document.id and edited.sha256 != document.sha256


async def test_who_may_edit_and_what(world: World) -> None:
    owner, stranger = await world.user(), await world.user()
    document = await world.pipeline().receive(
        Actor(owner.id), incoming(STACK), filename="stack.pdf"
    )
    with pytest.raises(InvalidTransitionError):  # still processed
        await world.editing.edit(Actor(owner.id), document.id, [part(1, replaces=True)])
    await world.drain()
    with pytest.raises(NotFoundError):
        await world.editing.edit(Actor(stranger.id), document.id, [part(1, replaces=True)])
    mail = b"From: a@example.org\r\nSubject: Hi\r\n\r\nHello\r\n"
    with pytest.raises(UnsupportedMediaTypeError):
        await world.editing.edit(
            Actor(owner.id), document.id, [part(1, (1, 1), replaces=True)], [added(mail, "m.eml")]
        )
    letter = await world.arrive(owner, mail, filename="m.eml")
    with pytest.raises(UnsupportedMediaTypeError, match="mail"):
        await world.editing.edit(Actor(owner.id), letter.id, [part(1)])


class Meddling(FakePageComposer):
    """Puts another file in the document's place while it makes the parts."""

    def __init__(self, world: World, owner: User, document: Document) -> None:
        super().__init__()
        self.world, self.owner, self.document = world, owner, document

    async def compose(
        self, sources: Sequence[PageSource], parts: Mapping[Path, Sequence[PagePick]]
    ) -> None:
        await super().compose(sources, parts)
        await self.world.pipeline().new_version(
            Actor(self.owner.id),
            self.document.id,
            incoming(MEANWHILE),
            filename="meanwhile.pdf",
        )


async def test_a_file_changed_meanwhile_stops_the_edit_and_leaves_nothing(world: World) -> None:
    owner, document = await received(world)
    world.swap(composer=Meddling(world, owner, document))
    originals = world.object_store.keys("originals/")
    with pytest.raises(ConcurrencyError):
        await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3, replaces=True)])
    # Only the file put in its place meanwhile is new; no part is left, no document made.
    assert world.object_store.keys("originals/") == sorted(
        [*originals, original_key(Sha256.of(MEANWHILE))]
    )
    async with world.uow() as uow:
        assert await uow.documents.count_all() == 1


async def test_pages_chosen_from_an_earlier_file_are_not_taken_from_the_one_now(
    world: World,
) -> None:
    owner, document = await received(world)
    caller = Actor(owner.id)
    await world.pipeline().new_version(
        caller, document.id, incoming(fake_pdf(3, "other pages")), filename="other.pdf"
    )
    await world.drain()
    before = world.object_store.keys("originals/")
    parts = [part(1, 2, replaces=True)]
    read = {document.id: document.sha256}
    with pytest.raises(ConcurrencyError) as refused:
        await world.editing.edit(caller, document.id, parts, originals=read)
    async with world.uow() as uow:
        now = await uow.documents.get(document.id)
    assert refused.value.reason == because(ReasonCode.PAGES_CHANGED_MEANWHILE, document=now.title)
    assert world.object_store.keys("originals/") == before
    # Chosen from the file it has now, the same parts are taken.
    result = await world.editing.edit(
        caller, document.id, parts, originals={document.id: now.sha256}
    )
    assert [view.document.id for view in result.documents] == [document.id]


async def test_the_files_read_are_those_of_the_documents_edited(world: World) -> None:
    owner, document = await received(world)
    other = await world.arrive(owner, fake_pdf(1, "another"), filename="another.pdf")
    with pytest.raises(ValidationError, match="originals"):
        await world.editing.edit(
            Actor(owner.id),
            document.id,
            [part(1, 2, replaces=True)],
            originals={other.id: other.sha256},
        )


async def test_a_part_that_cannot_be_stored_leaves_no_other(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, document = await received(world)
    originals = world.object_store.keys("originals/")
    upload = world.object_store.upload
    calls = 0

    async def second_fails(key: str, path: Path, *, content_type: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("the store went away")
        await upload(key, path, content_type=content_type)

    monkeypatch.setattr(world.object_store, "upload", second_fails)
    with pytest.raises(OSError):
        await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3, replaces=True)])
    assert calls == 2
    assert world.object_store.keys("originals/") == originals


async def test_an_edit_stored_as_it_was_cancelled_keeps_its_files(world: World) -> None:
    """Cancelled while the database answered the commit (the API stopped, the connection
    lost): the edit is stored, and the files of its documents stay."""
    owner, document = await received(world)
    cancelled = CancelledCommit(world.uow)
    editing = EditingService(
        cancelled,
        world.clock,
        world.object_store,
        world.composer,
        FakePageRenderer(pages=2),
        pipeline_version="test",
    )
    cancelled.armed = True
    with pytest.raises(asyncio.CancelledError):
        await editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3)])  # none replaces it
    async with world.uow() as uow:
        documents = await uow.documents.list_all()
    assert document.id not in {item.id for item in documents} and len(documents) == 2
    for item in documents:
        assert await world.object_store.exists(original_key(item.sha256))


async def test_every_result_waits_in_the_inbox_and_what_was_confirmed_stays(
    world: World,
) -> None:
    c = await confirmed(world)
    edits = [part(3, replaces=True), part(1, 2)]
    result = await world.editing.edit(Actor(c.owner.id), c.document.id, edits)
    await world.drain(c.pipeline)
    edited, new = [
        await world.documents.get(Actor(c.owner.id), view.document.id) for view in result.documents
    ]
    assert (edited.contact_id, edited.document_date) == (c.contact, CONFIRMED_ON)
    assert new.contact_id is None
    for item in (edited, new):
        assert item.lane is Lane.YELLOW
        assert await held_as_a_new_version(world, c.owner, item)
    assert new.channel is Channel.API


async def test_the_pages_of_a_file_to_add_are_shown_before(world: World) -> None:
    owner, document = await received(world)
    stranger = await world.user()
    before = world.object_store.keys()
    world.swap(pages=FakePageRenderer(pages=2))
    pages = await world.editing.preview(Actor(owner.id), document.id, incoming(FORGOTTEN))
    assert len(pages) == 2 and all(page.startswith(b"RIFF") for page in pages)
    assert world.object_store.keys() == before
    with pytest.raises(NotFoundError):
        await world.editing.preview(Actor(stranger.id), document.id, incoming(FORGOTTEN))
    with pytest.raises(UnsupportedMediaTypeError):
        await world.editing.preview(Actor(owner.id), document.id, incoming(b"From: a@b.c\r\n\r\nx"))


async def test_an_edit_is_logged(world: World, caplog: pytest.LogCaptureFixture) -> None:
    """With the level of the service (the tests run quieter), the record is made."""
    owner, document = await received(world)
    caplog.set_level(logging.INFO, logger="lekto.core.services.editing")
    await world.editing.edit(Actor(owner.id), document.id, [part(1), part(2, 3, replaces=True)])
    (record,) = [item for item in caplog.records if item.getMessage() == "pages edited"]
    assert (record.new_documents, record.deleted) == (1, False)  # type: ignore[attr-defined]
