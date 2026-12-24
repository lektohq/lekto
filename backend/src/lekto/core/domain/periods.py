"""Periods: spans of days, both ends included, such as the month a time sheet is about."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from typing import Self

from lekto.core.domain.errors import ValidationError

_DAY = r"\d{4}-\d{2}-\d{2}"
_NOTATION = re.compile(
    rf"(?P<day>{_DAY})|(?P<start>{_DAY})/(?P<end>{_DAY})"
    r"|(?P<year>\d{4})(?:-Q(?P<quarter>\d)|-W(?P<week>\d{2})|-(?P<month>\d{2}))?"
)
"""The forms of `Period.notation`."""


def local_day(moment: datetime, zone: tzinfo) -> date:
    """The day of `moment` in `zone`."""
    return moment.astimezone(zone).date()


def dated_day(document_date: date | None, came: datetime, zone: tzinfo) -> date:
    """The day a document stands for: its document date, else the day in `zone` (`TZ`) it came
    in."""
    return document_date or local_day(came, zone)


def last_day(year: int, month: int) -> date:
    """The last day of the month. ValueError if the calendar has no such month."""
    return date(year, month, calendar.monthrange(year, month)[1])


def add_months(day: date, months: int, *, keep_end: bool) -> date:
    """`day` `months` later (earlier if negative): the same day of the month where that month
    has it, else its last. With `keep_end`, the last day of a month stays the last day of a
    month. ValueError if the result lies outside the years 1 to 9999."""
    index = day.month - 1 + months
    last = last_day(day.year + index // 12, index % 12 + 1)
    if keep_end and day == last_day(day.year, day.month):
        return last
    return last.replace(day=min(day.day, last.day))


class PeriodKind(StrEnum):
    """What a period is, by its ends: one day, a calendar week (Monday to Sunday), a month, a
    quarter, a year, or any other span."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"
    SPAN = "span"


@dataclass(frozen=True)
class Period:
    """A span of days, both ends included: `Period(date(2026, 9, 1), date(2026, 9, 30))` is
    September 2026, a day has `start == end`. What it is (`kind`) follows from its ends."""

    start: date
    end: date

    def __post_init__(self) -> None:
        for end in (self.start, self.end):
            if not isinstance(end, date) or isinstance(end, datetime):
                raise ValidationError(f"a period's ends must be dates, got {end!r}")
        if self.end < self.start:
            raise ValidationError(f"a period cannot end before it starts: {self}")

    def __str__(self) -> str:
        return f"{self.start.isoformat()}/{self.end.isoformat()}"

    @classmethod
    def between(cls, start: date | None, end: date | None) -> Self | None:
        """The days from `start` to `end`, both included, either end open (from the first day
        or to the last there is); None with both open."""
        if start is None and end is None:
            return None
        return cls(start or date.min, end or date.max)

    @classmethod
    def day(cls, day: date) -> Self:
        return cls(day, day)

    @classmethod
    def week(cls, year: int, week: int) -> Self:
        """Calendar week `week` of `year` (ISO 8601: Monday to Sunday)."""
        start = date.fromisocalendar(year, week, 1)
        return cls(start, start + timedelta(days=6))

    @classmethod
    def month(cls, year: int, month: int) -> Self:
        return cls(date(year, month, 1), last_day(year, month))

    @classmethod
    def quarter(cls, year: int, quarter: int) -> Self:
        if not 1 <= quarter <= 4:
            raise ValidationError(f"no quarter {quarter}")
        last = quarter * 3
        return cls(date(year, last - 2, 1), last_day(year, last))

    @classmethod
    def year(cls, year: int) -> Self:
        return cls(date(year, 1, 1), date(year, 12, 31))

    @property
    def kind(self) -> PeriodKind:
        start, end = self.start, self.end
        if start == end:
            return PeriodKind.DAY
        if start.isoweekday() == 1 and end == start + timedelta(days=6):
            return PeriodKind.WEEK
        if start.day == 1 and end.year == start.year:
            if end == Period.month(start.year, start.month).end:
                return PeriodKind.MONTH
            if start.month % 3 == 1 and end == Period.quarter(start.year, self.quarter_number).end:
                return PeriodKind.QUARTER
            if start.month == 1 and end == date(start.year, 12, 31):
                return PeriodKind.YEAR
        return PeriodKind.SPAN

    @property
    def quarter_number(self) -> int:
        """The quarter the start falls in, 1 to 4."""
        return (self.start.month - 1) // 3 + 1

    @property
    def iso_week(self) -> tuple[int, int]:
        """The ISO 8601 year and week of the start (the year of the week, which differs from
        the calendar year around New Year)."""
        year, week, _ = self.start.isocalendar()
        return year, week

    @property
    def notation(self) -> str:
        """The period in ISO 8601, a quarter as `2026-Q3`: `2026`, `2026-Q3`, `2026-09`,
        `2026-W38`, a day as `2026-09-15`, else its ends, `2026-09-01/2026-09-14`."""
        start = self.start
        match self.kind:
            case PeriodKind.DAY:
                return start.isoformat()
            case PeriodKind.WEEK:
                year, week = self.iso_week
                return f"{year}-W{week:02d}"
            case PeriodKind.MONTH:
                return f"{start:%Y-%m}"
            case PeriodKind.QUARTER:
                return f"{start.year}-Q{self.quarter_number}"
            case PeriodKind.YEAR:
                return str(start.year)
        return str(self)

    @classmethod
    def from_notation(cls, text: str) -> Self | None:
        """The period `notation` writes (`2026`, `2026-Q3`, `2026-09`, `2026-W38`, `2026-09-15`,
        `2026-09-01/2026-09-14`); None for text in no such form. ValidationError for text in one
        of them that names no period (`2026-Q5`, `2027-W53`, `2026-02-30/2026-03-01`): it is not
        to be read another way."""
        found = _NOTATION.fullmatch(text.strip())
        if found is None:
            return None
        year = int(found["year"]) if found["year"] else 0
        try:
            if found["quarter"]:
                return cls.quarter(year, int(found["quarter"]))
            if found["week"]:
                return cls.week(year, int(found["week"]))
            if found["month"]:
                return cls.month(year, int(found["month"]))
            if found["day"]:
                return cls.day(date.fromisoformat(found["day"]))
            if found["start"]:
                return cls(date.fromisoformat(found["start"]), date.fromisoformat(found["end"]))
            return cls.year(year)
        except ValueError, ValidationError:
            raise ValidationError(f"{text.strip()!r} names no period") from None

    def overlaps(self, other: Period) -> bool:
        return self.start <= other.end and other.start <= self.end
