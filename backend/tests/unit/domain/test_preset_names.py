"""Names for ids and back: the keys renamed and each id the name of what it refers to, in the
shapes a preset holds."""

import re

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.preset_names import VALUE_KINDS, Shape, from_preset, to_preset
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.rules import ID_FIELDS

NAMES = {
    (PresetKind.SPACE, "s1"): "Home",
    (PresetKind.CONTACT, "c1"): "Tax office",
    (PresetKind.TAG, "t1"): "Taxes",
    (PresetKind.FIELD, "f1"): "Due",
    (PresetKind.DOCUMENT_TYPE, "d1"): "Invoice",
    (PresetKind.DOCUMENT_TYPE_GROUP, "g1"): "Money",
    (PresetKind.MAILBOX, "m1"): "Office",
    (PresetKind.LENS, "l1"): "Open",
    (PresetKind.USER, "u1"): "anna",
}
IDS = {(kind, name): id for (kind, id), name in NAMES.items()}


def _name(kind: PresetKind, id: str) -> str | None:
    return NAMES.get((kind, id))


def _id(kind: PresetKind, name: str) -> str | None:
    return IDS[(kind, name)]


RULE: JsonObject = {
    "priority": 10,
    "space_id": "s1",
    "conditions": {
        "all": [
            {"field": "contact", "op": "is", "value": "c1"},
            {"any": [{"field": "mail_mailbox", "op": "is", "value": "m1"}]},
            {"field": "custom", "field_id": "f1", "op": "set"},
        ]
    },
    "date": {"base": "field", "field_id": "f1", "shift": None},
    "actions": [
        {"type": "add_tags", "tag_ids": ["t1"]},
        {"type": "notify", "user_ids": ["u1"]},
    ],
}
RULE_NAMED: JsonObject = {
    "priority": 10,
    "space": "Home",
    "conditions": {
        "all": [
            {"field": "contact", "op": "is", "value": "Tax office"},
            {"any": [{"field": "mail_mailbox", "op": "is", "value": "Office"}]},
            {"field": "custom", "field_name": "Due", "op": "set"},
        ]
    },
    "date": {"base": "field", "field": "Due"},
    "actions": [
        {"type": "add_tags", "tags": ["Taxes"]},
        {"type": "notify", "users": ["anna"]},
    ],
}


def test_a_rule_names_what_it_refers_to_and_reads_back_to_its_ids() -> None:
    assert to_preset(RULE, "rule", _name) == RULE_NAMED
    back = from_preset(RULE_NAMED, "rule", _id)
    assert back == {**RULE, "date": {"base": "field", "field_id": "f1"}}


def test_a_lens_names_its_fields_and_the_lists_of_its_filter() -> None:
    lens: JsonObject = {
        "sort_field_id": "f1",
        "card_field_ids": ["f1"],
        "filter": {
            "document_type_ids": ["d1"],
            "not_document_type_group_ids": ["g1"],
            "conditions": {"all": [{"field": "lens", "op": "is", "value": "l1"}]},
        },
    }
    named = to_preset(lens, "lens", _name)
    assert named == {
        "sort_field": "Due",
        "card_fields": ["Due"],
        "filter": {
            "document_types": ["Invoice"],
            "not_document_type_groups": ["Money"],
            "conditions": {"all": [{"field": "lens", "op": "is", "value": "Open"}]},
        },
    }
    assert from_preset(named, "lens", _id) == lens


def test_a_tag_names_its_parent_of_its_own_kind_and_a_type_its_groups() -> None:
    assert to_preset(
        {"parent_id": "g1", "retention": {"base": "field", "field_id": "f1"}},
        "tag",
        _name,
        tag_kind=PresetKind.DOCUMENT_TYPE_GROUP,
    ) == {"parent": "Money", "retention": {"base": "field", "field": "Due"}}
    assert to_preset({"group_ids": ["g1"], "icon": "x"}, "document_type", _name) == {
        "groups": ["Money"],
        "icon": "x",
    }


def test_what_is_gone_is_left_out() -> None:
    assert to_preset(
        {"document_type_ids": ["d1", "gone"], "required_document_type_ids": []}, "field", _name
    ) == {"document_types": ["Invoice"], "required_document_types": []}
    assert to_preset({"space_id": "gone"}, "rule", _name) == {}
    assert to_preset(
        {"conditions": {"all": [{"field": "contact", "op": "is", "value": "gone"}]}},
        "rule",
        _name,
    ) == {"conditions": {"all": [{"field": "contact", "op": "is"}]}}


def test_a_null_stays_null() -> None:
    assert to_preset({"space_id": None}, "rule", _name) == {"space": None}
    assert from_preset({"document_types": None}, "field", _id) == {"document_type_ids": None}


def test_a_webhook_and_text_stay_as_they_are() -> None:
    webhook: JsonObject = {"body_template": "{{ document.id }}", "contact_id": "c1"}
    assert to_preset(webhook, "webhook", _name) == webhook


@pytest.mark.parametrize(
    ("data", "shape", "place"),
    [
        ({"groups": "Money"}, "document_type", "document_type.groups: expected a list of names"),
        ({"groups": [1]}, "document_type", "document_type.groups[0]: expected a name"),
        ({"space": " "}, "rule", "rule.space: expected a name"),
        (
            {"actions": [{"type": "add_tags", "tags": [True]}]},
            "rule",
            "rule.actions[0].tags[0]: expected a name",
        ),
        (
            {"conditions": {"any": [{"field": "contact", "op": "is", "value": 5}]}},
            "rule",
            "rule.conditions.any[0].value: expected a name",
        ),
    ],
)
def test_a_value_where_a_name_stands_is_refused_naming_its_place(
    data: JsonObject, shape: Shape, place: str
) -> None:
    with pytest.raises(ValidationError, match=re.escape(place)):
        from_preset(data, shape, _id)


def test_every_condition_that_holds_ids_has_the_kind_they_name() -> None:
    """A preset holds a condition's ids as names: one missing here would carry the ids of the
    instance that exported it. The condition of a lens on another lens is none of a rule."""
    assert VALUE_KINDS.keys() == {field.value for field in ID_FIELDS} | {"lens"}
