"""Template fields in the services (`template_fields`, `_template_fields`): computed at intake
and on a person's change, followed to the documents that read a changed one, the paths that
may not write them, the master data around them, the jobs and the switch's numbers.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from lekto.adapters.outbound.memory.event_bus import MemoryEventBus
from lekto.core.domain.classification import CHECKS, checks_to_json, field_key
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.events import DocumentUpdated
from lekto.core.domain.fields import FieldDefinition, FieldType, FieldValue
from lekto.core.domain.ids import ContactId, DocumentTypeId, FieldId, SpaceId
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.pipeline import TEMPLATE_FIELDS, Lane, Node, NodeRun
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import (
    AddTags,
    ConditionField,
    Operator,
    SetField,
)
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.template_fields import Cause
from lekto.core.domain.users import Role, User
from lekto.core.services._access import field_definitions
from lekto.core.services.template_fields import SUBSCRIBER
from tests import builders
from tests.builders import sure, unsure
from tests.conditions import all_, cond, definition
from tests.unit.services.rules_support import INGEST, Classifies, RuleWorld
from tests.unit.services.support import World, node_run

INVOICE = "Rechnung"
REMINDER = "Mahnung"


@dataclass
class Setup:
    world: World
    rules: RuleWorld
    bus: MemoryEventBus
    owner: User

    @property
    def admin(self) -> Actor:
        return Actor(self.rules.admin.id)

    async def field(
        self,
        name: str,
        template: str | None = None,
        *,
        types: list[DocumentTypeId] | None = None,
        data_type: FieldType = FieldType.NUMBER,
        required: bool = False,
    ) -> FieldDefinition:
        return await self.world.master_data.create_field(
            self.admin,
            name,
            data_type,
            document_type_ids=types,
            assignment=Assignment.TEMPLATE if template else Assignment.MANUAL,
            template=template,
            required=required,
        )

    async def document(
        self,
        *,
        kind: DocumentTypeId | None = None,
        contact: ContactId | None = None,
        day: date | None = None,
        fields: dict[FieldId, FieldValue | None] | None = None,
        space: SpaceId | None = None,
        owner: User | None = None,
    ) -> Document:
        """A processed (green) document, stored as it is, nothing computed."""
        owner = owner or self.owner
        home = space or (await self.world.personal_space(owner)).id
        document = builders.processed(owner, builders.personal_space(owner))
        document.space_id = home
        async with self.world.uow() as uow:
            document.apply_changes(
                DocumentChanges(
                    document_type_id=kind,
                    contact_id=contact,
                    document_date=day,
                    fields=fields or {},
                ),
                await field_definitions(uow),
                builders.NOW,
            )
            document.pull_events()
            await uow.documents.add(document)
            await uow.commit()
        return document

    async def change(self, document: Document, **fields: FieldValue | None) -> None:
        """The owner sets fields by their key."""
        async with self.world.uow() as uow:
            keys = {item.key: item.id for item in await uow.fields.list_all()}
        changes = DocumentChanges(fields={keys[key]: value for key, value in fields.items()})
        await self.world.documents.change_metadata(Actor(self.owner.id), document.id, changes)

    async def settle(self) -> None:
        """Deliver the events and run the template fields' jobs until nothing is left."""
        service = self.world.template_fields
        while True:
            moved = await self.bus.dispatch()
            moved += await builders.drain(service)
            if not moved:
                return

    async def value(self, document: Document, field: FieldDefinition) -> FieldValue | None:
        async with self.world.uow() as uow:
            stored = await uow.documents.find_with_trash(document.id)
        assert stored is not None
        return stored.fields.get(field.id)

    async def relate(self, first: Document, second: Document) -> None:
        await self.world.relations.relate(Actor(self.owner.id), first.id, second.id)


@pytest.fixture
async def setup(world: World) -> Setup:
    bus = MemoryEventBus(world.database, clock=world.clock, retry=builders.EVENT_RETRY)
    bus.subscribe(SUBSCRIBER, world.template_fields.on_event)
    rules = RuleWorld(world, await world.user(role=Role.ADMIN))
    return Setup(world, rules, bus, await world.user())


# --- a person's change ----------------------------------------------------------------------------


