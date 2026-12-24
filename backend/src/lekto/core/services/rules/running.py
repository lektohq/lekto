"""What every rule run needs: the rules that apply to a document, its text and pattern results,
where its values came from (model, person), and the facts about spaces and master data.

Loading the text and running the regular expressions on it happens before the unit of work that
stores the result (`prepare`). Patterns on field values run inside it, on the state that is
stored.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-rules.md`.
"""

import asyncio
import logging
import time
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import (
    CHANGE_FIELDS,
    CONTACT,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    SPACE,
    TAGS,
    TITLE,
    TOPIC,
    checks_of,
    field_key,
)
from lekto.core.domain.codes import Code
from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import NotFoundError, PatternTimeoutError, ValidationError
from lekto.core.domain.evidence import DocumentText
from lekto.core.domain.fields import FieldDefinition, field_to_json
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    WebhookId,
)
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    as_list,
    as_object,
    as_uuid,
    same_json,
)
from lekto.core.domain.pipeline import (
    ACCEPTED,
    ACTOR,
    CHANGED,
    CHOSEN_SPACE,
    CORRECTED,
    ENTERED,
    KEPT,
    PERSON,
    PERSON_SPACE,
    RULES,
    RULES_CHANGE,
    TAGS_ADDED,
    TAGS_REMOVED,
    TRIGGER,
    Node,
    NodeRun,
    Outcome,
    via_entry,
)
from lekto.core.domain.push import PendingNotice, PushKind, PushPreferences
from lekto.core.domain.reasons import Reason, ReasonCode, because, reasons_to_json
from lekto.core.domain.rule_conditions import (
    Facts,
    FolderOf,
    MailOf,
    PatternSubject,
    Taxonomy,
    pattern_subjects,
    pattern_text,
)
from lekto.core.domain.rule_planner import (
    Mode,
    Notice,
    RuleAct,
    RulePlan,
    RuleReport,
    Situation,
    SpaceTarget,
    applied_values,
    reviewing_rules,
)
from lekto.core.domain.rules import TEXT_TARGET, Recipients, Rule, SetSpace, Trigger
from lekto.core.domain.spaces import Space, space_label
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.users import User
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import may_reach, user_labels
from lekto.core.services._push_queue import RULE_PARAM, queue_push
from lekto.core.services._tags import tag_tree
from lekto.core.services._templates import rule_named
from lekto.core.services._trash import put_in_trash
from lekto.core.services.inbox import MODEL_NODES, arrived, field_checks, latest_entries
from lekto.core.services.objects import load_codes, load_text
from lekto.core.services.tasks.desk import Ask
from lekto.core.services.titles import machine_title
from lekto.core.services.webhooks.delivery import queue_rule_send

log = logging.getLogger(__name__)


type PatternKey = tuple[str, str, bool]


async def active_rules(uow: UnitOfWork, space: SpaceId, trigger: Trigger | None) -> list[Rule]:
    """The enabled rules for a document in `space`: the global ones, and the space's own.
    `trigger` None: any trigger."""
    rules = await uow.rules.list_for(spaces=[space], include_global=True)
    return sorted(
        (
            rule
            for rule in rules
            if rule.is_active and (trigger is None or trigger in rule.definition.triggers)
        ),
        key=lambda rule: rule.order,
    )


async def space_rules(uow: UnitOfWork, space: SpaceId, trigger: Trigger) -> list[Rule]:
    """The enabled rules of `space` itself with `trigger` (no global ones): those that run
    when a completed document enters the space."""
    rules = await uow.rules.list_for(spaces=[space], include_global=False)
    return sorted(
        (rule for rule in rules if rule.is_active and trigger in rule.definition.triggers),
        key=lambda rule: rule.order,
    )


async def reachable_rules(
    uow: UnitOfWork, start: SpaceId, trigger: Trigger, *, include_global: bool
) -> list[Rule]:
    """The rules a document entering `start` may meet: those of `start` (with the global ones
    if `include_global`), and of every space they or the next ones file into (`set_space`),
    each once; for preparing their patterns before the transaction that runs them."""
    found: dict[RuleId, Rule] = {}
    seen: set[SpaceId] = set()
    queue = [start]
    first = True
    while queue:
        space = queue.pop(0)
        if space in seen:
            continue
        seen.add(space)
        rules = (
            await active_rules(uow, space, trigger)
            if first and include_global
            else await space_rules(uow, space, trigger)
        )
        first = False
        for rule in rules:
            found.setdefault(rule.id, rule)
            queue.extend(
                action.space_id
                for action in rule.definition.actions
                if isinstance(action, SetSpace) and action.space_id not in seen
            )
    return sorted(found.values(), key=lambda rule: rule.order)


def back_and_forth(names: Sequence[str]) -> Reason:
    """Why a chain of moves stopped: the rules would file the document into a space it was
    in already in this chain (each space at most once)."""
    return because(ReasonCode.RULES_BACK_AND_FORTH, spaces=list(names))


async def looped(uow: UnitOfWork, visited: Sequence[SpaceId], target: SpaceId) -> Reason:
    """`back_and_forth` for a chain through `visited` that would come to `target` again, the
    spaces by how a person reads them."""
    people = await user_labels(uow)
    names = []
    for id in [*visited, target]:
        space = await uow.spaces.find(id)
        names.append(str(id) if space is None else space_label(space, people))
    return back_and_forth(names)


