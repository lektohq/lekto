"""The day a document came in is the day in the zone of `TZ`, east and west of UTC, wherever a
person, a rule or a webhook sees it: written by templates, sent, taken for a missing document
date, and by which a two-digit year is read."""

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.classification import FieldCheck, field_key
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.document_facts import DocumentFact, FactOrigin
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.events import LaneChanged
from lekto.core.domain.fields import FieldType
from lekto.core.domain.first_runs import RELATIONS
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.ids import ContactId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.relations import EvidenceKind, Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    AskWebhook,
    Condition,
    ConditionField,
    Operator,
    SetField,
    SetTitle,
    Trigger,
)
from lekto.core.domain.templates import TemplatePurpose
from lekto.core.domain.users import Role
from lekto.core.domain.webhooks import BodyFormat
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.classification.signals import FactsSignal
from lekto.core.services.pipeline import MetadataResult
from lekto.core.services.relating import queue_relate, recognise, relate
from tests import builders
from tests.unit.services.classification_support import (
    FIELDS,
    INVOICE,
    checks,
    document_with,
    extraction,
    fields_step,
    judge,
    model,
    proposal,
)
from tests.unit.services.classification_support import seed as seed_master_data
from tests.unit.services.rules_support import Classifies, channel_api, definition, rule_world
from tests.unit.services.support import StoredScene, World
from tests.unit.services.test_model_calls import body, calls, ok

URL = "http://flow.lan:1880/lekto"
CONTRACT = (IdentifierKind.CONTRACT_NUMBER, "VN 4711 0815")


@dataclass(frozen=True)
class Arrival:
    """`at` is `day` in `zone`, in UTC still or already another one. `written`, a day of fifty
    years before, reads as `read` on that day, in the other century a day apart."""

    zone: ZoneInfo
    at: datetime
    day: date
    written: str
    read: date

    @property
    def between(self) -> date:
        """The earlier of the day in the zone and the one in UTC."""
        return min(self.day, self.at.date())


(EAST, WEST) = builders.ARRIVALS
ARRIVALS = {
    "east": Arrival(*EAST, written="06.10.76", read=date(2076, 10, 6)),
    "west": Arrival(*WEST, written="05.10.76", read=date(1976, 10, 5)),
}


@pytest.fixture(params=list(ARRIVALS))
def arrival(request: pytest.FixtureRequest) -> Arrival:
    return ARRIVALS[request.param]


@pytest.fixture
def world(arrival: Arrival, monkeypatch: pytest.MonkeyPatch) -> World:
    """The services in the zone of the arrival; the clock stands at it."""
    monkeypatch.setattr(builders, "ZONE", arrival.zone)
    world = World()
    world.clock.set(arrival.at)
    return world


@dataclass
class Scene:
    """Documents of one user stored directly, each come in at `arrival.at` unless said."""

    stored: StoredScene
    arrival: Arrival

    @property
    def actor(self) -> Actor:
        return Actor(self.stored.owner.id)

    async def document(
        self,
        *,
        contact: ContactId | None = None,
        day: date | None = None,
        after: timedelta = timedelta(0),
        confirmed: bool = False,
        facts: tuple[tuple[IdentifierKind, str], ...] = (),
    ) -> Document:
        document = builders.processed(self.stored.owner, self.stored.space)
        document.created_at = self.arrival.at + after
        document.contact_id, document.document_date = contact, day
        if confirmed:
            document.mark_confirmed(self.arrival.at)
        async with self.stored.world.uow() as uow:
            await uow.documents.add(document)
            await uow.document_facts.replace_found(
                document.id,
                [
                    DocumentFact(kind=kind, value=value, origins=frozenset({FactOrigin.PATTERN}))
                    for kind, value in facts
                ],
            )
            await uow.commit()
        return document


@pytest.fixture
async def scene(world: World, arrival: Arrival) -> Scene:
    return Scene(await StoredScene.of(world), arrival)


async def test_a_rule_writes_the_day_and_reads_a_year_by_it(world: World, arrival: Arrival) -> None:
    r = await rule_world(world)
    owner = await world.user()
    born = await world.master_data.create_field(Actor(r.admin.id), "Geboren", FieldType.DATE)
    await r.personal_rule(
        owner,
        definition(
            "Eingang",
            channel_api(),
            SetTitle("Eingang {{ added }}"),
            SetField(born.id, f"{{{{ '{arrival.written}' }}}}"),
            triggers=(Trigger.INGEST,),
        ),
    )
    document = await r.arrive(owner)
    assert document.title == f"Eingang {arrival.day}"
    assert document.fields[born.id] == arrival.read


