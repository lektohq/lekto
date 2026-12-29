"""Changing many documents at once: the selection, the job and what it reports.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

import pytest

from lekto.adapters.outbound.memory.rules import MemoryBulkOperationRepository
from lekto.core.domain.bulk import MAX_IDS, BulkAction, BulkKind, BulkOperation
from lekto.core.domain.errors import (
    ConcurrencyError,
    NotFoundError,
    PermissionDeniedError,
    SearchUnavailableError,
    SpaceWriteDeniedError,
    ValidationError,
)
from lekto.core.domain.fields import FieldType, Money
from lekto.core.domain.ids import (
    BulkOperationId,
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
    new_id,
)
from lekto.core.domain.inbox import InboxTab
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.progress import ProgressStatus
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import ForceReview
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.search_index import MAX_CHECKED
from lekto.core.services import _progress, bulk
from lekto.core.services._jobs import CONFLICT_ATTEMPTS
from lekto.core.services.bulk import BulkService, Selection
from lekto.core.services.search import SearchItem, SearchMode, SearchPage, SearchService
from tests import builders
from tests.builders import incoming_pdf
from tests.conditions import IS_API, definition, has_tag
from tests.unit.services.rules_support import CHANGE, RuleWorld, rule_world
from tests.unit.services.support import World


@dataclass
class Hits:
    """A search that finds `found`, `page` at a time (the index's pages)."""

    found: list[SearchItem]
    asked: list[tuple[str, int]] = field(default_factory=list)
    at_least: bool = False  # the total is a lower bound (`SearchPage.total_at_least`)
    hits = SearchService.hits  # through the pages of `search` below

    async def search(
        self,
        actor: UserId,
        text: str,
        filter: DocumentFilter | None = None,
        *,
        offset: int = 0,
        limit: int = 20,
        all_users: bool = False,
        in_inbox: bool | None = None,
    ) -> SearchPage:
        self.asked.append((text, offset))
        items = self.found[offset : offset + 2]
        following = offset + 2
        return SearchPage(
            items=items,
            estimated_total=len(self.found),
            next_offset=following if following < len(self.found) else None,
            mode=SearchMode.WORDS,
            total_at_least=self.at_least,
        )


def service(r: RuleWorld, search: object = None) -> BulkService:
    return BulkService(
        r.world.uow,
        r.world.clock,
        r.documents,
        r.pipeline(),
        search,  # type: ignore[arg-type]
    )


def ids(*documents: object) -> Selection:
    return Selection(ids=tuple(document.id for document in documents))  # type: ignore[attr-defined]


async def test_tags_are_added_where_missing_and_the_others_are_skipped_with_why(
    world: World,
) -> None:
    r = await rule_world(world)
    owner, other = await world.user(), await world.user()
    tax = await r.tag("tax")
    readable = await world.spaces.create(Actor(other.id), "Readable")
    await world.spaces.set_member(Actor(other.id), readable.id, owner.id, SpaceRole.READ)
    first, tagged = await r.arrive(owner), await r.arrive(owner)
    await r.change(owner, tagged, tag_ids=frozenset({tax.id}))
    read_only = await r.arrive(other, space=readable.id)
    busy = await r.pipeline().receive(Actor(owner.id), incoming_pdf(), filename="Busy.pdf")
    gone = DocumentId(new_id())
    bulk_service = service(r)

    operation = await bulk_service.start(
        Actor(owner.id),
        Selection(ids=(first.id, tagged.id, read_only.id, busy.id, gone)),
        BulkAction(BulkKind.CHANGE_TAGS, add=frozenset({tax.id})),
    )
    assert operation.status is ProgressStatus.QUEUED
    assert await builders.drain(bulk_service) == 1

    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.status, done.position, done.changed, done.unchanged) == (
        ProgressStatus.DONE,
        5,
        1,
        1,
    )
    assert done.skipped == [
        (
            read_only.id,
            because(ReasonCode.NO_WRITE_ACCESS_TO_DOCUMENT, id=str(read_only.id)),
        ),
        (busy.id, because(ReasonCode.BEING_PROCESSED, id=str(busy.id))),
        (gone, because(ReasonCode.SKIP_NOT_AVAILABLE)),
    ]
    assert (await r.world.reload(first)).tag_ids == {tax.id}
    assert (await r.world.reload(read_only)).tag_ids == set()


