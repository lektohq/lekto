"""The day a document came in is the day in the zone of `TZ`, east and west of UTC, wherever a
person, a rule or a webhook sees it: written by templates, sent, taken for a missing document
date, and by which a two-digit year is read."""

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.classification import FieldCheck, field_key
from lekto.core.domain.document_facts import DocumentFact, FactOrigin
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.events import LaneChanged
from lekto.core.domain.fields import FieldType
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.ids import ContactId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import AskWebhook, SetField, SetTitle, Trigger
from lekto.core.domain.users import Role
from lekto.core.domain.webhooks import BodyFormat
from lekto.core.ports.repository import DocumentFilter
from lekto.core.services.pipeline import MetadataResult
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
from tests.unit.services.rules_support import channel_api, definition, rule_world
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
    ask = world.rules.preview_template
    shown = await ask(scene.actor, "{{ added }}", document=newer.id)
    assert (shown.rendered, (shown.values or {})["added"]) == (str(arrival.day), str(arrival.day))
    sent = await ask(scene.actor, '{"added": "{{ added }}"}', document=newer.id, webhook=True)
    assert json.loads(sent.rendered or "") == {"added": str(arrival.day)}
    related = await ask(
        scene.actor,
        "{{ related.rechnung.added }}",
        document=newer.id,
        template_field=True,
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
