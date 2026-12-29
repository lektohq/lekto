"""Finding values in a document's text: the facts behind a classification's confidence.

A value counts as found only if the text shows it, in one of the usual ways of writing it:
dates in German, English and ISO notation, periods (a month, a calendar week, a quarter, a
year, a span of dates), numbers with German or English separators, currencies as code, symbol
or word. Everything works on a normalised text (see `normalise`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-judge.md`.
"""

import re
import unicodedata
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cached_property
from itertools import pairwise

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.periods import Period
from lekto.core.domain.traced import Traced
from lekto.core.domain.vocabulary import (
    CURRENCY_ABBREVIATIONS,
    CURRENCY_SIGNS,
    CURRENCY_WORDS,
    MONTH_NAMES,
    OTHER_MONTH_SPELLINGS,
    QUARTER_ABBREVIATION,
    QUARTER_WORDS,
    SPAN_WORDS,
    TRUTH_WORDS,
    WEEK_WORDS,
)

# Markdown markup that may sit inside a value (`**84,20 €**`, table pipes).
_MARKUP = re.compile(r"[*_#|`>~]+")
# Three stars or more hide characters (`****4711`, `**** **** 1234`): kept as letters a number
# cannot have alone (`identifiers.MASKED`), not taken for markup; bold is two (`**4711**`).
_STARS = re.compile(r"\*{3,}")
# A word broken at the end of a line: `Rech-\nnung`.
_HYPHENATION = re.compile(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[^\W\d_])")
_WHITESPACE = re.compile(r"\s+")
# A gap between two columns of a line: the parser sets columns apart by two spaces or more and
# the words of running text by one (`LayoutParser`); a tab stands between columns too, and so
# does the `|` between the cells of a Markdown table.
_COLUMN_GAP = re.compile(r"[ \t]*\|[ \t]*|[ \t]{2,}|\t")
COLUMN_GAP = "\t"
"""Where `normalise(..., columns=True)` keeps a gap between two columns of a line."""
LINE_BREAK = "\n"
"""Where `normalise(..., columns=True)` keeps the end of a line."""
UMLAUTS = {"ä": "ae", "ö": "oe", "ü": "ue"}
"""Umlauts (case folded) and how they are written without them."""
_UMLAUTS = str.maketrans(UMLAUTS)


def normalise(text: str, *, columns: bool = False) -> str:
    """Compatibility forms unified (NFKC), lower case (case folding, so `ß` is `ss`),
    hyphenation at line ends and Markdown markup removed (three stars or more, which hide
    characters, become `xxx`), whitespace collapsed. With `columns`, a gap between two columns
    of a line collapses to `COLUMN_GAP` and a line break to `LINE_BREAK` instead of a space:
    the same text at the same places, telling where a value must not run on into the next
    column or line."""
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = _HYPHENATION.sub("", text)
    if columns:
        text = _COLUMN_GAP.sub(COLUMN_GAP, text)
    text = _MARKUP.sub(" ", _STARS.sub("xxx", text))
    return _WHITESPACE.sub(_collapsed if columns else " ", text.casefold()).strip()


_SOFT_HYPHEN = re.compile("\xad")


def traced_normalise(text: str) -> Traced:
    """`normalise(text)` (without `columns`), each of its characters traced to the characters
    of `text` it comes from: where a value found in the normalised text stands in the text."""
    traced = _traced_nfkc(Traced.of(text)).sub(_SOFT_HYPHEN, "").sub(_HYPHENATION, "")
    traced = traced.sub(_STARS, "xxx").sub(_MARKUP, " ")
    folded = traced.text.casefold()
    if len(folded) == len(traced.text):  # each character folded into one
        traced = Traced(folded, traced.start, traced.end)
    else:
        traced = traced.each(str.casefold)
    return traced.sub(_WHITESPACE, " ").strip()


def traced_without_markup(text: str) -> Traced:
    """`without_markup(text)`, each of its characters traced to those of `text`."""
    return Traced.of(text).sub(_MARKUP, " ").sub(_WHITESPACE, " ").strip()


