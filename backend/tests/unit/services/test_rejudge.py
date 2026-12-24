"""Judging again what waits for a person once a name it proposed, or an identifier it shows, is
known (`services._rejudge`): a contact or document type made, renamed or given an alias processes
the documents whose open check proposed that name again from the judge; a contact given an
identifier those whose open check of the contact stands beside a fact that is it.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import pytest

from lekto.adapters.outbound.memory.facts import MemoryDocumentFactRepository
from lekto.adapters.outbound.memory.master_data import MemoryContactRepository
from lekto.core.domain.classification import CONTACT, FieldCheck, checks_to_json
from lekto.core.domain.classification import DOCUMENT_TYPE as TYPE
from lekto.core.domain.document_facts import DocumentFact, rejected
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource, Key
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.master_data import Contact
from lekto.core.domain.pipeline import REJUDGE, Lane, Node, NodeResult, Outcome, ProcessingStatus
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import AskWebhook, Trigger
from lekto.core.domain.users import Role, User
from lekto.core.services._rejudge import REJUDGE_JOB, RejudgeJob
from lekto.core.services.master_data import replace_learned_identifiers
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.profiles import ContactNumber, ProfileChanges, ProfileService
from tests.builders import NOW, incoming, queued_jobs
from tests.unit.domain.facts_support import fact
from tests.unit.services.flows import answer_task, arrive, run_due, sent_to
from tests.unit.services.rules_support import add_tags, channel_api, definition, rule_world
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


class Sure:
    """The judge sure of each document: proposes nothing; counts its runs by file name."""

    def __init__(self) -> None:
        self.runs: Counter[str] = Counter()

    async def run(self, document: Document) -> NodeResult:
        self.runs[document.original_filename] += 1
        return NodeResult(outcome=Outcome.OK, model_version="fake-llm 1", output={"fields": []})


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


async def queued(world: World) -> list[RejudgeJob]:
    """The jobs that wait to judge again, as they read their payloads."""
    jobs = await queued_jobs(world.uow, REJUDGE_JOB, now=world.clock.now())
    return [RejudgeJob.from_json(job.payload) for job in jobs]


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
    assert await queued(world) == [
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
    assert await queued(world) == []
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
    assert await queued(world) == []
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


@pytest.mark.parametrize("read", ["Muster Verkehr", "Muster  Verkehr", "Muster\nVerkehr"])
async def test_a_name_learned_on_confirming_judges_the_others_again(
    world: World, read: str
) -> None:
    # The alias as the contact keeps it, on one line, is what the others are judged against.
    judge = Proposes({"confirmed.pdf": {CONTACT: read}, "waiting.pdf": {CONTACT: read}})
    admin, pipeline, documents = await received(world, judge)
    contact = Contact.create(name="Muster Verkehrsbetriebe", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    await pipeline.confirm(
        Actor(admin.id), documents["confirmed.pdf"].id, DocumentChanges(contact_id=contact.id)
    )
    assert [job.names for job in await queued(world)] == [("Muster Verkehr",)]
    await world.drain(pipeline)
    async with world.uow() as uow:
        assert (await uow.contacts.get(contact.id)).aliases == ["Muster Verkehr"]
    assert judge.runs == {"confirmed.pdf": 1, "waiting.pdf": 2}


async def test_judging_again_keeps_the_answers_of_a_rule_s_webhook(world: World) -> None:
    # As after a confirmation, whoever operates the webhook answers each question once:
    # also when a person confirms after judging again.
    url = "http://node-red.lan:1880/lekto"
    r = await rule_world(world)
    owner = await world.user()
    hook = await world.webhooks.create(
        Actor(owner.id), name="Node-RED", url=url, event_types=[], signed=False
    )
    tag = await r.tag("bezahlt")
    await r.personal_rule(
        owner,
        definition(
            "Paid",
            channel_api(),
            AskWebhook("flow", hook.webhook.id),
            add_tags(tag.id),
            triggers=(Trigger.INGEST,),
        ),
    )
    judge = Proposes({"a.pdf": {CONTACT: "Muster Verkehrsbetriebe"}})
    pipeline = r.pipeline(classify=judge)
    document = await arrive(world, pipeline, owner.id)
    (request,) = sent_to(world, url)
    answer = json.dumps({"status": "ok", "producer": "node-red", "answer": {}})
    assert (await answer_task(world, request, answer.encode())).problem is None
    await run_due(world, pipeline)
    made = await world.master_data.create_contact(Actor(r.admin.id), "Muster Verkehrsbetriebe")
    await run_due(world, pipeline)
    assert judge.runs == {"a.pdf": 2}
    assert len(sent_to(world, url)) == 1
    stored = await r.stored(document)
    assert stored.processing.status is ProcessingStatus.REVIEW and tag.id in stored.tag_ids
    await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges(contact_id=made.id))
    await run_due(world, pipeline)
    assert len(sent_to(world, url)) == 1
    stored = await r.stored(document)
    assert stored.lane is Lane.GREEN and tag.id in stored.tag_ids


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


async def test_a_name_taken_away_meanwhile_judges_nothing(world: World) -> None:
    judge = Proposes({"alias.pdf": {CONTACT: "Muster Verkehr"}})
    admin, pipeline, _ = await received(world, judge)
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    await world.drain(pipeline)
    assert judge.runs == {"alias.pdf": 1}
    # The alias is queued and taken away before the job runs: no name of the contact now.
    await world.master_data.change_contact(Actor(admin.id), contact.id, aliases=["Muster Verkehr"])
    await world.master_data.change_contact(Actor(admin.id), contact.id, aliases=[])
    assert [job.names for job in await queued(world)] == [("Muster Verkehr",)]
    await world.drain(pipeline)
    assert judge.runs == {"alias.pdf": 1}
    results = [job.result for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert results[-1] == {"judged_again": 0}


async def test_a_job_that_cannot_be_read_fails_at_once(world: World) -> None:
    async with world.uow() as uow:
        await uow.jobs.enqueue(REJUDGE_JOB, {"field": CONTACT}, run_at=world.clock.now())
        await uow.commit()
    await world.drain()
    (job,) = [job for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert job.status is JobStatus.FAILED
    assert job.last_error is not None and job.last_error.startswith("invalid payload")


async def test_an_attempt_that_fails_runs_again_later(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    judge = Proposes({"a.pdf": {CONTACT: "Muster Werke"}})
    admin, pipeline, _ = await received(world, judge)
    await world.master_data.create_contact(Actor(admin.id), "Muster Werke")

    async def gone(*args: object) -> None:
        raise OSError("the database is gone")

    monkeypatch.setattr(MemoryContactRepository, "find", gone)
    await world.drain(pipeline)
    (job,) = [job for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert job.status is JobStatus.QUEUED and job.run_at > world.clock.now()
    assert job.last_error is not None and "OSError" in job.last_error
    monkeypatch.undo()
    world.clock.advance(timedelta(days=1))
    await world.drain(pipeline)
    assert judge.runs == {"a.pdf": 2}
    assert world.database.jobs[job.id].result == {"judged_again": 1}


async def test_a_document_that_is_processed_meanwhile_is_left_alone(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Listed while it waits, processed again by a person before its turn: not judged again
    on top of that."""
    judge = Proposes({"number.pdf": {CONTACT: "Muster Absender"}})
    admin, pipeline, documents = await received(world, judge)
    await showing(world, documents, number=(NUMBER,))
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    await world.drain(pipeline)
    document = documents["number.pdf"]
    read = MemoryDocumentFactRepository.of_documents

    async def reprocessed(
        self: MemoryDocumentFactRepository, ids: Sequence[DocumentId]
    ) -> dict[DocumentId, list[DocumentFact]]:
        monkeypatch.setattr(MemoryDocumentFactRepository, "of_documents", read)
        await pipeline.reprocess_from(Actor(admin.id), document.id, Node.JUDGE)
        return await read(self, ids)

    await world.master_data.add_identifier(Actor(admin.id), contact.id, Identifier(*NUMBER))
    monkeypatch.setattr(MemoryDocumentFactRepository, "of_documents", reprocessed)
    await world.drain(pipeline)
    results = [job.result for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert results[-1] == {"judged_again": 0}
    assert judge.runs == {"number.pdf": 2}  # the person's run only
    log = await world.documents.processing_log(Actor(admin.id), document.id)
    assert [entry for entry in log if entry.result.model_version == REJUDGE] == []


async def test_only_an_open_check_of_the_judge_is_judged_again(world: World) -> None:
    """A check of another node that proposed the name decides nothing the judge would."""
    judge = Sure()
    fields = Proposes({"a.pdf": {CONTACT: "Muster Werke"}})
    admin = await world.user(role=Role.ADMIN)
    pipeline = world.pipeline({Node.JUDGE: judge, Node.FIELDS: fields})
    document = await pipeline.receive(
        Actor(admin.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.drain(pipeline)
    stored = await world.documents.get(Actor(admin.id), document.id)
    assert stored.processing.status is ProcessingStatus.REVIEW
    await world.master_data.create_contact(Actor(admin.id), "Muster Werke")
    await world.drain(pipeline)
    assert judge.runs == {"a.pdf": 1}
    results = [job.result for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert results == [{"judged_again": 0}]


NUMBER = (IdentifierKind.CUSTOMER_NUMBER, "12345")
CONTRACT = (IdentifierKind.CONTRACT_NUMBER, "12345")
OTHER_NUMBER = (IdentifierKind.CUSTOMER_NUMBER, "67890")
DOMAIN = (IdentifierKind.EMAIL_DOMAIN, "muster.example")
SUBDOMAIN = (IdentifierKind.EMAIL_DOMAIN, "rechnung.muster.example")


async def showing(
    world: World, documents: Mapping[str, Document], **shown: tuple[Key, ...]
) -> None:
    """The documents (by file name, without `.pdf`) show these facts, as found."""
    async with world.uow() as uow:
        for name, keys in shown.items():
            await uow.document_facts.replace_found(
                documents[f"{name}.pdf"].id, [fact(key) for key in keys]
            )
        await uow.commit()


async def test_an_identifier_given_to_a_contact_judges_again_what_shows_it(
    world: World,
) -> None:
    judge = Proposes(
        {
            "attached-from.pdf": {CONTACT: "Muster Absender"},
            "number.pdf": {CONTACT: "Muster Absender"},
            "contract.pdf": {CONTACT: "Muster Absender"},
            "rejected.pdf": {CONTACT: "Muster Absender"},
            "other.pdf": {CONTACT: "Muster Absender"},
            "type-only.pdf": {TYPE: "Fahrkarte"},
            "saved.pdf": {CONTACT: "Muster Absender"},
        }
    )
    admin, pipeline, documents = await received(world, judge)
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    await showing(
        world,
        documents,
        **{
            "attached-from": (NUMBER,),
            "number": (NUMBER,),
            "contract": (CONTRACT,),  # a customer number is the contract number of its value
            "rejected": (NUMBER,),
            "other": (OTHER_NUMBER,),
            "type-only": (NUMBER,),
            "saved": (NUMBER,),
        },
    )
    async with world.uow() as uow:
        await uow.document_facts.decide(documents["rejected.pdf"].id, rejected(fact(NUMBER)))
        await uow.commit()
    await world.documents.change_metadata(
        Actor(admin.id), documents["saved.pdf"].id, DocumentChanges(document_date=date(2026, 3, 31))
    )
    await world.drain(pipeline)
    spared = documents["attached-from.pdf"].id
    await world.master_data.add_identifier(
        Actor(admin.id), contact.id, Identifier(*NUMBER), spared=spared
    )
    assert await queued(world) == [RejudgeJob(CONTACT, contact.id, (), spared, (NUMBER,))]
    await world.drain(pipeline)
    # Spared: the one it was attached from, one whose fact a person rejected, one that shows
    # another number, one whose contact is not open, and one a person saved.
    assert judge.runs == {
        "attached-from.pdf": 1,
        "number.pdf": 2,
        "contract.pdf": 2,
        "rejected.pdf": 1,
        "other.pdf": 1,
        "type-only.pdf": 1,
        "saved.pdf": 1,
    }
    results = [job.result for job in world.database.jobs.values() if job.kind == REJUDGE_JOB]
    assert results[-1] == {"judged_again": 2}
    # Attached again it counted already: nothing is judged again.
    await world.master_data.add_identifier(Actor(admin.id), contact.id, Identifier(*NUMBER))
    assert await queued(world) == []


async def test_identifiers_of_a_contact_made_or_changed_judge_again(world: World) -> None:
    judge = Proposes(
        {
            "made-from.pdf": {CONTACT: "Muster Absender"},
            "number.pdf": {CONTACT: "Muster Absender"},
            "domain.pdf": {CONTACT: "Muster Absender"},
        }
    )
    admin, pipeline, documents = await received(world, judge)
    await showing(
        world,
        documents,
        **{"made-from": (NUMBER,), "number": (NUMBER,), "domain": (SUBDOMAIN,)},
    )
    spared = documents["made-from.pdf"].id
    contact = await world.master_data.create_contact(
        Actor(admin.id), "Muster Bank", identifiers=[Identifier(*NUMBER)], spared=spared
    )
    assert await queued(world) == [
        RejudgeJob(CONTACT, contact.id, ("Muster Bank",), spared, (NUMBER,))
    ]
    await world.drain(pipeline)
    assert judge.runs == {"made-from.pdf": 1, "number.pdf": 2, "domain.pdf": 1}
    # A domain entered stands for its subdomains; the number it had counted already.
    await world.master_data.change_contact(
        Actor(admin.id), contact.id, identifiers=[Identifier(*NUMBER), Identifier(*DOMAIN)]
    )
    assert await queued(world) == [RejudgeJob(CONTACT, contact.id, (), None, (DOMAIN,))]
    await world.drain(pipeline)
    assert judge.runs == {"made-from.pdf": 1, "number.pdf": 2, "domain.pdf": 2}


async def test_an_identifier_learned_by_training_judges_again(world: World) -> None:
    judge = Proposes({"number.pdf": {CONTACT: "Muster Absender"}})
    admin, pipeline, documents = await received(world, judge)
    await showing(world, documents, number=(NUMBER,))
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    learned = Identifier(*NUMBER, source=IdentifierSource.LEARNED)
    async with world.uow() as uow:
        await replace_learned_identifiers(uow, {contact.id: [learned]}, now=NOW)
        await uow.commit()
    assert RejudgeJob(CONTACT, contact.id, (), None, (NUMBER,)) in await queued(world)
    await world.drain(pipeline)
    assert judge.runs == {"number.pdf": 2}
    # Learned again by the next training: it counted already.
    async with world.uow() as uow:
        await replace_learned_identifiers(uow, {contact.id: [learned]}, now=NOW)
        await uow.commit()
    assert await queued(world) == []


async def test_a_number_entered_in_a_profile_judges_again(world: World) -> None:
    # A user's number at a contact counts for it as one entered there.
    judge = Proposes({"number.pdf": {CONTACT: "Muster Absender"}})
    admin, pipeline, documents = await received(world, judge)
    await showing(world, documents, number=(NUMBER,))
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    profiles = ProfileService(world.uow, world.clock, zone=world.zone)
    numbers = ProfileChanges(numbers=[ContactNumber(contact.id, Identifier(*NUMBER))])
    await profiles.update(Actor(admin.id), admin.id, numbers)
    assert RejudgeJob(CONTACT, contact.id, (), None, (NUMBER,)) in await queued(world)
    await world.drain(pipeline)
    assert judge.runs == {"number.pdf": 2}
    # Entered again it counted already: nothing is judged again.
    await profiles.update(Actor(admin.id), admin.id, numbers)
    assert await queued(world) == []


async def test_an_identifier_rejected_meanwhile_judges_nothing(world: World) -> None:
    judge = Proposes({"number.pdf": {CONTACT: "Muster Absender"}})
    admin, pipeline, documents = await received(world, judge)
    await showing(world, documents, number=(NUMBER,))
    contact = await world.master_data.create_contact(Actor(admin.id), "Muster Bank")
    learned = Identifier(*NUMBER, source=IdentifierSource.LEARNED)
    async with world.uow() as uow:
        await replace_learned_identifiers(uow, {contact.id: [learned]}, now=NOW)
        await uow.commit()
    await world.master_data.reject_identifier(Actor(admin.id), contact.id, NUMBER)
    await world.drain(pipeline)
    assert judge.runs == {"number.pdf": 1}


def test_a_job_keeps_its_identifiers_and_reads_one_from_before_them() -> None:
    id = new_id()
    job = RejudgeJob(CONTACT, id, ("Muster Bank",), DocumentId(id), (NUMBER, DOMAIN))
    assert RejudgeJob.from_json(job.to_json()) == job
    before = job.to_json()
    del before["identifiers"]
    assert RejudgeJob.from_json(before).identifiers == ()
    with pytest.raises(ValueError, match="no identifiers belong to document_type"):
        RejudgeJob(TYPE, id, (), None, (NUMBER,))


@pytest.mark.parametrize("identifiers", ["12345", [["customer_number"]], [["no_kind", "1"]]])
def test_a_job_with_identifiers_that_are_none_is_refused(identifiers: object) -> None:
    payload = RejudgeJob(CONTACT, new_id(), ()).to_json() | {"identifiers": identifiers}
    with pytest.raises((TypeError, ValueError)):
        RejudgeJob.from_json(payload)  # type: ignore[arg-type]
