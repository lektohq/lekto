"""The numbers of the page "System" about the automation: how the
documents went through their first run, what became of them, how long it took, and how people
judged what the automation set at their first decision on a field, overall and per signal
(`domain.first_runs`). For the channels and the period the viewer chooses (by default the web,
the API and mail, 12 months); the numbers are the whole system's, every user sees them, and they
name no document.

Counted live in the database (`ProcessingFacts`) and kept for a minute.

Why it is built so: `.knowledge/architecture/system-page.md`.
"""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import DOCUMENT_DATE, field_id_of, field_key
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.first_runs import FACTS, JUDGED_FIELDS, RELATIONS, FieldVerdict, Verdict
from lekto.core.domain.holder_evaluation import Case, HolderEvaluation, HolderOutcome, evaluate
from lekto.core.domain.identifiers import CONTACT_KINDS, IdentifierKind
from lekto.core.domain.ids import ContactId, FieldId
from lekto.core.domain.periods import local_day
from lekto.core.domain.pipeline import NODES, Lane, Node
from lekto.core.domain.reasons import Action
from lekto.core.domain.rights import Actor
from lekto.core.domain.statistics import percentiles
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import (
    MICROSECOND,
    DecidedVia,
    DocumentFilter,
    FactsScope,
    LaneCount,
)
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._access import load_actor, require_admin
from lekto.core.services._kept import Kept

DEFAULT_CHANNELS = frozenset({Channel.WEB, Channel.API, Channel.MAIL, Channel.FOLDER})
HISTORY_MONTHS = 12
"""The months of the history, for the periods that end now; all time goes back to the first."""
MAX_CASES = 100
"""Cases behind one number of the holders' evaluation at most."""
ALL_MONTHS = 60
"""How far the history of all time looks back, at most, in months; the counts of all time are
not bounded."""


class Period(StrEnum):
    """The period the numbers cover, up to now: 30 days, the current month and the eleven
    before it, or all time."""

    DAYS_30 = "30d"
    MONTHS_12 = "12m"
    ALL = "all"


@dataclass(frozen=True)
class Times:
    """Middle values of durations, one per document: median and 90th percentile (by nearest
    rank), over `count` documents; None without any."""

    count: int
    median: timedelta | None
    p90: timedelta | None

    @classmethod
    def of(cls, micros: Sequence[int]) -> Times:
        median, p90 = percentiles(micros, (0.5, 0.9))
        return cls(len(micros), _time(median), _time(p90))


@dataclass(frozen=True)
class Flow:
    """How many documents whose first run stopped in `first_lane` lie in `lane` now (None:
    being processed again)."""

    first_lane: Lane
    lane: Lane | None
    count: int


@dataclass(frozen=True)
class Month:
    """The documents whose first run stopped in the month from `start` (the viewer's time
    zone), by first lane."""

    start: date
    lanes: Mapping[Lane, int]


@dataclass(frozen=True)
class FieldVerdicts:
    """The verdicts on a field (`field:<id>` with the custom field's `name`): how many of each
    kind; `early` decided before the first run stopped, counted apart (nothing was judged)."""

    field: str
    name: str | None
    counts: Mapping[Verdict, int]
    early: int = 0

    @property
    def decided(self) -> int:
        return sum(self.counts.values())


@dataclass(frozen=True)
class AutomationReport:
    """The tab "Automation": `lanes` the documents by the lane of their first run; `flow` what
    became of them; `decided` how many of them a person decided a field of, `untouched` the
    green ones nobody decided ("not contradicted", no hit); the history by month; the times of
    the first runs (`duration` up to the first stop, with the waits; `work` the sum of the
    steps; per node in graph order); the verdicts per field, by when they were decided."""

    channels: frozenset[Channel]
    period: Period
    since: datetime | None
    via: DecidedVia | None
    lanes: Mapping[Lane, int]
    flow: tuple[Flow, ...]
    decided: int
    untouched: int
    months: tuple[Month, ...]
    duration: Times
    work: Times
    steps: Mapping[Node, Times]
    fields: tuple[FieldVerdicts, ...]