async def test_processing_computes_a_template_field_with_the_day(
    world: World, arrival: Arrival
) -> None:
    """As the rules see it, and as it is stored after them."""
    r = await rule_world(world)
    owner = await world.user()
    field = await world.master_data.create_field(
        Actor(r.admin.id),
        "Eingang",
        FieldType.TEXT,
        assignment=Assignment.TEMPLATE,
        template="{{ added }}",
    )
    await r.personal_rule(
        owner,
        definition(
            "Titel",
            channel_api(),
            SetTitle("Eingang {{ field.eingang }}"),
            triggers=(Trigger.INGEST,),
        ),
    )
    document = await r.arrive(owner)
    assert document.title == f"Eingang {arrival.day}"
    assert document.fields[field.id] == str(arrival.day)


async def test_a_template_field_computes_with_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """On a person's change (`_compute` of the documents), and by the job that computes a field
    anew."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    contact = await scene.stored.contact("Stadtwerke")
    document = await scene.document()
    fields = {
        name: await world.master_data.create_field(
            admin, name, kind, assignment=Assignment.TEMPLATE, template=template
        )
        for name, kind, template in (
            ("Eingang", FieldType.TEXT, "{{ added }}"),
            ("Geboren", FieldType.DATE, f"{{{{ '{arrival.written}' }}}}"),
        )
    }
    wanted = {fields["Eingang"].id: str(arrival.day), fields["Geboren"].id: arrival.read}

    async def values() -> object:
        async with world.uow() as uow:
            return (await uow.documents.get(document.id)).fields

    while await world.template_fields.run_next_job():
        pass
    assert await values() == wanted
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.fields = {}
        await uow.documents.update(stored)
        await uow.commit()
    await world.documents.change_metadata(
        scene.actor, document.id, DocumentChanges(contact_id=contact)
    )
    assert await values() == wanted


async def test_switching_a_field_to_a_template_reckons_with_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """The numbers before the switch: a value that is the day already does not change."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    field = await world.master_data.create_field(admin, "Eingang", FieldType.DATE)
    document = await scene.document()
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.fields = {field.id: arrival.day}
        await uow.documents.update(stored)
        await uow.commit()
    preview = await world.template_fields.preview_switch(admin, field.id, "{{ added }}")
    assert (preview.checked, preview.changed, preview.emptied) == (1, 0, 0)


