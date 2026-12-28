"""The web UI reads a period typed into a field as the core reads it in a document: both take the
examples of `web/src/lib/period-cases.json`, which `web/src/lib/periods.test.ts` reads too.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
from datetime import date

import pytest

from lekto.core.domain.evidence import read_period
from tests.repository import WEB_LIB

CASES = json.loads((WEB_LIB / "period-cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["read"], ids=lambda case: case["text"])
def test_the_core_reads_what_the_web_ui_reads(case: dict[str, str]) -> None:
    read = read_period(case["text"])
    assert read is not None
    period, year_assumed = read
    assert (period.start, period.end, year_assumed) == (
        date.fromisoformat(case["start"]),
        date.fromisoformat(case["end"]),
        False,
    )


@pytest.mark.parametrize("text", CASES["none"])
def test_neither_reads_what_is_no_period(text: str) -> None:
    assert read_period(text) is None
