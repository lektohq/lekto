"""The web UI's checks of a rule's values take what the core takes: the patterns of paths and
the spellings of a number and a day of `web/src/lib/rules/check-cases.json`, which
`web/src/lib/rules/model.test.ts` reads too.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import FieldId
from lekto.core.domain.rules import Condition, ConditionField, Operator, condition_value

CASES = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "rules" / "check-cases.json"
NUMBER = FieldDefinition(
    id=FieldId(UUID(int=1)),
    name="Number",
    data_type=FieldType.NUMBER,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
)


def _pattern(value: str) -> None:
    Condition(field=ConditionField.FOLDER_SUBFOLDER, op=Operator.MATCHES, value=value)


def _number(value: str) -> None:
    condition_value(NUMBER, Operator.GT, value)


def _day(value: str) -> None:
    Condition(field=ConditionField.DOCUMENT_DATE, op=Operator.GT, value=value)


CHECKS: dict[str, Callable[[str], None]] = {
    "path_patterns": _pattern,
    "numbers": _number,
    "dates": _day,
}
TABLE: dict[str, list[dict[str, object]]] = json.loads(CASES.read_text(encoding="utf-8"))


def test_each_list_of_cases_is_checked() -> None:
    assert TABLE.keys() == CHECKS.keys()
    for cases in TABLE.values():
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
