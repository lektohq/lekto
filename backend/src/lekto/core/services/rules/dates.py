"""Rules with the trigger `date`, and the event `document.date_reached`: once a day.

- The run is a job under a fixed dedup key (as the cleanup), due each day at
  `LEKTO_RULE_DATE_TIME` in the time zone of `TZ`; "today" is the day there. After each run it
  queues the next one, in the transaction that records the run.
- A rule runs on a document when the day its base date reaches (`DateTrigger.reached`) lies in
  the rule's window: from the day of the previous run, included, to today; it begins no earlier
  than the day its date was set or it was switched on (`Rule.dates_since`); with the first run
  ever, it begins there. A worker that was down catches the days up. The documents come from an
  index by their base date (`DateTrigger.bases`), not by reading every document.
- Once per rule, document and day reached (`DateMark`), for good: a date changed to a later day
  is a new day and runs again, a rule whose actions changed does not run again for a day it
  ran for. The marks go with their rule or their document.
- Only documents the rule reaches (a space rule: those of its space, as the document is when
  the rule runs) and done with processing; in the trash never. One still in processing (or waiting
  in the inbox) is marked pending; a later run takes it once it is done, as long as its date
  still reaches that day and the rule still reaches it.
- As change rules without a person, but on the state, not on a change: the day is what sets
  them off. Values a person decided stay (`Provenance.person`); nothing turns yellow; a rule
  that files the document into another space runs that space's rules (`after_arrival`). The
  rules that hold on a document run together, in their order, and write one log entry with the
  days (`input.dates`). Templates see the day as `trigger` (`templates.TRIGGER`).
- Each document is a transaction of its own, again after a concurrent change. After `BUDGET`
  the job hands the worker back and a new job goes on (the marks say what is done).
- At the end, `document.date_reached` for each date of a document on a day in the window, from
  the day of the previous run, included, to today (with the first run, today): the document
  date, date fields, the start and end of period fields; not the day it was added. Once per
  document, date and day (`DateEventMark`): a date set to the day of the run after it comes with
  the next one. The events, their marks and the run are kept in one transaction; the marks
  before today go with it, as no later run looks back that far.

Why it is built so: `.knowledge/plans/date-trigger.md`.
"""

