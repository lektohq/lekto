"""The settings of a thing in a preset: read leniently, a rule's definition and a lens's filter
as a whole, written without defaults, compared as an export writes them."""

from datetime import date
from uuid import UUID

from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.fields import FieldType
from lekto.core.domain.filters import Without
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentTypeId, FieldId, TagId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.lenses import LensFilter, RelativePeriod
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
from lekto.core.domain.presets import Kind
from lekto.core.domain.reasons import ReasonCode, Thing
from lekto.core.domain.rules import DEFAULT_PRIORITY, RuleScope

INVOICE = DocumentTypeId(UUID(int=1))
RECEIPT = DocumentTypeId(UUID(int=2))
MONEY = TagId(UUID(int=3))
DUE = FieldId(UUID(int=4))
TAXES = TagId(UUID(int=5))
IDS = {
    (Kind.TAG, "Taxes"): TAXES,
    (Kind.DOCUMENT_TYPE, "Invoice"): INVOICE,
    (Kind.DOCUMENT_TYPE, "Receipt"): RECEIPT,
    (Kind.DOCUMENT_TYPE_GROUP, "Money"): MONEY,
    (Kind.FIELD, "Due"): DUE,
}
NAMES = {str(id): name for (_, name), id in IDS.items()}


def _id(kind: Kind, name: str) -> str | None:
    found = IDS.get((kind, name))
    return None if found is None else str(found)


def _name(kind: Kind, id: str) -> str | None:
    return NAMES.get(id)


def test_the_settings_are_those_of_the_api_with_names() -> None:
    assert keys(Kind.FIELD) == (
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
    assert keys(Kind.RULE) == (
        "priority",
        "triggers",
        "date",
        "conditions",
        "actions",
        "scope",
        "space",
    )
    assert members(Kind.DOCUMENT_TYPE) == {"groups"}
    assert members(Kind.WEBHOOK) == {"headers"}


def test_a_setting_unknown_or_unreadable_is_left_out_with_its_line_and_the_rest_taken() -> None:
    found = read(
        Kind.FIELD,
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


def test_a_rule_whose_definition_does_not_fit_is_refused_as_a_whole() -> None:
    found = read(
        Kind.RULE,
        "Tax",
        {"actions": [{"type": "no_such_action"}], "scope": "global"},
        _id,
        line=3,
    )
    assert found.settings == {}
    assert found.refused is not None
    assert found.refused.code is ReasonCode.PRESET_UNREADABLE
    assert (found.refused.params["line"], found.refused.params["name"]) == (3, "Tax")
    taken = read(Kind.RULE, "Tax", {**RULE, "scope": "everywhere"}, _id, line=3)
    assert taken.refused is None
    assert taken.settings == RULE
    assert [item.setting for item in taken.skipped] == ["scope"]


def test_a_rule_is_read_with_the_defaults_of_what_it_leaves_out() -> None:
    rule = values(Kind.RULE, "Tax", {**RULE, "scope": "global"}, _id)
    assert rule["definition"].name == "Tax"
    assert rule["definition"].priority == DEFAULT_PRIORITY
    assert rule["scope"] is RuleScope.GLOBAL
    assert "space" not in rule


def test_a_lens_with_a_filter_that_does_not_fit_is_refused() -> None:
    found = read(Kind.LENS, "Open", {"filter": {"colour": "red"}}, _id, line=2)
    assert found.refused is not None
    assert found.refused.params["detail"] == "filter: unknown key 'colour'"


def test_what_a_new_thing_has_anyway_is_not_written() -> None:
    assert written(
        Kind.FIELD,
        {"data_type": "text", "required": False, "choices": [], "description": "Pay by"},
    ) == {"data_type": "text", "description": "Pay by"}
    assert written(Kind.CONTACT_GROUP, {"assignment": "manual", "shown": True}) == {"shown": True}
    assert written(Kind.TAG, {"assignment": "manual", "shown": True}) == {"assignment": "manual"}
    assert written(Kind.WEBHOOK, {"event_types": [], "signed": True}) == {"event_types": []}


def test_the_canonical_form_reads_and_writes_only_the_settings_given() -> None:
    settings: JsonObject = {
        "data_type": "date",
        "document_types": ["Receipt", "invoice"],
        "required_document_types": [],
    }
    inward = {
        (Kind.DOCUMENT_TYPE, "invoice"): INVOICE,
        (Kind.DOCUMENT_TYPE, "Receipt"): RECEIPT,
    }
    assert canonical(
        Kind.FIELD,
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


def test_a_field_type_is_one_the_api_knows() -> None:
    found = read(Kind.FIELD, "Due", {"data_type": "colour"}, _id, line=1)
    assert [item.setting for item in found.skipped] == ["data_type"]
    assert values(Kind.FIELD, "Due", {"data_type": "date"}, _id) == {"data_type": FieldType.DATE}


def test_a_description_of_a_kind_without_one_is_for_the_catalog_only() -> None:
    found = read(Kind.RULE, "Tax", {**RULE, "description": "Tags tax notices"}, _id, line=1)
    assert (found.refused, found.skipped) == (None, ())
    assert "description" not in found.settings
    wrong = read(Kind.LENS, "Open", {"description": 5}, _id, line=1, lines={"description": 2})
    assert [(item.setting, item.reason.params["line"]) for item in wrong.skipped] == [
        ("description", 2)
    ]
    assert read(Kind.FIELD, "Due", {"description": "Pay by"}, _id, line=1).settings == {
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
    assert templates(Kind.RULE, rule) == [
        ("actions", "{{ field.number }}"),
        ("actions", "{{ document_date }}"),
        ("actions", "New"),
    ]
    assert templates(Kind.DOCUMENT_TYPE, {"title_pattern": "{{ contact }}"}) == [
        ("title_pattern", "{{ contact }}")
    ]
    assert templates(Kind.LENS, {"query": "{{ x }}"}) == []
    assert template_field_keys(["field.b.amount", "contact", "field.a", "field.b"]) == ["a", "b"]
