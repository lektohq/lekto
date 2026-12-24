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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import RuleId, SpaceId
from lekto.core.domain.json_value import JsonObject, JsonValue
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
from lekto.core.domain.rule_planner import Situation, plan
from lekto.core.domain.rules import (
    Action,
    AskWebhook,
    Condition,
    Missing,
    Rule,
    SendWebhook,
    StepCondition,
)
from lekto.core.domain.tasks import Task, TaskKind, TaskStatus, TaskStep
from lekto.core.domain.templates import TemplateValue, json_value
from lekto.core.domain.webhooks import Webhook
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._path_patterns import path_matches
from lekto.core.services._rejudge import rejudged
from lekto.core.services._templates import Names, document_json, rule_named, webhook_values
from lekto.core.services.relations import referred_types
from lekto.core.services.rules.running import (
    PatternKey,
    RuleRun,
    Send,
    facts,
    field_patterns,
    refusal,
    taxonomy,
)
from lekto.core.services.rules.situation import Evidence, RunInput, TaskBook, situation
from lekto.core.services.tasks.desk import Ask, TaskRequest

ASKING = "asking"
"""The status, in the log, of a step that asks with this run."""
NOT_ASKED = "not_asked"
"""The status, in the log, of a step that asks outside processing: it is not asked."""
MAX_LOGGED_ANSWER = 10_000
"""An answer longer than this (as JSON) is not repeated in the log; the task keeps it."""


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


@dataclass
class _Way:
    """How far the walk along one rule's steps came (`Walk`, which it ends in)."""

    match: Match
    actions: list[Action] = field(default_factory=list)
    steps: dict[str, JsonValue] = field(default_factory=dict)
    notes: list[Reason] = field(default_factory=list)
    log: list[JsonObject] = field(default_factory=list)

    @property
    def rule(self) -> Rule:
        return self.match.rule

    def ends(
        self,
        *,
        ask: Ask | None = None,
        waiting: bool = False,
        review: Reason | None = None,
        failure: Reason | None = None,
    ) -> Walk:
        """The rule ends here: the steps so far count."""
        return Walk(
            self.match,
            tuple(self.actions),
            self.steps,
            ask=ask,
            waiting=waiting,
            review=review,
            failure=failure,
            notes=tuple(self.notes),
            log=tuple(self.log),
        )


