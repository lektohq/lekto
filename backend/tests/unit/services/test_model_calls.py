"""Model calls a webhook takes over: `signal_llm` and `fields` send the context as a task and
wait; the answer counts as the model's and is checked as it is; without one the document is
red. The files of the document go by signed links.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest

from lekto.adapters.inbound.rest.schemas.outgoing import ExtractContext, ProposeContext
from lekto.core.domain import media_types
from lekto.core.domain.document_facts import FactOrigin, HolderKind
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import AuthenticationError, ConflictError, NotFoundError
from lekto.core.domain.exchanges import exchanges_from_json
from lekto.core.domain.fields import Money
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentTypeId, TaskId
from lekto.core.domain.json_value import JsonObject, JsonValue, Written
from lekto.core.domain.master_data import Contact
from lekto.core.domain.pipeline import (
    Lane,
    Node,
    NodeResult,
    NodeStatus,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.tasks import MAX_PRODUCER, TaskKind, TaskStatus
from lekto.core.domain.users import Role, User
from lekto.core.domain.webhooks import ModelCallKind, ModelCallRole, Webhook
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.ports.webhook_sender import WebhookRequest
from lekto.core.services.classification.external import (
    EXTERNAL,
    ExternalCall,
    model_call_state,
    values_of,
)
from lekto.core.services.classification.nodes import FieldsNode, LlmSignal
from lekto.core.services.classification.prompts import propose_rules
from lekto.core.services.nodes import PagesResult
from lekto.core.services.objects import exchanges_key, page_key, structure_key, text_key
from lekto.core.services.pipeline import MetadataResult, PipelineService
from lekto.core.services.tasks.files import file_link
from lekto.core.services.tasks.settling import Delegation
from tests import builders
from tests.builders import NOW, OK
from tests.unit.services.classification_support import (
    FIELDS,
    IBAN,
    INVOICE,
    Seeded,
    proposal,
    seed,
)
from tests.unit.services.flows import answer_task, arrive, run_due, sent_to, stored
from tests.unit.services.rules_support import incoming_pdf
from tests.unit.services.support import World

URL = "http://agent.lan:8080/lekto"
STRUCTURE = b'{"pages": []}'


@dataclass
class Parsed:
    """Reads the invoice's text (or `text`) and its structure."""

    world: World
    text: str = INVOICE

    async def run(self, document: Document) -> NodeResult:
        store = self.world.object_store
        await store.put(text_key(document.id), self.text.encode(), content_type=media_types.TEXT)
        await store.put(structure_key(document.id), STRUCTURE, content_type=media_types.JSON)
        return OK


@dataclass
class Rendered:
    """Two page images."""

    world: World

    async def run(self, document: Document) -> PagesResult:
        for number in (1, 2):
            image = f"page {number}".encode()
            store = self.world.object_store
            await store.put(page_key(document.id, number), image, content_type=media_types.WEBP)
        return PagesResult(OK, 2)


@dataclass
class Typed:
    """The judge: the document is of `kind`."""

    kind: DocumentTypeId

    async def run(self, document: Document) -> MetadataResult:
        return MetadataResult(OK, DocumentChanges(document_type_id=self.kind))


@dataclass
class Calls:
    """A world whose admin's webhook serves as both model calls."""

    world: World
    admin: User
    seeded: Seeded
    webhooks: dict[ModelCallKind, Webhook]
    pipeline: PipelineService

    async def arrive(self, by: User | None = None) -> Document:
        return await arrive(self.world, self.pipeline, (by or self.admin).id)

    async def run(self) -> None:
        await run_due(self.world, self.pipeline)

    async def stored(self, document: Document) -> Document:
        return await stored(self.world, document)

    def sent(self) -> list[WebhookRequest]:
        return sent_to(self.world, URL)

    async def answer(self, request: WebhookRequest, envelope: object) -> str | None:
        """Answer the request; why it was not taken, if it was not."""
        receipt = await answer_task(self.world, request, json.dumps(envelope).encode())
        await self.run()
        return receipt.problem

    async def node(self, document: Document, node: Node) -> NodeResult:
        async with self.world.uow() as uow:
            log = await uow.processing_log.list_for(document.id)
        return [entry for entry in log if entry.node is node][-1].result


