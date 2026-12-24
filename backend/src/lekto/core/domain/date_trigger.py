"""The trigger `date` of a rule: a date of the document is reached
(`.knowledge/plans/date-trigger.md`).

A rule with it names one base date of the document (`DateBase`: the document date, the day it
was added, a date field, the start or end of a period field) and how to reach the day it runs
on from there: shifted by days, weeks, months or years, then, if wanted, to the end of the
month, quarter or year (`dates`). "14 days before 'cancellable by'" is the field, shifted by
-14 days.

Every step is monotonic: a later base never reaches an earlier day. So the base days that reach
the days of a window are one range of days too (`DateTrigger.bases`), and the run finds the
documents by their base date in it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo

from lekto.core.domain.dates import End, Shift, end_of
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import DocumentId, FieldId, RuleId
from lekto.core.domain.periods import Period, local_day
from lekto.core.domain.retention import KEPT_FOR_GOOD
from lekto.core.domain.templates import TRIGGER_VALUES, TemplateValue


class DateBase(StrEnum):
    """The date of the document a rule with the trigger `date` counts from."""

    DOCUMENT_DATE = "document_date"
    ADDED = "added"  # the day it came in (`Document.created_at`), in the time zone of `TZ`
    FIELD = "field"  # a date field, or the start or end of a period field (`Bound`)
    RESUBMISSION = "resubmission"  # the day of its resubmission (`domain.resubmission`)
    RETENTION = "retention"  # its retention date (`domain.retention`); never for good
    # The day the rule runs: only for the day the action `set_resubmission` sets, not a trigger.
    RUN_DAY = "run_day"


DOCUMENT_BASES = frozenset(base for base in DateBase if base is not DateBase.RUN_DAY)
"""The bases that are dates of the document: those the trigger `date` counts from."""


class Bound(StrEnum):
    """Which day of a period field."""

    START = "start"
    END = "end"


def base_name(base: DateBase, key: str | None = None, bound: Bound | None = None) -> str:
    """A base date by name, as the event `document.date_reached` names the date: `document_date`
    and `added`, a date field `field.<key>`, a period field's start or end `field.<key>.start`
    or `.end`."""
    if base is not DateBase.FIELD:
        return base.value
    name = f"{base.value}.{key}"
    return name if bound is None else f"{name}.{bound.value}"


_LABELS = {
    "de": {
        DateBase.DOCUMENT_DATE: "Dokumentdatum",
        DateBase.ADDED: "Hinzugefügt",
        DateBase.RESUBMISSION: "Wiedervorlage",
        DateBase.RETENTION: "Aufbewahren bis",
        DateBase.RUN_DAY: "Tag des Laufs",
        Bound.START: "Beginn",
        Bound.END: "Ende",
    },
    "en": {
        DateBase.DOCUMENT_DATE: "Document date",
        DateBase.ADDED: "Added",
        DateBase.RESUBMISSION: "Resubmission",
        DateBase.RETENTION: "Retain until",
        DateBase.RUN_DAY: "Day of the run",
        Bound.START: "start",
        Bound.END: "end",
    },
}


@dataclass(frozen=True, kw_only=True)
class DateTrigger:
    """When a rule with the trigger `date` runs on a document: on the day its base date reaches
    (`reached`). `field_id` names the field of the base `field`, `bound` the day of a period
    field (the caller checks the field's type, `rules.check_fields`). `shift` None: on the day
    itself; `end_of` None: on the shifted day."""

    base: DateBase
    field_id: FieldId | None = None
    bound: Bound | None = None
    shift: Shift | None = None
    end_of: End | None = None

    def __post_init__(self) -> None:
        if (self.base is DateBase.FIELD) != (self.field_id is not None):
            raise ValidationError("field_id is given exactly for the base 'field'")
        if self.bound is not None and self.base is not DateBase.FIELD:
            raise ValidationError("bound is given for the base 'field' only")
        if self.shift is not None and self.shift.count == 0:
            object.__setattr__(self, "shift", None)  # on the day itself

    def reached(self, base: date) -> date | None:
        """The day a document whose base date is `base` reaches; None beyond the calendar."""
        try:
            day = base if self.shift is None else self.shift.of(base)
        except ValidationError:
            return None
        return day if self.end_of is None else end_of(day, self.end_of)

    def bases(self, first: date, last: date) -> tuple[date, date] | None:
        """The base days that reach a day from `first` to `last`, both included: one range,
        as every step is monotonic; None if no base day reaches one."""
        low = _search(lambda day: self._position(day) >= first.toordinal(), first_true=True)
        high = _search(lambda day: self._position(day) <= last.toordinal(), first_true=False)
        if low is None or high is None or low > high:
            return None
        return date.fromordinal(low), date.fromordinal(high)

    def _position(self, ordinal: int) -> float:
        """Where the base day `ordinal` reaches, as an ordinal; beyond the calendar on the side
        the shift goes to."""
        day = self.reached(date.fromordinal(ordinal))
        if day is not None:
            return day.toordinal()
        assert self.shift is not None  # only a shift leaves the calendar
        return float("inf") if self.shift.count > 0 else float("-inf")

    def base_of(
        self,
        document_date: date | None,
        fields: Mapping[FieldId, object],
        added: datetime,
        zone: ZoneInfo,
        *,
        resubmission: date | None = None,
        retention: date | None = None,
        today: date | None = None,
    ) -> date | None:
        """The base date of a document with `document_date`, the values `fields`, added at
        `added`, with the resubmission day `resubmission` and the retention date `retention`
        (`KEPT_FOR_GOOD`: never reached): the day in `zone` for the base `added`, `today`
        for the base `run_day`; None where it has none."""
        match self.base:
            case DateBase.DOCUMENT_DATE:
                return document_date
            case DateBase.ADDED:
                return local_day(added, zone)
            case DateBase.RESUBMISSION:
                return resubmission
            case DateBase.RETENTION:
                return None if retention == KEPT_FOR_GOOD else retention
            case DateBase.RUN_DAY:
                return today
        value = fields.get(self.field_id) if self.field_id is not None else None
        if isinstance(value, Period):
            return value.end if self.bound is Bound.END else value.start
        return value if isinstance(value, date) else None

    def base_of_document(
        self,
        document: Document,
        zone: ZoneInfo,
        today: date | None = None,
        *,
        fields: Mapping[FieldId, object] | None = None,
    ) -> date | None:
        """The base date of `document` (`base_of`), with the values `fields` over its own."""
        return self.base_of(
            document.document_date,
            {**document.fields, **(fields or {})},
            document.created_at,
            zone,
            resubmission=document.resubmission_day,
            retention=document.retain_until,
            today=today,
        )

    def day_of(self, document: Document, zone: ZoneInfo) -> tuple[date, date] | None:
        """The base date of `document` and the day it reaches; None where it has no such date, or
        one that reaches beyond the calendar."""
        base = self.base_of_document(document, zone)
        reached = None if base is None else self.reached(base)
        return None if base is None or reached is None else (base, reached)

    def trigger_values(
        self,
        base: date,
        reached: date,
        definitions: Mapping[FieldId, FieldDefinition],
        language: str,
    ) -> dict[str, TemplateValue]:
        """What the rule's templates see as `trigger` when its base date `base` reaches `reached`
        (`values`); `language`: in which a base that is no field is named."""
        field = None if self.field_id is None else definitions.get(self.field_id)
        label = self.label(None if field is None else field.name, language)
        return self.values(label, base, reached)

    def values(self, label: str, base: date, reached: date) -> dict[str, TemplateValue]:
        """What the rule's templates see as `trigger` when the day is reached: the base by
        name (`date`, `label`), the base date (`day`) and the day reached (`reached`)."""
        return dict(zip(TRIGGER_VALUES, (label, base, reached), strict=True))

    def label(self, field: str | None, language: str) -> str:
        """The base as a person reads it, for templates (`trigger.date`): the field's name
        (`field`), of a period with its day, else the word of `language` (German or English)."""
        words = _LABELS.get(language, _LABELS["en"])
        if self.base is not DateBase.FIELD:
            return words[self.base]
        name = field or str(self.field_id)
        return name if self.bound is None else f"{name} ({words[self.bound]})"


_FIRST, _LAST = date.min.toordinal(), date.max.toordinal()


def _search(holds: Callable[[int], bool], *, first_true: bool) -> int | None:
    """Over the days of the calendar, where `holds` (monotonic) changes: with `first_true`, the
    first day it holds on (it holds from there on), else the last one (it holds up to there);
    None if there is none."""
    low, high = _FIRST, _LAST
    if first_true:
        if not holds(high):
            return None
        while low < high:
            middle = (low + high) // 2
            if holds(middle):
                high = middle
            else:
                low = middle + 1
        return low
    if not holds(low):
        return None
    while low < high:
        middle = (low + high + 1) // 2
        if holds(middle):
            low = middle
        else:
            high = middle - 1
    return low


@dataclass(frozen=True)
class DateMark:
    """A rule with the trigger `date` ran on a document for the day its date reached (`day`):
    it does not run there again for that day. `pending`: the document was not done with
    processing then; a later run takes it once it is, as long as its date still reaches `day`."""

    rule_id: RuleId
    document_id: DocumentId
    day: date
    pending: bool = False


@dataclass(frozen=True)
class DateRun:
    """The last run of the dates: the day it ran for (in the time zone of `TZ`) and when."""

    day: date
    at: datetime


def day_start(day: date, zone: ZoneInfo) -> datetime:
    """The moment `day` begins in `zone`, as it is stored (UTC)."""
    return datetime.combine(day, time(), zone).astimezone(ZoneInfo("UTC"))


def next_run(now: datetime, at: time, zone: ZoneInfo) -> datetime:
    """The next time of day `at` in `zone` after `now` (UTC). A time the clock skips when it
    changes comes an hour later that day, one it repeats comes the first time."""
    today = local_day(now, zone)
    for offset in range(3):
        day = date.fromordinal(today.toordinal() + offset)
        moment = datetime.combine(day, at, zone).astimezone(ZoneInfo("UTC"))
        if moment > now:
            return moment
    raise AssertionError("a time of day comes within three days")
