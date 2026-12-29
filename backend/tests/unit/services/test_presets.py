"""Presets: export a thing with what it names, preview and import it, from a paste or the
catalog."""

import asyncio
import re
from datetime import timedelta

import pytest

from lekto.adapters.outbound.memory.presets import FakePresetSource
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.dates import End, Shift, Unit
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    PresetsUnavailableError,
    ValidationError,
)
from lekto.core.domain.fields import FieldType
from lekto.core.domain.filters import conditions_from_json
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.lenses import Grouping, Lens, LensChanges, LensFilter
from lekto.core.domain.master_data import Assignment, TagScope
from lekto.core.domain.presets import MAX_PRESET_BYTES, MAX_THINGS, PresetFile, PresetKind
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.retention_periods import RetentionPeriod
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import RuleScope
from lekto.core.domain.rules_json import definition_from_json
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role
from lekto.core.services._template_fields import RECOMPUTE_JOB
from lekto.core.services.lenses import LensService
from lekto.core.services.master_data import MASTER_DATA_LOCK
from lekto.core.services.presets import (
    CATALOG_FOR,
    Decision,
    PresetStatus,
    PresetTarget,
    Source,
)
from lekto.core.services.retention import SOURCE_JOB
from tests import builders
from tests.unit.services.support import World

UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


async def _invoice(world: World, admin: Actor) -> None:
    """A type with a group, a title pattern, a period from a date field and three fields."""
    data = world.master_data
    money = await data.create_tag(admin, "Money", scope=TagScope.DOCUMENT_TYPE)
    invoice = await data.create_document_type(
        admin, "Invoice", description="A bill", group_ids=[money.id], icon="receipt"
    )
    due = await data.create_field(
        admin, "Due", FieldType.DATE, document_type_ids=[invoice.id], description="Pay by"
    )
    await data.create_field(
        admin,
        "Amount",
        FieldType.AMOUNT,
        document_type_ids=[invoice.id],
        required_document_type_ids=[invoice.id],
    )
    await data.create_field(admin, "Number", FieldType.TEXT, document_type_ids=[invoice.id])
    await data.change_document_type(
        admin,
        invoice.id,
        title_pattern="{{ contact }} invoice {{ field.number }}",
        retention=RetentionPeriod(
            DateTrigger(
                base=DateBase.FIELD, field_id=due.id, shift=Shift(10, Unit.YEARS), end_of=End.YEAR
            )
        ),
    )


