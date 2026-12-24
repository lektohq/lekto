"""What the tests of the language model's signal, the judge, the fields node and the signals
without a model share: a seeded world, a fake model and its answers, the steps, documents and
contacts stored directly."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from lekto.adapters.outbound.memory import FakeLanguageModel, FakePageRenderer, FakeTextLocator
from lekto.core.domain.classification import FieldCheck, checks_from_json
from lekto.core.domain.documents import Document
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.master_data import Contact, DocumentType, Tag
from lekto.core.domain.pipeline import (
    Node,
    NodeResult,
    Outcome,
)
from lekto.core.ports.codes import CodeReader
from lekto.core.ports.llm import StructuredRequest
from lekto.core.services.classification.nodes import (
    ClassificationPolicy,
    FieldsNode,
    JudgeNode,
    LlmSignal,
    ModelFactsResult,
)
from lekto.core.services.classification.prompts import FACTS_SCHEMA, PROPOSE_SCHEMA
from lekto.core.services.classification.signals import (
    FactsResult,
    FactsSignal,
)
from lekto.core.services.pipeline import MetadataResult, PipelineService
from lekto.core.services.tasks.desk import TaskDesk
from tests import builders
from tests.unit.services.support import World

INVOICE = """\
# Stadtwerke Musterstadt GmbH
Postfach 12 34, 12345 Musterstadt

Herrn Max Nord, Musterweg 1, 12345 Musterstadt

Musterstadt, 31.03.2026

## Rechnung Nr. R-2026-0815

Stromverbrauch vom 01.01.2026 bis 31.03.2026

| Position | Betrag |
| --- | --- |
| Arbeitspreis | 70,76 € |
| Gesamtbetrag | 84,20 € |

