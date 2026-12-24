"""The settings of a thing in a preset: read leniently, a rule's definition and a lens's filter
as a whole, written without defaults, compared as an export writes them."""

from dataclasses import fields
from datetime import date
from typing import Any
from uuid import NAMESPACE_OID, UUID, uuid5

import pytest

from lekto.core.domain import lenses, webhooks
from lekto.core.domain.appearance import MAX_ICON
from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.fields import MAX_CHOICES, MAX_FIELD_POSITION, MAX_FIELD_TEMPLATE, FieldType
from lekto.core.domain.filters import Without, conditions_from_json
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentTypeId, FieldId, TagId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.lenses import (
    ID_LISTS,
    JSON_NAMES,
    MAX_CARD_FIELDS,
    MAX_FILTER_VALUES,
    MAX_QUERY_LENGTH,
    LensFilter,
    RelativePeriod,
)
from lekto.core.domain.master_data import MAX_DESCRIPTION, MAX_GROUPS, MAX_TITLE_PATTERN
from lekto.core.domain.preset_settings import (
    canonical,
    keys,
    lens_filter_from_json,
    lens_filter_to_json,
    members,
    read,
    template_field_keys,
    templates,
    values,
    written,
)
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.reasons import ReasonCode, Thing
from lekto.core.domain.rules import DEFAULT_PRIORITY, RuleScope
from lekto.core.domain.validation import MAX_NAME
from lekto.core.domain.webhooks import MAX_BODY_TEMPLATE, MAX_OPEN_TASKS

INVOICE = DocumentTypeId(UUID(int=1))
RECEIPT = DocumentTypeId(UUID(int=2))
MONEY = TagId(UUID(int=3))
DUE = FieldId(UUID(int=4))
TAXES = TagId(UUID(int=5))
IDS = {
    (PresetKind.TAG, "Taxes"): TAXES,
    (PresetKind.DOCUMENT_TYPE, "Invoice"): INVOICE,
    (PresetKind.DOCUMENT_TYPE, "Receipt"): RECEIPT,
    (PresetKind.DOCUMENT_TYPE_GROUP, "Money"): MONEY,
    (PresetKind.FIELD, "Due"): DUE,
}
CONDITIONS = conditions_from_json({"all": [{"field": "channel", "op": "is", "value": "mail"}]})
NAMES = {str(id): name for (_, name), id in IDS.items()}


def _id(kind: PresetKind, name: str) -> str | None:
    found = IDS.get((kind, name))
    return None if found is None else str(found)


def _name(kind: PresetKind, id: str) -> str | None:
    return NAMES.get(id)


def test_the_settings_are_those_of_the_api_with_names() -> None:
    assert keys(PresetKind.FIELD) == (
        "data_type",
        "document_types",
        "choices",
        "required",
        "required_document_types",
        "description",
        "assignment",
        "template",
        "position",
    )
    assert keys(PresetKind.RULE) == (
        "priority",
        "triggers",
        "date",
        "conditions",
        "actions",
        "scope",
        "space",
    )
    assert members(PresetKind.DOCUMENT_TYPE) == {"groups"}
    assert members(PresetKind.WEBHOOK) == {"headers"}


def test_a_setting_unknown_or_unreadable_is_left_out_with_its_line_and_the_rest_taken() -> None:
    found = read(
        PresetKind.FIELD,
        "Amount",
        {
            "data_type": "amount",
            "colour": "red",
            "position": "first",
            "document_types": ["Invoice"],
            "choices": "one",
        },
        _id,
        line=4,
        lines={"colour": 6, "position": 7},
    )
    assert found.refused is None
    assert found.settings == {"data_type": "amount", "document_types": ["Invoice"]}
    assert [(item.setting, item.reason.code, item.reason.params) for item in found.skipped] == [
        (
            "colour",
            ReasonCode.PRESET_SETTING_UNKNOWN,
            {"line": 6, "setting": "colour", "kind": Thing.FIELD.value},
        ),
        (
            "position",
            ReasonCode.PRESET_SETTING_UNREADABLE,
            {"line": 7, "setting": "position", "detail": "position: expected a whole number"},
        ),
        (
            "choices",
            ReasonCode.PRESET_SETTING_UNREADABLE,
            {"line": 4, "setting": "choices", "detail": "choices: expected a list of texts"},
        ),
    ]


