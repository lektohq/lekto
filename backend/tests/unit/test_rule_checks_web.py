"""The web UI's checks of a rule take what the core takes: the patterns of paths, the spellings of
a number and a day, and the steps a rule may hold twice of `web/src/lib/rules/check-cases.json`,
which `web/src/lib/rules/model.test.ts` reads too.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import FieldId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.rules import ConditionField, Operator, condition_value
from lekto.core.domain.rules_json import definition_from_json, group_to_json
from tests.conditions import ALWAYS, cond
from tests.repository import WEB_LIB

CASES = WEB_LIB / "rules" / "check-cases.json"
NUMBER = FieldDefinition(
    id=FieldId(UUID(int=1)),
    name="Number",
    data_type=FieldType.NUMBER,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
)


def _pattern(value: str) -> None:
    cond(ConditionField.FOLDER_SUBFOLDER, Operator.MATCHES, value)


def _number(value: str) -> None:
    condition_value(NUMBER, Operator.GT, value)


def _day(value: str) -> None:
    cond(ConditionField.DOCUMENT_DATE, Operator.GT, value)


CHECKS: dict[str, Callable[[str], None]] = {
    "path_patterns": _pattern,
    "numbers": _number,
    "dates": _day,
}
TABLE: dict[str, list[dict[str, object]]] = json.loads(CASES.read_text(encoding="utf-8"))
STEPS = TABLE.pop("steps_twice")


def test_each_list_of_cases_is_checked() -> None:
    assert TABLE.keys() == CHECKS.keys()
    for cases in (*TABLE.values(), STEPS):
        assert {case["accepted"] for case in cases} == {True, False}


@pytest.mark.parametrize(
    ("kind", "value", "accepted"),
    [
        pytest.param(kind, case["value"], case["accepted"], id=f"{kind}-{case['value']!r}")
        for kind, cases in TABLE.items()
        for case in cases
    ],
)
def test_the_core_takes_what_the_table_says(kind: str, value: str, accepted: bool) -> None:
    try:
        CHECKS[kind](value)
    except ValidationError:
        taken = False
    else:
        taken = True
    assert taken == accepted


@pytest.mark.parametrize(
    ("step", "accepted"), [(case["value"], case["accepted"]) for case in STEPS]
)
def test_the_core_takes_a_step_twice_as_the_table_says(step: JsonObject, accepted: bool) -> None:
    def taken(*steps: JsonObject) -> bool:
        tags: JsonObject = {"type": "add_tags", "tag_ids": [str(UUID(int=1))]}
        rule: JsonObject = {
            "name": "Twice",
            "triggers": ["ingest"],
            "conditions": group_to_json(ALWAYS),
            "actions": [tags, *steps],
        }
        try:
            definition_from_json(rule)
        except ValidationError:
            return False
        return True

    assert taken(step)
    assert taken(step, step) == accepted
