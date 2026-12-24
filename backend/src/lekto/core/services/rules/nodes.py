"""The pipeline nodes `apply_rules` and `file`.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import (
    CHECKS,
    DOCUMENT_TYPE,
    SPACE,
    FieldCheck,
    field_key,
    node_reasons,
    open_checks,
)
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import DocumentTypeId, FieldId, SpaceId
from lekto.core.domain.json_value import JsonObject, JsonValue, as_list
from lekto.core.domain.links import Links
from lekto.core.domain.mail_intake import OriginRole
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.pipeline import RULES, TRIGGER, Node, NodeResult, NodeRun, Outcome
from lekto.core.domain.reasons import Reason, ReasonCode, because, reasons_to_json
from lekto.core.domain.rule_planner import REPORTS, REVIEWS, Mode, Notice, RuleAct
from lekto.core.domain.rules import Rule, Trigger
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.template_fields import Cause, Computed
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import field_definitions
from lekto.core.services._template_fields import compute_document, log_computed
from lekto.core.services.inbox import MODEL_NODES, latest_entries
from lekto.core.services.rules.running import (
    BACK_AND_FORTH,
    CHAIN,
    CHANGES_UNFIT,
    CHECKED,
    HIDES,
    NOTICES,
    PROBLEMS,
    SENDS,
    SENDS_REFUSED,
    SPACES,
    STEPS_LOG,
    STEPS_REPORTED,
    TRASHES,
    Chain,
    Prepared,
    Send,
    act,
    active_rules,
    apply_plan,
    checked_rules,
    deliverable,
    looped,
    notify,
    prepare,
    provenance,
    queue_sends,
    reachable_rules,
    space_rules,
)
from lekto.core.services.rules.situation import RunInput, TaskBook
from lekto.core.services.rules.steps import run_rules, task_book
from lekto.core.services.tasks.desk import TASKS_LOCK, Ask, TaskDesk
from lekto.core.services.tasks.settling import Delegation


class ApplyRulesNode:
    """Runs the rules with trigger `ingest`: the global ones and those of the document's space.
    If they file the document into another space, that space's rules run next on it, and so
    on: each space a document enters runs its rules, each at most once in the chain; rules
    that would file it back into a space it was in stop the chain, uncertain ("rules move it
    back and forth"); after a person decided that is only reported. The template fields are
    computed before the rules and again after them (`_template_fields`).

    The text is loaded and the patterns of every rule the chain may meet run here, outside any
    transaction; the rules are evaluated and applied when the result is stored, on the state
    that is stored. Conflicts, refused actions and forced reviews make the node uncertain: the
    document waits in the inbox before it is filed. So does a required field set by hand that
    has no value after the rules (`.knowledge/architecture/fields.md`), a required template
    field computed empty, and a rule's request through a webhook whose owner may not read the
    document, unless a person decided in this run (it is only reported then). The requests
    the rules send go when the document is filed (`FileNode`), from the output's `sends`; so
    do hiding it and laying it in the trash (`hides`, `trashes`).

    A rule whose steps ask a webhook (`steps`) has the node hand the request to a task and wait
    (`Delegation`): the chain is first walked on a copy of the document; while a rule waits for
    an answer nothing is applied, and the node runs anew whenever one of its tasks ends. Once
    every rule has what it waits for, the chain runs for real, with the answers. A step without
    an answer that says "red" fails the node, and no rule acts."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        store: ObjectStore,
        matcher: PatternMatcher,
        templates: TemplateRenderer,
        *,
        max_text: int,
        pipeline_version: str,
        desk: TaskDesk | None = None,
        links: Links | None = None,
        zone: ZoneInfo,
    ) -> None:
        """`desk`: places the tasks of steps that ask (without, no rule asks); `links`
        (`LEKTO_PUBLIC_URL`): the document's link in what a step asks with;
        `pipeline_version`: in the log entry of the template fields computed; `zone` (`TZ`):
        in which today is counted (`run_rules`)."""
        self._uow = uow
        self._store = store
        self._matcher = matcher
        self._templates = templates
        self._max_text = max_text
        self._version = pipeline_version
        self._desk = desk
        self._links = links
        self._zone = zone

    async def run(self, document: Document) -> RulesResult:
        async with self._uow() as uow:
            rules = await reachable_rules(
                uow, document.space_id, Trigger.INGEST, include_global=True
            )
        prepared = await prepare(
            self._store, self._matcher, rules, document, max_text=self._max_text
        )
        asks = self._desk is not None and any(rule.definition.asks for rule in rules)
        return RulesResult(
            prepared,
            self._matcher,
            self._templates,
            self._version,
            desk=self._desk if asks else None,
            links=self._links,
            zone=self._zone,
        )