async def following_rules(uow: UnitOfWork, rules: Sequence[Rule]) -> list[Rule]:
    """The rules of the spaces `rules` may file a document into, and of the spaces those file it
    into: they run after them (trigger `ingest`, `ChangeRules.after_arrival`), so their patterns
    are prepared with them."""
    found: dict[RuleId, Rule] = {}
    for target in {
        action.space_id
        for rule in rules
        for action in rule.definition.actions
        if isinstance(action, SetSpace)
    }:
        for rule in await reachable_rules(uow, target, Trigger.INGEST, include_global=False):
            found.setdefault(rule.id, rule)
    return list(found.values())


def problem_output(problem: Reason) -> JsonObject:
    """Why the rules' change did not apply, for a log entry's output: in English (`problem`)
    and with its code (`problem_reason`)."""
    return {"problem": problem.text, "problem_reason": problem.to_json()}


# --- text and patterns ------------------------------------------------------------------------


PATTERN_BUDGET = 2.0
"""Seconds the patterns of one rule run may take together on one document; the patterns left
then do not match (each pattern also has its own time limit)."""


class PatternBudget:
    """Time left for running patterns."""

    def __init__(self, seconds: float = PATTERN_BUDGET) -> None:
        self._end = time.monotonic() + seconds

    @property
    def exhausted(self) -> bool:
        return time.monotonic() >= self._end


@dataclass(frozen=True)
class Prepared:
    """The document text as conditions see it, and the results of the regular expressions on
    it. `problems`: patterns that timed out or could not run (they do not match);
    `out_of_time`: some of them were skipped because the budget was used up."""

    text: DocumentText | None = None
    patterns: Mapping[PatternKey, bool] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    codes: tuple[Code, ...] = ()  # the codes on its pages, for templates (`facts.girocode`)
    out_of_time: bool = False


async def prepare(
    store: ObjectStore,
    matcher: PatternMatcher,
    rules: Sequence[Rule],
    document: Document,
    *,
    max_text: int,
    budget: PatternBudget | None = None,
) -> Prepared:
    """Load the text if a rule looks at it and run the rules' patterns on it; the codes on the
    pages if a rule may need them (`facts.girocode` of templates, `RuleDefinition.uses_codes`)."""
    codes: tuple[Code, ...] = ()
    if any(rule.definition.uses_codes for rule in rules):
        codes = await load_codes(store, document.id) or ()
    if not any(rule.definition.uses_text for rule in rules):
        return Prepared(codes=codes)
    if not document.processing.has_text:
        return Prepared(codes=codes)
    try:
        markdown = await load_text(store, document.id)
    except NotFoundError:
        return Prepared(codes=codes)
    text = await asyncio.to_thread(_searchable, markdown, max_text)
    keys = {key for rule in rules for key in rule.definition.patterns() if key[0] == TEXT_TARGET}
    results, problems, out_of_time = await _search(matcher, {key: text.raw for key in keys}, budget)
    return Prepared(text, results, problems, codes, out_of_time)


def _searchable(markdown: str, max_text: int) -> DocumentText:
    """The text the conditions read, with what `contains` searches; computed in a worker
    thread, outside the transaction of the rules."""
    return DocumentText.searchable(pattern_text(markdown, max_text))


async def field_patterns(
    matcher: PatternMatcher,
    rules: Sequence[Rule],
    document: Document,
    kept_facts: Sequence[DocumentFact] = (),
) -> tuple[dict[PatternKey, bool], tuple[str, ...]]:
    """The rules' patterns on the document's field values and its facts."""
    results, problems, _ = await _search(
        matcher, pattern_subjects(rules, document, None, kept_facts), None
    )
    return results, problems


async def _search(
    matcher: PatternMatcher,
    subjects: Mapping[PatternKey, PatternSubject],
    budget: PatternBudget | None,
) -> tuple[dict[PatternKey, bool], tuple[str, ...], bool]:
    """The patterns' results, what could not run, and whether some were skipped because the
    budget was used up."""
    budget = budget or PatternBudget()
    results: dict[PatternKey, bool] = {}
    problems: list[str] = []
    out_of_time = False
    for key, subject in subjects.items():
        _, pattern, case_sensitive = key
        if budget.exhausted:
            out_of_time = True
            problems.append(f"pattern {pattern!r} skipped: the time for patterns is used up")
            log.warning("rule pattern skipped", extra={"pattern": pattern, "error": "no time"})
            continue
        try:
            # Several values (the facts of a kind): it matches if it matches one of them.
            found = False
            for item in (subject,) if isinstance(subject, str) else subject:
                if await matcher.search(pattern, item, case_sensitive=case_sensitive):
                    found = True
                    break
            results[key] = found
        except (PatternTimeoutError, ValidationError) as error:
            problems.append(str(error))
            log.warning("rule pattern skipped", extra={"pattern": pattern, "error": str(error)})
    return results, tuple(problems), out_of_time


# --- where values came from -------------------------------------------------------------------

