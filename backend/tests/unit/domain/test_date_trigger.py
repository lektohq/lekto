"""The trigger `date` of a rule (`domain.date_trigger`): the day a base date reaches, and the
base days that reach the days of a window.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import date, timedelta

import pytest

from lekto.core.domain.date_trigger import Bound, DateBase, DateTrigger
from lekto.core.domain.dates import End, Shift, Unit
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import FieldId, new_id

FIELD = FieldId(new_id())


def trigger(shift: str | None = None, end: End | None = None) -> DateTrigger:
    return DateTrigger(
        base=DateBase.FIELD,
        field_id=FIELD,
        shift=None if shift is None else Shift.parse(shift),
        end_of=end,
    )


@pytest.mark.parametrize(
    ("shift", "end", "base", "reached"),
    [
        (None, None, date(2027, 3, 31), date(2027, 3, 31)),
        ("-14 days", None, date(2027, 3, 31), date(2027, 3, 17)),
        ("-3 months", End.MONTH, date(2027, 3, 15), date(2026, 12, 31)),
        ("+10 years", End.YEAR, date(2026, 3, 15), date(2036, 12, 31)),
        ("1 month", None, date(2026, 1, 31), date(2026, 2, 28)),
        (None, End.QUARTER, date(2026, 3, 15), date(2026, 3, 31)),
        ("1 year", None, date(9999, 3, 1), None),  # beyond the calendar
    ],
)
def test_the_day_a_base_reaches(
    shift: str | None, end: End | None, base: date, reached: date | None
) -> None:
    assert trigger(shift, end).reached(base) == reached


def test_a_shift_of_nothing_is_the_day_itself() -> None:
    assert trigger("0 days").shift is None


@pytest.mark.parametrize(
    "kept",
    [
        {"base": DateBase.DOCUMENT_DATE, "field_id": FIELD},
        {"base": DateBase.FIELD},
        {"base": DateBase.ADDED, "bound": Bound.END},
    ],
)
def test_a_field_is_named_exactly_for_the_base_field(kept: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DateTrigger(**kept)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("shift", "end"),
    [
        (None, None),
        ("-14 days", None),
        ("+2 weeks", None),
        ("-1 month", None),
        ("+1 month", End.MONTH),
        ("-3 months", End.QUARTER),
        ("+1 year", End.YEAR),
        ("-10 years", None),
        (None, End.QUARTER),
    ],
)
def test_the_bases_of_a_window_are_exactly_those_that_reach_a_day_in_it(
    shift: str | None, end: End | None
) -> None:
    """Checked against every day: the range is neither too wide nor too narrow, also across
    the ends of months (the last day of a month stays the last day)."""
    rule = trigger(shift, end)
    for first, last in [
        (date(2027, 2, 27), date(2027, 3, 2)),
        (date(2027, 3, 17), date(2027, 3, 17)),
        (date(2028, 2, 28), date(2028, 3, 1)),
        (date(2026, 12, 30), date(2027, 1, 3)),
    ]:
        found = rule.bases(first, last)
        days = [date(2024, 1, 1) + timedelta(days=n) for n in range(365 * 16)]
        reaching = [day for day in days if (to := rule.reached(day)) and first <= to <= last]
        if not reaching:
            assert found is None or not any(found[0] <= day <= found[1] for day in days)
            continue
        assert found == (reaching[0], reaching[-1]), (first, last)


def test_no_base_reaches_a_day_that_lies_between_two_ends_of_a_period() -> None:
    """With the end of the month, only the last days of months are reached."""
    assert trigger(None, End.MONTH).bases(date(2027, 3, 10), date(2027, 3, 20)) is None


def test_the_bases_of_a_window_at_the_end_of_the_calendar() -> None:
    late = DateTrigger(base=DateBase.ADDED, shift=Shift(1, Unit.YEARS))
    assert late.bases(date(9999, 12, 1), date(9999, 12, 31)) == (
        date(9998, 12, 1),
        date(9998, 12, 31),
    )
    early = DateTrigger(base=DateBase.ADDED, shift=Shift(-1, Unit.YEARS))
    assert early.bases(date(1, 1, 1), date(1, 1, 31)) == (date(2, 1, 1), date(2, 1, 31))


@pytest.mark.parametrize(
    ("rule", "language", "label"),
    [
        (DateTrigger(base=DateBase.DOCUMENT_DATE), "de", "Dokumentdatum"),
        (DateTrigger(base=DateBase.ADDED), "en", "Added"),
        (DateTrigger(base=DateBase.ADDED), "fr", "Added"),
        (DateTrigger(base=DateBase.FIELD, field_id=FIELD), "de", "Kündbar bis"),
        (
            DateTrigger(base=DateBase.FIELD, field_id=FIELD, bound=Bound.END),
            "de",
            "Kündbar bis (Ende)",
        ),
    ],
)
def test_the_base_as_a_person_reads_it(rule: DateTrigger, language: str, label: str) -> None:
    assert rule.label("Kündbar bis", language) == label
