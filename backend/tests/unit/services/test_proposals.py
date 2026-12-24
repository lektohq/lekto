"""Who may not create a contact, document type or document tag proposes its name for a document;
who may create the kind sees the proposals, rejects one with a note or creates the name, by any
way, and Lekto then sets it in the documents of the proposal where they hold none, as their
proposer's change (`services.proposals`, `.knowledge/plans/roles-and-proposals.md`)."""

import asyncio
import contextlib
import logging
from datetime import timedelta
from typing import Any

import pytest

from lekto.adapters.outbound.memory.proposals import MemoryProposalRepository
from lekto.core.domain.documents import MAX_TAGS, Document, DocumentChanges
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.events import DocumentUpdated, ProposalChanged
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId, ProposalId, new_id
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.pipeline import Node, NodeResult, Outcome, ProcessingStatus
from lekto.core.domain.proposals import PROPOSAL_KIND, ProposalKind, ProposalStatus
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.services._proposals import SETTLE_JOB
from lekto.core.services._push_queue import PUSH_DELAY, PUSH_JOB
from lekto.core.services.documents import MetadataChange
from lekto.core.services.proposals import Existing, ProposalService
from tests import builders
from tests.unit.services.support import World

CONTACT, TYPE, TAG = ProposalKind.CONTACT, ProposalKind.DOCUMENT_TYPE, ProposalKind.TAG
NAME = "Muster Verkehrsbetriebe"


def _code(error: pytest.ExceptionInfo[Exception]) -> ReasonCode | None:
    reason = getattr(error.value, "reason", None)
    return None if reason is None else reason.code


async def _stored(
    world: World, owner: User, *, space: Space | None = None, contact: ContactId | None = None
) -> Document:
    """A processed document of `owner` (in their personal space unless `space` says)."""
    document = builders.run_pipeline(
        builders.document(owner, space or await world.personal_space(owner))
    )
    document.contact_id = contact
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    return document


async def _document(world: World, document: Document) -> Document:
    async with world.uow() as uow:
        return await uow.documents.get(document.id)


async def _pushed(world: World) -> list[tuple[str, dict[str, object]]]:
    """Who is told of which proposal (`user_id`, `params`), in the order queued."""
    jobs = await builders.queued_jobs(
        world.uow, PUSH_JOB, now=world.clock.now() + PUSH_DELAY + timedelta(seconds=1)
    )
    return [
        (str(job.payload["user_id"]), dict(job.payload["params"]))  # type: ignore[arg-type]
        for job in jobs
        if job.payload["kind"] == "proposals"
    ]


async def _deciders(world: World) -> tuple[User, User]:
    """An admin, and a clerk who may create document types alone (a role gives it)."""
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.roles.create(
        Actor(admin.id), "Types", [TokenRight.MANAGE_DOCUMENT_TYPES_CREATE], [clerk.id]
    )
    return admin, clerk


async def test_the_same_name_proposed_twice_is_one_proposal_with_both_documents(
    world: World,
) -> None:
    admin, clerk = await _deciders(world)
    kim, jo = await world.user("kim"), await world.user("jo")
    mine, theirs = await _stored(world, kim), await _stored(world, jo)

    first = await world.proposals.propose(Actor(kim.id), mine.id, CONTACT, f"  {NAME} ")
    world.clock.advance(timedelta(minutes=5))
    joined = await world.proposals.propose(Actor(jo.id), theirs.id, CONTACT, NAME.upper())
    assert joined.proposal.id == first.proposal.id
    assert joined.proposal.name == NAME
    assert joined.proposal.proposers == {kim.id, jo.id}
    # Each sees the documents they read, the others as a number, and only their proposers;
    # who decides sees every proposer.
    assert [item.id for item in joined.shown] == [theirs.id] and joined.hidden == 1
    assert joined.proposers == (jo.id,)
    seen = await world.proposals.list_proposals(Actor(admin.id))
    assert [(view.proposal.id, len(view.shown)) for view in seen] == [(first.proposal.id, 2)]
    assert seen[0].proposers == (kim.id, jo.id)

    # Who may create contacts hears of it once, when it opened; not who creates types alone.
    pushed = await _pushed(world)
    assert [user for user, _ in pushed] == [str(admin.id)]
    assert pushed[0][1] == {
        PROPOSAL_KIND: "contact",
        "proposal_id": str(first.proposal.id),
        "name": NAME,
        "by": kim.label,
    }
    assert await world.proposals.list_proposals(Actor(clerk.id)) == []
    events = [event for event in world.events() if isinstance(event, ProposalChanged)]
    assert [event.proposers for event in events] == [
        (kim.id,),
        tuple(sorted({kim.id, jo.id})),
    ]