_DECISIONS = (ACCEPTED, ENTERED, KEPT, CHANGED)
_PERSON_ENTRIES = (PERSON, RULES_CHANGE, PERSON_SPACE)


@dataclass(frozen=True)
class Provenance:
    """Where the document's values came from, read from the processing log.

    - `model_values`: single fields (contact, type, topic, date, space, fields) whose value
      the model set in its latest run and no person has decided since, as JSON.
    - `machine_title`: the title the machine gave (`titles.machine_title`), if the document
      still has it and no person decided the title; applied to existing documents, rules
      replace it as they replace the file name.
    - `model_tags`: tags the model set that no person has decided on since.
    - `person`: fields a person decided (confirming in the inbox, or changing the document)
      since the model's latest run; `tags_added` and `tags_removed` by a person likewise.
    - `reviewed`: rules whose forced review a person confirmed in the current processing run.
    - `chained`: values in `model_values` that a rule of an earlier space in a chain set on
      unconfirmed values (`Chain`), not the model.
    """

    model_values: Mapping[str, JsonValue]
    model_tags: frozenset[TagId]
    person: frozenset[str]
    reviewed: frozenset[RuleId]
    tags_added: frozenset[TagId] = frozenset()
    tags_removed: frozenset[TagId] = frozenset()
    machine_title: str | None = None
    chained: frozenset[str] = frozenset()

    @property
    def unverified(self) -> frozenset[str]:
        return frozenset(
            name for name in (CONTACT, DOCUMENT_TYPE, TOPIC) if name in self.model_values
        )


def provenance(log: Sequence[NodeRun], document: Document) -> Provenance:
    latest = latest_entries(log, by_model=True)
    model_run = max((latest[node].run for node in MODEL_NODES if node in latest), default=0)
    person: set[str] = set()
    added: set[TagId] = set()
    removed: set[TagId] = set()
    for entry in log:
        if entry.run < model_run or entry.result.model_version not in _PERSON_ENTRIES:
            continue
        person |= _decided(entry)
        record = {**entry.result.input, **entry.result.output}
        for tag in _strings(record.get(TAGS_ADDED)):
            added.add(TagId(UUID(tag)))
            removed.discard(TagId(UUID(tag)))
        for tag in _strings(record.get(TAGS_REMOVED)):
            removed.add(TagId(UUID(tag)))
            added.discard(TagId(UUID(tag)))
    current = _current_values(document)
    model_values: dict[str, JsonValue] = {}
    model_tags: frozenset[TagId] = frozenset()
    for name, check in field_checks(log).items():
        if not check.ok or check.value is None or name in person:
            continue
        if name == TAGS:
            if isinstance(check.value, list):
                model_tags = frozenset(TagId(UUID(str(tag))) for tag in check.value) & frozenset(
                    document.tag_ids
                )
        elif name in current and same_json(current[name], check.value):
            model_values[name] = check.value
    run = document.processing.run
    reviewed: set[RuleId] = set()
    open_reviews: set[RuleId] = set()
    for entry in log:  # a confirmation answers the `apply_rules` entry before it
        if entry.result.model_version == RULES:
            open_reviews = reviewing_rules(entry.result.output)
        elif entry.result.model_version == PERSON and entry.run == run:
            reviewed |= open_reviews
    given = machine_title(log)
    return Provenance(
        model_values,
        model_tags,
        frozenset(person),
        frozenset(reviewed),
        frozenset(added),
        frozenset(removed),
        machine_title=given if TITLE not in person and document.title == given else None,
    )


def values_of_person(log: Sequence[NodeRun], document: Document) -> frozenset[str]:
    """The fields whose value on the document a person decided, in whatever run: neither the model
    nor a rule set the one it has now after them. `Provenance.person` says less: what they decided
    since the model's latest run, which rules leave alone."""
    current = _current_values(document)
    person: set[str] = set()
    for entry in log:
        result = entry.result
        given = given_before_reading(log, entry.run) if entry.node is Node.FIELDS else frozenset()
        checked = [(check.field, check.value) for check in checks_of(result)]
        for name, value in (*checked, *applied_values(result.output)):
            if name not in given and value is not None and same_json(current.get(name), value):
                person.discard(name)
        if result.model_version in _PERSON_ENTRIES:
            person |= _decided(entry)
    return frozenset(person)


def _decided(entry: NodeRun) -> set[str]:
    """The fields a person decided in an entry of theirs (`_PERSON_ENTRIES`)."""
    record = {**entry.result.input, **entry.result.output}
    return {name for key in _DECISIONS for name in _strings(record.get(key))}


def given_before_reading(log: Sequence[NodeRun], run: int) -> frozenset[str]:
    """The fields the person named on the confirmation the reading of the fields in `run`
    follows: that of `run` itself, or of the run before whose failed reading it repeats."""
    while True:
        for entry in log:
            if (
                entry.run == run
                and entry.node is Node.APPLY_RULES
                and entry.result.model_version == PERSON
            ):
                return frozenset(_strings(entry.result.output.get(CHANGED)))
        failed = any(
            entry.run == run - 1
            and entry.node is Node.FIELDS
            and entry.result.outcome is Outcome.FAILED
            for entry in log
        )
        if not failed:
            return frozenset()
        run -= 1