async def test_tags_are_removed_and_contact_type_and_topic_set_or_cleared(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    tax, keep = await r.tag("tax"), await r.tag("keep")
    contact = await r.contact("ACME")
    document = await r.arrive(owner)
    await r.change(owner, document, tag_ids=frozenset({tax.id, keep.id}), contact_id=contact.id)
    bulk_service = service(r)

    for action in (
        BulkAction(BulkKind.CHANGE_TAGS, add=frozenset({keep.id}), remove=frozenset({tax.id})),
        BulkAction(BulkKind.SET_CONTACT, contact=None),
    ):
        await bulk_service.start(Actor(owner.id), ids(document), action)
    await builders.drain(bulk_service)

    stored = await r.world.reload(document)
    assert (stored.tag_ids, stored.contact_id) == ({keep.id}, None)
    again = await bulk_service.start(
        Actor(owner.id), ids(document), BulkAction(BulkKind.SET_DOCUMENT_TYPE, document_type=None)
    )
    await builders.drain(bulk_service)
    assert (
        await bulk_service.get(Actor(owner.id), again.id)
    ).unchanged == 1  # no type before either


async def test_a_field_is_set_where_its_type_has_it_and_removed_again(world: World) -> None:
    """The value is checked once at the start and kept in its JSON form; a document whose type
    the field does not apply to is skipped with why; one with the value already is unchanged."""
    r = await rule_world(world)
    owner = await world.user()
    invoice, letter = await r.document_type("Invoice"), await r.document_type("Letter")
    total = await r.field("Total", FieldType.AMOUNT, document_type_ids=[invoice.id])
    first, second, other = [await r.arrive(owner) for _ in range(3)]
    for document, type_ in ((first, invoice), (second, invoice), (other, letter)):
        await r.change(owner, document, document_type_id=type_.id)
    await r.change(owner, second, fields={total.id: Money(Decimal("12.5"), "EUR")})
    bulk_service = service(r)

    operation = await bulk_service.start(
        Actor(owner.id),
        ids(first, second, other),
        BulkAction(
            BulkKind.SET_FIELD, field=total.id, value={"amount": "12.50", "currency": "EUR"}
        ),
    )
    assert operation.action.value == {"amount": "12.50", "currency": "EUR"}
    await builders.drain(bulk_service)

    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.changed, done.unchanged) == (1, 1)
    assert done.skipped == [(other.id, because(ReasonCode.FIELD_NOT_FOR_TYPE, field="Total"))]
    assert (await r.world.reload(first)).fields == {total.id: Money(Decimal("12.50"), "EUR")}

    removed = await bulk_service.start(
        Actor(owner.id), ids(first, other), BulkAction(BulkKind.SET_FIELD, field=total.id)
    )
    await builders.drain(bulk_service)
    done = await bulk_service.get(Actor(owner.id), removed.id)
    assert (done.changed, done.unchanged, done.skipped) == (1, 1, [])
    assert (await r.world.reload(first)).fields == {}

    with pytest.raises(ValidationError):
        await bulk_service.start(
            Actor(owner.id),
            ids(first),
            BulkAction(BulkKind.SET_FIELD, field=total.id, value="twelve"),
        )


async def test_a_field_deleted_after_the_start_skips_the_documents_and_the_job_goes_on(
    world: World,
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    total = await r.field("Total", FieldType.NUMBER)
    first, second = await r.arrive(owner), await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(
        Actor(owner.id),
        ids(first, second),
        BulkAction(BulkKind.SET_FIELD, field=total.id, value="3"),
    )

    await world.master_data.delete_field(Actor(r.admin.id), total.id)
    await builders.drain(bulk_service)

    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.status, done.position, done.changed) == (ProgressStatus.DONE, 2, 0)
    assert done.skipped == [
        (first.id, because(ReasonCode.SKIP_NOT_AVAILABLE)),
        (second.id, because(ReasonCode.SKIP_NOT_AVAILABLE)),
    ]