async def test_the_preview_shows_the_day(world: World, scene: Scene, arrival: Arrival) -> None:
    """A rule's template, a webhook's body, a template field that reads a related document, and
    what is written read as the field's type has it."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    born = await world.master_data.create_field(admin, "Geboren", FieldType.DATE)
    kind = await scene.stored.document_type("Rechnung")
    newer, older = await scene.document(after=timedelta(minutes=1)), await scene.document()
    async with world.uow() as uow:
        stored = await uow.documents.get(older.id)
        stored.document_type_id = kind
        await uow.documents.update(stored)
        await uow.document_relations.put(
            Relation(
                newer=newer.id,
                older=older.id,
                origin=RelationOrigin.PERSON,
                state=RelationState.SET,
                created_at=arrival.at,
            )
        )
        await uow.commit()
    ask = world.template_previews.preview
    shown = await ask(scene.actor, "{{ added }}", document=newer.id)
    assert (shown.rendered, (shown.values or {})["added"]) == (str(arrival.day), str(arrival.day))
    sent = await ask(
        scene.actor, '{"added": "{{ added }}"}', document=newer.id, purpose=TemplatePurpose.WEBHOOK
    )
    assert json.loads(sent.rendered or "") == {"added": str(arrival.day)}
    related = await ask(
        scene.actor,
        "{{ related.rechnung.added }}",
        document=newer.id,
        purpose=TemplatePurpose.FIELD,
        data_type=FieldType.TEXT,
    )
    assert related.rendered == str(arrival.day)
    read = await ask(
        scene.actor, f"{{{{ '{arrival.written}' }}}}", document=newer.id, field=born.id
    )
    assert read.read == arrival.read


async def test_a_webhook_is_told_the_day(world: World, scene: Scene, arrival: Arrival) -> None:
    """In the full body and in one its template makes."""
    for format, template in (
        (BodyFormat.FULL, None),
        (BodyFormat.TEMPLATE, '{"document": {"added": "{{ added }}"}}'),
    ):
        await world.webhooks.create(
            scene.actor,
            name=format.value,
            url=URL,
            event_types=["*"],
            body=format,
            body_template=template,
        )
    document = await scene.document()
    delivery = world.webhook_delivery()
    await delivery.on_event(
        LaneChanged(occurred_at=arrival.at, document_id=document.id, old=None, new=Lane.GREEN)
    )
    assert await builders.drain(delivery) == 2
    told = [json.loads(request.body)["document"]["added"] for request in world.sender.requests]
    assert told == [str(arrival.day)] * 2


@pytest.mark.parametrize("format", [BodyFormat.FULL, BodyFormat.TEMPLATE])
async def test_a_rule_that_asks_a_webhook_tells_it_the_day(
    world: World, arrival: Arrival, format: BodyFormat
) -> None:
    r = await rule_world(world)
    owner = await world.user()
    template = '{"document": {"added": "{{ added }}"}}' if format is BodyFormat.TEMPLATE else None
    created = await world.webhooks.create(
        Actor(owner.id),
        name="Flow",
        url=URL,
        event_types=[],
        signed=False,
        body=format,
        body_template=template,
    )
    await r.personal_rule(
        owner,
        definition(
            "Fragt",
            channel_api(),
            AskWebhook("flow", created.webhook.id),
            triggers=(Trigger.INGEST,),
        ),
    )
    await r.arrive(owner)
    await builders.drain(world.webhook_delivery())
    (request,) = world.sender.requests
    assert json.loads(request.body)["document"]["added"] == str(arrival.day)


async def test_the_model_calls_of_a_webhook_say_when_it_was_received(
    world: World, arrival: Arrival
) -> None:
    """The request that proposes and the one that reads the fields."""
    f = await calls(world)
    await f.arrive()
    (proposes,) = f.sent()
    await f.answer(proposes, ok(proposal(document_type="Vertrag", fields=FIELDS)))
    _, extracts = f.sent()
    told = [body(request)["document"]["received"] for request in (proposes, extracts)]
    assert told == [str(arrival.day)] * 2


async def test_a_year_of_two_digits_is_read_nearest_to_the_day(
    world: World, arrival: Arrival
) -> None:
    """The document date and a date field, as the model gives them; a day fifty years ahead is
    none a document may have."""
    seeded = await seed_master_data(world)
    stated = f"Stand: {arrival.written}"
    document = await document_with(world, f"{INVOICE}\n{stated}\n", seeded.types["Rechnung"])
    async with world.uow() as uow:
        document = await uow.documents.get(document.id)
        document.created_at = arrival.at
        await uow.documents.update(document)
        await uow.commit()
    given: JsonObject = {"value": arrival.written, "evidence": stated}
    fields = await fields_step(world, model(extraction(a2=given))).run(document)
    judged = await judge(world, document, model(proposal(document_date=given)))
    assert isinstance(judged, MetadataResult) and isinstance(fields, MetadataResult)
    due = field_key(seeded.fields["Fällig am"].id)
    for check in (checks(judged.result)["document_date"], checks(fields.result)[due]):
        assert _read(check) == arrival.read.isoformat()


def _read(check: FieldCheck) -> str | None:
    """The day a check read, taken or not."""
    if check.ok:
        return str(check.value)
    (reason,) = check.reasons
    assert reason.code is ReasonCode.DATE_IMPLAUSIBLE
    return str(reason.params["date"])


async def test_an_identifier_stands_in_a_document_of_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """Of a document without a date: the places of the identifier, the open identifiers and the
    newest of their documents."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    contact = await scene.stored.contact("Stadtwerke")
    async with world.uow() as uow:
        utility = await uow.contacts.get(contact)
        utility.set_learned([Identifier(*CONTRACT, IdentifierSource.LEARNED)])
        await uow.contacts.update(utility)
        await uow.commit()
    document = await scene.document(contact=contact, confirmed=True, facts=(CONTRACT,))

    place = await world.documents.identifier_place(scene.actor, document.id, *CONTRACT)
    places = await world.documents.identifier_places(scene.actor, *CONTRACT)
    detail = await world.open_identifiers.detail(admin, *CONTRACT)
    assert [item.dated for item in (place, *places, *detail.places)] == [arrival.day] * 3
    assert detail.item.last == arrival.day