def _slow_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold each look-up of a proposal by name until a second one is there, or briefly: what
    two units that do not wait for each other would both do."""
    arrived = 0
    both = asyncio.Event()
    original = MemoryProposalRepository.find_by_name

    async def find_by_name(self: MemoryProposalRepository, kind: ProposalKind, name: str) -> Any:
        nonlocal arrived
        found = await original(self, kind, name)
        arrived += 1
        if arrived >= 2:
            both.set()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(both.wait(), 0.2)
        return found

    monkeypatch.setattr(MemoryProposalRepository, "find_by_name", find_by_name)


async def test_two_persons_proposing_one_name_at_once_share_one_proposal(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    kim, jo = await world.user("kim"), await world.user("jo")
    mine, theirs = await _stored(world, kim), await _stored(world, jo)
    _slow_lookup(monkeypatch)

    await asyncio.gather(
        world.proposals.propose(Actor(kim.id), mine.id, CONTACT, NAME),
        world.proposals.propose(Actor(jo.id), theirs.id, CONTACT, NAME),
    )

    async with world.uow() as uow:
        proposal = await uow.proposals.find_by_name(CONTACT, NAME)
    assert proposal is not None
    assert {item.document_id for item in proposal.documents} == {mine.id, theirs.id}


async def test_a_name_proposed_while_it_is_created_is_refused_or_settled(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    _slow_lookup(monkeypatch)

    await asyncio.gather(
        world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME),
        world.master_data.create_contact(Actor(admin.id), NAME),
        return_exceptions=True,
    )

    assert await world.proposals.list_proposals(Actor(admin.id)) == []


async def test_creating_the_name_sets_it_where_the_field_is_empty(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim, jo = await world.user("kim"), await world.user("jo")
    other = await world.master_data.create_contact(Actor(admin.id), "Muster Stadt")
    empty, confirmed = await _stored(world, kim), await _stored(world, jo)
    await world.documents.change_metadata(
        Actor(jo.id), confirmed.id, DocumentChanges(document_date=builders.NOW.date())
    )
    held = await _stored(world, kim, contact=other.id)
    for owner, document in ((kim, empty), (jo, confirmed), (kim, held)):
        await world.proposals.propose(Actor(owner.id), document.id, CONTACT, NAME)
    assert (await _document(world, confirmed)).confirmed_at is not None
    world.database.outbox.clear()

    made = await world.master_data.create_contact(Actor(admin.id), NAME.lower())
    [view] = await world.proposals.list_proposals(Actor(admin.id), status=ProposalStatus.DONE)
    assert (view.proposal.made_id, view.proposal.decided_by) == (made.id, admin.id)
    assert await builders.drain(world.proposals) == 1

    assert (await _document(world, empty)).contact_id == made.id
    assert (await _document(world, confirmed)).contact_id == made.id  # also a confirmed one
    assert (await _document(world, held)).contact_id == other.id
    updated = [event for event in world.events() if isinstance(event, DocumentUpdated)]
    assert {event.document_id for event in updated} == {empty.id, confirmed.id}
    # The proposer's change, as by hand, but one nobody confirmed yet stays so, its review
    # open; a confirmed one stays confirmed.
    after = await _document(world, empty)
    assert after.confirmed_at is None and after.lane is empty.lane
    assert (await _document(world, confirmed)).confirmed_at is not None


async def test_a_type_and_a_tag_are_set_as_a_contact_is(world: World) -> None:
    admin, clerk = await _deciders(world)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    typed = await world.proposals.propose(Actor(kim.id), document.id, TYPE, "Fahrkarte")
    await world.proposals.propose(Actor(kim.id), document.id, TAG, "Reise")
    assert [view.proposal.id for view in await world.proposals.list_proposals(Actor(clerk.id))] == [
        typed.proposal.id
    ]

    kind = await world.master_data.create_document_type(
        Actor(clerk.id), "Fahrkarte", from_proposal=typed.proposal.id
    )
    tag = await world.master_data.create_tag(Actor(admin.id), "Reise")
    await builders.drain(world.proposals)
    after = await _document(world, document)
    assert after.document_type_id == kind.id and after.tag_ids == {tag.id}
    assert await world.proposals.list_proposals(Actor(admin.id)) == []


class _Unsure:
    """The judge: unsure of every document, which then waits for a person."""

    async def run(self, document: Document) -> NodeResult:
        return builders.UNCERTAIN


class _Fields:
    """The fields node: reads nothing; notes the type of each document it reads for."""

    def __init__(self) -> None:
        self.types: list[DocumentTypeId | None] = []

    async def run(self, document: Document) -> NodeResult:
        self.types.append(document.document_type_id)
        return NodeResult(outcome=Outcome.OK, model_version="fake-llm 1", output={})


async def _confirm_in_review(world: World, document: Document) -> None:
    """A person's decision on the metadata of a document in the review."""
    async with world.uow() as uow:
        waiting = await uow.documents.get(document.id)
        waiting.mark_confirmed(world.clock.now())
        assert waiting.processing.status is ProcessingStatus.REVIEW
        await uow.documents.update(waiting)
        await uow.commit()