RULE: JsonObject = {
    "conditions": {"all": [{"field": "document_type", "op": "is", "value": "Invoice"}]},
    "actions": [{"type": "add_tags", "tags": ["Taxes"]}],
}


def _any_id(kind: PresetKind, name: str) -> str:
    return str(uuid5(NAMESPACE_OID, f"{kind}:{name}"))


def _text(limit: int) -> str:
    """One character more than `limit`."""
    return "x" * (limit + 1)


def _names(count: int) -> list[JsonValue]:
    return [f"Name {number}" for number in range(count)]


@pytest.mark.parametrize(
    ("kind", "setting", "value"),
    [
        (PresetKind.DOCUMENT_TYPE, "description", _text(MAX_DESCRIPTION)),
        (PresetKind.DOCUMENT_TYPE, "title_pattern", _text(MAX_TITLE_PATTERN)),
        (PresetKind.DOCUMENT_TYPE, "groups", _names(MAX_GROUPS + 1)),
        (PresetKind.DOCUMENT_TYPE, "icon", "Receipt"),
        (PresetKind.TAG, "icon", "a" * (MAX_ICON + 1)),
        (PresetKind.TAG, "color", "rose"),
        (PresetKind.TAG, "assignment", "template"),
        (PresetKind.CONTACT_GROUP, "assignment", "auto"),
        (PresetKind.TOPIC, "retention", {"never": True}),
        (PresetKind.FIELD, "description", _text(MAX_DESCRIPTION)),
        (PresetKind.FIELD, "choices", ["A", "A"]),
        (PresetKind.FIELD, "choices", _names(MAX_CHOICES + 1)),
        (PresetKind.FIELD, "choices", ["A", " "]),
        (PresetKind.FIELD, "template", _text(MAX_FIELD_TEMPLATE)),
        (PresetKind.FIELD, "position", MAX_FIELD_POSITION + 1),
        (PresetKind.WEBHOOK, "event_types", ["document.no_such_event"]),
        (PresetKind.WEBHOOK, "headers", ["Content-Type"]),
        (PresetKind.WEBHOOK, "body_template", _text(MAX_BODY_TEMPLATE)),
        (PresetKind.WEBHOOK, "max_open_tasks", 0),
        (PresetKind.LENS, "query", _text(MAX_QUERY_LENGTH)),
        (PresetKind.LENS, "card_fields", _names(MAX_CARD_FIELDS + 1)),
    ],
)
def test_a_value_saving_would_refuse_is_left_out_and_the_rest_taken(
    kind: PresetKind, setting: str, value: JsonValue
) -> None:
    others: dict[PresetKind, tuple[str, JsonValue]] = {
        PresetKind.DOCUMENT_TYPE: ("relation_target", True),
        PresetKind.TAG: ("shown", False),
        PresetKind.CONTACT_GROUP: ("shown", False),
        PresetKind.TOPIC: ("shown", False),
        PresetKind.FIELD: ("data_type", "choice"),
        PresetKind.WEBHOOK: ("signed", False),
        PresetKind.LENS: ("layout", "list"),
    }
    other = others[kind]
    found = read(kind, "Thing", {setting: value, other[0]: other[1]}, _any_id, line=2)
    assert found.refused is None
    assert found.settings == {other[0]: other[1]}
    assert [(item.setting, item.reason.code) for item in found.skipped] == [
        (setting, ReasonCode.PRESET_SETTING_UNREADABLE)
    ]


def test_the_values_saving_takes_are_taken() -> None:
    given: list[tuple[PresetKind, JsonObject]] = [
        (
            PresetKind.DOCUMENT_TYPE,
            {"description": "x" * MAX_DESCRIPTION, "icon": "receipt", "groups": ["Money"]},
        ),
        (PresetKind.DOCUMENT_TYPE_GROUP, {"assignment": "manual", "retention": {"never": True}}),
        (PresetKind.TAG, {"color": "#ff0000", "icon": "tag"}),
        (
            PresetKind.FIELD,
            {"data_type": "choice", "choices": ["A", "B"], "position": -MAX_FIELD_POSITION},
        ),
        (
            PresetKind.WEBHOOK,
            {"event_types": ["*"], "headers": ["X-Key"], "max_open_tasks": MAX_OPEN_TASKS},
        ),
        (PresetKind.LENS, {"query": "unpaid", "card_fields": _names(MAX_CARD_FIELDS)}),
    ]
    for kind, settings in given:
        found = read(kind, "Thing", settings, _any_id, line=2)
        assert (found.settings, found.skipped) == (settings, ())