def _traced_nfkc(traced: Traced) -> Traced:
    """NFKC, a character with the combining ones after it at a time, so that each part of the
    result is traced to the characters it comes from."""
    whole = unicodedata.normalize("NFKC", traced.text)
    if whole == traced.text:
        return traced
    grouped = traced.grouped(_begins_group, lambda part: unicodedata.normalize("NFKC", part))
    if grouped.text == whole:
        return grouped
    # Composed across groups (seldom: scripts that join letters that stand alone): the text as
    # NFKC makes it, each character traced to about where it stands.
    length, made = len(traced.text), len(whole)
    places = [min(length - 1, index * length // made) for index in range(made)]
    return Traced(
        whole,
        tuple(traced.start[place] for place in places),
        tuple(traced.end[place] for place in places),
    )


def _begins_group(character: str) -> bool:
    """A character NFKC does not join to the one before it: not combining, no Hangul vowel or
    final consonant."""
    code = ord(character)
    return unicodedata.combining(character) == 0 and not (
        0x1160 <= code <= 0x11FF or 0xD7B0 <= code <= 0xD7FF
    )


def _collapsed(match: re.Match[str]) -> str:
    """A run of whitespace as one character: a line break if it holds one, else a column gap if
    it holds one."""
    run = match.group()
    if "\n" in run:
        return LINE_BREAK
    return COLUMN_GAP if COLUMN_GAP in run else " "


def without_markup(text: str) -> str:
    """Markdown markup removed and whitespace collapsed; case kept."""
    return _WHITESPACE.sub(" ", _MARKUP.sub(" ", text)).strip()


def fold_umlauts(text: str) -> str:
    """`ä` as `ae` and so on, for names written either way; expects normalised text."""
    return text.translate(_UMLAUTS)


# --- dates ------------------------------------------------------------------------------------

_MONTHS = {
    **{
        name.casefold(): number
        for names in MONTH_NAMES.values()
        for number, name in enumerate(names, 1)
    },
    **{
        spelling: number
        for number, spellings in enumerate(OTHER_MONTH_SPELLINGS, 1)
        for spelling in spellings
    },
}
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))
_MONTH = rf"({_MONTH_NAMES})\.?"
_ORDINAL = r"(?:st|nd|rd|th|\.)?"
_DAY = rf"(\d{{1,2}}){_ORDINAL}"
_DATE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, str, str]], ...] = (
    # 31.03.2026, 31.3.26, 31/03/2026, 31-03-2026
    (re.compile(r"(?<![\d.])(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?![\d])"), ("d", "m", "y")),
    # 2026-03-31, 2026/03/31
    (re.compile(r"(?<![\d.])(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?![\d])"), ("y", "m", "d")),
    # 31. März 2026, 31 Mar. 2026, 31st March 2026
    (re.compile(rf"(?<!\d){_DAY}\s*{_MONTH}\s*(\d{{4}})(?!\d)"), ("d", "m", "y")),
    # March 31, 2026; Mar 31st 2026
    (re.compile(rf"\b{_MONTH}\s*{_DAY},?\s*(\d{{4}})(?!\d)"), ("m", "d", "y")),
)

_WORDED_DATES = _DATE_PATTERNS[2:]


def dates_in(text: str) -> set[date]:
    """All dates written in the normalised `text`. A two-digit year gives both its readings
    (`12.03.24`: 1924 and 2024): a date is compared, not guessed (`_years`)."""
    return {day for _, _, days in _dated(text) for day in days}


def has_worded_date(text: str) -> bool:
    """Whether the normalised `text` has a date with its month in words (`31. März 2026`)."""
    return any(pattern.search(text) for pattern, _ in _WORDED_DATES)


def _dated(text: str) -> Iterator[tuple[int, int, tuple[date, ...]]]:
    """The dates of `dates_in` with where they stand in `text`, each place with its readings."""
    for pattern, order in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            parts = dict(zip(order, match.groups(), strict=True))
            month = int(parts["m"]) if parts["m"].isdigit() else _MONTHS[parts["m"]]
            days = tuple(_days(_years(parts["y"]), month, int(parts["d"])))
            if days:
                yield match.start(), match.end(), days


def _days(years: tuple[int, ...], month: int, day: int) -> Iterator[date]:
    for year in years:
        try:
            yield date(year, month, day)
        except ValueError:
            continue


def _years(text: str) -> tuple[int, ...]:
    """The years `text` may mean: two digits mean either century. No fixed year divides them
    (where a choice is needed, the reading nearest to when the document came in counts,
    `nearest`)."""
    year = int(text)
    return (1900 + year, 2000 + year) if len(text) == 2 else (year,)


def nearest(days: Iterable[date], received: date) -> date:
    """Of the readings of one written date, the one nearest to `received`, the day the
    document came in (of two as near, the later)."""
    return min(days, key=lambda day: (abs((day - received).days), -day.toordinal()))


# --- periods ------------------------------------------------------------------------------------