async def test_a_person_changes_an_input_and_the_template_field_follows(setup: Setup) -> None:
    gross = await setup.field("Brutto")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    document = await setup.document()
    await setup.change(document, brutto=Decimal(10))
    assert await setup.value(document, double) == Decimal(20)
    # Sent back unchanged with another input, it passes; another value is refused.
    await setup.change(document, brutto=Decimal(11), doppelt=Decimal(20))
    assert await setup.value(document, double) == Decimal(22)
    with pytest.raises(ValidationError) as refused:
        await setup.change(document, doppelt=Decimal(5))
    assert refused.value.reason.code is ReasonCode.FIELD_IS_TEMPLATE
    assert await setup.value(document, gross) == Decimal(11)


async def test_a_change_rule_sees_the_computed_value(setup: Setup) -> None:
    await setup.field("Brutto")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    tag = await setup.rules.tag("Groß")
    seen = cond(ConditionField.FIELD, Operator.PRESENT, field_id=double.id)
    await setup.rules.global_rule(definition("Sieht", seen, AddTags(frozenset({tag.id}))))
    document = await setup.document()
    async with setup.world.uow() as uow:
        keys = {item.key: item.id for item in await uow.fields.list_all()}
    await setup.rules.documents.change_metadata(
        Actor(setup.owner.id), document.id, DocumentChanges(fields={keys["brutto"]: Decimal(3)})
    )
    stored = await setup.rules.world.reload(document)
    assert stored.fields[double.id] == Decimal(6)
    assert tag.id in stored.tag_ids


# --- intake -------------------------------------------------------------------------------------


async def test_intake_computes_them_and_a_rule_sees_them(setup: Setup) -> None:
    invoice = await setup.rules.document_type(INVOICE)
    named = await setup.field("Art", "{{ document_type }}", data_type=FieldType.TEXT)
    tag = await setup.rules.tag("Benannt")
    seen = cond(ConditionField.FIELD, Operator.IS, "Rechnung", field_id=named.id)
    rule = definition("Sieht", seen, AddTags(frozenset({tag.id})), triggers=INGEST)
    await setup.rules.global_rule(rule)
    document = await setup.rules.arrive(setup.owner, classify=Classifies(document_type=invoice.id))
    assert document.fields[named.id] == "Rechnung"
    assert tag.id in document.tag_ids
    assert document.lane is Lane.GREEN


async def test_a_required_template_field_computed_empty_waits_at_intake(setup: Setup) -> None:
    invoice = await setup.rules.document_type(INVOICE)
    await setup.field("Brutto")
    await setup.field("Optional", "{{ field.brutto | times: 2 }}")
    await setup.field("Pflicht", "{{ field.brutto | times: 3 }}", required=True)
    document = await setup.rules.arrive(setup.owner, classify=Classifies(document_type=invoice.id))
    assert document.lane is Lane.YELLOW
    entry = (await setup.rules.log(document))[-1]
    assert entry.node is Node.APPLY_RULES
    assert [(reason.code, reason.params) for reason in entry.result.reasons] == [
        (ReasonCode.TEMPLATE_FIELD_MISSING, {"field": "Pflicht", "value": "field.brutto"})
    ]


# --- following a change -------------------------------------------------------------------------


@dataclass
class Related:
    invoice: Document
    reminder: Document
    amount: FieldDefinition
    open: FieldDefinition


async def related(setup: Setup, *, space: SpaceId | None = None) -> Related:
    """An invoice of 100 and a reminder whose `Offen` reads it, related, settled; the reminder
    in `space` if given."""
    invoice_type = await setup.rules.document_type(INVOICE)
    reminder_type = await setup.rules.document_type(REMINDER)
    amount = await setup.field("Betrag", types=[invoice_type.id])
    open = await setup.field(
        "Offen", "{{ related.rechnung.field.betrag }}", types=[reminder_type.id]
    )
    invoice = await setup.document(
        kind=invoice_type.id, day=date(2026, 11, 1), fields={amount.id: Decimal(100)}
    )
    reminder = await setup.document(kind=reminder_type.id, day=date(2026, 12, 1), space=space)
    await setup.relate(reminder, invoice)
    await setup.settle()
    return Related(invoice, reminder, amount, open)