async def test_what_an_action_names_is_checked_once_when_it_starts(world: World) -> None:
    """A tag, contact, type, topic, space or field that does not exist is told at the start, not
    with every document; what fits its kind is all an action takes."""
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    for action in (
        BulkAction(BulkKind.CHANGE_TAGS, add=frozenset({TagId(new_id())})),
        BulkAction(BulkKind.SET_CONTACT, contact=ContactId(new_id())),
        BulkAction(BulkKind.SET_DOCUMENT_TYPE, document_type=DocumentTypeId(new_id())),
        BulkAction(BulkKind.SET_TOPIC, topic=TagId(new_id())),
        BulkAction(BulkKind.MOVE, space=SpaceId(new_id())),
        BulkAction(BulkKind.SET_FIELD, field=FieldId(new_id())),
    ):
        with pytest.raises(NotFoundError):
            await bulk_service.start(Actor(owner.id), ids(document), action)
    # A space the person neither sees nor hands over to is none, one they only read is refused,
    # as when moving one document: at the start, not skipped with every document.
    stranger = await world.user()
    theirs = await world.spaces.create(Actor(stranger.id), "Theirs")
    with pytest.raises(NotFoundError):
        await bulk_service.start(
            Actor(owner.id), ids(document), BulkAction(BulkKind.MOVE, space=theirs.id)
        )
    read_only = await world.spaces.create(Actor(stranger.id), "Shared")
    await world.spaces.set_member(Actor(stranger.id), read_only.id, owner.id, SpaceRole.READ)
    with pytest.raises(SpaceWriteDeniedError):
        await bulk_service.start(
            Actor(owner.id), ids(document), BulkAction(BulkKind.MOVE, space=read_only.id)
        )
    with pytest.raises(ValidationError, match="move takes no add"):
        BulkAction(BulkKind.MOVE, space=SpaceId(new_id()), add=frozenset({TagId(new_id())}))
    with pytest.raises(ValidationError, match="confirm takes no contact, node"):
        BulkAction(BulkKind.CONFIRM, contact=ContactId(new_id()), node=Node.OCR)
    with pytest.raises(ValidationError, match="name the field"):
        BulkAction(BulkKind.SET_FIELD)
    with pytest.raises(ValidationError, match="set_contact takes no value"):
        BulkAction(BulkKind.SET_CONTACT, value=True)


async def test_a_selection_by_filter_takes_what_the_person_reaches(world: World) -> None:
    r = await rule_world(world)
    owner, other = await world.user(), await world.user()
    mine = [await r.arrive(owner) for _ in range(3)]
    await r.arrive(other)
    bulk_service = service(r)

    operation = await bulk_service.start(
        Actor(owner.id), Selection(), BulkAction(BulkKind.SET_TOPIC, topic=None)
    )
    assert set(operation.documents) == {document.id for document in mine}

    with pytest.raises(PermissionDeniedError):
        await bulk_service.start(
            Actor(owner.id), Selection(all_users=True), BulkAction(BulkKind.CONFIRM)
        )
    everyone = await bulk_service.start(
        Actor(r.admin.id), Selection(all_users=True), BulkAction(BulkKind.CONFIRM)
    )
    assert len(everyone.documents) == 4
    # With ids too, every user's documents are an admin's to name.
    with pytest.raises(PermissionDeniedError):
        await bulk_service.start(
            Actor(owner.id),
            Selection(ids=(mine[0].id,), all_users=True),
            BulkAction(BulkKind.CONFIRM),
        )
    named = await bulk_service.start(
        Actor(r.admin.id),
        Selection(ids=(mine[0].id,), all_users=True),
        BulkAction(BulkKind.CONFIRM),
    )
    assert named.documents == (mine[0].id,)