def _words(words: tuple[str, ...]) -> str:
    """Words as alternatives of a pattern, the longest first (`bis zum` before `bis`)."""
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# Between the ends of a span: `01.09.2026 - 30.09.2026`, `1. bis 30. September 2026`.
_TO = rf"\s*(?:-|\u2013|\u2014|{_words(SPAN_WORDS)})\s*"
_YEAR = r"((?:19|20)\d{2})"
_WHOLE_MONTH = rf"(?<![^\W\d_]){_MONTH}(?![^\W\d_])"
"""A month's name as a whole word: "Weimar 2025" is no March, "Mainz" no May."""
_WEEK_WORD = rf"(?:{_words(WEEK_WORDS)})\.?"
_QUARTER_WORD = rf"(?:{_words(QUARTER_WORDS)})"
_QUARTER_SIGN = QUARTER_ABBREVIATION.lower()
_UNCOUNTED = rf"(?=\d)(?<![\d.])(?<!\b{_QUARTER_SIGN})" + "".join(
    rf"(?<!\b{re.escape(word)}{gap})"
    for word in (*WEEK_WORDS, *QUARTER_WORDS)
    for gap in ("", " ", r"\. ")
)
"""Before a day or a month: a number that no word counts (the 4 of `Q4`, the 5 of `KW 5`)."""
# A month, week or quarter with its year, or without one (`für September`, `KW 38`).
_PERIOD_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # September 2026, Sept. 2026, september, 2026
    (
        re.compile(rf"(?<![\d.]\s)(?<![\d.]){_WHOLE_MONTH}(?:,?\s*{_YEAR})?(?![\d])"),
        "month name",
    ),
    # 09/2026, 9.2026 (not inside a date: 01.09.2026)
    (re.compile(rf"(?<![/-]){_UNCOUNTED}(\d{{1,2}})[./]{_YEAR}(?![\d./])"), "month number"),
    # 2026-09 (not a date: 2026-09-30)
    (re.compile(rf"(?<![\d./-]){_YEAR}-(\d{{1,2}})(?![\d]|[-/]\d)"), "iso month"),
    # KW 38/2026, KW 38 2026, Kalenderwoche 38, week 38, 2026
    (re.compile(rf"\b{_WEEK_WORD}\s*(\d{{1,2}})(?:\s*[/,]?\s*{_YEAR})?(?![\d])"), "week"),
    # 38. KW 2026
    (re.compile(rf"(?<![\d.])(\d{{1,2}})\.\s*{_WEEK_WORD}(?:\s*[/,]?\s*{_YEAR})?(?![\d])"), "week"),
    # Q3 2026, Q3/2026, 3. Quartal 2026, quarter 3 2026
    (
        re.compile(rf"\b{_QUARTER_SIGN}([1-4])(?:\s*[/ ]?\s*{_YEAR})?(?![\d])"),
        "quarter",
    ),
    (re.compile(rf"(?<![\d.])([1-4])\.\s*{_QUARTER_WORD}(?:\s*{_YEAR})?(?![\d])"), "quarter"),
    (re.compile(rf"\b{_QUARTER_WORD}\s*([1-4])(?:\s*[/,]?\s*{_YEAR})?(?![\d])"), "quarter"),
    # a year on its own: Lohnsteuerbescheinigung 2025 (not inside a date or a number)
    (re.compile(rf"(?<![\d.,/-]){_YEAR}(?![\d]|[.,/-]\d)"), "year"),
)


def _month_name(group: str) -> str:
    """A month's name as a whole word (`_WHOLE_MONTH`), in the group `group`."""
    return rf"(?<![^\W\d_])(?P<{group}>{_MONTH_NAMES})\.?(?![^\W\d_])"


def _given_year(group: str) -> str:
    return rf"(?P<{group}>(?:19|20)\d{{2}})"