async def test_a_related_document_changes_and_its_reader_follows(setup: Setup) -> None:
    found = await related(setup)
    assert await setup.value(found.reminder, found.open) == Decimal(100)
    events = len(setup.world.events())
    await setup.change(found.invoice, betrag=Decimal(80))
    await setup.settle()
    assert await setup.value(found.reminder, found.open) == Decimal(80)
    updated = [
        event
        for event in setup.world.events()[events:]
        if isinstance(event, DocumentUpdated) and event.document_id == found.reminder.id
    ]
    assert [event.fields for event in updated] == [("fields",)]
    # Recomputing runs no rules.
    assert not [entry for entry in await setup.rules.log(found.reminder) if entry.run > 1]


async def test_a_relation_that_goes_or_a_document_in_the_trash_empties_it(setup: Setup) -> None:
    found = await related(setup)
    await setup.world.documents.delete(Actor(setup.owner.id), found.invoice.id)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) is None
    await setup.world.trash.restore(Actor(setup.owner.id), found.invoice.id)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) == Decimal(100)
    await setup.world.relations.unrelate(Actor(setup.owner.id), found.reminder.id, found.invoice.id)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) is None


async def test_a_running_sum_over_a_series_follows_its_first(setup: Setup) -> None:
    kind = await setup.rules.document_type("Abschlag")
    contact = await setup.rules.contact("Stadtwerke")
    await setup.field("Betrag")
    total = await setup.field(
        "Summe", "{{ series.previous.field.summe | default: 0 | plus: field.betrag }}"
    )
    documents = []
    for month in range(1, 6):
        document = await setup.document(kind=kind.id, contact=contact.id, day=date(2026, month, 1))
        documents.append(document)
    for document in documents:
        await setup.change(document, betrag=Decimal(10))
        await setup.settle()
    assert [await setup.value(item, total) for item in documents] == [
        Decimal(value) for value in (10, 20, 30, 40, 50)
    ]
    await setup.change(documents[0], betrag=Decimal(15))
    await setup.settle()
    assert [await setup.value(item, total) for item in documents] == [
        Decimal(value) for value in (15, 25, 35, 45, 55)
    ]
    # Leaving its place in the series, the next one follows.
    await setup.world.documents.change_metadata(
        Actor(setup.owner.id), documents[2].id, DocumentChanges(document_date=date(2025, 1, 1))
    )
    await setup.settle()
    assert [await setup.value(item, total) for item in documents] == [
        Decimal(value) for value in (25, 35, 10, 45, 55)
    ]


# --- rights -------------------------------------------------------------------------------------


async def test_another_document_counts_only_if_every_reader_may_read_it(setup: Setup) -> None:
    other = await setup.world.user()
    owner = Actor(setup.owner.id)
    shared = await setup.world.spaces.create(owner, "Haushalt", members={other.id: SpaceRole.EDIT})
    found = await related(setup, space=shared.id)
    # The invoice lies in the owner's personal space: the other member cannot read it.
    assert await setup.value(found.reminder, found.open) is None
    await setup.world.documents.move(owner, found.invoice.id, shared.id)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) == Decimal(100)


async def test_the_members_of_a_space_change_and_what_reads_across_follows(
    setup: Setup,
) -> None:
    other = await setup.world.user()
    owner = Actor(setup.owner.id)
    shared = await setup.world.spaces.create(owner, "Haushalt", members={other.id: SpaceRole.EDIT})
    papers = await setup.world.spaces.create(owner, "Papiere")
    found = await related(setup, space=shared.id)
    await setup.world.documents.move(owner, found.invoice.id, papers.id)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) is None
    await setup.world.spaces.set_member(owner, papers.id, other.id, SpaceRole.EDIT)
    await setup.settle()
    assert await setup.value(found.reminder, found.open) == Decimal(100)


