"""Presets: what a preset holds as read from its YAML, what is left out with a note, and the
preset written back."""

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.presets import (
    MAX_THINGS,
    PLACEHOLDERS,
    Preset,
    PresetKind,
    PresetThing,
    Section,
    YamlDocument,
    read_preset,
    write_preset,
)
from lekto.core.domain.reasons import ReasonCode, Thing


def _document(
    data: JsonObject, lines: dict[tuple[str | int, ...], int] | None = None
) -> YamlDocument:
    return YamlDocument(data, lines or {})


def test_each_section_holds_its_kind_and_a_tag_its_scope() -> None:
    preset = read_preset(
        _document(
            {
                "tags": [{"name": "Money", "scope": "document_type"}, {"name": "Taxes"}],
                "document_types": [{"name": "Invoice", "groups": ["Money"]}],
                "fields": [{"name": "Amount", "data_type": "amount"}],
                "webhooks": [{"name": "Hook", "event_types": ["document.received"]}],
                "rules": [{"name": "Tax", "actions": []}],
                "lenses": [{"name": "Open"}],
            }
        ),
        "presets/a.yaml",
    )
    assert [(thing.kind, thing.name) for thing in preset.things] == [
        (PresetKind.DOCUMENT_TYPE_GROUP, "Money"),
        (PresetKind.TAG, "Taxes"),
        (PresetKind.DOCUMENT_TYPE, "Invoice"),
        (PresetKind.FIELD, "Amount"),
        (PresetKind.WEBHOOK, "Hook"),
        (PresetKind.RULE, "Tax"),
        (PresetKind.LENS, "Open"),
    ]
    assert preset.things[0].settings == {}
    assert preset.things[2].settings == {"groups": ["Money"]}
    assert {thing.file for thing in preset.things} == {"presets/a.yaml"}
    assert preset.notes == ()


def test_a_thing_knows_its_line_and_those_of_its_settings() -> None:
    preset = read_preset(
        _document(
            {"document_types": [{"name": " Invoice ", "icon": "receipt"}]},
            {
                ("document_types",): 1,
                ("document_types", 0): 2,
                ("document_types", 0, "name"): 2,
                ("document_types", 0, "icon"): 3,
            },
        )
    )
    (thing,) = preset.things
    assert (thing.name, thing.line, dict(thing.lines)) == ("Invoice", 2, {"icon": 3})


def test_what_cannot_be_taken_is_left_out_with_a_note_and_the_rest_read() -> None:
    preset = read_preset(
        _document(
            {
                "colours": [{"name": "Red"}],
                "lenses": "all of them",
                "tags": [{"name": "Red", "scope": "colour"}, "Blue", {"icon": "star"}],
                "document_types": [{"name": "Invoice"}, {"name": "invoice"}],
                "fields": None,
            },
            {
                ("colours",): 1,
                ("lenses",): 3,
                ("tags",): 4,
                ("tags", 0): 5,
                ("tags", 1): 6,
                ("tags", 2): 7,
                ("document_types", 0): 9,
                ("document_types", 1): 10,
            },
        )
    )
    assert [(thing.kind, thing.name) for thing in preset.things] == [
        (PresetKind.DOCUMENT_TYPE, "Invoice")
    ]
    assert [(note.reason.code, note.reason.params) for note in preset.notes] == [
        (ReasonCode.PRESET_SECTION_UNKNOWN, {"line": 1, "section": "colours"}),
        (ReasonCode.PRESET_YAML_UNREADABLE, {"line": 3, "detail": "lenses: expected a list"}),
        (
            ReasonCode.PRESET_UNREADABLE,
            {
                "line": 5,
                "kind": Thing.TAG.value,
                "name": "Red",
                "detail": "scope: one of document, contact, document_type, topic, not 'colour'",
            },
        ),
        (ReasonCode.PRESET_YAML_UNREADABLE, {"line": 6, "detail": "tags[1]: expected a mapping"}),
        (ReasonCode.PRESET_NAME_MISSING, {"line": 7, "section": "tags"}),
        (
            ReasonCode.PRESET_DUPLICATE,
            {"line": 10, "kind": Thing.DOCUMENT_TYPE.value, "name": "invoice"},
        ),
    ]


def test_a_tag_and_a_group_may_share_a_name() -> None:
    preset = read_preset(
        _document({"tags": [{"name": "Money"}, {"name": "Money", "scope": "document_type"}]})
    )
    assert [thing.kind for thing in preset.things] == [
        PresetKind.TAG,
        PresetKind.DOCUMENT_TYPE_GROUP,
    ]
    assert preset.notes == ()


def test_an_empty_document_holds_nothing_and_one_without_sections_is_refused() -> None:
    assert read_preset(YamlDocument(None)) == Preset()
    with pytest.raises(ValidationError) as caught:
        read_preset(YamlDocument(["Invoice"], {(): 2}))
    assert caught.value.reason is not None
    assert caught.value.reason.code is ReasonCode.PRESET_YAML_UNREADABLE
    assert caught.value.reason.params["line"] == 2