Zahlbar bis 15.04.2026.
"""
REMINDER = (
    "Mahnung\nRechnungsnummer: M-77\nIhre Rechnung Nr. 4711 ist offen.\nKundennummer 12345678\n"
)
"""Names its own number and that of the invoice it refers to."""
IBAN = "DE89 3704 0044 0532 0130 00"


@dataclass
class Seeded:
    contacts: dict[str, Contact]
    types: dict[str, DocumentType]
    tags: dict[str, Tag]
    fields: dict[str, FieldDefinition]


async def seed(world: World, contacts: tuple[str, ...] = ()) -> Seeded:
    names = contacts or ("Stadtwerke Musterstadt GmbH", "Stadtwerke Beispielstadt", "AOK Bayern")
    seeded = Seeded(
        contacts={name: builders.contact(name) for name in names},
        types={name: builders.document_type(name) for name in ("Rechnung", "Vertrag")},
        tags={name: builders.tag(name) for name in ("Strom", "Versicherung")},
        fields={},
    )
    invoice = seeded.types["Rechnung"].id
    for name, data_type, scope in [
        ("Rechnungsbetrag", FieldType.AMOUNT, [invoice]),
        ("Rechnungsnummer", FieldType.TEXT, [invoice]),
        ("Fällig am", FieldType.DATE, [invoice]),
        ("Bezahlt", FieldType.BOOLEAN, None),
    ]:
        # Bound to the invoice, the fields are required for it; the global one is optional.
        seeded.fields[name] = builders.field(
            name, data_type, document_type_ids=scope, required_types=scope or ()
        )
    async with world.uow() as uow:
        for contact in seeded.contacts.values():
            await uow.contacts.add(contact)
        for kind in seeded.types.values():
            await uow.document_types.add(kind)
        for tag in seeded.tags.values():
            await uow.tags.add(tag)
        for field in seeded.fields.values():
            await uow.fields.add(field)
        await uow.commit()
    return seeded


FIELDS: list[JsonValue] = [
    # Keys by name: a1 Bezahlt, a2 Fällig am, a3 Rechnungsbetrag, a4 Rechnungsnummer.
    {"key": "a2", "value": "15.04.2026", "evidence": "Zahlbar bis 15.04.2026."},
    {"key": "a3", "value": "84,20 €", "evidence": "Gesamtbetrag | 84,20 €"},
    {"key": "a4", "value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
]


def proposal(**changes: Any) -> JsonObject:
    """The language model's answer to the signal's request."""
    answer: JsonObject = {
        "sender": {"value": "Stadtwerke Musterstadt GmbH", "evidence": None},
        "recipient": "Max Nord",
        "document_type": "Rechnung",
        "new_document_type": None,
        "topic": None,
        "tags": ["Strom"],
        "new_tags": [],
        "document_date": {"value": "2026-03-31", "evidence": "Musterstadt, 31.03.2026"},
        "title": "Stromrechnung März 2026",
        "language": "de",
        "fields": FIELDS,
    }
    return answer | changes


def extraction(**values: Any) -> JsonObject:
    """Answer of the fields node's own request, for the fields in key order: Bezahlt, Fällig
    am, Rechnungsbetrag, Rechnungsnummer (sorted by name)."""
    defaults: dict[str, Any] = {
        "a1": {"value": None, "evidence": None},
        "a2": {"value": "2026-04-15", "evidence": "Zahlbar bis 15.04.2026."},
        "a3": {
            "value": {"amount": "84.20", "currency": "EUR"},
            "evidence": "Gesamtbetrag | 84,20 €",
        },
        "a4": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
    }
    return {"fields": defaults | values}


def model(*answers: JsonObject | str, facts: JsonObject | str | None = None) -> FakeLanguageModel:
    """Answers in turn; the last one again and again. The request for the facts (`facts-4`)
    it answers with `facts`, by default with none."""
    remaining = list(answers)

    def respond(request: StructuredRequest) -> JsonObject | str:
        if request.schema_name == FACTS_SCHEMA:
            return {"facts": []} if facts is None else facts
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    return FakeLanguageModel(respond)


async def document_with(
    world: World, text: str = INVOICE, type: DocumentType | None = None
) -> Document:
    owner = await world.user()
    document = builders.document(owner, await world.personal_space(owner))
    document.document_type_id = None if type is None else type.id
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    await world.put_text(document, text)
    return document


def policy_with(**overrides: Any) -> ClassificationPolicy:
    return replace(builders.CLASSIFICATION, **overrides)


class ModelSignal(LlmSignal):
    """The language model's signal without a webhook to hand its request to: a result at
    once (the facts it read are kept when the pipeline stores it)."""

    async def run(self, document: Document) -> NodeResult:
        result = await super().run(document)
        if isinstance(result, ModelFactsResult):
            return result.result
        assert isinstance(result, NodeResult)
        return result


def signal_step(world: World, fake: FakeLanguageModel | None, **policy: Any) -> ModelSignal:
    return ModelSignal(
        world.uow, world.object_store, fake, world.clock, policy_with(**policy), zone=world.zone
    )


def llm_signal(
    world: World, fake: FakeLanguageModel | None, *, desk: TaskDesk | None = None, **policy: Any
) -> LlmSignal:
    """The language model's signal as it is: what it hands on is stored by the pipeline."""
    return LlmSignal(
        world.uow,
        world.object_store,
        fake,
        world.clock,
        policy_with(**policy),
        zone=world.zone,
        desk=desk,
    )


def fields_step(
    world: World,
    fake: FakeLanguageModel | None,
    *,
    locator: FakeTextLocator | None = None,
    desk: TaskDesk | None = None,
    pages: FakePageRenderer | None = None,
    **policy: Any,
) -> FieldsNode:
    return FieldsNode(
        world.uow,
        world.object_store,
        fake,
        world.clock,
        policy_with(**policy),
        zone=world.zone,
        locator=locator,
        desk=desk,
        pages=pages,
    )


async def read_fields(
    world: World, document: Document, *answers: JsonObject | str, **options: Any
) -> MetadataResult:
    """What the fields node reads when the model answers so; `options` as `fields_step` takes
    them."""
    result = await fields_step(world, model(*answers), **options).run(document)
    assert isinstance(result, MetadataResult)
    return result


