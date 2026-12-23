"""The inbox: open fields, the review, and confirming.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from lekto.core.domain.classification import FieldCheck, checks_to_json, field_key
from lekto.core.domain.documents import UNSET, Document, DocumentChanges, Unset
from lekto.core.domain.errors import (
    InvalidTransitionError,
    NotFoundError,
    OpenFieldsError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.events import DocumentConfirmed, DocumentFiled, DocumentMoved
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.ids import ContactId, DocumentId, SpaceId, UserId
from lekto.core.domain.inbox import Confirmation
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.master_data import Assignment, Contact, DocumentType
from lekto.core.domain.pipeline import PERSON, Lane, Node, NodeResult, Outcome, ProcessingStatus
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.services.inbox import OpenNode, decide, field_checks
from lekto.core.services.objects import text_key
from lekto.core.services.pipeline import MetadataResult, PipelineService
from lekto.core.services.relating import RELATE_JOB
from tests.builders import FAILED, NOW, Returns, document, incoming
from tests.unit.services.support import World

UNSURE = "not shown in the text"
OK = NodeResult(outcome=Outcome.OK)
DOCUMENT = document(UserId(UUID(int=1)), SpaceId(UUID(int=2)))


@dataclass
class Scene:
    owner: User
    contact: Contact
    amount: FieldDefinition
    pipeline: PipelineService
    document: Document


def classified(contact: Contact) -> NodeResult:
    checks = [
        FieldCheck(
            field="contact",
            outcome=Outcome.UNCERTAIN,
            confidence=0.8,
            reasons=(written("similar"),),
            proposed="Stadtwerk",
            suggestion=str(contact.id),
        ),
        FieldCheck(field="tags", outcome=Outcome.OK, confidence=1, value=[]),
        FieldCheck(
            field="document_date",
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(written(UNSURE),),
        ),
    ]
    return NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written("contact, document_date"),),
        model_version="fake-llm 1",
        input={"truncated": True},
        output={"fields": checks_to_json(checks)},
    )


def extracted(amount: FieldDefinition) -> NodeResult:
    check = FieldCheck(
        field=field_key(amount.id),
        outcome=Outcome.UNCERTAIN,
        confidence=0,
        reasons=(written(UNSURE),),
        proposed={"amount": "84.20", "currency": "EUR"},
        suggestion={"amount": "84.20", "currency": "EUR"},
    )
    return NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written("Betrag"),),
        model_version="fake-llm 1",
        output={"fields": checks_to_json([check])},
    )


async def scene(world: World) -> Scene:
    owner = await world.user()
    contact = Contact.create(name="Stadtwerke", now=NOW)
    amount = FieldDefinition.create(name="Betrag", data_type=FieldType.AMOUNT, now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.fields.add(amount)
        await uow.commit()
    pipeline = world.pipeline(
        {
            Node.JUDGE: Returns(classified(contact)),
            Node.FIELDS: Returns(extracted(amount)),
        }
    )
    document = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.drain(pipeline)
    stored = await world.documents.get(Actor(owner.id), document.id)
    return Scene(owner, contact, amount, pipeline, stored)


async def test_confirming_into_another_users_personal_space_hands_it_over(
    world: World,
) -> None:
    """The caller cannot read it any more (None, no error); once green it is new for the
    receiver."""
    s = await scene(world)
    receiver = await world.user()
    home = await world.personal_space(receiver)
    view = await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
        space=home.id,
    )
    assert view is None
    confirmed = [event for event in world.events() if isinstance(event, DocumentConfirmed)]
    moved = [event for event in world.events() if isinstance(event, DocumentMoved)]
    assert [event.document_id for event in confirmed] == [s.document.id]
    assert [(event.space_id, event.by_person, event.handed_over) for event in moved] == [
        (home.id, True, True)
    ]
    await world.drain(s.pipeline)
    document = await world.documents.get(Actor(receiver.id), s.document.id)
    assert (document.space_id, document.lane) == (home.id, Lane.GREEN)
    assert [item.document.id for item in await world.inbox.items(Actor(receiver.id))] == [
        s.document.id
    ]
    with pytest.raises(NotFoundError):
        await world.documents.get(Actor(s.owner.id), s.document.id)


async def test_confirming_into_a_space_the_caller_only_reads(world: World) -> None:
    """Handing over into a personal space the caller reads: out of their reach until it is
    green; new for its editor, who could not read it before."""
    s = await scene(world)
    other = await world.user()
    home = await world.personal_space(other)
    await world.spaces.set_member(Actor(other.id), home.id, s.owner.id, SpaceRole.READ)
    view = await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
        space=home.id,
    )
    assert view is None
    await world.drain(s.pipeline)
    document = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert (document.space_id, document.lane) == (home.id, Lane.GREEN)
    assert [item.document.id for item in await world.inbox.items(Actor(other.id))] == [
        s.document.id
    ]
    assert await world.inbox.items(Actor(s.owner.id)) == []


async def test_confirming_into_a_space_of_the_same_editors_makes_nothing_new(
    world: World,
) -> None:
    s = await scene(world)
    archive = await world.spaces.create(Actor(s.owner.id), "Archive")
    view = await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
        space=archive.id,
    )
    assert view is not None and view.access is SpaceRole.EDIT
    await world.drain(s.pipeline)
    document = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert (document.space_id, document.new_at) == (archive.id, None)


async def test_a_person_confirms_the_metadata(world: World) -> None:
    """In the inbox, or by changing contact, type, tags, date or fields; a new title alone, or
    the pipeline deriving the metadata, confirms nothing."""
    s = await scene(world)
    assert s.document.confirmed_at is None
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    await world.drain(s.pipeline)
    confirmed = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert confirmed.confirmed_at == world.clock.now()
    world.clock.advance(timedelta(hours=1))
    await world.documents.change_metadata(
        Actor(s.owner.id), s.document.id, DocumentChanges(title="X")
    )
    titled = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert titled.confirmed_at == confirmed.confirmed_at
    await world.documents.change_metadata(
        Actor(s.owner.id), s.document.id, DocumentChanges(document_date=date(2026, 4, 1))
    )
    assert (await world.documents.get(Actor(s.owner.id), s.document.id)).confirmed_at == (
        world.clock.now()
    )


async def test_tags_set_by_hand_alone_confirm_nothing(world: World) -> None:
    """Adding or removing a status tag ("to pay") says nothing about contact and type; with an
    automatic tag or any other confirming value the change confirms."""
    s = await scene(world)
    admin = await world.user(role=Role.ADMIN)
    paid = await world.master_data.create_tag(Actor(admin.id), "Paid", assignment=Assignment.MANUAL)
    due = await world.master_data.create_tag(Actor(admin.id), "Due", assignment=Assignment.MANUAL)
    bill = await world.master_data.create_tag(Actor(admin.id), "Bill")
    change = world.documents.change_metadata
    await change(Actor(s.owner.id), s.document.id, DocumentChanges(tag_ids=frozenset({paid.id})))
    await change(Actor(s.owner.id), s.document.id, DocumentChanges(tag_ids=frozenset({due.id})))
    await change(Actor(s.owner.id), s.document.id, DocumentChanges(tag_ids=frozenset()))
    assert (await world.documents.get(Actor(s.owner.id), s.document.id)).confirmed_at is None
    await change(Actor(s.owner.id), s.document.id, DocumentChanges(tag_ids=frozenset({bill.id})))
    confirmed = world.clock.now()
    assert (await world.documents.get(Actor(s.owner.id), s.document.id)).confirmed_at == confirmed
    world.clock.advance(timedelta(hours=1))
    await change(
        Actor(s.owner.id), s.document.id, DocumentChanges(tag_ids=frozenset({bill.id, paid.id}))
    )
    stored = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert (stored.tag_ids, stored.confirmed_at) == ({bill.id, paid.id}, confirmed)
    await change(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(tag_ids=frozenset({bill.id}), document_date=date(2026, 4, 1)),
    )
    assert (await world.documents.get(Actor(s.owner.id), s.document.id)).confirmed_at == (
        world.clock.now()
    )


async def test_the_model_deriving_contact_type_or_tags_ends_the_confirmation(
    world: World,
) -> None:
    s = await scene(world)
    other = Contact.create(name="Andere", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(other)
        document = await uow.documents.get(s.document.id)
        document.mark_confirmed(NOW)
        same = MetadataResult(OK, DocumentChanges(document_date=date(2026, 3, 1)))
        await same.apply(uow, document, NOW)
        assert document.confirmed_at == NOW
        changed = MetadataResult(OK, DocumentChanges(contact_id=other.id))
        await changed.apply(uow, document, NOW)
        assert document.confirmed_at is None
        imported = MetadataResult(OK, DocumentChanges(contact_id=s.contact.id), confirms=True)
        await imported.apply(uow, document, NOW)
        assert document.confirmed_at == NOW


async def test_an_uncertain_document_is_in_the_inbox(world: World) -> None:
    s = await scene(world)
    assert s.document.processing.status is ProcessingStatus.REVIEW
    (item,) = await world.inbox.items(Actor(s.owner.id))
    assert item.document.id == s.document.id
    assert [(node.node, node.outcome) for node in item.open] == [
        (Node.JUDGE, Outcome.UNCERTAIN),
        (Node.FIELDS, Outcome.UNCERTAIN),
    ]
    assert [check.field for check in item.open[0].fields] == ["contact", "document_date"]
    assert item.open[1].fields[0].field == field_key(s.amount.id)
    assert await world.inbox.items(Actor((await world.user()).id)) == []


async def test_the_review_shows_the_model_runs(world: World) -> None:
    s = await scene(world)
    review = await world.documents.review(Actor(s.owner.id), s.document.id)
    classify, extract = review.nodes
    assert (classify.node, classify.truncated, classify.model_version) == (
        Node.JUDGE,
        True,
        "fake-llm 1",
    )
    assert [check.field for check in classify.fields] == ["contact", "tags", "document_date"]
    assert extract.truncated is None
    assert len(review.open) == 2


async def test_confirming_needs_a_decision_on_every_open_field(world: World) -> None:
    s = await scene(world)
    with pytest.raises(OpenFieldsError) as error:
        await s.pipeline.confirm(Actor(s.owner.id), s.document.id, DocumentChanges())
    assert error.value.fields == (
        "contact",
        "document_date",
        f"{field_key(s.amount.id)} (Betrag)",
    )
    with pytest.raises(OpenFieldsError) as error:
        await s.pipeline.confirm(
            Actor(s.owner.id), s.document.id, DocumentChanges(), accept_suggestions=True
        )
    assert error.value.fields == ("document_date",)
    unchanged = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert unchanged.processing.status is ProcessingStatus.REVIEW


async def test_a_confirmed_document_is_filed(world: World) -> None:
    s = await scene(world)
    view = await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    assert view is not None
    confirmed = view.document
    assert view.access is SpaceRole.EDIT
    assert confirmed.processing.status is ProcessingStatus.PROCESSING
    assert confirmed.processing.due() == (Node.APPLY_RULES,)
    assert confirmed.lane is None
    await world.drain(s.pipeline)

    document = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert document.lane is Lane.GREEN
    assert document.contact_id == s.contact.id
    assert document.document_date == date(2026, 3, 31)
    assert document.fields[s.amount.id] == Money(Decimal("84.20"), "EUR")
    assert DocumentFiled.type in world.event_types()
    assert await world.inbox.items(Actor(s.owner.id)) == []
    # Who confirmed it, for the inbox's done; new it is for no one.
    assert world.database.confirmations == {s.document.id: Confirmation(s.owner.id, NOW)}
    assert document.new_at is None

    log = await world.documents.processing_log(Actor(s.owner.id), s.document.id)
    confirmations = [entry for entry in log if entry.result.model_version == PERSON]
    assert [(entry.node, entry.run) for entry in confirmations] == [
        (Node.JUDGE, 2),
        (Node.FIELDS, 2),
        (Node.APPLY_RULES, 2),
    ]
    assert confirmations[0].result.output == {
        "confirmed_by": str(s.owner.id),
        "outcome_before": "uncertain",
        "accepted": ["contact"],
        "entered": ["document_date"],
        "kept": [],
    }
    # What the owner changed, for the rules that run next.
    assert confirmations[2].result.output["changed"] == sorted(
        ["contact", "document_date", f"field:{s.amount.id}"]
    )
    # The model's proposals stay readable, for the rules.
    assert field_checks(log)["contact"].proposed == "Stadtwerk"


async def contacts(world: World) -> dict[str, list[str]]:
    async with world.uow() as uow:
        return {item.name: item.aliases for item in await uow.contacts.list_all()}


async def test_accepting_the_suggested_contact_learns_the_name_read(world: World) -> None:
    s = await scene(world)
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    assert await contacts(world) == {"Stadtwerke": ["Stadtwerk"]}
    log = await world.documents.processing_log(Actor(s.owner.id), s.document.id)
    rules = next(
        entry
        for entry in log
        if entry.node is Node.APPLY_RULES and entry.result.model_version == PERSON
    )
    assert rules.result.output["learned_alias"] == {
        "contact_id": str(s.contact.id),
        "alias": "Stadtwerk",
    }


async def test_choosing_another_contact_learns_there_by_any_user(world: World) -> None:
    """The owner is no admin; the alias moves from the suggested contact."""
    s = await scene(world)
    chosen = Contact.create(name="Stadtwerk Netz", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(chosen)
        suggested = await uow.contacts.get(s.contact.id)
        suggested.set_aliases(["Stadtwerk"])
        await uow.contacts.update(suggested)
        await uow.commit()
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(contact_id=chosen.id, document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    assert await contacts(world) == {"Stadtwerk Netz": ["Stadtwerk"], "Stadtwerke": []}


async def test_an_unrelated_name_is_not_learned(world: World) -> None:
    """The model read something else (often the recipient): no alias for the chosen one."""
    s = await scene(world)
    chosen = Contact.create(name="Gemeindewerke", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(chosen)
        await uow.commit()
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(contact_id=chosen.id, document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    assert await contacts(world) == {"Gemeindewerke": [], "Stadtwerke": []}


async def test_nothing_is_learned_without_a_chosen_contact(world: World) -> None:
    s = await scene(world)
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(contact_id=None, document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    assert await contacts(world) == {"Stadtwerke": []}
    log = await world.documents.processing_log(Actor(s.owner.id), s.document.id)
    assert all("learned_alias" not in entry.result.output for entry in log)


async def test_values_set_meanwhile_are_kept(world: World) -> None:
    """A value the owner set after the run (PATCH) decides its field; suggestions fill only
    the empty ones."""
    s = await scene(world)
    chosen = Contact.create(name="Gemeindewerke", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(chosen)
        await uow.commit()
    await world.documents.change_metadata(
        Actor(s.owner.id), s.document.id, DocumentChanges(contact_id=chosen.id)
    )
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    await world.drain(s.pipeline)
    document = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert document.contact_id == chosen.id
    assert document.fields[s.amount.id] == Money(Decimal("84.20"), "EUR")
    log = await world.documents.processing_log(Actor(s.owner.id), s.document.id)
    confirmed = next(entry for entry in log if entry.result.model_version == PERSON)
    assert confirmed.result.output["kept"] == ["contact"]
    assert confirmed.result.output["accepted"] == []
    # Set outside the review: nothing is learned.
    assert await contacts(world) == {"Gemeindewerke": [], "Stadtwerke": []}


async def test_after_a_type_correction_fields_are_extracted_again(world: World) -> None:
    s = await scene(world)
    await s.pipeline.confirm(
        Actor(s.owner.id),
        s.document.id,
        DocumentChanges(contact_id=None, document_date=None),
        resume_at=Node.FIELDS,
    )
    await world.drain(s.pipeline)
    document = await world.documents.get(Actor(s.owner.id), s.document.id)
    assert document.processing.status is ProcessingStatus.REVIEW  # extraction is uncertain again
    log = await world.documents.processing_log(Actor(s.owner.id), s.document.id)
    assert [entry.node for entry in log if entry.result.model_version == PERSON] == [
        Node.JUDGE,
        Node.APPLY_RULES,
    ]


@dataclass
class Typed:
    """A yellow document with fields of a contract, of an invoice and of both: those of the type
    it has are open with a suggestion."""

    owner: User
    pipeline: PipelineService
    id: DocumentId
    types: dict[str, DocumentType]
    fields: dict[str, FieldDefinition]

    async def confirm(
        self,
        kind: str | Unset | None,
        fields: Mapping[str, object] | None = None,
        **options: Any,
    ) -> Document:
        """Confirm it with the type named `kind` (UNSET: none named) and `fields` by name."""
        view = await self.pipeline.confirm(
            Actor(self.owner.id),
            self.id,
            DocumentChanges(
                document_date=date(2026, 3, 31),
                document_type_id=self.types[kind].id if isinstance(kind, str) else kind,
                fields={self.fields[name].id: value for name, value in (fields or {}).items()},
            ),
            **options,
        )
        assert view is not None
        return view.document


def unsure(field: str, suggestion: JsonValue = None) -> FieldCheck:
    return FieldCheck(
        field=field,
        outcome=Outcome.UNCERTAIN,
        confidence=0.5,
        reasons=(written(UNSURE),),
        suggestion=suggestion,
    )


def asking(*checks: FieldCheck) -> NodeResult:
    return NodeResult(
        outcome=Outcome.UNCERTAIN if checks else Outcome.OK,
        reasons=tuple(written(check.field) for check in checks),
        model_version="fake-llm 1",
        output={"fields": checks_to_json(list(checks))},
    )


async def typed(
    world: World,
    holds: str | None,
    suggested: str | None = None,
    *,
    owner: User | None = None,
    parsed: NodeResult = OK,
    rules_ask: Sequence[FieldCheck] = (),
    computed_open: bool = False,
) -> Typed:
    """The document `holds` one type; the judge suggests another (`suggested`). Its template
    fields are open too with `computed_open`, as when a field became one meanwhile."""
    owner = owner or await world.user()
    types = {name: DocumentType.create(name=name, now=NOW) for name in ("Contract", "Invoice")}
    old, new = types["Contract"].id, types["Invoice"].id
    fields = {
        f"{whose} {assignment.value}": FieldDefinition.create(
            name=f"{whose} {assignment.value}",
            data_type=FieldType.TEXT,
            document_type_ids=kinds,
            assignment=assignment,
            template="{{ title }}" if assignment is Assignment.TEMPLATE else None,
            now=NOW,
        )
        for whose, kinds in {"old": [old], "new": [new], "both": [old, new]}.items()
        for assignment in Assignment
    }
    async with world.uow() as uow:
        for kind in types.values():
            await uow.document_types.add(kind)
        for definition in fields.values():
            await uow.fields.add(definition)
        await uow.commit()
    judged = asking(
        unsure("document_date", "2026-03-31"),
        *([] if suggested is None else [unsure("document_type", str(types[suggested].id))]),
    )
    held = None if holds is None else types[holds].id
    opened = [
        unsure(field_key(item.id), f"{name} suggested")
        for name, item in fields.items()
        if item.applies_to(held) and (computed_open or not item.is_computed)
    ]
    pipeline = world.pipeline(
        {
            Node.PARSE: Returns(parsed),
            Node.JUDGE: Returns(MetadataResult(judged, DocumentChanges(document_type_id=held))),
            Node.FIELDS: Returns(asking(*opened)),
            Node.APPLY_RULES: Returns(asking(*rules_ask)),
        }
    )
    received = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    if parsed is OK:
        await world.object_store.put(text_key(received.id), b"Text", content_type="text/plain")
    await world.drain(pipeline)
    return Typed(owner, pipeline, received.id, types, fields)


@pytest.mark.parametrize(
    ("holds", "suggested", "chosen", "accept", "resumes"),
    [
        pytest.param("Contract", None, "Invoice", False, Node.FIELDS, id="another type"),
        pytest.param("Contract", None, None, False, Node.FIELDS, id="no type any more"),
        pytest.param(None, None, "Invoice", False, Node.FIELDS, id="a first type"),
        pytest.param(None, "Invoice", "Invoice", False, Node.FIELDS, id="the suggested type"),
        pytest.param(None, "Invoice", UNSET, True, Node.FIELDS, id="the suggestion accepted"),
        pytest.param("Contract", None, "Contract", True, Node.APPLY_RULES, id="the same type"),
        pytest.param("Contract", None, UNSET, True, Node.APPLY_RULES, id="no type named"),
        pytest.param(None, "Invoice", None, True, Node.APPLY_RULES, id="none, as before"),
        pytest.param(
            "Contract", "Invoice", UNSET, True, Node.APPLY_RULES, id="a suggestion beside a type"
        ),
        pytest.param(
            "Contract", "Invoice", "Contract", True, Node.APPLY_RULES, id="the suggestion refused"
        ),
    ],
)
async def test_the_fields_are_read_again_when_the_type_differs_from_the_documents(
    world: World,
    holds: str | None,
    suggested: str | None,
    chosen: str | Unset | None,
    accept: bool,
    resumes: Node,
) -> None:
    s = await typed(world, holds, suggested)
    confirmed = await s.confirm(chosen, accept_suggestions=accept)
    assert confirmed.processing.due() == (resumes,)
    named = suggested if isinstance(chosen, Unset) and holds is None else chosen
    after = holds if isinstance(named, Unset) else named
    assert confirmed.document_type_id == (None if after is None else s.types[after].id)


@pytest.mark.parametrize(("kind", "jobs"), [("Contract", 1), ("Invoice", 0)])
async def test_its_relations_are_found_again(world: World, kind: str, jobs: int) -> None:
    """From the rules on a job finds them; from the fields on, a node does."""
    document = await typed(world, "Contract")
    await document.confirm(kind, accept_suggestions=True)

    queued = [job for job in world.database.jobs.values() if job.kind == RELATE_JOB]
    assert len(queued) == jobs


async def test_with_another_type_only_what_the_person_entered_for_it_stays(world: World) -> None:
    """The fields of the old type fall, whoever sets them, and so does what a form sends along
    for an open field without the person entering anything."""
    s = await typed(world, "Contract", computed_open=True)
    sent = {name: f"{name} suggested" for name in s.fields if not name.startswith("new")}
    entered = {"new auto": "entered", "new manual": "entered"}
    confirmed = await s.confirm("Invoice", {**sent, **entered})
    assert {name: confirmed.fields.get(item.id) for name, item in s.fields.items()} == {
        "old auto": None,
        "old manual": None,
        "old template": None,
        "new auto": "entered",
        "new manual": "entered",
        "new template": None,
        "both auto": None,
        "both manual": "both manual suggested",
        "both template": None,
    }


@pytest.mark.parametrize("value", ["entered", None])
async def test_an_open_field_of_both_types_keeps_an_entered_value_only(
    world: World, value: str | None
) -> None:
    s = await typed(world, "Contract")
    await s.confirm("Invoice", {"both auto": value})
    log = await world.documents.processing_log(Actor(s.owner.id), s.id)
    changed = log[-1].result.output["changed"]
    assert isinstance(changed, list)
    assert (field_key(s.fields["both auto"].id) in changed) is (value is not None)


@pytest.mark.parametrize("sent", ["mine", None])
async def test_what_a_person_decided_before_counts_when_sent_again(
    world: World, sent: str | None
) -> None:
    """A form sends every open field: one changed by hand before confirming is no value that
    only comes along, nor is one emptied by hand."""
    s = await typed(world, "Contract")
    actor, both = Actor(s.owner.id), s.fields["both auto"].id
    for value in ("mine", sent):
        await world.documents.change_metadata(actor, s.id, DocumentChanges(fields={both: value}))
    confirmed = await s.confirm("Invoice", {"both auto": sent})
    assert confirmed.processing.due() == (Node.FIELDS,)
    assert confirmed.fields.get(both) == sent
    log = await world.documents.processing_log(actor, s.id)
    changed = log[-1].result.output["changed"]
    assert isinstance(changed, list)
    assert field_key(both) in changed


async def test_a_suggestion_only_comes_along_beside_what_a_person_decided(world: World) -> None:
    """They changed another field by hand before."""
    s = await typed(world, "Contract")
    other = DocumentChanges(fields={s.fields["both manual"].id: "mine"})
    await world.documents.change_metadata(Actor(s.owner.id), s.id, other)
    confirmed = await s.confirm("Invoice", {"both auto": "both auto suggested"})
    assert confirmed.processing.due() == (Node.FIELDS,)
    assert confirmed.fields.get(s.fields["both auto"].id) is None


async def test_a_value_the_document_has_from_the_model_only_comes_along(world: World) -> None:
    """As one of an earlier run that the last one left open: it is read again."""
    s = await typed(world, "Contract")
    both = s.fields["both auto"].id
    async with world.uow() as uow:
        document = await uow.documents.get(s.id)
        document.apply_changes(
            DocumentChanges(fields={both: "read"}), {both: s.fields["both auto"]}, NOW
        )
        await uow.documents.update(document)
        await uow.commit()
    await s.confirm("Invoice", {"both auto": "read"})
    log = await world.documents.processing_log(Actor(s.owner.id), s.id)
    changed = log[-1].result.output["changed"]
    assert isinstance(changed, list)
    assert field_key(both) not in changed


async def test_a_field_of_neither_type_is_refused(world: World) -> None:
    s = await typed(world, None)
    with pytest.raises(ValidationError) as error:
        await s.confirm(None, {"old auto": "entered"})
    assert error.value.reason is not None
    assert error.value.reason.code is ReasonCode.FIELD_NOT_FOR_TYPE


async def test_naming_the_node_to_resume_at_overrides_what_lekto_chooses(world: World) -> None:
    s = await typed(world, "Contract")
    with pytest.raises(OpenFieldsError):
        await s.confirm("Invoice", resume_at=Node.APPLY_RULES)
    with pytest.raises(ValidationError):
        await s.confirm("Invoice", {"old manual": "entered"}, resume_at=Node.FIELDS)
    confirmed = await s.confirm("Contract", resume_at=Node.FIELDS)
    assert confirmed.processing.due() == (Node.FIELDS,)


async def test_a_document_without_a_text_goes_on_with_the_rules(world: World) -> None:
    s = await typed(world, None, parsed=FAILED)
    with pytest.raises(InvalidTransitionError):
        await s.confirm("Invoice", resume_at=Node.FIELDS)
    confirmed = await s.confirm("Invoice")
    assert confirmed.processing.due() == (Node.APPLY_RULES,)
    assert confirmed.document_type_id == s.types["Invoice"].id


async def test_without_a_text_the_fields_of_the_old_type_fall_too(world: World) -> None:
    """Nothing is read for the new type: what is sent for a field of both types stays, what is
    sent for one of the old type falls."""
    s = await typed(world, None, parsed=FAILED)
    kind = DocumentChanges(document_type_id=s.types["Contract"].id)
    await world.documents.change_metadata(Actor(s.owner.id), s.id, kind)

    sent = {f"{whose} {how}": "sent" for whose in ("old", "both") for how in ("auto", "manual")}
    confirmed = await s.confirm("Invoice", sent)
    assert confirmed.processing.due() == (Node.APPLY_RULES,)
    held = {name: confirmed.fields.get(s.fields[name].id) for name in sent}
    assert held == {
        "old auto": None,
        "old manual": None,
        "both auto": "sent",
        "both manual": "sent",
    }


@pytest.mark.parametrize("stored", [None, b" \n"], ids=["none", "without a word"])
async def test_a_text_a_person_confirmed_without_is_none_to_read(
    world: World, stored: bytes | None
) -> None:
    """Confirmed without a text and left open by the rules: with another type now, the document
    goes on with them again, as there is still nothing to read."""
    s = await typed(world, None, parsed=FAILED, rules_ask=[unsure("title")])
    if stored is not None:
        await world.object_store.put(text_key(s.id), stored, content_type="text/plain")
    await s.confirm("Contract")
    await world.drain(s.pipeline)
    async with world.uow() as uow:
        assert (await uow.documents.get(s.id)).lane is Lane.YELLOW
    confirmed = await s.confirm("Invoice")
    assert confirmed.processing.due() == (Node.APPLY_RULES,)


async def test_a_text_stays_to_be_read_when_ocr_of_the_same_file_fails(world: World) -> None:
    s = await typed(world, None, rules_ask=[unsure("title")])
    actor = Actor(s.owner.id)
    s.pipeline.replace_executor(Node.OCR, Returns(FAILED))
    await s.pipeline.reprocess_from(actor, s.id, Node.OCR)
    await world.drain(s.pipeline)
    assert (await world.documents.get(actor, s.id)).lane is Lane.RED
    await s.confirm("Contract", accept_suggestions=True)
    await world.drain(s.pipeline)
    confirmed = await s.confirm("Invoice", accept_suggestions=True)
    assert confirmed.processing.due() == (Node.FIELDS,)


async def test_the_text_is_asked_for_only_with_another_type(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A store that does not answer keeps nobody from confirming."""

    async def away(key: str) -> bytes:
        raise OSError(key)

    s = await typed(world, "Contract")
    monkeypatch.setattr(world.object_store, "get", away)
    confirmed = await s.confirm("Contract", accept_suggestions=True)
    assert confirmed.processing.due() == (Node.APPLY_RULES,)