async def test_a_template_field_naming_the_resubmission_is_refused(setup: Setup) -> None:
    """Every reader reads a template field; only editors see a resubmission."""
    await setup.rules.document_type(INVOICE)
    for template in (
        "{{ resubmission }}",
        "{{ resubmission_note }}",
        "{{ related.rechnung.resubmission }}",
        "{{ series.previous.resubmission_note }}",
    ):
        with pytest.raises(ValidationError) as refused:
            await setup.field("Erinnerung", template, data_type=FieldType.TEXT)
        assert refused.value.reason.code is ReasonCode.TEMPLATE_UNKNOWN_VALUE
    reminder = await setup.field("Erinnerung", "{{ title }}", data_type=FieldType.TEXT)
    with pytest.raises(ValidationError) as changed:
        await setup.world.master_data.change_field(
            setup.admin, reminder.id, template="{{ resubmission_note }}"
        )
    assert changed.value.reason.code is ReasonCode.TEMPLATE_UNKNOWN_VALUE


async def test_a_template_field_keeps_the_resubmission_from_readers(setup: Setup) -> None:
    """A template field saved before it was refused, or one that reads it in a loop the check
    cannot see into, computes without the resubmission: the reader of the document never reads
    its note."""
    owner, reader = setup.owner, await setup.world.user()
    shared = await setup.world.spaces.create(Actor(owner.id), "Shared")
    await setup.world.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    invoice = await setup.rules.document_type(INVOICE)
    reminder_type = await setup.rules.document_type(REMINDER)
    saved = builders.field(
        "Erinnerung",
        FieldType.TEXT,
        assignment=Assignment.TEMPLATE,
        template="{{ resubmission_note | default: 'none' }}",
    )
    await setup.world.add(saved)
    looped = await setup.field(
        "Erinnerungen",
        "{% for item in related_list.rechnung %}{{ item.resubmission_note }}{% endfor %}",
        types=[reminder_type.id],
        data_type=FieldType.TEXT,
    )
    document = await setup.document(kind=invoice.id, space=shared.id)
    other = await setup.document(kind=reminder_type.id, space=shared.id)
    await setup.relate(other, document)
    day = setup.world.documents.today() + timedelta(days=7)
    await setup.world.documents.resubmit(Actor(owner.id), document.id, day, "Kündigung prüfen")
    await setup.settle()
    read = await setup.world.documents.get(Actor(reader.id), document.id)
    assert read.resubmission is not None  # the service hands it out; the REST layer drops it
    assert read.fields.get(saved.id) == "none"
    assert await setup.value(other, looped) is None


# --- the admins' actions ------------------------------------------------------------------------


async def test_a_new_template_field_is_computed_on_the_documents_there_are(
    setup: Setup,
) -> None:
    gross = await setup.field("Brutto")
    documents = [await setup.document(fields={gross.id: Decimal(n)}) for n in (1, 2)]
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    await setup.settle()
    assert [await setup.value(item, double) for item in documents] == [Decimal(2), Decimal(4)]
    # Changed meanwhile without Lekto computing it: the admins compute it anew.
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(documents[0].id)
        stored.fields.pop(double.id)
        await uow.documents.update(stored)
        await uow.commit()
    with pytest.raises(PermissionDeniedError):
        await setup.world.template_fields.recompute(Actor(setup.owner.id), double.id)
    assert await setup.world.template_fields.recompute(setup.admin, double.id) == 2
    await setup.settle()
    assert await setup.value(documents[0], double) == Decimal(2)
    with pytest.raises(ValidationError):
        await setup.world.template_fields.recompute(setup.admin, gross.id)


async def test_a_scope_sent_unchanged_computes_nothing_anew(setup: Setup) -> None:
    gross = await setup.field("Brutto")
    document = await setup.document(fields={gross.id: Decimal(1)})
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    await setup.settle()
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.fields.pop(double.id)
        await uow.documents.update(stored)
        await uow.commit()
    # Renamed, the whole field sent back as the web UI sends it: no job over its documents.
    await setup.world.master_data.change_field(
        setup.admin, double.id, name="Zweifach", document_type_ids=None
    )
    await setup.settle()
    assert await setup.value(document, double) is None
    # A scope that changes does compute it anew.
    other = await setup.world.master_data.create_document_type(setup.admin, "Rechnung")
    await setup.world.master_data.change_field(setup.admin, double.id, document_type_ids=[other.id])
    await setup.world.master_data.change_field(setup.admin, double.id, document_type_ids=None)
    await setup.settle()
    assert await setup.value(document, double) == Decimal(2)