@dataclass
class _Chain:
    """What walking the chain of spaces brought: the node's result, or the requests to send
    and whether a rule waits for an answer (nothing is final then), or a failure (red)."""

    result: NodeResult
    asks: list[Ask]
    waiting: bool
    failed: bool

    @property
    def pending(self) -> bool:
        return bool(self.asks) or self.waiting


@dataclass(frozen=True)
class RulesResult:
    prepared: Prepared
    matcher: PatternMatcher
    templates: TemplateRenderer
    version: str
    zone: ZoneInfo
    desk: TaskDesk | None = None
    links: Links | None = None

    async def apply(
        self, uow: UnitOfWork, document: Document, now: datetime
    ) -> NodeResult | Delegation:
        log = await uow.processing_log.list_for(document.id)
        if self.desk is None:
            return (await self._chain(uow, document, now, log, None, probe=False)).result
        locked = False
        while True:
            book = await task_book(uow, document, log)
            probe = await self._chain(uow, copy.deepcopy(document), now, log, book, probe=True)
            if probe.failed or not probe.pending:
                break
            if probe.asks:
                if not locked:
                    await uow.lock(TASKS_LOCK)
                    locked = True
                placed = await self.desk.place(
                    uow, document, Node.APPLY_RULES, probe.asks, now, locked=True
                )
                if any(task.status.settled for task in placed):
                    continue  # a request could not be made: the steps read it as no answer
            book = await task_book(uow, document, log)
            return Delegation(book.open_deadline())
        if probe.failed:
            return probe.result  # red: no rule acts
        return (await self._chain(uow, document, now, log, book, probe=False)).result

    async def _chain(
        self,
        uow: UnitOfWork,
        document: Document,
        now: datetime,
        log: Sequence[NodeRun],
        book: TaskBook | None,
        *,
        probe: bool,
    ) -> _Chain:
        """Walk the chain of spaces on `document` (`probe`: a copy, nothing else is written).
        Stops where a rule waits for an answer or the node fails."""
        definitions = await field_definitions(uow)
        typed = await _mail_type(uow, document, log, definitions, now)
        # The rules see the template fields computed; what they change computes them again.
        await compute_document(
            uow, self.templates, document, now, zone=self.zone, definitions=definitions
        )
        earlier = [space for space in chain_before(log) if space != document.space_id]
        visited = [*earlier, document.space_id]
        first = True
        chain = Chain()
        looked: list[Rule] = []
        output: JsonObject = {}
        reasons: list[Reason] = []
        sends: list[Send] = []
        notices: list[Notice] = []
        refused: list[Reason] = []
        unfit: list[Reason] = []
        hides: RuleAct | None = None
        trashes: RuleAct | None = None
        asks: list[Ask] = []
        waiting = False
        failures: list[Reason] = []
        while True:
            # The first space with the global rules, every one it enters with its own.
            rules = (
                await active_rules(uow, document.space_id, Trigger.INGEST)
                if first
                else await space_rules(uow, document.space_id, Trigger.INGEST)
            )
            first = False
            looked += rules
            if not rules:
                break
            origin = chain.origin(
                provenance(await uow.processing_log.list_for(document.id), document)
            )
            run = await run_rules(
                uow,
                self.matcher,
                self.templates,
                RunInput(
                    mode=Mode.INGEST,
                    document=document,
                    rules=rules,
                    prepared=self.prepared,
                    origin=origin,
                    definitions=definitions,
                    locked=origin.person,
                    book=book,
                    links=self.links,
                    now=now,
                    zone=self.zone,
                ),
            )
            output = _merged(output, run.output())
            if run.failures or run.pending:
                asks += run.asks
                waiting = waiting or run.waiting
                failures += run.failures
                break
            reasons += run.plan.reasons
            reasons += run.reviews
            target = run.plan.space
            if target is not None and target != document.space_id and target in visited:
                loop = await looped(uow, visited, target)
                # After a person decided it is only reported and the document stays where the
                # chain stopped, the space the person saw
                # (`.knowledge/closed/audit-leftovers.md`, question 3).
                if document.processing.decided:
                    output[BACK_AND_FORTH] = reasons_to_json([loop])
                else:
                    reasons.append(loop)
                problem = await apply_plan(
                    uow, document, replace(run.plan, space=None), definitions, now, arrive=not probe
                )
                unfit += [problem] if problem else []
                break
            problem = await apply_plan(uow, document, run.plan, definitions, now, arrive=not probe)
            if problem is not None:
                unfit.append(problem)  # nothing applied: its requests do not go either
            else:
                ok, not_sent = await deliverable(uow, run.sends, document)
                sends += ok
                notices += run.plan.notices
                refused += not_sent
                hides = hides or run.plan.hides
                trashes = trashes or run.plan.trashes
            chain.record(run.plan, document)
            if document.space_id == visited[-1]:
                break
            visited.append(document.space_id)
            if trashes is not None:  # it is laid in the trash once filed: no rule follows
                break
        input: dict[str, JsonValue] = {
            TRIGGER: Trigger.INGEST.value,
            CHECKED: checked_rules(looked),
        }
        if typed is not None:
            output[MAIL_TYPE] = str(typed)
        if earlier:
            input[CHAIN] = [str(space) for space in earlier]
        if failures:
            failed = NodeResult(
                outcome=Outcome.FAILED,
                reasons=tuple(failures),
                model_version=RULES,
                input=input,
                output=output,
            )
            return _Chain(failed, asks, waiting, failed=True)
        if len(visited) > len(earlier) + 1:
            output[SPACES] = [str(space) for space in visited[len(earlier) :]]
            if _suggested_here(log, document):
                document.settle(Node.JUDGE, now)
        if sends:
            output[SENDS] = [send.to_json() for send in sends]
        if notices:
            output[NOTICES] = [notice.to_json() for notice in notices]
        if hides is not None:
            output[HIDES] = hides.to_json()
        if trashes is not None:
            output[TRASHES] = trashes.to_json()
        if refused:
            output[SENDS_REFUSED] = reasons_to_json(refused)
            if not document.processing.decided:
                reasons += refused
        if unfit:
            output[CHANGES_UNFIT] = reasons_to_json(unfit)
            # After a person decided it is only reported.
            if not document.processing.decided:
                reasons += unfit
        # A new version of the original ends in the inbox, whatever it reads, until a person
        # confirmed it there.
        if document.processing.new_version and not document.processing.decided:
            reasons.append(because(ReasonCode.NEW_VERSION))
        if reasons:
            result = NodeResult(
                outcome=Outcome.UNCERTAIN,
                reasons=tuple(reasons),
                model_version=RULES,
                input=input,
                output=output,
            )
        else:
            result = NodeResult(outcome=Outcome.OK, model_version=RULES, input=input, output=output)
        computed = await compute_document(
            uow, self.templates, document, now, zone=self.zone, definitions=definitions
        )
        if not probe:
            await log_computed(
                uow, document, computed, {}, Cause.INTAKE, version=self.version, now=now, every=True
            )
        result = _waiting_for_hand(document, definitions, result, computed)
        return _Chain(result, asks, waiting, failed=False)