@pytest.mark.parametrize("failing", [Node.SEPARATE, Node.PAGES, Node.OCR, Node.PARSE])
async def test_the_text_of_an_earlier_version_is_none_to_read(world: World, failing: Node) -> None:
    """A new version Lekto cannot read, confirmed without a text: that of the first is gone."""
    s = await typed(world, None, rules_ask=[unsure("title")])
    actor = Actor(s.owner.id)
    s.pipeline.replace_executor(failing, Returns(FAILED))
    file = incoming(b"%PDF-1.7\nother\n%%EOF\n")
    await s.pipeline.new_version(actor, s.id, file, filename="b.pdf")
    await world.drain(s.pipeline)
    await s.confirm("Contract", accept_suggestions=True)
    await world.drain(s.pipeline)
    assert (await world.documents.get(actor, s.id)).lane is Lane.YELLOW
    confirmed = await s.confirm("Invoice", accept_suggestions=True)
    assert confirmed.processing.due() == (Node.APPLY_RULES,)


async def test_with_another_type_what_the_rules_left_open_is_decided_too(world: World) -> None:
    s = await typed(world, "Contract", rules_ask=[unsure("topic")])
    with pytest.raises(OpenFieldsError) as error:
        await s.confirm("Invoice")
    assert error.value.fields == ("topic",)


