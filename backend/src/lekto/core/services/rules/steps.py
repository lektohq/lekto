"""A rule's steps, one after the other (`.knowledge/decisions/2026-10-25-webhooks-and-tasks.md`).

A rule whose conditions hold goes through its steps in order: actions (which the planner
combines with the other rules' at the end), conditions on the document as the rule's own steps
before left it (`StepCondition`: if one does not hold, the rule ends there and its steps before
count), and steps that ask a webhook (`AskWebhook`): their answer is `steps.<name>` for the
steps after them. A step that asks and has no answer yet ends the walk: the rule waits for it
(`Walk.ask`, `Walk.waiting`), and the node delegates (`rules.nodes`). Without an answer (none in
time, an error, an invalid one) the step does what it says (`Missing`): the node fails (red),
the rule ends there (yellow), or it goes on without `steps.<name>`. Once a person decided in the
run (`Processing.decided`), a missing answer is only reported. Outside processing (the rules a
space runs when a person moves a document into it) a step that asks is not asked: the rule ends
there.

What the tasks brought is read from the tasks of the node's run (`TaskBook`); after a
confirmation in the inbox, whatever it changed, and after judging again once a name or an
identifier became known (`services._rejudge`), from those of the run before as well: an answer
stays, the steps do not ask again (`.knowledge/closed/rule-asks-twice.md`). Only a new run a
person starts ("Reprocess") asks anew.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

import contextlib
import copy
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import FieldId, RuleId, SpaceId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.links import Links
from lekto.core.domain.periods import local_day
from lekto.core.domain.permissions import edits_in_reach
from lekto.core.domain.pipeline import PERSON, Node, NodeRun
from lekto.core.domain.reasons import Reason
from lekto.core.domain.rule_conditions import (
    Facts,
    FolderOf,
    MailOf,
    Match,
    distrusted_fields,
    evaluate,
    matches,
)
from lekto.core.domain.rule_planner import Mode, Situation, plan
from lekto.core.domain.rules import Action, AskWebhook, Missing, Rule, SendWebhook, StepCondition
from lekto.core.domain.tasks import Task, TaskKind, TaskStatus, TaskStep
from lekto.core.domain.templates import TemplateValue, json_value
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._path_patterns import path_matches
from lekto.core.services._rejudge import rejudged
from lekto.core.services._templates import Names, document_json, rule_named, webhook_values
from lekto.core.services.relations import referred_types
from lekto.core.services.rules.running import (
    PatternKey,
    Prepared,
    Provenance,
    RuleRun,
    Send,
    facts,
    field_patterns,
    refusal,
    situation,
    taxonomy,
)
from lekto.core.services.tasks.desk import Ask, TaskRequest

ASKING = "asking"
"""The status, in the log, of a step that asks with this run."""
NOT_ASKED = "not_asked"
"""The status, in the log, of a step that asks outside processing: it is not asked."""
MAX_LOGGED_ANSWER = 10_000
"""An answer longer than this (as JSON) is not repeated in the log; the task keeps it."""


@dataclass(frozen=True)
class TaskBook:
    """What the tasks of a node's run brought, by what they ask for (`Task.key`): `current`
    those of the run, `earlier` those of the runs before that a confirmation or judging again
    carries on (answered or ended without an answer)."""

    current: Mapping[str, Task] = field(default_factory=dict)
    earlier: Mapping[str, Task] = field(default_factory=dict)

    def find(self, key: str) -> Task | None:
        return self.current.get(key) or self.earlier.get(key)

    def open_deadline(self) -> datetime | None:
        """When the last open task of the run ends at the latest."""
        deadlines = [
            task.deadline
            for task in self.current.values()
            if task.status is TaskStatus.OPEN and task.deadline is not None
        ]
        return max(deadlines, default=None)


async def task_book(uow: UnitOfWork, document: Document, log: Sequence[NodeRun]) -> TaskBook:
    """The tasks of the rules node in the document's run, and of the runs before it that a
    confirmation or judging again carries on."""
    run = document.processing.run
    current = {
        task.key: task for task in await uow.tasks.list_for_run(document.id, Node.APPLY_RULES, run)
    }
    earlier: dict[str, Task] = {}
    while run > 1 and _carries_on(log, run):
        run -= 1
        for task in reversed(await uow.tasks.list_for_run(document.id, Node.APPLY_RULES, run)):
            if task.status in (TaskStatus.ANSWERED, TaskStatus.FAILED, TaskStatus.EXPIRED):
                earlier.setdefault(task.key, task)
    return TaskBook(current, earlier)


def _carries_on(log: Sequence[NodeRun], run: int) -> bool:
    """Whether `run` carries on the run before it: it began with a confirmation in the inbox,
    whatever it changed (a value, the tags, the space, the type, which reads the fields again),
    or with judging again (`_rejudge.rejudged`)."""
    return rejudged(log, run) or any(
        entry.run == run and entry.node is Node.APPLY_RULES and entry.result.model_version == PERSON
        for entry in log
    )


@dataclass(frozen=True)
class Walk:
    """How far a rule's steps went on a document.

    - `match`: the rule as it matched; its trust drops if a condition step holds only with
      unconfirmed model values.
    - `actions`: the actions that count: all of them, or those before the step where the
      rule ended (a condition that does not hold, an answer that did not come, a step that
      asks and waits).
    - `steps`: the answers so far, by step name.
    - `ask`: the request of the step the rule waits at, if it is to be sent (or waits to be
      sent: its task is queued); `waiting`: it waits for a task that was sent.
    - `review`: why the document waits for a person (yellow); `failure`: why the node fails
      (red); `notes`: what is only reported.
    - `log`: each step that is not an action, for the processing log.
    """

    match: Match
    actions: tuple[Action, ...]
    steps: dict[str, JsonValue] = field(default_factory=dict)
    ask: Ask | None = None
    waiting: bool = False
    review: Reason | None = None
    failure: Reason | None = None
    notes: tuple[Reason, ...] = ()
    log: tuple[JsonObject, ...] = ()

    @property
    def rule(self) -> Rule:
        return self.match.rule

    @property
    def ended_early(self) -> bool:
        return len(self.actions) != len(
            [step for step in self.rule.definition.actions if _is_action(step)]
        )

    @classmethod
    def plain(cls, match: Match) -> Walk:
        """A rule without steps between its actions: all of them count."""
        return cls(match, tuple(match.rule.definition.actions))


@dataclass(frozen=True)
class Walker:
    """What walking a rule's steps needs of the run (`running.run_rules`)."""

    uow: UnitOfWork
    matcher: PatternMatcher
    document: Document
    context: Situation
    prepared: Prepared
    origin: Provenance
    definitions: Mapping[FieldId, FieldDefinition]
    book: TaskBook | None
    links: Links | None
    now: datetime

    async def walk(self, match: Match) -> Walk:
        rule = match.rule
        if not rule.definition.has_steps:
            return Walk.plain(match)
        decided = self.document.processing.decided
        actions: list[Action] = []
        steps: dict[str, JsonValue] = {}
        notes: list[Reason] = []
        log: list[JsonObject] = []
        for index, step in enumerate(rule.definition.actions):
            match step:
                case StepCondition(conditions=group):
                    if group is None:  # an update dropped them all: it lets no document through
                        log.append({"step": index, "type": step.type, "holds": False})
                        return Walk(
                            match, tuple(actions), steps, notes=tuple(notes), log=tuple(log)
                        )
                    state = await self._after(match, actions, steps)
                    facts = await self._facts(rule, state, steps)
                    holds = evaluate(group, facts, self.definitions)
                    log.append({"step": index, "type": step.type, "holds": bool(holds)})
                    if not holds:
                        return Walk(
                            match, tuple(actions), steps, notes=tuple(notes), log=tuple(log)
                        )
                    if evaluate(group, facts, self.definitions, distrust=True) is not True:
                        distrusted = (
                            *match.distrusted,
                            *distrusted_fields(group, facts, self.definitions),
                        )
                        match = replace(
                            match, trusted=False, distrusted=tuple(dict.fromkeys(distrusted))
                        )
                case AskWebhook():
                    walk = await self._ask(match, index, step, actions, steps, notes, log, decided)
                    if walk is None:
                        continue  # answered, or goes on without an answer
                    return replace(walk, notes=tuple(notes))
                case _:
                    actions.append(step)
        return Walk(match, tuple(actions), steps, notes=tuple(notes), log=tuple(log))

    async def _ask(
        self,
        match: Match,
        index: int,
        step: AskWebhook,
        actions: list[Action],
        steps: dict[str, JsonValue],
        notes: list[Reason],
        log: list[JsonObject],
        decided: bool,
    ) -> Walk | None:
        """A step that asks: None if the rule goes on (it has its answer, or goes on without
        one); otherwise how the rule ends here. `steps`, `notes` and `log` grow with the
        step."""
        rule = match.rule
        key = task_step(rule, step).key
        task = None if self.book is None else self.book.find(key)
        entry: JsonObject = {"step": index, "type": step.type, "name": step.name}
        if task is not None:
            entry |= {"task_id": str(task.id), "status": task.status.value}
            if task.producer:
                entry["producer"] = task.producer
        if task is not None and task.status is TaskStatus.ANSWERED:
            steps[step.name] = task.answer
            log.append(entry | _answer_log(task.answer))
            return None
        if task is not None and task.status.settled:
            assert task.reason is not None
            log.append(entry | {"reason": task.reason.to_json()})
            return self._without_answer(
                match, step, actions, steps, notes, log, task.reason, decided
            )
        if task is not None and task.status is TaskStatus.OPEN:
            log.append(entry)
            return Walk(match, tuple(actions), steps, waiting=True, log=tuple(log))
        if self.book is None:
            # Outside processing (a person moved the document into the rule's space) nothing
            # waits for an answer: the rule ends here, its steps before count.
            log.append(entry | {"status": NOT_ASKED})
            return Walk(match, tuple(actions), steps, log=tuple(log))
        refused = await self._refused(rule, step)
        if refused is not None:
            log.append(entry | {"reason": refused.to_json()})
            return self._without_answer(
                match, step, actions, steps, notes, log, refused, decided, refused=True
            )
        webhook = await self.uow.webhooks.get(step.webhook_id)
        state = await self._after(match, actions, steps)
        # As when the webhook hears of the document: its owner's rights say what it sees.
        owner = await self.uow.users.find(webhook.owner_id)
        space = await self.uow.spaces.get(state.space_id)
        editor = owner is not None and edits_in_reach(owner, state, space)
        zone = self.context.zone
        names = await Names.load(self.uow)
        request = TaskRequest(
            document=await document_json(names, state, self.links, zone=zone),
            values=await webhook_values(
                names, state, self.links, self.prepared.codes, zone=zone, editor=editor
            ),
            rule=rule_named(rule.id, rule.definition.name),
            steps=dict(steps),
        )
        ask = Ask(
            kind=TaskKind.ASK,
            # Where `_refused` found the owner may read it: the delivery checks there too.
            step=task_step(rule, step, self.document.space_id),
            webhook=webhook,
            timeout=step.timeout,
            request=request,
            task=task,
        )
        log.append(entry | {"status": ASKING})
        return Walk(match, tuple(actions), steps, ask=ask, log=tuple(log))

    def _without_answer(
        self,
        match: Match,
        step: AskWebhook,
        actions: list[Action],
        steps: dict[str, JsonValue],
        notes: list[Reason],
        log: list[JsonObject],
        reason: Reason,
        decided: bool,
        *,
        refused: bool = False,
    ) -> Walk | None:
        """No answer: as the step says (`Missing`); a webhook the rule may not ask through
        holds the document for a person. After a person decided in the run, it is only
        reported (`notes`), and the rule goes on."""
        missing = Missing.YELLOW if refused else step.missing
        if decided:
            notes.append(reason)
            log[-1] = log[-1] | {"reported": True}
            return None
        if missing is Missing.CONTINUE:
            return None
        if missing is Missing.YELLOW:
            return Walk(match, tuple(actions), steps, review=reason, log=tuple(log))
        return Walk(match, tuple(actions), steps, failure=reason, log=tuple(log))

    async def _refused(self, rule: Rule, step: AskWebhook) -> Reason | None:
        """Why the rule may not ask through the step's webhook now (`running.refusal`)."""
        return await refusal(
            self.uow, step.webhook_id, rule.current.created_by, rule.definition.name, self.document
        )

    async def _after(
        self, match: Match, actions: Sequence[Action], steps: Mapping[str, JsonValue]
    ) -> Document:
        """The document as the rule's actions so far leave it, alone (a copy)."""
        state = copy.deepcopy(self.document)
        if not actions:
            return state
        alone = plan(
            [match],
            replace(
                self.context,
                actions={match.rule.id: tuple(actions)},
                steps={match.rule.id: _template_steps(steps)},
            ),
        )
        with contextlib.suppress(ValidationError):  # actions that do not fit change nothing
            state.apply_changes(alone.changes, self.definitions, self.now)
        if alone.space is not None:
            state.space_id = alone.space
        state.pull_events()
        return state

    async def _facts(self, rule: Rule, state: Document, steps: Mapping[str, JsonValue]) -> Facts:
        patterns, _ = await field_patterns(self.matcher, [rule], state, self.context.kept_facts)
        return Facts.of(
            state,
            kept_facts=self.context.kept_facts,
            referred_types=self.context.referred_types.get(rule.current.created_by, ()),
            text=self.prepared.text,
            patterns={**self.prepared.patterns, **patterns},
            unverified=self.origin.unverified,
            unverified_tags=self.origin.model_tags,
            taxonomy=self.context.taxonomy,
            steps=steps,
            mail=self.context.mail,
            folder=self.context.folder,
        )