async def test_the_holders_name_the_newest_documents_by_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """Beside one dated the 6th, the day by UTC: east the one that came in is the newer, west the
    dated one. The newer is stored last: of one day the first stored would come first."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    contact = await scene.stored.contact("Stadtwerke")
    async with world.uow() as uow:
        utility = await uow.contacts.get(contact)
        utility.identifiers = [Identifier(*CONTRACT)]
        await uow.contacts.update(utility)
        await uow.commit()
    utc = arrival.at.date()
    days = [utc, None] if arrival.day > utc else [None, utc]
    older, newer = [
        await scene.document(contact=contact, confirmed=True, facts=(CONTRACT,), day=day)
        for day in days
    ]
    evaluation = await world.automation.holders(admin)
    assert {case.documents for case in evaluation.cases} == {(newer.id, older.id)}


async def test_the_stream_lays_a_document_without_a_date_at_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """Beside one of the earlier day that came in later: on the same day the one that came in
    first is first, else the day decides."""
    arrived = await scene.document()
    dated = await scene.document(day=arrival.between, after=timedelta(hours=1))
    stream = await world.stream.stream(scene.actor, DocumentFilter())
    (single,) = stream.lanes
    expected = [arrived, dated] if arrival.day == arrival.between else [dated, arrived]
    assert [item.id for item in single.documents] == [item.id for item in expected]
    assert stream.days == {arrived.id: arrival.day, dated.id: arrival.between}


async def _with_a_letter(
    scene: Scene, arrival: Arrival, **parts: Any
) -> tuple[Document, Document, Document, Document]:
    """One without a date, a letter of the earlier of its two days that came in an hour later,
    and which of the two is the newer and which the older by the day."""
    arrived = await scene.document(**parts)
    letter = await scene.document(day=arrival.between, after=timedelta(hours=1), **parts)
    newer, older = (letter, arrived) if arrival.day == arrival.between else (arrived, letter)
    return arrived, letter, newer, older


async def test_a_document_refers_to_the_older_by_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """Related by a person: in the document, whose relations the verdict is about, in the list
    and the count, and in a template that takes the newest related one."""
    arrived, letter, newer, older = await _with_a_letter(scene, arrival)
    await world.relations.relate(scene.actor, arrived.id, letter.id)
    seen = await world.relations.relations(scene.actor, newer.id)
    assert [item.other.id for item in seen.refers_to] == [older.id]
    async with world.uow() as uow:
        judged = {
            id: [item.field for item in await uow.processing_facts.verdicts(id)]
            for id in (newer.id, older.id)
        }
    assert judged == {newer.id: [RELATIONS], older.id: []}
    refers = Condition(field=ConditionField.RELATION, op=Operator.PRESENT)
    filter = DocumentFilter(conditions=Group(mode="all", items=(refers,)))
    views = await world.documents.query(scene.actor, filter)
    assert [view.document.id for view in views] == [newer.id]
    assert await world.documents.count(scene.actor, filter) == 1

    kind = await scene.stored.document_type("Brief")
    cover = await scene.document()
    async with world.uow() as uow:
        for id, title in ((newer.id, "newer"), (older.id, "older")):
            stored = await uow.documents.get(id)
            stored.document_type_id, stored.title = kind, title
            await uow.documents.update(stored)
        await uow.commit()
    for other in (arrived, letter):
        await world.relations.relate(scene.actor, cover.id, other.id)
    shown = await world.template_previews.preview(
        scene.actor,
        "{{ related.brief.title }}",
        document=cover.id,
        purpose=TemplatePurpose.FIELD,
        data_type=FieldType.TEXT,
    )
    assert shown.rendered == "newer"


async def test_what_is_found_related_counts_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """A later document of the matter relates to its first, and the first of another contact's
    matter to it."""
    shop, collector = [await scene.stored.contact(name) for name in ("Versandhaus", "Inkasso")]
    matter: dict[str, Any] = {"facts": ((IdentifierKind.INVOICE_NUMBER, "R1001-26"),)}
    *_, older = await _with_a_letter(scene, arrival, contact=shop, **matter)
    later = date(2026, 10, 20)
    reminder = await scene.document(contact=shop, day=later, after=timedelta(days=14), **matter)
    claim = await scene.document(contact=collector, day=later, after=timedelta(days=15), **matter)
    async with world.uow() as uow:
        for document in (reminder, claim):
            found = await recognise(uow, document, world.zone)
            assert [item.other.id for item in found] == [older.id]


async def test_the_first_of_a_matter_is_told_by_the_day_when_one_comes_in_later(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """By the job that relates a stored document: it takes the later ones over from the letter
    if it is the older by its day, else they stay with the letter."""
    shop = await scene.stored.contact("Versandhaus")
    matter: dict[str, Any] = {"facts": ((IdentifierKind.INVOICE_NUMBER, "R1001-26"),)}
    arrived, letter, newer, older = await _with_a_letter(scene, arrival, contact=shop, **matter)
    reminder = await scene.document(contact=shop, day=date(2026, 10, 20), **matter)
    async with world.uow() as uow:
        await uow.document_relations.put(_by_lekto(reminder, letter, EvidenceKind.FACT, arrival))
        await queue_relate(uow, arrived.id, arrival.at)
        await uow.commit()
    await world.drain()
    async with world.uow() as uow:
        related = {
            relation.key
            for document in (arrived, letter, reminder)
            for relation in await uow.document_relations.of_document(document.id)
        }
    assert related == {(newer.id, older.id), (reminder.id, older.id)}


async def test_a_relation_no_day_supports_any_more_goes(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """Of a letter to a contract that came in without a date: it stays if the contract was in
    force on the letter's day."""
    insurer = await scene.stored.contact("Nord Versicherung")
    policy = await scene.stored.document_type("Police", target=True)
    before = await scene.document(contact=insurer, day=date(2026, 1, 5), facts=(CONTRACT,))
    arrived, letter, *_ = await _with_a_letter(scene, arrival, contact=insurer, facts=(CONTRACT,))
    async with world.uow() as uow:
        for id in (before.id, arrived.id):
            stored = await uow.documents.get(id)
            stored.document_type_id = policy
            await uow.documents.update(stored)
        await uow.document_relations.put(_by_lekto(letter, arrived, EvidenceKind.TARGET, arrival))
        await uow.commit()
    async with world.uow() as uow:
        related = await relate(
            uow, await uow.documents.get(arrived.id), arrival.at, zone=world.zone
        )
        await uow.commit()
    in_force = arrival.day == arrival.between
    assert [relation.key for relation in related.dropped] == (
        [] if in_force else [(letter.id, arrived.id)]
    )