def _strings(value: JsonValue) -> list[str]:
    return [str(item) for item in as_list(value)]


def person_record(
    *,
    changed: Iterable[str],
    tags_before: Collection[TagId],
    tags_after: Collection[TagId],
    corrected: Iterable[str] = (),
) -> dict[str, JsonValue]:
    """What a person changed, for a log entry `provenance` reads: the fields they set, the
    tags they added and removed, and (`corrected`) the fields whose values they really
    altered, for the share of automatic values corrected later."""
    added = sorted(str(tag) for tag in set(tags_after) - set(tags_before))
    removed = sorted(str(tag) for tag in set(tags_before) - set(tags_after))
    return {
        CHANGED: list[JsonValue](sorted(changed)),
        TAGS_ADDED: list[JsonValue](added),
        TAGS_REMOVED: list[JsonValue](removed),
        CORRECTED: list[JsonValue](sorted(corrected)),
    }


def corrected_fields(
    before: Document, after: Document, *, decided: Collection[str] | None = None
) -> frozenset[str]:
    """The values that differ between two states of a document, named as in field checks.
    With `decided` (the fields a person set), a topic only if they set it: one cleared
    because the new contact does not enable it is no correction of theirs."""
    names = {
        name
        for name, attribute in CHANGE_FIELDS.items()
        if getattr(before, attribute) != getattr(after, attribute)
    }
    for field_id in set(before.fields) | set(after.fields):
        if before.fields.get(field_id) != after.fields.get(field_id):
            names.add(field_key(field_id))
    if decided is not None and TOPIC not in decided:
        names.discard(TOPIC)
    return frozenset(names)


def space_choice(
    document: Document,
    *,
    node: Node,
    actor: UserId,
    trigger: str,
    version: str,
    now: datetime,
    via: ViaToken | None = None,
) -> NodeRun:
    """The log entry of a person choosing the document's space outside the inbox (through the
    API token `via`)."""
    return NodeRun.beside(
        document.id,
        document.processing.run,
        node=node,
        model_version=PERSON_SPACE,
        input={
            TRIGGER: trigger,
            ACTOR: str(actor),
            **via_entry(via),
            CHOSEN_SPACE: str(document.space_id),
        },
        output=person_record(
            changed=[SPACE], tags_before=document.tag_ids, tags_after=document.tag_ids
        ),
        version=version,
        now=now,
    )


def _current_values(document: Document) -> dict[str, JsonValue]:
    values: dict[str, JsonValue] = {
        CONTACT: None if document.contact_id is None else str(document.contact_id),
        DOCUMENT_TYPE: None
        if document.document_type_id is None
        else str(document.document_type_id),
        TOPIC: None if document.topic_id is None else str(document.topic_id),
        DOCUMENT_DATE: None
        if document.document_date is None
        else document.document_date.isoformat(),
        # The judge's space (`judge_space`) is the model's while the document lies there.
        SPACE: str(document.space_id),
    }
    for id, value in document.fields.items():
        values[field_key(id)] = field_to_json(value)
    return values


def facts(
    document: Document,
    prepared: Prepared,
    patterns: Mapping[PatternKey, bool],
    origin: Provenance,
    taxonomy: Taxonomy | None = None,
    kept_facts: Sequence[DocumentFact] = (),
    referred_types: Sequence[DocumentTypeId | None] = (),
    mail: MailOf | None = None,
    folder: FolderOf | None = None,
) -> Facts:
    return Facts.of(
        document,
        kept_facts=kept_facts,
        referred_types=referred_types,
        mail=mail,
        folder=folder,
        text=prepared.text,
        patterns={**prepared.patterns, **patterns},
        unverified=origin.unverified,
        unverified_tags=origin.model_tags,
        taxonomy=taxonomy,
    )


@dataclass(frozen=True)
class Loaded:
    """The master data a rule run looks at, loaded once (`taxonomy`): the taxonomy, and the
    names of the contacts and types that exist, by id. The tags' names are in the tree."""

    taxonomy: Taxonomy
    contacts: Mapping[UUID, str]
    types: Mapping[UUID, str]


async def taxonomy(uow: UnitOfWork, documents: Iterable[Document], rules: Iterable[Rule]) -> Loaded:
    """The tag trees, and the groups and names of the contacts and types of `documents` and of
    those the rules refer to, and the topics those contacts enable."""
    contacts: set[UUID] = set()
    types: set[UUID] = set()
    for document in documents:
        if document.contact_id is not None:
            contacts.add(document.contact_id)
        if document.document_type_id is not None:
            types.add(document.document_type_id)
    for rule in rules:
        references = rule.definition.references()
        contacts |= references.contacts
        types |= references.document_types
    groups: dict[UUID, frozenset[TagId]] = {}
    topics: dict[UUID, frozenset[TagId]] = {}
    contact_names: dict[UUID, str] = {}
    type_names: dict[UUID, str] = {}
    for id in contacts:
        if (contact := await uow.contacts.find(ContactId(id))) is not None:
            groups[id] = contact.group_ids
            topics[id] = contact.topic_ids
            contact_names[id] = contact.name
    for id in types:
        if (kind := await uow.document_types.find(DocumentTypeId(id))) is not None:
            groups[id] = kind.group_ids
            type_names[id] = kind.name
    return Loaded(Taxonomy(await tag_tree(uow), groups, topics), contact_names, type_names)


