"""The templates of a rule's actions: whatever looks for them finds each one, of every action."""

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import pytest

from lekto.core.domain import preset_settings
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.rules import Action, RuleDefinition, SetField
from lekto.core.domain.rules_json import definition_to_json
from lekto.core.services.rules.management import action_templates, renamed_field
from tests.unit.domain.test_rule_facts import ACTIONS, defined, plain, templates

TEMPLATE = "{{ field.amount }} of {{ facts.girocode.amount }}"
RENAMED = "{{ field.total }} of {{ facts.girocode.amount }}"
PLACES = [(action, name) for action in ACTIONS for name in templates(action)]
"""Each action with each of its fields that takes a template, as the classes have them."""


def _renamed(rule: RuleDefinition, name: str) -> bool:
    (action, *_) = renamed_field(rule, "amount", "total").actions
    return bool(getattr(action, name) == RENAMED)


def _in_preset(rule: RuleDefinition, name: str) -> bool:
    found = preset_settings.templates(PresetKind.RULE, definition_to_json(rule))
    return ("actions", TEMPLATE) in found


WAYS: Mapping[str, Callable[[RuleDefinition, str], bool]] = {
    "the codes are loaded for it": lambda rule, name: rule.uses_codes,
    "saving checks it": lambda rule, name: (0, TEMPLATE) in action_templates(rule),
    "renaming a field writes it anew": _renamed,
    "a preset brings its fields": _in_preset,
}


def test_every_action_names_the_fields_that_take_a_template() -> None:
    assert len(PLACES) >= 6
    assert [(action, name) for action in ACTIONS for name in action.TEMPLATES] == PLACES


@pytest.mark.parametrize("found", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    ("action", "name"), PLACES, ids=[f"{action.__name__}-{name}" for action, name in PLACES]
)
def test_each_template_of_an_action_is_found(
    action: type[Action], name: str, found: Callable[[RuleDefinition, str], bool]
) -> None:
    assert found(defined(plain(action, **{name: TEMPLATE})), name)


@pytest.mark.parametrize("action", ACTIONS, ids=lambda action: action.__name__)
def test_the_templates_of_an_action_are_written_anew_and_nothing_else(
    action: type[Action],
) -> None:
    names = templates(action)
    step: Any = plain(action, **dict.fromkeys(names, TEMPLATE))
    assert step.templates() == [TEMPLATE] * len(names)
    assert step.with_templates(lambda text: RENAMED) == replace(
        step, **dict.fromkeys(names, RENAMED)
    )


def test_a_field_value_without_markup_is_fixed_and_stays() -> None:
    fixed = defined(plain(SetField, value="https://lekto.example/field.amount"))
    assert renamed_field(fixed, "amount", "total") == fixed