MAIL_TYPE = "mail_type"
"""In the node's output: the type a mail's text got from the mail rule or the mailbox."""


async def _mail_type(
    uow: UnitOfWork,
    document: Document,
    log: Sequence[NodeRun],
    definitions: Mapping[FieldId, FieldDefinition],
    now: datetime,
) -> DocumentTypeId | None:
    """Give a mail's text the type its mail rule (or mailbox) names, before the document's
    rules run, as a rule's action would; not where a person decided the type, nor where the
    type is gone. The type set, or None."""
    origin = await uow.mail_origins.find(document.id)
    if origin is None or origin.role is not OriginRole.COVER or origin.body_type_id is None:
        return None
    wanted = origin.body_type_id
    if DOCUMENT_TYPE in provenance(log, document).person or document.document_type_id == wanted:
        return None
    if await uow.document_types.find(wanted) is None:
        return None
    document.apply_changes(DocumentChanges(document_type_id=wanted), definitions, now)
    return wanted


def _suggested_here(log: Sequence[NodeRun], document: Document) -> bool:
    """Whether the judge is uncertain only because it suggested the space the document lies
    in now (the rules filed it there): nothing is left for a person to decide."""
    if document.processing.outcome(Node.JUDGE) is not Outcome.UNCERTAIN:
        return False
    entry = latest_entries(log).get(Node.JUDGE)
    if entry is None:
        return False
    open = open_checks(entry.result)
    return bool(open) and all(
        check.field == SPACE and check.suggestion == str(document.space_id) for check in open
    )