def judge_step(world: World, *, locator: FakeTextLocator | None = None, **policy: Any) -> JudgeNode:
    return JudgeNode(
        world.uow,
        world.object_store,
        world.clock,
        policy_with(**policy),
        thresholds=builders.THRESHOLDS,
        zone=world.zone,
        locator=locator,
    )


def classifying(world: World, fake: FakeLanguageModel) -> PipelineService:
    """The pipeline with the container's signals, judge, fields node and rules."""
    return world.pipeline(
        keep={*Node.JUDGE.waits_for, Node.JUDGE, Node.FIELDS, Node.APPLY_RULES},
        language_model=fake,
    )


async def record(world: World, document: Document, node: Node, result: NodeResult) -> None:
    async with world.uow() as uow:
        await uow.processing_log.append(
            builders.node_run(document, node, result, run=document.processing.run)
        )
        await uow.commit()


async def judge(
    world: World,
    document: Document,
    fake: FakeLanguageModel | None,
    *,
    locator: FakeTextLocator | None = None,
    **policy: Any,
) -> NodeResult | MetadataResult:
    """The model's signal and the facts as the pipeline logs them, then the judge; the
    signal's result if it fails."""
    signals: list[tuple[Node, ModelSignal | FactsSignal]] = [
        (Node.SIGNAL_LLM, signal_step(world, fake, **policy)),
        (Node.SIGNAL_FACTS, FactsSignal(world.uow, world.object_store)),
    ]
    for node, signal in signals:
        ran = await signal.run(document)
        result = ran.result if isinstance(ran, FactsResult) else ran
        if result.outcome is Outcome.FAILED:
            return result
        await record(world, document, node, result)
    return await judge_step(world, locator=locator, **policy).run(document)


async def read_facts(
    world: World, document: Document, reader: CodeReader | None = None
) -> FactsResult:
    """What the facts signal reads in the text and, with `reader`, in the codes."""
    result = await FactsSignal(world.uow, world.object_store, reader).run(document)
    assert isinstance(result, FactsResult)
    return result


async def apply_facts(
    world: World, document: Document, reader: CodeReader | None = None
) -> NodeResult:
    """Read the facts and keep them, as the pipeline does; what its log shows."""
    result = await read_facts(world, document, reader)
    async with world.uow() as uow:
        applied = await result.apply(uow, await uow.documents.get(document.id), builders.NOW)
        await uow.commit()
    return applied


async def store_signals(
    world: World, document: Document, fake: FakeLanguageModel, *, model_first: bool
) -> dict[Node, NodeResult]:
    """Run the model's signal and the facts one after the other, each stored and logged as the
    pipeline does; what they gave."""
    steps: list[tuple[Node, LlmSignal | FactsSignal]] = [
        (Node.SIGNAL_LLM, llm_signal(world, fake)),
        (Node.SIGNAL_FACTS, FactsSignal(world.uow, world.object_store)),
    ]
    results = {}
    for node, step in steps if model_first else reversed(steps):
        result = await step.run(document)
        if not isinstance(result, NodeResult):
            assert isinstance(result, ModelFactsResult | FactsResult)
            async with world.uow() as uow:
                result = await result.apply(uow, document, builders.NOW)
                await uow.commit()
        await record(world, document, node, result)
        results[node] = result
    return results


def checks(result: NodeResult) -> dict[str, FieldCheck]:
    return {check.field: check for check in checks_from_json(result.output["fields"])}


def responder(
    propose: JsonObject, extract: JsonObject, *, facts: JsonObject | None = None
) -> Callable[[StructuredRequest], JsonObject]:
    """Answers each request by what it asks; without `facts`, it read none."""

    def respond(request: StructuredRequest) -> JsonObject:
        if request.schema_name == FACTS_SCHEMA:
            return {"facts": []} if facts is None else facts
        return propose if request.schema_name == PROPOSE_SCHEMA else extract

    return respond


def output(result: NodeResult | FactsResult) -> Any:
    return (result.result if isinstance(result, FactsResult) else result).output


async def contacts(world: World, *items: Contact) -> None:
    async with world.uow() as uow:
        for item in items:
            await uow.contacts.add(item)
        await uow.commit()