# --- the situation ----------------------------------------------------------------------------


async def situation(
    uow: UnitOfWork,
    *,
    mode: Mode,
    document: Document,
    rules: Iterable[Rule],
    definitions: Mapping[FieldId, FieldDefinition],
    origin: Provenance,
    templates: TemplateRenderer,
    locked: Collection[str] = (),
    person_added_tags: frozenset[TagId] = frozenset(),
    person_removed_tags: frozenset[TagId] = frozenset(),
    accept_conflicts: bool = False,
    loaded: Loaded,
    applier: UserId | None = None,
    kept_facts: Sequence[DocumentFact] = (),
    codes: Sequence[Code] = (),
    referred_types: Mapping[UserId | None, tuple[DocumentTypeId | None, ...]] | None = None,
    mail: MailOf | None = None,
    folder: FolderOf | None = None,
    zone: ZoneInfo,
) -> Situation:
    """Everything `plan` needs to know besides the matching rules. `loaded`: the master data
    of the run (`taxonomy`, for the document and at least `rules`); beyond it, only the
    spaces and the users are read. `zone` (`TZ`): in which days are counted."""
    rules = list(rules)
    references = [rule.definition.references() for rule in rules]
    existing: set[object] = set(definitions)
    names: dict[object, str] = {}
    contacts = {id for refs in references for id in refs.contacts}
    types = {id for refs in references for id in refs.document_types}
    if document.contact_id is not None:
        contacts.add(document.contact_id)
    if document.document_type_id is not None:
        types.add(document.document_type_id)
    for contact_id in contacts:
        if (name := loaded.contacts.get(contact_id)) is not None:
            existing.add(contact_id)
            names[contact_id] = name
    for type_id in types:
        if (name := loaded.types.get(type_id)) is not None:
            existing.add(type_id)
            names[type_id] = name
    tree = loaded.taxonomy.tree
    shown = {*document.tag_ids, *([] if document.topic_id is None else [document.topic_id])}
    for tag_id in {id for refs in references for id in refs.tags} | shown:
        if tag_id in tree:
            existing.add(tag_id)
            names[tag_id] = tree.tags[tag_id].name
    users = {user.id: user for user in await uow.users.list_all()}
    people = {id: user.label for id, user in users.items()}
    admins = frozenset(id for id, user in users.items() if user.is_active_admin)
    current = await uow.spaces.get(document.space_id)
    names[current.id] = space_label(current, people)
    spaces: dict[SpaceId, SpaceTarget] = {}
    for rule in rules:
        for action in rule.definition.actions:
            if isinstance(action, SetSpace) and action.space_id not in spaces:
                space = await uow.spaces.find(action.space_id)
                if space is not None:
                    editors = {id for id in space.editors if id in users and users[id].active}
                    receiver = None if space.personal_of is None else users.get(space.personal_of)
                    spaces[space.id] = SpaceTarget(
                        name=space_label(space, people),
                        filers=admins | editors,
                        personal=receiver is not None and receiver.active,
                        widens=current.widens(space),
                    )
                    names[space.id] = spaces[space.id].name
    uploader = None if document.uploaded_by is None else users.get(document.uploaded_by)
    return Situation(
        mode=mode,
        document=document,
        definitions=definitions,
        render=templates.render,
        writing=templates.writing,
        in_personal_space=current.is_personal,
        uploader_name=None if uploader is None else uploader.label,
        spaces=spaces,
        existing=frozenset(existing),
        names=names,
        model_values=origin.model_values,
        chained=origin.chained,
        machine_title=origin.machine_title,
        locked=frozenset(locked),
        person_added_tags=person_added_tags,
        person_removed_tags=person_removed_tags,
        reviewed=origin.reviewed,
        accept_conflicts=accept_conflicts,
        taxonomy=loaded.taxonomy,
        applier=applier,
        kept_facts=tuple(kept_facts),
        codes=tuple(codes),
        referred_types=dict(referred_types or {}),
        mail=mail,
        folder=folder,
        zone=zone,
    )


def checked_rules(rules: Iterable[Rule]) -> list[JsonValue]:
    """The rules a run looked at, for the log's input."""
    return [{"id": str(rule.id), "version": rule.current.number} for rule in rules]


# --- chains -----------------------------------------------------------------------------------


@dataclass
class Chain:
    """What a chain of rule runs (each space a document enters runs its rules) carries from one
    space to the next: values its rules set only through unconfirmed model values stay
    unconfirmed for the next space's rules, as the model's own would; a later rule that sets
    another value there disagrees (a conflict)."""

    values: dict[str, JsonValue] = field(default_factory=dict)
    tags: set[TagId] = field(default_factory=set)

    def origin(self, origin: Provenance) -> Provenance:
        """`origin` with what the chain carries so far."""
        if not self.values and not self.tags:
            return origin
        values = {name: value for name, value in self.values.items() if name not in origin.person}
        return replace(
            origin,
            model_values={**origin.model_values, **values},
            model_tags=origin.model_tags | frozenset(self.tags),
            chained=origin.chained | frozenset(values),
        )

    def record(self, plan: RulePlan, document: Document) -> None:
        """After `plan` was applied to `document`: carry what it set on unconfirmed values."""
        current = _current_values(document)
        for name in plan.distrusted:
            if name in current and current[name] is not None:
                self.values[name] = current[name]
        self.tags |= plan.distrusted_tags & set(document.tag_ids)