async def test_a_type_set_in_a_waiting_document_has_its_fields_read(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    fields = _Fields()
    pipeline = world.pipeline({Node.JUDGE: _Unsure(), Node.FIELDS: fields})
    waiting = await pipeline.receive(
        Actor(kim.id), builders.incoming(b"%PDF-1.7\n%1\n%%EOF\n"), filename="ticket.pdf"
    )
    await world.drain(pipeline)
    assert (await _document(world, waiting)).processing.status is ProcessingStatus.REVIEW
    # In the review as well, but a person set metadata there: they are confirmed.
    decided = await pipeline.receive(
        Actor(kim.id), builders.incoming(b"%PDF-1.7\n%2\n%%EOF\n"), filename="second.pdf"
    )
    await world.drain(pipeline)
    await _confirm_in_review(world, decided)
    confirmed = await _stored(world, kim)
    await world.documents.change_metadata(
        Actor(kim.id), confirmed.id, DocumentChanges(document_date=builders.NOW.date())
    )
    for document in (waiting, decided, confirmed):
        await world.proposals.propose(Actor(kim.id), document.id, TYPE, "Fahrkarte")
    read = len(fields.types)

    kind = await world.master_data.create_document_type(Actor(admin.id), "Fahrkarte")
    assert await builders.drain(world.proposals) == 1
    await world.drain(pipeline)
    # The waiting one: its fields are read for the type, and it waits again, unconfirmed.
    assert fields.types[read:] == [kind.id]
    after = await _document(world, waiting)
    assert after.document_type_id == kind.id and after.confirmed_at is None
    assert after.processing.status is ProcessingStatus.REVIEW
    # The confirmed ones: the type is set, nothing is processed again.
    for document in (decided, confirmed):
        done = await _document(world, document)
        assert done.document_type_id == kind.id and done.processing.run == document.processing.run


async def test_a_name_that_exists_is_not_proposed(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    await world.master_data.create_contact(Actor(admin.id), "Muster Stadt", aliases=["Stadt"])
    await world.master_data.create_document_type(Actor(admin.id), "Rechnung")
    await world.master_data.create_tag(Actor(admin.id), "Reise")
    await world.master_data.create_tag(Actor(admin.id), "Energie", scope=TagScope.TOPIC)
    for kind, name, code in (
        (CONTACT, "stadt", ReasonCode.NAME_OF_CONTACT),
        (TYPE, "RECHNUNG", ReasonCode.NAME_TAKEN),
        (TAG, "reise", ReasonCode.NAME_TAKEN),
    ):
        with pytest.raises(ConflictError) as refused:
            await world.proposals.propose(Actor(kim.id), document.id, kind, name)
        assert _code(refused) is code
    # A topic of the name is no document tag.
    proposed = await world.proposals.propose(Actor(kim.id), document.id, TAG, "Energie")
    assert proposed.proposal.status is ProposalStatus.OPEN


async def test_a_name_is_one_proposal_regardless_of_runs_of_white_space(world: World) -> None:
    """A proposal keeps its name on one line: the same name with a run of spaces joins it, is
    caught as existing, and creating it so settles it."""
    admin = await world.user("admin", role=Role.ADMIN)
    kim, jo = await world.user("kim"), await world.user("jo")
    mine, theirs = await _stored(world, kim), await _stored(world, jo)
    first = await world.proposals.propose(Actor(kim.id), mine.id, CONTACT, "Muster  Verkehr")
    assert first.proposal.name == "Muster Verkehr"
    joined = await world.proposals.propose(Actor(jo.id), theirs.id, CONTACT, "muster\tverkehr")
    assert joined.proposal.id == first.proposal.id

    await world.master_data.create_document_type(Actor(admin.id), "Monats  Karte")
    with pytest.raises(ConflictError) as refused:
        await world.proposals.propose(Actor(kim.id), mine.id, TYPE, "Monats  Karte")
    assert _code(refused) is ReasonCode.NAME_TAKEN
    await world.master_data.create_contact(Actor(admin.id), "Stadt Werke")
    with pytest.raises(ConflictError) as refused:
        await world.proposals.propose(Actor(kim.id), mine.id, CONTACT, "Stadt   Werke")
    assert _code(refused) is ReasonCode.NAME_OF_CONTACT

    made = await world.master_data.create_contact(Actor(admin.id), "Muster  Verkehr")
    await builders.drain(world.proposals)
    assert (await _document(world, mine)).contact_id == made.id
    assert (await _document(world, theirs)).contact_id == made.id


async def test_a_stored_run_of_white_space_is_caught_as_existing(world: World) -> None:
    """A name stored with a run of spaces is the same name as the one proposed on one line."""
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    await world.master_data.create_document_type(Actor(admin.id), "Monats  Karte")
    await world.master_data.create_tag(Actor(admin.id), "Haus  Kosten")
    await world.master_data.create_contact(Actor(admin.id), "Stadt Werke", aliases=["Alt  Werke"])

    for kind, name, code in (
        (TYPE, "Monats Karte", ReasonCode.NAME_TAKEN),
        (TAG, "haus kosten", ReasonCode.NAME_TAKEN),
        (CONTACT, "Alt Werke", ReasonCode.NAME_OF_CONTACT),
    ):
        with pytest.raises(ConflictError) as refused:
            await world.proposals.propose(Actor(kim.id), document.id, kind, name)
        assert _code(refused) is code


async def test_a_proposal_whose_name_came_to_exist_says_what_it_is(world: World) -> None:
    """Made an alias or renamed to it, the name is no new one: the proposal stays open, says
    what it is already, and is left to be rejected; done it says nothing."""
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    document = await _stored(world, kim)
    proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    typed = await world.proposals.propose(Actor(kim.id), document.id, TYPE, "Fahrkarte")
    assert proposed.exists is None
    contact = await world.master_data.create_contact(
        Actor(admin.id), "Muster Verkehr AG", aliases=[NAME]
    )
    kind = await world.master_data.create_document_type(Actor(admin.id), "Ticket")
    await world.master_data.change_document_type(Actor(admin.id), kind.id, name="Fahrkarte")

    listed = {
        view.proposal.id: view for view in await world.proposals.list_proposals(Actor(admin.id))
    }
    assert listed[proposed.proposal.id].exists == Existing(contact.id, "Muster Verkehr AG")
    assert listed[typed.proposal.id].exists == Existing(kind.id, "Fahrkarte")
    seen = await world.proposals.list_proposals(Actor(kim.id), document=document.id)
    assert {view.exists for view in seen} == {
        Existing(contact.id, "Muster Verkehr AG"),
        Existing(kind.id, "Fahrkarte"),
    }
    rejected = await world.proposals.reject(Actor(admin.id), typed.proposal.id, "")
    assert rejected.exists == Existing(kind.id, "Fahrkarte")


async def test_who_proposes_edits_the_document(world: World) -> None:
    kim, reader = await world.user("kim"), await world.user("reader")
    office = await world.spaces.create(Actor(kim.id), "Office")
    await world.spaces.set_member(Actor(kim.id), office.id, reader.id, SpaceRole.READ)
    document = await _stored(world, kim, space=office)
    with pytest.raises(PermissionDeniedError):
        await world.proposals.propose(Actor(reader.id), document.id, CONTACT, NAME)
    stranger = await world.user("stranger")
    with pytest.raises(NotFoundError):
        await world.proposals.propose(Actor(stranger.id), document.id, CONTACT, NAME)

    proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    # Who reads the document sees its proposals; anybody else does not learn of them.
    of_it = await world.proposals.list_proposals(Actor(reader.id), document=document.id)
    assert [view.proposal.id for view in of_it] == [proposed.proposal.id]
    assert (await world.proposals.get(Actor(reader.id), proposed.proposal.id)).shown
    with pytest.raises(NotFoundError):
        await world.proposals.get(Actor(stranger.id), proposed.proposal.id)
    with pytest.raises(NotFoundError):
        await world.proposals.list_proposals(Actor(stranger.id), document=document.id)


async def test_a_rejection_tells_its_note_and_a_new_proposal_opens_it_again(world: World) -> None:
    admin, clerk = await _deciders(world)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    id = proposed.proposal.id

    # Who may not create contacts does not decide: the proposer, who reads its document, is
    # told so; anyone else learns nothing of it, as of none.
    with pytest.raises(PermissionDeniedError) as refused:
        await world.proposals.reject(Actor(kim.id), id, "No")
    assert _code(refused) is ReasonCode.RIGHT_MISSING
    for unknown in (id, ProposalId(new_id())):
        with pytest.raises(NotFoundError):
            await world.proposals.reject(Actor(clerk.id), unknown, "No")
    rejected = await world.proposals.reject(Actor(admin.id), id, "We have it as Muster Stadt.")
    assert rejected.proposal.status is ProposalStatus.REJECTED
    [seen] = await world.proposals.list_proposals(Actor(kim.id), document=document.id)
    assert seen.proposal.note == "We have it as Muster Stadt."
    assert seen.proposal.decided_by == admin.id
    assert await world.proposals.list_proposals(Actor(admin.id)) == []
    with pytest.raises(ConflictError) as decided:
        await world.proposals.reject(Actor(admin.id), id, "")
    assert _code(decided) is ReasonCode.PROPOSAL_DECIDED

    other = await _stored(world, kim)
    again = await world.proposals.propose(Actor(kim.id), other.id, CONTACT, NAME)
    assert again.proposal.id == id
    assert (again.proposal.status, again.proposal.note) == (ProposalStatus.OPEN, "")
    assert len(await _pushed(world)) == 1  # the same notification about it takes it in


async def test_who_joins_an_open_proposal_notifies_nobody_again(world: World) -> None:
    """Not even once the notification that it opened was sent."""
    await _deciders(world)
    kim, jo = await world.user("kim"), await world.user("jo")
    mine, theirs = await _stored(world, kim), await _stored(world, jo)
    await world.proposals.propose(Actor(kim.id), mine.id, CONTACT, NAME)
    assert len(await _pushed(world)) == 1
    world.clock.advance(PUSH_DELAY)
    await builders.drain(world.push)
    assert await _pushed(world) == []

    await world.proposals.propose(Actor(jo.id), theirs.id, CONTACT, NAME)
    assert await _pushed(world) == []


async def test_a_token_rejects_only_with_the_right_of_the_kind(world: World) -> None:
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    document = await _stored(world, kim)
    id = (await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)).proposal.id
    writes = frozenset({TokenRight.MASTER_DATA_WRITE})
    with pytest.raises(PermissionDeniedError) as refused:
        await world.proposals.reject(Actor(admin.id, writes), id, "No")
    assert _code(refused) is ReasonCode.TOKEN_LACKS_RIGHT
    allowed = Actor(admin.id, writes | {TokenRight.MANAGE_CONTACTS_CREATE})
    assert (await world.proposals.reject(allowed, id, "No")).proposal.note == "No"


async def test_a_name_proposed_again_after_it_went_begins_anew(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    first, second = await _stored(world, kim), await _stored(world, kim)
    proposed = await world.proposals.propose(Actor(kim.id), first.id, CONTACT, NAME)
    made = await world.master_data.create_contact(Actor(admin.id), NAME)
    await builders.drain(world.proposals)
    assert (await _document(world, first)).contact_id == made.id
    await world.master_data.change_contact(Actor(admin.id), made.id, name="Muster Bahn")

    again = await world.proposals.propose(Actor(kim.id), second.id, CONTACT, NAME)
    assert again.proposal.id == proposed.proposal.id
    assert again.proposal.status is ProposalStatus.OPEN
    # The document the name was set in is no longer one of it: it does not wait again.
    assert [item.id for item in again.shown] == [second.id] and again.hidden == 0
    assert await world.proposals.list_proposals(Actor(kim.id), document=first.id) == []


async def test_a_name_with_a_proposal_that_is_done_can_be_created_again(world: World) -> None:
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    document = await _stored(world, kim)
    await world.proposals.propose(Actor(kim.id), document.id, TYPE, "Fahrkarte")
    first = await world.master_data.create_document_type(Actor(admin.id), "Fahrkarte")
    await world.master_data.delete_document_type(Actor(admin.id), first.id)

    again = await world.master_data.create_document_type(Actor(admin.id), "Fahrkarte")
    [done] = await world.proposals.list_proposals(Actor(admin.id), status=ProposalStatus.DONE)
    assert done.proposal.made_id == first.id
    # Done, it does not say what the name is now.
    assert again.id != first.id and done.exists is None


async def test_a_job_sets_only_what_its_proposal_was_last_done_with(world: World) -> None:
    """The name went and was proposed and created again while the first job waited: the first
    does nothing, also in the document the second name was created from."""
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    one, two = await _stored(world, kim), await _stored(world, kim)
    await world.proposals.propose(Actor(kim.id), one.id, CONTACT, NAME)
    first = await world.master_data.create_contact(Actor(admin.id), NAME)
    await world.master_data.change_contact(Actor(admin.id), first.id, name="Muster Bahn")
    await world.proposals.propose(Actor(kim.id), two.id, CONTACT, NAME)
    await world.master_data.create_contact(Actor(admin.id), NAME, spared=two.id)

    assert await builders.drain(world.proposals) == 2
    assert (await _document(world, two)).contact_id is None


async def test_a_document_with_as_many_tags_as_it_may_have_takes_no_more(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    """It is left out, not tried and refused."""
    caplog.set_level(logging.INFO)
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    full, free = await _stored(world, kim), await _stored(world, kim)
    held = {
        (await world.master_data.create_tag(Actor(admin.id), f"T{n}")).id for n in range(MAX_TAGS)
    }
    await world.documents.change_metadata(
        Actor(kim.id), full.id, DocumentChanges(tag_ids=frozenset(held))
    )
    for each in (full, free):
        await world.proposals.propose(Actor(kim.id), each.id, TAG, "Reise")
    tag = await world.master_data.create_tag(Actor(admin.id), "Reise")

    assert await builders.drain(world.proposals) == 1
    assert (await _document(world, full)).tag_ids == held
    assert (await _document(world, free)).tag_ids == {tag.id}
    assert "proposal not set in a document" not in caplog.messages


async def test_creating_from_a_proposal_checks_it(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    document = await _stored(world, kim)
    proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    id = proposed.proposal.id
    with pytest.raises(ValidationError) as refused:
        await world.master_data.create_document_type(Actor(admin.id), NAME, from_proposal=id)
    assert _code(refused) is ReasonCode.PROPOSAL_OF_OTHER_KIND
    with pytest.raises(ValidationError) as refused:
        await world.master_data.create_tag(
            Actor(admin.id), NAME, scope=TagScope.TOPIC, from_proposal=id
        )
    assert _code(refused) is ReasonCode.PROPOSAL_OF_OTHER_KIND
    with pytest.raises(NotFoundError):
        await world.master_data.create_contact(
            Actor(admin.id), NAME, from_proposal=ProposalId(new_id())
        )
    # Who may not create contacts learns nothing of a contact's proposal, as of none.
    clerk = await world.user("clerk")
    await world.roles.create(
        Actor(admin.id), "Types", [TokenRight.MANAGE_DOCUMENT_TYPES_CREATE], [clerk.id]
    )
    with pytest.raises(NotFoundError):
        await world.master_data.create_document_type(Actor(clerk.id), NAME, from_proposal=id)
    # Nothing was created by the refused ones.
    assert [
        contact.name for contact in await world.master_data.list_contacts(Actor(admin.id))
    ] == []

    # Under another name, the proposal is still done; a second creation from it is refused.
    await world.proposals.reject(Actor(admin.id), id, "Spelt otherwise")
    made = await world.master_data.create_contact(
        Actor(admin.id), "Muster Verkehrsbetriebe AG", from_proposal=id
    )
    with pytest.raises(ConflictError) as decided:
        await world.master_data.create_contact(Actor(admin.id), "Other", from_proposal=id)
    assert _code(decided) is ReasonCode.PROPOSAL_DECIDED
    await builders.drain(world.proposals)
    assert (await _document(world, document)).contact_id == made.id


async def test_the_job_leaves_the_trash_lost_access_and_the_document_created_from(
    world: World,
) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    owner, kim = await world.user("owner"), await world.user("kim")
    office = await world.spaces.create(Actor(owner.id), "Office")
    await world.spaces.set_member(Actor(owner.id), office.id, kim.id, SpaceRole.EDIT)
    trashed, shared = await _stored(world, kim), await _stored(world, owner, space=office)
    spared, set_in = await _stored(world, kim), await _stored(world, kim)
    for document in (trashed, shared, spared, set_in):
        proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    await world.documents.delete(Actor(kim.id), trashed.id)
    await world.spaces.remove_member(Actor(owner.id), office.id, kim.id)
    # Out of the trash and the space, they are out of what Kim sees of the proposal.
    view = await world.proposals.get(Actor(kim.id), proposed.proposal.id)
    assert [item.id for item in view.shown] == [spared.id, set_in.id] and view.hidden == 1

    made = await world.master_data.create_contact(
        Actor(admin.id), NAME, spared=spared.id, from_proposal=proposed.proposal.id
    )
    [job] = await builders.queued_jobs(world.uow, SETTLE_JOB, now=world.clock.now())
    assert job.payload["spared"] == str(spared.id)
    await builders.drain(world.proposals)
    async with world.uow() as uow:
        in_trash = await uow.documents.find_in_trash(trashed.id)
    assert in_trash is not None and in_trash.contact_id is None
    assert (await _document(world, shared)).contact_id is None
    assert (await _document(world, spared)).contact_id is None
    assert (await _document(world, set_in)).contact_id == made.id


async def test_the_job_keeps_a_change_made_while_it_sets_the_name(world: World) -> None:
    """A tag the proposer adds while the job works out the document's tags stays: the job reads
    the document again and adds the created one to what it holds then."""
    admin, kim = await world.user("admin", role=Role.ADMIN), await world.user("kim")
    document = await _stored(world, kim)
    await world.proposals.propose(Actor(kim.id), document.id, TAG, "Reise")
    meanwhile = await world.master_data.create_tag(Actor(admin.id), "Urlaub")
    made = await world.master_data.create_tag(Actor(admin.id), "Reise")

    documents = world.documents
    change = documents.change_metadata
    raced: list[bool] = []

    async def racing(
        actor: Actor, id: DocumentId, changes: DocumentChanges, **options: Any
    ) -> MetadataChange:
        if not raced:  # between the job's reading and its change
            raced.append(True)
            await change(Actor(kim.id), id, DocumentChanges(tag_ids=frozenset({meanwhile.id})))
        return await change(actor, id, changes, **options)

    documents.change_metadata = racing  # type: ignore[method-assign]
    assert await builders.drain(ProposalService(world.uow, world.clock, documents)) == 1
    assert (await _document(world, document)).tag_ids == {meanwhile.id, made.id}

    stale = (await _document(world, document)).version - 1
    with pytest.raises(ConcurrencyError):
        await change(
            Actor(kim.id), document.id, DocumentChanges(tag_ids=frozenset()), based_on=stale
        )


async def test_a_purged_document_leaves_its_proposals(world: World) -> None:
    """An open proposal whose documents all went for good goes too, out of the lists."""
    admin = await world.user("admin", role=Role.ADMIN)
    kim = await world.user("kim")
    gone, kept = await _stored(world, kim), await _stored(world, kim)
    for document in (gone, kept):
        proposed = await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    alone = await world.proposals.propose(Actor(kim.id), gone.id, TYPE, "Ticket")
    world.database.outbox.clear()
    await world.delete_for_good(Actor(kim.id), gone.id)
    view = await world.proposals.get(Actor(admin.id), proposed.proposal.id)
    assert [item.document_id for item in view.proposal.documents] == [kept.id]
    with pytest.raises(NotFoundError):
        await world.proposals.get(Actor(admin.id), alone.proposal.id)
    listed = await world.proposals.list_proposals(Actor(admin.id))
    assert [item.proposal.id for item in listed] == [proposed.proposal.id]
    events = [event for event in world.events() if isinstance(event, ProposalChanged)]
    assert {event.proposal_id for event in events} == {proposed.proposal.id, alone.proposal.id}


async def test_only_who_may_create_the_kind_lists_and_hears(world: World) -> None:
    admin, clerk = await _deciders(world)
    kim, nobody = await world.user("kim"), await world.user("nobody")
    document = await _stored(world, kim)
    await world.proposals.propose(Actor(kim.id), document.id, CONTACT, NAME)
    typed = await world.proposals.propose(Actor(kim.id), document.id, TYPE, "Fahrkarte")
    assert await world.proposals.list_proposals(Actor(nobody.id)) == []
    assert [view.proposal.id for view in await world.proposals.list_proposals(Actor(clerk.id))] == [
        typed.proposal.id
    ]
    with pytest.raises(NotFoundError):
        await world.proposals.get(Actor(nobody.id), typed.proposal.id)
    told = {(user, params[PROPOSAL_KIND]) for user, params in await _pushed(world)}
    assert told == {
        (str(admin.id), "contact"),
        (str(admin.id), "document_type"),
        (str(clerk.id), "document_type"),
    }
    # Who may create the kind and proposes it anyway is not told of their own proposal.
    tagged = await world.proposals.propose(Actor(admin.id), document.id, TAG, "Reise")
    assert tagged.proposal.status is ProposalStatus.OPEN
    assert not [user for user, params in await _pushed(world) if params[PROPOSAL_KIND] == "tag"]