async def calls(world: World, *kinds: ModelCallKind, text: str = INVOICE) -> Calls:
    admin = await world.user(role=Role.ADMIN)
    seeded = await seed(world)
    webhooks = {
        kind: (
            await world.webhooks.create(
                Actor(admin.id),
                name=f"Agent {kind}",
                url=URL,
                event_types=[],
                signed=False,
                model_call=ModelCallRole(kind, timedelta(minutes=10)),
            )
        ).webhook
        for kind in kinds or tuple(ModelCallKind)
    }
    desk, store, policy = world.desk(), world.object_store, builders.CLASSIFICATION
    pipeline = world.pipeline(
        {
            Node.PARSE: Parsed(world, text),
            Node.PAGES: Rendered(world),
            Node.SIGNAL_LLM: LlmSignal(
                world.uow, store, None, world.clock, policy, zone=world.zone, desk=desk
            ),
            Node.JUDGE: Typed(seeded.types["Rechnung"].id),
            Node.FIELDS: FieldsNode(
                world.uow, store, None, world.clock, policy, zone=world.zone, desk=desk
            ),
        }
    )
    return Calls(world, admin, seeded, webhooks, pipeline)


def body(request: WebhookRequest) -> dict[str, Any]:
    data = json.loads(request.body)
    assert isinstance(data, dict)
    return data


def ok(answer: JsonValue, producer: str = "agent 1") -> JsonObject:
    return {"status": "ok", "producer": producer, "answer": answer}


def _written(value: JsonValue) -> list[Written]:
    """The numbers kept as written that `value` still holds."""
    match value:
        case Written():
            return [value]
        case list():
            return [found for item in value for found in _written(item)]
        case dict():
            return [found for item in value.values() for found in _written(item)]
    return []


def extracted(context: dict[str, Any]) -> JsonObject:
    """The values the extract request asks for, by the keys it sent."""
    keys = {field["name"]: key for key, field in context["fields"].items()}
    values: dict[str, Any] = {
        "Fällig am": {"value": "2026-04-15", "evidence": "Zahlbar bis 15.04.2026."},
        "Rechnungsbetrag": {
            "value": {"amount": "84.20", "currency": "EUR"},
            "evidence": "Gesamtbetrag | 84,20 €",
        },
        "Rechnungsnummer": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
    }
    return {"fields": {keys[name]: value | {"label": None} for name, value in values.items()}}