async def test_with_another_type_the_space_the_rules_suggest_can_be_accepted(
    world: World,
) -> None:
    owner = await world.user()
    archive = await world.spaces.create(Actor(owner.id), "Archive")
    s = await typed(world, "Contract", owner=owner, rules_ask=[unsure("space", str(archive.id))])
    confirmed = await s.confirm("Invoice", accept_suggestions=True)
    assert confirmed.processing.due() == (Node.FIELDS,)
    assert confirmed.space_id == archive.id


async def test_a_red_document_can_be_taken_over(world: World) -> None:
    owner = await world.user()
    pipeline = world.pipeline({Node.JUDGE: Returns(FAILED)})
    document = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.drain(pipeline)
    (item,) = await world.inbox.items(Actor(owner.id))
    assert (item.open[0].node, item.open[0].outcome, item.open[0].fields) == (
        Node.JUDGE,
        Outcome.FAILED,
        (),
    )
    assert item.open[0].reason == FAILED.reason
    await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())
    await world.drain(pipeline)
    stored = await world.documents.get(Actor(owner.id), document.id)
    assert stored.lane is Lane.GREEN
    log = await world.documents.processing_log(Actor(owner.id), document.id)
    taken = [entry for entry in log if entry.result.model_version == PERSON]
    assert [entry.node for entry in taken] == [
        Node.JUDGE,
        Node.FIELDS,
        Node.RELATE,
        Node.APPLY_RULES,
    ]
    assert taken[0].result.output["outcome_before"] == "failed"
    assert taken[1].result.output["outcome_before"] is None


