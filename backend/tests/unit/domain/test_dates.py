"""Reckoning with days (`domain.dates`): shifting a date and the end of its period.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.dates import End, Shift, Unit, end_of, parse_end
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.periods import add_months, local_day
from lekto.core.domain.series import Cadence, step


@pytest.mark.parametrize(
    ("day", "shift", "end", "expected"),
    [
        (date(2026, 3, 15), "+10 years", End.YEAR, date(2036, 12, 31)),
        (date(2026, 3, 15), "14 days", None, date(2026, 3, 29)),
        (date(2026, 3, 15), None, End.QUARTER, date(2026, 3, 31)),
        (date(2026, 1, 31), "1 month", None, date(2026, 2, 28)),
        (date(2026, 12, 31), "-3 months", End.MONTH, date(2026, 9, 30)),
    ],
)
def test_the_table_of_the_date_building_block(
    day: date, shift: str | None, end: End | None, expected: date
) -> None:
    if shift is not None:
        day = Shift.parse(shift).of(day)
    if end is not None:
        day = end_of(day, end)
    assert day == expected


@pytest.mark.parametrize(
    ("day", "shift", "expected"),
    [
        (date(2026, 9, 30), "1 month", date(2026, 10, 31)),
        (date(2026, 2, 28), "1 month", date(2026, 3, 31)),
        (date(2028, 2, 29), "1 year", date(2029, 2, 28)),
        (date(2026, 3, 30), "-1 month", date(2026, 2, 28)),
        (date(2026, 1, 15), "13 months", date(2027, 2, 15)),
        (date(2026, 11, 11), "-2 weeks", date(2026, 10, 28)),
    ],
)
def test_months_keep_the_day_and_the_last_day_stays_the_last(
    day: date, shift: str, expected: date
) -> None:
    assert Shift.parse(shift).of(day) == expected


@pytest.mark.parametrize(
    ("text", "shift"),
    [
        ("14 days", Shift(14, Unit.DAYS)),
        ("1 day", Shift(1, Unit.DAYS)),
        (" -3 Months ", Shift(-3, Unit.MONTHS)),
        ("+1 year", Shift(1, Unit.YEARS)),
        ("2 weeks", Shift(2, Unit.WEEKS)),
    ],
)
def test_shifts_as_templates_write_them(text: str, shift: Shift) -> None:
    assert Shift.parse(text) == shift


@pytest.mark.parametrize("text", ["14 tage", "days", "14", "1.5 days", "14 days later", ""])
def test_no_shift(text: str) -> None:
    with pytest.raises(ValidationError, match="no shift"):
        Shift.parse(text)


def test_a_shift_out_of_the_calendar_is_refused() -> None:
    with pytest.raises(ValidationError, match="no date"):
        Shift.parse("9000 years").of(date(2026, 1, 1))
    with pytest.raises(ValidationError, match="at most"):
        Shift.parse("999999 days")


def test_ends_of_periods() -> None:
    day = date(2026, 5, 10)
    assert end_of(day, End.MONTH) == date(2026, 5, 31)
    assert end_of(day, End.QUARTER) == date(2026, 6, 30)
    assert end_of(day, End.YEAR) == date(2026, 12, 31)
    assert parse_end(" Quarter") is End.QUARTER
    with pytest.raises(ValidationError, match="no period"):
        parse_end("week")


@pytest.mark.parametrize(
    ("keep_end", "expected"), [(True, date(2026, 10, 31)), (False, date(2026, 10, 30))]
)
def test_the_last_day_of_a_month_stays_it_only_with_keep_end(
    keep_end: bool, expected: date
) -> None:
    assert add_months(date(2026, 9, 30), 1, keep_end=keep_end) == expected


@pytest.mark.parametrize("keep_end", [True, False])
def test_a_day_the_month_has_stays_and_one_it_lacks_is_its_last(keep_end: bool) -> None:
    assert add_months(date(2026, 1, 15), 13, keep_end=keep_end) == date(2027, 2, 15)
    assert add_months(date(2026, 1, 29), 1, keep_end=keep_end) == date(2026, 2, 28)
    assert add_months(date(2028, 3, 30), -1, keep_end=keep_end) == date(2028, 2, 29)


def test_a_moment_falls_on_the_day_of_the_zone() -> None:
    late = datetime(2026, 10, 6, 23, 30, tzinfo=UTC)
    assert local_day(late, UTC) == date(2026, 10, 6)
    assert local_day(late, ZoneInfo("Europe/Berlin")) == date(2026, 10, 7)
    assert local_day(datetime(2026, 10, 6, 3, tzinfo=UTC), ZoneInfo("America/New_York")) == date(
        2026, 10, 5
    )


def test_a_shift_keeps_the_month_end_and_a_series_step_only_at_the_ends_of_months() -> None:
    day = date(2026, 9, 30)
    assert Shift(1, Unit.MONTHS).of(day) == date(2026, 10, 31)
    assert step(day, Cadence.MONTHLY, 30) == date(2026, 10, 30)
    assert step(day, Cadence.MONTHLY, 30, month_end=True) == date(2026, 10, 31)
    assert step(date(2026, 9, 28), Cadence.MONTHLY, 30, month_end=True) == date(2026, 10, 31)
    assert Shift(1, Unit.MONTHS).of(date(2026, 2, 28)) == date(2026, 3, 31)
    assert step(date(2026, 2, 28), Cadence.MONTHLY, 30) == date(2026, 3, 28)
