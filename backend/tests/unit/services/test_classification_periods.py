"""Reading a period field: by its first and last day, shown by its quote, plausible; one in
words, one without a year and a single day equal to the document date only suggested."""

from datetime import date
from typing import Any

import pytest

from lekto.core.domain.classification import FieldCheck, field_key
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.master_data import DocumentType
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Outcome
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.services.classification.answers import extract_schema, field_keys
from lekto.core.services.classification.prompts import (
    extract_task,
    propose_task,
)
from lekto.core.services.pipeline import MetadataResult
from tests import builders
from tests.unit.services.classification_support import (
    checks,
    document_with,
    read_fields,
)
from tests.unit.services.support import World

TIMESHEET = """\
Zeitnachweis
Erstellt am 05.10.2026
Abrechnungsmonat: September 2026
Woche 38: 14.09.2026 bis 20.09.2026, 38,5 Stunden
Stunden gesamt 151,5
"""
SEPTEMBER = {"start": "2026-09-01", "end": "2026-09-30"}


async def seeded(world: World, *, required: bool = True) -> tuple[DocumentType, FieldDefinition]:
    kind = builders.document_type("Zeitnachweis")
    period = builders.field(
        "Bezugszeitraum",
        FieldType.PERIOD,
        document_type_ids=[kind.id],
        required_types=[kind.id] if required else [],
    )
    await world.add(kind, period)
    return kind, period


async def read(
    world: World, value: Any, evidence: str | None, text: str = TIMESHEET
) -> tuple[FieldCheck, MetadataResult, FieldDefinition]:
    kind, period = await seeded(world)
    document = await document_with(world, text, kind)
    document.document_date = date(2026, 10, 5)
    answer: JsonObject = {"fields": {"a1": {"value": value, "evidence": evidence}}}
    result = await read_fields(world, document, answer)
    return checks(result.result)[field_key(period.id)], result, period


async def test_a_period_shown_by_its_quote_is_applied(world: World) -> None:
    check, result, period = await read(world, SEPTEMBER, "Abrechnungsmonat: September 2026")
    assert (check.outcome, check.value) == (Outcome.OK, SEPTEMBER)
    assert result.changes.fields == {period.id: Period.month(2026, 9)}
    assert result.result.outcome is Outcome.OK


@pytest.mark.parametrize(
    ("value", "evidence", "reason", "suggested"),
    [
        # The quote shows another day of the text, not the month.
        (SEPTEMBER, "Erstellt am 05.10.2026", because(ReasonCode.QUOTE_WITHOUT_VALUE), True),
        # A week the text shows from Monday to Sunday is a span of its two dates.
        (
            {"start": "2026-09-14", "end": "2026-09-21"},
            "Woche 38: 14.09.2026 bis 20.09.2026, 38,5 Stunden",
            because(ReasonCode.QUOTE_WITHOUT_VALUE),
            True,
        ),
        # The model's stand-in for a period the text does not give.
        (
            {"start": "2026-10-05", "end": "2026-10-05"},
            "Erstellt am 05.10.2026",
            because(ReasonCode.SAME_DAY_AS_DOCUMENT_DATE),
            True,
        ),
        ({"start": "1850-01-01", "end": "1850-12-31"}, "1850", None, False),
        ({"start": "September", "end": "2026"}, "Abrechnungsmonat: September 2026", None, False),
        ({"start": "2026-09-30", "end": "2026-09-01"}, "September 2026", None, False),
    ],
)
async def test_uncertain_periods(
    world: World, value: Any, evidence: str, reason: Reason | None, suggested: bool
) -> None:
    check, result, period = await read(world, value, evidence)
    assert check.outcome is Outcome.UNCERTAIN
    if reason is not None:
        assert check.reasons == (reason.about("Bezugszeitraum"),)
    assert (check.suggestion is not None) is suggested
    assert period.id not in result.changes.fields
    assert result.result.outcome is Outcome.UNCERTAIN