async def test_a_type_that_takes_a_template_field_has_it_computed_on_its_documents(
    setup: Setup,
) -> None:
    data = setup.world.master_data
    invoice, reminder = [await setup.rules.document_type(name) for name in (INVOICE, REMINDER)]
    gross = await setup.field("Brutto")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}", types=[invoice.id])
    document = await setup.document(kind=reminder.id, fields={gross.id: Decimal(4)})
    await setup.settle()
    assert await setup.value(document, double) is None
    await data.assign_fields(setup.admin, reminder.id, {double.id: False})
    await setup.settle()
    assert await setup.value(document, double) == Decimal(8)
    # Only required from now on: nothing is computed anew.
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(document.id)
        stored.fields.pop(double.id)
        await uow.documents.update(stored)
        await uow.commit()
    await data.change_document_type(setup.admin, reminder.id, fields={double.id: True})
    await setup.settle()
    assert await setup.value(document, double) is None


async def test_a_type_takes_no_template_field_that_closes_a_cycle(setup: Setup) -> None:
    data = setup.world.master_data
    invoice, reminder = [await setup.rules.document_type(name) for name in (INVOICE, REMINDER)]
    total = await setup.field("Summe", types=[invoice.id])
    due = await setup.field("Offen", "{{ related.rechnung.field.summe }}", types=[reminder.id])
    # As long as no reminder has it, it reads none of its own values.
    await data.change_field(
        setup.admin,
        total.id,
        assignment=Assignment.TEMPLATE,
        template="{{ related.mahnung.field.summe }}",
    )
    with pytest.raises(ValidationError) as refused:
        await data.assign_fields(setup.admin, reminder.id, {due.id: False, total.id: False})
    assert refused.value.reason.code is ReasonCode.TEMPLATE_FIELDS_CYCLE
    async with setup.world.uow() as uow:
        assert (await uow.fields.get(total.id)).document_type_ids == frozenset({invoice.id})


async def test_switching_a_field_the_model_reads_counts_the_values_of_people(setup: Setup) -> None:
    """Also those they entered before the model looked again and left the field open."""
    created = await setup.world.master_data.create_field(
        setup.admin, "Notiz", FieldType.NUMBER, document_type_ids=None
    )
    assert created.assignment is Assignment.AUTO
    theirs, before, read = [await setup.document(fields={created.id: Decimal(1)}) for _ in "123"]
    await setup.change(theirs, notiz=Decimal(7))
    await setup.change(before, notiz=Decimal(7))
    async with setup.world.uow() as uow:
        for document, value in ((before, None), (read, "1")):
            key = field_key(created.id)
            check = sure(key, value) if value else unsure(key)
            looked = node_run(document, Node.FIELDS, {CHECKS: checks_to_json([check])}, why="")
            await uow.processing_log.append(replace(looked, run=2))
        await uow.commit()
    preview = await setup.world.template_fields.preview_switch(setup.admin, created.id, "{{ 1 }}")
    assert (preview.checked, preview.by_person) == (3, 2)


async def test_switching_to_a_template_says_what_changes_then_replaces_the_values(
    setup: Setup,
) -> None:
    gross = await setup.field("Brutto")
    note = await setup.field("Notiz")
    same = await setup.document(fields={gross.id: Decimal(5)})
    other = await setup.document(fields={gross.id: Decimal(5)})
    empty = await setup.document()
    for document, value in ((same, 10), (other, 3), (empty, 7)):
        await setup.change(document, notiz=Decimal(value))
    template = "{{ field.brutto | times: 2 }}"
    preview = await setup.world.template_fields.preview_switch(setup.admin, note.id, template)
    assert (preview.documents, preview.checked) == (3, 3)
    assert (preview.changed, preview.emptied, preview.by_person) == (1, 1, 3)
    with pytest.raises(ValidationError):
        await setup.world.template_fields.preview_switch(setup.admin, note.id, "{{ field.notiz }}")
    await setup.world.master_data.change_field(
        setup.admin, note.id, assignment=Assignment.TEMPLATE, template=template
    )
    await setup.settle()
    assert [await setup.value(item, note) for item in (same, other, empty)] == [
        Decimal(10),
        Decimal(10),
        None,
    ]
    # Back to a field set by hand: the values stay.
    await setup.world.master_data.change_field(setup.admin, note.id, assignment=Assignment.MANUAL)
    await setup.settle()
    assert await setup.value(other, note) == Decimal(10)


