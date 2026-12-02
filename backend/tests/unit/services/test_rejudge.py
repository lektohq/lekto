"""Judging again what waits for a person once a name it proposed is known (`services._rejudge`):
a contact or document type made, renamed or given an alias processes the documents whose open
check proposed that name again from the judge."""

from collections import Counter
from collections.abc import Mapping
from datetime import date

from lekto.core.domain.classification import CONTACT, FieldCheck, checks_to_json
from lekto.core.domain.classification import DOCUMENT_TYPE as TYPE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.master_data import Contact
from lekto.core.domain.pipeline import Lane, Node, NodeResult, Outcome, ProcessingStatus
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.services._rejudge import REJUDGE_JOB, RejudgeJob
from lekto.core.services.pipeline import PipelineService
from tests.builders import NOW, incoming
from tests.unit.services.support import World


class Proposes:
    """The judge: proposes each document's names as new, by the document's file name (red for
    those in `red`); counts its runs."""

    def __init__(
        self, names: Mapping[str, Mapping[str, str]], *, red: frozenset[str] = frozenset()
    ):
        self.names = names
        self.red = red
        self.runs: Counter[str] = Counter()

    async def run(self, document: Document) -> NodeResult:
        name = document.original_filename
        self.runs[name] += 1
        checks = [new(field, proposed) for field, proposed in self.names[name].items()]
        reasons: tuple[Reason, ...] = (
            (because(ReasonCode.NOTHING_RECOGNISED),) if name in self.red else checks[0].reasons
        )
        return NodeResult(
            outcome=Outcome.FAILED if name in self.red else Outcome.UNCERTAIN,
            reasons=reasons,
            model_version="fake-llm 1",
            output={"fields": checks_to_json(checks)},
        )


def new(field: str, name: str) -> FieldCheck:
    """A check that proposes `name` as a new contact or type."""
    reason = (
        because(ReasonCode.CONTACT_NEW_PROPOSED, sender=name)
        if field == CONTACT
        else because(ReasonCode.TYPE_NEW_PROPOSED, type=name)
    )
    return FieldCheck(
        field=field,
        outcome=Outcome.UNCERTAIN,
        confidence=0.4,
        reasons=(reason,),
        proposed=name,
        new_name=name,
    )


async def received(
    world: World, judge: Proposes, *, red: bool = False
) -> tuple[User, PipelineService, dict[str, Document]]:
    """An admin's documents, one per name of `judge`, processed: each waits for a person."""
    admin = await world.user(role=Role.ADMIN)
    pipeline = world.pipeline({Node.JUDGE: judge})
    documents = {}
    for number, name in enumerate(judge.names):
        documents[name] = await pipeline.receive(
            Actor(admin.id), incoming(f"%PDF-1.7\n%{number}\n%%EOF\n".encode()), filename=name
        )
    await world.drain(pipeline)
    for name, document in documents.items():
        stored = await world.documents.get(Actor(admin.id), document.id)
        assert stored.processing.status is (
            ProcessingStatus.FAILED if name in judge.red else ProcessingStatus.REVIEW
        ), name
    return admin, pipeline, documents


def queued(world: World) -> list[RejudgeJob]:
    return [
        RejudgeJob.from_json(job.payload)
        for job in world.database.jobs.values()
        if job.kind == REJUDGE_JOB
    ]