@pytest.mark.parametrize(
    ("kind", "longest"),
    [
        (PresetKind.DOCUMENT_TYPE, MAX_NAME),
        (PresetKind.TOPIC, MAX_NAME),
        (PresetKind.WEBHOOK, webhooks.MAX_NAME_LENGTH),
        (PresetKind.LENS, lenses.MAX_NAME_LENGTH),
    ],
)
def test_a_thing_whose_name_is_too_long_is_refused(kind: PresetKind, longest: int) -> None:
    assert read(kind, "x" * longest, {}, _any_id, line=2).refused is None
    found = read(kind, "x" * (longest + 1), {}, _any_id, line=2)
    assert found.refused is not None
    assert found.refused.code is ReasonCode.PRESET_UNREADABLE


def test_a_lens_whose_filter_names_too_many_is_refused() -> None:
    filter_: JsonObject = {"tags": _names(MAX_FILTER_VALUES + 1)}
    found = read(PresetKind.LENS, "Open", {"filter": filter_}, _any_id, line=2)
    assert found.refused is not None


def test_a_rule_whose_definition_does_not_fit_is_refused_as_a_whole() -> None:
    found = read(
        PresetKind.RULE,
        "Tax",
        {"actions": [{"type": "no_such_action"}], "scope": "global"},
        _id,
        line=3,
    )
    assert found.settings == {}
    assert found.refused is not None
    assert found.refused.code is ReasonCode.PRESET_UNREADABLE
    assert (found.refused.params["line"], found.refused.params["name"]) == (3, "Tax")
    taken = read(PresetKind.RULE, "Tax", {**RULE, "scope": "everywhere"}, _id, line=3)
    assert taken.refused is None
    assert taken.settings == RULE
    assert [item.setting for item in taken.skipped] == ["scope"]


def test_a_rule_is_read_with_the_defaults_of_what_it_leaves_out() -> None:
    rule = values(PresetKind.RULE, "Tax", {**RULE, "scope": "global"}, _id)
    assert rule["definition"].name == "Tax"
    assert rule["definition"].priority == DEFAULT_PRIORITY
    assert rule["scope"] is RuleScope.GLOBAL
    assert "space" not in rule


def test_a_lens_with_a_filter_that_does_not_fit_is_refused() -> None:
    found = read(PresetKind.LENS, "Open", {"filter": {"colour": "red"}}, _id, line=2)
    assert found.refused is not None
    assert found.refused.params["detail"] == "filter: unknown key 'colour'"


def test_what_a_new_thing_has_anyway_is_not_written() -> None:
    assert written(
        PresetKind.FIELD,
        {"data_type": "text", "required": False, "choices": [], "description": "Pay by"},
    ) == {"data_type": "text", "description": "Pay by"}
    assert written(PresetKind.CONTACT_GROUP, {"assignment": "manual", "shown": True}) == {
        "shown": True
    }
    assert written(PresetKind.TAG, {"assignment": "manual", "shown": True}) == {
        "assignment": "manual"
    }
    assert written(PresetKind.WEBHOOK, {"event_types": [], "signed": True}) == {"event_types": []}


def test_the_canonical_form_reads_and_writes_only_the_settings_given() -> None:
    settings: JsonObject = {
        "data_type": "date",
        "document_types": ["Receipt", "invoice"],
        "required_document_types": [],
    }
    inward = {
        (PresetKind.DOCUMENT_TYPE, "invoice"): INVOICE,
        (PresetKind.DOCUMENT_TYPE, "Receipt"): RECEIPT,
    }
    assert canonical(
        PresetKind.FIELD,
        "Due",
        settings,
        lambda kind, name: str(inward[(kind, name)]),
        _name,
    ) == {
        "data_type": "date",
        "document_types": ["Invoice", "Receipt"],
        "required_document_types": [],
    }