_FIRST_DAY = (
    # 28.08.
    r"(?<![\d.])(?P<first>\d{1,2})\.(?P<first_month>\d{1,2})\.?",
    # 28., 28. August
    rf"{_UNCOUNTED}(?P<first>\d{{1,2}}){_ORDINAL}(?:\s*{_month_name('first_month')})?",
)
_LAST_DAY = (
    # 27.09.2026
    r"(?P<last>\d{1,2})\.(?P<last_month>\d{1,2})\.(?P<year>\d{4}|\d{2})(?!\d)",
    # 27. September 2026
    rf"(?P<last>\d{{1,2}}){_ORDINAL}\s*{_month_name('last_month')}\s*(?P<year>\d{{4}})(?!\d)",
)
# Spans whose start leaves out what the end gives, or that name no days.
_SPAN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # 01.09.-30.09.2026, 1. bis 30. September 2026, 28. August bis 27. September 2026
    *((re.compile(f"{first}{_TO}{last}"), "day") for first in _FIRST_DAY for last in _LAST_DAY),
    # September 1-30, 2026; August 28 to September 27, 2026
    (
        re.compile(
            rf"{_month_name('first_month')}\s*(?P<first>\d{{1,2}}){_ORDINAL}{_TO}"
            rf"(?:{_month_name('last_month')}\s*)?(?P<last>\d{{1,2}})(?:st|nd|rd|th)?,?"
            r"\s+(?P<year>\d{4})(?!\d)"
        ),
        "day",
    ),
    # August bis Oktober 2026, Dezember 2025 bis Januar 2026
    (
        re.compile(
            rf"(?<![\d.]\s)(?<![\d.]){_month_name('first')}(?:,?\s*{_given_year('first_year')})?"
            rf"{_TO}{_month_name('last')},?\s*{_given_year('year')}(?!\d)"
        ),
        "month",
    ),
    # 08/2026 - 10/2026, 08 bis 10/2026 (`08-10/2026` is a date)
    (
        re.compile(
            rf"(?<![/-]){_UNCOUNTED}(?P<first>\d{{1,2}})"
            rf"(?:[./]{_given_year('first_year')}|(?!-)){_TO}"
            rf"(?P<last>\d{{1,2}})[./]{_given_year('year')}(?![\d./])"
        ),
        "month",
    ),
    # Q1 bis Q3 2026, Q1-3/2026, Quartal 1 bis 3 2026
    (
        re.compile(
            rf"\b(?:{_QUARTER_SIGN}|{_QUARTER_WORD}\s*)(?P<first>[1-4])"
            rf"(?:\s*[/ ]?\s*{_given_year('first_year')})?{_TO}"
            rf"(?:{_QUARTER_SIGN}|{_QUARTER_WORD}\s*)?(?P<last>[1-4])"
            rf"\s*[/, ]?\s*{_given_year('year')}(?!\d)"
        ),
        "quarter",
    ),
    # 1. bis 3. Quartal 2026
    (
        re.compile(
            rf"(?<![\d.])(?P<first>[1-4])\.(?:\s*{_QUARTER_WORD}"
            rf"(?:\s*{_given_year('first_year')})?)?{_TO}"
            rf"(?P<last>[1-4])\.\s*{_QUARTER_WORD}\s*{_given_year('year')}(?!\d)"
        ),
        "quarter",
    ),
    # KW 38 bis 40/2026, KW 38 - KW 40 2026
    (
        re.compile(
            rf"\b{_WEEK_WORD}\s*(?P<first>\d{{1,2}})"
            rf"(?:\s*[/,]?\s*{_given_year('first_year')})?{_TO}(?:{_WEEK_WORD}\s*)?"
            rf"(?P<last>\d{{1,2}})\s*[/,]?\s*{_given_year('year')}(?!\d)"
        ),
        "week",
    ),
    # 38. bis 40. KW 2026
    (
        re.compile(
            rf"(?<![\d.])(?P<first>\d{{1,2}})\.(?:\s*{_WEEK_WORD}"
            rf"(?:\s*[/,]?\s*{_given_year('first_year')})?)?{_TO}"
            rf"(?P<last>\d{{1,2}})\.\s*{_WEEK_WORD}\s*[/,]?\s*{_given_year('year')}(?!\d)"
        ),
        "week",
    ),
)
_GAP = re.compile(_TO)
# 28.08., 28. August
_YEARLESS_DAY = re.compile(
    rf"(?<![\d.])\d{{1,2}}(?:\.\d{{1,2}}\.(?!\d)|{_ORDINAL}\s*{_WHOLE_MONTH})"
)


@dataclass(frozen=True)
class _Found:
    """A period written in a text, where it stands, and whether its year was assumed; without
    `period`, a span the calendar does not have (`31.09.-30.10.2026`) or no pattern reads
    (`_unread`)."""

    start: int
    end: int
    period: Period | None
    yearless: bool = False

    @property
    def length(self) -> int:
        return self.end - self.start


def _periods(text: str, reference: date | None = None) -> list[_Found]:
    """The periods written in the normalised `text`: spans of dates, months, calendar weeks,
    quarters, years, single dates as days. One without a year takes that of `reference` (the
    year before if it would lie after it); without `reference` it is left out."""
    found: list[_Found] = []
    dates = sorted(_dated(text))
    for start, end, days in dates:
        found.extend(_Found(start, end, Period.day(day)) for day in days)
    for first, second in pairwise(dates):
        if not _GAP.fullmatch(text[first[1] : second[0]]):
            continue
        # The readings of two-digit years never span a century: `01.12.24 - 31.01.25` is
        # 1924 to 1925 or 2024 to 2025, not 1924 to 2025.
        ambiguous = len(first[2]) > 1 or len(second[2]) > 1
        found.extend(
            _Found(first[0], second[1], Period(start_day, end_day))
            for start_day in first[2]
            for end_day in second[2]
            if start_day <= end_day and not (ambiguous and end_day.year - start_day.year >= 100)
        )
    for pattern, kind in _SPAN_PATTERNS:
        for match in pattern.finditer(text):
            spans = _spans(kind, match.groupdict())
            found.extend(_Found(match.start(), match.end(), span) for span in spans)
            if not spans:
                found.append(_Found(match.start(), match.end(), None))
    for pattern, kind in _PERIOD_PATTERNS:
        for match in pattern.finditer(text):
            item = _period(kind, match.groups(), reference)
            if item is not None:
                found.append(_Found(match.start(), match.end(), *item))
    return found