@dataclass(frozen=True)
class SignalHits:
    """How often `signal` named the value a person decided for `field` (`hits`) or another
    (`misses`); `decided` the decisions on the field (whether the signal named one or not)."""

    field: str
    signal: Node
    hits: int
    misses: int
    decided: int


@dataclass(frozen=True)
class SignalReport:
    """The hit rates of the signals per field, by when the decisions were made, and how
    (`via`)."""

    channels: frozenset[Channel]
    period: Period
    since: datetime | None
    via: DecidedVia | None
    signals: tuple[SignalHits, ...]


VALUES_DAYS = 90
"""The days a field's values look back (`AutomationService.field_values`)."""
VALUES_SHOWN = 20
"""The latest values of a field shown at most."""
VALUES_LOOKED_AT = 200
"""The latest values of a field looked at, of which those on readable documents are shown."""


@dataclass(frozen=True)
class FieldValue:
    """A verdict on a field that keeps its values, and its document."""

    verdict: FieldVerdict
    document: Document


@dataclass(frozen=True)
class FieldValues:
    """What became of a field's values since `since`: the verdicts by kind, the latest ones."""

    since: datetime
    counts: Mapping[Verdict, int]
    latest: tuple[FieldValue, ...]


class AutomationService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, *, zone: ZoneInfo) -> None:
        """`zone` (`TZ`): of the day a document without a date came in (`holders`); the reports
        count in the zone they are asked for."""
        self._uow = uow
        self._clock = clock
        self._zone = zone
        self._kept = Kept(clock)

    async def report(
        self,
        actor: Actor,
        *,
        channels: Collection[Channel] = DEFAULT_CHANNELS,
        period: Period = Period.MONTHS_12,
        via: DecidedVia | None = None,
        zone: tzinfo,
    ) -> AutomationReport:
        """The numbers of the tab "Automation"; months in the time zone `zone`. `via`: the
        verdicts, and the documents counted as decided, made a session or a token (None:
        either); the lanes, and the green documents nobody touched, count every decision."""
        chosen = frozenset(channels)
        await self._actor(actor)

        async def count() -> AutomationReport:
            now = self._clock.now()
            since = _since(period, now, zone)
            scope = FactsScope(channels=chosen, since=since)
            made = FactsScope(channels=chosen, since=since, via=via)
            starts = _month_starts(now, zone, ALL_MONTHS if period is Period.ALL else None)
            async with self._uow() as uow:
                lanes = await uow.processing_facts.lane_counts(scope)
                history = await uow.processing_facts.lanes_by_period(
                    FactsScope(channels=chosen, since=None), [_utc(start, zone) for start in starts]
                )
                by = lanes if via is None else await uow.processing_facts.lane_counts(made)
                times = await uow.processing_facts.run_times(scope)
                verdicts = await uow.processing_facts.verdict_counts(made)
                names = {item.id: item.name for item in await uow.fields.list_all()}
            return AutomationReport(
                channels=chosen,
                period=period,
                since=since,
                via=via,
                lanes=_by_first_lane(lanes),
                flow=_flow(lanes),
                decided=sum(item.count for item in by if item.decided),
                untouched=sum(
                    item.count
                    for item in lanes
                    if item.first_lane is Lane.GREEN and not item.decided
                ),
                months=_months(starts, history, trim=period is Period.ALL),
                duration=Times.of(times.durations),
                work=Times.of(times.work),
                steps={node: Times.of(times.steps[node]) for node in NODES if node in times.steps},
                fields=_fields(verdicts, names),
            )

        return await self._kept.get(("report", chosen, period, via, str(zone)), count)

    async def signals(
        self,
        actor: Actor,
        *,
        channels: Collection[Channel] = DEFAULT_CHANNELS,
        period: Period = Period.MONTHS_12,
        via: DecidedVia | None = None,
        zone: tzinfo,
    ) -> SignalReport:
        """The hit rates of the signals per field. The date has no candidates of the signals;
        the language model alone reads it, so its verdicts are the model's hits: taken over or
        accepted a hit, corrected a miss, added (the model had none) neither. `via`: the
        decisions made in a session or over a token (None: either)."""
        chosen = frozenset(channels)
        await self._actor(actor)

        async def count() -> SignalReport:
            since = _since(period, self._clock.now(), zone)
            scope = FactsScope(channels=chosen, since=since, via=via)
            async with self._uow() as uow:
                counts = await uow.processing_facts.signal_counts(scope)
                verdicts = await uow.processing_facts.verdict_counts(scope)
            decided: dict[str, int] = defaultdict(int)
            for (field, verdict), number in verdicts.items():
                if verdict is not Verdict.EARLY:
                    decided[field] += number
            hits = [
                SignalHits(field, signal, item.hits, item.misses, decided[field])
                for (field, signal), item in counts.items()
            ]
            dated = verdicts.get((DOCUMENT_DATE, Verdict.TAKEN), 0) + verdicts.get(
                (DOCUMENT_DATE, Verdict.ACCEPTED), 0
            )
            missed = verdicts.get((DOCUMENT_DATE, Verdict.CORRECTED), 0)
            if dated or missed:
                hits.append(
                    SignalHits(
                        DOCUMENT_DATE, Node.SIGNAL_LLM, dated, missed, decided[DOCUMENT_DATE]
                    )
                )
            hits.sort(key=lambda item: (_field_order(item.field), NODES.index(item.signal)))
            return SignalReport(chosen, period, since, via, tuple(hits))

        return await self._kept.get(("signals", chosen, period, via, str(zone)), count)

    async def holders(self, actor: Actor) -> HolderEvaluation:
        """The holders and the open list's recommendations against the decisions at the
        contacts (`domain.holder_evaluation`; admins only)."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.EVALUATE_HOLDERS)

        async def count() -> HolderEvaluation:
            async with self._uow() as uow:
                contacts = await uow.contacts.list_all()
                sightings = await uow.document_facts.sightings(CONTACT_KINDS, zone=self._zone)
            return evaluate(contacts, sightings)

        return await self._kept.get(("holders",), count)

    async def holder_cases(
        self, actor: Actor, measure: IdentifierKind | None, outcome: HolderOutcome
    ) -> tuple[list[Case], dict[ContactId, str]]:
        """The decisions behind one number of `holders` (admins): measured by the holders of
        `measure` (None: the recommendation) with `outcome`, at most `MAX_CASES`, with the names
        of their contacts."""
        evaluation = await self.holders(actor)
        cases = [
            case for case in evaluation.cases if case.measure == measure and case.outcome is outcome
        ][:MAX_CASES]
        async with self._uow() as uow:
            contacts = await uow.contacts.list_all()
        wanted = {case.contact for case in cases}
        return cases, {contact.id: contact.name for contact in contacts if contact.id in wanted}

    async def field_values(self, actor: Actor, field: FieldId) -> FieldValues:
        """What became of the values the automation read for the custom field `field` in the
        last `VALUES_DAYS` days: the verdicts by kind (early ones left out), and the latest of
        those that keep their values (`FieldVerdict.read`, `kept`) on documents within the
        caller's reach, at most `VALUES_SHOWN`, with each document's title and date.
        NotFoundError for a field that does not exist."""
        since = self._clock.now() - timedelta(days=VALUES_DAYS)
        key = field_key(field)
        async with self._uow() as uow:
            await load_actor(uow, actor)
            await uow.fields.get(field)
            counts = await uow.processing_facts.verdict_counts(FactsScope(since=since))
            latest = await uow.processing_facts.values_of_field(key, since, VALUES_LOOKED_AT)
            hexes = frozenset(verdict.document_id.hex for verdict in latest)
            readable = (
                await uow.documents.query_visible(
                    actor.id, DocumentFilter(ids=hexes), limit=len(hexes)
                )
                if hexes
                else []
            )
        documents = {document.id: document for document in readable}
        return FieldValues(
            since=since,
            counts={
                verdict: number
                for (name, verdict), number in counts.items()
                if name == key and verdict is not Verdict.EARLY
            },
            latest=tuple(
                FieldValue(verdict, documents[verdict.document_id])
                for verdict in latest
                if verdict.document_id in documents
            )[:VALUES_SHOWN],
        )

    async def _actor(self, actor: Actor) -> None:
        async with self._uow() as uow:
            await load_actor(uow, actor)


def _since(period: Period, now: datetime, zone: tzinfo) -> datetime | None:
    match period:
        case Period.DAYS_30:
            return now - timedelta(days=30)
        case Period.MONTHS_12:
            return _utc(_month_starts(now, zone, None)[0], zone)
        case Period.ALL:
            return None


def _month_starts(now: datetime, zone: tzinfo, count: int | None) -> list[date]:
    """The first days of the last `count` months (None: `HISTORY_MONTHS`) up to the current
    one in `zone`, oldest first."""
    today = local_day(now, zone)
    months = []
    year, month = today.year, today.month
    for _ in range(count or HISTORY_MONTHS):
        months.append(date(year, month, 1))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return months[::-1]


def _utc(day: date, zone: tzinfo) -> datetime:
    """Midnight starting `day` in `zone`, in UTC."""
    return datetime(day.year, day.month, day.day, tzinfo=zone).astimezone(UTC)


def _months(
    starts: Sequence[date], history: Sequence[Mapping[Lane, int]], *, trim: bool
) -> tuple[Month, ...]:
    months = [Month(start, dict(lanes)) for start, lanes in zip(starts, history, strict=True)]
    if trim:  # all time: from the first month with documents
        while len(months) > 1 and not any(months[0].lanes.values()):
            months.pop(0)
    return tuple(months)


def _by_first_lane(counts: Sequence[LaneCount]) -> dict[Lane, int]:
    lanes = dict.fromkeys(Lane, 0)
    for item in counts:
        lanes[item.first_lane] += item.count
    return lanes


def _flow(counts: Sequence[LaneCount]) -> tuple[Flow, ...]:
    flows: dict[tuple[Lane, Lane | None], int] = defaultdict(int)
    for item in counts:
        flows[item.first_lane, item.lane] += item.count
    order = list(Lane)
    return tuple(
        Flow(first, lane, count)
        for (first, lane), count in sorted(
            flows.items(),
            key=lambda entry: (
                order.index(entry[0][0]),
                len(order) if entry[0][1] is None else order.index(entry[0][1]),
            ),
        )
    )


def _fields(
    verdicts: Mapping[tuple[str, Verdict], int], names: Mapping[Any, str]
) -> tuple[FieldVerdicts, ...]:
    """The verdicts per field: the fields every document has first, its facts, then the custom
    ones by name; custom fields whose definition is gone are left out."""
    counts: dict[str, dict[Verdict, int]] = defaultdict(dict)
    for (field, verdict), number in verdicts.items():
        counts[field][verdict] = number
    fields = []
    for field, found in counts.items():
        id = field_id_of(field)
        if (id is None and field not in (*JUDGED_FIELDS, FACTS, RELATIONS)) or (
            id is not None and id not in names
        ):
            continue
        early = found.pop(Verdict.EARLY, 0)
        fields.append(FieldVerdicts(field, None if id is None else names[id], found, early))
    fields.sort(key=lambda item: (_field_order(item.field), (item.name or "").casefold()))
    return tuple(fields)


def _field_order(field: str) -> int:
    return JUDGED_FIELDS.index(field) if field in JUDGED_FIELDS else len(JUDGED_FIELDS)


def _time(micros: int | None) -> timedelta | None:
    return None if micros is None else micros * MICROSECOND
