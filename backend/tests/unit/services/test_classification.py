"""The language model's signal, the judge and the fields node with a fake language model:
every check, the answer handling, and the way through the pipeline.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

import json
import threading
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from lekto.adapters.outbound.memory import (
    FakeLanguageModel,
    FakeOcr,
    FakeParser,
    FakeTextLocator,
    MemoryObjectStore,
)
from lekto.adapters.outbound.memory.processing import FAKE_PDF
from lekto.adapters.outbound.ocrmypdf.hocr import hocr_words
from lekto.core.domain.classification import (
    CHECKS,
    DOCUMENT_TYPE,
    TITLE,
    FieldCheck,
    checks_to_json,
    field_key,
)
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    FactState,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.documents import UNSET, Document, DocumentChanges
from lekto.core.domain.errors import LanguageModelError
from lekto.core.domain.events import DocumentFiled
from lekto.core.domain.evidence import DocumentText
from lekto.core.domain.exchanges import RunExchange, exchanges_from_json
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.identifiers import identifiers_in as identifiers_in
from lekto.core.domain.ids import TagId, new_id
from lekto.core.domain.json_value import JsonObject, require_object
from lekto.core.domain.labels import LabelCheck, LabelOutcome
from lekto.core.domain.locations import Box, Location
from lekto.core.domain.master_data import Assignment, Contact, DocumentType, Tag, TagScope
from lekto.core.domain.pipeline import (
    PERSON,
    Lane,
    Node,
    NodeResult,
    NodeUnavailableError,
    Outcome,
    ProcessingHistory,
    ProcessingStatus,
)
from lekto.core.domain.reading import PageReading, PageWords, reading_to_json, readings_to_json
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role
from lekto.core.domain.verdict import FactsView, judge_contact
from lekto.core.domain.webhooks import ModelCallKind, ModelCallRole
from lekto.core.ports.llm import StructuredRequest
from lekto.core.services._executors import NodeExecutor
from lekto.core.services._rejudge import RejudgeJob, rejudge_entry
from lekto.core.services.classification import nodes
from lekto.core.services.classification.answers import Proposal
from lekto.core.services.classification.nodes import (
    MOST_MODEL_CALLS,
    FieldsNode,
    JudgeNode,
    LlmSignal,
    ModelFactsResult,
)
from lekto.core.services.classification.prompts import FACTS_SCHEMA, SYSTEM
from lekto.core.services.classification.signals import (
    ABSTAINED,
    ClassifierSignal,
    FactsSignal,
    NeighboursSignal,
    with_read_identifiers,
)
from lekto.core.services.inbox import field_checks
from lekto.core.services.nodes import OcrNode, ParseNode
from lekto.core.services.objects import (
    archive_key,
    exchanges_key,
    load_text,
    reading_key,
    text_key,
)
from lekto.core.services.pipeline import MetadataResult, PipelineService
from tests import builders
from tests.builders import FAILED, NOW, SAMPLES, PlaceholderNode, Returns, incoming
from tests.scans import BAD_TABLE, PAYSLIP, PAYSLIP_TEXT, ScanLine, hocr, scan
from tests.unit.services.classification_support import (
    FIELDS,
    IBAN,
    INVOICE,
    Seeded,
    checks,
    document_with,
    extraction,
    fields_step,
    judge,
    model,
    output,
    policy_with,
    proposal,
    record,
    responder,
    rules_step,
    seed,
    signal_step,
)
from tests.unit.services.support import World

NO_MODEL = "no language model is configured"


async def classify(world: World, answer: JsonObject, text: str = INVOICE) -> MetadataResult:
    document = await document_with(world, text)
    result = await judge(world, document, model(answer))
    assert isinstance(result, MetadataResult)
    return result


# --- the language model's signal -------------------------------------------------------------


async def test_the_signal_asks_for_the_proposal_and_the_facts(world: World) -> None:
    seeded = await seed(world)
    fake = model(proposal())
    document = await document_with(world)

    result = await signal_step(world, fake).run(document)

    assert result.outcome is Outcome.OK
    assert result.model_version == "fake-llm 1"
    assert result.input["truncated"] is False
    assert (result.input["model"], result.input["endpoint"]) == ("fake-llm 1", "memory")
    assert result.input["contacts"] == 3
    fields = seeded.fields
    assert result.input["fields"] == {
        "a1": str(fields["Bezahlt"].id),
        "a2": str(fields["Fällig am"].id),
        "a3": str(fields["Rechnungsbetrag"].id),
        "a4": str(fields["Rechnungsnummer"].id),
    }
    assert output(result)["attempts"] == 1
    # Per attempt, then the request for the facts; the fake model reports no usage.
    assert output(result)["tokens"] == [
        {"prompt": None, "completion": None, "usage": {}},
        {"prompt": None, "completion": None, "request": "facts", "usage": {}},
    ]
    assert output(result)["facts"] == []
    assert result.input["facts_prompt"] == "facts-4"
    assert output(result)["answer"] == proposal()
    kept = output(result)["proposal"]
    assert kept["sender"] == {"value": "Stadtwerke Musterstadt GmbH", "evidence": None}
    assert (kept["recipient"], kept["title"], kept["language"]) == (
        "Max Nord",
        "Stromrechnung März 2026",
        "de",
    )
    # Fields by id.
    assert kept["fields"][str(fields["Rechnungsbetrag"].id)] == {
        "value": "84,20 €",
        "evidence": "Gesamtbetrag | 84,20 €",
    }
    assert str(fields["Bezahlt"].id) not in kept["fields"]

    request, facts = fake.requests
    assert request.schema_name == "proposal"
    assert request.system == SYSTEM
    # The facts on the same beginning: system prompt and document.
    assert (facts.schema_name, facts.system, facts.document) == (
        "facts",
        SYSTEM,
        request.document,
    )
    assert "- invoice_number: the number of an invoice" in facts.task
    assert (
        "Fields:\n"
        '- a2: "Fällig am" (date)\n'
        '- a3: "Rechnungsbetrag" (amount with currency)\n'
        '- a4: "Rechnungsnummer" (text)\n'
        '- a1: "Bezahlt" (yes or no)\n\n'
        "Document types, each with the keys of its fields:\n- Rechnung — fields: a2, a3, a4\n"
        "- Vertrag\n\n"
        "Fields for every document:\na1\n\n"
    ) in request.task
    assert "- Strom\n- Versicherung" in request.task
    # Contacts the text names (half of "Stadtwerke Beispielstadt"), not "AOK Bayern".
    assert "Contacts:\n- Stadtwerke Musterstadt GmbH\n- Stadtwerke Beispielstadt\n" in request.task
    assert "Postfach 12 34" in request.document


async def test_without_a_model_the_signal_abstains(world: World) -> None:
    result = await signal_step(world, None).run(await document_with(world))
    assert (result.outcome, output(result)[ABSTAINED]) == (Outcome.OK, NO_MODEL)


async def test_an_unfit_answer_is_asked_again(world: World) -> None:
    await seed(world)
    fake = model("Sure! Here is the JSON.", proposal())
    result = await signal_step(world, fake).run(await document_with(world))
    assert result.outcome is Outcome.OK
    assert output(result)["attempts"] == 2
    first, second, _facts = fake.requests
    # Once more as before, with the note last: the two calls begin alike.
    assert (second.system, second.document, second.task) == (
        first.system,
        first.document,
        first.task,
    )
    assert first.retry is None
    assert second.retry is not None
    assert "Your previous answer was not valid: the answer is not JSON" in second.retry


async def test_two_unfit_answers_fail_the_signal(world: World) -> None:
    await seed(world)
    injected = proposal() | {"space": "Shared", "owner": "mallory"}
    result = await signal_step(world, model(injected)).run(await document_with(world))
    assert result.outcome is Outcome.FAILED
    assert result.reason == (
        "the model's answer does not fit the schema: the answer: unexpected owner, space"
    )
    assert output(result)["attempts"] == 2
    assert len(output(result)["answers"]) == 2


async def test_the_signal_asks_the_model_at_most_as_often_as_a_node_lease_allows(
    world: World,
) -> None:
    """The proposal and the facts, each once more after an unfit answer: `MOST_MODEL_CALLS`,
    which the lease of a node's job counts."""
    await seed(world)
    fake = model("Sure! Here is the JSON.", proposal(), facts="not json")
    result = await signal_step(world, fake).run(await document_with(world))
    assert result.outcome is Outcome.OK
    assert len(fake.requests) == MOST_MODEL_CALLS


async def test_an_unreachable_model_raises_for_a_retry(world: World) -> None:
    def fail(request: StructuredRequest) -> str:
        raise LanguageModelError("cannot reach ollama:11434")

    with pytest.raises(LanguageModelError):
        await signal_step(world, FakeLanguageModel(fail)).run(await document_with(world))


async def exchanges(world: World, document: Document, node: Node) -> list[RunExchange]:
    return exchanges_from_json(
        json.loads(await world.object_store.get(exchanges_key(document.id, node)))
    )


async def test_what_was_sent_is_kept_per_run(world: World) -> None:
    await seed(world)
    fake = model("Sure! Here is the JSON.", proposal())
    document = await document_with(world)
    await signal_step(world, fake).run(document)

    (kept,) = await exchanges(world, document, Node.SIGNAL_LLM)
    assert kept.run == document.processing.run
    first, second, facts = kept.calls
    assert facts.task == fake.requests[2].task  # the request for the facts, kept with them
    sent = fake.requests[0]
    assert (first.system, first.document, first.task) == (SYSTEM, sent.document, sent.task)
    assert (first.user, first.retry) == ("", None)
    assert first.answer == "Sure! Here is the JSON."
    assert second.retry == fake.requests[1].retry is not None
    assert json.loads(second.answer) == proposal()
    assert (second.model, second.usage) == ("fake-llm 1", {})

    # The same run again replaces its calls; a later run is added.
    await signal_step(world, model(proposal())).run(document)
    (again,) = await exchanges(world, document, Node.SIGNAL_LLM)
    assert len(again.calls) == 2  # the proposal and the facts
    later = replace(document, processing=replace(document.processing, run=2))
    await signal_step(world, model(proposal())).run(later)
    assert [run.run for run in await exchanges(world, document, Node.SIGNAL_LLM)] == [1, 2]


async def test_the_exchanges_of_a_failed_signal_are_kept(world: World) -> None:
    await seed(world)
    document = await document_with(world)
    await signal_step(world, model("not json")).run(document)
    (kept,) = await exchanges(world, document, Node.SIGNAL_LLM)
    assert [call.answer for call in kept.calls] == ["not json", "not json"]