async def test_a_webhook_proposes_and_extracts_and_the_lanes_come_as_with_the_model(
    world: World,
) -> None:
    f = await calls(world)
    document = await f.arrive()
    assert document.processing.nodes[Node.SIGNAL_LLM].status is NodeStatus.DELEGATED
    (request,) = f.sent()
    context = body(request)
    ProposeContext.model_validate(context)  # as the contract describes it
    assert context["contract"] == "propose-ext-1"
    task = context["task"]
    assert (task["kind"], task["document_id"], task["run"]) == (
        "external.propose",
        str(document.id),
        1,
    )
    assert task["token"] == request.headers["lekto-task-token"]
    assert task["deadline"] == "2026-10-06T12:10:00Z"
    sent = context["document"]
    assert (sent["filename"], sent["pages"], sent["text"]) == ("a.pdf", 2, INVOICE)
    assert len(sent["page_images"]) == 2 and "/files/content.json?" in sent["structure"]
    assert {item["name"] for item in context["contacts"]} >= {"Stadtwerke Musterstadt GmbH"}
    assert [item["name"] for item in context["document_types"]] == ["Rechnung", "Vertrag"]
    assert context["fields"]["a3"] == {
        "name": "Rechnungsbetrag",
        "type": "amount",
        "form": ("amount with currency"),
    }
    assert context["general_fields"] == ["a1"]
    schema = context["answer_schema"]
    assert "never the sender" in schema["properties"]["recipient"]["description"]
    assert (
        "character by character"
        in (schema["properties"]["fields"]["items"]["properties"]["evidence"]["description"])
    )
    # The rules of the prompt, word for word, with the instance's language for a new name (the
    # setting's default, `de`): the prompt's form (`propose-8`) is not the contract.
    named = ("sender", "recipient", "document_type", "topic", "tags", "title", "language", "fields")
    for name in named:
        assert schema["properties"][name]["description"] == propose_rules("German")[name], name

    # The proposal names another type than the judge decides: the fields are read anew.
    answer = proposal(document_type="Vertrag", fields=FIELDS)
    assert await f.answer(request, ok(answer)) is None
    llm = await f.node(document, Node.SIGNAL_LLM)
    assert (llm.outcome, llm.model_version) == (Outcome.OK, "agent 1")
    assert llm.input["contract"] == "propose-ext-1" and llm.input["webhook"] == "Agent propose"
    output: Any = llm.output
    assert output["proposal"]["document_type"] == "Vertrag"
    document = await f.stored(document)
    assert document.processing.nodes[Node.FIELDS].status is NodeStatus.DELEGATED
    asked = f.sent()[1]
    extract = body(asked)
    ExtractContext.model_validate(extract)
    assert (extract["contract"], extract["task"]["kind"]) == ("extract-ext-1", "external.extract")
    assert extract["document_type"] == "Rechnung"
    assert sorted(field["name"] for field in extract["fields"].values()) == [
        "Fällig am",
        "Rechnungsbetrag",
        "Rechnungsnummer",
    ]
    assert "fields" in extract["answer_schema"]["required"]

    assert await f.answer(asked, ok(extracted(extract), producer="agent 2")) is None
    document = await f.stored(document)
    fields = await f.node(document, Node.FIELDS)
    assert (fields.outcome, fields.model_version) == (Outcome.OK, "agent 2")
    assert document.lane is Lane.GREEN
    amount = f.seeded.fields["Rechnungsbetrag"]
    assert document.fields[amount.id] == Money(Decimal("84.20"), "EUR")

    # The context, without the task and its links, and the answer lie beside the document.
    kept = json.loads(await world.object_store.get(exchanges_key(document.id, Node.SIGNAL_LLM)))
    (run,) = exchanges_from_json(kept)
    (call,) = run.calls
    assert json.loads(call.user)["contract"] == "propose-ext-1"
    assert "task" not in json.loads(call.user) and call.model == "agent 1"
    # How many page images went as links, not the links.
    kept_document = json.loads(call.user)["document"]
    assert kept_document["page_images"] == 2 and "structure" not in kept_document
    assert json.loads(call.answer) == answer


async def test_a_webhook_that_answers_a_contact_with_its_other_names_means_the_contact(
    world: World,
) -> None:
    letter = INVOICE.replace("Stadtwerke Musterstadt GmbH", "Nord Krankenversicherung AG")
    f = await calls(world, ModelCallKind.PROPOSE, text=letter)
    async with world.uow() as uow:
        await uow.contacts.add(
            Contact.create(
                name="Nord Versicherungsgruppe", now=NOW, aliases=["Nord Krankenversicherung AG"]
            )
        )
        await uow.commit()
    document = await f.arrive()
    (request,) = f.sent()
    (listed,) = (item for item in body(request)["contacts"] if item["aliases"])
    line = listed["name"] + " (also written as: " + "; ".join(listed["aliases"]) + ")"

    answer = proposal(sender={"value": line, "evidence": None})
    assert await f.answer(request, ok(answer)) is None

    output: Any = (await f.node(document, Node.SIGNAL_LLM)).output
    assert output["answer"] == answer
    assert output["proposal"]["sender"]["value"] == "Nord Versicherungsgruppe"


async def test_a_webhook_reads_the_facts_as_the_model_does(world: World) -> None:
    # The facts call of the model goes along with `propose`
    # (`.knowledge/closed/facts-task-kind.md`).
    f = await calls(world, ModelCallKind.PROPOSE, text=f"{INVOICE}\nIBAN {IBAN}\n")
    document = await f.arrive()
    (request,) = f.sent()
    context = body(request)
    ProposeContext.model_validate(context)
    assert context["numbers"] == [{"kind": "iban", "value": IBAN.replace(" ", "")}]
    assert {"invoice_number", "customer_number"} <= set(context["fact_kinds"])
    assert "fact_roles" not in context
    assert {"sender", "recipient"} <= set(context["holder_kinds"])
    schema = context["answer_schema"]
    assert {"facts", "holders"} <= set(schema["required"])  # strict, as structured output
    assert "fact_kinds" in schema["properties"]["facts"]["description"]

    answer = proposal(document_type="Rechnung") | {
        "facts": [
            {
                "kind": "invoice_number",
                "value": "R-2026-0815",
                "role": "own",
                "evidence": "Rechnung Nr. R-2026-0815",
                "label": "Rechnung Nr.",
            }
        ],
        "holders": [
            {
                "kind": "iban",
                "value": IBAN.replace(" ", ""),
                "holder": "sender",
                "name": None,
                "evidence": f"IBAN {IBAN}",
            }
        ],
    }
    assert await f.answer(request, ok(answer)) is None
    output: Any = (await f.node(document, Node.SIGNAL_LLM)).output
    assert [fact["value"] for fact in output["facts"]] == ["R-2026-0815"]
    async with world.uow() as uow:
        facts = {fact.key: fact for fact in await uow.document_facts.of_document(document.id)}
    own = facts[(IdentifierKind.INVOICE_NUMBER, "R20260815")]  # normalised
    assert FactOrigin.MODEL in own.origins
    iban = facts[(IdentifierKind.IBAN, IBAN.replace(" ", ""))]
    assert iban.holder is not None and iban.holder.kind is HolderKind.SENDER