def _unread(text: str, found: list[_Found]) -> Iterator[_Found]:
    """The spans in `text` that `found` lacks, such as those between two kinds of periods
    (`Q4 bis 31.01.2027`, `September bis 31.10.2026`): neither end is the period written."""
    ends = [(start, end) for start, end, _ in _dated(text)]
    for pattern in (_YEARLESS_DAY, *(pattern for pattern, _ in _PERIOD_PATTERNS)):
        ends.extend(match.span() for match in pattern.finditer(text))
    whole = {(item.start, item.end) for item in found}
    for start, before in ends:
        gap = _GAP.match(text, before)
        for after, end in ends if gap else ():
            if gap and after == gap.end() and (start, end) not in whole:
                yield _Found(start, end, None)


def _spans(kind: str, parts: dict[str, str | None]) -> list[Period]:
    """A span from `_SPAN_PATTERNS`, in each reading of its year; none if the calendar does not
    have it. The start takes the month and year of the end it leaves out, the year before where
    it would lie after the end (`01.12.-31.01.2027`)."""
    first_month = _number_of(parts.get("first_month") or parts.get("last_month"))
    last_month = _number_of(parts.get("last_month") or parts.get("first_month"))
    first, last = _number_of(parts["first"]), _number_of(parts["last"])
    earlier = first_month > last_month if kind == "day" else first > last
    given = parts.get("first_year")
    spans = []
    for year in _years(str(parts["year"])):
        try:
            start = _unit(kind, int(given) if given else year - earlier, first_month, first)
            spans.append(Period(start.start, _unit(kind, year, last_month, last).end))
        except ValueError, ValidationError:
            continue
    return spans


def _number_of(text: str | None) -> int:
    """A number, or that of a month's name; 0 for None."""
    if text is None:
        return 0
    return int(text) if text.isdigit() else _MONTHS[text]


def _unit(kind: str, year: int, month: int, number: int) -> Period:
    """Day `number` of `month`, or month, quarter or week `number` of `year`."""
    match kind:
        case "day":
            return Period.day(date(year, month, number))
        case "month":
            return Period.month(year, number)
        case "quarter":
            return Period.quarter(year, number)
        case _:
            return Period.week(year, number)


def _period(
    kind: str, groups: tuple[str | None, ...], reference: date | None
) -> tuple[Period, bool] | None:
    try:
        match kind:
            case "month name":
                name, year = groups
                return _dated_by(lambda y: Period.month(y, _MONTHS[str(name)]), year, reference)
            case "month number":
                month, year = groups
                return Period.month(int(str(year)), int(str(month))), False
            case "iso month":
                year, month = groups
                return Period.month(int(str(year)), int(str(month))), False
            case "week":
                week, year = groups
                return _dated_by(lambda y: Period.week(y, int(str(week))), year, reference)
            case "quarter":
                quarter, year = groups
                return _dated_by(lambda y: Period.quarter(y, int(str(quarter))), year, reference)
            case "year":
                (year,) = groups
                return Period.year(int(str(year))), False
    except ValueError, ValidationError, KeyError:
        return None
    return None


def _dated_by(
    make: Callable[[int], Period], year: str | None, reference: date | None
) -> tuple[Period, bool] | None:
    """The period of `year`; without one, that of `reference`'s year, or the year before if
    it would start after `reference`."""
    if year is not None:
        return make(int(year)), False
    if reference is None:
        return None
    period = make(reference.year)
    if period.start > reference:
        period = make(reference.year - 1)
    return period, True


def periods_in(text: str) -> set[Period]:
    """All periods written in the normalised `text`, each with its year."""
    return {item.period for item in _periods(text) if item.period is not None and not item.yearless}


def read_period(
    raw: str, reference: date | None = None, *, received: date | None = None
) -> tuple[Period, bool] | None:
    """The period `raw` writes (`September 2026`, `KW 38/2026`, `Q3 2026`, `2025`,
    `01.09.-30.09.2026`, `28. August bis 27. September 2026`, `Q1 bis Q3 2026`, one date as that
    day), and whether its year was assumed: a month, week or quarter without one takes the year
    of `reference` (the document date). Readings inside another one do not count (the days of a
    span, the year of a month); None if there is none, more than one is left, or the span is one
    the calendar does not have or no pattern reads (`_unread`). A two-digit year
    (`01.09.-30.09.26`) leaves its two readings at one place: of those, the one nearest to
    `received` (the day the document came in) counts; without `received`, none."""
    text = normalise(raw)
    found = _periods(text, reference)
    found.extend(_unread(text, found))
    outer = [
        item
        for item in found
        if not any(
            other is not item
            and other.start <= item.start
            and item.end <= other.end
            and other.length > item.length
            for other in found
        )
    ]
    if any(item.period is None for item in outer):
        return None
    readings = {(item.period, item.yearless) for item in outer if item.period is not None}
    if len(readings) == 1:
        return next(iter(readings))
    if readings and received is not None and len({(item.start, item.end) for item in outer}) == 1:
        start = nearest((period.start for period, _ in readings), received)
        return next(reading for reading in readings if reading[0].start == start)
    return None


