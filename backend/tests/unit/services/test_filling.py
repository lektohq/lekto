"""The fields that come with another type of a done document are read beside processing: the
values as always checked, the document as it is, and what is unsure back for a person
(`services.filling`).

Why it is built so: `.knowledge/architecture/fields-of-another-type.md`."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakeLanguageModel
from lekto.core.domain.bulk import BulkAction, BulkKind
from lekto.core.domain.classification import CHECKS, checks_of, checks_to_json, field_key
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import InvalidTransitionError, LanguageModelError
from lekto.core.domain.exchanges import exchanges_from_json
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.ids import FieldId
from lekto.core.domain.imports import IMPORTED
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.json_value import JsonObject, as_list
from lekto.core.domain.master_data import Assignment, DocumentType
from lekto.core.domain.pipeline import (
    CHANGED,
    RULES_CHANGE,
    TEMPLATE_FIELDS,
    TRIGGER,
    TRIGGER_TYPE,
    Lane,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    AddTags,
    ConditionField,
    Operator,
    RuleScope,
    SetTitle,
)
from lekto.core.domain.users import Role, User
from lekto.core.domain.webhooks import ModelCallKind, ModelCallRole
from lekto.core.ports.llm import StructuredRequest
from lekto.core.services._filling import FILL_JOB
from lekto.core.services.bulk import Selection
from lekto.core.services.classification.signals import PROPOSAL
from lekto.core.services.objects import exchanges_key
from lekto.core.services.rules.running import provenance, values_of_person
from tests import builders
from tests.conditions import cond, definition
from tests.unit.services.classification_support import INVOICE, proposal
from tests.unit.services.support import World

ANSWERS: Mapping[str, JsonObject] = {
    "Fällig am": {"value": "2026-04-15", "evidence": "Zahlbar bis 15.04.2026."},
    "Rechnungsbetrag": {
        "value": {"amount": "84.20", "currency": "EUR"},
        "evidence": "Gesamtbetrag | 84,20 €",
    },
    "Rechnungsnummer": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
}
"""What the model reads of each field of an invoice; nothing of any other."""
NOTHING: JsonObject = {"value": None, "evidence": None}
AMOUNT = Money(Decimal("84.20"), "EUR")


class Reads(FakeLanguageModel):
    """The model: answers for the fields it is asked for, by their names in the task."""

    def __init__(self, **answers: JsonObject) -> None:
        super().__init__(self._answer)
        self.answers = {**ANSWERS, **{name.replace("_", " "): it for name, it in answers.items()}}
        self.down = False
        self.unfit = False
        self.asked: list[list[str]] = []

    def _answer(self, request: StructuredRequest) -> JsonObject | str:
        if self.down:
            raise LanguageModelError("no route to the model")
        if self.unfit:
            return "I cannot read this."
        schema: Any = request.schema
        keys = list(schema["properties"]["fields"]["properties"])
        names = [
            next(
                line.split(": ", 1)[1].split(" (")[0].strip('"')
                for line in request.task.splitlines()
                if line.lstrip("- ").startswith(f"{key}: ")
            )
            for key in keys
        ]
        self.asked.append(names)
        return {
            "fields": {
                key: self.answers.get(name, NOTHING) for key, name in zip(keys, names, strict=True)
            }
        }


@dataclass
class Filling:
    """A contract of `owner`, done and confirmed, whose text is an invoice's; `invoice` needs
    its number and amount, not its due date."""

    world: World
    owner: User
    contract: DocumentType
    invoice: DocumentType
    fields: dict[str, FieldDefinition]
    document: Document
    model: Reads

    @classmethod
    async def of(cls, world: World, **answers: JsonObject) -> Filling:
        model = Reads(**answers)
        world.swap(language_model=model)
        owner = await world.user("anna", role=Role.ADMIN)
        contract, invoice = builders.document_type("Vertrag"), builders.document_type("Rechnung")
        fields = {
            "Laufzeit": builders.field("Laufzeit", FieldType.TEXT, document_type_ids=[contract.id]),
            "Fällig am": builders.field(
                "Fällig am", FieldType.DATE, document_type_ids=[invoice.id]
            ),
            "Rechnungsbetrag": builders.field(
                "Rechnungsbetrag",
                FieldType.AMOUNT,
                document_type_ids=[invoice.id],
                required_types=[invoice.id],
            ),
            "Rechnungsnummer": builders.field(
                "Rechnungsnummer",
                FieldType.TEXT,
                document_type_ids=[invoice.id],
                required_types=[invoice.id],
            ),
            "Bezahlt": builders.field("Bezahlt", FieldType.BOOLEAN),
        }
        await world.add(contract, invoice, *fields.values())
        document = builders.processed(owner, await world.personal_space(owner))
        document.apply_changes(
            DocumentChanges(
                document_type_id=contract.id, fields={fields["Laufzeit"].id: "12 Monate"}
            ),
            {field.id: field for field in fields.values()},
            world.clock.now(),
        )
        document.mark_confirmed(world.clock.now())
        await world.add(document)
        await world.put_text(document, INVOICE)
        return cls(world, owner, contract, invoice, fields, document, model)

    def id(self, name: str) -> FieldId:
        return self.fields[name].id

    async def change(self, **changes: Any) -> Document:
        """The owner changes the document by hand; the fields by their names."""
        named = changes.pop("fields", {})
        change = DocumentChanges(
            fields={self.id(name): value for name, value in named.items()}, **changes
        )
        changed = await self.world.documents.change_metadata(
            Actor(self.owner.id), self.document.id, change, read_fields=True
        )
        self.world.clock.advance(timedelta(minutes=1))
        return changed.document

    async def retyped(self, **changes: Any) -> Document:
        """The document as an invoice, once its fields are read."""
        await self.change(document_type_id=self.invoice.id, **changes)
        return await self.fill()

    async def fill(self) -> Document:
        await builders.drain(self.world.filling)
        return await self.world.reload(self.document)

    async def log(self) -> list[NodeRun]:
        async with self.world.uow() as uow:
            return await uow.processing_log.list_for(self.document.id)

    async def filled(self) -> list[NodeRun]:
        """The entries of the readings beside processing."""
        return [entry for entry in await self.log() if entry.fills]

    def held(self, document: Document) -> dict[str, object]:
        return {
            name: document.fields[item.id]
            for name, item in self.fields.items()
            if item.id in document.fields
        }

    def waiting(self) -> int:
        return len(self.world.jobs_of(FILL_JOB, status=JobStatus.QUEUED))


READ = {"Fällig am": date(2026, 4, 15), "Rechnungsbetrag": AMOUNT, "Rechnungsnummer": "R-2026-0815"}


async def test_the_fields_of_the_new_type_are_read_and_the_document_stays_as_it_is(
    world: World,
) -> None:
    f = await Filling.of(world)
    changed = await f.change(document_type_id=f.invoice.id)
    # The type stands at once; the job waits, with the document done as it was.
    assert changed.document_type_id == f.invoice.id and f.held(changed) == {}
    assert changed.lane is Lane.GREEN and f.waiting() == 1

    after = await f.fill()
    assert f.held(after) == READ
    # One request, for the fields that came with the type, not for the global one.
    assert f.model.asked == [["Fällig am", "Rechnungsbetrag", "Rechnungsnummer"]]
    assert after.lane is Lane.GREEN and after.done
    assert after.confirmed_at == changed.confirmed_at
    assert after.processing.run == changed.processing.run
    assert after.title == changed.title

    [entry] = await f.filled()
    assert (entry.result.outcome, entry.result.model_version) == (Outcome.OK, f.model.model)
    assert entry.result.input[TRIGGER] == TRIGGER_TYPE
    log = await f.log()
    read = {field_key(f.id(name)) for name in READ}
    # They are the model's values, nobody's decision.
    assert read <= set(provenance(log, after).model_values)
    assert not read & (provenance(log, after).person | values_of_person(log, after))
    assert f.waiting() == 0


async def test_what_a_person_enters_or_empties_meanwhile_is_theirs(world: World) -> None:
    f = await Filling.of(world)
    # Entered with the type, and left empty with it: neither is asked for.
    await f.change(document_type_id=f.invoice.id, fields={"Rechnungsnummer": "mine"})
    await f.change(fields={"Fällig am": date(2026, 5, 1)})
    await f.change(fields={"Fällig am": None})
    after = await f.fill()
    assert f.held(after) == {"Rechnungsnummer": "mine", "Rechnungsbetrag": AMOUNT}
    assert f.model.asked == [["Rechnungsbetrag"]]


async def test_what_changes_while_the_model_reads_is_kept(world: World) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    answer = f.model.complete

    async def slow(request: StructuredRequest) -> Any:
        found = await answer(request)
        await f.change(fields={"Rechnungsnummer": "mine", "Rechnungsbetrag": None})
        return found

    f.model.complete = slow  # type: ignore[method-assign]
    after = await f.fill()
    assert f.held(after) == {"Fällig am": date(2026, 4, 15), "Rechnungsnummer": "mine"}
    [entry] = await f.filled()
    assert [check.field for check in checks_of(entry.result)] == [field_key(f.id("Fällig am"))]


async def test_an_unsure_value_brings_the_document_back_for_a_person(world: World) -> None:
    f = await Filling.of(world, Rechnungsnummer=NOTHING)  # required, and not found
    before = await f.change(document_type_id=f.invoice.id)
    after = await f.fill()
    # What is sure is set; the rest waits, and the document is yellow with it.
    assert f.held(after) == {name: READ[name] for name in ("Fällig am", "Rechnungsbetrag")}
    assert after.lane is Lane.YELLOW and after.processing.status is ProcessingStatus.REVIEW
    assert after.confirmed_at == before.confirmed_at
    # The step keeps the times of its run: the days until the change are none it took.
    step, ran = after.processing.nodes[Node.FIELDS], before.processing.nodes[Node.FIELDS]
    assert (step.started_at, step.finished_at) == (ran.started_at, ran.finished_at)
    review = await world.documents.review(Actor(f.owner.id), f.document.id)
    [open_node] = review.open
    assert open_node.node is Node.FIELDS
    assert [check.field for check in open_node.fields] == [field_key(f.id("Rechnungsnummer"))]

    pipeline = world.pipeline()
    await pipeline.confirm(
        Actor(f.owner.id),
        f.document.id,
        DocumentChanges(fields={f.id("Rechnungsnummer"): "R-1"}),
    )
    await world.drain(pipeline)
    done = await world.reload(f.document)
    assert done.done and done.lane is Lane.GREEN
    assert f.held(done) == READ | {"Rechnungsnummer": "R-1"}
    log = await f.log()
    assert provenance(log, done).person >= {field_key(f.id("Rechnungsnummer"))}
    assert field_key(f.id("Rechnungsbetrag")) not in values_of_person(log, done)


async def test_an_optional_field_the_document_does_not_show_stays_empty(world: World) -> None:
    f = await Filling.of(world, **{"Fällig_am": NOTHING})
    after = await f.retyped()
    assert f.held(after) == {name: READ[name] for name in ("Rechnungsbetrag", "Rechnungsnummer")}
    assert after.lane is Lane.GREEN


async def test_what_the_model_read_before_is_taken_over_without_asking_it(world: World) -> None:
    """It proposed the invoice on arrival, a person made it a contract, and now corrects that."""
    f = await Filling.of(world)
    written = {"Fällig am": "15.04.2026", "Rechnungsbetrag": "84,20 €"}
    fields: JsonObject = {
        str(f.id(name)): answer | {"value": written.get(name, answer["value"])}
        for name, answer in ANSWERS.items()
    }
    answered = proposal() | {"fields": fields}
    signal = NodeResult(outcome=Outcome.OK, model_version="fake-llm 0", output={PROPOSAL: answered})
    async with world.uow() as uow:
        await uow.processing_log.append(builders.node_run(f.document, Node.SIGNAL_LLM, signal))
        await uow.commit()
    after = await f.retyped()
    assert f.held(after) == READ
    assert f.model.requests == []


async def test_a_read_value_sets_off_the_change_rules(world: World) -> None:
    f = await Filling.of(world)
    actor = Actor(f.owner.id)
    due_tag = await world.master_data.create_tag(actor, "Fällig")
    held_tag = await world.master_data.create_tag(actor, "Beleg")
    has_due = cond(ConditionField.FIELD, Operator.PRESENT, field_id=f.id("Fällig am"))
    is_invoice = cond(ConditionField.DOCUMENT_TYPE, Operator.IS, str(f.invoice.id))
    for name, when, tag in (("due", has_due, due_tag), ("held", is_invoice, held_tag)):
        await world.rules.create(
            actor, RuleScope.GLOBAL, definition(name, when, AddTags(frozenset({tag.id})))
        )
    await f.change(document_type_id=f.invoice.id)
    # It held with the type; the owner takes its tag off again.
    assert (await world.reload(f.document)).tag_ids == {held_tag.id}
    await f.change(tag_ids=frozenset())
    after = await f.fill()
    # Only the rule that became true with the values acted.
    assert after.tag_ids == {due_tag.id}
    entry = [item for item in await f.log() if item.result.model_version == RULES_CHANGE][-1]
    assert entry.result.input[TRIGGER] == TRIGGER_TYPE
    assert "actor" not in entry.result.input


PATTERN = "Rechnung {{ field.rechnungsnummer }}"


async def _patterned(f: Filling) -> None:
    await f.world.master_data.change_document_type(
        Actor(f.owner.id), f.invoice.id, title_pattern=PATTERN
    )


async def test_the_title_pattern_names_what_was_read(world: World) -> None:
    f = await Filling.of(world)
    await _patterned(f)
    changed = await f.change(document_type_id=f.invoice.id)
    assert "R-2026-0815" not in changed.title
    assert (await f.fill()).title == "Rechnung R-2026-0815"


async def test_a_title_given_by_hand_or_by_a_rule_of_its_own_stays(world: World) -> None:
    f = await Filling.of(world)
    await _patterned(f)
    await f.change(document_type_id=f.invoice.id)
    await f.change(title="Strom, erstes Quartal")
    assert (await f.fill()).title == "Strom, erstes Quartal"


async def test_a_title_by_a_rule_of_its_own_stays(world: World) -> None:
    f = await Filling.of(world)
    await _patterned(f)
    is_invoice = cond(ConditionField.DOCUMENT_TYPE, Operator.IS, str(f.invoice.id))
    await world.rules.create(
        Actor(f.owner.id), RuleScope.GLOBAL, definition("own", is_invoice, SetTitle("Mein Strom"))
    )
    changed = await f.change(document_type_id=f.invoice.id)
    assert changed.title == "Mein Strom"
    assert (await f.fill()).title == "Mein Strom"


async def test_without_the_model_it_is_tried_again_and_the_fields_stay_empty(
    world: World,
) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    f.model.down = True
    tries = builders.DEFAULT_SETTINGS.pipeline_max_attempts
    for number in range(1, tries + 1):
        assert await f.filled() == []
        assert await builders.drain(world.filling) == 1, number
        world.clock.advance(timedelta(days=1))
    after = await f.fill()
    assert f.held(after) == {} and after.lane is Lane.GREEN and after.done
    [entry] = await f.filled()
    assert entry.result.outcome is Outcome.FAILED
    assert [reason.code for reason in entry.result.reasons] == [ReasonCode.NODE_CRASHED]
    assert f.waiting() == 0


async def test_the_model_back_in_time_reads_them_after_all(world: World) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    f.model.down = True
    await builders.drain(world.filling)
    f.model.down = False
    world.clock.advance(timedelta(days=1))
    assert f.held(await f.fill()) == READ


async def test_an_answer_that_never_fits_leaves_the_document_green(world: World) -> None:
    f = await Filling.of(world)
    f.model.unfit = True
    after = await f.retyped()
    assert f.held(after) == {} and after.lane is Lane.GREEN and after.done
    [entry] = await f.filled()
    assert entry.result.outcome is Outcome.FAILED and entry.result.reasons
    assert f.waiting() == 0  # asked again it would answer the same


@pytest.mark.parametrize("outside", [False, True], ids=["no model", "a webhook"])
async def test_nothing_is_read_without_the_model(world: World, outside: bool) -> None:
    f = await Filling.of(world)
    if outside:
        await world.webhooks.create(
            Actor(f.owner.id),
            name="Agent",
            url="http://agent.lan:8080/lekto",
            event_types=[],
            signed=False,
            model_call=ModelCallRole(ModelCallKind.EXTRACT, timedelta(minutes=10)),
        )
    else:
        world.swap(language_model=None)
    after = await f.retyped()
    assert f.held(after) == {} and after.lane is Lane.GREEN
    assert await f.filled() == [] and f.model.requests == [] and f.waiting() == 0


async def test_a_document_taken_over_from_another_system_keeps_what_it_came_with(
    world: World,
) -> None:
    f = await Filling.of(world)
    came = NodeResult(outcome=Outcome.OK, output={IMPORTED: {}})
    async with world.uow() as uow:
        await uow.processing_log.append(builders.node_run(f.document, Node.RECEIVE, came))
        await uow.commit()
    assert f.held(await f.retyped()) == {} and f.model.requests == []


async def test_a_document_in_processing_is_left_alone_until_it_is_done(world: World) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    async with world.uow() as uow:
        document = await uow.documents.get(f.document.id)
        document.reprocess_from(Node.FILE, world.clock.now())
        await uow.documents.update(document)
        await uow.commit()
    assert await builders.drain(world.filling) == 1
    assert f.model.requests == [] and f.waiting() == 1
    async with world.uow() as uow:
        document = await uow.documents.get(f.document.id)
        run = document.processing.run
        document.start_node(Node.FILE, run, world.clock.now())
        document.record_result(Node.FILE, run, builders.OK, world.clock.now())
        await uow.documents.update(document)
        await uow.commit()
    world.clock.advance(timedelta(minutes=2))
    assert f.held(await f.fill()) == READ


async def test_with_a_third_type_only_its_fields_are_read(world: World) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    await f.change(document_type_id=f.contract.id)
    f.model.answers["Laufzeit"] = {
        "value": "31.03.2026",
        "evidence": "Musterstadt, 31.03.2026",
    }
    after = await f.fill()
    # The job of the invoice finds none of its fields on the document any more.
    assert f.model.asked == [["Laufzeit"]]
    assert f.held(after) == {"Laufzeit": "31.03.2026"}


@pytest.mark.parametrize("trashed", [True, False], ids=["in the trash", "gone"])
async def test_a_document_that_went_is_not_read(world: World, trashed: bool) -> None:
    f = await Filling.of(world)
    await f.change(document_type_id=f.invoice.id)
    if trashed:
        await world.documents.delete(Actor(f.owner.id), f.document.id)
    else:
        await world.delete_for_good(Actor(f.owner.id), f.document.id)
    await builders.drain(world.filling)
    assert f.model.requests == [] and f.waiting() == 0


async def test_only_a_change_of_the_type_of_one_document_sets_it_off(world: World) -> None:
    f = await Filling.of(world)
    actor = Actor(f.owner.id)
    to_invoice = DocumentChanges(document_type_id=f.invoice.id)
    # A trial, a change of something else and the type it has already.
    await world.documents.change_metadata(
        actor, f.document.id, to_invoice, dry_run=True, read_fields=True
    )
    await f.change(title="Vertrag")
    await f.change(document_type_id=f.contract.id)
    assert f.waiting() == 0
    # Many documents at once: only the type is set.
    await world.bulk.start(
        actor,
        Selection(ids=(f.document.id,)),
        BulkAction(BulkKind.SET_DOCUMENT_TYPE, document_type=f.invoice.id),
    )
    await builders.drain(world.bulk)
    assert (await world.reload(f.document)).document_type_id == f.invoice.id
    assert f.waiting() == 0


async def test_a_job_without_a_document_is_given_up(world: World) -> None:
    async with world.uow() as uow:
        await uow.jobs.enqueue(FILL_JOB, {"fields": "none"}, run_at=world.clock.now())
        await uow.commit()
    assert await builders.drain(world.filling) == 1
    assert world.jobs_of(FILL_JOB, status=JobStatus.QUEUED) == []


async def test_the_reading_keeps_its_place_beside_the_one_of_the_run(world: World) -> None:
    """What the step read in processing still counts for the other fields: its checks in the
    review, whose values are the model's, and its request."""
    f = await Filling.of(world)
    paid = field_key(f.id("Bezahlt"))
    run = NodeResult(
        outcome=Outcome.OK,
        model_version="fake-llm 0",
        output={CHECKS: checks_to_json([builders.sure(paid, True)])},
    )
    async with world.uow() as uow:
        await uow.processing_log.append(builders.node_run(f.document, Node.FIELDS, run))
        document = await uow.documents.get(f.document.id)
        fields = {item.id: item for item in await uow.fields.list_all()}
        document.apply_changes(
            DocumentChanges(fields={f.id("Bezahlt"): True}), fields, world.clock.now()
        )
        await uow.documents.update(document)
        await uow.commit()
    after = await f.retyped()
    assert f.held(after) == READ | {"Bezahlt": True}
    log = await f.log()
    assert {paid, *(field_key(f.id(name)) for name in READ)} <= set(
        provenance(log, after).model_values
    )
    review = await world.documents.review(Actor(f.owner.id), f.document.id)
    [node] = [item for item in review.nodes if item.node is Node.FIELDS]
    assert {check.field for check in node.fields} >= {paid, field_key(f.id("Fällig am"))}

    # Back and forth: the second request stands beside the first.
    await f.change(document_type_id=f.contract.id)
    await f.fill()
    stored = await world.object_store.get(exchanges_key(f.document.id, Node.FIELDS))
    [kept] = exchanges_from_json(json.loads(stored))
    assert [call.request for call in kept.calls] == [TRIGGER_TYPE, TRIGGER_TYPE]