def chain_before(log: Sequence[NodeRun]) -> list[SpaceId]:
    """The spaces the rules of this processing filed the document through before a person's
    click let them go on: the chains of the latest `apply_rules` runs that waited for a person,
    one after the other, since the model's latest run. A chain goes on across a click, so the
    loop guard remembers them; a run that ended without waiting starts afresh."""
    latest = latest_entries(log, by_model=True)
    model_run = max((latest[node].run for node in MODEL_NODES if node in latest), default=0)
    runs = [
        entry
        for entry in log
        if entry.node is Node.APPLY_RULES
        and entry.result.model_version == RULES
        and entry.run >= model_run
    ]
    spaces: list[SpaceId] = []
    for entry in reversed(runs):
        if entry.result.outcome is not Outcome.UNCERTAIN:
            break
        chain = [SpaceId(UUID(str(space))) for space in as_list(entry.result.output.get(SPACES))]
        spaces = [*chain, *spaces]
    return list(dict.fromkeys(spaces))


def _merged(output: JsonObject, more: JsonObject) -> JsonObject:
    """The output of the rule runs of a chain: their reports, checks and reviews one after the
    other (one run: its own output)."""
    if not output:
        return more
    merged: JsonObject = dict(output)
    for key in (REPORTS, CHECKS, REVIEWS, PROBLEMS, STEPS_LOG, STEPS_REPORTED):
        if key in more:
            merged[key] = [*as_list(output.get(key)), *as_list(more[key])]
    return merged


def _waiting_for_hand(
    document: Document,
    definitions: Mapping[FieldId, FieldDefinition],
    result: NodeResult,
    computed: Computed | None = None,
) -> NodeResult:
    """`result`, uncertain with a check for each required field set by hand that neither a
    person nor a rule has given a value: the person enters it in the inbox; and for each
    required template field computed empty (`computed`), with why: the person gives what its
    template misses."""
    empty = {} if computed is None else computed.empty
    waiting = [
        FieldCheck(
            field=field_key(definition.id),
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(
                empty[definition.id]
                if definition.is_computed
                else because(ReasonCode.FIELD_BY_HAND_MISSING, field=definition.name),
            ),
        )
        for definition in sorted(definitions.values(), key=lambda item: sort_key(item.name))
        if (definition.assignment is Assignment.MANUAL or definition.id in empty)
        and definition.applies_to(document.document_type_id)
        and definition.is_required_for(document.document_type_id)
        and definition.id not in document.fields
    ]
    if not waiting:
        return result
    checks = result.output.get(CHECKS)
    output = {
        **result.output,
        CHECKS: [*as_list(checks), *(c.to_json() for c in waiting)],
    }
    reasons = (*result.reasons, *node_reasons(waiting))
    return replace(result, outcome=Outcome.UNCERTAIN, reasons=reasons, output=output)


class FileNode:
    """Files the document into its space; filing always succeeds. The requests the rules of
    this run send through webhooks, and their notifications, go now: a green document at once,
    a yellow one once a person confirmed it, a red one never, and none twice. So does a rule's
    hiding the document or laying it in the trash."""

    async def run(self, document: Document) -> FileResult:
        return FileResult()


@dataclass(frozen=True)
class FileResult:
    async def apply(self, uow: UnitOfWork, document: Document, now: datetime) -> NodeResult:
        run = document.processing.run
        entry = next(
            (
                item
                for item in reversed(await uow.processing_log.list_for(document.id))
                if item.node is Node.APPLY_RULES
                and item.run == run
                and item.result.model_version == RULES
            ),
            None,
        )
        sends = [] if entry is None else _sends(entry.result.output)
        await queue_sends(uow, sends, document, now)
        output: JsonObject = {SENDS: [send.to_json() for send in sends]} if sends else {}
        if entry is not None:
            output |= await notify(uow, _notices(entry.result.output), document, now)
            output |= await act(
                uow,
                document,
                now,
                hides=RuleAct.from_json(entry.result.output.get(HIDES)),
                trashes=RuleAct.from_json(entry.result.output.get(TRASHES)),
            )
        return NodeResult(outcome=Outcome.OK, output=output)


def _sends(output: JsonObject) -> list[Send]:
    return [send for item in as_list(output.get(SENDS)) if (send := Send.from_json(item))]


def _notices(output: JsonObject) -> list[Notice]:
    return [notice for item in as_list(output.get(NOTICES)) if (notice := Notice.from_json(item))]
