"""Reckoning with days: a date shifted by days, weeks, months or years (`shift`), then, if
wanted, to the end of its month, quarter or year (`end_of`). The filters `shift` and `end_of` of
templates use them (`{{ document_date | shift: '14 days' }}`).

A shift by months or years keeps the day of the month where the target month has it, else takes
its last day (31 January and a month: 28 February); the last day of a month stays the last day
of a month (30 September and a month: 31 October; `periods.add_months` with `keep_end`). A
series does not step that way: it keeps the day, or takes the end of every month where its
documents are of the ends of months (`series.step`).

Why it is built so: `.knowledge/architecture/templates.md`."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Self
from zoneinfo import ZoneInfo

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.periods import add_months, last_day

UTC_ZONE = ZoneInfo("UTC")
"""Where `TZ` names no time zone, days are counted in UTC."""

MAX_SHIFT = 100_000
"""The most days, weeks, months or years one shift may move a date."""


class Unit(StrEnum):
    DAYS = "days"
    WEEKS = "weeks"
    MONTHS = "months"
    YEARS = "years"


class End(StrEnum):
    """The period whose last day `end_of` takes."""

    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"


_SHIFT = re.compile(r"\s*(?P<count>[+-]?\s*\d{1,6})\s+(?P<unit>[a-z]+?)s?\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Shift:
    """So many days, weeks, months or years, later (positive) or earlier (negative)."""

    count: int
    unit: Unit

    @classmethod
    def parse(cls, text: str) -> Self:
        """A shift as a template writes it: `14 days`, `-3 months`, `+1 year` (the unit in the
        singular or plural). ValidationError naming the forms if it is none."""
        found = _SHIFT.fullmatch(text)
        unit = f"{found.group('unit').lower()}s" if found else ""
        if found is None or unit not in Unit:
            raise ValidationError(
                f"{text!r:.40} is no shift: a number and days, weeks, months or years"
                " ('14 days', '-3 months')"
            )
        count = int(found.group("count").replace(" ", ""))
        if abs(count) > MAX_SHIFT:
            raise ValidationError(f"a shift moves at most {MAX_SHIFT} {unit}")
        return cls(count, Unit(unit))

    def of(self, day: date) -> date:
        """`day` shifted. ValidationError if the result lies outside the years 1 to 9999."""
        try:
            match self.unit:
                case Unit.DAYS:
                    return day + timedelta(days=self.count)
                case Unit.WEEKS:
                    return day + timedelta(weeks=self.count)
                case Unit.MONTHS:
                    return add_months(day, self.count, keep_end=True)
                case Unit.YEARS:
                    return add_months(day, 12 * self.count, keep_end=True)
        except OverflowError, ValueError:
            pass
        raise ValidationError(f"{day.isoformat()} shifted by {self.count} {self.unit} is no date")


def parse_end(text: str) -> End:
    """The period `end_of` names: `month`, `quarter` or `year`; ValidationError if none."""
    try:
        return End(text.strip().lower())
    except ValueError:
        raise ValidationError(f"{text!r:.40} is no period: month, quarter or year") from None


def end_of(day: date, end: End) -> date:
    """The last day of the month, quarter or year of `day`."""
    match end:
        case End.MONTH:
            last = day.month
        case End.QUARTER:
            last = (day.month - 1) // 3 * 3 + 3
        case End.YEAR:
            last = 12
    return last_day(day.year, last)