def test_a_preset_holds_at_most_its_limit_of_things() -> None:
    names: list[JsonValue] = [{"name": f"Tag {number}"} for number in range(MAX_THINGS)]
    assert len(read_preset(_document({"tags": names})).things) == MAX_THINGS
    with pytest.raises(ValidationError) as caught:
        read_preset(_document({"tags": [*names, {"name": "One more"}]}))
    assert caught.value.reason is not None
    assert caught.value.reason.code is ReasonCode.PRESET_TOO_MANY


def test_presets_added_keep_the_first_of_a_thing_both_hold() -> None:
    first = read_preset(_document({"tags": [{"name": "Money"}, {"name": "Rent"}]}), "a.yaml")
    second = read_preset(
        _document(
            {"tags": [{"name": "money"}, {"name": "Rent", "color": "red"}, {"name": "Taxes"}]}
        ),
        "b.yaml",
    )
    both = first + second
    assert [(thing.name, thing.file) for thing in both.things] == [
        ("Money", "a.yaml"),
        ("Rent", "a.yaml"),
        ("Taxes", "b.yaml"),
    ]
    # The same in both: taken once without a note; different: the first, with a note.
    assert [(note.reason.code, note.reason.params["name"], note.file) for note in both.notes] == [
        (ReasonCode.PRESET_DUPLICATE, "Rent", "b.yaml")
    ]
    many = read_preset(_document({"tags": [{"name": f"Tag {n}"} for n in range(MAX_THINGS)]}))
    with pytest.raises(ValidationError):
        _ = many + second


def test_presets_added_join_the_sets_of_names_of_a_thing_both_hold() -> None:
    first = read_preset(
        _document(
            {
                "document_types": [{"name": "Invoice", "groups": ["Money"]}],
                "fields": [
                    {
                        "name": "Period",
                        "data_type": "period",
                        "document_types": ["Statement"],
                        "required_document_types": ["Statement"],
                    },
                    {"name": "Kind", "data_type": "choice", "choices": ["A"]},
                    {"name": "Everywhere", "data_type": "text"},
                ],
                "webhooks": [{"name": "Hook", "event_types": ["*"], "headers": ["X-A"]}],
            }
        ),
        "a.yaml",
    )
    second = read_preset(
        _document(
            {
                "document_types": [{"name": "Invoice", "groups": ["money", "Bills"]}],
                "fields": [
                    {
                        "name": "Period",
                        "data_type": "period",
                        "document_types": ["Pay slip", "statement"],
                        "required_document_types": ["Pay slip"],
                    },
                    {"name": "Kind", "data_type": "choice", "choices": ["B", "a"]},
                    {"name": "Everywhere", "data_type": "text", "document_types": ["Invoice"]},
                ],
                "webhooks": [{"name": "Hook", "event_types": ["*"], "headers": ["X-B"]}],
            }
        ),
        "b.yaml",
    )
    both = first + second
    settings = {thing.name: thing.settings for thing in both.things}
    assert settings["Invoice"] == {"groups": ["Money", "Bills"]}
    assert settings["Period"] == {
        "data_type": "period",
        "document_types": ["Statement", "Pay slip"],
        "required_document_types": ["Statement", "Pay slip"],
    }
    assert settings["Kind"]["choices"] == ["A", "B"]
    assert settings["Hook"]["headers"] == ["X-A", "X-B"]
    # A field of every type stays one; a set joined is no difference, every type against some is.
    assert settings["Everywhere"] == {"data_type": "text"}
    assert [(note.reason.params["name"], note.file) for note in both.notes] == [
        ("Everywhere", "b.yaml")
    ]


def test_presets_added_take_a_set_one_of_them_misses_and_note_another_difference() -> None:
    first = read_preset(_document({"document_types": [{"name": "Invoice", "icon": "receipt"}]}))
    second = read_preset(
        _document({"document_types": [{"name": "Invoice", "icon": "coins", "groups": ["Money"]}]})
    )
    both = first + second
    assert both.things[0].settings == {"icon": "receipt", "groups": ["Money"]}
    assert [note.reason.code for note in both.notes] == [ReasonCode.PRESET_DUPLICATE]


def test_a_preset_written_reads_back_as_it_was() -> None:
    things = [
        PresetThing(PresetKind.LENS, "Open", {"query": "unpaid"}, 0),
        PresetThing(PresetKind.DOCUMENT_TYPE, "Invoice", {"groups": ["Money"]}, 0),
        PresetThing(PresetKind.DOCUMENT_TYPE_GROUP, "Money", {}, 0),
        PresetThing(PresetKind.TAG, "Taxes", {"color": "red"}, 0),
    ]
    data = write_preset(things)
    assert list(data) == ["tags", "document_types", "lenses"]
    assert data["tags"] == [
        {"name": "Money", "scope": "document_type"},
        {"name": "Taxes", "color": "red"},
    ]
    again = read_preset(_document(data))
    assert {(thing.kind, thing.name, str(thing.settings)) for thing in again.things} == {
        (thing.kind, thing.name, str(thing.settings)) for thing in things
    }


def test_placeholders_have_no_section_and_the_rest_one() -> None:
    for kind in PresetKind:
        assert (kind.section is None) == kind.placeholder == (kind in PLACEHOLDERS)
    assert {kind.section for kind in PresetKind if not kind.placeholder} == set(Section)