async def test_a_type_created_from_a_proposal_has_its_fields_read(world: World) -> None:
    """In a document of who proposed it that is done: the fields given to the type with it."""
    f = await Filling.of(world)
    kim = await world.user("kim")
    document = await world.stored(kim, INVOICE, confirmed=True)
    await world.proposals.propose(
        Actor(kim.id), document.id, ProposalKind.DOCUMENT_TYPE, "Stromrechnung"
    )
    number = await world.master_data.create_field(
        Actor(f.owner.id), "Beleg", FieldType.TEXT, document_type_ids=[f.contract.id]
    )
    f.model.answers["Beleg"] = ANSWERS["Rechnungsnummer"]
    made = await world.master_data.create_document_type(
        Actor(f.owner.id), "Stromrechnung", fields={number.id: True}
    )
    assert await builders.drain(world.proposals) == 1
    assert (await world.reload(document)).document_type_id == made.id
    assert await builders.drain(world.filling) == 1
    after = await world.reload(document)
    assert after.fields == {number.id: "R-2026-0815"}
    assert after.lane is Lane.GREEN and after.confirmed_at == document.confirmed_at


async def test_template_fields_follow_what_was_read(world: World) -> None:
    f = await Filling.of(world)
    label = await world.master_data.create_field(
        Actor(f.owner.id),
        "Kennung",
        FieldType.TEXT,
        document_type_ids=[f.invoice.id],
        assignment=Assignment.TEMPLATE,
        template="Nr. {{ field.rechnungsnummer }}",
    )
    changed = await f.change(document_type_id=f.invoice.id)
    assert label.id not in changed.fields
    after = await f.fill()
    assert after.fields[label.id] == "Nr. R-2026-0815"
    [entry] = [
        item
        for item in await f.log()
        if item.result.model_version == TEMPLATE_FIELDS and item.started_at == world.clock.now()
    ]
    assert field_key(f.id("Rechnungsnummer")) in as_list(entry.result.input[CHANGED])


async def test_nothing_is_filled_into_a_document_that_is_not_done(world: World) -> None:
    owner = await world.user()
    waiting = builders.processed(
        owner, await world.personal_space(owner), {Node.JUDGE: builders.UNCERTAIN}
    )
    now = world.clock.now()
    with pytest.raises(InvalidTransitionError):
        waiting.fields_filled(builders.OK, now)