def recognised_nothing() -> NodeResult:
    """The judge's result where no signal recognised anything: red, with its checks open."""
    checks = [
        FieldCheck(field=name, outcome=Outcome.UNCERTAIN, confidence=0, reasons=(written(UNSURE),))
        for name in ("contact", "document_type", "document_date")
    ]
    return NodeResult(
        outcome=Outcome.FAILED,
        reasons=(because(ReasonCode.NOTHING_RECOGNISED),),
        output={"fields": checks_to_json(checks)},
    )


async def test_a_document_nothing_was_recognised_in_is_classified_by_a_person(
    world: World,
) -> None:
    # Red stays red, but its checks are open as an uncertain judge's.
    owner = await world.user()
    contact = Contact.create(name="Muster Bäckerei", now=NOW)
    async with world.uow() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    pipeline = world.pipeline({Node.JUDGE: Returns(recognised_nothing())})
    document = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.drain(pipeline)
    (item,) = await world.inbox.items(Actor(owner.id))
    assert item.document.lane is Lane.RED
    (judged,) = item.open
    assert (judged.node, judged.outcome) == (Node.JUDGE, Outcome.FAILED)
    assert [check.field for check in judged.fields] == [
        "contact",
        "document_type",
        "document_date",
    ]
    with pytest.raises(OpenFieldsError) as error:
        await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())
    assert error.value.fields == ("contact", "document_type", "document_date")
    await pipeline.confirm(
        Actor(owner.id),
        document.id,
        DocumentChanges(
            contact_id=contact.id, document_type_id=None, document_date=date(2024, 9, 6)
        ),
    )
    await world.drain(pipeline)
    stored = await world.documents.get(Actor(owner.id), document.id)
    assert (stored.lane, stored.contact_id, stored.document_date) == (
        Lane.GREEN,
        contact.id,
        date(2024, 9, 6),
    )