async def test_a_failure_to_keep_the_exchanges_does_not_fail_the_signal(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed(world)
    document = await document_with(world)
    put = world.object_store.put

    async def failing(key: str, data: bytes, *, content_type: str) -> None:
        if "/exchanges/" in key:
            raise OSError("the object store is full")
        await put(key, data, content_type=content_type)

    monkeypatch.setattr(world.object_store, "put", failing)
    result = await signal_step(world, model(proposal())).run(document)
    assert result.outcome is Outcome.OK
    assert not await world.object_store.exists(exchanges_key(document.id, Node.SIGNAL_LLM))


async def test_long_texts_are_shortened_but_checked_in_full(world: World) -> None:
    await seed(world)
    text = (
        INVOICE.replace("Musterstadt, 31.03.2026\n", "")
        + "\n".join(f"Zeile {number}" for number in range(3000))
        + "\nMusterstadt, 31.03.2026\n"
    )
    fake = model(proposal())
    outcome = await judge(world, await document_with(world, text), fake, input_budget=2000)
    assert isinstance(outcome, MetadataResult)
    assert outcome.result.input["truncated"] is True
    assert "characters left out" in fake.requests[0].document
    assert len(fake.requests[0].document) < 3000
    assert checks(outcome.result)["document_date"].ok


async def test_many_tags_list_those_named_in_the_text_first(world: World) -> None:
    await seed(world)
    async with world.uow() as uow:
        for number in range(10):
            await uow.tags.add(Tag.create(name=f"Aaa {number}", now=NOW))
        await uow.commit()
    fake = model(proposal())
    text = INVOICE + "\nTarif: Strom Basis\n"
    await signal_step(world, fake, max_tags=3).run(await document_with(world, text))
    request = fake.requests[0]
    assert "- Strom" in request.task
    assert request.task.count("- Aaa") == 2


async def add_contact(world: World, name: str, *aliases: str) -> Contact:
    contact = Contact.create(name=name, now=NOW, aliases=aliases)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    return contact


EXAMPLE_LETTER = INVOICE.replace("Stadtwerke Musterstadt GmbH", "Nord Krankenversicherung AG")


async def test_contacts_the_text_names_most_are_listed(world: World) -> None:
    await seed(world)
    await add_contact(world, "Nord Versicherungsgruppe", "Nord Krankenversicherung AG")
    await add_contact(world, "Südstädter Versicherung")
    await add_contact(world, "Nord Sport")
    fake = model(proposal())
    text = EXAMPLE_LETTER + "\nMuster Bäckerei, Südstadt\n"
    result = await signal_step(world, fake, max_contacts=3).run(await document_with(world, text))
    contacts = fake.requests[0].task.split("\n\nFields:")[0].split("\n\n", 1)[1]
    assert contacts == (
        "Contacts:\n"
        "- Nord Versicherungsgruppe (also written as: Nord Krankenversicherung AG)\n"
        "- Nord Sport\n"  # half of the words, like the next; then by name
        "- Stadtwerke Musterstadt GmbH"
    )  # not the contacts whose words the text does not show
    assert result.input["contacts_listed"] == 3


async def test_a_copied_line_of_the_lists_is_kept_as_the_name(world: World) -> None:
    await seed(world)
    contact = await add_contact(world, "Nord Versicherungsgruppe", "Nord Krankenversicherung AG")
    document = await document_with(world, EXAMPLE_LETTER)
    lines = model(proposal())
    await signal_step(world, lines).run(document)
    listed = [line[2:] for line in lines.requests[0].task.splitlines() if line.startswith("- ")]
    sender = "Nord Versicherungsgruppe (also written as: Nord Krankenversicherung AG)"
    (kind,) = (line for line in listed if line.startswith("Rechnung — fields: "))
    assert sender in listed
    answer = proposal(
        sender={"value": sender, "evidence": "Nord Krankenversicherung AG"}, document_type=kind
    )

    signal = await signal_step(world, model(answer)).run(document)

    assert output(signal)["answer"] == answer  # what the model said
    kept = output(signal)["proposal"]
    assert kept["sender"]["value"] == "Nord Versicherungsgruppe"
    assert kept["document_type"] == "Rechnung"

    result = await classify(world, answer, EXAMPLE_LETTER)
    found = checks(result.result)
    assert found["contact"].ok and found["contact"].proposed == "Nord Versicherungsgruppe"
    assert found["contact"].new_name is None
    assert result.changes.contact_id == contact.id
    assert found["document_type"].new_name is None


async def test_type_descriptions_are_listed(world: World) -> None:
    await seed(world)
    async with world.uow() as uow:
        await uow.document_types.add(
            DocumentType.create(name="Lohnabrechnung", now=NOW, description="Entgeltbescheinigung")
        )
        await uow.commit()
    fake = model(proposal())
    await signal_step(world, fake).run(await document_with(world))
    assert "- Lohnabrechnung: Entgeltbescheinigung\n- Rechnung — fields: " in fake.requests[0].task


# --- the judge --------------------------------------------------------------------------------


async def test_a_verified_classification_is_applied(world: World) -> None:
    seeded = await seed(world)
    outcome = await judge(world, await document_with(world), model(proposal()))

    assert isinstance(outcome, MetadataResult)
    result, changes = outcome.result, outcome.changes
    assert result.outcome is Outcome.OK
    assert result.confidence == 1
    assert result.model_version == "fake-llm 1"
    assert changes == DocumentChanges(
        contact_id=seeded.contacts["Stadtwerke Musterstadt GmbH"].id,
        document_type_id=seeded.types["Rechnung"].id,
        document_date=date(2026, 3, 31),
    )
    assert outcome.add_tags == frozenset({seeded.tags["Strom"].id})
    assert result.input == {
        "truncated": False,
        "model": "fake-llm 1",
        "endpoint": "memory",
        "signals": {"signal_facts": "facts", "signal_llm": "fake-llm 1"},
    }
    found = checks(result)
    assert set(found) == {"contact", "document_type", "topic", "tags", "document_date"}
    (candidate, *_) = found["contact"].candidates
    assert [source.signal for source in candidate.sources] == ["signal_llm", "signal_facts"]
    assert candidate.sources[1].named_in_text is True


@pytest.mark.parametrize(
    "name",
    ["Stadtwerke Musterstadt", "STADTWERKE MUSTERSTADT GMBH", "Stadtwerke Musterstdt GmbH"],
)
async def test_the_contact_is_matched_and_shown_in_the_text(world: World, name: str) -> None:
    seeded = await seed(world)
    result = await classify(world, proposal(sender={"value": name, "evidence": None}))
    contact = checks(result.result)["contact"]
    assert contact.ok
    assert contact.confidence >= builders.THRESHOLDS.accept
    assert result.changes.contact_id == seeded.contacts["Stadtwerke Musterstadt GmbH"].id


async def test_an_unknown_contact_is_proposed_as_new(world: World) -> None:
    await seed(world)
    text = INVOICE.replace("Stadtwerke Musterstadt GmbH", "Elektro Huber")
    result = await classify(
        world, proposal(sender={"value": "Elektro Huber", "evidence": None}), text
    )
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.new_name == "Elektro Huber"
    assert contact.suggestion is None
    assert result.changes.contact_id is UNSET
    assert result.result.outcome is Outcome.UNCERTAIN
    assert (result.result.reason or "").startswith(
        "contact: no contact matches 'Elektro Huber'; a new contact is proposed"
    )


async def test_a_contact_absent_from_the_text_is_only_suggested(world: World) -> None:
    seeded = await seed(world)
    result = await classify(world, proposal(sender={"value": "AOK Bayern", "evidence": None}))
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.reason == "the contact 'AOK Bayern' does not appear in the text"
    assert contact.suggestion == str(seeded.contacts["AOK Bayern"].id)
    assert contact.confidence < builders.THRESHOLDS.accept


async def test_a_similar_contact_is_suggested(world: World) -> None:
    seeded = await seed(world)
    result = await classify(
        world, proposal(sender={"value": "Stadtwerk Musterstadt Netz", "evidence": None})
    )
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.suggestion == str(seeded.contacts["Stadtwerke Musterstadt GmbH"].id)
    assert contact.reason == (
        "'Stadtwerk Musterstadt Netz' is only similar to the contact 'Stadtwerke Musterstadt GmbH'"
    )
    thresholds = builders.THRESHOLDS
    assert thresholds.suggest <= contact.confidence < thresholds.accept


async def test_the_contact_itself_must_be_named(world: World) -> None:
    """A typo in the text matches the contact closely, but the contact is not named."""
    seeded = await seed(world)
    text = INVOICE.replace("Stadtwerke Musterstadt GmbH", "Stadtwerke Musterstad GmbH")
    result = await classify(
        world, proposal(sender={"value": "Stadtwerke Musterstad GmbH", "evidence": None}), text
    )
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.suggestion == str(seeded.contacts["Stadtwerke Musterstadt GmbH"].id)
    assert contact.reason == "the contact 'Stadtwerke Musterstadt GmbH' does not appear in the text"


async def test_ambiguous_contacts_are_uncertain(world: World) -> None:
    await seed(world, contacts=("Muster GmbH", "Muster AG"))
    text = INVOICE.replace("Stadtwerke Musterstadt GmbH", "Muster")
    result = await classify(world, proposal(sender={"value": "Muster", "evidence": None}), text)
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.reason == "'Muster' matches several contacts"


async def test_the_recipient_is_never_the_contact(world: World) -> None:
    seeded = await seed(world)
    await add_contact(world, "Max Nord")
    result = await classify(world, proposal(sender={"value": "Max Nord", "evidence": None}))
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.reason == "'Max Nord' is the recipient, not the sender"
    assert result.changes.contact_id is UNSET
    assert seeded.contacts  # the others stay untouched


async def test_an_identifier_in_the_text_backs_the_contact(world: World) -> None:
    """The model reads only a similar name; the contact's customer number in the text stands
    for it, but alone it is no more than a suggestion."""
    seeded = await seed(world)
    utility = seeded.contacts["Stadtwerke Musterstadt GmbH"]
    utility.set_identifiers([Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K-77881")])
    async with world.uow() as uow:
        await uow.contacts.update(utility)
        await uow.commit()
    text = INVOICE.replace("Stadtwerke Musterstadt GmbH", "SWM") + "\nKundennummer K-77881\n"
    result = await classify(world, proposal(sender={"value": "SWM", "evidence": None}), text)
    contact = checks(result.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN
    assert contact.suggestion == str(utility.id)
    assert contact.reason == "'SWM' is no contact, and only other signals point to " + (
        "'Stadtwerke Musterstadt GmbH'"
    )
    (candidate, new) = contact.candidates
    assert candidate.sources[0].identifiers == ("customer_number",)
    assert (new.value, new.label) == (None, "SWM")


async def test_no_contact(world: World) -> None:
    await seed(world)
    result = await classify(world, proposal(sender={"value": None, "evidence": None}))
    assert checks(result.result)["contact"].reason == "no contact recognised"


@pytest.mark.parametrize(
    ("answer", "reason", "new_name"),
    [
        (
            {"document_type": "Mahnung"},
            "no document type fits; a new type 'Mahnung' is proposed",
            "Mahnung",
        ),
        (
            {"document_type": None, "new_document_type": "Werbung"},
            "no document type fits; a new type 'Werbung' is proposed",
            "Werbung",
        ),
        ({"document_type": None}, "no document type recognised", None),
    ],
)
async def test_uncertain_document_types(
    world: World, answer: dict[str, Any], reason: str, new_name: str | None
) -> None:
    await seed(world)
    result = await classify(world, proposal(**answer))
    kind = checks(result.result)["document_type"]
    assert kind.outcome is Outcome.UNCERTAIN
    assert kind.reason == reason
    assert kind.new_name == new_name
    assert result.changes.document_type_id is UNSET


async def test_document_types_are_matched_regardless_of_case(world: World) -> None:
    seeded = await seed(world)
    result = await classify(world, proposal(document_type="rechnung"))
    assert result.changes.document_type_id == seeded.types["Rechnung"].id


async def test_new_tags_are_only_proposed(world: World) -> None:
    seeded = await seed(world)
    result = await classify(
        world, proposal(tags=["Strom", "Energie", "Strom"], new_tags=["Abschlag"])
    )
    tags = checks(result.result)["tags"]
    assert tags.ok
    assert tags.value == [str(seeded.tags["Strom"].id)]
    assert tags.suggestion is None  # the new ones stand in the proposal
    assert tags.proposed == {"tags": ["Strom", "Energie", "Strom"], "new_tags": ["Abschlag"]}
    assert result.result.outcome is Outcome.OK
    assert result.add_tags == frozenset({seeded.tags["Strom"].id})


async def test_tags_set_by_hand_are_neither_listed_nor_set(world: World) -> None:
    seeded = await seed(world)
    paid = Tag.create(name="Bezahlt", now=NOW, assignment=Assignment.MANUAL)
    group = Tag.create(name="Versorger", now=NOW, scope=TagScope.CONTACT)
    async with world.uow() as uow:
        await uow.tags.add(paid)
        await uow.tags.add(group)
        await uow.commit()
    fake = model(proposal(tags=["Strom", "Bezahlt", "Versorger"]))
    result = await judge(world, await document_with(world, INVOICE), fake)
    assert "- Bezahlt" not in fake.requests[0].task and "- Versorger" not in fake.requests[0].task
    assert "- Strom" in fake.requests[0].task
    assert isinstance(result, MetadataResult)
    assert result.add_tags == frozenset({seeded.tags["Strom"].id})


@pytest.mark.parametrize(
    ("value", "evidence", "reason", "suggestion"),
    [
        ("2026-03-31", None, "no quoted passage", "2026-03-31"),
        (
            "2026-03-30",
            "Musterstadt, 31.03.2026",
            "the quoted passage does not show the value",
            "2026-03-30",
        ),
        (
            "2026-03-31",
            "31.03.2025",
            "the quoted passage does not appear in the text",
            "2026-03-31",
        ),
        ("31.13.2026", None, "'31.13.2026' is not a date", None),
        ("2026-02-30", None, "'2026-02-30' is not a date", None),
        ("1850-03-31", None, "1850-03-31 is not plausible", None),
        ("2030-03-31", None, "2030-03-31 is not plausible", None),
        (None, None, "no date recognised", None),
    ],
)
async def test_uncertain_dates(
    world: World, value: str | None, evidence: str | None, reason: str, suggestion: str | None
) -> None:
    await seed(world)
    text = INVOICE + "\nGültig bis 31.03.2030, gegründet 31.03.1850\n"
    result = await classify(
        world, proposal(document_date={"value": value, "evidence": evidence}), text
    )
    check = checks(result.result)["document_date"]
    assert check.outcome is Outcome.UNCERTAIN
    assert check.reason == reason
    assert check.suggestion == suggestion
    assert result.changes.document_date is UNSET


async def test_a_date_written_in_german_is_read(world: World) -> None:
    await seed(world)
    answer = proposal(document_date={"value": "31. März 2026", "evidence": "Stand: 31. März 2026"})
    result = await classify(world, answer, INVOICE + "\nStand: 31. März 2026\n")
    assert result.changes.document_date == date(2026, 3, 31)


async def test_nothing_recognised_fails(world: World) -> None:
    await seed(world)
    result = await judge(world, await document_with(world), FakeLanguageModel())
    assert isinstance(result, NodeResult)
    assert result.outcome is Outcome.FAILED
    assert result.reason == "nothing recognised: no contact, document type or date"


async def test_without_a_model_a_person_classifies(world: World) -> None:
    await seed(world)
    outcome = await judge(world, await document_with(world), None)
    assert isinstance(outcome, MetadataResult)
    assert outcome.result.outcome is Outcome.UNCERTAIN
    assert outcome.result.model_version == "judge"
    assert outcome.result.input == {"signals": {"signal_facts": "facts", "signal_llm": "abstained"}}
    found = checks(outcome.result)
    assert found["contact"].reason == "no contact recognised (the language model did not answer)"
    assert found["document_date"].reason == (
        f"no date recognised: the language model gave none ({NO_MODEL})"
    )
    assert outcome.changes == DocumentChanges()


async def test_a_contact_named_by_an_alias_is_applied(world: World) -> None:
    """The model gives the listed name or the one in the text; the text shows an alias."""
    await seed(world)
    example = await add_contact(world, "Nord Versicherungsgruppe", "Nord Krankenversicherung AG")
    for name in ("Nord Versicherungsgruppe", "Nord Krankenversicherung AG"):
        result = await classify(
            world, proposal(sender={"value": name, "evidence": None}), EXAMPLE_LETTER
        )
        assert checks(result.result)["contact"].ok
        assert result.changes.contact_id == example.id


async def test_without_the_alias_the_contact_is_new(world: World) -> None:
    await seed(world)
    await add_contact(world, "Nord Versicherungsgruppe")
    result = await classify(
        world,
        proposal(sender={"value": "Nord Krankenversicherung AG", "evidence": None}),
        EXAMPLE_LETTER,
    )
    contact = checks(result.result)["contact"]
    assert contact.new_name == "Nord Krankenversicherung AG"


async def test_an_alias_of_another_contact_does_not_count_as_named(world: World) -> None:
    """The other insurer's alias in the text does not name the example."""
    await seed(world)
    example = await add_contact(world, "Nord Versicherungsgruppe")
    await add_contact(world, "Muster", "Nord Krankenversicherung AG Muster")
    result = await classify(
        world,
        proposal(sender={"value": "Nord Versicherungsgruppe", "evidence": None}),
        EXAMPLE_LETTER,
    )
    contact = checks(result.result)["contact"]
    assert not contact.ok
    assert contact.suggestion == str(example.id)


# --- fields -------------------------------------------------------------------------------


async def extract(
    world: World, answer: JsonObject, text: str = INVOICE
) -> tuple[Seeded, MetadataResult]:
    seeded = await seed(world)
    document = await document_with(world, text, seeded.types["Rechnung"])
    result = await fields_step(world, model(answer)).run(document)
    assert isinstance(result, MetadataResult)
    return seeded, result


def field_check(seeded: Seeded, result: MetadataResult, name: str) -> FieldCheck:
    return checks(result.result)[field_key(seeded.fields[name].id)]


async def test_verified_fields_are_applied(world: World) -> None:
    seeded, result = await extract(world, extraction())
    assert result.result.outcome is Outcome.OK
    fields = seeded.fields
    assert result.changes.fields == {
        fields["Rechnungsbetrag"].id: Money(Decimal("84.20"), "EUR"),
        fields["Rechnungsnummer"].id: "R-2026-0815",
        fields["Fällig am"].id: date(2026, 4, 15),
    }
    paid = field_check(seeded, result, "Bezahlt")
    assert paid.ok and paid.value is None  # a global field may be missing
    assert result.result.input["fields"] == {
        "a1": str(fields["Bezahlt"].id),
        "a2": str(fields["Fällig am"].id),
        "a3": str(fields["Rechnungsbetrag"].id),
        "a4": str(fields["Rechnungsnummer"].id),
    }


@pytest.mark.parametrize(
    ("answer", "name", "reason", "suggestion"),
    [
        (
            {
                "a3": {
                    "value": {"amount": "99.99", "currency": "EUR"},
                    "evidence": "Gesamtbetrag | 84,20 €",
                }
            },
            "Rechnungsbetrag",
            "'Rechnungsbetrag': the quoted passage does not show the value",
            {"amount": "99.99", "currency": "EUR"},
        ),
        (
            {"a3": {"value": {"amount": "84.20", "currency": "EUR"}, "evidence": None}},
            "Rechnungsbetrag",
            "'Rechnungsbetrag': no quoted passage",
            {"amount": "84.20", "currency": "EUR"},
        ),
        (
            {
                "a3": {
                    "value": {"amount": "84.20", "currency": "USD"},
                    "evidence": "Gesamtbetrag | 84,20 €",
                }
            },
            "Rechnungsbetrag",
            "'Rechnungsbetrag': the currency USD does not appear in the text",
            {"amount": "84.20", "currency": "USD"},
        ),
        (
            {"a3": {"value": "zwölf Euro", "evidence": None}},
            "Rechnungsbetrag",
            "'zwölf Euro' is not a valid value of 'Rechnungsbetrag' (amount)",
            None,
        ),
        (
            {"a4": {"value": None, "evidence": None}},
            "Rechnungsnummer",
            "'Rechnungsnummer' was not found",
            None,
        ),
        (
            {"a4": {"value": "R-2026-0816", "evidence": "Rechnung Nr. R-2026-0815"}},
            "Rechnungsnummer",
            "'Rechnungsnummer': the quoted passage does not show the value",
            "R-2026-0816",
        ),
        (
            {"a4": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815 vom"}},
            "Rechnungsnummer",
            "'Rechnungsnummer': the quoted passage does not appear in the text",
            "R-2026-0815",
        ),
        (
            {"a2": {"value": "2026-04-16", "evidence": "Zahlbar bis 15.04.2026."}},
            "Fällig am",
            "'Fällig am': the quoted passage does not show the value",
            "2026-04-16",
        ),
        (
            {"a1": {"value": True, "evidence": None}},
            "Bezahlt",
            "'Bezahlt': no quoted passage",
            True,
        ),
        (
            {"a1": {"value": True, "evidence": "Nr."}},
            "Bezahlt",
            "'Bezahlt': the quoted passage is too short to show the value",
            True,
        ),
        (
            {"a1": {"value": True, "evidence": "31"}},
            "Bezahlt",
            "'Bezahlt': the quoted passage does not appear in the text",
            True,
        ),
        (
            {"a4": {"value": "R-2026", "evidence": "Rechnung Nr. R-2026-0815"}},
            "Rechnungsnummer",
            "'Rechnungsnummer': the quoted passage does not show the value",
            "R-2026",
        ),
        (
            {
                "a3": {
                    "value": {"amount": "84.20", "currency": "BIS"},
                    "evidence": "Gesamtbetrag | 84,20 €",
                }
            },
            "Rechnungsbetrag",
            "'Rechnungsbetrag': the currency BIS does not appear in the text",
            {"amount": "84.20", "currency": "BIS"},
        ),
    ],
)
async def test_uncertain_fields(
    world: World, answer: dict[str, Any], name: str, reason: str, suggestion: object
) -> None:
    seeded, result = await extract(world, extraction(**answer))
    check = field_check(seeded, result, name)
    assert check.outcome is Outcome.UNCERTAIN
    assert check.reason == reason
    assert check.suggestion == suggestion
    assert seeded.fields[name].id not in result.changes.fields
    assert result.result.outcome is Outcome.UNCERTAIN


async def test_a_date_equal_to_the_document_date_is_only_suggested(world: World) -> None:
    seeded = await seed(world)
    document = await document_with(world, type=seeded.types["Rechnung"])
    document.document_date = date(2026, 3, 31)
    answer = extraction(a2={"value": "2026-03-31", "evidence": "Musterstadt, 31.03.2026"})
    result = await fields_step(world, model(answer)).run(document)
    assert isinstance(result, MetadataResult)
    check = field_check(seeded, result, "Fällig am")
    assert check.outcome is Outcome.UNCERTAIN
    assert check.reason == "'Fällig am': the same date as the document date"
    assert check.suggestion == "2026-03-31"
    assert seeded.fields["Fällig am"].id not in result.changes.fields


@pytest.mark.parametrize(("day", "plausible"), [("2027-10-08", True), ("2027-10-09", False)])
async def test_a_date_lies_at_most_366_days_after_today_in_the_zone_of_tz(
    world: World, day: str, plausible: bool
) -> None:
    """The document date, a date field and a period field, read at `LATE`: today is the 7th, in
    UTC still the 6th."""
    seeded = await seed(world)
    invoice = seeded.types["Rechnung"]
    period = FieldDefinition.create(
        name="Zeitraum", data_type=FieldType.PERIOD, document_type_ids=[invoice.id], now=NOW
    )
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    world.clock.set(builders.LATE)
    stated, span = f"Stand: {day}", f"Zeitraum: 2027-10-01 bis {day}"
    read: JsonObject = {"value": day, "evidence": stated}
    document = await document_with(world, f"{INVOICE}\n{stated}\n\n{span}\n", invoice)
    # Keys by name: a2 Fällig am, a5 Zeitraum.
    answer = extraction(
        a2=read, a5={"value": {"start": "2027-10-01", "end": day}, "evidence": span}
    )
    fields = await fields_step(world, model(answer)).run(document)
    judged = await judge(world, document, model(proposal(document_date=read)))
    assert isinstance(fields, MetadataResult) and isinstance(judged, MetadataResult)
    found = [
        checks(judged.result)["document_date"],
        field_check(seeded, fields, "Fällig am"),
        checks(fields.result)[field_key(period.id)],
    ]
    if plausible:
        assert [check.ok for check in found] == [True] * 3, [check.reason for check in found]
    else:
        assert [[reason.code for reason in check.reasons] for check in found] == [
            [ReasonCode.DATE_IMPLAUSIBLE],
            [ReasonCode.DATE_IMPLAUSIBLE],
            [ReasonCode.PERIOD_IMPLAUSIBLE],
        ]


async def test_values_are_read_leniently(world: World) -> None:
    seeded, result = await extract(
        world,
        extraction(
            a1={"value": True, "evidence": "Zahlbar bis 15.04.2026."},
            a3={
                "value": {"amount": "84,2", "currency": "eur"},
                "evidence": "Gesamtbetrag | 84,20 €",
            },
        ),
    )
    fields = seeded.fields
    assert result.changes.fields[fields["Rechnungsbetrag"].id] == Money(Decimal("84.2"), "EUR")
    assert result.changes.fields[fields["Bezahlt"].id] is True


async def test_an_optional_field_may_stay_empty_but_a_value_must_be_shown(world: World) -> None:
    seeded = await seed(world)
    number = seeded.fields["Rechnungsnummer"]
    number.require(types=[])
    async with world.uow() as uow:
        await uow.fields.update(number)
        await uow.commit()
    document = await document_with(world, INVOICE, seeded.types["Rechnung"])
    for answer, outcome in (
        (extraction(), Outcome.OK),
        (extraction(a4={"value": "R-2026", "evidence": None}), Outcome.UNCERTAIN),
    ):
        result = await fields_step(world, model(answer)).run(document)
        assert isinstance(result, MetadataResult)
        assert field_check(seeded, result, "Rechnungsnummer").outcome is outcome


PAY_SLIP = """\
# Nordlicht Software AG

Entgeltabrechnung März 2026

| Bezüge | Betrag |
| --- | --- |
| Gehalt | 5.166,67 |
| Nettoverdienst | 2.987,45 |
"""


@pytest.mark.parametrize(
    ("value", "currency", "outcome"),
    [
        ("2.987,45", "EUR", Outcome.OK),  # as the slip prints it
        ("2.987,45 EUR", "EUR", Outcome.OK),
        ("2.987,45 USD", "EUR", Outcome.UNCERTAIN),
        ("2.987,45 EUR", "CHF", Outcome.UNCERTAIN),
    ],
)
async def test_an_amount_without_any_currency_in_the_text_is_in_the_default_one(
    world: World, value: str, currency: str, outcome: Outcome
) -> None:
    seeded = await seed(world)
    document = await document_with(world, PAY_SLIP, seeded.types["Rechnung"])
    answer = extraction(a3={"value": value, "evidence": "| Nettoverdienst | 2.987,45 |"})
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(answer),
        world.clock,
        policy_with(default_currency=currency),
        zone=world.zone,
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.outcome is outcome, check.reason
    if outcome is Outcome.OK:
        assert result.changes.fields[seeded.fields["Rechnungsbetrag"].id] == Money(
            Decimal("2987.45"), currency
        )
    else:
        assert (check.reason or "").endswith("does not appear in the text")


@pytest.mark.parametrize(
    ("amount", "number"),
    [
        ("2987.45", "4711"),
        ("12345678901234567.25", "1234567890123456.789"),
        ("-12345678901234567.25", "1234567890123456.789"),
    ],
)
async def test_a_number_the_model_gives_as_a_json_number_is_read_as_written(
    world: World, amount: str, number: str
) -> None:
    """Against the schema, which asks for text; in a German document a point before three
    digits stays a decimal point."""
    seeded = await seed(world)
    reading = FieldDefinition.create(
        name="Zählerstand",
        data_type=FieldType.NUMBER,
        document_type_ids=[seeded.types["Rechnung"].id],
        now=NOW,
    )
    async with world.uow() as uow:
        await uow.fields.add(reading)
        await uow.commit()
    text = PAY_SLIP + (
        "| Summe | 12.345.678.901.234.567,25 |\n| Summe | 12.345.678.901.234.567,25- |\n"
        "| Zählerstand | 1.234.567.890.123.456,789 |\n| Zählerstand alt | 4711 |\n"
    )
    document = await document_with(world, text, seeded.types["Rechnung"])
    quotes = {
        "2987.45": "| Nettoverdienst | 2.987,45 |",
        "12345678901234567.25": "| Summe | 12.345.678.901.234.567,25 |",
        "-12345678901234567.25": "| Summe | 12.345.678.901.234.567,25- |",
        "4711": "| Zählerstand alt | 4711 |",
        "1234567890123456.789": "| Zählerstand | 1.234.567.890.123.456,789 |",
    }
    answer = json.dumps(
        extraction(
            a3={"value": {"amount": "AMOUNT", "currency": "EUR"}, "evidence": quotes[amount]},
            a5={"value": "NUMBER", "evidence": quotes[number]},
        )
    )
    answer = answer.replace('"AMOUNT"', amount).replace('"NUMBER"', number)
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(answer),
        world.clock,
        policy_with(default_currency="EUR"),
        zone=world.zone,
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.outcome is Outcome.OK, check.reason
    assert result.changes.fields[seeded.fields["Rechnungsbetrag"].id] == Money(
        Decimal(amount), "EUR"
    )
    assert result.changes.fields[reading.id] == Decimal(number)


async def test_a_long_number_the_model_gives_with_an_exponent_is_no_value(world: World) -> None:
    """It stays its text, which reads as no number: nothing is stored and nothing suggested."""
    seeded = await seed(world)
    document = await document_with(world, PAY_SLIP, seeded.types["Rechnung"])
    value = {"amount": "AMOUNT", "currency": "EUR"}
    answer = json.dumps(
        extraction(a3={"value": value, "evidence": "| Nettoverdienst | 2.987,45 |"})
    )
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(answer.replace('"AMOUNT"', "1.234567890123456725E+16")),
        world.clock,
        policy_with(default_currency="EUR"),
        zone=world.zone,
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.outcome is Outcome.UNCERTAIN
    assert "is not a valid value" in (check.reason or "")
    assert check.suggestion is None
    assert seeded.fields["Rechnungsbetrag"].id not in result.changes.fields


BROKEN_SCAN = """\
Abrechnung der Brutto-Netto-Bezüge
Gesamt-Brutto

0020Ausbildungsvergiitung kfm.
620
Netto-Verdienst 310,00 EUR
"""


@pytest.mark.parametrize(
    ("value", "evidence", "reason"),
    [
        # The label alone, the value from a fragment ten lines below.
        ("620,00 EUR", "Gesamt-Brutto", "the quoted passage does not show the value"),
        ("620,00 EUR", "620", "the quoted passage does not show the value"),
        ("620,00 EUR", None, "no quoted passage"),
        ("310,00 EUR", "Netto-Verdienst 310,00 EUR", None),
    ],
)
async def test_the_quoted_passage_must_show_the_value(
    world: World, value: str, evidence: str | None, reason: str | None
) -> None:
    seeded, result = await extract(
        world, extraction(a3={"value": value, "evidence": evidence}), BROKEN_SCAN
    )
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.reason == (None if reason is None else f"'Rechnungsbetrag': {reason}")
    assert check.ok is (reason is None)


def recognised(*readings: PageReading) -> NodeResult:
    """The OCR's entry, with how well it read the pages."""
    return NodeResult(outcome=Outcome.OK, output={"readings": readings_to_json(readings)})


@pytest.mark.parametrize(
    ("readings", "located", "reason"),
    [
        # The quote's page: a broken scan, 10 % of its words unsure.
        ((PageReading(1, 224, 23),), 1, "page 1 was poorly read (10% of its words unsure)"),
        ((PageReading(1, 224, 23), PageReading(2, 400, 8)), 2, None),  # the quote on a good page
        ((PageReading(1, 224, 23), PageReading(2, 400, 8)), None, "page 1 was poorly read"),
        ((PageReading(1, 409, 8),), None, None),  # a good scan
        ((), None, None),  # text of its own, or recognised before readings
    ],
)
async def test_a_value_on_a_poorly_read_page_is_only_suggested(
    world: World, readings: tuple[PageReading, ...], located: int | None, reason: str | None
) -> None:
    seeded = await seed(world)
    document = await document_with(world, INVOICE, seeded.types["Rechnung"])
    await record(world, document, Node.OCR, recognised(*readings))
    await world.object_store.put(archive_key(document.id), FAKE_PDF, content_type="application/pdf")
    pages = [""] * 2
    if located is not None:
        pages[located - 1] = INVOICE
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(extraction()),
        world.clock,
        builders.CLASSIFICATION,
        zone=world.zone,
        locator=FakeTextLocator(pages),
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    amount = field_check(seeded, result, "Rechnungsbetrag")
    paid = field_check(seeded, result, "Bezahlt")
    assert paid.ok  # yes or no is not read as written
    if reason is None:
        assert amount.ok
        return
    assert (amount.reason or "").startswith(f"'Rechnungsbetrag': {reason}")
    assert amount.suggestion == {"amount": "84.20", "currency": "EUR"}
    assert seeded.fields["Rechnungsbetrag"].id not in result.changes.fields


async def test_the_document_date_on_a_poorly_read_page_is_only_suggested(world: World) -> None:
    await seed(world)
    document = await document_with(world)
    await record(world, document, Node.OCR, recognised(PageReading(1, 224, 23)))
    result = await judge(world, document, model(proposal()), poor_reading=0.11)
    assert isinstance(result, MetadataResult)
    assert checks(result.result)["document_date"].ok  # 10 % stays below 0.11
    result = await judge(world, document, model(proposal()))
    assert isinstance(result, MetadataResult)
    check = checks(result.result)["document_date"]
    assert check.reason == "page 1 was poorly read (10% of its words unsure)"
    assert check.suggestion == "2026-03-31"
    assert result.changes.document_date is UNSET


async def test_the_readings_are_those_of_the_latest_ocr_that_made_a_text(world: World) -> None:
    # The rule of `PipelineService.reading`: a failed attempt after it read nothing.
    await seed(world)
    document = await document_with(world)
    await record(world, document, Node.OCR, recognised(PageReading(1, 224, 23)))
    await record(
        world, document, Node.OCR, NodeResult(outcome=Outcome.FAILED, reasons=(written("timeout"),))
    )
    result = await judge(world, document, model(proposal()))
    assert isinstance(result, MetadataResult)
    check = checks(result.result)["document_date"]
    assert check.reason == "page 1 was poorly read (10% of its words unsure)"


# --- how sure the reading is: content, the value's surroundings, its own words ---------------

PAYSLIP_DATE: JsonObject = {"value": "2022-06-24", "evidence": "Datum «oso: see 24.06.2022"}
AROUND_HEADER = {"Personalnummer": 30, "Brutto/Netto-Bezüge": 40, "004711": 50}
"""Three words of the header around the pay slip's date, read unsure."""
AROUND_THE_DATE = "the text around the value was poorly read (3 of 20 content words unsure)"


async def scanned(
    world: World,
    lines: tuple[ScanLine, ...] = PAYSLIP,
    *,
    kept: bool = True,
    counted: bool = True,
    on_page: int = 1,
    read: tuple[ScanLine, ...] | None = None,
) -> tuple[Seeded, Document]:
    """An invoice-typed document whose text is that of `lines`, recognised by Tesseract (as
    `read`, if given): the OCR's entry with the counts (`counted`: with content; else as
    before content was counted) and, if `kept`, its words beside the archive (for page
    `on_page`)."""
    seeded = await seed(world)
    text = "\n".join(line.text for line in lines)
    document = await document_with(world, text, seeded.types["Rechnung"])
    words = hocr_words(hocr(read or lines))
    reading = PageReading.of(1, words)
    if not counted:
        reading = PageReading(1, reading.words, reading.unsure)
    await record(world, document, Node.OCR, recognised(reading))
    store = world.object_store
    await store.put(archive_key(document.id), FAKE_PDF, content_type="application/pdf")
    if kept:
        data = json.dumps(reading_to_json([PageWords(on_page, words)])).encode()
        await store.put(reading_key(document.id), data, content_type="application/json")
    return seeded, document


async def judged_date(
    world: World,
    document: Document,
    *,
    located: bool = True,
    text: str = PAYSLIP_TEXT,
    date_check: JsonObject = PAYSLIP_DATE,
) -> FieldCheck:
    locator = FakeTextLocator([text]) if located else None
    result = await judge(
        world, document, model(proposal(document_date=date_check)), locator=locator
    )
    assert isinstance(result, MetadataResult)
    return checks(result.result)["document_date"]


async def test_a_date_read_sure_among_noise_is_applied(world: World) -> None:
    """The pay slip: 10 % of all words unsure, nearly all of them noise; the date at 96 %."""
    _, document = await scanned(world)
    check = await judged_date(world, document)
    assert check.ok and check.value == "2022-06-24"


async def test_a_page_read_before_content_was_counted_keeps_the_old_rule(world: World) -> None:
    _, document = await scanned(world, counted=False, kept=False)
    check = await judged_date(world, document)
    assert check.reason == "page 1 was poorly read (10% of its words unsure)"
    assert check.suggestion == "2022-06-24"


async def test_a_date_read_unsure_on_a_well_read_page_is_only_suggested(world: World) -> None:
    _, document = await scanned(world, scan(PAYSLIP, {"24.06.2022": 30}))
    check = await judged_date(world, document)
    assert check.reason == "the value was read unsure (30%)"
    assert check.suggestion == "2022-06-24" and check.value is None


@pytest.mark.parametrize(
    ("kept", "located", "on_page"),
    [
        (False, True, 1),  # no words kept: read before, or by the vision language model
        (True, True, 2),  # no words where the quote stands
    ],
)
async def test_without_the_value_s_words_the_page_alone_decides(
    world: World, kept: bool, located: bool, on_page: int
) -> None:
    _, document = await scanned(
        world, scan(PAYSLIP, {"24.06.2022": 30}), kept=kept, on_page=on_page
    )
    check = await judged_date(world, document, located=located)
    assert check.ok and check.value == "2022-06-24"


@pytest.mark.parametrize("data", [b"{broken", b'{"version": 99, "words": []}'])
async def test_words_that_cannot_be_read_leave_the_page_to_decide(
    world: World, data: bytes
) -> None:
    _, document = await scanned(world, scan(PAYSLIP, {"24.06.2022": 30}))
    await world.object_store.put(reading_key(document.id), data, content_type="application/json")
    check = await judged_date(world, document)
    assert check.ok and check.value == "2022-06-24"


async def test_the_poorly_read_place_names_itself_first(world: World) -> None:
    unsure = {"24.06.2022": 30, **AROUND_HEADER}
    _, document = await scanned(world, scan(BAD_TABLE, unsure))
    check = await judged_date(world, document)
    assert check.reason == AROUND_THE_DATE  # before the value's own 30 %


async def test_reprocessing_after_the_ocr_judges_the_kept_words_again(world: World) -> None:
    """A run from the judge on reads `reading.json` again, without reading the scan again:
    a rule about the words applies to documents read before it."""
    await seed(world)
    store = world.object_store
    words = hocr_words(hocr(BAD_TABLE))
    ocr = FakeOcr(readings=[PageReading.of(1, words)], words=[PageWords(1, words)])
    pipeline = world.pipeline(
        {
            Node.OCR: OcrNode(store, ocr),
            Node.PARSE: ParseNode(store, FakeParser(PAYSLIP_TEXT)),
            Node.SIGNAL_LLM: signal_step(world, model(proposal(document_date=PAYSLIP_DATE))),
            Node.SIGNAL_FACTS: FactsSignal(world.uow, store),
            Node.JUDGE: JudgeNode(
                world.uow,
                store,
                world.clock,
                builders.CLASSIFICATION,
                thresholds=builders.THRESHOLDS,
                zone=world.zone,
                locator=FakeTextLocator([PAYSLIP_TEXT]),
            ),
        }
    )
    owner = await world.user()
    data = (SAMPLES / "scan.pdf").read_bytes()
    document = await pipeline.receive(Actor(owner.id), incoming(data), filename="scan.pdf")
    await world.drain(pipeline)

    async def date_check() -> FieldCheck:
        log = await world.documents.processing_log(Actor(owner.id), document.id)
        entry = ProcessingHistory(log).latest(Node.JUDGE)
        assert entry is not None
        return checks(entry.result)["document_date"]

    assert (await date_check()).ok
    # The words kept change (as the rule that reads them did): the judge reads them again.
    unsure = scan(BAD_TABLE, AROUND_HEADER)
    kept = reading_to_json([PageWords(1, hocr_words(hocr(unsure)))])
    await store.put(
        reading_key(document.id), json.dumps(kept).encode(), content_type="application/json"
    )
    await pipeline.reprocess_from(Actor(owner.id), document.id, Node.JUDGE)
    await world.drain(pipeline)
    assert (await date_check()).reason == AROUND_THE_DATE
    assert len(ocr.calls) == 1


async def test_a_date_in_a_well_read_header_above_a_badly_read_table_is_applied(
    world: World,
) -> None:
    """The real pay slip: the page as a whole poorly read (9 % of its content words unsure),
    the header around the date not at all."""
    _, document = await scanned(world, BAD_TABLE)
    check = await judged_date(world, document)
    assert check.ok and check.value == "2022-06-24"


@pytest.mark.parametrize(
    ("kept", "located", "on_page"),
    [
        (False, True, 1),  # no words kept: read before, or by the vision language model
        (True, True, 2),  # no words where the quote stands
    ],
)
async def test_without_the_value_s_words_the_page_decides_by_its_content(
    world: World, kept: bool, located: bool, on_page: int
) -> None:
    _, document = await scanned(world, BAD_TABLE, kept=kept, on_page=on_page)
    check = await judged_date(world, document, located=located)
    assert check.reason == "page 1 was poorly read (9% of its content words unsure)"
    assert check.suggestion == "2022-06-24"


async def test_words_that_do_not_show_the_value_leave_the_page_to_decide(world: World) -> None:
    """Tesseract's words where the quote stands do not show the value as written (the text
    layer was read again since, or is another engine's): the page decides."""
    read = tuple(
        ScanLine("Datum «oso: see 24.06.2O22", line.size, line.confidence, line.unsure, line.flat)
        if line.text.startswith("Datum ")
        else line
        for line in BAD_TABLE
    )
    _, document = await scanned(world, BAD_TABLE, read=read)
    check = await judged_date(world, document)
    assert check.reason == "page 1 was poorly read (9% of its content words unsure)"


async def test_a_value_whose_quote_has_no_place_is_found_among_the_words(world: World) -> None:
    """The quote is not one run of the text layer (the model joined two blocks): the date
    itself stands once among Tesseract's words, so its surroundings decide, as with a place."""
    _, document = await scanned(world, BAD_TABLE)
    check = await judged_date(world, document, located=False)
    assert check.ok and check.value == "2022-06-24"


async def test_a_value_found_among_the_words_must_be_read_sure(world: World) -> None:
    _, document = await scanned(world, scan(PAYSLIP, {"24.06.2022": 30}))
    check = await judged_date(world, document, located=False)
    assert check.reason == "the value was read unsure (30%)"


async def test_a_value_standing_twice_without_a_place_leaves_the_page_to_decide(
    world: World,
) -> None:
    """Which of two places the quote meant is not known: the page decides by its content."""
    read = tuple(
        ScanLine(f"{line.text} 24.06.2022", line.size, line.confidence, line.unsure, line.flat)
        if line.text.startswith("Lohnsteuer")
        else line
        for line in BAD_TABLE
    )
    _, document = await scanned(world, BAD_TABLE, read=read)
    check = await judged_date(world, document, located=False)
    assert check.reason is not None and check.reason.startswith("page 1 was poorly read")


class TwoPlaces(FakeTextLocator):
    """Finds every quote a second time at the foot of its page, where the value's words are
    not (the text layer's boxes and Tesseract's differ at a line's edge)."""

    async def locate(self, pdf: Path, texts: Sequence[str]) -> list[tuple[Location, ...]]:
        found = await super().locate(pdf, texts)
        return [
            (*places, Location(places[0].page, (Box(0.0, 0.95, 0.5, 0.02),))) if places else ()
            for places in found
        ]


async def test_another_place_on_the_page_does_not_undo_the_surroundings(world: World) -> None:
    _, document = await scanned(world, BAD_TABLE)
    result = await judge(
        world,
        document,
        model(proposal(document_date=PAYSLIP_DATE)),
        locator=TwoPlaces([PAYSLIP_TEXT]),
    )
    assert isinstance(result, MetadataResult)
    check = checks(result.result)["document_date"]
    assert len(check.locations) == 2
    assert check.ok and check.value == "2022-06-24"


RECEIPT = (
    ScanLine("Quittung Nr. 4711"),
    ScanLine("Datum 24.06.2022"),
    ScanLine("Betrag 12,50 EUR bar erhalten", unsure={"erhalten": 40}),
    ScanLine("Musterladen Hauptstraße 1 Musterstadt", unsure={"Musterladen": 35}),
    ScanLine("Vielen Dank für Ihren Einkauf"),
)


@pytest.mark.parametrize(
    ("lines", "reason"),
    [
        (RECEIPT, "page 1 was poorly read (11% of its content words unsure)"),  # 2 of 19
        (scan(RECEIPT, {"erhalten": 93, "Musterladen": 93}), None),
    ],
)
async def test_with_too_few_words_around_the_value_the_page_decides(
    world: World, lines: tuple[ScanLine, ...], reason: str | None
) -> None:
    """A receipt of 19 content words: 18 besides the date are too few for its surroundings."""
    _, document = await scanned(world, lines)
    text = "\n".join(line.text for line in lines)
    date_check: JsonObject = {"value": "2022-06-24", "evidence": "Datum 24.06.2022"}
    check = await judged_date(world, document, text=text, date_check=date_check)
    assert check.reason == reason
    assert check.ok is (reason is None)


async def extracted(world: World, document: Document, amount: str, quote: str) -> MetadataResult:
    answer = extraction(a3={"value": {"amount": amount, "currency": "EUR"}, "evidence": quote})
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(answer),
        world.clock,
        builders.CLASSIFICATION,
        zone=world.zone,
        locator=FakeTextLocator([PAYSLIP_TEXT]),
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    return result


async def test_an_amount_read_unsure_on_a_well_read_page_is_only_suggested(world: World) -> None:
    seeded, document = await scanned(world)
    result = await extracted(world, document, "412.33", "Lohnsteuer 412,33")
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.reason == "'Rechnungsbetrag': the value was read unsure (31%)"
    assert check.suggestion == {"amount": "412.33", "currency": "EUR"}
    assert seeded.fields["Rechnungsbetrag"].id not in result.changes.fields


async def test_an_amount_read_sure_in_a_badly_read_table_is_only_suggested(world: World) -> None:
    seeded, document = await scanned(world, BAD_TABLE)
    result = await extracted(world, document, "317.22", "Rentenversicherung 9,30 % 317,22")
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.reason == (
        "'Rechnungsbetrag': the text around the value was poorly read"
        " (9 of 20 content words unsure)"
    )
    assert check.suggestion == {"amount": "317.22", "currency": "EUR"}


async def test_an_amount_read_sure_is_applied_also_when_it_is_misread(world: World) -> None:
    """Tesseract is sure of some misreadings (2.255,81 read as 2.235,81 at 79 %): the reading
    cannot tell them."""
    seeded, document = await scanned(world)
    result = await extracted(world, document, "2235.81", "Netto-Verdienst 2.235,81")
    check = field_check(seeded, result, "Rechnungsbetrag")
    assert check.ok
    assert result.changes.fields[seeded.fields["Rechnungsbetrag"].id] == Money(
        Decimal("2235.81"), "EUR"
    )


@pytest.mark.parametrize(("confidence", "reason"), [(93, None), (45, "read unsure (45%)")])
async def test_a_period_is_matched_as_the_quote_check_reads_it(
    world: World, confidence: int, reason: str | None
) -> None:
    seeded, document = await scanned(world, scan(PAYSLIP, {"Juni": confidence}))
    period = FieldDefinition.create(
        name="Bezugszeitraum",
        data_type=FieldType.PERIOD,
        document_type_ids=[seeded.types["Rechnung"].id],
        now=NOW,
    )
    async with world.uow() as uow:
        await uow.fields.add(period)
        await uow.commit()
    # Keys by name: a1 Bezahlt, a2 Bezugszeitraum, a3 Fällig am, a4 and a5 the invoice's.
    answer: JsonObject = {
        "fields": {
            "a1": {"value": None, "evidence": None},
            "a2": {
                "value": {"start": "2022-06-01", "end": "2022-06-30"},
                "evidence": "Abrechnung der Brutto/Netto-Bezüge für Juni 2022",
            },
            "a3": {"value": None, "evidence": None},
            "a4": {"value": None, "evidence": None},
            "a5": {"value": None, "evidence": None},
        }
    }
    step = FieldsNode(
        world.uow,
        world.object_store,
        model(answer),
        world.clock,
        builders.CLASSIFICATION,
        zone=world.zone,
        locator=FakeTextLocator([PAYSLIP_TEXT]),
    )
    result = await step.run(document)
    assert isinstance(result, MetadataResult)
    check = checks(result.result)[field_key(period.id)]
    if reason is None:
        assert check.ok and check.value == {"start": "2022-06-01", "end": "2022-06-30"}
    else:
        assert check.reason == f"'Bezugszeitraum': the value was {reason}"


async def test_values_are_read_as_written_in_german(world: World) -> None:
    seeded, result = await extract(
        world,
        extraction(
            a2={"value": "15.04.2026", "evidence": "Zahlbar bis 15.04.2026."},
            a3={"value": "84,20 €", "evidence": "Gesamtbetrag | 84,20 €"},
        ),
    )
    fields = seeded.fields
    assert result.changes.fields[fields["Rechnungsbetrag"].id] == Money(Decimal("84.20"), "EUR")
    assert result.changes.fields[fields["Fällig am"].id] == date(2026, 4, 15)


async def test_no_fields_no_question(world: World) -> None:
    await seed(world)
    document = await document_with(world)  # no type: only the global field applies
    async with world.uow() as uow:
        for field in await uow.fields.list_all():
            if field.is_global:
                await uow.fields.remove(field.id)
        await uow.commit()
    fake = model(extraction())
    for step in (fields_step(world, fake), fields_step(world, None)):
        outcome = await step.run(document)
        assert isinstance(outcome, MetadataResult)
        assert outcome.result.outcome is Outcome.OK
        assert outcome.changes == DocumentChanges()
    assert fake.requests == []


async def test_fields_without_a_model(world: World) -> None:
    """Nothing reads them: the required fields of the invoice are open, the optional global one
    stays empty; with only optional fields the node is OK."""
    seeded = await seed(world)
    document = await document_with(world, type=seeded.types["Rechnung"])
    outcome = await fields_step(world, None).run(document)
    assert isinstance(outcome, MetadataResult)
    assert outcome.result.outcome is Outcome.UNCERTAIN
    number = field_check(seeded, outcome, "Rechnungsnummer")
    assert number.reason == f"'Rechnungsnummer' was not read: {NO_MODEL}"
    assert field_check(seeded, outcome, "Bezahlt").ok
    assert outcome.changes.fields == {}

    untyped = await document_with(world)  # only the optional global field applies
    outcome = await fields_step(world, None).run(untyped)
    assert isinstance(outcome, MetadataResult)
    assert outcome.result.outcome is Outcome.OK


async def test_extraction_prompt_names_type_and_fields(world: World) -> None:
    seeded = await seed(world)
    fake = model(extraction())
    await fields_step(world, fake).run(await document_with(world, type=seeded.types["Rechnung"]))
    (request,) = fake.requests
    assert 'The document is of type "Rechnung".' in request.task
    assert '- a3: "Rechnungsbetrag" (object with amount' in request.task
    assert request.schema_name == "fields"


async def set_by_hand(world: World, field: FieldDefinition) -> None:
    async with world.uow() as uow:
        stored = await uow.fields.get(field.id)
        stored.assignment = Assignment.MANUAL
        await uow.fields.update(stored)
        await uow.commit()


async def test_a_field_set_by_hand_is_never_asked_for(world: World) -> None:
    """Neither the signal nor the fields node asks the model for it, and the fields
    node leaves its value as it is (whether a required one has one is the rules node's check)."""
    seeded = await seed(world)
    number, paid = seeded.fields["Rechnungsnummer"], seeded.fields["Bezahlt"]
    await set_by_hand(world, number)
    await set_by_hand(world, paid)
    document = await document_with(world, type=seeded.types["Rechnung"])
    fake = model(proposal())
    await signal_step(world, fake).run(document)
    request, _facts = fake.requests
    assert "Rechnungsnummer" not in request.task and "Bezahlt" not in request.task

    given = extraction()["fields"]
    assert isinstance(given, dict)
    answer: JsonObject = {"fields": {"a1": given["a2"], "a2": given["a3"]}}  # Fällig, Betrag
    fake = model(answer)
    outcome = await fields_step(world, fake).run(document)
    assert isinstance(outcome, MetadataResult)
    (request,) = fake.requests
    assert "Rechnungsnummer" not in request.task and "Bezahlt" not in request.task
    assert outcome.result.outcome is Outcome.OK
    check = field_check(seeded, outcome, "Rechnungsnummer")
    assert check.ok and check.reason == "'Rechnungsnummer' is set by hand"
    assert number.id not in outcome.changes.fields and paid.id not in outcome.changes.fields


async def test_a_new_version_leaves_a_field_set_by_hand_as_it_is(world: World) -> None:
    """It is never read, so it never differs: its value stays, and so does why."""
    seeded = await seed(world)
    number = seeded.fields["Rechnungsnummer"]
    await set_by_hand(world, number)
    document = await document_with(world, type=seeded.types["Rechnung"])
    await signal_step(world, model(proposal())).run(document)
    document.fields = {number.id: "RE-1"}
    document.confirmed_at = NOW
    document.processing.new_version = True
    given = extraction()["fields"]
    assert isinstance(given, dict)
    answer: JsonObject = {"fields": {"a1": given["a1"], "a2": given["a2"], "a3": given["a3"]}}
    outcome = await fields_step(world, model(answer)).run(document)
    assert isinstance(outcome, MetadataResult)
    check = field_check(seeded, outcome, "Rechnungsnummer")
    assert check.ok and check.reason == "'Rechnungsnummer' is set by hand"
    assert number.id not in outcome.changes.fields


def test_a_value_a_person_confirmed_stays_sure_when_read_again() -> None:
    """A new version reads the confirmed value only as a suggestion: it is OK again, and as sure
    as a person's, not OK with the uncertain check's confidence."""
    document = builders.received()
    document.confirmed_at = NOW
    document.processing.new_version = True
    contact = "0199a6c4-0000-7000-8000-000000000001"
    unsure = FieldCheck(
        field="contact",
        outcome=Outcome.UNCERTAIN,
        confidence=0.0,
        reasons=(because(ReasonCode.NEW_VERSION_DIFFERS),),
        suggestion=contact,
    )
    kept = nodes._kept(unsure, document, contact)
    assert (kept.ok, kept.value, kept.confidence) == (True, contact, 1.0)


async def signalled(
    world: World, answer: JsonObject, type: DocumentType | None
) -> tuple[Document, NodeResult]:
    """A document of `type` whose log holds the model's signal with `answer`."""
    document = await document_with(world, type=type)
    result = await signal_step(world, model(answer)).run(document)
    await record(world, document, Node.SIGNAL_LLM, result)
    return document, result


async def test_the_calls_about_a_document_begin_alike(world: World) -> None:
    """The signal and the fields node send the same system prompt and the same document, and
    differ only in their tasks after it."""
    seeded = await seed(world)
    document = await document_with(world, type=seeded.types["Rechnung"])
    proposing = model(proposal(document_type="Vertrag"))
    result = await signal_step(world, proposing).run(document)
    await record(world, document, Node.SIGNAL_LLM, result)
    extracting = model(extraction())
    await fields_step(world, extracting).run(document)

    assert result.outcome is Outcome.OK, result.reasons
    first, facts = proposing.requests
    assert (facts.system, facts.document) == (first.system, first.document)
    assert extracting.requests  # the judge took the type the model did not choose
    for second in extracting.requests:  # also once more after an answer that did not fit
        assert (first.system, first.document) == (second.system, second.document)
        assert first.task != second.task
    assert first.document.startswith("The document follows between <document-")


async def test_the_signal_s_values_are_taken_over_for_its_type(world: World) -> None:
    seeded = await seed(world)
    document, _ = await signalled(world, proposal(), seeded.types["Rechnung"])
    fake = model(extraction())
    outcome = await fields_step(world, fake).run(document)

    assert isinstance(outcome, MetadataResult)
    assert fake.requests == []
    assert outcome.result.outcome is Outcome.OK
    assert outcome.result.model_version == "fake-llm 1"
    assert outcome.result.input == {"taken_over": 4}
    fields = seeded.fields
    assert outcome.changes.fields == {
        fields["Rechnungsbetrag"].id: Money(Decimal("84.20"), "EUR"),
        fields["Rechnungsnummer"].id: "R-2026-0815",
        fields["Fällig am"].id: date(2026, 4, 15),
    }
    assert field_check(seeded, outcome, "Bezahlt").ok  # optional, and not given


async def test_after_a_type_correction_the_fields_are_asked_for(world: World) -> None:
    """The model chose another type than the judge (or a person) decided on: it gave the
    global fields only, the others are asked for."""
    seeded = await seed(world)
    answer = proposal(
        document_type="Vertrag",
        fields=[{"key": "a1", "value": "ja", "evidence": "Zahlbar bis 15.04.2026."}],
    )
    document, _ = await signalled(world, answer, seeded.types["Rechnung"])
    fake = model(
        {
            "fields": {
                "a1": {"value": "2026-04-15", "evidence": "Zahlbar bis 15.04.2026."},
                "a2": {
                    "value": {"amount": "84.20", "currency": "EUR"},
                    "evidence": "Gesamtbetrag | 84,20 €",
                },
                "a3": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
            }
        }
    )
    outcome = await fields_step(world, fake).run(document)

    assert isinstance(outcome, MetadataResult)
    (request,) = fake.requests
    assert '- a1: "Fällig am"' in request.task
    assert "Bezahlt" not in request.task
    assert outcome.result.input["taken_over"] == 1
    assert outcome.result.outcome is Outcome.OK
    assert outcome.changes.fields[seeded.fields["Bezahlt"].id] is True
    assert outcome.changes.fields[seeded.fields["Rechnungsbetrag"].id] == Money(
        Decimal("84.20"), "EUR"
    )
    (kept,) = await exchanges(world, document, Node.FIELDS)
    assert kept.calls[0].system == SYSTEM


async def test_the_values_given_for_a_type_proposed_as_new_are_taken_over(world: World) -> None:
    """The model proposed a new type that the document has now (made or renamed since): the
    values it gave are taken over, the type's other fields asked for."""
    seeded = await seed(world)
    answer = proposal(document_type=None, new_document_type="rechnung", fields=FIELDS[:2])
    document, _ = await signalled(world, answer, seeded.types["Rechnung"])
    number: JsonObject = {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"}
    fake = model({"fields": {"a1": number}})
    outcome = await fields_step(world, fake).run(document)

    assert isinstance(outcome, MetadataResult)
    (request,) = fake.requests
    assert '- a1: "Rechnungsnummer"' in request.task
    assert "Rechnungsbetrag" not in request.task
    assert outcome.result.input["taken_over"] == 3
    assert outcome.result.outcome is Outcome.OK
    assert outcome.changes.fields[seeded.fields["Rechnungsbetrag"].id] == Money(
        Decimal("84.20"), "EUR"
    )


@pytest.mark.parametrize("webhook", [False, True], ids=["model", "webhook"])
async def test_judging_again_asks_for_no_field(world: World, webhook: bool) -> None:
    """A run of judging again (`services._rejudge`) asks neither the model nor a webhook for
    the fields the model's answer did not give: an optional one stays empty, a required one is
    open."""
    seeded = await seed(world)
    paid = {"key": "a1", "value": "ja", "evidence": "Zahlbar bis 15.04.2026."}
    document, _ = await signalled(world, proposal(document_type="Vertrag", fields=[paid]), None)
    invoice = seeded.types["Rechnung"]
    document.document_type_id = invoice.id
    again = RejudgeJob(DOCUMENT_TYPE, invoice.id, (invoice.name,))
    await record(world, document, Node.JUDGE, rejudge_entry(again))
    if webhook:
        admin = await world.user(role=Role.ADMIN)
        await world.webhooks.create(
            Actor(admin.id),
            name="Agent",
            url="http://agent.lan:8080/lekto",
            event_types=[],
            model_call=ModelCallRole(ModelCallKind.EXTRACT, timedelta(minutes=10)),
        )
    fake = model(extraction())
    step = FieldsNode(
        world.uow,
        world.object_store,
        fake,
        world.clock,
        policy_with(),
        zone=world.zone,
        desk=world.desk(),
    )
    outcome = await step.run(document)

    assert isinstance(outcome, MetadataResult)
    assert fake.requests == []
    async with world.uow() as uow:
        assert await uow.tasks.list_for_run(document.id, Node.FIELDS, 1) == []
    assert outcome.result.outcome is Outcome.UNCERTAIN
    assert field_check(seeded, outcome, "Rechnungsnummer").reason == (
        "'Rechnungsnummer' was not found"
    )
    assert outcome.changes.fields == {seeded.fields["Bezahlt"].id: True}


async def test_an_optional_field_the_model_misreads_is_uncertain(world: World) -> None:
    seeded = await seed(world)
    junk = {"key": "a1", "value": "vielleicht", "evidence": None}
    document, _ = await signalled(world, proposal(fields=[*FIELDS, junk]), seeded.types["Rechnung"])
    outcome = await fields_step(world, model(extraction())).run(document)
    assert isinstance(outcome, MetadataResult)
    paid = field_check(seeded, outcome, "Bezahlt")
    assert paid.outcome is Outcome.UNCERTAIN
    assert paid.reason == "'vielleicht' is not a valid value of 'Bezahlt' (boolean)"
    assert outcome.result.outcome is Outcome.UNCERTAIN


# --- the title --------------------------------------------------------------------------------


async def titled(world: World, document: Document) -> FieldCheck | None:
    outcome = await fields_step(world, model(extraction())).run(document)
    assert isinstance(outcome, MetadataResult)
    title = checks(outcome.result).get(TITLE)
    assert outcome.changes.title == (UNSET if title is None else title.value)
    return title


async def test_the_title_comes_from_the_model(world: World) -> None:
    """A type's title pattern is a rule now (`test_title_patterns`), not the fields node's."""
    seeded = await seed(world)
    document, _ = await signalled(world, proposal(), seeded.types["Rechnung"])
    assert document.title == "scan"  # the file name
    title = await titled(world, document)
    assert title is not None
    assert (title.value, title.outcome, title.reason) == (
        "Stromrechnung März 2026",
        Outcome.OK,
        None,
    )


async def test_a_title_of_its_own_stays_but_the_machine_s_is_replaced(world: World) -> None:
    seeded = await seed(world)
    document, _ = await signalled(world, proposal(), seeded.types["Rechnung"])
    document.title = "Meine Stromrechnung"
    assert await titled(world, document) is None

    # The title the fields node set before is the machine's: a later run replaces it.
    document.title = "scan"
    first = await fields_step(world, model(extraction())).run(document)
    assert isinstance(first, MetadataResult)
    await record(world, document, Node.FIELDS, first.result)
    document.title = "Stromrechnung März 2026"
    title = await titled(world, document)
    assert title is not None
    assert title.value == "Stromrechnung März 2026"


async def test_a_new_version_keeps_the_machine_s_title_a_person_confirmed(world: World) -> None:
    """In a new version's run the title stays as any confirmed value; the one read now is
    suggested (`.knowledge/decisions/2026-11-10-versions.md`, decision 5)."""
    seeded = await seed(world)
    document, _ = await signalled(world, proposal(), seeded.types["Rechnung"])
    earlier = FieldCheck(
        field=TITLE, outcome=Outcome.OK, confidence=1, proposed="Entgelt", value="Entgelt"
    )
    await record(
        world,
        document,
        Node.FIELDS,
        NodeResult(outcome=Outcome.OK, output={CHECKS: checks_to_json([earlier])}),
    )
    document.title, document.confirmed_at = "Entgelt", NOW
    document.processing.new_version = True
    outcome = await fields_step(world, model(extraction())).run(document)
    assert isinstance(outcome, MetadataResult)
    title = checks(outcome.result)[TITLE]
    assert (title.ok, title.value, title.suggestion) == (False, None, "Stromrechnung März 2026")
    assert outcome.changes.title is UNSET
    assert outcome.result.outcome is Outcome.UNCERTAIN
    assert [reason.code for reason in outcome.result.reasons] == [ReasonCode.NEW_VERSION_DIFFERS]


# --- through the pipeline ---------------------------------------------------------------------


def pipeline_of(world: World, fake: FakeLanguageModel) -> PipelineService:
    """The pipeline with the signals, the judge, the fields node and the rules."""
    executors: dict[Node, NodeExecutor] = {
        Node.SIGNAL_LLM: LlmSignal(
            world.uow, world.object_store, fake, world.clock, policy_with(), zone=world.zone
        ),
        Node.SIGNAL_FACTS: FactsSignal(world.uow, world.object_store),
        Node.SIGNAL_CLASSIFIER: ClassifierSignal(world.object_store, None, world.uow),
        Node.SIGNAL_NEIGHBOURS: NeighboursSignal(
            world.uow, world.object_store, None, None, builders.NEIGHBOURS
        ),
        Node.JUDGE: JudgeNode(
            world.uow,
            world.object_store,
            world.clock,
            builders.CLASSIFICATION,
            thresholds=builders.THRESHOLDS,
            zone=world.zone,
        ),
        Node.FIELDS: fields_step(world, fake),
    }
    return world.pipeline(executors | {Node.APPLY_RULES: rules_step(world)})


async def run(world: World, fake: FakeLanguageModel, text: str = INVOICE) -> tuple[Any, Document]:
    owner = await world.user()
    pipeline = pipeline_of(world, fake)
    document = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.object_store.put(
        text_key(document.id), text.encode(), content_type="text/markdown; charset=utf-8"
    )
    await world.drain(pipeline)
    return owner, await world.documents.get(Actor(owner.id), document.id)


async def test_a_verified_document_is_filed_green(world: World) -> None:
    seeded = await seed(world)
    fake = FakeLanguageModel(responder(proposal(), extraction()))
    owner, document = await run(world, fake)
    assert document.lane is Lane.GREEN
    assert document.contact_id == seeded.contacts["Stadtwerke Musterstadt GmbH"].id
    assert document.document_type_id == seeded.types["Rechnung"].id
    assert document.tag_ids == {seeded.tags["Strom"].id}
    assert document.document_date == date(2026, 3, 31)
    assert document.fields[seeded.fields["Rechnungsbetrag"].id] == Money(Decimal("84.20"), "EUR")
    assert document.title == "Stromrechnung März 2026"
    assert DocumentFiled.type in world.event_types()
    # One request for the whole document, one for its facts on the same beginning.
    assert [request.schema_name for request in fake.requests] == ["proposal", FACTS_SCHEMA]
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    proposed = next(entry for entry in log if entry.node is Node.SIGNAL_LLM)
    assert proposed.result.output["answer"] == proposal()
    judged = next(entry for entry in log if entry.node is Node.JUDGE)
    assert len(checks(judged.result)) == 5
    assert judged.result.input["signals"] == {
        "signal_classifier": "abstained",
        "signal_facts": "facts",
        "signal_llm": "fake-llm 1",
        "signal_neighbours": "abstained",
    }


async def test_judging_again_takes_the_fields_over_and_calls_no_model(world: World) -> None:
    """The model proposed a new type; once a type is renamed to it, the document is judged
    again (`services._rejudge`): the values the model gave for it are taken over, the one it
    did not give stays open, and no model is asked."""
    seeded = await seed(world)
    admin = await world.user(role=Role.ADMIN)
    answer = proposal(document_type=None, new_document_type="Beleg", fields=FIELDS[:2])
    fake = FakeLanguageModel(responder(answer, extraction()))
    owner, document = await run(world, fake)
    assert document.lane is Lane.YELLOW and document.document_type_id is None
    asked = len(fake.requests)
    invoice = seeded.types["Rechnung"]
    await world.master_data.change_document_type(Actor(admin.id), invoice.id, name="Beleg")
    await world.drain(pipeline_of(world, fake))

    assert fake.requests[asked:] == []
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.processing.run == 2 and document.lane is Lane.YELLOW
    assert document.document_type_id == invoice.id
    fields = seeded.fields
    assert document.fields == {
        fields["Fällig am"].id: date(2026, 4, 15),
        fields["Rechnungsbetrag"].id: Money(Decimal("84.20"), "EUR"),
    }


async def test_an_uncertain_document_waits_in_the_inbox(world: World) -> None:
    seeded = await seed(world)
    answer = proposal(sender={"value": "AOK Bayern", "evidence": None})
    _, document = await run(world, FakeLanguageModel(responder(answer, extraction())))
    assert document.lane is Lane.YELLOW
    assert document.processing.status is ProcessingStatus.REVIEW
    assert document.contact_id is None  # only proposed
    assert document.document_type_id == seeded.types["Rechnung"].id  # verified, so applied
    assert DocumentFiled.type not in world.event_types()


async def test_confirming_renders_the_title_pattern_with_the_decided_values(
    world: World,
) -> None:
    """The invoice number is missing: the model's title stands until the owner enters it; the
    pattern's rule runs again with the decided values."""
    seeded = await seed(world)
    admin = await world.user(role=Role.ADMIN)
    pattern = "{{ document_type }} {{ field.rechnungsnummer }}"
    await world.master_data.change_document_type(
        Actor(admin.id), seeded.types["Rechnung"].id, title_pattern=pattern
    )
    answer = proposal(fields=FIELDS[:2])
    owner, document = await run(world, FakeLanguageModel(responder(answer, extraction())))
    assert document.lane is Lane.YELLOW
    assert document.title == "Stromrechnung März 2026"

    number = seeded.fields["Rechnungsnummer"].id
    pipeline = world.pipeline({Node.APPLY_RULES: rules_step(world), Node.FILE: PlaceholderNode()})
    await pipeline.confirm(
        Actor(owner.id), document.id, DocumentChanges(fields={number: "R-2026-0815"})
    )
    await world.drain(pipeline)
    document = await world.documents.get(Actor(owner.id), document.id)
    assert document.title == "Rechnung R-2026-0815"


async def typed_otherwise(world: World) -> tuple[Seeded, Any, Document]:
    """A yellow document the model took for a contract, though it is an invoice."""
    seeded = await seed(world)
    answer = proposal(
        sender={"value": "AOK Bayern", "evidence": None}, document_type="Vertrag", fields=[]
    )
    owner, document = await run(world, FakeLanguageModel(responder(answer, INVOICE_READ)))
    assert document.lane is Lane.YELLOW
    assert document.document_type_id == seeded.types["Vertrag"].id
    return seeded, owner, document


INVOICE_READ: JsonObject = {
    # The global field was given with the type; keys by name: a1 Fällig am, a2 Rechnungsbetrag,
    # a3 Rechnungsnummer.
    "fields": {
        "a1": {"value": "2026-04-15", "evidence": "Zahlbar bis 15.04.2026."},
        "a2": {
            "value": {"amount": "84.20", "currency": "EUR"},
            "evidence": "Gesamtbetrag | 84,20 €",
        },
        "a3": {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"},
    }
}


@pytest.mark.parametrize("resume_at", [None, Node.FIELDS])
async def test_a_value_given_on_confirming_stays_when_the_fields_are_read_again(
    world: World, resume_at: Node | None
) -> None:
    """The person corrects the type and enters one of its fields: the model reads another
    value for it, and those of the others. A reading that fails is repeated in the next run,
    which leaves the value as well; processing again from the fields replaces it."""
    seeded, owner, document = await typed_otherwise(world)
    actor = Actor(owner.id)
    number, amount = (seeded.fields[name].id for name in ("Rechnungsnummer", "Rechnungsbetrag"))

    async def held(pipeline: PipelineService) -> tuple[ProcessingStatus, object, object]:
        await world.drain(pipeline)
        now = await world.documents.get(actor, document.id)
        return now.processing.status, now.fields.get(number), now.fields.get(amount)

    unfit = pipeline_of(world, FakeLanguageModel(lambda request: "no answer"))
    await unfit.confirm(
        actor,
        document.id,
        DocumentChanges(
            contact_id=None,
            document_type_id=seeded.types["Rechnung"].id,
            fields={number: "R-ENTERED"},
        ),
        resume_at=resume_at,
    )
    assert await held(unfit) == (ProcessingStatus.FAILED, "R-ENTERED", None)

    pipeline = pipeline_of(world, FakeLanguageModel(responder(proposal(), INVOICE_READ)))
    await pipeline.retry(actor, document.id)
    read = Money(Decimal("84.20"), "EUR")
    assert await held(pipeline) == (ProcessingStatus.COMPLETED, "R-ENTERED", read)

    await pipeline.reprocess_from(actor, document.id, Node.FIELDS)
    assert await held(pipeline) == (ProcessingStatus.COMPLETED, "R-2026-0815", read)


@pytest.mark.parametrize(
    ("entered", "evidence"),
    [("R-ENTERED", None), ("R-UNSHOWN", "Rechnung Nr. R-UNSHOWN"), (None, None)],
    ids=["read otherwise", "read the same", "left empty"],
)
async def test_what_a_person_entered_on_confirming_is_not_asked_again(
    world: World, entered: str | None, evidence: str | None
) -> None:
    """A required field Lekto reads a value for that the text does not show: the person entered
    theirs, or none, with the type, so the document is filed without a second confirmation. The
    quote stays with the value it stands for."""
    seeded, owner, document = await typed_otherwise(world)
    async with world.uow() as uow:
        number = replace(
            seeded.fields["Rechnungsnummer"],
            required_types=frozenset({seeded.types["Rechnung"].id}),
        )
        await uow.fields.update(number)
        await uow.commit()
    fields = require_object(INVOICE_READ["fields"], "fields")
    unshown: JsonObject = {"value": "R-UNSHOWN", "evidence": "Rechnung Nr. R-UNSHOWN"}
    answer: JsonObject = {"fields": {**fields, "a3": unshown}}
    pipeline = pipeline_of(world, FakeLanguageModel(responder(proposal(), answer)))
    await pipeline.confirm(
        Actor(owner.id),
        document.id,
        DocumentChanges(
            contact_id=None,
            document_type_id=seeded.types["Rechnung"].id,
            fields={number.id: entered},
        ),
    )
    await world.drain(pipeline)

    now = await world.documents.get(Actor(owner.id), document.id)
    assert (now.lane, now.fields.get(number.id)) == (Lane.GREEN, entered)
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    check = field_checks(log)[field_key(number.id)]
    assert (check.ok, check.value, check.proposed) == (True, entered, "R-UNSHOWN")
    assert check.evidence == evidence


@pytest.mark.parametrize("again", [True, False], ids=["sent again", "not sent"])
@pytest.mark.parametrize(
    "since", ["nothing", "judged again", "read again", "read at last", "new version"]
)
async def test_a_value_a_person_entered_stays_theirs_when_processing_ran_since(
    world: World, since: str, again: bool
) -> None:
    """The number belongs to both types; the model finds none for the contract and leaves it
    open, the person enters it, and processing runs again. When they correct the type, the
    number stays: sent as it stands, it is no value that only comes along, and a client that
    does not send it does not give it up."""
    seeded = await seed(world)
    both = frozenset(kind.id for kind in seeded.types.values())
    number = replace(seeded.fields["Rechnungsnummer"], document_type_ids=both, required_types=both)
    async with world.uow() as uow:
        await uow.fields.update(number)
        await uow.commit()
    contract = proposal(
        sender={"value": "AOK Bayern", "evidence": None}, document_type="Vertrag", fields=[]
    )
    none: JsonObject = {"fields": {"a1": {"value": None, "evidence": None}}}
    owner, document = await run(world, FakeLanguageModel(responder(contract, none)))
    actor, mine = Actor(owner.id), DocumentChanges(fields={number.id: "R-ENTERED"})
    pipeline = pipeline_of(world, FakeLanguageModel(responder(contract, none)))
    if since == "new version":
        await pipeline.confirm(actor, document.id, replace(mine, contact_id=None))
        await world.drain(pipeline)
        other: JsonObject = {"value": "R-2026-0815", "evidence": "Rechnung Nr. R-2026-0815"}
        pipeline = pipeline_of(
            world, FakeLanguageModel(responder(contract, {"fields": {"a1": other}}))
        )
        file = incoming(b"%PDF-1.7\nother\n%%EOF\n")
        await pipeline.new_version(actor, document.id, file, filename="b.pdf")
        await world.object_store.put(
            text_key(document.id), INVOICE.encode(), content_type="text/markdown"
        )
    elif since == "read at last":
        failing = pipeline_of(world, FakeLanguageModel(responder(contract, none)))
        failing.replace_executor(Node.FIELDS, Returns(FAILED))
        await failing.reprocess_from(actor, document.id, Node.FIELDS)
        await world.drain(failing)
        await world.documents.change_metadata(actor, document.id, mine)
        await pipeline.retry(actor, document.id)
    else:
        await world.documents.change_metadata(actor, document.id, mine)
    if since in ("judged again", "read again"):
        node = Node.JUDGE if since == "judged again" else Node.FIELDS
        await pipeline.reprocess_from(actor, document.id, node)
    await world.drain(pipeline)
    now = await world.documents.get(actor, document.id)
    assert (now.lane, now.fields.get(number.id)) == (Lane.YELLOW, "R-ENTERED")
    log = await world.documents.processing_log(actor, document.id)
    assert not field_checks(log)[field_key(number.id)].ok

    pipeline = pipeline_of(world, FakeLanguageModel(responder(proposal(), INVOICE_READ)))
    kind = seeded.types["Rechnung"].id
    invoice = DocumentChanges(
        contact_id=None, document_type_id=kind, fields=mine.fields if again else {}
    )
    await pipeline.confirm(actor, document.id, invoice)
    await world.drain(pipeline)
    now = await world.documents.get(actor, document.id)
    assert (now.lane, now.fields.get(number.id)) == (Lane.GREEN, "R-ENTERED")


@pytest.mark.parametrize("resume_at", [None, Node.FIELDS])
async def test_what_a_person_did_not_decide_is_read_for_the_new_type(
    world: World, resume_at: Node | None
) -> None:
    """The person entered the number and emptied the amount; the due date is the model's. All
    three belong to both types. Corrected to an invoice, the document keeps what they decided,
    also what they emptied, and gets the due date read now; a field of the contract alone goes.
    Told to go on from the fields, Lekto reads all three."""
    seeded = await seed(world)
    both = frozenset(kind.id for kind in seeded.types.values())
    fields = [seeded.fields[it] for it in ("Rechnungsnummer", "Rechnungsbetrag", "Fällig am")]
    async with world.uow() as uow:
        for field in fields:
            shared = replace(field, document_type_ids=both, required_types=both)
            await uow.fields.update(shared)
        contract_only = frozenset({seeded.types["Vertrag"].id})
        paid = seeded.fields["Bezahlt"]
        await uow.fields.update(replace(paid, document_type_ids=contract_only))
        await uow.commit()
    number, amount, due = (field.id for field in fields)
    contract = proposal(
        sender={"value": "AOK Bayern", "evidence": None},
        document_type="Vertrag",
        fields=[
            {"key": "a2", "value": "01.01.2026", "evidence": "vom 01.01.2026"},
            {"key": "a3", "value": "84,20 €", "evidence": "Gesamtbetrag | 84,20 €"},
        ],
    )
    owner, document = await run(world, FakeLanguageModel(responder(contract, {})))
    actor = Actor(owner.id)
    assert (document.lane, set(document.fields)) == (Lane.YELLOW, {amount, due})
    entered = DocumentChanges(fields={number: "R-ENTERED", amount: None, paid.id: True})
    await world.documents.change_metadata(actor, document.id, entered)

    pipeline = pipeline_of(world, FakeLanguageModel(responder(proposal(), INVOICE_READ)))
    invoice = DocumentChanges(contact_id=None, document_type_id=seeded.types["Rechnung"].id)
    await pipeline.confirm(actor, document.id, invoice, resume_at=resume_at)
    await world.drain(pipeline)
    now = await world.documents.get(actor, document.id)
    values = (now.fields.get(number), now.fields.get(amount), now.fields.get(due))
    read = Money(Decimal("84.20"), "EUR")
    assert (now.lane, *values) == (
        (Lane.GREEN, "R-ENTERED", None, date(2026, 4, 15))
        if resume_at is None
        else (Lane.GREEN, "R-2026-0815", read, date(2026, 4, 15))
    )
    log = await world.documents.processing_log(actor, document.id)
    confirmed = [e for e in log if e.node is Node.APPLY_RULES and e.result.model_version == PERSON]
    decided = {field_key(number), field_key(amount)} if resume_at is None else set()
    assert set(output(confirmed[-1].result)["changed"]) == {"contact", "document_type", *decided}


# --- quotes on the page ---------------------------------------------------------------------


async def test_quotes_are_located_in_the_archive(world: World) -> None:
    await seed(world)
    document = await document_with(world)
    await world.object_store.put(archive_key(document.id), FAKE_PDF, content_type="application/pdf")
    locator = FakeTextLocator([INVOICE])
    outcome = await judge(world, document, model(proposal()), locator=locator)
    assert isinstance(outcome, MetadataResult)
    found = checks(outcome.result)
    dated = found["document_date"]
    assert dated.quote_shows_value is True
    (place,) = dated.locations
    assert place.page == 1 and place.boxes
    assert found["contact"].locations == ()  # no quote
    assert found["contact"].quote_shows_value is None
    assert locator.calls == [["Musterstadt, 31.03.2026"]]


async def test_without_an_archive_the_quotes_stay_unlocated(world: World) -> None:
    await seed(world)
    document = await document_with(world)
    locator = FakeTextLocator([INVOICE])
    outcome = await judge(world, document, model(proposal()), locator=locator)
    assert isinstance(outcome, MetadataResult)
    assert outcome.result.outcome is Outcome.OK
    assert checks(outcome.result)["document_date"].locations == ()


@pytest.mark.parametrize(
    ("evidence", "shows"),
    [("Stadtwerke Musterstadt GmbH", True), ("Postfach 12 34, 12345 Musterstadt", False)],
)
async def test_a_quote_may_lead_to_the_contact_without_naming_it(
    world: World, evidence: str, shows: bool
) -> None:
    await seed(world)
    sender = {"value": "Stadtwerke Musterstadt GmbH", "evidence": evidence}
    result = await classify(world, proposal(sender=sender))
    assert checks(result.result)["contact"].quote_shows_value is shows


async def test_field_quotes_show_amounts_and_dates_but_never_yes_or_no(world: World) -> None:
    paid = {"value": True, "evidence": "Zahlbar bis 15.04.2026."}
    number = {"value": "R-2026-0815", "evidence": None}
    seeded, result = await extract(world, extraction(a1=paid, a4=number))
    assert field_check(seeded, result, "Rechnungsbetrag").quote_shows_value is True
    assert field_check(seeded, result, "Fällig am").quote_shows_value is True
    assert field_check(seeded, result, "Bezahlt").quote_shows_value is False
    assert field_check(seeded, result, "Rechnungsnummer").quote_shows_value is None


async def test_the_facts_the_model_read_are_the_document_s_with_their_role(world: World) -> None:
    """The model's second request on the same beginning: what it read, checked, joins what the
    patterns found, in the role it gave; what does not stand in the text is refused."""
    await seed(world)
    read: JsonObject = {
        "facts": [
            {
                "kind": "invoice_number",
                "value": "R-2026-0815",
                "evidence": "Rechnung Nr. R-2026-0815",
                "label": "Rechnung Nr.",
            },
            {
                "kind": "meter_number",
                "value": "1ESY999",
                "evidence": "Zähler 1ESY999",
                "label": None,
            },
        ]
    }

    def respond(request: StructuredRequest) -> JsonObject:
        if request.schema_name == FACTS_SCHEMA:
            return read
        return proposal() if request.schema_name == "proposal" else extraction()

    owner, document = await run(world, FakeLanguageModel(respond))
    async with world.uow() as uow:
        kept = await uow.document_facts.of_document(document.id)
    (invoice,) = [fact for fact in kept if fact.kind is IdentifierKind.INVOICE_NUMBER]
    assert (invoice.value, invoice.origins) == (
        "R20260815",
        frozenset({FactOrigin.PATTERN, FactOrigin.MODEL}),
    )
    assert all(fact.kind is not IdentifierKind.METER_NUMBER for fact in kept)
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    # The facts signal ran first (the model's waits for the pages): the model's kept them.
    facts = next(entry for entry in log if entry.node is Node.SIGNAL_LLM)
    assert facts.result.output["read_facts"] == {
        "taken": 1,
        "refused": [
            {
                "kind": "meter_number",
                "value": "1ESY999",
                "reason": {"code": "fact_not_in_text", "params": {"value": "1ESY999"}},
            }
        ],
    }


async def test_facts_the_model_cannot_read_leave_its_proposal(world: World) -> None:
    await seed(world)
    fake = model(proposal(), facts="not json")
    result = await signal_step(world, fake).run(await document_with(world))
    assert result.outcome is Outcome.OK
    assert "facts" not in output(result)
    assert output(result)["facts_error"].startswith("the answer is not JSON")
    assert output(result)["proposal"]["title"] == "Stromrechnung März 2026"
    assert len(fake.requests) == 3  # the facts once more after the first unfit answer


async def test_a_model_unreachable_for_the_facts_runs_the_node_again(world: World) -> None:
    # As for the proposal: the attempt counts as failed; after the last one the proposal stands
    # without the facts (`.knowledge/closed/facts-task-kind.md`).
    await seed(world)

    def respond(request: StructuredRequest) -> JsonObject:
        if request.schema_name == FACTS_SCHEMA:
            raise LanguageModelError("cannot reach ollama:11434")
        return proposal()

    with pytest.raises(NodeUnavailableError) as unavailable:
        await signal_step(world, FakeLanguageModel(respond)).run(await document_with(world))
    fallback = unavailable.value.fallback
    assert isinstance(fallback, ModelFactsResult) and fallback.read is None
    assert fallback.result.outcome is Outcome.OK
    assert fallback.result.output["facts_error"] == "cannot reach ollama:11434"
    assert output(fallback.result)["proposal"]["title"] == "Stromrechnung März 2026"


REMINDER = INVOICE.replace(
    "## Rechnung Nr. R-2026-0815", "## Mahnung\n\nRechnungsnummer: VB-889911"
)
REFERS: JsonObject = {
    "facts": [
        {
            "kind": "invoice_number",
            "value": "VB-889911",
            "evidence": "Rechnungsnummer: VB-889911",
            "label": "Rechnungsnummer",
        }
    ]
}


async def kept_origins(world: World, document: Document) -> dict[str, frozenset[FactOrigin]]:
    async with world.uow() as uow:
        return {
            fact.value: fact.origins for fact in await uow.document_facts.of_document(document.id)
        }


async def stored_result(world: World, document: Document, result: Any) -> NodeResult:
    async with world.uow() as uow:
        applied: NodeResult = await result.apply(uow, document, NOW)
        await uow.commit()
    return applied


@pytest.mark.parametrize("model_first", [False, True])
async def test_the_model_s_facts_join_the_patterns_whichever_signal_stores_first(
    world: World, model_first: bool
) -> None:
    """The reminder names the invoice as its "Rechnungsnummer": the patterns take it for its
    own, the model for the invoice it refers to; the model decides, in either order."""
    await seed(world)
    document = await document_with(world, REMINDER)
    signal = LlmSignal(
        world.uow,
        world.object_store,
        model(proposal(), facts=REFERS),
        world.clock,
        policy_with(),
        zone=world.zone,
    )
    facts = FactsSignal(world.uow, world.object_store)
    steps: list[tuple[Node, Any]] = [(Node.SIGNAL_LLM, signal), (Node.SIGNAL_FACTS, facts)]
    for node, step in steps if model_first else reversed(steps):
        result = await stored_result(world, document, await step.run(document))
        await record(world, document, node, result)
    pattern_and_model = frozenset({FactOrigin.PATTERN, FactOrigin.MODEL})
    assert (await kept_origins(world, document))["VB889911"] == pattern_and_model
    log = {
        entry.node: entry
        for entry in await world.documents.processing_log(
            Actor((await world.user(role=Role.ADMIN)).id), document.id
        )
    }
    stored_last = Node.SIGNAL_FACTS if model_first else Node.SIGNAL_LLM
    report = log[stored_last].result.output["read_facts"]
    assert isinstance(report, dict) and report["taken"] == 1


@pytest.mark.parametrize("model_first", [False, True])
async def test_the_holder_of_an_iban_stays_whichever_signal_stores_last(
    world: World, model_first: bool
) -> None:
    """The facts signal tells whose an IBAN is (`domain.holders`); the model's signal, which
    reads no pages, keeps it."""
    await seed(world)
    document = await document_with(world, f"{INVOICE}\nUnsere Bankverbindung: IBAN {IBAN}\n")
    signal = LlmSignal(
        world.uow,
        world.object_store,
        model(proposal(), facts=REFERS),
        world.clock,
        policy_with(),
        zone=world.zone,
    )
    facts = FactsSignal(world.uow, world.object_store)
    steps: list[tuple[Node, Any]] = [(Node.SIGNAL_LLM, signal), (Node.SIGNAL_FACTS, facts)]
    for node, step in steps if model_first else reversed(steps):
        await record(
            world, document, node, await stored_result(world, document, await step.run(document))
        )
    async with world.uow() as uow:
        kept = {fact.value: fact for fact in await uow.document_facts.of_document(document.id)}
    assert kept[IBAN.replace(" ", "")].holder == Holder(HolderKind.SENDER, HolderSource.RULE)
    assert kept["R20260815"].holder is None  # an invoice number has none


@pytest.mark.parametrize(
    ("told", "kept"),
    [
        # The model agrees: its holder, with the name it gives.
        (
            {"holder": "sender", "name": "Stadtwerke Musterstadt GmbH"},
            Holder(HolderKind.SENDER, HolderSource.MODEL, "Stadtwerke Musterstadt GmbH"),
        ),
        # The rule says the sender's, the model another's: unclear.
        ({"holder": "third_party", "name": None}, Holder(HolderKind.UNCLEAR, HolderSource.MODEL)),
        # A name the text does not show near the number: the rule holds.
        (
            {"holder": "third_party", "name": "Hausverwaltung Ost"},
            Holder(HolderKind.SENDER, HolderSource.RULE),
        ),
    ],
)
@pytest.mark.parametrize("model_first", [False, True])
async def test_the_holder_the_model_tells_joins_the_rule_s(
    world: World, told: JsonObject, kept: Holder, model_first: bool
) -> None:
    """The facts call asks whose the IBAN is (`facts-4`); what passes its check is merged with
    the rule's holder, whichever signal stores last."""
    await seed(world)
    text = f"# Stadtwerke Musterstadt GmbH\nRechnung\n\nUnsere Bankverbindung: IBAN {IBAN}\n"
    document = await document_with(world, text)
    answer: JsonObject = {
        "facts": [],
        "holders": [
            {
                "kind": "iban",
                "value": IBAN,
                "evidence": f"Unsere Bankverbindung: IBAN {IBAN}",
                **told,
            }
        ],
    }
    signal = LlmSignal(
        world.uow,
        world.object_store,
        model(proposal(), facts=answer),
        world.clock,
        policy_with(),
        zone=world.zone,
    )
    facts = FactsSignal(world.uow, world.object_store)
    steps: list[tuple[Node, Any]] = [(Node.SIGNAL_FACTS, facts), (Node.SIGNAL_LLM, signal)]
    for node, step in reversed(steps) if model_first else steps:
        await record(
            world, document, node, await stored_result(world, document, await step.run(document))
        )
    async with world.uow() as uow:
        stored = {fact.value: fact for fact in await uow.document_facts.of_document(document.id)}
    assert stored[IBAN.replace(" ", "")].holder == kept


def test_the_facts_signal_does_not_wait_for_the_model() -> None:
    """Its facts are there although the model's signal fails (whichever stores last
    joins both)."""
    assert Node.SIGNAL_FACTS.waits_for == {Node.PARSE}
    assert Node.SIGNAL_FACTS not in Node.SIGNAL_LLM.descendants


async def test_the_names_and_patterns_are_matched_outside_the_event_loop(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: dict[str, list[int]] = {"contact": [], "identifiers": []}
    contact, identifiers = judge_contact, identifiers_in

    def judging(*args: Any) -> Any:
        threads["contact"].append(threading.get_ident())
        return contact(*args)

    def reading(text: str) -> Any:
        threads["identifiers"].append(threading.get_ident())
        return identifiers(text)

    monkeypatch.setattr(nodes, "judge_contact", judging)
    monkeypatch.setattr(nodes, "identifiers_in", reading)
    await seed(world)
    document = await document_with(world)
    await signal_step(world, model(proposal())).run(document)
    await judge(world, document, model(proposal()))
    assert threads["contact"] and threads["identifiers"]
    assert threading.get_ident() not in threads["contact"] + threads["identifiers"]


async def test_a_text_with_a_byte_that_is_no_utf_8_is_read_with_a_replacement(
    world: World,
) -> None:
    await seed(world)
    document = await document_with(world)
    await world.object_store.put(
        text_key(document.id),
        INVOICE.encode() + b"\nKundennummer 4711 \xff\n",
        content_type="text/markdown; charset=utf-8",
    )
    assert "�" in await load_text(world.object_store, document.id)
    result = await signal_step(world, model(proposal())).run(document)
    assert result.outcome is Outcome.OK, result.reason


# --- identifiers the patterns miss -------------------------------------------------------------

COLUMNS = "\nK" + " " * 32 + "K-77881\n"
"""A customer number whose label the layout tore apart: no pattern finds it, the model does."""
READ_NUMBER: JsonObject = {
    "facts": [
        {
            "kind": "customer_number",
            "value": "K-77881",
            "evidence": "K-77881",
            "label": None,
        }
    ]
}


@pytest.mark.parametrize("model_first", [False, True])
async def test_an_identifier_only_the_model_read_backs_the_contact(
    world: World, model_first: bool
) -> None:
    """Checked and kept, the number the model read counts for its contact as one the patterns
    find, whichever signal stores first: the judge reads the kept facts after both."""
    seeded = await seed(world)
    utility = seeded.contacts["Stadtwerke Musterstadt GmbH"]
    utility.set_identifiers([Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "K-77881")])
    async with world.uow() as uow:
        await uow.contacts.update(utility)
        await uow.commit()
    text = INVOICE.replace("Stadtwerke Musterstadt GmbH", "SWM") + COLUMNS
    document = await document_with(world, text)
    answer = proposal(sender={"value": "SWM", "evidence": None})
    signal = LlmSignal(
        world.uow,
        world.object_store,
        model(answer, facts=READ_NUMBER),
        world.clock,
        policy_with(),
        zone=world.zone,
    )
    facts = FactsSignal(world.uow, world.object_store)
    steps: list[tuple[Node, Any]] = [(Node.SIGNAL_LLM, signal), (Node.SIGNAL_FACTS, facts)]
    for node, step in steps if model_first else reversed(steps):
        result = await stored_result(world, document, await step.run(document))
        await record(world, document, node, result)
        if node is Node.SIGNAL_FACTS:
            assert result.output["identifiers"] == []  # no pattern found it
    judged = await JudgeNode(
        world.uow,
        world.object_store,
        world.clock,
        policy_with(),
        thresholds=builders.THRESHOLDS,
        zone=world.zone,
    ).run(document)
    assert isinstance(judged, MetadataResult)
    contact = checks(judged.result)["contact"]
    assert contact.outcome is Outcome.UNCERTAIN  # an identifier alone is never green
    assert contact.suggestion == str(utility.id)
    (candidate, new) = contact.candidates
    assert candidate.sources[0].identifiers == ("customer_number",)
    assert (new.value, new.label) == (None, "SWM")


def test_only_identifiers_the_signal_does_not_find_join_its_view() -> None:
    """Not one the patterns found (the signal's result has it), not one a person rejected, not
    one of another party, not one that stands only in a booking (a payee's on a statement);
    one with a topic backs the topic too."""
    topic = TagId(new_id())
    utility = Contact.create(name="Muster Werke", now=NOW)
    numbers = {
        "read": Identifier(IdentifierKind.CUSTOMER_NUMBER, "12345", topic_id=topic),
        "pattern": Identifier(IdentifierKind.CUSTOMER_NUMBER, "23456"),
        "rejected": Identifier(IdentifierKind.CUSTOMER_NUMBER, "34567"),
        "foreign": Identifier(IdentifierKind.CUSTOMER_NUMBER, "45678"),
        "added": Identifier(IdentifierKind.PERSONNEL_NUMBER, "56789"),
        "booked": Identifier(IdentifierKind.CONTRACT_NUMBER, "67890"),
    }
    utility.set_topics([topic])
    utility.set_identifiers(list(numbers.values()))

    def kept(name: str, **changes: Any) -> DocumentFact:
        identifier = numbers[name]
        fact = DocumentFact(
            kind=identifier.kind,
            value=identifier.value,
            origins=frozenset({FactOrigin.MODEL}),
        )
        return replace(fact, **changes)

    facts = [
        kept("read"),
        kept("pattern", origins=frozenset({FactOrigin.PATTERN, FactOrigin.MODEL})),
        kept("rejected", state=FactState.REJECTED),
        kept("foreign", holder=Holder(HolderKind.THIRD_PARTY, HolderSource.MODEL)),
        kept("added", origins=frozenset({FactOrigin.PERSON}), state=FactState.ADDED),
        kept("booked"),
    ]
    text = "Ihre Nummer 12345\nPersonal 56789\nLastschrift 01.02.2026 VS 67890 -24,99 EUR\n"
    view = FactsView(identifiers={utility.id: ("customer_number",)})
    joined = with_read_identifiers(view, facts, [utility], text)
    assert joined is not None
    assert joined.identifiers == {
        utility.id: ("customer_number", "customer_number", "personnel_number")
    }
    assert joined.topics == {utility.id: {topic: ("customer_number",)}}
    assert with_read_identifiers(None, facts, [utility], text) is None  # the signal had no text


# --- a passed value that is only suggested ----------------------------------------------------

_DAY = date(2026, 3, 1)
_PASSED = FieldCheck(field="due", outcome=Outcome.OK, confidence=1, value="2026-03-01")


def _of_type(data_type: FieldType) -> FieldDefinition:
    return FieldDefinition.create(name="Due", data_type=data_type, now=NOW)


async def demoted_date_of_the_document(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    return nodes._check_field(
        _of_type(FieldType.DATE),
        Proposal(value="2026-03-01", evidence="Due 01.03.2026"),
        DocumentText("Due 01.03.2026"),
        _DAY,
        _DAY,
        required=True,
    )


async def demoted_period_of_the_document_day(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    return nodes._check_period(
        _of_type(FieldType.PERIOD),
        Proposal(value={"start": "2026-03-01", "end": "2026-03-01"}, evidence="Due 01.03.2026"),
        DocumentText("Due 01.03.2026"),
        _DAY,
        _DAY,
    )


async def demoted_poorly_read(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    reading = nodes._Reading((PageReading(page=1, words=10, unsure=10),))
    return nodes._readable(_PASSED, reading, 0.2, None)


async def demoted_apart_from_its_label(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    monkeypatch.setattr(nodes, "check_label", lambda text, *_: LabelCheck(text, LabelOutcome.APART))
    definition = _of_type(FieldType.DATE)
    (check,) = await nodes._labelled(
        MemoryObjectStore(),
        builders.received(),
        [_PASSED],
        [definition],
        {definition.id: Proposal(value="01.03.2026", evidence=None, label="Due")},
    )
    return check


def _confirmed_before_the_new_version() -> Document:
    document = builders.received()
    document.confirmed_at = NOW
    document.processing.new_version = True
    return document


async def demoted_differs_in_a_new_version(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    return nodes._kept(_PASSED, _confirmed_before_the_new_version(), "2026-02-01")


async def demoted_tag_added_in_a_new_version(monkeypatch: pytest.MonkeyPatch) -> FieldCheck:
    check = replace(_PASSED, value=[str(new_id())])
    return nodes._kept_tags(check, _confirmed_before_the_new_version())


@pytest.mark.parametrize(
    "demoted",
    [
        demoted_date_of_the_document,
        demoted_period_of_the_document_day,
        demoted_poorly_read,
        demoted_apart_from_its_label,
        demoted_differs_in_a_new_version,
        demoted_tag_added_in_a_new_version,
    ],
)
async def test_a_passed_value_that_is_only_suggested_has_no_confidence(
    demoted: Callable[[pytest.MonkeyPatch], Awaitable[FieldCheck]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check = await demoted(monkeypatch)
    assert (check.outcome, check.confidence, check.value) == (Outcome.UNCERTAIN, 0, None)
    assert check.suggestion is not None