async def test_making_a_contact_judges_again_the_documents_that_proposed_its_name(
    world: World,
) -> None:
    judge = Proposes(
        {
            "made-from.pdf": {CONTACT: "Muster Verkehrsbetriebe"},
            "same.pdf": {CONTACT: "muster verkehrsbetriebe "},
            "legal-form.pdf": {CONTACT: "Muster Verkehrsbetriebe GmbH"},
            "other.pdf": {CONTACT: "Muster Bank"},
            "saved.pdf": {CONTACT: "Muster Verkehrsbetriebe"},
            "type.pdf": {TYPE: "Muster Verkehrsbetriebe"},
        }
    )
    admin, pipeline, documents = await received(world, judge)
    # A person saved a value of one: its metadata are theirs, the judge does not derive them.
    await world.documents.change_metadata(
        Actor(admin.id),
        documents["saved.pdf"].id,
        DocumentChanges(document_date=date(2026, 3, 31)),
    )
    made = await world.master_data.create_contact(
        Actor(admin.id), "Muster Verkehrsbetriebe", spared=documents["made-from.pdf"].id
    )
    assert queued(world) == [
        RejudgeJob(CONTACT, made.id, ("Muster Verkehrsbetriebe",), documents["made-from.pdf"].id)
    ]
    await world.drain(pipeline)
    # Spared: the one it was made from (its reviewer decides), one a person saved, one that
    # proposed another name, and one that proposed the name for another field.
    assert judge.runs == {
        "made-from.pdf": 1,
        "same.pdf": 2,
        "legal-form.pdf": 2,
        "other.pdf": 1,
        "saved.pdf": 1,
        "type.pdf": 1,
    }
    (job,) = [job for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert job.result == {"judged_again": 2}
    # A later alias judges again only what proposed it: the spared one stays its reviewer's.
    await world.master_data.change_contact(Actor(admin.id), made.id, aliases=["MVB"])
    await world.drain(pipeline)
    assert judge.runs["made-from.pdf"] == 1


async def test_a_new_name_or_alias_of_a_contact_judges_again(world: World) -> None:
    judge = Proposes(
        {"alias.pdf": {CONTACT: "Muster Verkehr"}, "renamed.pdf": {CONTACT: "Muster Netz"}}
    )
    admin, pipeline, _ = await received(world, judge)
    contact = Contact.create(name="Muster Werke", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    # Only another spelling: nothing new to know, no job.
    await world.master_data.change_contact(Actor(admin.id), contact.id, name="muster werke")
    assert queued(world) == []
    await world.master_data.change_contact(Actor(admin.id), contact.id, aliases=["Muster Verkehr"])
    await world.drain(pipeline)
    assert judge.runs == {"alias.pdf": 2, "renamed.pdf": 1}
    await world.master_data.change_contact(Actor(admin.id), contact.id, name="Muster Netz")
    await world.drain(pipeline)
    assert judge.runs == {"alias.pdf": 2, "renamed.pdf": 2}


async def test_making_or_renaming_a_type_judges_again(world: World) -> None:
    judge = Proposes({"ticket.pdf": {TYPE: "Fahrkarte"}, "contact.pdf": {CONTACT: "Fahrkarte"}})
    admin, pipeline, _ = await received(world, judge)
    ticket = await world.master_data.create_document_type(Actor(admin.id), "Ticket")
    await world.drain(pipeline)
    assert judge.runs == {"ticket.pdf": 1, "contact.pdf": 1}
    # Only another spelling: nothing new to know.
    await world.master_data.change_document_type(Actor(admin.id), ticket.id, name="ticket")
    await world.drain(pipeline)
    assert len(queued(world)) == 1
    await world.master_data.change_document_type(Actor(admin.id), ticket.id, name="fahrkarte ")
    await world.drain(pipeline)
    assert judge.runs == {"ticket.pdf": 2, "contact.pdf": 1}
    await world.master_data.create_document_type(Actor(admin.id), "Muster Fahrkarte")
    await world.drain(pipeline)
    assert judge.runs == {"ticket.pdf": 2, "contact.pdf": 1}


async def test_a_red_document_is_judged_again(world: World) -> None:
    judge = Proposes({"red.pdf": {CONTACT: "Muster Bäckerei"}}, red=frozenset({"red.pdf"}))
    admin, pipeline, documents = await received(world, judge)
    stored = await world.documents.get(Actor(admin.id), documents["red.pdf"].id)
    assert stored.lane is Lane.RED
    await world.master_data.create_contact(Actor(admin.id), "Muster Bäckerei")
    await world.drain(pipeline)
    assert judge.runs == {"red.pdf": 2}


async def test_a_name_learned_on_confirming_judges_the_others_again(world: World) -> None:
    judge = Proposes(
        {"confirmed.pdf": {CONTACT: "Muster Verkehr"}, "waiting.pdf": {CONTACT: "Muster Verkehr"}}
    )
    admin, pipeline, documents = await received(world, judge)
    contact = Contact.create(name="Muster Verkehrsbetriebe", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    await pipeline.confirm(
        Actor(admin.id), documents["confirmed.pdf"].id, DocumentChanges(contact_id=contact.id)
    )
    await world.drain(pipeline)
    async with world.uow() as uow:
        assert (await uow.contacts.get(contact.id)).aliases == ["Muster Verkehr"]
    assert judge.runs == {"confirmed.pdf": 1, "waiting.pdf": 2}


async def test_a_contact_or_type_gone_meanwhile_judges_nothing(world: World) -> None:
    judge = Proposes({"a.pdf": {CONTACT: "Muster Werke", TYPE: "Fahrkarte"}})
    admin, pipeline, _ = await received(world, judge)
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Werke")
    kind = await world.master_data.create_document_type(Actor(admin.id), "Fahrkarte")
    await world.master_data.delete_contact(Actor(admin.id), contact.id)
    await world.master_data.delete_document_type(Actor(admin.id), kind.id)
    await world.drain(pipeline)
    assert judge.runs == {"a.pdf": 1}
    results = [job.result for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert results == [{"judged_again": 0}, {"judged_again": 0}]