async def test_a_week_and_a_span_as_the_text_writes_them(world: World) -> None:
    week = {"start": "2026-09-14", "end": "2026-09-20"}
    check, _, _ = await read(world, week, "Woche 38: 14.09.2026 bis 20.09.2026, 38,5 Stunden")
    assert (check.outcome, check.value) == (Outcome.OK, week)


async def test_a_month_without_its_year_takes_that_of_the_document_date(world: World) -> None:
    text = TIMESHEET.replace("September 2026", "September")
    check, result, period = await read(world, SEPTEMBER, "Abrechnungsmonat: September", text)
    assert check.outcome is Outcome.UNCERTAIN
    assert check.reasons == ((because(ReasonCode.PERIOD_NO_YEAR).about("Bezugszeitraum"),))
    assert check.suggestion == SEPTEMBER
    assert period.id not in result.changes.fields


async def test_a_period_as_text_by_its_first_and_last_day(world: World) -> None:
    """As the signal's proposal gives it, whose values are text."""
    check, result, period = await read(
        world, "2026-09-01/2026-09-30", "Abrechnungsmonat: September 2026"
    )
    assert (check.outcome, check.value) == (Outcome.OK, SEPTEMBER)
    assert result.changes.fields == {period.id: Period.month(2026, 9)}


async def test_a_first_day_after_the_last_is_no_period(world: World) -> None:
    check, _, _ = await read(world, "2026-09-30/2026-09-01", "Abrechnungsmonat: September 2026")
    assert [reason.code for reason in check.reasons] == [ReasonCode.NOT_A_PERIOD]
    assert check.suggestion is None


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("September 2026", SEPTEMBER),
        ("01.09.\u201330.09.2026", SEPTEMBER),
        ("KW 38/2026", {"start": "2026-09-14", "end": "2026-09-20"}),
        ("2026-09", SEPTEMBER),
        # Read as the whole year: what Lekto reads of words may be less or more than they say.
        ("1. Halbjahr 2026", {"start": "2026-01-01", "end": "2026-12-31"}),
    ],
)
async def test_a_period_only_in_words_is_suggested(
    world: World, written: str, expected: Any
) -> None:
    text = TIMESHEET + f"Zeitraum: {written}\n"
    check, result, period = await read(world, written, f"Zeitraum: {written}", text)
    assert (check.outcome, check.suggestion) == (Outcome.UNCERTAIN, expected)
    assert check.reasons == (because(ReasonCode.PERIOD_IN_WORDS).about("Bezugszeitraum"),)
    assert period.id not in result.changes.fields


async def test_a_period_whose_words_lekto_does_not_know_is_suggested(world: World) -> None:
    half = "2026-01-01/2026-06-30"
    text = TIMESHEET + "Zeitraum: 1. Halbjahr 2026\n"
    check, _, _ = await read(world, half, "Zeitraum: 1. Halbjahr 2026", text)
    assert check.suggestion == {"start": "2026-01-01", "end": "2026-06-30"}
    assert check.reasons == (because(ReasonCode.QUOTE_WITHOUT_VALUE).about("Bezugszeitraum"),)


def test_the_prompts_ask_for_a_period_in_its_form() -> None:
    period = builders.field("Bezugszeitraum", FieldType.PERIOD)
    keys = field_keys([period])
    schema: Any = extract_schema(keys)
    value = schema["properties"]["fields"]["properties"]["a1"]["properties"]["value"]
    assert value["anyOf"][0]["required"] == ["start", "end"]
    assert value["anyOf"][1] == {"type": "null"}
    asked = extract_task("Zeitnachweis", keys)
    assert "start and end (YYYY-MM-DD, both days included)" in asked
    proposed = propose_task([], [], [("a1", period)], [], language="German")
    assert "period: its first and last day as YYYY-MM-DD/YYYY-MM-DD, both included" in proposed
    assert "a period in the form listed with it" in proposed