def test_a_lens_filter_reads_back_as_it_was_written() -> None:
    filter = LensFilter(
        document_type_ids=(INVOICE,),
        not_document_type_group_ids=(MONEY,),
        field_id=DUE,
        field_from=date(2026, 1, 1),
        date_to=date(2026, 12, 31),
        facts=(FactCriterion(IdentifierKind.IBAN, None),),
        without=(Without.CONTACT,),
        hidden=None,
        resubmitted=True,
    )
    data = lens_filter_to_json(filter)
    assert data == {
        "document_type_ids": [str(INVOICE)],
        "not_document_type_group_ids": [str(MONEY)],
        "field_id": str(DUE),
        "field_from": "2026-01-01",
        "document_date_to": "2026-12-31",
        "facts": [{"kind": IdentifierKind.IBAN.value, "value": None}],
        "without": [Without.CONTACT.value],
        "hidden": "any",
        "resubmission": True,
    }
    assert lens_filter_from_json(data) == filter
    assert lens_filter_to_json(LensFilter()) == {}
    period = LensFilter(relative_period=RelativePeriod.LAST_YEAR, hidden=True)
    assert lens_filter_to_json(period) == {
        "document_period": RelativePeriod.LAST_YEAR.value,
        "hidden": "true",
    }
    assert lens_filter_from_json(lens_filter_to_json(period)) == period


def test_no_filter_of_a_lens_is_lost_in_a_preset() -> None:
    """Every filter a lens can have, each on its own: written under a key, read back as it was."""
    day = date(2026, 5, 1)
    values: dict[str, dict[str, Any]] = {
        **{name: {name: (UUID(int=7),)} for name in ID_LISTS},
        "field_id": {"field_id": DUE},
        "field_from": {"field_id": DUE, "field_from": day},
        "field_to": {"field_id": DUE, "field_to": day},
        "date_from": {"date_from": day},
        "date_to": {"date_to": day},
        "relative_period": {"relative_period": RelativePeriod.LAST_YEAR},
        "facts": {"facts": (FactCriterion(IdentifierKind.IBAN, None),)},
        "without": {"without": (Without.CONTACT,)},
        "in_inbox": {"in_inbox": False},
        "hidden": {"hidden": True},
        "expired": {"expired": False},
        "resubmitted": {"resubmitted": False},
        "conditions": {"conditions": CONDITIONS},
    }
    assert set(values) == {item.name for item in fields(LensFilter)}
    for name, given in values.items():
        data = lens_filter_to_json(LensFilter(**given))
        assert JSON_NAMES.get(name, name) in data
        assert lens_filter_from_json(data) == LensFilter(**given), name


def test_a_field_type_is_one_the_api_knows() -> None:
    found = read(PresetKind.FIELD, "Due", {"data_type": "colour"}, _id, line=1)
    assert [item.setting for item in found.skipped] == ["data_type"]
    assert values(PresetKind.FIELD, "Due", {"data_type": "date"}, _id) == {
        "data_type": FieldType.DATE
    }


def test_a_description_of_a_kind_without_one_is_for_the_catalog_only() -> None:
    found = read(PresetKind.RULE, "Tax", {**RULE, "description": "Tags tax notices"}, _id, line=1)
    assert (found.refused, found.skipped) == (None, ())
    assert "description" not in found.settings
    wrong = read(PresetKind.LENS, "Open", {"description": 5}, _id, line=1, lines={"description": 2})
    assert [(item.setting, item.reason.params["line"]) for item in wrong.skipped] == [
        ("description", 2)
    ]
    assert read(PresetKind.FIELD, "Due", {"description": "Pay by"}, _id, line=1).settings == {
        "description": "Pay by"
    }


def test_the_templates_are_those_lekto_renders() -> None:
    rule: JsonObject = {
        "actions": [
            {"type": "set_title", "template": "{{ field.number }}"},
            {"type": "set_field", "field": "Due", "value": "{{ document_date }}"},
            {"type": "notify", "title": "New", "text": ""},
            {"type": "add_tags", "tags": ["Taxes"]},
            "not an action",
        ]
    }
    assert templates(PresetKind.RULE, rule) == [
        ("actions", "{{ field.number }}"),
        ("actions", "{{ document_date }}"),
        ("actions", "New"),
    ]
    assert templates(PresetKind.DOCUMENT_TYPE, {"title_pattern": "{{ contact }}"}) == [
        ("title_pattern", "{{ contact }}")
    ]
    assert templates(PresetKind.LENS, {"query": "{{ x }}"}) == []
    assert template_field_keys(["field.b.amount", "contact", "field.a", "field.b"]) == ["a", "b"]