@dataclass(frozen=True)
class Walker:
    """What walking a rule's steps needs of the run (`run_rules`)."""

    uow: UnitOfWork
    matcher: PatternMatcher
    run: RunInput
    context: Situation

    async def walk(self, match: Match) -> Walk:
        if not match.rule.definition.has_steps:
            return Walk.plain(match)
        way = _Way(match)
        for index, step in enumerate(match.rule.definition.actions):
            match step:
                case StepCondition(conditions=group):
                    if not await self._holds(way, index, step, group):
                        return way.ends()
                case AskWebhook():
                    walk = await self._ask(way, index, step)
                    if walk is not None:
                        return walk
                case _:
                    way.actions.append(step)
        return way.ends()

    async def _holds(
        self, way: _Way, index: int, step: StepCondition, group: Group[Condition] | None
    ) -> bool:
        """Whether a condition step lets the document through as the steps before left it (one an
        update left without conditions: never); the rule's trust drops if it holds only with
        unconfirmed model values."""
        entry: JsonObject = {"step": index, "type": step.type}
        if group is None:
            way.log.append(entry | {"holds": False})
            return False
        facts = await self._facts(way)
        holds = evaluate(group, facts, self.run.definitions)
        way.log.append(entry | {"holds": bool(holds)})
        if not holds:
            return False
        if evaluate(group, facts, self.run.definitions, distrust=True) is not True:
            distrusted = (
                *way.match.distrusted,
                *distrusted_fields(group, facts, self.run.definitions),
            )
            way.match = replace(
                way.match, trusted=False, distrusted=tuple(dict.fromkeys(distrusted))
            )
        return True

    async def _ask(self, way: _Way, index: int, step: AskWebhook) -> Walk | None:
        """A step that asks: None if the rule goes on (it has its answer, or goes on without
        one); otherwise how the rule ends here."""
        rule, book = way.rule, self.run.book
        task = None if book is None else book.find(task_step(rule, step).key)
        entry: JsonObject = {"step": index, "type": step.type, "name": step.name}
        if task is not None:
            entry |= {"task_id": str(task.id), "status": task.status.value}
            if task.producer:
                entry["producer"] = task.producer
        if task is not None and task.status is TaskStatus.ANSWERED:
            way.steps[step.name] = task.answer
            way.log.append(entry | _answer_log(task.answer))
            return None
        if task is not None and task.status.settled:
            assert task.reason is not None
            return self._without_answer(way, entry, task.reason, step.missing)
        if task is not None and task.status is TaskStatus.OPEN:
            way.log.append(entry)
            return way.ends(waiting=True)
        if book is None:
            # Outside processing (a person moved the document into the rule's space) nothing
            # waits for an answer: the rule ends here, its steps before count.
            way.log.append(entry | {"status": NOT_ASKED})
            return way.ends()
        refused = await self._refused(rule, step)
        if refused is not None:
            # A webhook the rule may not ask through holds the document for a person.
            return self._without_answer(way, entry, refused, Missing.YELLOW)
        webhook = await self.uow.webhooks.get(step.webhook_id)
        ask = Ask(
            kind=TaskKind.ASK,
            # Where `_refused` found the owner may read it: the delivery checks there too.
            step=task_step(rule, step, self.run.document.space_id),
            webhook=webhook,
            timeout=step.timeout,
            request=await self._request(way, webhook),
            task=task,
        )
        way.log.append(entry | {"status": ASKING})
        return way.ends(ask=ask)

    async def _request(self, way: _Way, webhook: Webhook) -> TaskRequest:
        """What the webhook is asked with: the document as the steps before left it, and what
        its body's template sees."""
        state = await self._after(way)
        # As when the webhook hears of the document: its owner's rights say what it sees.
        owner = await self.uow.users.find(webhook.owner_id)
        space = await self.uow.spaces.get(state.space_id)
        editor = owner is not None and edits_in_reach(owner, state, space)
        links, zone = self.run.links, self.run.zone
        names = await Names.load(self.uow)
        return TaskRequest(
            document=await document_json(names, state, links, zone=zone),
            values=await webhook_values(
                names, state, links, self.run.prepared.codes, zone=zone, editor=editor
            ),
            rule=rule_named(way.rule.id, way.rule.definition.name),
            steps=dict(way.steps),
        )

    def _without_answer(
        self, way: _Way, entry: JsonObject, reason: Reason, missing: Missing
    ) -> Walk | None:
        """No answer: as `missing` says. After a person decided in the run, it is only
        reported (`Walk.notes`), and the rule goes on."""
        entry |= {"reason": reason.to_json()}
        if self.run.document.processing.decided:
            way.notes.append(reason)
            way.log.append(entry | {"reported": True})
            return None
        way.log.append(entry)
        match missing:
            case Missing.CONTINUE:
                return None
            case Missing.YELLOW:
                return way.ends(review=reason)
            case Missing.RED:
                return way.ends(failure=reason)

    async def _refused(self, rule: Rule, step: AskWebhook) -> Reason | None:
        """Why the rule may not ask through the step's webhook now (`running.refusal`)."""
        return await refusal(
            self.uow,
            step.webhook_id,
            rule.current.created_by,
            rule.definition.name,
            self.run.document,
        )

    async def _after(self, way: _Way) -> Document:
        """The document as the rule's actions so far leave it, alone (a copy)."""
        state = copy.deepcopy(self.run.document)
        if not way.actions:
            return state
        alone = plan(
            [way.match],
            replace(
                self.context,
                actions={way.rule.id: tuple(way.actions)},
                steps={way.rule.id: _template_steps(way.steps)},
            ),
        )
        with contextlib.suppress(ValidationError):  # actions that do not fit change nothing
            state.apply_changes(alone.changes, self.run.definitions, self.run.now)
        if alone.space is not None:
            state.space_id = alone.space
        state.pull_events()
        return state

    async def _facts(self, way: _Way) -> Facts:
        """The facts of the document as the steps so far leave it, their answers among them."""
        state, context = await self._after(way), self.context
        patterns, _ = await field_patterns(self.matcher, [way.rule], state, context.kept_facts)
        found = facts(
            state,
            self.run.prepared,
            patterns,
            self.run.origin,
            context.taxonomy,
            context.kept_facts,
            context.referred_types.get(way.rule.current.created_by, ()),
            mail=context.mail,
            folder=context.folder,
        )
        return replace(found, steps=way.steps)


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
    uow: UnitOfWork, matcher: PatternMatcher, templates: TemplateRenderer, run: RunInput
) -> RuleRun:
    """Evaluate the rules of `run` on its document, walk the steps of those that match and plan
    their change (nothing is applied)."""
    document, rules, definitions = run.document, run.rules, run.definitions
    evidence = await _evidence(uow, matcher, run)
    patterns, problems = await field_patterns(matcher, rules, document, evidence.kept_facts)
    before = run.before
    loaded = await taxonomy(uow, [document, *([] if before is None else [before[0]])], rules)

    def seen(
        state: Document, found: Mapping[PatternKey, bool], kept: Sequence[DocumentFact]
    ) -> Facts:
        return facts(
            state,
            run.prepared,
            found,
            run.origin,
            loaded.taxonomy,
            kept,
            mail=evidence.mail,
            folder=evidence.folder,
        )

    earlier = evidence.kept_facts if run.kept_before is None else run.kept_before
    matched = matches(
        rules,
        seen(document, patterns, evidence.kept_facts),
        definitions,
        before=None if before is None else seen(*before, earlier),
        referred=evidence.referred_types,
    )
    context = await situation(
        uow, templates, run, [match.rule for match in matched], evidence, loaded
    )
    walker = Walker(uow, matcher, run, context)
    walks = [await walker.walk(match) for match in matched]
    acting = [walk for walk in walks if walk.failure is None]
    context = replace(
        context,
        actions={walk.rule.id: walk.actions for walk in acting if walk.ended_early},
        steps=template_steps(acting),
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
        run.prepared.problems + problems,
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


async def _evidence(uow: UnitOfWork, matcher: PatternMatcher, run: RunInput) -> Evidence:
    document = run.document
    folder = FolderOf.of(await uow.folder_origins.find(document.id))
    if folder is not None:
        wanted = {key for rule in run.rules for key in rule.definition.path_patterns()}
        folder = replace(folder, matches=await path_matches(matcher, wanted, folder.paths))
    return Evidence(
        kept_facts=tuple(await uow.document_facts.of_document(document.id)),
        referred_types=await referred_types(
            uow, document, {rule.current.created_by for rule in run.rules}, zone=run.zone
        ),
        mail=MailOf.of(await uow.mail_origins.find(document.id)),
        folder=folder,
    )