async def test_an_answer_without_facts_takes_the_model_s_facts_away(world: World) -> None:
    # A consumer may leave the facts out: the document keeps none of the model's then, also
    # none of an earlier answer (`.knowledge/closed/facts-task-kind.md`).
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    (request,) = f.sent()
    number: JsonObject = {
        "kind": "invoice_number",
        "value": "R-2026-0815",
        "role": "own",
        "evidence": "Rechnung Nr. R-2026-0815",
        "label": "Rechnung Nr.",
    }
    answer = proposal(document_type="Rechnung")
    assert await f.answer(request, ok(answer | {"facts": [number], "holders": []})) is None

    async def by_model() -> list[str]:
        async with world.uow() as uow:
            kept = await uow.document_facts.of_document(document.id)
        return [fact.value for fact in kept if FactOrigin.MODEL in fact.origins]

    assert await by_model() == ["R20260815"]
    await f.pipeline.reprocess_from(Actor(f.admin.id), document.id, Node.SIGNAL_LLM)
    await f.run()
    assert await f.answer(f.sent()[-1], ok(answer)) is None
    output: Any = (await f.node(document, Node.SIGNAL_LLM)).output
    assert "facts" not in output
    assert await by_model() == []


async def test_facts_that_do_not_fit_refuse_the_answer(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    await f.arrive()
    (request,) = f.sent()
    answer = proposal(document_type="Rechnung") | {"facts": [{"kind": "invoice_number"}]}
    problem = await f.answer(request, ok(answer))
    assert problem is not None and "facts[0]" in problem


async def test_a_long_json_number_in_an_extract_answer_is_kept_as_written(world: World) -> None:
    """Against the schema, which asks for text: the answer keeps the number as written."""
    quote = "Summe 12.345.678.901.234.567,25 €"
    f = await calls(world, ModelCallKind.EXTRACT, text=f"{INVOICE}\n{quote}\n")
    document = await f.arrive()
    (request,) = f.sent()
    context = body(request)
    fields = extracted(context)["fields"]
    assert isinstance(fields, dict)
    for key, field in context["fields"].items():
        if field["name"] == "Rechnungsbetrag":
            value: JsonValue = {"amount": "AMOUNT", "currency": "EUR"}
            fields[key] = {"value": value, "evidence": quote, "label": None}
        fields.setdefault(key, {"value": None, "evidence": None, "label": None})
    written = json.dumps(ok({"fields": fields})).replace('"AMOUNT"', "12345678901234567.25")
    assert (await answer_task(world, request, written.encode())).problem is None
    async with world.uow() as uow:
        (task,) = await uow.tasks.list_for_run(document.id, Node.FIELDS, 1)
    assert '"amount": "12345678901234567.25"' in json.dumps(task.answer)
    assert _written(task.answer) == []  # what is stored is a text like any other
    amount = f.seeded.fields["Rechnungsbetrag"]
    exact: JsonValue = {"amount": "12345678901234567.25", "currency": "EUR"}
    assert values_of(task)[amount.id].value == exact
    await f.run()
    document = await f.stored(document)
    assert document.fields[amount.id] == Money(Decimal("12345678901234567.25"), "EUR")


async def test_a_long_json_number_in_a_propose_answer_is_kept_as_written(world: World) -> None:
    """Against the schema, which asks for text: the answer keeps the number as written."""
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    (request,) = f.sent()
    names = {field["name"]: key for key, field in body(request)["fields"].items()}
    entry: JsonValue = {"key": names["Rechnungsbetrag"], "value": "AMOUNT", "evidence": None}
    written = json.dumps(ok(proposal(fields=[entry]))).replace('"AMOUNT"', "12345678901234567.25")
    assert (await answer_task(world, request, written.encode())).problem is None
    async with world.uow() as uow:
        (task,) = await uow.tasks.list_for_run(document.id, Node.SIGNAL_LLM, 1)
    assert '"value": "12345678901234567.25"' in json.dumps(task.answer)
    assert _written(task.answer) == []  # what is stored is a text like any other
    await f.run()
    output: Any = (await f.node(document, Node.SIGNAL_LLM)).output
    amount = f.seeded.fields["Rechnungsbetrag"]
    assert output["proposal"]["fields"][str(amount.id)]["value"] == "12345678901234567.25"


HOLDER: JsonObject = {
    "kind": "iban",
    "value": IBAN,
    "holder": "sender",
    "name": None,
    "evidence": None,
}


@pytest.mark.parametrize("number", ["84.5", "12345678901234567.25"])
@pytest.mark.parametrize(
    ("envelope", "problem"),
    [
        (ok(proposal(title="NUMBER")), "title: expected text or null"),
        (
            ok(proposal() | {"facts": [{"kind": "iban", "value": "NUMBER", "evidence": None}]}),
            "facts[0]: kind and value are texts",
        ),
        (
            ok(proposal() | {"facts": [], "holders": [HOLDER | {"holder": "NUMBER"}]}),
            "holders[0]: kind, value and holder are texts",
        ),
        (ok(proposal(), producer="NUMBER"), f"producer: a text of 1 to {MAX_PRODUCER} characters"),
        (
            {"status": "error", "reason": "NUMBER"},
            "an answer with status 'error' has a 'reason' text",
        ),
    ],
)
async def test_a_number_where_a_propose_answer_has_text_is_refused_whatever_its_length(
    world: World, envelope: JsonObject, problem: str, number: str
) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    await f.arrive()
    (request,) = f.sent()
    written = json.dumps(envelope).replace('"NUMBER"', number)
    assert (await answer_task(world, request, written.encode())).problem == problem


@pytest.mark.parametrize("number", ["84.5", "12345678901234567.25"])
async def test_a_number_as_the_evidence_of_an_extract_answer_is_refused_whatever_its_length(
    world: World, number: str
) -> None:
    f = await calls(world, ModelCallKind.EXTRACT)
    await f.arrive()
    (request,) = f.sent()
    context = body(request)
    fields: Any = extracted(context)["fields"]
    for name in context["fields"]:
        fields.setdefault(name, {"value": None, "evidence": None, "label": None})
    key = min(fields)
    fields[key] = fields[key] | {"evidence": "NUMBER"}
    written = json.dumps(ok({"fields": fields})).replace('"NUMBER"', number)
    problem = (await answer_task(world, request, written.encode())).problem
    assert problem == f"fields.{key}.evidence: expected text or null"


async def test_the_links_give_the_files_until_the_deadline(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    (request,) = f.sent()
    sent = body(request)["document"]

    async def fetch(link: str, **changed: str) -> Any:
        parts = urlsplit(link)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()} | changed
        id, name = parts.path.split("/tasks/", 1)[1].split("/files/", 1)
        return await world.tasks.file(
            TaskId(UUID(id)), name, int(query["expires"]), query["signature"]
        )

    structure = await fetch(sent["structure"])
    assert (structure.data, structure.media_type) == (STRUCTURE, "application/json")
    page = await fetch(sent["page_images"][1])
    assert (page.data, page.media_type) == (b"page 2", "image/webp")
    expires = str(int(sent["structure"].split("expires=")[1].split("&")[0]) + 60)
    with pytest.raises(AuthenticationError):
        await fetch(sent["structure"], expires=expires)  # the end is signed too
    with pytest.raises(AuthenticationError):
        await fetch(sent["structure"].replace("content.json", "pages/1.webp"))
    await world.documents.delete(Actor(f.admin.id), document.id)
    with pytest.raises(ConflictError):
        await fetch(sent["page_images"][0])
    world.clock.advance(timedelta(minutes=10))
    with pytest.raises(AuthenticationError):
        await fetch(sent["structure"])


async def test_a_file_the_document_lacks_is_not_found(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    await f.arrive()
    (request,) = f.sent()
    link = urlsplit(body(request)["document"]["structure"])
    id = TaskId(UUID(link.path.split("/tasks/", 1)[1].split("/files/", 1)[0]))
    async with world.uow() as uow:
        task = await uow.tasks.find(id)
    assert task is not None and task.deadline is not None
    # Signed as Lekto signs, for a page the document does not have.
    beyond = urlsplit(file_link(builders.LINKS, world.cipher, task, "pages/3.webp", task.deadline))
    query = {key: values[0] for key, values in parse_qs(beyond.query).items()}
    with pytest.raises(NotFoundError):
        await world.tasks.file(id, "pages/3.webp", int(query["expires"]), query["signature"])


async def test_an_answer_that_does_not_fit_is_refused_and_the_document_is_red(
    world: World,
) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    (request,) = f.sent()
    unfit = proposal()
    del unfit["title"]
    assert await f.answer(request, ok(unfit)) == "the answer: missing title"
    document = await f.stored(document)
    assert document.lane is Lane.RED
    result = await f.node(document, Node.SIGNAL_LLM)
    assert result.outcome is Outcome.FAILED
    assert result.reasons[0].code is ReasonCode.TASK_INVALID
    assert result.model_version == "agent 1"


@pytest.mark.parametrize("error", [True, False])
async def test_an_error_or_no_answer_makes_the_document_red(world: World, error: bool) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    (request,) = f.sent()
    if error:
        await f.answer(request, {"status": "error", "reason": "the model is down"})
    else:
        world.clock.advance(timedelta(minutes=10))
        await f.run()
    document = await f.stored(document)
    assert document.lane is Lane.RED
    result = await f.node(document, Node.SIGNAL_LLM)
    code = ReasonCode.TASK_ERROR if error else ReasonCode.TASK_NO_ANSWER
    assert (result.outcome, result.reasons[0].code) == (Outcome.FAILED, code)
    assert result.model_version == EXTERNAL


async def test_without_a_serving_webhook_the_signal_abstains_as_before(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    webhook = f.webhooks[ModelCallKind.PROPOSE]
    await world.webhooks.update(Actor(f.admin.id), webhook.id, active=False)
    document = await f.arrive()
    assert f.sent() == []
    result = await f.node(document, Node.SIGNAL_LLM)
    assert result.reasons == () and "abstained" in result.output


async def test_a_task_that_ends_meanwhile_lets_the_node_run_anew(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    document = await f.arrive()
    state = await model_call_state(world.uow, world.desk(), document, TaskKind.PROPOSE)
    assert state is not None and state.sent
    async with world.uow() as uow:
        assert state.task is not None
        task = await uow.tasks.find(state.task.id)
        assert task is not None
        task.answered(proposal(), None, world.clock.now())
        await uow.tasks.update(task)
        await uow.commit()
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        assert await ExternalCall(state, None).apply(uow, stored, world.clock.now()) == (
            Delegation(None, again=True)
        )


@dataclass(frozen=True)
class Anew:
    async def apply(
        self, uow: UnitOfWork, document: Document, now: datetime
    ) -> NodeResult | Delegation:
        return Delegation(None, again=True)


@dataclass
class Again:
    """A node whose first run finds that its task ended meanwhile."""

    runs: int = 0

    async def run(self, document: Document) -> NodeResult | Anew:
        self.runs += 1
        return Anew() if self.runs == 1 else OK


async def test_the_pipeline_runs_a_node_anew_at_once_when_asked(world: World) -> None:
    owner = await world.user()
    again = Again()
    pipeline = world.pipeline({Node.SIGNAL_LLM: again})
    received = await pipeline.receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    while await pipeline.run_next_job():
        pass
    async with world.uow() as uow:
        document = await uow.documents.get(received.id)
    assert again.runs == 2
    assert document.processing.nodes[Node.SIGNAL_LLM].outcome is Outcome.OK
    assert document.lane is Lane.GREEN


async def test_a_queued_model_call_whose_webhook_went_asks_the_model_again(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    webhook = f.webhooks[ModelCallKind.PROPOSE]
    await world.webhooks.update(Actor(f.admin.id), webhook.id, max_open_tasks=1)
    first = await f.arrive()
    second = await f.arrive()
    async with world.uow() as uow:
        (queued,) = await uow.tasks.list_for_run(second.id, Node.SIGNAL_LLM, 1)
    assert queued.status is TaskStatus.QUEUED and len(f.sent()) == 1
    await world.webhooks.delete(Actor(f.admin.id), webhook.id)
    await f.run()
    # No webhook serves any more and there is no model: the signal abstains, as without both.
    result = await f.node(second, Node.SIGNAL_LLM)
    assert result.outcome is Outcome.OK and "abstained" in result.output
    async with world.uow() as uow:
        (cancelled,) = await uow.tasks.list_for_run(second.id, Node.SIGNAL_LLM, 1)
    assert cancelled.status is TaskStatus.CANCELLED
    assert (await f.stored(first)).processing.nodes[Node.SIGNAL_LLM].status is (
        NodeStatus.DELEGATED
    )


async def test_the_model_call_sees_documents_its_admin_may_not_read(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    user = await world.user()
    document = await f.arrive(by=user)  # in the user's personal space
    (request,) = f.sent()
    assert body(request)["document"]["text"] == INVOICE
    assert await f.answer(request, ok(proposal())) is None
    assert (await f.node(document, Node.SIGNAL_LLM)).outcome is Outcome.OK


async def test_a_role_that_moved_on_meanwhile_sends_nothing(world: World) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    webhook = f.webhooks[ModelCallKind.PROPOSE]
    owner = await world.user()
    received = await f.pipeline.receive(Actor(owner.id), incoming_pdf(), filename="a.pdf")
    async with world.uow() as uow:
        document = await uow.documents.get(received.id)
    await world.object_store.put(text_key(document.id), INVOICE.encode(), content_type="text/plain")
    signal = LlmSignal(
        world.uow,
        world.object_store,
        None,
        world.clock,
        builders.CLASSIFICATION,
        zone=world.zone,
        desk=world.desk(),
    )
    call = await signal.run(document)  # the node reads the role ...
    assert isinstance(call, ExternalCall) and call.context is not None
    await world.webhooks.update(Actor(f.admin.id), webhook.id, model_call=None)  # ... it goes
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        assert await call.apply(uow, stored, world.clock.now()) == Delegation(None, again=True)
        assert await uow.tasks.list_for_run(document.id, Node.SIGNAL_LLM, 1) == []


async def test_a_run_that_failed_meanwhile_sends_nothing_and_frees_the_queue(
    world: World,
) -> None:
    f = await calls(world, ModelCallKind.PROPOSE)
    webhook = f.webhooks[ModelCallKind.PROPOSE]
    await world.webhooks.update(Actor(f.admin.id), webhook.id, max_open_tasks=1)
    await f.arrive()
    second = await f.arrive()
    third = await f.arrive()
    for document in (second, third):  # another signal failed meanwhile
        async with world.uow() as uow:
            stored = await uow.documents.get(document.id)
            # As the domain allows it: the run failed with a failed node.
            facts = stored.processing.nodes[Node.SIGNAL_FACTS]
            assert facts.status is NodeStatus.DONE  # the other signals are done by now
            facts.outcome = Outcome.FAILED
            stored.processing.status = ProcessingStatus.FAILED
            await uow.documents.update(stored)
            await uow.commit()
    # The node of the third reads it: nothing goes out, and its waiting task frees its place.
    async with world.uow() as uow:
        stored = await uow.documents.get(third.id)
    signal = LlmSignal(
        world.uow,
        world.object_store,
        None,
        world.clock,
        builders.CLASSIFICATION,
        zone=world.zone,
        desk=world.desk(),
    )
    call = await signal.run(stored)
    assert isinstance(call, ExternalCall)
    async with world.uow() as uow:
        result = await call.apply(uow, stored, world.clock.now())
        await uow.commit()
    assert isinstance(result, NodeResult) and result.reasons[0].code is ReasonCode.TASK_RUN_STOPPED
    # The first answers: the second's waiting task is cancelled, not sent.
    (request,) = f.sent()
    assert await f.answer(request, ok(proposal())) is None
    assert len(f.sent()) == 1
    async with world.uow() as uow:
        for document in (second, third):
            (task,) = await uow.tasks.list_for_run(document.id, Node.SIGNAL_LLM, 1)
            assert task.status is TaskStatus.CANCELLED