async def test_a_selection_by_filter_takes_the_inbox_as_the_list_does(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    documents = [await r.arrive(owner) for _ in range(2)]
    async with world.uow() as uow:
        await uow.inbox.mark_seen(owner.id, documents[0].id, world.clock.now())
        await uow.commit()
    bulk_service = service(r)
    for in_inbox in (True, False):
        listed = await r.documents.query(Actor(owner.id), DocumentFilter(), in_inbox=in_inbox)
        operation = await bulk_service.start(
            Actor(owner.id), Selection(in_inbox=in_inbox), BulkAction(BulkKind.CONFIRM)
        )
        assert set(operation.documents) == {item.document.id for item in listed}
        assert len(operation.documents) == 1


async def test_a_selection_takes_one_tab_of_the_inbox(world: World) -> None:
    """Each document that stands under it, in however many groups; none of another tab."""
    r = await rule_world(world)
    owner = await world.user()
    green, *others = [await r.arrive(owner) for _ in range(3)]
    async with world.uow() as uow:
        for arrived in others:
            document = await uow.documents.get(arrived.id)
            document.lane = Lane.YELLOW
            await uow.documents.update(document)
        await uow.commit()
    bulk_service = service(r)
    for tab, expected in ((InboxTab.REVIEW, others), (InboxTab.NEW, [green])):
        operation = await bulk_service.start(
            Actor(owner.id), Selection(in_inbox=tab), BulkAction(BulkKind.CONFIRM)
        )
        assert set(operation.documents) == {document.id for document in expected}
    with pytest.raises(ValidationError):  # nothing stands there
        await bulk_service.start(
            Actor(owner.id), Selection(in_inbox=InboxTab.INTERVENE), BulkAction(BulkKind.CONFIRM)
        )


def test_a_selection_takes_ids_or_a_filter_and_words_not_both() -> None:
    ids = (DocumentId(new_id()),)
    for selection in (
        {"text": "Rechnung"},
        {"filter": DocumentFilter(lanes=frozenset({Lane.GREEN}))},
        {"in_inbox": True},
    ):
        with pytest.raises(ValidationError) as caught:
            Selection(ids=ids, **selection)
        assert caught.value.reason == because(ReasonCode.BULK_IDS_AND_FILTER)


async def test_an_unexpected_error_ends_the_operation_and_tells_the_admins(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As every job given up (`JobRunner.end`)."""
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(
        Actor(owner.id), ids(document), BulkAction(BulkKind.CONFIRM)
    )

    async def broken(id: object) -> bool:
        raise RuntimeError("broken")

    monkeypatch.setattr(bulk_service._work, "next_document", broken)
    assert await bulk_service.run_next_job()
    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.status, done.error) == (ProgressStatus.FAILED, "stopped by an internal error")
    told = [job.payload["params"] for job in world.pushes(PushKind.JOB_FAILED)]
    assert told == [{"kind": bulk.BULK_JOB}]


async def test_a_concurrent_change_while_the_job_is_held_runs_it_again_at_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The operation goes on at once, not stopped and not left waiting for its lease to run
    out; the fifth in a row stops it."""
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(
        Actor(owner.id), ids(document), BulkAction(BulkKind.CONFIRM)
    )
    next_document = bulk_service._work.next_document
    conflicts = [ConcurrencyError("deadlock")]

    async def once(id: BulkOperationId) -> bool:
        if conflicts:
            raise conflicts.pop()
        return await next_document(id)

    monkeypatch.setattr(bulk_service._work, "next_document", once)
    assert await bulk_service.run_next_job()
    (job,) = world.jobs_of(bulk.BULK_JOB)
    assert (job.status, job.run_at) == (JobStatus.QUEUED, world.clock.now())
    assert await bulk_service.run_next_job()
    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.status, done.position, done.error) == (ProgressStatus.DONE, 1, None)

    again = await bulk_service.start(Actor(owner.id), ids(document), BulkAction(BulkKind.CONFIRM))
    conflicts.extend(ConcurrencyError("deadlock") for _ in range(CONFLICT_ATTEMPTS))
    await builders.drain(bulk_service)
    stopped = await bulk_service.get(Actor(owner.id), again.id)
    assert (stopped.status, stopped.error) == (
        ProgressStatus.FAILED,
        "stopped by an internal error",
    )


async def test_a_document_counts_as_changed_though_its_record_had_to_wait(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The document is hidden, then the database is held as that is recorded: it is recorded
    again, not found hidden already."""
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(Actor(owner.id), ids(document), BulkAction(BulkKind.HIDE))
    update = MemoryBulkOperationRepository.update
    conflicts = [ConcurrencyError("the database is locked")]

    async def held(self: MemoryBulkOperationRepository, operation: BulkOperation) -> None:
        if conflicts:
            raise conflicts.pop()
        await update(self, operation)

    monkeypatch.setattr(MemoryBulkOperationRepository, "update", held)
    await builders.drain(bulk_service)
    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.changed, done.unchanged, conflicts) == (1, 0, [])


async def test_a_selection_is_bounded(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    r = await rule_world(world)
    owner = await world.user()
    await r.arrive(owner)
    await r.arrive(owner)
    bulk_service = service(r)
    confirm = BulkAction(BulkKind.CONFIRM)

    too_many = tuple(DocumentId(new_id()) for _ in range(MAX_IDS + 1))
    with pytest.raises(ValidationError) as raised:
        await bulk_service.start(Actor(owner.id), Selection(ids=too_many), confirm)
    assert raised.value.reason == because(ReasonCode.BULK_TOO_MANY, max=MAX_IDS)
    monkeypatch.setattr(bulk, "MAX_DOCUMENTS", 1)
    with pytest.raises(ValidationError):
        await bulk_service.start(Actor(owner.id), Selection(), confirm)
    with pytest.raises(ValidationError):
        await bulk_service.start(Actor(owner.id), Selection(ids=()), confirm)


async def test_a_selection_by_words_takes_every_hit_the_search_reaches(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    found = [await r.arrive(owner) for _ in range(5)]
    hits = Hits(
        [
            SearchItem(document=document, access=SpaceRole.EDIT, score=None, snippet=())
            for document in found
        ]
    )

    operation = await service(r, hits).start(
        Actor(owner.id), Selection(text="Rechnung"), BulkAction(BulkKind.CONFIRM)
    )

    assert operation.documents == tuple(document.id for document in found)
    assert hits.asked == [("Rechnung", 0), ("Rechnung", 2), ("Rechnung", 4)]
    with pytest.raises(SearchUnavailableError):
        await service(r).start(
            Actor(owner.id), Selection(text="Rechnung"), BulkAction(BulkKind.CONFIRM)
        )


async def test_a_selection_by_words_whose_hits_are_not_all_known_is_refused(
    world: World,
) -> None:
    """With a filter the index does not hold, a search checks the first `MAX_CHECKED` hits of
    the index; where it has more, an action would change fewer documents than the selection
    holds."""
    r = await rule_world(world)
    owner = await world.user()
    found = [await r.arrive(owner) for _ in range(3)]
    items = [
        SearchItem(document=document, access=SpaceRole.EDIT, score=None, snippet=())
        for document in found
    ]
    hits = Hits(items, at_least=True)
    left_out = DocumentFilter(not_spaces=frozenset({SpaceId(new_id())}))

    with pytest.raises(ValidationError) as refused:
        await service(r, hits).start(
            Actor(owner.id),
            Selection(filter=left_out, text="Rechnung"),
            BulkAction(BulkKind.CONFIRM),
        )

    assert refused.value.reason == because(ReasonCode.BULK_SEARCH_TOO_WIDE, max=MAX_CHECKED)


async def test_confirming_ends_the_reviews_rules_asked_of_green_documents(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    paid = await r.tag("paid")
    await r.personal_rule(
        owner,
        definition("Check", has_tag(paid.id), ForceReview("check"), triggers=CHANGE),
    )
    asked, plain = await r.arrive(owner), await r.arrive(owner)
    await r.change(owner, asked, tag_ids=frozenset({paid.id}))
    assert (await r.world.reload(asked)).under_review
    bulk_service = service(r)

    await bulk_service.start(Actor(owner.id), ids(asked, plain), BulkAction(BulkKind.CONFIRM))
    await builders.drain(bulk_service)

    stored = await r.world.reload(asked)
    assert (stored.lane, stored.reviews, stored.processing.run) == (Lane.GREEN, (), 1)


async def test_move_confirm_reprocess_and_delete_go_through_the_services(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    archive = await world.spaces.create(Actor(owner.id), "Archive")
    await r.personal_rule(owner, definition("Check", IS_API, ForceReview("check")))
    waiting, filed = await r.arrive(owner), await r.arrive(owner)
    assert (waiting.lane, filed.lane) == (Lane.YELLOW, Lane.YELLOW)
    bulk_service = service(r)

    await bulk_service.start(Actor(owner.id), ids(waiting, filed), BulkAction(BulkKind.CONFIRM))
    await builders.drain(bulk_service)
    assert (await r.world.reload(waiting)).lane is None  # processing goes on, as by hand
    await world.drain(r.pipeline())
    assert (await r.world.reload(waiting)).lane is Lane.GREEN

    await bulk_service.start(
        Actor(owner.id), ids(filed), BulkAction(BulkKind.MOVE, space=archive.id)
    )
    await builders.drain(bulk_service)
    assert (await r.world.reload(filed)).space_id == archive.id

    await bulk_service.start(
        Actor(owner.id), ids(filed), BulkAction(BulkKind.REPROCESS, node=Node.APPLY_RULES)
    )
    await builders.drain(bulk_service)
    assert (await r.world.reload(filed)).lane is None  # processing again

    deleting = await bulk_service.start(
        Actor(owner.id), ids(waiting, filed), BulkAction(BulkKind.DELETE)
    )
    await builders.drain(bulk_service)
    assert (
        await bulk_service.get(Actor(owner.id), deleting.id)
    ).changed == 2  # also while processing
    async with world.uow() as uow:
        assert await uow.documents.find(waiting.id) is None


async def test_the_job_hands_back_after_a_batch_and_continues(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    tax = await r.tag("tax")
    documents = [await r.arrive(owner) for _ in range(5)]
    monkeypatch.setattr(_progress, "BATCH", 2)
    bulk_service = service(r)

    operation = await bulk_service.start(
        Actor(owner.id), ids(*documents), BulkAction(BulkKind.CHANGE_TAGS, add=frozenset({tax.id}))
    )

    assert await builders.drain(bulk_service) == 3
    done = await bulk_service.get(Actor(owner.id), operation.id)
    assert (done.status, done.changed) == (ProgressStatus.DONE, 5)


async def test_a_deactivated_person_stops_the_operation(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(
        Actor(owner.id), ids(document), BulkAction(BulkKind.CONFIRM)
    )
    await r.deactivate(owner)

    await builders.drain(bulk_service)

    done = await bulk_service.get(Actor(r.admin.id), operation.id)
    assert (done.status, done.position, done.error) == (
        ProgressStatus.FAILED,
        0,
        "the user is no longer active",
    )


async def test_only_its_person_and_admins_follow_an_operation(world: World) -> None:
    r = await rule_world(world)
    owner, other = await world.user(), await world.user()
    document = await r.arrive(owner)
    bulk_service = service(r)
    operation = await bulk_service.start(
        Actor(owner.id), ids(document), BulkAction(BulkKind.CONFIRM)
    )

    with pytest.raises(NotFoundError):
        await bulk_service.get(Actor(other.id), operation.id)
    assert (await bulk_service.get(Actor(r.admin.id), operation.id)).id == operation.id


async def test_an_operation_works_with_the_rights_it_was_started_with(world: World) -> None:
    """The worker acts as the token the operation came through: an admin's token without
    `admin:documents_all` changes nothing of another user's (`.knowledge/plans/token-rights.md`)."""
    r = await rule_world(world)
    admin, owner = await world.user(role=Role.ADMIN), await world.user()
    tax = await r.tag("tax")
    document = await r.arrive(owner)
    bulk_service = service(r)
    action = BulkAction(BulkKind.CHANGE_TAGS, add=frozenset({tax.id}))

    limited = Actor(admin.id, frozenset({TokenRight.DOCUMENTS_WRITE}))
    operation = await bulk_service.start(limited, ids(document), action)
    assert operation.rights == limited.rights
    assert await builders.drain(bulk_service) == 1
    done = await bulk_service.get(Actor(admin.id), operation.id)
    assert (done.changed, [id for id, _ in done.skipped]) == (0, [document.id])
    assert (await r.world.reload(document)).tag_ids == set()

    reaching = Actor(admin.id, frozenset({TokenRight.ADMIN_DOCUMENTS_ALL}))
    operation = await bulk_service.start(reaching, ids(document), action)
    assert await builders.drain(bulk_service) == 1
    assert (await bulk_service.get(Actor(admin.id), operation.id)).changed == 1
    assert (await r.world.reload(document)).tag_ids == {tax.id}


async def test_resubmit_hide_and_unhide_go_through_the_services(world: World) -> None:
    r = await rule_world(world)
    owner = await world.user()
    first, second = await r.arrive(owner), await r.arrive(owner)
    bulk_service = service(r)
    today = r.documents.today()
    with pytest.raises(ValidationError) as refused:
        await bulk_service.start(
            Actor(owner.id),
            ids(first),
            BulkAction(BulkKind.RESUBMIT, day=today - timedelta(days=1)),
        )
    assert refused.value.reason.code is ReasonCode.RESUBMISSION_IN_PAST
    with pytest.raises(ValidationError, match="name the day"):
        BulkAction(BulkKind.RESUBMIT)
    with pytest.raises(ValidationError, match="hide takes no day"):
        BulkAction(BulkKind.HIDE, day=today)

    await r.documents.resubmit(Actor(owner.id), first.id, today, "alt")
    day = today + timedelta(days=7)
    resubmitting = await bulk_service.start(
        Actor(owner.id), ids(first, second), BulkAction(BulkKind.RESUBMIT, day=day, note="neu")
    )
    await builders.drain(bulk_service)
    assert (await bulk_service.get(Actor(owner.id), resubmitting.id)).changed == 2
    for document in (first, second):
        resubmission = (await r.world.reload(document)).resubmission
        assert resubmission is not None and (resubmission.day, resubmission.note) == (day, "neu")
    again = await bulk_service.start(
        Actor(owner.id), ids(first, second), BulkAction(BulkKind.RESUBMIT, day=day, note="neu")
    )
    await builders.drain(bulk_service)
    done = await bulk_service.get(Actor(owner.id), again.id)
    assert (done.changed, done.unchanged) == (0, 2)  # the same day and note stand already
    other_note = await bulk_service.start(
        Actor(owner.id), ids(first), BulkAction(BulkKind.RESUBMIT, day=day, note="anders")
    )
    await builders.drain(bulk_service)
    assert (await bulk_service.get(Actor(owner.id), other_note.id)).changed == 1

    hiding = await bulk_service.start(Actor(owner.id), ids(first), BulkAction(BulkKind.HIDE))
    await builders.drain(bulk_service)
    assert (await bulk_service.get(Actor(owner.id), hiding.id)).changed == 1
    assert (await r.world.reload(first)).hidden is not None
    showing = await bulk_service.start(
        Actor(owner.id), ids(first, second), BulkAction(BulkKind.UNHIDE)
    )
    await builders.drain(bulk_service)
    done = await bulk_service.get(Actor(owner.id), showing.id)
    assert (done.changed, done.unchanged) == (1, 1)
    assert (await r.world.reload(first)).hidden is None
