"""The document a trigger `date` reaches next, for the rule editor.

- The days a trigger reaches grow with the base date (`DateTrigger.bases`): the document whose
  day comes next is the one with the earliest base date that reaches today or later, today in
  the time zone of `TZ` included. Without one, it is the document whose day passed last.
- It is looked for in the index of the base dates (`DocumentRepository.dated`, `added`), in
  windows of the days reached: the first `FIRST_WINDOW` days long, each next one twice as long,
  up to `HORIZON` days ahead (or back). Of a window only the ids and dates are read; of the
  documents, the first in the order of their day, until one is within the caller's reach.
- Of several documents with the same base date, the first by id.
"""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import batched
from zoneinfo import ZoneInfo

from lekto.core.domain.date_trigger import Bound, DateBase, DateTrigger, day_start
from lekto.core.domain.documents import Document
from lekto.core.domain.ids import DocumentId, SpaceId
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import Reach
from lekto.core.ports.repository import DateColumn, DateSource
from lekto.core.ports.unit_of_work import UnitOfWork

FIRST_WINDOW = 31
"""Days reached the first window holds; each next one holds twice as many."""
HORIZON_YEARS = 100
"""How many years ahead, and back, documents are looked for."""
HORIZON = round(HORIZON_YEARS * 365.25)
"""The same in days."""
CHUNK = 20
"""Documents read at once while looking for the first one within reach."""
_EARLIEST = datetime.min.replace(tzinfo=UTC)
_LATEST = datetime.max.replace(tzinfo=UTC)


@dataclass(frozen=True)
class DateSample:
    """A document for a trigger `date`: its base date `base` reaches `reached`. `passed`: that
    day is before today; no document's day comes, this one's passed last."""

    document: Document
    base: date
    reached: date
    passed: bool


async def date_sample(
    uow: UnitOfWork,
    trigger: DateTrigger,
    *,
    today: date,
    zone: ZoneInfo,
    reach: Reach,
    space: SpaceId | None,
) -> DateSample | None:
    """The document of `space` (None: of every space) within `reach` whose day `trigger`
    reaches next, `today` included; without one, the one whose day passed last; None if no
    document reaches a day within `HORIZON`. `zone`: the time zone of `TZ`, in which the base
    `added` is a day."""
    spaces = reach.spaces if space is None else reach.spaces & {space}
    if not spaces:
        return None
    for back, windows in ((False, _ahead(today)), (True, _back(today))):
        for first, last in windows:
            bases = trigger.bases(first, last)
            if bases is None:
                continue
            if trigger.base is DateBase.ADDED and bases[0] > today:
                continue  # nothing comes in after today
            found = await dated_documents(uow, trigger, *bases, zone, spaces)
            # Ahead the earliest base date first, back the latest; of one date the first id.
            found.sort(key=lambda item: (item[1].toordinal() * (-1 if back else 1), item[0]))
            chosen = await _first_within(uow, found, reach)
            if chosen is not None:
                document, base = chosen
                reached = trigger.reached(base)
                assert reached is not None  # a day of the window
                return DateSample(document, base, reached, passed=reached < today)
    return None


def _ahead(today: date) -> Iterator[tuple[date, date]]:
    """The windows of days from `today` on, each twice as long as the one before."""
    first, size, end = today, FIRST_WINDOW, today + timedelta(days=HORIZON)
    while first <= end:
        last = min(first + timedelta(days=size - 1), end)
        yield first, last
        first, size = last + timedelta(days=1), size * 2


def _back(today: date) -> Iterator[tuple[date, date]]:
    """The windows of days before `today`, from yesterday back, each twice as long."""
    last, size, end = today - timedelta(days=1), FIRST_WINDOW, today - timedelta(days=HORIZON)
    while last >= end:
        first = max(last - timedelta(days=size - 1), end)
        yield first, last
        last, size = first - timedelta(days=1), size * 2


async def dated_documents(
    uow: UnitOfWork,
    trigger: DateTrigger,
    low: date,
    high: date,
    zone: ZoneInfo,
    spaces: Collection[SpaceId] | None,
) -> list[tuple[DocumentId, date]]:
    """The documents of `spaces` (None: of every space) whose base date for `trigger` lies from
    `low` to `high`, each with it; `zone`: the time zone in which the base `added` is a day. The
    first and the last day of the calendar reach to its first and last moment."""
    if trigger.base is DateBase.ADDED:
        start = _EARLIEST if low == date.min else day_start(low, zone)
        end = _LATEST if high == date.max else day_start(high + timedelta(days=1), zone)
        added = await uow.documents.added(start, end, spaces=spaces)
        return [(id, local_day(at, zone)) for id, at in added]
    return await uow.documents.dated(date_source(trigger), low, high, spaces=spaces)


def date_source(trigger: DateTrigger) -> DateSource:
    """Where documents hold the base date of `trigger` (not `added` nor the run's day)."""
    match trigger.base:
        case DateBase.RESUBMISSION:
            return DateSource(column=DateColumn.RESUBMISSION)
        case DateBase.RETENTION:
            return DateSource(column=DateColumn.RETENTION)
        case DateBase.FIELD:
            return DateSource(trigger.field_id, end=trigger.bound is Bound.END)
    return DateSource()


async def _first_within(
    uow: UnitOfWork, ordered: Sequence[tuple[DocumentId, date]], reach: Reach
) -> tuple[Document, date] | None:
    """The first of `ordered` within `reach` (where the caller only reads, a green one), with
    its date."""
    for chunk in batched(ordered, CHUNK, strict=False):
        documents = await uow.documents.find_many([id for id, _ in chunk])
        for id, base in chunk:
            document = documents.get(id)
            if document is not None and reach.allows(document):
                return document, base
    return None