# --- master data --------------------------------------------------------------------------------


async def test_who_maintains_the_fields_counts_only_documents_within_their_reach(
    setup: Setup,
) -> None:
    clerk = await setup.world.user("clerk")
    await setup.world.roles.create(setup.admin, "Fields", [TokenRight.MANAGE_FIELDS], [clerk.id])
    gross = await setup.field("Brutto")
    note = await setup.field("Notiz")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    foreign = await setup.document(fields={gross.id: Decimal(1), note.id: Decimal(1)})
    own = await setup.document(owner=clerk, fields={gross.id: Decimal(2), note.id: Decimal(4)})
    template = "{{ field.brutto | times: 2 }}"
    service = setup.world.template_fields

    mine = await service.preview_switch(Actor(clerk.id), note.id, template)
    assert (mine.documents, mine.checked, mine.changed, mine.emptied) == (1, 1, 0, 0)
    every = await service.preview_switch(setup.admin, note.id, template)
    assert (every.documents, every.checked, every.changed) == (2, 2, 1)
    assert await service.recompute(Actor(clerk.id), double.id) == 1
    assert await service.recompute(setup.admin, double.id) == 2
    # The same in the trash, whose values are computed once the document comes back.
    for owner, document in ((setup.owner, foreign), (clerk, own)):
        await setup.world.documents.delete(Actor(owner.id), document.id)
    mine = await service.preview_switch(Actor(clerk.id), note.id, template)
    assert (mine.documents, mine.checked, mine.changed, mine.emptied) == (1, 1, 0, 0)


async def test_the_preview_computes_the_values_in_the_trash_too(setup: Setup) -> None:
    """A document that comes back from there has the template's value then."""
    note = await setup.field("Notiz")
    document = await setup.document()
    await setup.change(document, notiz=Decimal(7))
    await setup.world.documents.delete(Actor(setup.owner.id), document.id)
    preview = await setup.world.template_fields.preview_switch(setup.admin, note.id, "{{ 1 }}")
    assert (preview.documents, preview.checked) == (1, 1)
    assert (preview.changed, preview.by_person) == (1, 1)


async def test_a_field_a_rule_sets_is_not_switched_to_a_template(setup: Setup) -> None:
    note = await setup.field("Notiz")
    api = all_(cond(ConditionField.CHANNEL, Operator.IS, "api"))
    await setup.rules.global_rule(definition("Setzt", api, SetField(note.id, "1")))
    with pytest.raises(ConflictError) as refused:
        await setup.world.master_data.change_field(
            setup.admin, note.id, assignment=Assignment.TEMPLATE, template="{{ title }}"
        )
    assert refused.value.reason.code is ReasonCode.FIELD_SET_BY_RULES
    double = await setup.field("Doppelt", "{{ field.notiz | times: 2 }}")
    with pytest.raises(ValidationError) as saved:
        await setup.rules.global_rule(definition("Setzt auch", api, SetField(double.id, "1")))
    assert saved.value.reason.code is ReasonCode.FIELD_IS_TEMPLATE


async def test_renaming_rewrites_the_templates_and_what_they_read_stays(setup: Setup) -> None:
    invoice = await setup.rules.document_type(INVOICE)
    gross = await setup.field("Brutto")
    double = await setup.field(
        "Doppelt", "{{ field.brutto | times: 2 }}{{ related_list.rechnung | size }}"
    )
    await setup.world.master_data.change_field(setup.admin, gross.id, name="Bruttobetrag")
    await setup.world.master_data.change_document_type(setup.admin, invoice.id, name="Beleg")
    async with setup.world.uow() as uow:
        stored = await uow.fields.get(double.id)
    assert stored.template == "{{ field.bruttobetrag | times: 2 }}{{ related_list.beleg | size }}"
    with pytest.raises(ConflictError) as field_read:
        await setup.world.master_data.delete_field(setup.admin, gross.id)
    assert field_read.value.reason.code is ReasonCode.FIELD_USED_BY_TEMPLATE_FIELDS
    with pytest.raises(ConflictError) as type_read:
        await setup.world.master_data.delete_document_type(setup.admin, invoice.id)
    assert type_read.value.reason.code is ReasonCode.TYPE_USED_BY_TEMPLATE_FIELDS


