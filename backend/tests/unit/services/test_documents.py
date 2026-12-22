"""The document service: who sees, changes and moves documents, their text and their ids.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    ConflictError,
    InvalidTransitionError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.events import (
    DocumentFiled,
    DocumentMoved,
    DocumentTrashed,
    DocumentUpdated,
)
from lekto.core.domain.exchanges import ModelCall, RunExchange, exchanges_to_json
from lekto.core.domain.fields import MAX_SUMMED_FIELDS, FieldType
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    SpaceId,
    TagId,
    UserId,
    new_id,
    short_id,
)
from lekto.core.domain.inbox import InboxTab
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import PERSON_SPACE, Lane, Node
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import Role, User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.documents import DocumentFile, DocumentService, FileInfo
from lekto.core.services.objects import (
    archive_key,
    exchanges_key,
    preview_key,
    structure_key,
    text_key,
)
from tests import builders
from tests.builders import UNCERTAIN, Returns, incoming
from tests.unit.services.support import World


class Scene:
    """A shared space (owner created it and edits it, writer edits it too, reader reads it)
    with a green document the owner uploaded."""

    owner: User
    reader: User
    writer: User
    stranger: User
    shared: Space
    document: Document


@pytest.fixture
async def scene(world: World) -> Scene:
    scene = Scene()
    scene.owner, scene.reader = await world.user("owner"), await world.user("reader")
    scene.writer, scene.stranger = await world.user("writer"), await world.user("stranger")
    scene.shared = await world.spaces.create(Actor(scene.owner.id), "Household")
    await world.spaces.set_member(
        Actor(scene.owner.id), scene.shared.id, scene.reader.id, SpaceRole.READ
    )
    await world.spaces.set_member(
        Actor(scene.owner.id), scene.shared.id, scene.writer.id, SpaceRole.EDIT
    )
    received = await world.pipeline().receive(
        Actor(scene.owner.id),
        incoming(b"%PDF-1.7 electricity"),
        filename="electricity.pdf",
        space=scene.shared.id,
    )
    await world.drain()
    scene.document = await world.documents.get(Actor(scene.owner.id), received.id)
    assert scene.document.lane is Lane.GREEN
    world.database.outbox.clear()
    return scene


async def test_visibility(world: World, scene: Scene) -> None:
    for user in (scene.owner, scene.reader, scene.writer):
        assert (
            await world.documents.get(Actor(user.id), scene.document.id)
        ).id == scene.document.id
        assert [d.id for d in await world.visible(user.id)] == [scene.document.id]
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(scene.stranger.id), scene.document.id)
    assert await world.visible(scene.stranger.id) == []
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(scene.owner.id), DocumentId(new_id()))


async def test_a_yellow_document_is_hidden_from_readers(world: World, scene: Scene) -> None:
    await world.pipeline().reprocess_from(Actor(scene.owner.id), scene.document.id, Node.JUDGE)
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(scene.reader.id), scene.document.id)  # in processing
    await world.drain(world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    for user in (scene.owner, scene.writer):  # editors see every lane
        assert (await world.documents.get(Actor(user.id), scene.document.id)).lane is Lane.YELLOW
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(scene.reader.id), scene.document.id)
    assert await world.visible(scene.reader.id) == []


async def test_writer_updates_metadata(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    contact = await world.master_data.create_contact(Actor(admin.id), "Stadtwerke")
    tag = await world.master_data.create_tag(Actor(admin.id), "Energy")
    note = await world.master_data.create_field(Actor(admin.id), "Meter", FieldType.TEXT)
    updated = (
        await world.documents.change_metadata(
            Actor(scene.writer.id),
            scene.document.id,
            DocumentChanges(
                contact_id=contact.id,
                tag_ids=frozenset({tag.id}),
                document_date=date(2026, 9, 30),
                fields={note.id: "4711"},
            ),
        )
    ).document
    assert updated.contact_id == contact.id
    assert updated.fields == {note.id: "4711"}
    stored = await world.documents.get(Actor(scene.owner.id), scene.document.id)
    assert stored == updated
    (event,) = world.events()
    assert isinstance(event, DocumentUpdated)
    assert event.fields == ("contact_id", "tag_ids", "document_date", "fields")


async def test_reader_cannot_update(world: World, scene: Scene) -> None:
    # One code for a reader who changes a document, the action says which.
    with pytest.raises(PermissionDeniedError) as refused:
        await world.documents.change_metadata(
            Actor(scene.reader.id), scene.document.id, DocumentChanges(title="Mine")
        )
    assert refused.value.reason == because(
        ReasonCode.EDITORS_ONLY, action=Action.CHANGE_DOCUMENT.value
    )
    with pytest.raises(NotFoundError):
        await world.documents.change_metadata(
            Actor(scene.stranger.id), scene.document.id, DocumentChanges(title="Mine")
        )
    assert world.events() == []


async def test_references_must_exist(world: World, scene: Scene) -> None:
    for changes in (
        DocumentChanges(contact_id=ContactId(new_id())),
        DocumentChanges(tag_ids=frozenset({TagId(new_id())})),
    ):
        with pytest.raises(NotFoundError):
            await world.documents.change_metadata(Actor(scene.owner.id), scene.document.id, changes)


async def test_field_values_are_checked(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    total = await world.master_data.create_field(Actor(admin.id), "Total", FieldType.NUMBER)
    with pytest.raises(ValidationError):
        await world.documents.change_metadata(
            Actor(scene.owner.id), scene.document.id, DocumentChanges(fields={total.id: "12"})
        )
    assert world.events() == []


async def test_the_aggregate_refuses_a_period_of_a_field_without_dates(
    world: World, scene: Scene
) -> None:
    """As every list, count, search and stream (through REST, `test_resources`); the aggregate
    has no endpoint of its own."""
    admin = await world.user(role=Role.ADMIN)
    note = await world.master_data.create_field(Actor(admin.id), "Note", FieldType.TEXT)
    filter = DocumentFilter(field=note.id, field_values=Period.between(date(2026, 1, 1), None))
    with pytest.raises(ValidationError) as refused:
        await world.documents.aggregate(Actor(scene.owner.id), filter)
    assert refused.value.reason == because(ReasonCode.FIELD_FILTER_NOT_DATED)


async def test_sums_count_a_field_named_twice_once(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    total = await world.master_data.create_field(Actor(admin.id), "Total", FieldType.NUMBER)
    await world.documents.change_metadata(
        Actor(scene.owner.id), scene.document.id, DocumentChanges(fields={total.id: Decimal("1.5")})
    )
    once = await world.documents.sums(Actor(scene.owner.id), DocumentFilter(), [total.id])
    twice = await world.documents.sums(
        Actor(scene.owner.id), DocumentFilter(), [total.id, total.id]
    )
    assert [(sum.total, sum.documents) for sum in once] == [(Decimal("1.5"), 1)]
    assert twice == once


async def test_sums_add_up_at_most_so_many_fields(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    ids = [
        (await world.master_data.create_field(Actor(admin.id), f"Total {n}", FieldType.NUMBER)).id
        for n in range(MAX_SUMMED_FIELDS + 1)
    ]
    actor = Actor(scene.owner.id)
    await world.documents.sums(actor, DocumentFilter(), ids[:MAX_SUMMED_FIELDS])
    with pytest.raises(ValidationError) as refused:
        await world.documents.sums(actor, DocumentFilter(), ids)
    assert refused.value.reason == because(ReasonCode.INPUT_TOO_MANY, max=MAX_SUMMED_FIELDS)
    # The same field over and over is one field.
    await world.documents.sums(actor, DocumentFilter(), ids[:1] * (MAX_SUMMED_FIELDS + 1))


async def test_editors_move_into_spaces_they_edit(world: World, scene: Scene) -> None:
    owner_personal = await world.personal_space(scene.owner)
    read_only = await world.spaces.create(Actor(scene.stranger.id), "Archive")
    await world.spaces.set_member(
        Actor(scene.stranger.id), read_only.id, scene.owner.id, SpaceRole.READ
    )
    with pytest.raises(PermissionDeniedError):
        await world.documents.move(Actor(scene.owner.id), scene.document.id, read_only.id)
    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(scene.owner.id), scene.document.id, SpaceId(new_id()))

    await world.documents.move(Actor(scene.owner.id), scene.document.id, owner_personal.id)
    moved = await world.documents.get(Actor(scene.owner.id), scene.document.id)
    assert moved.space_id == owner_personal.id
    filed, into = world.events()
    assert isinstance(filed, DocumentFiled) and filed.space_id == owner_personal.id
    assert isinstance(into, DocumentMoved) and into.by_person and not into.handed_over
    for user in (scene.reader, scene.writer):
        with pytest.raises(NotFoundError):
            await world.documents.get(Actor(user.id), scene.document.id)


async def test_an_editor_hands_a_document_over(world: World, scene: Scene) -> None:
    """Into another user's personal space, without being a member: it is new for them there,
    and gone for those who saw it in its space."""
    theirs = await world.personal_space(scene.stranger)
    world.database.outbox.clear()
    await world.documents.move(Actor(scene.writer.id), scene.document.id, theirs.id)
    handed = await world.documents.get(Actor(scene.stranger.id), scene.document.id)
    assert handed.space_id == theirs.id
    moved = [event for event in world.events() if isinstance(event, DocumentMoved)]
    assert [(event.space_id, event.handed_over) for event in moved] == [(theirs.id, True)]
    inbox = await world.inbox.items(Actor(scene.stranger.id))
    assert [(item.document.id, item.state.tab) for item in inbox] == [
        (scene.document.id, InboxTab.NEW)
    ]
    for user in (scene.owner, scene.writer, scene.reader):
        with pytest.raises(NotFoundError):
            await world.documents.get(Actor(user.id), scene.document.id)


async def test_a_deactivated_user_takes_nothing_over(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    await world.users.update(Actor(admin.id), scene.stranger.id, active=False)
    async with world.uow() as uow:
        theirs = await uow.spaces.get_personal(scene.stranger.id)
    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(scene.owner.id), scene.document.id, theirs.id)


async def test_readers_never_move(world: World, scene: Scene) -> None:
    reader_personal = await world.personal_space(scene.reader)
    with pytest.raises(PermissionDeniedError):
        await world.documents.move(Actor(scene.reader.id), scene.document.id, reader_personal.id)
    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(scene.stranger.id), scene.document.id, scene.shared.id)
    assert world.events() == []
    writer_personal = await world.personal_space(scene.writer)
    await world.documents.move(Actor(scene.writer.id), scene.document.id, writer_personal.id)
    assert (await world.documents.get(Actor(scene.writer.id), scene.document.id)).space_id == (
        writer_personal.id
    )


async def test_admin_moves_any_document_into_any_space(world: World, scene: Scene) -> None:
    admin = await world.user(role=Role.ADMIN)
    stranger_default = await world.personal_space(scene.stranger)
    await world.documents.move(Actor(admin.id), scene.document.id, stranger_default.id)
    assert (await world.documents.get(Actor(scene.stranger.id), scene.document.id)).space_id == (
        stranger_default.id
    )
    # Admins read every document anyway.
    assert (await world.documents.get(Actor(admin.id), scene.document.id)).id == scene.document.id
    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(admin.id), DocumentId(new_id()), stranger_default.id)
    with pytest.raises(NotFoundError):
        await world.documents.move(Actor(admin.id), scene.document.id, SpaceId(new_id()))


async def test_editors_delete_into_the_trash(world: World, scene: Scene) -> None:
    with pytest.raises(PermissionDeniedError):
        await world.documents.delete(Actor(scene.reader.id), scene.document.id)
    await world.documents.delete(Actor(scene.writer.id), scene.document.id)
    # Read only there: every other way to it says where it lies, to who may read it.
    with pytest.raises(InvalidTransitionError, match="lies in the trash"):
        await world.documents.get(Actor(scene.owner.id), scene.document.id)
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(scene.stranger.id), scene.document.id)
    view = await world.documents.view(Actor(scene.owner.id), scene.document.id)
    assert view.document.trash is not None
    assert (view.document.trash.by, view.document.trash.reason) == (
        scene.writer.id,
        TrashReason.DELETED,
    )
    (event,) = world.events()
    assert isinstance(event, DocumentTrashed)
    assert (event.document_id, event.reason) == (scene.document.id, "deleted")
    with pytest.raises(InvalidTransitionError, match="lies in the trash"):
        await world.documents.delete(Actor(scene.owner.id), scene.document.id)


async def test_the_trash_records_who_could_read_the_document(world: World, scene: Scene) -> None:
    await world.documents.delete(Actor(scene.owner.id), scene.document.id)
    (event,) = world.events()
    assert isinstance(event, DocumentTrashed)
    assert set(event.readers) == {scene.owner.id, scene.reader.id, scene.writer.id}
    assert scene.stranger.id not in event.readers


async def test_a_deactivated_user_and_a_document_in_the_inbox_have_fewer_readers(
    world: World, scene: Scene
) -> None:
    admin = await world.user(role=Role.ADMIN)
    await world.users.update(Actor(admin.id), scene.reader.id, active=False)
    await world.documents.delete(Actor(scene.owner.id), scene.document.id)
    (event,) = world.events()
    assert isinstance(event, DocumentTrashed)
    assert set(event.readers) == {scene.owner.id, scene.writer.id}

    world.database.outbox.clear()
    received = await world.pipeline().receive(
        Actor(scene.owner.id), incoming(b"%PDF-1.7 yellow"), filename="y.pdf", space=scene.shared.id
    )
    await world.drain(world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    yellow = await world.documents.get(Actor(scene.owner.id), received.id)
    assert yellow.lane is Lane.YELLOW
    world.database.outbox.clear()
    await world.documents.delete(Actor(scene.owner.id), yellow.id)
    (event,) = world.events()
    assert isinstance(event, DocumentTrashed)
    assert set(event.readers) == {scene.owner.id, scene.writer.id}  # editors see yellow ones


async def test_editors_read_the_processing_log(world: World, scene: Scene) -> None:
    entries = await world.documents.processing_log(Actor(scene.writer.id), scene.document.id)
    nodes = [entry.node for entry in entries if entry.result.model_version != PERSON_SPACE]
    assert sorted(nodes, key=list(Node).index) == list(Node)  # ocr and pages in either order
    with pytest.raises(PermissionDeniedError, match="only editors"):
        await world.documents.processing_log(Actor(scene.reader.id), scene.document.id)
    with pytest.raises(NotFoundError):
        await world.documents.processing_log(Actor(scene.stranger.id), scene.document.id)


async def test_filter_readers_follows_the_visibility(world: World, scene: Scene) -> None:
    everyone = {Actor(u.id) for u in (scene.owner, scene.reader, scene.writer, scene.stranger)}
    unknown = Actor(UserId(new_id()))
    readers = await world.documents.filter_readers(scene.document.id, {*everyone, unknown})
    assert readers == {Actor(scene.owner.id), Actor(scene.reader.id), Actor(scene.writer.id)}

    await world.pipeline().reprocess_from(Actor(scene.owner.id), scene.document.id, Node.JUDGE)
    editors = {Actor(scene.owner.id), Actor(scene.writer.id)}
    assert await world.documents.filter_readers(scene.document.id, everyone) == editors
    assert await world.documents.filter_readers(DocumentId(new_id()), everyone) == set()
    assert await world.documents.filter_readers(scene.document.id, set()) == set()


async def test_views_carry_the_access(world: World, scene: Scene) -> None:
    expected = [
        (scene.owner, SpaceRole.EDIT),
        (scene.reader, SpaceRole.READ),
        (scene.writer, SpaceRole.EDIT),
    ]
    for user, access in expected:
        assert (await world.documents.view(Actor(user.id), scene.document.id)).access is access
        [view] = await world.documents.query(Actor(user.id), DocumentFilter())
        assert view.access is access and view.document.id == scene.document.id
    with pytest.raises(NotFoundError):
        await world.documents.view(Actor(scene.stranger.id), scene.document.id)
    assert await world.documents.query(Actor(scene.stranger.id), DocumentFilter()) == []


async def test_query_pages_newest_first(world: World, scene: Scene) -> None:
    """Newest first is the order of arrival, which is the ids', not the day a document was made:
    the one that came last stands first though it was made long before the others."""
    arrived = [scene.document.id]
    for number in range(4):
        received = await world.pipeline().receive(
            Actor(scene.owner.id),
            incoming(f"%PDF-1.7 page {number}".encode()),
            filename=f"{number}.pdf",
        )
        arrived.append(received.id)
    newest = max(arrived)  # by id: within a millisecond the ids do not follow the calls
    async with world.uow() as uow:
        stored = await uow.documents.get(newest)
        stored.created_at = builders.NOW - timedelta(days=400)
        await uow.documents.update(stored)
        await uow.commit()
    everything = await world.documents.query(Actor(scene.owner.id), DocumentFilter(), limit=500)
    ids = [view.document.id for view in everything]
    assert ids == sorted(arrived, reverse=True)
    first = await world.documents.query(Actor(scene.owner.id), DocumentFilter(), limit=2)
    rest = await world.documents.query(
        Actor(scene.owner.id), DocumentFilter(), after=first[-1].document.id, limit=200
    )
    assert [v.document.id for v in [*first, *rest]] == ids
    # Documents in processing are the owner's only.
    assert len(await world.documents.query(Actor(scene.reader.id), DocumentFilter())) == 1


async def test_downloads_need_read_access(world: World, scene: Scene, tmp_path: Path) -> None:
    target = tmp_path / "file"
    info = await world.documents.download(
        Actor(scene.reader.id), scene.document.id, DocumentFile.ORIGINAL, target
    )
    assert info == FileInfo("application/pdf", "electricity.pdf")
    assert target.read_bytes() == b"%PDF-1.7 electricity"
    with pytest.raises(NotFoundError):  # not made by the placeholder nodes
        await world.documents.download(
            Actor(scene.owner.id), scene.document.id, DocumentFile.ARCHIVE, target
        )
    await world.object_store.put(archive_key(scene.document.id), b"%PDF-A", content_type="x")
    info = await world.documents.download(
        Actor(scene.owner.id), scene.document.id, DocumentFile.ARCHIVE, target
    )
    assert info == FileInfo("application/pdf", "electricity.pdf")
    await world.object_store.put(preview_key(scene.document.id), b"RIFF", content_type="x")
    info = await world.documents.download(
        Actor(scene.writer.id), scene.document.id, DocumentFile.PREVIEW, target
    )
    assert info == FileInfo("image/webp", "electricity.webp")
    for file in DocumentFile:
        with pytest.raises(NotFoundError):
            await world.documents.download(
                Actor(scene.stranger.id), scene.document.id, file, target
            )


async def test_the_text_is_read_in_pieces(world: World, scene: Scene) -> None:
    text = "Strom März 84,20 €\n" * 5  # more than one piece, with non-ASCII characters
    await world.object_store.put(
        text_key(scene.document.id), text.encode(), content_type="text/markdown"
    )
    first = await world.documents.read_text(Actor(scene.reader.id), scene.document.id, limit=30)
    assert (first.text, first.offset, first.total_length) == (text[:30], 0, len(text))
    assert first.next_offset == 30
    last = await world.documents.read_text(
        Actor(scene.owner.id), scene.document.id, offset=len(text) - 10, limit=1000
    )
    assert (last.text, last.next_offset) == (text[-10:], None)
    beyond = await world.documents.read_text(
        Actor(scene.owner.id), scene.document.id, offset=len(text) + 5, limit=10
    )
    assert (beyond.text, beyond.next_offset) == ("", None)
    with pytest.raises(ValidationError):
        await world.documents.read_text(
            Actor(scene.owner.id), scene.document.id, offset=-1, limit=10
        )
    with pytest.raises(ValidationError):
        await world.documents.read_text(Actor(scene.owner.id), scene.document.id, limit=0)


async def test_a_piece_of_text_holds_at_most_what_the_service_allows(
    world: World, scene: Scene
) -> None:
    """None or a larger limit give a whole piece, for REST and MCP alike."""
    await world.object_store.put(
        text_key(scene.document.id), b"0123456789", content_type="text/markdown"
    )
    documents = DocumentService(
        world.uow, world.clock, world.object_store, text_max=4, zone=UTC_ZONE
    )
    assert documents.text_max == 4
    for limit in (None, 4, 5, 1000):
        piece = await documents.read_text(Actor(scene.reader.id), scene.document.id, limit=limit)
        assert (piece.text, piece.next_offset) == ("0123", 4)
    smaller = await documents.read_text(
        Actor(scene.reader.id), scene.document.id, offset=8, limit=1
    )
    assert (smaller.text, smaller.next_offset) == ("8", 9)


async def test_the_text_is_for_readers_only(world: World, scene: Scene) -> None:
    await world.object_store.put(
        text_key(scene.document.id), b"secret", content_type="text/markdown"
    )
    with pytest.raises(NotFoundError):
        await world.documents.read_text(Actor(scene.stranger.id), scene.document.id, limit=10)
    with pytest.raises(NotFoundError):
        await world.documents.read_text(Actor(scene.owner.id), DocumentId(new_id()), limit=10)


async def test_a_document_without_text_says_so(world: World, scene: Scene) -> None:
    await world.object_store.delete(text_key(scene.document.id))
    with pytest.raises(ConflictError, match="no text yet"):
        await world.documents.read_text(Actor(scene.owner.id), scene.document.id, limit=10)


async def test_the_structure_is_for_readers(world: World, scene: Scene) -> None:
    key = structure_key(scene.document.id)
    await world.object_store.put(key, b'{"name": "electricity"}', content_type="application/json")
    for user in (scene.owner, scene.reader):
        structure = await world.documents.read_structure(Actor(user.id), scene.document.id)
        assert structure == b'{"name": "electricity"}'
    with pytest.raises(NotFoundError):
        await world.documents.read_structure(Actor(scene.stranger.id), scene.document.id)
    await world.object_store.delete(key)
    with pytest.raises(ConflictError, match="no structure yet"):
        await world.documents.read_structure(Actor(scene.owner.id), scene.document.id)


async def test_editors_read_the_model_exchanges(world: World, scene: Scene) -> None:
    id = scene.document.id
    assert await world.documents.exchanges(Actor(scene.owner.id), id, Node.SIGNAL_LLM) == []
    call = ModelCall(system="s", user="u", answer="{}", model="m", usage={"prompt_tokens": 3})
    runs = [RunExchange(run=1, calls=(call,)), RunExchange(run=2, calls=(call, call))]
    await world.object_store.put(
        exchanges_key(id, Node.SIGNAL_LLM),
        json.dumps(exchanges_to_json(runs)).encode(),
        content_type="application/json",
    )
    assert await world.documents.exchanges(Actor(scene.owner.id), id, Node.SIGNAL_LLM) == runs
    assert await world.documents.exchanges(Actor(scene.owner.id), id, Node.FIELDS) == []
    assert await world.documents.exchanges(Actor(scene.writer.id), id, Node.SIGNAL_LLM) == runs
    for user in (scene.reader,):
        with pytest.raises(PermissionDeniedError):
            await world.documents.exchanges(Actor(user.id), id, Node.SIGNAL_LLM)
    with pytest.raises(NotFoundError):
        await world.documents.exchanges(Actor(scene.stranger.id), id, Node.SIGNAL_LLM)
    with pytest.raises(ValidationError, match="does not ask a language model"):
        await world.documents.exchanges(Actor(scene.owner.id), id, Node.PARSE)


async def test_a_document_is_found_by_the_end_of_its_id(world: World) -> None:
    """The last 8 characters (`.knowledge/decisions/2026-11-01-mcp.md`, decision 8), the
    random bits of a UUIDv7; among the documents the caller reads; an end several share names
    them."""
    owner, stranger = await world.user(), await world.user()
    space = await world.personal_space(owner)
    theirs = await world.personal_space(stranger)
    twin = "0123456789ab"
    one, two, hidden = (
        builders.processed(owner, space),
        builders.processed(owner, space),
        builders.processed(stranger, theirs),
    )
    one.title, two.title = "Strom März", "Strom April"
    one.id = DocumentId(UUID(hex="1" * 20 + twin))
    two.id = DocumentId(UUID(hex="2" * 20 + "ff" + twin[2:]))
    hidden.id = DocumentId(UUID(hex="3" * 20 + twin))
    async with world.uow() as uow:
        for document in (one, two, hidden):
            await uow.documents.add(document)
        await uow.commit()
    documents = world.documents

    assert await documents.resolve(Actor(owner.id), one.id.hex[-12:]) == one.id
    assert await documents.resolve(Actor(owner.id), str(two.id).upper()) == two.id
    assert await documents.resolve(Actor(owner.id), two.id.hex[-12:]) == two.id
    # The stranger's document shares the end, but the owner cannot read it.
    assert await documents.resolve(Actor(stranger.id), short_id(hidden.id)) == hidden.id
    with pytest.raises(ValidationError, match="fits several documents") as raised:
        await documents.resolve(Actor(owner.id), short_id(one.id))
    assert "0123456789ab (Strom März)" in str(raised.value)
    assert "ff23456789ab (Strom April)" in str(raised.value)
    with pytest.raises(NotFoundError):
        await documents.resolve(Actor(owner.id), "deadbeef")
    with pytest.raises(ValidationError, match="no document id"):
        await documents.resolve(Actor(owner.id), "1234")