# --- numbers ----------------------------------------------------------------------------------


def truth_value(text: str) -> bool | None:
    """Yes or no as a document or a model writes it (German, English); None for other text."""
    return TRUTH_WORDS.get(text.strip().casefold())


# Digits with separators between them: `1.234,56`, `1,234.56`, `1 234,56`, `1'234.56`, `84,20`.
_NUMBER = re.compile(r"(?<![\d])\d(?:[\d]|[.,'](?=\d)| (?=\d{3}(?!\d)))*")


def numbers_in(text: str) -> set[Decimal]:
    """All numbers written in the normalised `text`, as absolute values. An ambiguous
    notation (`1.234`: thousand or one point two three four) yields both readings."""
    found: set[Decimal] = set()
    for match in _NUMBER.finditer(text):
        found.update(_readings(match.group()))
    return found


def _readings(token: str) -> set[Decimal]:
    readings: set[Decimal] = set()
    for decimal_mark, groups in ((",", ".' "), (".", ",' ")):
        number = _reading(token, decimal_mark, groups)
        if number is not None:
            readings.add(number)
    # Any prefix that ends before a space may be a number of its own (`Seite 1 234`).
    if " " in token:
        for part in token.split(" "):
            readings.update(_readings(part))
    return readings


def _reading(token: str, decimal_mark: str, groups: str) -> Decimal | None:
    """`token` read with `decimal_mark` and thousands grouped by one of `groups`; None if it
    does not fit that notation."""
    whole, mark, fraction = token.rpartition(decimal_mark)
    if not mark:
        whole = fraction
    elif decimal_mark in whole or not fraction.isdigit():
        return None
    parts = re.split(f"[{re.escape(groups)}]", whole)
    if len(parts) > 1:
        if not 1 <= len(parts[0]) <= 3 or any(len(part) != 3 for part in parts[1:]):
            return None
        if len({separator for separator in whole if separator in groups}) > 1:
            return None
    if not all(part.isdigit() for part in parts):
        return None
    try:
        return Decimal("".join(parts) + ("." + fraction if mark else ""))
    except InvalidOperation:
        return None


def amounts_in(text: str, codes: Collection[str] | None = None) -> set[Decimal]:
    """The numbers the normalised `text` writes as amounts: with two decimal places
    (`620,00`, `1,234.56`), or with a currency or a dash beside them (`620 €`, `eur 620`,
    `620,-`). A bare number (`620`) is none. `codes`: the currency codes that count beside a
    number (`written_codes`; None: every one); an abbreviation (`Fr.`, `kr`) makes no bare
    number an amount."""
    found: set[Decimal] = set()
    for match in _NUMBER.finditer(text):
        readings = _readings(match.group())
        if _beside_currency(text, match.start(), match.end(), codes):
            found.update(readings)
        else:
            found.update(number for number in readings if number.as_tuple().exponent == -2)
    return found


_BEFORE = re.compile(rf"(?:[^\W\d_]+\.?|[{CURRENCY_SIGNS}]) ?$")
_AFTER = re.compile(rf" ?(?:[^\W\d_]+\.?|[{CURRENCY_SIGNS}])")
_DASH_AFTER = re.compile(r"[.,][-\u2013]")


def _beside_currency(text: str, start: int, end: int, codes: Collection[str] | None) -> bool:
    if _DASH_AFTER.match(text, end):
        return True
    before = _BEFORE.search(text[max(0, start - 12) : start])
    after = _AFTER.match(text, end)
    return any(
        currencies_in(found.group().strip(), codes=codes, abbreviations=codes is None)
        for found in (before, after)
        if found is not None
    )


# --- currencies -------------------------------------------------------------------------------

# Active ISO 4217 codes; other three-letter words (BIS, DEN, SIE) are no currency.
_ISO_4217_CODES = """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL
    BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP
    ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR
    IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL
    LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR
    NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD
    SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX
    USD UYU UZS VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
"""
_ISO_4217 = frozenset(_ISO_4217_CODES.split())
_WORD = re.compile(rf"[^\W\d_]+\.?|[{CURRENCY_SIGNS}]")


def is_currency_code(code: str) -> bool:
    """Whether `code` is an active ISO 4217 code (`EUR`), not any three capitals (`PCS`)."""
    return code in _ISO_4217