# --- one run ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Send:
    """A request a matching rule sends through a webhook (`rules.SendWebhook`): queued when the
    document is filed (on arrival) or once the run is stored (a change, a move, applying a rule
    to existing documents). `author`: who saved the rule's version, whose webhook it must be."""

    rule_id: RuleId
    version: int
    name: str
    author: UserId | None
    webhook_id: WebhookId

    def to_json(self) -> JsonObject:
        return {
            "rule_id": str(self.rule_id),
            "version": self.version,
            "name": self.name,
            "webhook_id": str(self.webhook_id),
            **({} if self.author is None else {"author": str(self.author)}),
        }

    @classmethod
    def from_json(cls, data: JsonValue) -> Send | None:
        """The send of a log entry's output; None if it is not one."""
        item = as_object(data) or {}
        rule, webhook = as_uuid(item.get("rule_id")), as_uuid(item.get("webhook_id"))
        version, name, author = item.get("version"), item.get("name"), as_uuid(item.get("author"))
        if rule is None or webhook is None or not isinstance(version, int):
            return None
        return cls(
            rule_id=RuleId(rule),
            version=version,
            name=name if isinstance(name, str) else "",
            author=None if author is None else UserId(author),
            webhook_id=WebhookId(webhook),
        )

    @property
    def rule(self) -> JsonObject:
        """The rule as the request names it."""
        return rule_named(self.rule_id, self.name)


CHECKED = "rules"
"""Key of the rules looked at (`checked_rules`), in the input of a log entry of the rules; what they
did stands in its output (`rule_planner.REPORTS`)."""
RUN_SPACE = "space_id"
"""Key of the space whose rules ran on arrival, in the input of an entry beside processing."""
CHAIN = "chain"
"""Key of the spaces the runs before went through, in the input of the entry of the node
`apply_rules`."""
SPACES = "spaces"
"""Key of the spaces this run went through, where the rules filed the document on, in its output."""
PROBLEMS = "problems"
"""Key of the patterns and templates of rules that failed, in its output."""
SENDS = "sends"
"""Key of the requests a rule run sends, in its log entry's output."""
STEPS_LOG = "steps"
"""Key of the steps of the rules that ask or check between their actions, in a log entry's
output: per rule (`rule_id`, `steps`), each step (`step`, its index; `type`; a condition's
`holds`; a question's `name`, `task_id`, `status`, `answer` or `reason`)."""
STEPS_REPORTED = "steps_reported"
"""Key of the answers that did not come after a person decided, only reported."""
NOTICES = "notices"
"""Key of the notifications of a rule run, in its log entry's output (`Notice`); once they went,
each with whom it went to (`NOTICE_TO`) and whom it could not (`NOTICE_SKIPPED`: may not read
the document, gone or switched off), by id."""
NOTICE_TO = "to"
"""Key of the persons a notification went to, in `NOTICES`."""
NOTICE_SKIPPED = "skipped"
"""Key of the persons a notification could not go to, in `NOTICES`."""
HIDES = "hides"
"""Key of the rule that hides the document (`RuleAct`), in a rule run's log entry's output; on
arrival in that of the node `apply_rules`, and once it went, in that of `file`."""
TRASHES = "trashes"
"""Key of the rule that lays the document in the trash (`RuleAct`), as `HIDES`."""
SENDS_REFUSED = "sends_refused"
"""Key of the requests it could not send, with why, in its log entry's output."""
CHANGES_UNFIT = "changes_unfit"
"""Key of why the change of the rules of a space did not apply (it does not fit), in the log
entry's output of the node `apply_rules`."""
BACK_AND_FORTH = "back_and_forth"
"""Key of why the chain of moves stopped (`back_and_forth`), in the log entry's output of the
node `apply_rules`: only reported, after a person decided."""


async def deliverable(
    uow: UnitOfWork, sends: Iterable[Send], document: Document
) -> tuple[list[Send], list[Reason]]:
    """Of `sends`, those that may go (`refusal`); and why the others may not."""
    ok: list[Send] = []
    refused: list[Reason] = []
    for send in sends:
        reason = await refusal(uow, send.webhook_id, send.author, send.name, document)
        if reason is None:
            ok.append(send)
        else:
            refused.append(reason)
    return ok, refused


async def refusal(
    uow: UnitOfWork, webhook_id: WebhookId, author: UserId | None, rule: str, document: Document
) -> Reason | None:
    """Why the rule `rule` may not send or ask through the webhook now: it is gone, no longer
    its rule's `author`'s, or its owner may not read `document` where it lies now; None if it
    may. One check for sending and asking alike."""
    webhook = await uow.webhooks.find(webhook_id)
    owner = None if webhook is None else await uow.users.find(webhook.owner_id)
    if owner is None or not owner.active or owner.id != author:
        return because(ReasonCode.RULE_WEBHOOK_GONE, rule=rule)
    if not await may_reach(uow, owner, document):
        return because(ReasonCode.RULE_WEBHOOK_UNREADABLE, rule=rule)
    return None