def task_step(rule: Rule, step: AskWebhook, space: SpaceId | None = None) -> TaskStep:
    """The task's step of `step`; `space`: the space the rule asks in."""
    return TaskStep(rule.id, rule.current.number, rule.definition.name, step.name, space)


def template_steps(walks: Sequence[Walk]) -> dict[RuleId, Mapping[str, TemplateValue]]:
    """What each rule's templates see as `steps`, by rule."""
    return {walk.rule.id: _template_steps(walk.steps) for walk in walks if walk.steps}


def _template_steps(steps: Mapping[str, JsonValue]) -> dict[str, TemplateValue]:
    return {
        name: value for name, answer in steps.items() if (value := json_value(answer)) is not None
    }


def _answer_log(answer: JsonValue) -> JsonObject:
    if len(json.dumps(answer, ensure_ascii=False)) > MAX_LOGGED_ANSWER:
        return {"answer_too_long": True}
    return {"answer": answer}


def _is_action(step: object) -> bool:
    return not isinstance(step, AskWebhook | StepCondition)


# --- one run ------------------------------------------------------------------------------------


async def run_rules(
    uow: UnitOfWork,
    matcher: PatternMatcher,
    templates: TemplateRenderer,
    *,
    mode: Mode,
    document: Document,
    rules: Sequence[Rule],
    prepared: Prepared,
    origin: Provenance,
    definitions: Mapping[FieldId, FieldDefinition],
    before: tuple[Document, Mapping[PatternKey, bool]] | None = None,
    kept_before: Sequence[DocumentFact] | None = None,
    locked: Collection[str] = (),
    accept_conflicts: bool = False,
    applier: UserId | None = None,
    book: TaskBook | None = None,
    links: Links | None = None,
    now: datetime | None = None,
    triggers: Mapping[RuleId, Mapping[str, TemplateValue]] | None = None,
    zone: ZoneInfo,
) -> RuleRun:
    """Evaluate `rules` on the document, walk the steps of those that match and plan their
    change (nothing is applied). `before`: for a change, the state before it and its field
    pattern results (`kept_before`: the facts before it, where a person decided one; else the
    facts are as now); only rules that become true with the change act. `applier`: who applies
    the rules to existing documents. `book`: what the tasks of the node's run brought, on
    arrival; without it, no step asks (`links`: where consumers answer). `triggers`: what the
    templates of each rule with the trigger `date` see as `trigger` (`Situation.triggers`).
    `zone` (`TZ`): in which today, the day of `now` (or of the document's last change), is
    counted for the resubmission the rules set (`Situation.today`), and the day a document
    without a date came in for the relations."""
    kept = tuple(await uow.document_facts.of_document(document.id))
    patterns, problems = await field_patterns(matcher, rules, document, kept)
    loaded = await taxonomy(uow, [document, *([] if before is None else [before[0]])], rules)
    referred = await referred_types(
        uow, document, {rule.current.created_by for rule in rules}, zone=zone
    )
    mail = MailOf.of(await uow.mail_origins.find(document.id))
    folder = FolderOf.of(await uow.folder_origins.find(document.id))
    if folder is not None:
        wanted = {key for rule in rules for key in rule.definition.path_patterns()}
        found = await path_matches(matcher, wanted, folder.paths)
        folder = replace(folder, matches=found)
    now_facts = facts(
        document, prepared, patterns, origin, loaded.taxonomy, kept, mail=mail, folder=folder
    )
    before_facts = None
    if before is not None:
        earlier = kept if kept_before is None else tuple(kept_before)
        before_facts = facts(
            before[0],
            prepared,
            before[1],
            origin,
            loaded.taxonomy,
            earlier,
            mail=mail,
            folder=folder,
        )
    matched = matches(rules, now_facts, definitions, before=before_facts, referred=referred)
    context = await situation(
        uow,
        mode=mode,
        document=document,
        rules=[match.rule for match in matched],
        definitions=definitions,
        origin=origin,
        templates=templates,
        locked=locked,
        person_added_tags=origin.tags_added,
        person_removed_tags=origin.tags_removed,
        accept_conflicts=accept_conflicts,
        loaded=loaded,
        applier=applier,
        kept_facts=kept,
        codes=prepared.codes,
        referred_types=referred,
        mail=mail,
        folder=folder,
        zone=zone,
    )
    walker = Walker(
        uow,
        matcher,
        document,
        context,
        prepared,
        origin,
        definitions,
        book,
        links,
        now or document.updated_at,
    )
    walks = [await walker.walk(match) for match in matched]
    acting = [walk for walk in walks if walk.failure is None]
    context = replace(
        context,
        actions={walk.rule.id: walk.actions for walk in acting if walk.ended_early},
        steps=template_steps(acting),
        triggers=dict(triggers or {}),
        today=local_day(now or document.updated_at, zone),
    )
    sends = tuple(
        Send(
            rule_id=walk.rule.id,
            version=walk.rule.current.number,
            name=walk.rule.definition.name,
            author=walk.rule.current.created_by,
            webhook_id=action.webhook_id,
        )
        for walk in acting
        for action in walk.actions
        if isinstance(action, SendWebhook)
    )
    return RuleRun(
        plan([walk.match for walk in acting], context),
        prepared.problems + problems,
        sends,
        asks=tuple(walk.ask for walk in walks if walk.ask is not None),
        waiting=any(walk.waiting for walk in walks),
        reviews=tuple(walk.review for walk in walks if walk.review is not None),
        failures=tuple(walk.failure for walk in walks if walk.failure is not None),
        notes=tuple(note for walk in walks for note in walk.notes),
        steps=tuple(
            {"rule_id": str(walk.rule.id), "steps": list[JsonValue](walk.log)}
            for walk in walks
            if walk.log
        ),
    )