import copy
import logging
import time as monotonic
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lekto.core.domain.date_trigger import (
    Bound,
    DateBase,
    DateMark,
    DateRun,
    DateTrigger,
    base_name,
    day_start,
    next_run,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.events import DateReached
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.ids import DocumentId, FieldId, RuleId
from lekto.core.domain.jobs import Job
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.pipeline import (
    RULES_CHANGE,
    TRIGGER,
    Node,
    ProcessingStatus,
)
from lekto.core.domain.rule_planner import Mode
from lekto.core.domain.rules import Rule, RuleScope, Trigger
from lekto.core.domain.templates import TemplateValue
from lekto.core.ports.clock import Clock
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.repository import DateEventMark, DateSource
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import field_definitions
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, LEASE, JobRunner, reason_of
from lekto.core.services.relating import queue_relate, relates_between
from lekto.core.services.rules.changes import ChangeRules
from lekto.core.services.rules.running import (
    Chain,
    Prepared,
    apply_plan,
    checked_rules,
    entry_beside,
    following_rules,
    prepare,
    problem_output,
    provenance,
    send_now,
)
from lekto.core.services.rules.steps import run_rules

log = logging.getLogger(__name__)

DATES_JOB = "rules.dates"
"""Job kind of the daily run of the dates; no payload, one at a time (its dedup key)."""
BUDGET = timedelta(minutes=4)
"""Time one job works on documents; a new job goes on from there (well within `LEASE`)."""
RETRY = timedelta(minutes=15)
"""Wait before a run that failed is tried again."""
DATES = "dates"
"""Key of the days of a run in the input of its log entry: per rule, the base date and the day
reached (`dates_entry`)."""


def dates_entry(rule: RuleId, base: date, reached: date) -> JsonValue:
    """The entry of a rule in the `DATES` of a log entry's input."""
    return {"rule_id": str(rule), "day": base.isoformat(), "reached": reached.isoformat()}


@dataclass(frozen=True)
class _Due:
    """A rule to run on a document: its base date `base` reaches `reached`. `pending`: from a
    pending mark."""

    rule: Rule
    base: date
    reached: date
    pending: bool = False


class DateRules:
    """Runs the rules with the trigger `date`, and sends `document.date_reached`."""

    job_kinds = (DATES_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        store: ObjectStore,
        matcher: PatternMatcher,
        templates: TemplateRenderer,
        *,
        zone: ZoneInfo,
        at: time,
        language: str,
        max_text: int,
        pipeline_version: str,
    ) -> None:
        """`zone` (`TZ`) and `at` (`LEKTO_RULE_DATE_TIME`): when the run is due and what today
        is; `language`: in which the templates name a base that is no field
        (`DateTrigger.label`)."""
        self._uow = uow
        self._clock = clock
        self._store = store
        self._matcher = matcher
        self._templates = templates
        self._zone = zone
        self._at = at
        self._language = language
        self._max_text = max_text
        self._version = pipeline_version
        self._jobs = JobRunner(uow, clock)
        # A document a rule files into another space runs that space's rules (as on arrival).
        self._arrival = ChangeRules(
            store, matcher, templates, max_text=max_text, pipeline_version=pipeline_version
        )

    def time_of_day(self) -> tuple[time, str]:
        """When the run is due every day: the time of day and the name of the time zone (`UTC`
        where `TZ` names none)."""
        return self._at, self._zone.key

    def next_run(self) -> datetime:
        """When the run is due next."""
        return next_run(self._clock.now(), self._at, self._zone)

    async def schedule(self) -> None:
        """Make sure the run is queued for the next time of day; one queued later (the time
        was set earlier since) comes forward."""
        run_at = self.next_run()
        async with self._uow() as uow:
            if await uow.jobs.enqueue(DATES_JOB, {}, run_at=run_at, dedup_key=DATES_JOB) is None:
                await uow.jobs.hasten(DATES_JOB, run_at=run_at)
            await uow.commit()

    async def run_next_job(self) -> bool:
        """Run the run of the dates if it is due. Returns False if it was not."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._attempt)

    async def _attempt(self, job: Job) -> None:
        try:
            await self._run(job)
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            log.exception("run of the dates failed")
            await self._jobs.again(job, reason_of(error), self._clock.now() + RETRY)

    async def _run(self, job: Job) -> None:
        now = self._clock.now()
        today = now.astimezone(self._zone).date()
        started = monotonic.monotonic()
        async with self._uow() as uow:
            previous = await uow.instance.date_run()
            due = await self._due(uow, previous, today)
            definitions = await field_definitions(uow)
            following = await following_rules(
                uow,
                list(
                    {item.rule.id: item.rule for items in due.values() for item in items}.values()
                ),
            )
            await uow.commit()  # pending marks of rules that are gone
        ran = 0
        for document, items in sorted(due.items()):
            if monotonic.monotonic() - started > BUDGET.total_seconds():
                # The rest in a new job: the marks say what is done.
                async with self._uow() as uow:
                    await uow.jobs.complete(job, now=self._clock.now())
                    await uow.jobs.enqueue(
                        DATES_JOB, {}, run_at=self._clock.now(), dedup_key=DATES_JOB
                    )
                    await uow.commit()
                log.info("run of the dates goes on", extra={"documents": ran})
                return
            await self._document(document, items, definitions, following)
            ran += 1
        async with self._uow() as uow:
            events = await self._events(uow, previous, today, definitions, now)
            await uow.outbox.add(events)
            await uow.date_event_marks.purge(before=today)  # the next window begins today
            await uow.instance.record_date_run(DateRun(today, now))
            await uow.jobs.complete(job, now=now)
            await uow.jobs.enqueue(DATES_JOB, {}, run_at=self.next_run(), dedup_key=DATES_JOB)
            await uow.commit()
        log.info(
            "run of the dates done",
            extra={"day": today.isoformat(), "documents": ran, "events": len(events)},
        )

    # --- what is due --------------------------------------------------------------------------

    async def _due(
        self, uow: UnitOfWork, previous: DateRun | None, today: date
    ) -> dict[DocumentId, list[_Due]]:
        """The rules to run, by document: the days reached in each rule's window that no mark
        holds, and the pending marks whose document still reaches their day."""
        rules = [
            rule
            for rule in await uow.rules.list_for(spaces=None, include_global=True)
            if rule.is_active
            and Trigger.DATE in rule.definition.triggers
            and rule.definition.date is not None
        ]
        due: dict[DocumentId, list[_Due]] = defaultdict(list)
        for rule in rules:
            trigger = rule.definition.date
            assert trigger is not None
            first = today if previous is None else previous.day
            if rule.dates_since is not None:
                since = rule.dates_since.astimezone(self._zone).date()
                first = since if previous is None else max(first, since)
            if first > today:
                continue
            found = await self._found(uow, rule, trigger, first, today)
            marks = {
                (mark.document_id, mark.day)
                for mark in await uow.rules.date_marks(rule.id, found.keys())
            }
            for document, base in found.items():
                reached = trigger.reached(base)
                if reached is None or not first <= reached <= today:
                    continue
                if (document, reached) not in marks:
                    due[document].append(_Due(rule, base, reached))
        by_id = {rule.id: rule for rule in rules}
        for mark in await uow.rules.pending_date_marks():
            pending = by_id.get(mark.rule_id)
            if pending is None:
                await uow.rules.unmark_date(mark.rule_id, mark.document_id, mark.day)
                continue
            # Its base date is read again with the document (`_still_due`).
            due[mark.document_id].append(_Due(pending, mark.day, mark.day, pending=True))
        return {document: items for document, items in due.items() if items}

    async def _found(
        self, uow: UnitOfWork, rule: Rule, trigger: DateTrigger, first: date, last: date
    ) -> dict[DocumentId, date]:
        """The documents of the rule's reach whose base date reaches a day from `first` to
        `last`, with that date."""
        bases = trigger.bases(first, last)
        if bases is None:
            return {}
        low, high = bases
        spaces = (
            [rule.space_id] if rule.scope is RuleScope.SPACE and rule.space_id is not None else None
        )
        if trigger.base is DateBase.ADDED:
            start = day_start(low, self._zone)
            end = day_start(high + timedelta(days=1), self._zone)
            added = await uow.documents.added(start, end, spaces=spaces)
            return {id: at.astimezone(self._zone).date() for id, at in added}
        source = DateSource(trigger.field_id, end=trigger.bound is Bound.END)
        return dict(await uow.documents.dated(source, low, high, spaces=spaces))

    # --- one document -------------------------------------------------------------------------

    async def _document(
        self,
        id: DocumentId,
        items: Sequence[_Due],
        definitions: Mapping[FieldId, FieldDefinition],
        following: Sequence[Rule],
    ) -> None:
        """Run the rules due on a document, in a transaction of its own, again after a
        concurrent change. `following`: the rules of the spaces the rules may file it into;
        the text and its patterns are read before, for them too, where a rule needs them."""
        try:
            reading = [*(item.rule for item in items), *following]
            prepared = Prepared()
            if any(rule.definition.uses_text or rule.definition.uses_codes for rule in reading):
                async with self._uow() as uow:
                    document = await uow.documents.find(id)
                if (
                    document is not None
                    and document.processing.status is ProcessingStatus.COMPLETED
                ):
                    prepared = await prepare(
                        self._store, self._matcher, reading, document, max_text=self._max_text
                    )
            for attempt in range(1, CONFLICT_ATTEMPTS + 1):
                try:
                    async with self._uow() as uow:
                        await self._apply(uow, id, items, prepared, definitions)
                        await uow.commit()
                    return
                except ConcurrencyError:
                    if attempt == CONFLICT_ATTEMPTS:
                        raise
        except Exception:
            # The next run tries it again while its day is in the window.
            log.exception("rules by date failed on a document", extra={"document_id": str(id)})

    async def _apply(
        self,
        uow: UnitOfWork,
        id: DocumentId,
        items: Sequence[_Due],
        prepared: Prepared,
        definitions: Mapping[FieldId, FieldDefinition],
    ) -> None:
        now = self._clock.now()
        document = await uow.documents.find(id)
        if document is None:
            # In the trash or gone: it never sets off a rule.
            for item in items:
                if item.pending:
                    await uow.rules.unmark_date(item.rule.id, id, item.reached)
            return
        if document.processing.status is not ProcessingStatus.COMPLETED:
            await uow.rules.mark_dates(
                [DateMark(item.rule.id, id, item.reached, pending=True) for item in items]
            )
            return
        items = await self._still_due(uow, document, items)
        if not items:
            return
        rules = sorted((item.rule for item in items), key=lambda rule: rule.order)
        before = copy.deepcopy(document)
        origin = provenance(await uow.processing_log.list_for(document.id), document)
        run = await run_rules(
            uow,
            self._matcher,
            self._templates,
            mode=Mode.CHANGE,
            document=document,
            rules=rules,
            prepared=prepared,
            origin=origin,
            definitions=definitions,
            locked=origin.person,
            now=now,
            triggers={item.rule.id: self._values(item, definitions) for item in items},
        )
        await uow.rules.mark_dates([DateMark(item.rule.id, id, item.reached) for item in items])
        if not run.plan.reports:
            return  # no rule holds on the day
        output: dict[str, JsonValue] = run.output()
        problem = await apply_plan(uow, document, run.plan, definitions, now)
        if problem is not None:
            output |= problem_output(problem)
        else:
            output |= await send_now(uow, run.sends, document, now, run.plan.notices)
        await uow.processing_log.append(
            entry_beside(
                document,
                node=Node.APPLY_RULES,
                model_version=RULES_CHANGE,
                input={
                    TRIGGER: Trigger.DATE.value,
                    "rules": checked_rules(rules),
                    DATES: [dates_entry(item.rule.id, item.base, item.reached) for item in items],
                },
                output=output,
                version=self._version,
                now=now,
            )
        )
        if document.space_id != before.space_id:
            # The rules filed it into another space: that space's rules run on it.
            chain = Chain()
            chain.record(run.plan, document)
            await self._arrival.after_arrival(
                uow,
                document=document,
                source=await uow.spaces.get(before.space_id),
                prepared=prepared,
                definitions=definitions,
                now=now,
                by_person=False,
                chain=chain,
            )
        if relates_between(before, document):
            await queue_relate(uow, document.id, now)
        await uow.documents.update(document)
        await uow.outbox.add(document.pull_events())

    async def _still_due(
        self, uow: UnitOfWork, document: Document, items: Sequence[_Due]
    ) -> list[_Due]:
        """Those of `items` that are still due, as the document is now: its rule reaches it (a
        space rule: it is in the rule's space), it has the base date, and no settled mark of the
        rule holds its day (one set meanwhile, by applying the rule from the dry run). A pending
        mark that is not due any more, because the rule no longer reaches the document or its
        date no longer reaches that day, is forgotten."""
        kept: list[_Due] = []
        for item in items:
            trigger = item.rule.definition.date
            assert trigger is not None
            base = trigger.base_of(
                document.document_date, document.fields, document.created_at, self._zone
            )
            reached = (
                None
                if base is None or not item.rule.reaches(document.space_id)
                else trigger.reached(base)
            )
            if base is not None and reached == item.reached:
                marks = await uow.rules.date_marks(item.rule.id, [document.id])
                if not any(mark.day == reached and not mark.pending for mark in marks):
                    kept.append(_Due(item.rule, base, item.reached, item.pending))
            elif item.pending:
                await uow.rules.unmark_date(item.rule.id, document.id, item.reached)
        return kept

    def _values(
        self, item: _Due, definitions: Mapping[FieldId, FieldDefinition]
    ) -> dict[str, TemplateValue]:
        """What the rule's templates see as `trigger`."""
        return trigger_values(item.rule, item.base, item.reached, definitions, self._language)

    # --- the event ----------------------------------------------------------------------------

    async def _events(
        self,
        uow: UnitOfWork,
        previous: DateRun | None,
        today: date,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
    ) -> list[DateReached]:
        """`document.date_reached` for each date of a document on a day from the previous run's,
        included, to today (with the first run, today) that did not go out yet; marked."""
        first = today if previous is None else previous.day
        if first > today:
            return []
        sources: list[tuple[str, DateSource]] = [(base_name(DateBase.DOCUMENT_DATE), DateSource())]
        for field in sorted(definitions.values(), key=lambda item: item.key):
            if field.data_type is FieldType.DATE:
                sources.append((base_name(DateBase.FIELD, field.key), DateSource(field.id)))
            elif field.data_type is FieldType.PERIOD:
                for bound in Bound:
                    name = base_name(DateBase.FIELD, field.key, bound)
                    sources.append((name, DateSource(field.id, end=bound is Bound.END)))
        sent = await uow.date_event_marks.within(first, today)
        marks: list[DateEventMark] = []
        events: list[DateReached] = []
        for name, source in sources:
            for document, day in await uow.documents.dated(source, first, today, spaces=None):
                mark = DateEventMark(document, source, day)
                if mark not in sent:
                    marks.append(mark)
                    events.append(
                        DateReached(document_id=document, occurred_at=now, date=name, day=day)
                    )
        await uow.date_event_marks.add(marks)
        return events


def date_reached(rule: Rule, document: Document, zone: ZoneInfo) -> tuple[date, date] | None:
    """The base date of `document` for the rule's trigger `date` and the day it reaches; None
    for a rule without it or a document without the date."""
    trigger = rule.definition.date
    if trigger is None or Trigger.DATE not in rule.definition.triggers:
        return None
    base = trigger.base_of(document.document_date, document.fields, document.created_at, zone)
    reached = None if base is None else trigger.reached(base)
    return None if base is None or reached is None else (base, reached)


def trigger_values(
    rule: Rule,
    base: date,
    reached: date,
    definitions: Mapping[FieldId, FieldDefinition],
    language: str,
) -> dict[str, TemplateValue]:
    """What the templates of the rule see as `trigger` when its base date `base` reaches
    `reached`; `language`: in which a base that is no field is named."""
    trigger = rule.definition.date
    assert trigger is not None
    field = None if trigger.field_id is None else definitions.get(trigger.field_id)
    label = trigger.label(None if field is None else field.name, language)
    return trigger.values(label, base, reached)