async def queue_sends(
    uow: UnitOfWork, sends: Iterable[Send], document: Document, now: datetime
) -> None:
    """Queue the requests in the unit of work that stores the document: they go only if it is
    committed."""
    for send in sends:
        await queue_rule_send(
            uow, webhook_id=send.webhook_id, document_id=document.id, rule=send.rule, now=now
        )


async def send_now(
    uow: UnitOfWork,
    sends: Iterable[Send],
    document: Document,
    now: datetime,
    notices: Iterable[Notice] = (),
) -> tuple[JsonObject, list[Send], list[Reason]]:
    """Outside processing (a change, a move, a date, applying a rule to existing documents):
    queue the requests that may go, and report those that may not (nothing turns yellow there);
    send the notifications (`notify`). The part of the log entry's output that says so, the
    requests that go and why the others do not."""
    ok, refused = await deliverable(uow, sends, document)
    await queue_sends(uow, ok, document, now)
    output: JsonObject = {}
    if ok:
        output[SENDS] = [send.to_json() for send in ok]
    if refused:
        output[SENDS_REFUSED] = reasons_to_json(refused)
    return output | await notify(uow, notices, document, now), ok, refused


async def act(
    uow: UnitOfWork,
    document: Document,
    now: datetime,
    *,
    hides: RuleAct | None = None,
    trashes: RuleAct | None = None,
) -> JsonObject:
    """Hide the document, or lay it in the trash (`TrashReason.RULE`, stored there), as a rule
    says (`rules.Hide`, `rules.MoveToTrash`): outside processing once the run is stored, on
    arrival when the document is filed. The part of the log entry's output that says so."""
    output: JsonObject = {}
    if hides is not None and document.hidden is None and document.trash is None:
        document.hide(Hidden(at=now, rule_id=hides.rule_id, rule_version=hides.version))
        output[HIDES] = hides.to_json()
    if trashes is not None and document.trash is None:
        await put_in_trash(
            uow, document, now, by=None, reason=TrashReason.RULE, detail=trashes.to_json()
        )
        output[TRASHES] = trashes.to_json()
    return output


async def notify(
    uow: UnitOfWork, notices: Iterable[Notice], document: Document, now: datetime
) -> JsonObject:
    """Send the rules' notifications about `document` where it lies now: each to the editors
    of its space or to the persons it names, whoever of them is active and may read the document
    there; the others are skipped. Who has no device or switched notifications of rules off gets
    none. Each person's notifications of a rule go together after the quiet
    (`PushService`). The part of the log entry's output that says so (`NOTICES`)."""
    told: list[JsonValue] = []
    for notice in notices:
        if notice.recipients is Recipients.EDITORS:
            space = await uow.spaces.find(document.space_id)
            persons = [] if space is None else sorted(space.editors)
        else:
            persons = list(notice.user_ids)
        to: list[UserId] = []
        skipped: list[UserId] = []
        for id in persons:
            user = await uow.users.find(id)
            if user is None or not user.active or not await may_reach(uow, user, document):
                skipped.append(id)
                continue
            preferences = await uow.push_preferences.find(id) or PushPreferences(id=id)
            if not preferences.wants(PushKind.RULE) or not await uow.push_devices.list_for(id):
                continue
            preferences.note_notice(
                PendingNotice(notice.rule_id, notice.name, document.id, notice.title, notice.text)
            )
            await uow.push_preferences.save(preferences)
            to.append(id)
        rule = str(notice.rule_id)
        await queue_push(uow, now, to, PushKind.RULE, {RULE_PARAM: rule}, about=rule)
        told.append(
            {
                **notice.to_json(),
                NOTICE_TO: [str(user) for user in to],
                NOTICE_SKIPPED: [str(user) for user in skipped],
            }
        )
    return {NOTICES: told} if told else {}


@dataclass(frozen=True)
class RuleRun:
    """The plan of one rule run (`steps.run_rules`), with the patterns that could not run and
    the requests the matching rules send (`sends`). Of rules with steps (`steps.Walk`): the
    requests to send for steps that ask (`asks`) and whether one waits for a task that was
    sent (`waiting`), why the document waits for a person (`reviews`) or the node fails
    (`failures`) without an answer, what is only reported (`notes`), and each rule's steps
    for the log (`steps`)."""

    plan: RulePlan
    problems: tuple[str, ...]
    sends: tuple[Send, ...] = ()
    asks: tuple[Ask, ...] = ()
    waiting: bool = False
    reviews: tuple[Reason, ...] = ()
    failures: tuple[Reason, ...] = ()
    notes: tuple[Reason, ...] = ()
    steps: tuple[JsonObject, ...] = ()

    @property
    def pending(self) -> bool:
        """A rule waits for an answer: the run's plan is not final."""
        return bool(self.asks) or self.waiting

    def output(self) -> JsonObject:
        data = self.plan.to_json()
        if self.problems:
            data[PROBLEMS] = list[JsonValue](self.problems)
        if self.steps:
            data[STEPS_LOG] = list[JsonValue](self.steps)
        if self.notes:
            data[STEPS_REPORTED] = reasons_to_json(self.notes)
        return data