def currencies_in(
    text: str, *, codes: Collection[str] | None = None, abbreviations: bool = True
) -> set[str]:
    """ISO 4217 codes the normalised `text` shows: as code (`EUR`), sign (`€`) or word
    (`Euro`). `codes`: the codes that count as a word (None: every one); `abbreviations`:
    whether `Fr.`, `sFr`, `kr` count."""
    found: set[str] = set()
    for match in _WORD.finditer(text):
        word = match.group()
        bare = word.rstrip(".")
        for key in (word, bare):
            if abbreviations or key not in CURRENCY_ABBREVIATIONS:
                found.update(CURRENCY_WORDS.get(key, ()))
        code = bare.upper()
        if code in _ISO_4217 and (codes is None or code in codes):
            found.add(code)
    return found


_CODE = re.compile(r"(?<![^\W\d_])[A-Z]{3}(?![^\W\d_])")
_DECIMALS = r"\d(?:[\d.,'\u202f ]*\d)?[.,]\d{2}(?!\d)"
_ABBREVIATION = _words(tuple(CURRENCY_ABBREVIATIONS))
# An abbreviation counts as a currency only right beside an amount with decimals (`Fr. 12.50`,
# `120,00 kr`).
_ABBREVIATED = re.compile(
    rf"(?<![^\W\d_])(?P<before>{_ABBREVIATION}) ?{_DECIMALS}"
    rf"|{_DECIMALS} ?(?P<after>{_ABBREVIATION})(?![^\W\d_])"
)


def written_codes(raw: str) -> frozenset[str]:
    """The ISO 4217 codes `raw` writes in capitals, as a code is written: a word that is one in
    lower case (`all`, `top`, `Sek.`) is none."""
    return frozenset(code for code in _CODE.findall(raw) if code in _ISO_4217)


def text_currencies(raw: str, normalised: str) -> set[str]:
    """The currencies a document's text shows (`raw`, and `normalised` it): its codes in
    capitals, its signs and names of a currency, an abbreviation (`Fr.`, `kr`) only right beside
    an amount with decimals, not beside a time (`Mo. - Fr. 8-12 Uhr`)."""
    found = currencies_in(normalised, codes=written_codes(raw), abbreviations=False)
    for match in _ABBREVIATED.finditer(normalised):
        found.update(CURRENCY_WORDS[match["before"] or match["after"]])
    return found


# --- values as a person or a model writes them ------------------------------------------------

_SIGNS = "-\u2212\u2013"  # hyphen-minus, minus sign, en dash
# A minus standing on its own before or after the number (`-12,50`, `€ -5`, `12,50-`), not
# joined to a word (`R-2026`).
_SIGN_BEFORE = re.compile(rf"(?:^|[\s(:{CURRENCY_SIGNS}])[{_SIGNS}]\s*$")
_SIGN_AFTER = re.compile(rf"\s*[{_SIGNS}](?:$|[\s){CURRENCY_SIGNS}])")


def read_number(
    raw: str, facts: DocumentText | None = None, *, language: str | None = None
) -> Decimal | None:
    """The one number in `raw`, as written: `2.111,68`, `1,234.56`, `84,20`, `-12,50`,
    `12,50-`, `1 234`. None unless `raw` holds exactly one. An ambiguous notation (`1.234`) is
    read the way `facts` shows it; where the text shows both readings (or no text is given),
    the German one, unless `language` is English."""
    text = normalise(raw)
    tokens = list(_NUMBER.finditer(text))
    if len(tokens) != 1:
        return None
    token = tokens[0]
    german = _reading(token.group(), ",", ".' ")
    english = _reading(token.group(), ".", ",' ")
    if german is None or english is None or german == english:
        number = german if german is not None else english
        if number is None:
            return None
    elif facts is not None and facts.has_number(german) != facts.has_number(english):
        number = german if facts.has_number(german) else english
    else:
        number = english if language == "en" else german
    if _SIGN_BEFORE.search(text[: token.start()]) or _SIGN_AFTER.match(text[token.end() :]):
        number = -number
    return number


def read_date(
    raw: str, facts: DocumentText | None = None, *, received: date | None = None
) -> date | None:
    """The one date in `raw`, in any notation `dates_in` reads (`2026-03-12`, `12.03.2026`,
    `12. März 2026`). Of several, the one `facts` shows, if it is just one; else None. A
    two-digit year (`12.03.24`) is one date with two readings: the one `facts` shows, else
    the one nearest to `received` (the day the document came in); without `received`, none."""
    places = [days for _, _, days in _dated(normalise(raw))]
    found = {day for days in places for day in days}
    if len(found) > 1 and facts is not None:
        found = {value for value in found if facts.has_date(value)} or found
    if len(found) == 1:
        return next(iter(found))
    if found and received is not None and len(places) == 1:
        return nearest(found, received)
    return None