async def test_a_template_field_goes_with_its_values(setup: Setup) -> None:
    gross = await setup.field("Brutto")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    document = await setup.document(fields={gross.id: Decimal(4)})
    await setup.settle()
    assert await setup.value(document, double) == Decimal(8)
    await setup.world.master_data.delete_field(setup.admin, double.id)
    assert await setup.value(document, double) is None
    with pytest.raises(ValidationError) as cycle:
        await setup.field("Kreis", "{{ field.kreis | plus: 1 }}")
    assert cycle.value.reason.code is ReasonCode.TEMPLATE_FIELDS_CYCLE


# --- the log ------------------------------------------------------------------------------------


async def computed(setup: Setup, document: Document) -> list[NodeRun]:
    """The document's log entries of computed template fields."""
    return [
        entry
        for entry in await setup.rules.log(document)
        if entry.result.model_version == TEMPLATE_FIELDS
    ]


async def test_intake_logs_every_template_field_it_computed(setup: Setup) -> None:
    invoice = await setup.rules.document_type(INVOICE)
    await setup.field("Brutto")
    named = await setup.field("Art", "{{ document_type }}", data_type=FieldType.TEXT)
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    document = await setup.rules.arrive(setup.owner, classify=Classifies(document_type=invoice.id))
    (entry,) = await computed(setup, document)
    assert entry.node is Node.FIELDS
    assert entry.result.input == {"cause": "intake"}
    # Empty ones too, with why.
    assert entry.result.output == {
        "values": {field_key(named.id): "Rechnung", field_key(double.id): None},
        "empty": {
            field_key(double.id): {
                "code": "template_field_missing",
                "params": {"field": "Doppelt", "value": "field.brutto"},
            }
        },
    }


async def test_a_change_and_what_follows_it_are_logged_with_why(setup: Setup) -> None:
    found = await related(setup)
    key = field_key(found.open.id)
    await setup.change(found.invoice, betrag=Decimal(80))
    await setup.settle()
    *_, last = await computed(setup, found.reminder)
    assert last.result.input == {"cause": "follow", "source": str(found.invoice.id)}
    assert last.result.output == {"values": {key: "80"}}
    # A person's change of an input: what they changed; nothing logged where nothing changed.
    gross = await setup.field("Brutto")
    double = await setup.field("Doppelt", "{{ field.brutto | times: 2 }}")
    document = await setup.document()
    await setup.settle()
    assert await computed(setup, document) == []
    await setup.change(document, brutto=Decimal(10))
    (entry,) = await computed(setup, document)
    assert entry.result.input == {"cause": "change", "changed": [field_key(gross.id)]}
    assert entry.result.output == {"values": {field_key(double.id): "20.0"}}


async def test_the_latest_computed_values_of_a_field_on_readable_documents(setup: Setup) -> None:
    found = await related(setup)
    owner = Actor(setup.owner.id)
    # Computed first as the new field's documents.
    values = await setup.world.template_fields.computed_values(owner, found.open.id)
    assert [(item.document.id, item.value, item.cause) for item in values] == [
        (found.reminder.id, "100", Cause.TEMPLATE)
    ]
    await setup.change(found.invoice, betrag=Decimal(80))
    await setup.settle()
    # Each document once, its latest.
    (latest,) = await setup.world.template_fields.computed_values(owner, found.open.id)
    assert (latest.value, latest.cause) == ("80", Cause.FOLLOW)
    assert latest.source is not None and latest.source.id == found.invoice.id
    stranger = Actor((await setup.world.user()).id)
    assert await setup.world.template_fields.computed_values(stranger, found.open.id) == ()
    # Computed anew by an admin.
    assert await setup.world.template_fields.recompute(setup.admin, found.open.id) == 1
    async with setup.world.uow() as uow:
        stored = await uow.documents.get(found.reminder.id)
        stored.fields.pop(found.open.id)
        await uow.documents.update(stored)
        await uow.commit()
    await setup.settle()
    (again,) = await setup.world.template_fields.computed_values(owner, found.open.id)
    assert (again.cause, again.value, again.source) == (Cause.RECOMPUTE, "80", None)