async def test_a_type_exported_with_its_fields_comes_out_the_same_elsewhere(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    await _invoice(world, admin)
    invoice = next(
        t for t in await world.master_data.list_document_types(admin) if t.name == "Invoice"
    )
    text = await world.presets.export(admin, PresetKind.DOCUMENT_TYPE, invoice.id)
    assert not UUID_TEXT.search(text), text
    assert "Money" in text and "Due" in text and "{{ contact }} invoice" in text

    other = World()
    other_admin = Actor((await other.user(role=Role.ADMIN)).id)
    plan = await other.presets.preview(other_admin, Source(yaml=text))
    assert {(thing.kind, thing.name, thing.status) for thing in plan.things} == {
        (PresetKind.DOCUMENT_TYPE, "Invoice", PresetStatus.NEW),
        (PresetKind.DOCUMENT_TYPE_GROUP, "Money", PresetStatus.NEW),
        (PresetKind.FIELD, "Due", PresetStatus.NEW),
        (PresetKind.FIELD, "Amount", PresetStatus.NEW),
        (PresetKind.FIELD, "Number", PresetStatus.NEW),
    }
    assert all(thing.refused is None for thing in plan.things), plan.things
    result = await other.presets.import_(other_admin, Source(yaml=text))
    assert {thing.action for thing in result.things} == {"created"}

    copied = next(
        t for t in await other.master_data.list_document_types(other_admin) if t.name == "Invoice"
    )
    again = await other.presets.export(other_admin, PresetKind.DOCUMENT_TYPE, copied.id)
    assert again == text
    plan = await other.presets.preview(other_admin, Source(yaml=text))
    assert {thing.status for thing in plan.things} == {PresetStatus.SAME}


async def _type_names(world: World, admin: Actor) -> dict[str, object]:
    return {item.name: item for item in await world.master_data.list_document_types(admin)}


async def test_the_preview_tells_what_differs_and_nothing_is_overwritten_unasked(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    data = world.master_data
    house = await data.create_tag(admin, "House", scope=TagScope.DOCUMENT_TYPE)
    await data.create_document_type(admin, "Invoice", description="Ours", group_ids=[house.id])
    text = """
document_types:
  - name: Invoice
    description: A bill
    groups: [Money]
  - name: Receipt
tags:
  - name: Money
    scope: document_type
"""
    plan = await world.presets.preview(admin, Source(yaml=text))
    found = {thing.name: thing for thing in plan.things}
    assert found["Invoice"].status is PresetStatus.DIFFERENT
    assert found["Invoice"].differences == ("description", "groups")
    assert found["Invoice"].target is PresetTarget.EXISTING
    assert found["Receipt"].status is PresetStatus.NEW
    assert found["Money"].status is PresetStatus.NEW
    here = found["Invoice"].here
    assert here is not None
    assert (here["description"], here["groups"]) == ("Ours", ["House"])
    assert found["Receipt"].here is None
    # Who may not change it sees nothing of the one here.
    reader = Actor((await world.user()).id)
    seen = await world.presets.preview(reader, Source(yaml=text))
    assert [thing.here for thing in seen.things] == [None, None, None]

    await world.presets.import_(admin, Source(yaml=text))
    types = await _type_names(world, admin)
    assert types["Invoice"].description == "Ours"  # type: ignore[attr-defined]
    assert "Receipt" in types

    overwrite = Decision(PresetKind.DOCUMENT_TYPE, "Invoice", PresetTarget.EXISTING, overwrite=True)
    result = await world.presets.import_(admin, Source(yaml=text), [overwrite])
    assert ("Invoice", "changed") in {(thing.name, thing.action) for thing in result.things}
    invoice = (await _type_names(world, admin))["Invoice"]
    money = await world.master_data.list_tags(admin, TagScope.DOCUMENT_TYPE)
    assert invoice.description == "A bill"  # type: ignore[attr-defined]
    assert invoice.group_ids == {tag.id for tag in money}  # type: ignore[attr-defined]
    plan = await world.presets.preview(admin, Source(yaml=text))
    assert {thing.status for thing in plan.things} == {PresetStatus.SAME}


async def test_what_cannot_be_read_is_left_out_with_its_reason_and_the_rest_taken(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    text = """
document_types:
  - name: Invoice
    description: A bill
    colour: red
    icon: 5
  - description: no name
furniture:
  - name: Chair
"""
    plan = await world.presets.preview(admin, Source(yaml=text))
    (invoice,) = plan.things
    assert [(item.setting, item.reason.code) for item in invoice.skipped] == [
        ("colour", ReasonCode.PRESET_SETTING_UNKNOWN),
        ("icon", ReasonCode.PRESET_SETTING_UNREADABLE),
    ]
    assert invoice.skipped[0].reason.params["line"] == 5  # the line of the setting
    assert [note.reason.code for note in plan.notes] == [
        ReasonCode.PRESET_NAME_MISSING,
        ReasonCode.PRESET_SECTION_UNKNOWN,
    ]
    await world.presets.import_(admin, Source(yaml=text))
    types = await _type_names(world, admin)
    assert types["Invoice"].description == "A bill"  # type: ignore[attr-defined]


RULE = """
rules:
  - name: Tax notice
    triggers: [ingest]
    conditions:
      all:
        - field: contact
          op: is
          value: Tax office
    actions:
      - type: add_tags
        tags: [Taxes]
tags:
  - name: Taxes
"""


async def test_a_rule_naming_a_contact_not_assigned_is_not_taken(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    plan = await world.presets.preview(admin, Source(yaml=RULE))
    rule = next(thing for thing in plan.things if thing.kind is PresetKind.RULE)
    assert rule.refused is not None
    assert rule.refused.code is ReasonCode.PRESET_UNASSIGNED
    assert rule.refused.params == {"kind": "contact", "name": "Tax office"}
    (contact,) = plan.references
    assert (contact.kind, contact.name, contact.target) == (PresetKind.CONTACT, "Tax office", None)
    result = await world.presets.import_(admin, Source(yaml=RULE))
    assert [thing.name for thing in result.refused] == ["Tax notice"]
    assert [thing.name for thing in result.things] == ["Taxes"]

    office = await world.master_data.create_contact(admin, "Finanzamt Musterstadt")
    assign = Decision(PresetKind.CONTACT, "Tax office", PresetTarget.MAP, id=office.id)
    off = Decision(PresetKind.RULE, "Tax notice", PresetTarget.CREATE, enabled=False)
    result = await world.presets.import_(admin, Source(yaml=RULE), [assign, off])
    assert [
        (thing.name, thing.action) for thing in result.things if thing.kind is PresetKind.RULE
    ] == [("Tax notice", "created")]
    rules = await world.rules.list_rules(admin)
    (made,) = [rule for rule in rules if rule.definition.name == "Tax notice"]
    assert not made.enabled
    condition = made.definition.all_conditions()[0]
    assert condition.value == str(office.id)


SPACE_RULE = """
rules:
  - name: Office mail
    scope: space
    space: Office
    conditions:
      all:
        - field: text
          op: matches
          value: Rechnung
    actions:
      - type: add_tags
        tags: [Taxes]
"""


async def test_a_rule_of_a_space_the_caller_only_reads_is_not_taken(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    user = Actor((await world.user()).id)
    await world.master_data.create_tag(admin, "Taxes")
    members = {admin.id: SpaceRole.EDIT, user.id: SpaceRole.READ}
    office = await world.spaces.create(admin, "Office", members=members)
    to_office = Decision(PresetKind.SPACE, "Office", PresetTarget.MAP, id=office.id)
    result = await world.presets.import_(user, Source(yaml=SPACE_RULE), [to_office])
    (refused,) = result.refused
    assert refused.refused is not None
    assert refused.refused.code is ReasonCode.EDITORS_ONLY
    assert result.things == ()

    own = await world.spaces.create(user, "Own")
    to_own = Decision(PresetKind.SPACE, "Office", PresetTarget.MAP, id=own.id)
    result = await world.presets.import_(user, Source(yaml=SPACE_RULE), [to_own])
    assert [(thing.name, thing.action) for thing in result.things] == [("Office mail", "created")]
    (made,) = await world.rules.list_rules(user)
    assert made.space_id == own.id


async def test_a_rule_with_a_date_comes_out_the_same_and_its_contact_by_name(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    data = world.master_data
    due = await data.create_field(admin, "Due", FieldType.DATE)
    office = await data.create_contact(admin, "Tax office")
    definition = definition_from_json(
        {
            "name": "Remind",
            "triggers": ["date"],
            "date": {
                "base": "field",
                "field_id": str(due.id),
                "shift": {"count": -3, "unit": "days"},
            },
            "conditions": {"all": [{"field": "contact", "op": "is", "value": str(office.id)}]},
            "actions": [{"type": "force_review", "reason": "due soon"}],
        }
    )
    rule = await world.rules.create(admin, RuleScope.GLOBAL, definition)
    text = await world.presets.export(admin, PresetKind.RULE, rule.id)
    assert not UUID_TEXT.search(text), text
    assert "value: Tax office" in text and "field: Due" in text

    other = World()
    other_admin = Actor((await other.user(role=Role.ADMIN)).id)
    await other.master_data.create_contact(other_admin, "Tax office")
    result = await other.presets.import_(other_admin, Source(yaml=text))
    assert {thing.name for thing in result.things} == {"Remind", "Due"}
    (copied,) = [
        r for r in await other.rules.list_rules(other_admin) if r.definition.name == "Remind"
    ]
    assert copied.enabled
    assert await other.presets.export(other_admin, PresetKind.RULE, copied.id) == text


async def test_a_webhook_is_made_of_its_template_with_a_url_and_never_exported_with_it(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    hooks = world.presets
    made = await world.webhooks.create(
        admin,
        name="Notify",
        url="https://ntfy.example.org/lekto",
        event_types=["document.received"],
        headers=[("Authorization", "Bearer secret-value")],
    )
    text = await hooks.export(admin, PresetKind.WEBHOOK, made.webhook.id)
    assert "example.org" not in text and "secret-value" not in text and "whsec_" not in text
    assert "Authorization" in text

    other = World()
    other_admin = Actor((await other.user(role=Role.ADMIN)).id)
    plan = await other.presets.preview(other_admin, Source(yaml=text))
    (webhook,) = plan.things
    assert webhook.refused is not None
    assert webhook.refused.code is ReasonCode.PRESET_WEBHOOK_URL_MISSING
    decision = Decision(
        PresetKind.WEBHOOK,
        "Notify",
        PresetTarget.CREATE,
        url="https://hooks.example.net/in",
        headers={"Authorization": "Bearer other"},
    )
    result = await other.presets.import_(other_admin, Source(yaml=text), [decision])
    assert set(result.secrets) == {"Notify"}
    (copied,) = await other.webhooks.list_webhooks(other_admin)
    assert copied.url == "https://hooks.example.net/in"
    assert copied.header_names == ("Authorization",)


async def test_who_may_not_make_master_data_imports_a_lens_of_their_own(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    user = Actor((await world.user()).id)
    await world.master_data.create_field(admin, "Due", FieldType.DATE)
    text = """
document_types:
  - name: Invoice
lenses:
  - name: To pay
    filter:
      document_types: [Invoice]
    due_field: Due
    grouping: due
  - name: Due ones
    due_field: Due
"""
    plan = await world.presets.preview(user, Source(yaml=text))
    found = {thing.name: thing for thing in plan.things}
    assert found["Invoice"].refused is not None
    assert found["Invoice"].refused.code is ReasonCode.RIGHT_MISSING
    assert found["To pay"].refused is not None
    assert found["To pay"].refused.code is ReasonCode.PRESET_UNASSIGNED
    assert found["Due ones"].refused is None
    result = await world.presets.import_(user, Source(yaml=text))
    assert [thing.name for thing in result.things] == ["Due ones"]
    (lens,) = await world.lenses.list_lenses(user)
    assert lens.grouping is Grouping.NONE and lens.due_field_id is not None


FITTING = """
document_types:
  - name: Invoice
  - name: Letter
fields:
  - {name: Note, data_type: text}
"""
"""Things an import takes, beside one it does not."""


@pytest.mark.parametrize(
    ("yaml", "problem"),
    [
        ("fields:\n  - {name: Wrong, data_type: choice}", ReasonCode.CHOICE_NEEDS_CHOICES),
        (
            "fields:\n  - {name: Wrong, data_type: text, choices: [a]}",
            ReasonCode.ONLY_CHOICE_FIELDS_CHOICES,
        ),
        ("fields:\n  - {name: Wrong}", ReasonCode.INPUT_MISSING),
        ("fields:\n  - {name: Wrong, data_type: txet}", ReasonCode.INPUT_MISSING),
        (
            "fields:\n  - {name: Wrong, data_type: text, assignment: template}",
            ReasonCode.TEMPLATE_FIELD_NEEDS_TEMPLATE,
        ),
        (
            "fields:\n"
            "  - {name: Wrong, data_type: text, assignment: manual, template: '{{ title }}'}",
            ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS,
        ),
        (
            "fields:\n"
            "  - {name: Wrong, data_type: text, document_types: [Invoice], required: true}",
            ReasonCode.FIELD_TYPED_REQUIRED,
        ),
        (
            "fields:\n  - {name: Wrong, data_type: text, required_document_types: [Invoice]}",
            ReasonCode.FIELD_GLOBAL_REQUIRED,
        ),
        ("fields:\n  - {name: note!, data_type: text}", ReasonCode.FIELD_KEY_TAKEN),
        ("tags:\n  - {name: Wrong, parent: Wrong}", ReasonCode.TAG_OWN_PARENT),
        ("lenses:\n  - {name: Wrong, sort: relevance}", ReasonCode.ERROR),
        (
            "lenses:\n  - {name: Wrong, grouping: due, due_field: Note}",
            ReasonCode.DUE_FIELD_NOT_DATE,
        ),
        (
            "rules:\n  - name: Wrong\n"
            "    conditions: {all: [{field: text, op: matches, value: Rechnung}]}\n"
            "    actions: [{type: set_title, template: '{{ nonsense }}'}]",
            ReasonCode.TEMPLATE_UNKNOWN_VALUE_AT,
        ),
        ("webhooks:\n  - {name: Wrong, body: template}", ReasonCode.ERROR),
    ],
)
async def test_a_thing_that_cannot_be_saved_is_refused_and_the_rest_taken(
    world: World, yaml: str, problem: ReasonCode
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    section, entry = yaml.split("\n", 1)
    text = FITTING + entry if section == "fields:" else f"{FITTING}{section}\n{entry}"
    decisions = [
        Decision(PresetKind.WEBHOOK, "Wrong", PresetTarget.CREATE, url="https://example.org/in")
    ]
    if section != "webhooks:":
        decisions = []
    plan = await world.presets.preview(admin, Source(yaml=text), decisions)
    (refused,) = [thing for thing in plan.things if thing.refused is not None]
    assert refused.refused is not None
    assert refused.refused.code is ReasonCode.PRESET_REFUSED
    params = refused.refused.params
    assert (params["name"], params["line"]) == (refused.name, refused.line)
    told = params["problem"]
    assert isinstance(told, dict)
    assert told["code"] == problem.value, told
    assert await world.master_data.list_fields(admin) == []  # a preview keeps nothing

    result = await world.presets.import_(admin, Source(yaml=text), decisions)
    assert [(thing.name, thing.refused) for thing in result.refused] == [
        (refused.name, refused.refused)
    ]
    assert {thing.name for thing in result.things} == {"Invoice", "Letter", "Note"}
    assert [item.name for item in await world.master_data.list_fields(admin)] == ["Note"]


async def test_what_needs_a_refused_thing_is_refused_with_it(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    text = """
tags:
  - {name: Above, parent: Below}
  - {name: Below, parent: Above}
  - {name: Under, parent: Below}
  - {name: Free}
fields:
  - {name: State, data_type: choice}
lenses:
  - {name: By state, card_fields: [State]}
"""
    plan = await world.presets.preview(admin, Source(yaml=text))
    refused = {thing.name: thing.refused for thing in plan.things}
    assert {name: reason and reason.code for name, reason in refused.items()} == {
        "Above": ReasonCode.PRESET_REFUSED,
        "Below": ReasonCode.PRESET_REFUSED,
        "Under": ReasonCode.PRESET_UNASSIGNED,
        "Free": None,
        "State": ReasonCode.PRESET_REFUSED,
        "By state": ReasonCode.PRESET_UNASSIGNED,
    }
    assert refused["Above"] is not None and refused["Above"].text == (
        "line 3: the document tag 'Above' cannot be taken: 'Above' cannot go under 'Below', "
        "which is below it"
    )
    result = await world.presets.import_(admin, Source(yaml=text))
    assert [thing.name for thing in result.things] == ["Free"]


async def test_tags_of_one_name_in_two_kinds_are_no_loop(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    text = """
tags:
  - {name: House, parent: Money}
  - {name: Money}
  - {name: Money, scope: topic, parent: House}
  - {name: House, scope: topic}
"""
    result = await world.presets.import_(admin, Source(yaml=text))
    assert (len(result.things), result.refused) == (4, ())


async def test_what_cannot_be_saved_is_taken_once_its_settings_are_mended(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    source = Source(
        yaml="""
fields:
  - {name: State, data_type: choice}
lenses:
  - {name: By state, card_fields: [State]}
"""
    )
    state, _ = (await world.presets.preview(admin, source)).things
    assert state.refused is not None and state.refused.code is ReasonCode.PRESET_REFUSED
    problem = state.refused.params["problem"]
    assert isinstance(problem, dict) and problem["code"] == "choice_needs_choices"

    settings: JsonObject = {**state.settings, "choices": ["open", "paid"]}
    mended = Decision(PresetKind.FIELD, "State", PresetTarget.CREATE, settings=settings)
    plan = await world.presets.preview(admin, source, [mended])
    assert [thing.refused for thing in plan.things] == [None, None]
    result = await world.presets.import_(admin, source, [mended])
    assert ([thing.name for thing in result.things], result.refused) == (["State", "By state"], ())
    (field,) = await world.master_data.list_fields(admin)
    assert list(field.choices) == ["open", "paid"]


async def test_one_here_stays_as_it_is_if_the_overwrite_cannot_be_saved(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    invoice = await world.master_data.create_document_type(admin, "Invoice")
    await world.master_data.create_field(
        admin, "State", FieldType.CHOICE, choices=["open"], document_type_ids=[invoice.id]
    )
    text = """
fields:
  - name: State
    description: Where it stands
    choices: [paid]
    required: true
lenses:
  - {name: By state, card_fields: [State]}
"""
    overwrite = Decision(PresetKind.FIELD, "State", PresetTarget.EXISTING, overwrite=True)
    plan = await world.presets.preview(admin, Source(yaml=text), [overwrite])
    state, lens = plan.things
    assert state.refused is not None and state.refused.code is ReasonCode.PRESET_REFUSED
    assert lens.refused is None  # the field here serves it
    result = await world.presets.import_(admin, Source(yaml=text), [overwrite])
    assert [thing.name for thing in result.things] == ["By state"]
    (field,) = await world.master_data.list_fields(admin)
    assert (field.description, list(field.choices), field.required) == (None, ["open"], False)


async def test_an_overwrite_with_a_template_makes_the_field_a_computed_one(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    await world.master_data.create_field(admin, "Line", FieldType.TEXT)
    text = "fields:\n  - {name: Line, template: '{{ title }}'}\n"
    overwrite = Decision(PresetKind.FIELD, "Line", PresetTarget.EXISTING, overwrite=True)
    await world.presets.import_(admin, Source(yaml=text), [overwrite])
    (field,) = await world.master_data.list_fields(admin)
    assert (field.assignment, field.template) == (Assignment.TEMPLATE, "{{ title }}")


async def test_a_template_field_comes_out_the_same_and_an_overwrite_computes_it_anew(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    line = await world.master_data.create_field(
        admin, "Line", FieldType.TEXT, assignment=Assignment.TEMPLATE, template="{{ title }}"
    )
    text = await world.presets.export(admin, PresetKind.FIELD, line.id)

    other = World()
    other_admin = Actor((await other.user(role=Role.ADMIN)).id)
    await other.presets.import_(other_admin, Source(yaml=text))
    (copied,) = await other.master_data.list_fields(other_admin)
    assert await other.presets.export(other_admin, PresetKind.FIELD, copied.id) == text

    await builders.drain(world.template_fields)
    changed = Source(yaml=text.replace("{{ title }}", "No. {{ title }}"))
    overwrite = Decision(PresetKind.FIELD, "Line", PresetTarget.EXISTING, overwrite=True)
    await world.presets.preview(admin, changed, [overwrite])
    await world.presets.import_(admin, changed)
    assert world.jobs_of(RECOMPUTE_JOB, status=JobStatus.QUEUED) == []
    await world.presets.import_(admin, changed, [overwrite])
    (field,) = await world.master_data.list_fields(admin)
    assert field.template == "No. {{ title }}"
    assert len(world.jobs_of(RECOMPUTE_JOB, status=JobStatus.QUEUED)) == 1


async def test_an_overwritten_period_computes_the_dates_of_its_documents_anew(
    world: World,
) -> None:
    def kept(years: int) -> RetentionPeriod:
        return RetentionPeriod(
            DateTrigger(base=DateBase.DOCUMENT_DATE, shift=Shift(years, Unit.YEARS))
        )

    admin = Actor((await world.user(role=Role.ADMIN)).id)
    invoice = await world.master_data.create_document_type(admin, "Invoice", retention=kept(2))
    source = Source(yaml=await world.presets.export(admin, PresetKind.DOCUMENT_TYPE, invoice.id))
    await world.master_data.change_document_type(admin, invoice.id, retention=kept(10))
    await builders.drain(world.retention)
    overwrite = Decision(PresetKind.DOCUMENT_TYPE, "Invoice", PresetTarget.EXISTING, overwrite=True)
    await world.presets.preview(admin, source, [overwrite])
    await world.presets.import_(admin, source)
    assert world.jobs_of(SOURCE_JOB, status=JobStatus.QUEUED) == []
    await world.presets.import_(admin, source, [overwrite])
    (changed,) = await world.master_data.list_document_types(admin)
    assert changed.retention == kept(2)
    assert len(world.jobs_of(SOURCE_JOB, status=JobStatus.QUEUED)) == 1


async def test_a_field_created_for_a_reference_says_what_it_misses(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    text = "lenses:\n  - {name: By state, card_fields: [State]}\n"
    create = Decision(PresetKind.FIELD, "State", PresetTarget.CREATE)
    plan = await world.presets.preview(admin, Source(yaml=text), [create])
    (state,) = [thing for thing in plan.things if thing.kind is PresetKind.FIELD]
    assert state.refused == because(ReasonCode.INPUT_MISSING).about("data_type")  # in no line
    create = Decision(
        PresetKind.FIELD, "State", PresetTarget.CREATE, settings={"data_type": "text"}
    )
    plan = await world.presets.preview(admin, Source(yaml=text), [create])
    assert [thing.refused for thing in plan.things] == [None, None]


async def test_a_webhook_without_events_is_for_rules_and_one_without_a_target_refused(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    source = Source(yaml="webhooks:\n  - {name: Notify}\n")

    def to(url: str) -> list[Decision]:
        return [Decision(PresetKind.WEBHOOK, "Notify", PresetTarget.CREATE, url=url)]

    (webhook,) = (await world.presets.preview(admin, source, to("ntfy"))).things
    assert webhook.refused is not None
    assert webhook.refused.code is ReasonCode.PRESET_REFUSED
    await world.presets.import_(admin, source, to("https://ntfy.example.org/lekto"))
    (made,) = await world.webhooks.list_webhooks(admin)
    assert made.event_types == frozenset()


async def test_an_import_goes_on_after_a_write_that_breaks_a_constraint(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such a write ends the transaction: the import is done anew without the thing."""
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    create = LensService.create

    async def twice(self: LensService, actor: Actor, name: str, changes: LensChanges) -> Lens:
        lens = await create(self, actor, name, changes)
        if name == "Twice":
            async with self._uow() as uow:
                await uow.lenses.add(lens)
        return lens

    monkeypatch.setattr(LensService, "create", twice)
    text = "lenses:\n  - {name: One}\n  - {name: Twice}\n  - {name: Other}\n"
    result = await world.presets.import_(admin, Source(yaml=text))
    assert [thing.name for thing in result.refused] == ["Twice"]
    assert [lens.name for lens in await world.lenses.list_lenses(admin)] == ["One", "Other"]


async def test_an_import_another_change_interferes_with_leaves_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)

    async def interfered(*_: object) -> Lens:
        raise ConcurrencyError("a concurrent change interfered; try again")

    monkeypatch.setattr(LensService, "create", interfered)
    text = "document_types:\n  - name: Invoice\nlenses:\n  - name: Invoices\n"
    with pytest.raises(ConcurrencyError):
        await world.presets.import_(admin, Source(yaml=text))
    assert await world.master_data.list_document_types(admin) == []


async def test_an_import_and_a_proposal_of_a_name_wait_for_the_same_lock(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    document = builders.run_pipeline(builders.document(admin, await world.personal_space(admin)))
    await world.add(document)
    text = """
document_types:
  - name: Invoice
"""
    async with world.uow() as holder:
        await holder.lock(MASTER_DATA_LOCK)
        bringing = asyncio.ensure_future(world.presets.import_(Actor(admin.id), Source(yaml=text)))
        proposing = asyncio.ensure_future(
            world.proposals.propose(
                Actor(admin.id), document.id, ProposalKind.DOCUMENT_TYPE, "Invoice"
            )
        )
        done, _ = await asyncio.wait([bringing, proposing], timeout=0.05)
        assert not done

    await bringing
    with pytest.raises(ConflictError):  # the type is there: nothing left to propose
        await proposing
    assert await world.proposals.list_proposals(Actor(admin.id)) == []


async def test_a_preset_too_large_or_with_too_many_things_is_refused(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    with pytest.raises(ValidationError) as large:
        await world.presets.preview(admin, Source(yaml="#" * (MAX_PRESET_BYTES + 1)))
    assert large.value.reason.code is ReasonCode.PRESET_TOO_LARGE
    many = "tags:\n" + "".join(f"  - name: T{index}\n" for index in range(MAX_THINGS + 1))
    with pytest.raises(ValidationError) as count:
        await world.presets.preview(admin, Source(yaml=many))
    assert count.value.reason.code is ReasonCode.PRESET_TOO_MANY
    with pytest.raises(ValidationError) as unreadable:
        await world.presets.preview(admin, Source(yaml="tags: [\n"))
    assert unreadable.value.reason.code is ReasonCode.PRESET_YAML_UNREADABLE


async def test_the_catalog_lists_the_presets_read_once_an_hour(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    with pytest.raises(PresetsUnavailableError) as off:
        await world.wired(preset_source=None).presets.catalog(admin)
    assert off.value.reason.code is ReasonCode.PRESET_SOURCE_OFF

    described = RULE.replace(
        "  - name: Tax notice\n", "  - name: Tax notice\n    description: Tags it\n"
    )
    source = FakePresetSource(
        [
            PresetFile("rules/en/tax-notice.yaml", described),
            PresetFile("document-types/en/receipt.yaml", "document_types:\n  - name: Receipt\n"),
            PresetFile("broken/en/x.yaml", "tags: [\n"),
        ]
    )
    service = world.wired(preset_source=source).presets
    entries = await service.catalog(admin)
    assert [(entry.path, entry.kind, entry.name) for entry in entries] == [
        ("document-types/en/receipt.yaml", PresetKind.DOCUMENT_TYPE, "Receipt"),
        ("rules/en/tax-notice.yaml", PresetKind.RULE, "Tax notice"),
    ]
    rule = entries[1]
    assert (rule.language, rule.description) == ("en", "Tags it")
    assert [(need.kind, need.name) for need in rule.things] == [
        (PresetKind.RULE, "Tax notice"),
        (PresetKind.TAG, "Taxes"),
    ]
    assert [(need.kind, need.name) for need in rule.placeholders] == [
        (PresetKind.CONTACT, "Tax office")
    ]
    plan = await service.preview(admin, Source(paths=("document-types/en/receipt.yaml",)))
    assert [thing.name for thing in plan.things] == ["Receipt"]
    assert source.asked == 1
    with pytest.raises(ValidationError) as unknown:
        await service.preview(admin, Source(paths=("nothing.yaml",)))
    assert unknown.value.reason.code is ReasonCode.PRESET_NOT_FOUND

    source.error = "GitHub answered 502"
    world.clock.advance(CATALOG_FOR + timedelta(minutes=1))
    with pytest.raises(PresetsUnavailableError) as unreachable:
        await service.catalog(admin)
    assert unreachable.value.reason.code is ReasonCode.PRESET_SOURCE_UNREACHABLE


async def test_a_tag_tree_with_a_period_and_a_lens_on_a_lens_come_out_the_same(
    world: World,
) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    data = world.master_data
    top = await data.create_tag(
        admin,
        "Warranty",
        retention=RetentionPeriod(
            DateTrigger(base=DateBase.DOCUMENT_DATE, shift=Shift(2, Unit.YEARS))
        ),
    )
    child = await data.create_tag(
        admin, "Electronics", parent_id=top.id, assignment=Assignment.MANUAL
    )
    text = await world.presets.export(admin, PresetKind.TAG, child.id)
    other = World()
    other_admin = Actor((await other.user(role=Role.ADMIN)).id)
    await other.presets.import_(other_admin, Source(yaml=text))
    tags = {tag.name: tag for tag in await other.master_data.list_tags(other_admin)}
    assert tags["Electronics"].parent_id == tags["Warranty"].id
    assert await other.presets.export(other_admin, PresetKind.TAG, tags["Electronics"].id) == text

    base = await world.lenses.create(
        admin, "Warranty ones", LensChanges(filter=LensFilter(tag_ids=(top.id,)))
    )
    outer = await world.lenses.create(
        admin,
        "Others",
        LensChanges(
            filter=LensFilter(
                conditions=conditions_from_json(
                    {"all": [{"field": "lens", "op": "is_not", "value": str(base.id)}]}
                )
            ),
            grouping=Grouping.MONTH,
        ),
    )
    text = await world.presets.export(admin, PresetKind.LENS, outer.id)
    assert not UUID_TEXT.search(text), text
    other_user = Actor((await other.user()).id)
    plan = await other.presets.preview(other_user, Source(yaml=text))
    found = {thing.name: thing for thing in plan.things}
    assert found["Warranty"].refused is None  # here already, only named
    assert found["Warranty"].status is PresetStatus.SAME
    result = await other.presets.import_(other_user, Source(yaml=text))
    assert {(thing.name, thing.action) for thing in result.things} == {
        ("Warranty", "kept"),
        ("Warranty ones", "created"),
        ("Others", "created"),
    }
    copied = {lens.name: lens for lens in await other.lenses.list_lenses(other_user)}
    assert await other.presets.export(other_user, PresetKind.LENS, copied["Others"].id) == text


TITLED = """
document_types:
  - name: Invoice
    title_pattern: "{{ contact }} - {{ field.invoice_number }}"
"""


async def test_a_field_a_template_writes_is_needed_like_one_named(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    plan = await world.presets.preview(admin, Source(yaml=TITLED))
    (invoice,) = plan.things
    assert invoice.refused is not None
    assert (invoice.refused.code, invoice.refused.params) == (
        ReasonCode.PRESET_UNASSIGNED,
        {"kind": "field", "name": "invoice_number"},
    )
    held = TITLED + "fields:\n  - name: Invoice number\n    data_type: text\n"
    plan = await world.presets.preview(admin, Source(yaml=held))
    assert [(thing.name, thing.refused) for thing in plan.things] == [
        ("Invoice", None),
        ("Invoice number", None),
    ]
    assert [(need.kind, need.name) for need in plan.things[0].needs] == [
        (PresetKind.FIELD, "Invoice number")
    ]

    # A field here of that key serves too, by its name here.
    await world.master_data.create_field(admin, "Invoice Number", FieldType.TEXT)
    result = await world.presets.import_(admin, Source(yaml=TITLED))
    assert [(thing.name, thing.action) for thing in result.things] == [("Invoice", "created")]
    (made,) = await world.master_data.list_document_types(admin)
    assert made.title_pattern == "{{ contact }} - {{ field.invoice_number }}"


async def test_a_template_that_is_none_is_left_out(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    broken = "document_types:\n  - name: Invoice\n    title_pattern: '{{ contact | }}'\n"
    plan = await world.presets.preview(admin, Source(yaml=broken))
    (invoice,) = plan.things
    assert invoice.refused is None
    assert [(item.setting, item.reason.code) for item in invoice.skipped] == [
        ("title_pattern", ReasonCode.PRESET_SETTING_UNREADABLE)
    ]
    rule = RULE.replace(
        "        tags: [Taxes]\n",
        "        tags: [Taxes]\n      - type: set_title\n        template: '{% if contact %}'\n",
    )
    plan = await world.presets.preview(admin, Source(yaml=rule))
    (refused,) = [thing for thing in plan.things if thing.kind is PresetKind.RULE]
    assert refused.refused is not None
    assert refused.refused.code is ReasonCode.PRESET_UNREADABLE


async def test_a_type_exported_brings_the_fields_its_title_pattern_writes(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    data = world.master_data
    invoice = await data.create_document_type(admin, "Invoice")
    await data.create_field(admin, "Invoice number", FieldType.TEXT, document_type_ids=[invoice.id])
    await data.change_document_type(
        admin, invoice.id, title_pattern="{{ contact }} {{ field.invoice_number }}"
    )
    text = await world.presets.export(admin, PresetKind.DOCUMENT_TYPE, invoice.id, fields=False)
    assert "name: Invoice number" in text


async def test_a_new_tag_with_a_retention_needs_the_right_to_maintain_tags(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    tax = await world.master_data.create_tag(admin, "Tax", retention=RetentionPeriod())
    plain = await world.master_data.create_tag(admin, "Plain")
    taxed = await world.presets.export(admin, PresetKind.TAG, tax.id)
    untaxed = await world.presets.export(admin, PresetKind.TAG, plain.id)

    other = World()
    other_admin = await other.user(role=Role.ADMIN)
    creator = await other.user("creator")
    await other.give(other_admin, creator, TokenRight.MANAGE_TAGS_CREATE)
    result = await other.presets.import_(Actor(creator.id), Source(yaml=taxed), [])
    (refused,) = result.refused
    assert refused.refused is not None
    assert refused.refused == because(ReasonCode.RIGHT_MISSING, right=TokenRight.MANAGE_TAGS)
    result = await other.presets.import_(Actor(creator.id), Source(yaml=untaxed), [])
    assert [(thing.name, thing.action) for thing in result.things] == [("Plain", "created")]


async def test_a_new_field_of_a_preset_needs_the_right_to_create_fields(world: World) -> None:
    admin = Actor((await world.user(role=Role.ADMIN)).id)
    field = await world.master_data.create_field(admin, "Note", FieldType.TEXT)
    text = await world.presets.export(admin, PresetKind.FIELD, field.id)

    other = World()
    other_admin = await other.user(role=Role.ADMIN)
    creator, clerk = await other.user("creator"), await other.user("clerk")
    await other.give(other_admin, creator, TokenRight.MANAGE_FIELDS_CREATE)
    await other.give(other_admin, clerk, TokenRight.MANAGE_TAGS)
    (refused,) = (await other.presets.import_(Actor(clerk.id), Source(yaml=text), [])).refused
    assert refused.refused is not None
    assert refused.refused.params == {"right": TokenRight.MANAGE_FIELDS_CREATE.value}
    result = await other.presets.import_(Actor(creator.id), Source(yaml=text), [])
    assert [(thing.name, thing.action) for thing in result.things] == [("Note", "created")]
