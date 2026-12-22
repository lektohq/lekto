"""Applying a rule to existing documents, on request: a preview, then a background job.

- Who, on what: a space rule by the editors of its space or an admin, on the documents in its
  space; a global rule by anyone, on the documents they may edit (an admin: every document).
  Documents the caller may not edit appear neither one by one nor as a count; documents in
  processing are left out.
- The preview evaluates the rule's current version on each document (its state, not a change)
  and lists the documents it would change, with conflicts: a field that has another value. It
  plays the rule as applying does, with the chain of the spaces it files the document into
  (`ChangeRules.after_arrival`), in a unit of work it never commits: each document shows the
  steps and where it ends up; with conflicts also how that goes when they are accepted.
- The application pins one version. A background job works through the selected documents, one
  transaction each, checks the rights again, takes the rule's value where the person accepted
  the conflict, skips other conflicts, and logs every document. A forced review is asked of the
  document without making it yellow (`Document.ask_review`).
  After `BATCH` documents the job hands the worker back and continues in a new job.
- A rule with the trigger `date` holds only on documents whose base date has reached its day,
  today included: dates that passed before it was saved or switched on are reached here only.
  Its templates see the day as `trigger`; applying marks the day (`DateMark`), so the run of
  the dates does not run the rule on it again.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

import asyncio
import copy
import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.date_trigger import DateMark
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import (
    ConcurrencyError,
    InvalidTransitionError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, RuleApplicationId, RuleId, SpaceId
from lekto.core.domain.jobs import Job
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.occurrences import Occurrence
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import can_edit_document, can_file_into
from lekto.core.domain.pipeline import (
    ACTOR,
    RULES_APPLY,
    TRIGGER,
    TRIGGER_APPLY,
    Lane,
    Node,
    via_entry,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because, reasons_to_json
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rule_planner import Effect, Mode, Note, NoteKind
from lekto.core.domain.rules import (
    ConditionField,
    Operator,
    Rule,
    RuleApplication,
    RuleDefinition,
    RuleScope,
    Trigger,
    check_conditions_kept,
)
from lekto.core.domain.text_hits import MAX_HITS, contained, pattern_text
from lekto.core.domain.text_places import TextPlaces
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.repository import PAGE_SIZE, DocumentFilter, DocumentPosition
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    check_rule_facts,
    edited_spaces,
    field_definitions,
    load_actor,
    readable_document,
)
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, LEASE, JobRunner, reason_of
from lekto.core.services._tags import tag_tree
from lekto.core.services.objects import load_layout, load_text
from lekto.core.services.relating import queue_relate, relates_between
from lekto.core.services.rules.changes import ArrivalStep, ChangeRules
from lekto.core.services.rules.dates import DATES, date_reached, dates_entry, trigger_values
from lekto.core.services.rules.management import visible_rule
from lekto.core.services.rules.prefilter import prefilter
from lekto.core.services.rules.running import (
    SENDS,
    SENDS_REFUSED,
    Chain,
    PatternBudget,
    Prepared,
    RuleRun,
    Send,
    act,
    apply_plan,
    checked_rules,
    deliverable,
    entry_beside,
    following_rules,
    notify,
    prepare,
    provenance,
    queue_sends,
)
from lekto.core.services.rules.steps import run_rules

log = logging.getLogger(__name__)

APPLY_JOB = "rules.apply"
"""Job kind of a rule application; payload: application id (`_enqueue`, `_application_id`)."""
_APPLICATION = "application_id"
BATCH = 25
"""Documents per job; the next job continues."""
SCAN = 200
"""Documents a preview page looks at, at most."""
PREVIEW_BUDGET = 20.0
"""Seconds the patterns of a preview page may take together; the page ends early then."""
_WITH_LANE = DocumentFilter(lanes=frozenset({Lane.GREEN, Lane.YELLOW, Lane.RED}))


@dataclass(frozen=True)
class Outcome:
    """Where applying the rule leaves a document: the steps of the spaces it enters on the way
    (`ChangeRules.after_arrival`) and the space it ends up in."""

    space_id: SpaceId
    chain: tuple[ArrivalStep, ...]


def _as_seen(outcome: Outcome, edited: set[SpaceId] | None) -> Outcome:
    """The outcome as a user who edits the spaces `edited` (None: an admin, every space) may see
    it: the chain up to the first space they do not edit, which shows only that the document
    goes there. Whoever does not edit a space does not learn that its rules exist
    (`rules.management`); where the document ends up is that space, as far as they know."""
    if edited is None:
        return outcome
    shown: list[ArrivalStep] = []
    for step in outcome.chain:
        if step.space_id not in edited:
            shown.append(ArrivalStep(step.space_id, (), None, None, None))
            return Outcome(step.space_id, tuple(shown))
        shown.append(step)
    return outcome


@dataclass(frozen=True)
class PreviewItem:
    """A document the rule would change, send about or ask a review of: the changes, and
    conflicts (not applied unless accepted) and the other notes (a review it asks among them);
    the outcome of applying it, and with
    conflicts the outcome when they are accepted. `sends`: the requests it would send through
    webhooks, `refused` why others would not go."""

    document: Document
    effects: tuple[Effect, ...]
    conflicts: tuple[Note, ...]
    notes: tuple[Note, ...]
    outcome: Outcome
    accepted: Outcome | None = None
    sends: tuple[Send, ...] = ()
    refused: tuple[Reason, ...] = ()
    reached: date | None = None  # a rule with the trigger `date`: the day its date reached


@dataclass(frozen=True)
class _Played:
    """The rule played on a document (`RuleApplicationService._play`): its run, why its change
    did not apply, and the chain after it."""

    run: RuleRun
    problem: Reason | None
    chain: tuple[ArrivalStep, ...]
    sends: tuple[Send, ...] = ()
    refused: tuple[Reason, ...] = ()


@dataclass(frozen=True)
class TextHit:
    """Where one text condition of a rule hits a document: its value (the text or pattern)
    and each place its pages show it."""

    value: str
    occurrences: tuple[Occurrence, ...]


@dataclass(frozen=True)
class ApplyPreview:
    rule: Rule
    items: tuple[PreviewItem, ...]
    next_cursor: DocumentId | None
    looked_at: int
    """Documents the page looked at, those it holds among them."""
    total: int
    """Documents the whole dry run looks at: those its conditions do not rule out
    (`prefilter`), earlier pages included."""


MAX_APPLY_DOCUMENTS = 100_000
"""Documents one retroactive application of a rule names at most: the upper bound of
`LEKTO_RULE_MAX_APPLY_DOCUMENTS`, which the service takes as its own (`max_documents`). A
request of `LEKTO_API_MAX_REQUEST_SIZE` (1 MiB) holds about 26,000 ids."""


class RuleApplicationService:
    job_kinds = (APPLY_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        store: ObjectStore,
        matcher: PatternMatcher,
        templates: TemplateRenderer,
        *,
        max_text: int,
        max_documents: int,
        pipeline_version: str,
        zone: ZoneInfo,
        language: str,
    ) -> None:
        """`zone` (`TZ`): what today is for a rule with the trigger `date`; `language`: in which
        its templates name a base that is no field."""
        self._uow = uow
        self._clock = clock
        self._store = store
        self._matcher = matcher
        self._templates = templates
        self._max_text = max_text
        self._max_documents = max_documents
        self._version = pipeline_version
        self._zone = zone
        self._language = language
        self._jobs = JobRunner(uow, clock)
        # A document a rule files into another space runs that space's rules (as on arrival).
        self._arrival = ChangeRules(
            store,
            matcher,
            templates,
            max_text=max_text,
            pipeline_version=pipeline_version,
            zone=zone,
        )

    @property
    def max_documents(self) -> int:
        """Documents one application takes at most (`LEKTO_RULE_MAX_APPLY_DOCUMENTS`); the
        preview names it."""
        return self._max_documents

    # --- preview ---------------------------------------------------------------------------------

    async def preview(
        self,
        actor: Actor,
        id: RuleId,
        *,
        before: DocumentId | None = None,
        limit: int = PAGE_SIZE,
    ) -> ApplyPreview:
        """The documents the rule's current version would change, newest first, from the page
        ending at `before` on. A page looks at `SCAN` documents at most: it may hold fewer than
        `limit` items while `next_cursor` says there are more to look at. It looks only at the
        documents the rule's conditions do not rule out (`prefilter`)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            rule = await _applicable_rule(uow, user, id)
            following = await following_rules(uow, [rule])
            conditions = rule.definition.conditions
            wanted = (
                None
                if conditions is None or rule.definition.conditions_dropped
                else prefilter(conditions, await tag_tree(uow), _looked_at(rule))
            )
            if wanted is None:
                return ApplyPreview(rule, (), None, 0, 0)
            if not user.may(TokenRight.ADMIN_DOCUMENTS_ALL):
                # Only the documents of the spaces the caller edits, one by one and in the
                # counts alike.
                edited = frozenset(await edited_spaces(uow, user.id))
                spaces = edited if wanted.spaces is None else wanted.spaces & edited
                if not spaces:
                    return ApplyPreview(rule, (), None, 0, 0)
                wanted = replace(wanted, spaces=spaces)
            documents = await uow.documents.query(wanted, after=_position(before), limit=SCAN)
            total = await uow.documents.count(wanted, None)
        items: list[PreviewItem] = []
        next_cursor = documents[-1].id if len(documents) == SCAN else None
        budget = PatternBudget(PREVIEW_BUDGET)
        last: DocumentId | None = None
        looked_at = 0
        for document in documents:
            if len(items) == limit:
                next_cursor = items[-1].document.id
                break
            if budget.exhausted and last is not None:
                next_cursor = last
                break
            async with self._uow() as uow:
                candidate = await _candidate(uow, user, rule, document)
                candidate = candidate and await self._is_due(uow, rule, document)
            if not candidate:
                last = document.id
                looked_at += 1
                continue
            # The first document of a page has the time of one document; a later one whose
            # patterns the page's time cut short comes first on the next page.
            prepared = await prepare(
                self._store,
                self._matcher,
                [rule, *following],
                document,
                max_text=self._max_text,
                budget=PatternBudget() if last is None else budget,
            )
            if prepared.out_of_time and last is not None:
                next_cursor = last
                break
            last = document.id
            looked_at += 1
            item = await self._preview_one(user, rule, document.id, prepared)
            if item is not None:
                items.append(item)
        return ApplyPreview(rule, tuple(items), next_cursor, looked_at, total)

    async def _preview_one(
        self, user: User, rule: Rule, id: DocumentId, prepared: Prepared
    ) -> PreviewItem | None:
        """The rule played on the document as applying plays it, in a unit of work that is
        never committed; None if it would change nothing."""
        async with self._uow() as uow:
            current = await uow.documents.find(id)
            if current is None or not await _candidate(uow, user, rule, current):
                return None
            edited = (
                None
                if user.may(TokenRight.ADMIN_DOCUMENTS_ALL)
                else await edited_spaces(uow, user.id)
            )
            shown = copy.deepcopy(current)
            played = await self._play(uow, user, rule, current, prepared, accept=False)
            outcome = _as_seen(
                Outcome(current.space_id, () if played is None else played.chain), edited
            )
        if played is None:
            return None
        report = played.run.plan.reports[0]
        conflicts = tuple(note for note in report.notes if note.kind is NoteKind.CONFLICT)
        others = tuple(note for note in report.notes if note.kind is not NoteKind.CONFLICT)
        plan = played.run.plan
        if not (
            report.applied
            or conflicts
            or played.sends
            or played.refused
            or plan.asked
            or plan.notices
        ):
            return None
        accepted: Outcome | None = None
        if conflicts:
            async with self._uow() as uow:
                current = await uow.documents.find(id)
                if current is not None:
                    other = await self._play(uow, user, rule, current, prepared, accept=True)
                    accepted = _as_seen(
                        Outcome(current.space_id, () if other is None else other.chain), edited
                    )
        day = date_reached(rule, shown, self._zone)
        return PreviewItem(
            shown,
            tuple(report.applied),
            conflicts,
            others,
            outcome,
            accepted,
            played.sends,
            played.refused,
            None if day is None else day[1],
        )

    async def hits(self, actor: Actor, id: RuleId, document: DocumentId) -> list[TextHit]:
        """Where the text conditions of the rule's current version (`contains`, `matches`)
        hit the document, on its pages, for those who apply the rule and read the document;
        none without text or the words of its pages. Each searches the text the rules read
        (`text_hits`); a pattern runs as in the rules, on the text without markup, at most
        `max_text` characters, with the time limit (PatternTimeoutError)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            rule = await _applicable_rule(uow, user, id)
            await readable_document(uow, user, document)
        conditions = [
            condition
            for condition in rule.definition.all_conditions()
            if condition.field is ConditionField.TEXT
        ]
        if not conditions:
            return []
        try:
            text = await load_text(self._store, document)
        except NotFoundError:
            return []
        pages = await load_layout(self._store, document)
        if not pages:
            return []
        places = await asyncio.to_thread(TextPlaces, text, pages)
        searched = await asyncio.to_thread(pattern_text, text, self._max_text)
        hits = []
        for condition in conditions:
            value = str(condition.value)
            if condition.op is Operator.MATCHES:
                found = await self._matcher.find(
                    value,
                    searched.text,
                    case_sensitive=condition.case_sensitive,
                    limit=MAX_HITS,
                )
                spans = [searched.span(start, end) for start, end in found if end > start]
            else:
                spans = list(await asyncio.to_thread(contained, text, value))
            occurrences = tuple(
                Occurrence(located)
                for start, end in spans
                if (located := places.locations(start, end))
            )
            hits.append(TextHit(value, occurrences))
        return hits

    # --- applying --------------------------------------------------------------------------------

    async def start(
        self,
        actor: Actor,
        id: RuleId,
        *,
        version: int,
        documents: Sequence[DocumentId],
        accept_conflicts: Collection[DocumentId] = (),
        via: ViaToken | None = None,
    ) -> RuleApplication:
        """Apply `version` of the rule to the selected documents in the background (through
        the API token `via`, kept in each log entry)."""
        if len(documents) > self._max_documents:
            raise ValidationError(because(ReasonCode.RULE_APPLY_TOO_MANY, max=self._max_documents))
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            rule = await _applicable_rule(uow, user, id)
            # The version applied, which may be older than the one checked.
            pinned = (await uow.rules.get_version(rule.id, version)).definition
            check_conditions_kept(pinned)
            _not_asking(pinned)
            check_rule_facts(user, pinned)
            application = RuleApplication.create(
                rule_id=rule.id,
                rule_version=version,
                user_id=user.id,
                documents=tuple(documents),
                accept_conflicts=frozenset(accept_conflicts),
                now=self._clock.now(),
                via=via,
                rights=actor.rights,
            )
            await uow.rule_applications.add(application)
            await _enqueue(uow, application.id, self._clock.now())
            await uow.commit()
        return application

    async def get(self, actor: Actor, id: RuleApplicationId) -> RuleApplication:
        """For the user who started it and for admins."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            application = await uow.rule_applications.find(id)
        if application is None or not (
            application.user_id == actor.id or user.may(TokenRight.ADMIN_DOCUMENTS_ALL)
        ):
            raise NotFoundError("rule application", id)
        return application

    # --- worker ----------------------------------------------------------------------------------

    async def run_next_job(self) -> bool:
        """Claim and run a due application job. Returns False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._attempt)

    async def _attempt(self, job: Job) -> None:
        try:
            await self._run(job)
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            if isinstance(error, ConcurrencyError) and job.tries < CONFLICT_ATTEMPTS:
                # Tried again, as a deadlock.
                await self._jobs.again(job, reason_of(error), self._clock.now())
                return
            log.exception("rule application failed", extra={"job_id": str(job.id)})
            await self._abort(job, error)

    async def _abort(self, job: Job, error: Exception) -> None:
        """An unexpected error: end the application and fail its job as every given up job
        fails, the admins told (`JobRunner.end`). The payload was read before (`_run` ends an
        unreadable one as invalid)."""
        id = _application_id(job)

        async def stop(uow: UnitOfWork) -> None:
            application = await uow.rule_applications.find(id)
            if application is not None and application.finished_at is None:
                application.finish(self._clock.now(), error="stopped by an internal error")
                await uow.rule_applications.update(application)

        await self._jobs.end(job, error=reason_of(error), also=stop)

    async def _run(self, job: Job) -> None:
        try:
            id = _application_id(job)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        for _ in range(BATCH):
            done = await self._next_document(id)
            if done:
                async with self._uow() as uow:
                    await uow.jobs.complete(job, now=self._clock.now())
                    await uow.commit()
                return
        async with self._uow() as uow:
            await uow.jobs.complete(job, now=self._clock.now())
            await _enqueue(uow, id, self._clock.now())
            await uow.commit()

    async def _next_document(self, id: RuleApplicationId) -> bool:
        """Apply the rule to the next document of the application; True if it is finished."""
        async with self._uow() as uow:
            application = await uow.rule_applications.find(id)
            if application is None or application.finished_at is not None:
                return True
            if not application.remaining:
                application.finish(self._clock.now())
                await uow.rule_applications.update(application)
                await uow.commit()
                return True
            target = application.remaining[0]
            document = await uow.documents.find(target)
            rule = await uow.rules.find(application.rule_id)
            user = await uow.users.find(application.user_id)
            if rule is None or rule.deleted_at is not None or user is None or not user.active:
                application.finish(
                    self._clock.now(), error="the rule is deleted or its user is not active"
                )
                await uow.rule_applications.update(application)
                await uow.commit()
                return True
            if application.rights is not None:
                user = replace(user, rights=application.rights)  # as the token it came through
            rule = replace(
                rule, current=await uow.rules.get_version(rule.id, application.rule_version)
            )
            following = await following_rules(uow, [rule])
        prepared = Prepared()
        if document is not None:
            prepared = await prepare(
                self._store, self._matcher, [rule, *following], document, max_text=self._max_text
            )
        # Nothing is applied if another worker took the application over and went on
        # meanwhile (its lease ran out).
        try:
            async with self._uow() as uow:
                application = await uow.rule_applications.get(id)
                if application.remaining[:1] != (target,):
                    return False
                await self._apply_one(uow, user, rule, prepared, application, target)
                await uow.rule_applications.update(application)
                await uow.commit()
        except ConcurrencyError:
            # The document changed meanwhile, or another worker went on.
            async with self._uow() as uow:
                application = await uow.rule_applications.get(id)
                if application.remaining[:1] == (target,):
                    application.record_skipped(target, because(ReasonCode.SKIP_CHANGED_MEANWHILE))
                    await uow.rule_applications.update(application)
                    await uow.commit()
        return False

    async def _apply_one(
        self,
        uow: UnitOfWork,
        user: User,
        rule: Rule,
        prepared: Prepared,
        application: RuleApplication,
        id: DocumentId,
    ) -> None:
        """Apply the rule to `id`, the next document of `application`, and record what it
        did."""
        document = await uow.documents.find(id)
        if document is None or not await _candidate(uow, user, rule, document):
            application.record_skipped(id, because(ReasonCode.SKIP_NOT_AVAILABLE))
            return
        before = copy.deepcopy(document)
        played = await self._play(
            uow,
            user,
            rule,
            document,
            prepared,
            accept=id in application.accept_conflicts,
            application=application.id,
            via=application.via,
        )
        plan = None if played is None else played.run.plan
        if (
            played is None
            or plan is None
            or not (plan.effects or played.sends or plan.asked or plan.notices)
        ):
            application.record_unchanged()
            return
        if played.problem is not None:
            application.record_skipped(id, played.problem)
            return
        if relates_between(before, document):  # the rule, or a space it filed into, changed it
            await queue_relate(uow, document.id, self._clock.now())
        await uow.documents.update(document)
        await uow.outbox.add(document.pull_events())
        application.record_applied()

    async def _play(
        self,
        uow: UnitOfWork,
        user: User,
        rule: Rule,
        document: Document,
        prepared: Prepared,
        *,
        accept: bool,
        application: RuleApplicationId | None = None,
        via: ViaToken | None = None,
    ) -> _Played | None:
        """Apply the rule to `document` in `uow`, with its log entry and the chain of the
        spaces it files the document into: what applying does and the preview plays (in a unit
        it does not commit). None if the rule does not hold."""
        if not await self._is_due(uow, rule, document):
            return None
        day = date_reached(rule, document, self._zone)
        run = await self._evaluate(uow, user, rule, document, prepared, accept=accept, day=day)
        if run is None:
            return None
        if not (run.plan.effects or run.sends or run.plan.asked or run.plan.notices):
            return _Played(run, None, ())
        now = self._clock.now()
        definitions = await field_definitions(uow)
        source = await uow.spaces.get(document.space_id)
        problem = await apply_plan(uow, document, run.plan, definitions, now)
        if problem is not None:
            return _Played(run, problem, ())
        sends, refused = await deliverable(uow, run.sends, document)
        await queue_sends(uow, sends, document, now)
        output = run.output() | await notify(uow, run.plan.notices, document, now)
        output |= await act(uow, document, now, hides=run.plan.hides, trashes=run.plan.trashes)
        if sends:
            output[SENDS] = [send.to_json() for send in sends]
        if refused:
            output[SENDS_REFUSED] = reasons_to_json(refused)
        input: dict[str, JsonValue] = {
            TRIGGER: TRIGGER_APPLY,
            ACTOR: str(user.id),
            **via_entry(via),
            "rules": checked_rules([rule]),
        }
        if application is not None:
            input["application_id"] = str(application)
        if day is not None:
            base, reached = day
            input[DATES] = [dates_entry(rule.id, base, reached)]
            await uow.rules.mark_dates([DateMark(rule.id, document.id, reached)])
        await uow.processing_log.append(
            entry_beside(
                document,
                node=Node.APPLY_RULES,
                model_version=RULES_APPLY,
                input=input,
                output=output,
                version=self._version,
                now=now,
            )
        )
        chain: list[ArrivalStep] = []
        if document.space_id != source.id:
            carried = Chain()
            carried.record(run.plan, document)
            chain = await self._arrival.after_arrival(
                uow,
                document=document,
                source=source,
                prepared=prepared,
                definitions=definitions,
                now=now,
                by_person=False,
                applier=user,
                via=via,
                chain=carried,
            )
        return _Played(run, None, tuple(chain), tuple(sends), tuple(refused))

    async def _evaluate(
        self,
        uow: UnitOfWork,
        user: User,
        rule: Rule,
        document: Document,
        prepared: Prepared,
        *,
        accept: bool,
        day: tuple[date, date] | None = None,
    ) -> RuleRun | None:
        """The rule on the document; None if it does not hold. `day`: the base date and the
        day it reached, for a rule with the trigger `date`."""
        definitions = await field_definitions(uow)
        triggers = (
            None
            if day is None
            else {rule.id: trigger_values(rule, *day, definitions, self._language)}
        )
        run = await run_rules(
            uow,
            self._matcher,
            self._templates,
            mode=Mode.RETROACTIVE,
            document=document,
            rules=[rule],
            prepared=prepared,
            origin=provenance(await uow.processing_log.list_for(document.id), document),
            definitions=definitions,
            accept_conflicts=accept,
            applier=user.id,
            now=self._clock.now(),
            triggers=triggers,
            zone=self._zone,
        )
        return run if run.plan.reports else None

    async def _is_due(self, uow: UnitOfWork, rule: Rule, document: Document) -> bool:
        """A rule with the trigger `date` holds once the document's base date reached its day,
        today included, and only if the rule did not run there for that day yet (a mark that
        is not pending); any other rule always."""
        if Trigger.DATE not in rule.definition.triggers:
            return True
        day = date_reached(rule, document, self._zone)
        if day is None or day[1] > local_day(self._clock.now(), self._zone):
            return False
        marks = await uow.rules.date_marks(rule.id, [document.id])
        return not any(mark.day == day[1] and not mark.pending for mark in marks)


async def _applicable_rule(uow: UnitOfWork, user: User, id: RuleId) -> Rule:
    """A space rule the editors of its space or an admin apply; a global rule anyone
    applies."""
    rule = await visible_rule(uow, user, id)
    if rule.deleted_at is not None:
        raise NotFoundError("rule", id)
    _not_asking(rule.definition)
    check_rule_facts(user, rule.definition)
    if rule.space_id is not None:
        space = await uow.spaces.find(rule.space_id)
        if space is None or not can_file_into(user, space):
            raise PermissionDeniedError(because(ReasonCode.SPACE_RULE_APPLY))
    return rule


def _not_asking(definition: RuleDefinition) -> None:
    """A rule whose steps ask a webhook runs on arrival only:
    InvalidTransitionError."""
    if definition.asks:
        raise InvalidTransitionError(because(ReasonCode.RULE_ASKS_ON_ARRIVAL, rule=definition.name))


async def _candidate(uow: UnitOfWork, user: User, rule: Rule, document: Document) -> bool:
    """The caller may edit the document, it is not being processed, and a space rule's
    document lies in its space."""
    if document.lane is None:
        return False
    if not rule.reaches(document.space_id):
        return False
    space = await uow.spaces.get(document.space_id)
    return can_edit_document(user, document, space)


def _application_id(job: Job) -> RuleApplicationId:
    """The application of an `APPLY_JOB`'s payload (`_enqueue`); KeyError or ValueError for a
    payload that is none."""
    return RuleApplicationId(UUID(str(job.payload[_APPLICATION])))


async def _enqueue(uow: UnitOfWork, id: RuleApplicationId, now: datetime) -> None:
    payload: JsonObject = {_APPLICATION: str(id)}
    await uow.jobs.enqueue(APPLY_JOB, payload, run_at=now, dedup_key=f"{APPLY_JOB}:{id}")


def _looked_at(rule: Rule) -> DocumentFilter:
    """The documents a dry run of `rule` looks at before its conditions: settled ones, of its
    space for a space rule (as `_candidate` asks)."""
    if rule.scope is RuleScope.SPACE and rule.space_id is not None:
        return replace(_WITH_LANE, spaces=frozenset({rule.space_id}))
    return _WITH_LANE


def _position(before: DocumentId | None) -> DocumentPosition | None:
    return DocumentPosition.after(before)