def _by_lekto(newer: Document, older: Document, kind: EvidenceKind, arrival: Arrival) -> Relation:
    return Relation(
        newer=newer.id,
        older=older.id,
        origin=RelationOrigin.LEKTO,
        state=RelationState.SET,
        evidence={"kind": kind.value},
        created_at=arrival.at,
    )


async def test_the_contract_in_force_is_told_by_the_day(
    world: World, scene: Scene, arrival: Arrival
) -> None:
    """For a letter of the earlier day: a contract that came in without a date is in force if
    its day is that day too, else the one before."""
    insurer = await scene.stored.contact("Nord Versicherung")
    policy = await scene.stored.document_type("Police", target=True)
    before = await scene.document(contact=insurer, day=date(2026, 1, 5), facts=(CONTRACT,))
    arrived, letter, *_ = await _with_a_letter(scene, arrival, contact=insurer, facts=(CONTRACT,))
    async with world.uow() as uow:
        for id in (before.id, arrived.id):
            stored = await uow.documents.get(id)
            stored.document_type_id = policy
            await uow.documents.update(stored)
        await uow.commit()
    async with world.uow() as uow:
        found = [item.other.id for item in await recognise(uow, letter, world.zone)]
    assert found == [arrived.id if arrival.day == arrival.between else before.id]


async def test_a_rule_sees_what_an_arriving_document_refers_to_by_the_day(
    world: World, arrival: Arrival
) -> None:
    """The node relates it to the letter there, and the rule asks whether it refers to one."""
    r = await rule_world(world)
    owner = await world.user()
    scene = Scene(StoredScene(world, owner, await world.personal_space(owner)), arrival)
    shop = await r.contact("Versandhaus")
    refers = Condition(field=ConditionField.RELATION, op=Operator.PRESENT)
    await r.personal_rule(owner, definition("Bezug", refers, SetTitle("Bezieht sich")))
    number = (IdentifierKind.INVOICE_NUMBER, "VB889911")
    letter = await scene.document(
        contact=shop.id, day=arrival.between, after=timedelta(hours=1), facts=(number,)
    )
    arrived = await r.arrive(
        owner,
        text="Rechnungsnummer: VB-889911",
        facts=FactsSignal(world.uow, world.object_store),
        classify=Classifies(contact=shop.id),
    )
    async with world.uow() as uow:
        (relation,) = await uow.document_relations.of_document(arrived.id)
    is_newer = arrival.day != arrival.between
    assert relation.newer == (arrived.id if is_newer else letter.id)
    assert (arrived.title == "Bezieht sich") is is_newer