def read_amount(
    raw: str,
    facts: DocumentText | None = None,
    *,
    language: str | None = None,
    default: str | None = None,
) -> tuple[Decimal, str] | None:
    """The amount and its currency (ISO 4217) in `raw`, read as `read_number` does: `2.111,68
    EUR`, `€ 84,20`. Without a currency in `raw` (or with one standing for several, `kr`),
    the one currency `facts` shows, or `default` where the text shows none; None if that does
    not settle it."""
    number = read_number(raw, facts, language=language)
    if number is None:
        return None
    codes = currencies_in(normalise(raw))
    if len(codes) != 1 and facts is not None:
        narrowed = codes & facts.currencies if codes else facts.currencies
        if len(narrowed) == 1:
            codes = narrowed
    if not codes and default is not None and (facts is None or not facts.currencies):
        codes = {default}
    if len(codes) != 1:
        return None
    return number, next(iter(codes))


# --- text -------------------------------------------------------------------------------------

SHORTEST_SPACELESS = 8  # characters


def contains(
    text: str, value: str, *, folded: str | None = None, spaceless: str | None = None
) -> bool:
    """Whether the normalised `text` contains `value` (normalised here) as whole words: as is,
    with umlauts written as `ae`/`oe`/`ue`, or, for longer values, ignoring spaces (an IBAN in
    groups). `Z-3` is not in `Z-3141`. `folded` and `spaceless`: those forms of `text`, if
    computed already (`DocumentText`)."""
    needle = normalise(value)
    if not needle:
        return False
    if _whole(needle, text):
        return True
    if _whole(fold_umlauts(needle), fold_umlauts(text) if folded is None else folded):
        return True
    joined = needle.replace(" ", "")
    if len(joined) < SHORTEST_SPACELESS:
        return False
    return joined in (text.replace(" ", "") if spaceless is None else spaceless)


def whole_words(needle: str) -> re.Pattern[str]:
    """Where `needle` stands as whole words: not next to a letter or digit, nor joined to one
    by `-`, `.`, `/` or `,` (`R-2026` is not in `R-2026-0815`, `31` not in `31.03.2026`)."""
    return re.compile(
        r"(?<![^\W_])(?<![^\W_][-./,])" + re.escape(needle) + r"(?![^\W_])(?![-./,][^\W_])"
    )


def _whole(needle: str, text: str) -> bool:
    """`needle` occurs in `text` as whole words (`whole_words`)."""
    return whole_words(needle).search(text) is not None


@dataclass(frozen=True)
class DocumentText:
    """A document's text with what has been found in it, computed once."""

    raw: str

    @classmethod
    def searchable(cls, raw: str) -> DocumentText:
        """The text with the forms `contains` searches computed at once: for a worker thread,
        as the rules read it."""
        text = cls(raw)
        text.folded  # noqa: B018
        text.spaceless  # noqa: B018
        return text

    @classmethod
    def read(cls, raw: str) -> DocumentText:
        """The text with everything in it found at once: for a worker thread."""
        text = cls(raw)
        for name, member in vars(cls).items():
            if isinstance(member, cached_property):
                getattr(text, name)
        return text

    @cached_property
    def normalised(self) -> str:
        return normalise(self.raw)

    @cached_property
    def folded(self) -> str:
        """`normalised` with umlauts written as `ae`/`oe`/`ue`."""
        return fold_umlauts(self.normalised)

    @cached_property
    def spaceless(self) -> str:
        """`normalised` without spaces."""
        return self.normalised.replace(" ", "")

    @cached_property
    def dates(self) -> set[date]:
        return dates_in(self.normalised)

    @cached_property
    def periods(self) -> set[Period]:
        return periods_in(self.normalised)

    @cached_property
    def numbers(self) -> set[Decimal]:
        return numbers_in(self.normalised)

    @cached_property
    def amounts(self) -> set[Decimal]:
        return amounts_in(self.normalised, written_codes(self.raw))

    @cached_property
    def currencies(self) -> set[str]:
        return text_currencies(self.raw, self.normalised)

    def contains(self, value: str) -> bool:
        return contains(self.normalised, value, folded=self.folded, spaceless=self.spaceless)

    def has_date(self, value: date) -> bool:
        return value in self.dates

    def has_period(self, value: Period, reference: date | None = None) -> bool:
        """Whether the text writes the period (`September 2026`, `01.09.-30.09.2026`; with
        `reference`, also without its year), or shows its first and last day as dates."""
        if value in self.periods or (self.has_date(value.start) and self.has_date(value.end)):
            return True
        return reference is not None and any(
            item.period == value for item in _periods(self.normalised, reference)
        )

    def has_number(self, value: Decimal) -> bool:
        return abs(value) in self.numbers

    def has_amount(self, value: Decimal) -> bool:
        """Whether the text writes `value` as an amount (`amounts_in`), not only as a
        number."""
        return abs(value) in self.amounts

    def has_currency(self, code: str) -> bool:
        return code in self.currencies