async def apply_plan(
    uow: UnitOfWork,
    document: Document,
    rule_plan: RulePlan,
    definitions: Mapping[FieldId, FieldDefinition],
    now: datetime,
    *,
    arrive: bool = True,
) -> Reason | None:
    """Apply the planned change, resubmission and space, and ask the reviews the rules ask
    outside processing (`RulePlan.asked`); the reason if the change no longer fits (nothing is
    applied then). `arrive` false: on a copy that is not stored (the inbox learns nothing of a
    move). Hiding and the trash come after (`act`)."""
    try:
        document.apply_changes(rule_plan.changes, definitions, now)
    except ValidationError as error:
        return because(ReasonCode.RULES_CHANGE_UNFIT, detail=str(error))
    if rule_plan.resubmission is not None:
        document.resubmit(rule_plan.resubmission.at(now), now)
    document.ask_review([asked.at(now) for asked in rule_plan.asked], now)
    if rule_plan.space is not None and rule_plan.space != document.space_id:
        source = await uow.spaces.get(document.space_id)
        target = await uow.spaces.get(rule_plan.space)
        document.move_to(
            rule_plan.space,
            now,
            handed_over=target.personal_of not in (None, document.uploaded_by),
        )
        if arrive:
            await arrived(uow, document, source, now)
    return None


# --- after the plan ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ArrivalStep:
    """What the rules of one space did to a document that entered it (`after_arrival`): each
    rule that holds (`reports`), the space they filed it into (`moved_to`), a space they would
    file it into again (`looped_to`: the chain stops there), and why their change did not
    apply (`problem`)."""

    space_id: SpaceId
    reports: tuple[RuleReport, ...]
    moved_to: SpaceId | None
    looped_to: SpaceId | None
    problem: Reason | None


class Arrival(Protocol):
    """Runs the rules of the spaces a document enters (`ChangeRules.after_arrival`)."""

    async def after_arrival(
        self,
        uow: UnitOfWork,
        *,
        document: Document,
        source: Space,
        prepared: Prepared,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
        by_person: bool,
        applier: User | None = None,
        via: ViaToken | None = None,
        chain: Chain | None = None,
    ) -> list[ArrivalStep]: ...


@dataclass(frozen=True)
class Settled:
    """What followed a rule run (`settle`): why its change did not apply (`problem`), the
    requests that went and why others did not (`refused`), and what the rules of the spaces it
    filed the document into did (`steps`)."""

    problem: Reason | None = None
    sends: tuple[Send, ...] = ()
    refused: tuple[Reason, ...] = ()
    steps: tuple[ArrivalStep, ...] = ()


async def settle(
    uow: UnitOfWork,
    document: Document,
    run: RuleRun,
    *,
    definitions: Mapping[FieldId, FieldDefinition],
    now: datetime,
    version: str,
    input: JsonObject | None,
    model_version: str = RULES_CHANGE,
    log_unfit: bool = True,
    loop: Reason | None = None,
    chain: Chain | None = None,
    arrival: Arrival | None = None,
    prepared: Prepared | None = None,
    applier: User | None = None,
    via: ViaToken | None = None,
) -> Settled:
    """What follows a rule run outside processing, the same wherever one runs: apply its plan;
    if it fits, send, notify, hide and lay in the trash; write the log entry with `input`
    (None: none; without `log_unfit` none either for a change that does not fit); and, where
    the plan filed the document into another space, run that space's rules through `arrival`
    with what the chain carries (`prepared`, `applier` and `via` are theirs).

    `loop`: the plan would file the document into a space it was in (`looped`); its space is
    left out then, and it sends and does nothing. `chain`: the chain the run belongs to, which
    goes on in the caller (without `arrival`); without it one begins here."""
    source = document.space_id
    plan = run.plan if loop is None else replace(run.plan, space=None)
    output = run.output()
    sends: list[Send] = []
    refused: list[Reason] = []
    unfit = await apply_plan(uow, document, plan, definitions, now)
    problem = unfit if loop is None else loop
    if problem is None:
        sent, sends, refused = await send_now(uow, run.sends, document, now, plan.notices)
        output |= sent
        output |= await act(uow, document, now, hides=plan.hides, trashes=plan.trashes)
    else:
        output |= problem_output(problem)
    if input is not None and (problem is None or log_unfit):
        await uow.processing_log.append(
            NodeRun.beside(
                document.id,
                document.processing.run,
                node=Node.APPLY_RULES,
                model_version=model_version,
                input=input,
                output=output,
                version=version,
                now=now,
            )
        )
    chain = Chain() if chain is None else chain
    chain.record(plan, document)
    steps: list[ArrivalStep] = []
    if arrival is not None and document.space_id != source:
        steps = await arrival.after_arrival(
            uow,
            document=document,
            source=await uow.spaces.get(source),
            prepared=prepared or Prepared(),
            definitions=definitions,
            now=now,
            by_person=False,
            applier=applier,
            via=via,
            chain=chain,
        )
    return Settled(problem, tuple(sends), tuple(refused), tuple(steps))