async def test_only_documents_in_the_inbox_can_be_confirmed(world: World) -> None:
    owner = await world.user()
    pipeline = world.pipeline()
    document = await pipeline.receive(
        Actor(owner.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    with pytest.raises(InvalidTransitionError, match="not waiting for confirmation"):
        await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())  # processing
    await world.drain(pipeline)
    with pytest.raises(InvalidTransitionError, match="not waiting for confirmation"):
        await pipeline.confirm(Actor(owner.id), document.id, DocumentChanges())  # green


async def test_the_inbox_is_the_owners(world: World) -> None:
    s = await scene(world)
    stranger = await world.user()
    with pytest.raises(NotFoundError):
        await world.documents.review(Actor(stranger.id), s.document.id)
    with pytest.raises(NotFoundError):
        await s.pipeline.confirm(Actor(stranger.id), s.document.id, DocumentChanges())

    # A green document in a shared space: readable, but the review is its editors'.
    reader = await world.user()
    space = await world.spaces.create(Actor(s.owner.id), "Shared")
    await world.spaces.set_member(Actor(s.owner.id), space.id, reader.id, SpaceRole.READ)
    pipeline = world.pipeline()
    green = await pipeline.receive(
        Actor(s.owner.id), incoming(b"%PDF-1.7 green\n"), filename="b.pdf", space=space.id
    )
    await world.drain(pipeline)
    with pytest.raises(PermissionDeniedError):
        await world.documents.review(Actor(reader.id), green.id)
    with pytest.raises(PermissionDeniedError):
        await pipeline.confirm(Actor(reader.id), green.id, DocumentChanges())


async def test_a_confirmed_document_becomes_visible_to_the_spaces_readers(world: World) -> None:
    s = await scene(world)
    reader = await world.user()
    space = await world.spaces.create(Actor(s.owner.id), "Shared")
    await world.spaces.set_member(Actor(s.owner.id), space.id, reader.id, SpaceRole.READ)
    document = await s.pipeline.receive(
        Actor(s.owner.id), incoming(b"%PDF-1.7 shared\n"), filename="b.pdf", space=space.id
    )
    await world.drain(s.pipeline)
    assert await world.visible(reader.id) == []  # yellow: the editors' only
    await s.pipeline.confirm(
        Actor(s.owner.id),
        document.id,
        DocumentChanges(document_date=date(2026, 3, 31)),
        accept_suggestions=True,
    )
    await world.drain(s.pipeline)
    (visible,) = await world.visible(reader.id)
    assert (visible.id, visible.lane) == (document.id, Lane.GREEN)


def test_suggestions_that_do_not_fit_are_refused() -> None:
    check = FieldCheck(
        field="contact",
        outcome=Outcome.UNCERTAIN,
        confidence=0.8,
        reasons=(written("similar"),),
        suggestion="not an id",
    )
    open = [OpenNode(Node.JUDGE, Outcome.UNCERTAIN, (written("x"),), (check,))]
    with pytest.raises(ValidationError, match="cannot be taken"):
        decide(open, DOCUMENT, DocumentChanges(), accept_suggestions=True, definitions={})
    decision = decide(
        open,
        DOCUMENT,
        DocumentChanges(contact_id=ContactId(UUID(int=7))),
        accept_suggestions=True,
        definitions={},
    )
    assert decision.entered == {Node.JUDGE: ("contact",)}
    assert decision.accepted == {}


def test_fields_of_removed_fields_need_no_decision() -> None:
    gone = FieldDefinition.create(name="Alt", data_type=FieldType.TEXT, now=NOW)
    check = FieldCheck(
        field=field_key(gone.id), outcome=Outcome.UNCERTAIN, confidence=0, reasons=(written("x"),)
    )
    open = [OpenNode(Node.FIELDS, Outcome.UNCERTAIN, (written("x"),), (check,))]
    decision = decide(open, DOCUMENT, DocumentChanges(), accept_suggestions=False, definitions={})
    assert decision.changes == DocumentChanges()
