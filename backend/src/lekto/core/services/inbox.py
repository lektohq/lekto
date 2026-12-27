"""The inbox: what stands in whose inbox, by tab (`domain.inbox`), and seen per user
(`InboxService`); what is open in a yellow or red document, and how an editor's decision on the
open fields turns into a metadata change.

What the signals proposed and how each field was checked lies in the processing log (output
of the judge and the fields node). These functions read it from there; the rules use
`field_checks` for the values of the latest run.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-inbox.md`.
"""

import contextlib
import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any, cast
from uuid import UUID

from lekto.core.domain.classification import (
    CHANGE_FIELDS,
    CONTACT,
    DOCUMENT_TYPE,
    REVIEW,
    SPACE,
    TITLE,
    CheckField,
    FieldCheck,
    checks_of,
    field_id_of,
    field_key,
    nothing_recognised,
    open_checks,
)
from lekto.core.domain.documents import Document, DocumentChanges, Unset
from lekto.core.domain.errors import OpenFieldsError, ValidationError
from lekto.core.domain.fields import FieldDefinition, field_from_json
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    UserId,
)
from lekto.core.domain.inbox import (
    DONE_PERIOD,
    OPEN_TABS,
    InboxGroup,
    InboxState,
    InboxTab,
    InboxWanted,
    inbox_state,
    is_unseen,
    left_at,
    open_tab,
    worst_lane,
)
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.master_data import Assignment
from lekto.core.domain.permissions import can_edit_document
from lekto.core.domain.pipeline import (
    ACCEPTED,
    CONFIRMED_BY,
    ENTERED,
    KEPT,
    NODES,
    PERSON,
    TRUNCATED,
    Lane,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
    ProcessingHistory,
    via_entry,
)
from lekto.core.domain.reasons import Action, Reason, text_of
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rule_planner import REVIEWS
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import (
    ORDER_LIMIT,
    PAGE_LIMIT,
    PAGE_SIZE,
    DocumentFilter,
    InboxCriterion,
    InboxPosition,
)
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    edited_spaces,
    ended_at,
    listed_access,
    load_actor,
    load_lister,
    readable_document,
    readable_log,
)

log = logging.getLogger(__name__)

ALWAYS_SET = frozenset({SPACE, TITLE, REVIEW})
"""Open fields of the rules that always have a value: confirming keeps it. An open space with
a suggestion (the judge's, `judge_space`; a rule's against the model) is taken with the
suggestions, kept otherwise (`decide`)."""

MODEL_NODES = (Node.JUDGE, Node.FIELDS)
"""The nodes whose output holds field checks."""


@dataclass(frozen=True)
class OpenNode:
    """A node whose result is uncertain or failed: why, and the fields an editor has to decide
    (uncertain fields of the judge, the fields node and the rules, and those of a judge that
    recognised nothing, `nothing_recognised`; none for other nodes)."""

    node: Node
    outcome: Outcome
    reasons: tuple[Reason, ...]
    fields: tuple[FieldCheck, ...] = ()

    @property
    def reason(self) -> str | None:
        return text_of(self.reasons)


@dataclass(frozen=True)
class NodeReview:
    """The latest run of a model node: what was sent, what came back and how it was checked."""

    node: Node
    run: int
    outcome: Outcome
    reasons: tuple[Reason, ...]
    model_version: str | None
    truncated: bool | None
    fields: tuple[FieldCheck, ...]

    @property
    def reason(self) -> str | None:
        return text_of(self.reasons)


@dataclass(frozen=True)
class InboxItem:
    """A document in the caller's inbox: where it stands (with how it left, under done), and
    what is open in it; `group`: the group it is listed in, where the inbox was listed by group
    (`domain.inbox.groups`)."""

    document: Document
    access: SpaceRole  # the caller's, as in `DocumentView`
    open: tuple[OpenNode, ...]
    state: InboxState
    group: InboxGroup | None


@dataclass(frozen=True)
class InboxOrder:
    """The open documents of the caller's inbox in its order, each once with the tab it stands
    under: the first `ORDER_LIMIT` (`places`), and how many there are (`total`)."""

    places: tuple[tuple[DocumentId, InboxTab], ...]
    total: int


@dataclass(frozen=True)
class InboxSummary:
    """How many documents stand under each tab of the caller's inbox, and the worst lane among
    the open ones (`domain.inbox.worst_lane`); `groups`: how many entries stand in each group of
    what is open (a yellow document once per question; `InboxRepository.count_groups`), none
    where the groups were not asked for."""

    counts: Mapping[InboxTab, int]
    worst_lane: Lane | None
    groups: Mapping[InboxGroup, int]

    @property
    def open(self) -> int:
        """Everything open: what the badge counts."""
        return sum(self.counts.get(tab, 0) for tab in OPEN_TABS)


@dataclass(frozen=True)
class Review:
    document: Document
    access: SpaceRole  # the caller's, as in `DocumentView`
    open: tuple[OpenNode, ...]
    nodes: tuple[NodeReview, ...]


@dataclass(frozen=True)
class Decision:
    """A person's decision on the open fields: the change to apply, and which fields were
    accepted as suggested, entered by the person, or kept with the value the document has, by
    node."""

    changes: DocumentChanges
    accepted: Mapping[Node, tuple[str, ...]]
    entered: Mapping[Node, tuple[str, ...]]
    kept: Mapping[Node, tuple[str, ...]]
    space: SpaceId | None = None  # the suggested space a person accepted: it moves there


def latest_entries(log: Sequence[NodeRun], *, by_model: bool = False) -> dict[Node, NodeRun]:
    """The latest log entry of each node written by processing, in graph order; with
    `by_model`, leaving out confirmations too (`ProcessingHistory.latest`)."""
    history = ProcessingHistory(log)
    latest = {node: history.latest(node, by_model=by_model) for node in NODES}
    return {node: entry for node, entry in latest.items() if entry is not None}


def model_run(log: Sequence[NodeRun]) -> int:
    """The latest run in which the judge or the fields node decided all of its fields; 0 if none
    did. Reading the fields of another type afterwards (`NodeRun.fills`) is no such run."""
    history = ProcessingHistory(log)
    readings = [history.readings(node) for node in MODEL_NODES]
    return max((found[0].run for found in readings if found), default=0)


def field_checks(log: Sequence[NodeRun]) -> dict[str, FieldCheck]:
    """The field checks of the latest judge and fields node, by field; the fields read since for
    another type (`NodeRun.fills`) as they were read then."""
    history = ProcessingHistory(log)
    return {
        check.field: check
        for node in MODEL_NODES
        for entry in history.readings(node)
        for check in checks_of(entry.result)
    }


def open_nodes(document: Document, log: Sequence[NodeRun]) -> tuple[OpenNode, ...]:
    """The uncertain and failed nodes of the document's current state, in graph order; a
    failed one with fields to decide only where the judge recognised nothing (the others are
    repeated, not decided)."""
    latest = latest_entries(log)
    result = []
    for node in NODES:
        outcome = document.processing.outcome(node)
        if outcome is None or not outcome.open:
            continue
        entry = latest.get(node)
        reasons = entry.result.reasons if entry is not None else ()
        fields: tuple[FieldCheck, ...] = ()
        if entry is not None and (outcome is Outcome.UNCERTAIN or nothing_recognised(entry.result)):
            fields = tuple(open_checks(entry.result))
        result.append(OpenNode(node, outcome, reasons, fields))
    return tuple(result)


def node_reviews(log: Sequence[NodeRun]) -> tuple[NodeReview, ...]:
    history = ProcessingHistory(log)
    reviews = []
    for node in MODEL_NODES:
        readings = history.readings(node)
        if not readings:
            continue
        entry = readings[-1]
        checks = {check.field: check for item in readings for check in checks_of(item.result)}
        truncated = entry.result.input.get(TRUNCATED)
        reviews.append(
            NodeReview(
                node=node,
                run=entry.run,
                outcome=entry.result.outcome,
                reasons=entry.result.reasons,
                model_version=entry.result.model_version,
                truncated=truncated if isinstance(truncated, bool) else None,
                fields=tuple(checks.values()),
            )
        )
    return tuple(reviews)


def decide(
    open: Sequence[OpenNode],
    document: Document,
    changes: DocumentChanges,
    *,
    accept_suggestions: bool,
    definitions: Mapping[FieldId, FieldDefinition],
    given: Collection[str] = (),
    movable: Collection[SpaceId] | None = None,
) -> Decision:
    """Every open field needs a decision: a value (or None) in `changes` (or named in `given`,
    such as the space), a value the document has (a person set it meanwhile; it is kept), or,
    with `accept_suggestions`, a suggestion that can be taken as it is. Suggestions never
    replace a value. OpenFieldsError lists the fields without a decision. Fields whose definition
    no longer exists need none. The rules' space, title and review always have a value:
    confirming keeps them; a suggested space is accepted with the suggestions (`space`) if the
    person may move the document there (`movable`; None: any), or kept where it lies."""
    accepted: dict[Node, list[str]] = {}
    space: SpaceId | None = None
    entered: dict[Node, list[str]] = {}
    kept: dict[Node, list[str]] = {}
    suggested: dict[str, Any] = {}
    fields = dict(changes.fields)
    undecided: list[str] = []
    for item in open:
        for check in item.fields:
            field_id = field_id_of(check.field)
            if field_id is not None and field_id not in definitions:
                continue
            if _left_empty_by_hand(field_id, changes, definitions):
                # A required field set by hand needs its value; none is no decision.
                undecided.append(_label(check.field, field_id, definitions))
            elif check.field in given or _given(changes, check.field, field_id):
                entered.setdefault(item.node, []).append(check.field)
            elif (
                check.field == SPACE
                and check.suggestion is not None
                and accept_suggestions
                and (movable is None or _suggested_space(check) in movable)
            ):
                space = space or _suggested_space(check)
                accepted.setdefault(item.node, []).append(check.field)
            elif _has_value(document, check.field, field_id):
                kept.setdefault(item.node, []).append(check.field)
            elif accept_suggestions and check.suggestion is not None:
                value = _suggested(check, field_id, definitions)
                if field_id is not None:
                    fields[field_id] = value
                else:
                    suggested[check.field] = value
                accepted.setdefault(item.node, []).append(check.field)
            else:
                undecided.append(_label(check.field, field_id, definitions))
    if undecided:
        raise OpenFieldsError(tuple(undecided))
    combined = replace(
        changes,
        fields=fields,
        **{CHANGE_FIELDS[name]: value for name, value in suggested.items()},
    )
    return Decision(
        changes=combined,
        accepted={node: tuple(fields) for node, fields in accepted.items()},
        entered={node: tuple(fields) for node, fields in entered.items()},
        kept={node: tuple(fields) for node, fields in kept.items()},
        space=space,
    )


@dataclass(frozen=True)
class Resumption:
    """How processing goes on after a person confirms: from `node`, once they decided the checks
    of `open` with `changes`. `theirs`: the fields they decided before (named as in checks),
    which the reading leaves as they are, like those of `changes`."""

    node: Node
    open: tuple[OpenNode, ...]
    changes: DocumentChanges
    theirs: frozenset[str] = frozenset()


def resumption(
    open: Sequence[OpenNode],
    document: Document,
    changes: DocumentChanges,
    *,
    resume_at: Node | None,
    kind: DocumentTypeId | None,
    definitions: Mapping[FieldId, FieldDefinition],
    readable: bool,
    by_person: Collection[str],
) -> Resumption:
    """From `resume_at`, as the caller says: the checks of the nodes before it are decided, and
    the rules' when they come next. None: from the rules, but if the person gives the document
    another type (`kind`, `type_after`) than it has, the fields only the old type has fall, with
    their checks, and the fields of the new type are read: from `fields`. Then no custom field
    needs a decision, a value `changes` only carries along for one falls (`_carried`), but not
    for a field a person decided before (`by_person`, by the names of the checks): that one stays
    theirs, given again or not (`theirs`). The rules' other checks are decided as when the rules
    come next. A document whose fields Lekto cannot read (not `readable`) goes on from the
    rules."""
    node = resume_at or Node.APPLY_RULES
    gone: set[FieldId] = set()
    theirs: frozenset[str] = frozenset()
    if resume_at is None:
        old = document.document_type_id
        if kind != old:
            gone = {
                id
                for id, item in definitions.items()
                if item.applies_to(old) and not item.applies_to(kind)
            }
            if readable:
                node = Node.FIELDS
                theirs = frozenset(
                    field_key(id)
                    for id, item in definitions.items()
                    if item.applies_to(kind) and field_key(id) in by_person
                )
            kept = {
                id: value
                for id, value in changes.fields.items()
                if id not in gone
                and not (
                    node is Node.FIELDS
                    and id in definitions
                    and field_key(id) not in by_person
                    and _carried(definitions[id], value, document, _asked(open, field_key(id)))
                )
            }
            changes = replace(changes, fields=kept)
    again = {node, *node.descendants}
    decided = []
    for item in open:
        if item.node not in again or item.node is node is Node.APPLY_RULES:
            rest = tuple(check for check in item.fields if field_id_of(check.field) not in gone)
            decided.append(replace(item, fields=rest))
        elif item.node is Node.APPLY_RULES and resume_at is None:
            rest = tuple(check for check in item.fields if field_id_of(check.field) is None)
            decided.append(replace(item, fields=rest))
    return Resumption(node, tuple(decided), changes, theirs)


def _asked(open: Sequence[OpenNode], field: str) -> list[FieldCheck]:
    """The checks that leave `field` open."""
    return [check for item in open for check in item.fields if check.field == field]


def type_after(
    open: Sequence[OpenNode],
    document: Document,
    changes: DocumentChanges,
    accept_suggestions: bool,
    definitions: Mapping[FieldId, FieldDefinition],
) -> DocumentTypeId | None:
    """The document's type once the person's decision applies (`decide`): the one in `changes`,
    else the one it has, else the suggestion accepted with the others."""
    if not isinstance(changes.document_type_id, Unset):
        return changes.document_type_id
    if document.document_type_id is not None or not accept_suggestions:
        return document.document_type_id
    asked = _asked(open, DOCUMENT_TYPE)
    if not asked or any(check.suggestion is None for check in asked):
        return None
    return cast(DocumentTypeId, _suggested(asked[-1], None, definitions))


def _carried(
    definition: FieldDefinition, value: object, document: Document, asked: Sequence[FieldCheck]
) -> bool:
    """Whether `value`, given for a field together with a new type, is only carried along: the
    field is open (`asked`), not set by hand, and the value is not the person's own: none, the
    one the document has or the suggestion, or any for a template field."""
    if not asked or definition.assignment is Assignment.MANUAL:
        return False
    if definition.is_computed or value in (None, document.fields.get(definition.id)):
        return True
    for check in asked:
        with contextlib.suppress(ValidationError):
            if value == field_from_json(definition, check.suggestion):
                return True
    return False


def suggested_spaces(open: Sequence[OpenNode]) -> list[SpaceId]:
    """The spaces the open `space` checks suggest."""
    return [
        _suggested_space(check)
        for item in open
        for check in item.fields
        if check.field == SPACE and check.suggestion is not None
    ]


def _suggested_space(check: FieldCheck) -> SpaceId:
    try:
        return SpaceId(UUID(str(check.suggestion)))
    except ValueError:
        raise ValidationError(
            f"the suggestion for {check.field} cannot be taken: {check.suggestion!r}"
        ) from None


LEARNED_ALIAS = "learned_alias"
"""Key of the alias a confirmation taught a contact, in the output of its `apply_rules` entry."""
_LONGEST_ALIAS = 100  # characters; longer proposals are not learned


def alias_to_learn(
    open: Sequence[OpenNode], decision: Decision, document: Document
) -> tuple[ContactId, str] | None:
    """The contact a person chose for an open contact field, and the name the model read for
    it: the person entered the contact or accepted the suggestion. None if the field was not
    open, the model read no name, or the document has no contact."""
    for item in open:
        if item.node is not Node.JUDGE:
            continue
        decided = (*decision.entered.get(item.node, ()), *decision.accepted.get(item.node, ()))
        for check in item.fields:
            if check.field != CONTACT or CONTACT not in decided:
                continue
            proposed = check.proposed
            if (
                isinstance(proposed, str)
                and proposed.strip()
                and len(proposed) <= _LONGEST_ALIAS
                and document.contact_id is not None
            ):
                return document.contact_id, proposed.strip()
    return None


def confirmation(
    node: Node,
    before: Outcome | None,
    decision: Decision,
    confirmed_by: UUID,
    via: ViaToken | None = None,
) -> NodeResult:
    """The log entry's result for a node a person confirmed (through `via`)."""
    output: JsonObject = {
        CONFIRMED_BY: str(confirmed_by),
        **via_entry(via),
        "outcome_before": None if before is None else before.value,
        ACCEPTED: list(decision.accepted.get(node, ())),
        ENTERED: list(decision.entered.get(node, ())),
        KEPT: list(decision.kept.get(node, ())),
    }
    return NodeResult(outcome=Outcome.OK, model_version=PERSON, output=output)


def review_confirmation(
    document: Document, confirmed_by: UUID, via: ViaToken | None = None
) -> NodeResult:
    """The log entry's result for a review of rules a person confirmed (through `via`) on a
    green document (`Document.confirm_review`), before it ends: the review kept, as confirming
    keeps it out of yellow."""
    output: JsonObject = {
        CONFIRMED_BY: str(confirmed_by),
        **via_entry(via),
        "outcome_before": Outcome.OK.value,
        ACCEPTED: [],
        ENTERED: [],
        KEPT: [REVIEW],
        REVIEWS: [review.reason.text for review in document.reviews],
    }
    return NodeResult(outcome=Outcome.OK, model_version=PERSON, output=output)


def _given(changes: DocumentChanges, field: str, field_id: FieldId | None) -> bool:
    if field_id is not None:
        return field_id in changes.fields
    name = CHANGE_FIELDS.get(field)
    return name is not None and not isinstance(getattr(changes, name), Unset)


def _left_empty_by_hand(
    field_id: FieldId | None,
    changes: DocumentChanges,
    definitions: Mapping[FieldId, FieldDefinition],
) -> bool:
    """Whether the field `field_id` is one set by hand that `changes` leaves empty."""
    if field_id is None or field_id not in changes.fields or changes.fields[field_id] is not None:
        return False
    return not definitions[field_id].is_read


def _has_value(document: Document, field: str, field_id: FieldId | None) -> bool:
    if field in ALWAYS_SET:
        return True
    if field_id is not None:
        return field_id in document.fields
    name = CHANGE_FIELDS.get(field)
    return name is not None and getattr(document, name) not in (None, set())


def _suggested(
    check: FieldCheck,
    field_id: FieldId | None,
    definitions: Mapping[FieldId, FieldDefinition],
) -> object:
    value: JsonValue = check.suggestion
    try:
        if field_id is not None:
            return field_from_json(definitions[field_id], value)
        match check.field:
            case CheckField.CONTACT:
                return ContactId(UUID(str(value)))
            case CheckField.DOCUMENT_TYPE:
                return DocumentTypeId(UUID(str(value)))
            case CheckField.TOPIC:
                return TagId(UUID(str(value)))
            case CheckField.TAGS if isinstance(value, list):
                return frozenset(TagId(UUID(str(item))) for item in value)
            case CheckField.DOCUMENT_DATE:
                return date.fromisoformat(str(value))
    except ValueError:
        pass
    raise ValidationError(f"the suggestion for {check.field} cannot be taken: {value!r}")


def _label(
    field: str,
    field_id: FieldId | None,
    definitions: Mapping[FieldId, FieldDefinition],
) -> str:
    if field_id is None:
        return field
    return f"{field} ({definitions[field_id].name})"


class InboxService:
    """The inbox (`domain.inbox`): what stands in the caller's, by tab, newest first; its
    summary; seen per user. An admin with `all_users` has every user's inbox, with their own
    seen. Seen changes nothing but the inbox: not `confirmed_at`, the training, rules or the
    lane."""

    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def items(
        self,
        actor: Actor,
        *,
        tab: InboxTab | None = None,
        after: DocumentId | None = None,
        after_group: InboxGroup | None = None,
        limit: int = PAGE_SIZE,
        all_users: bool = False,
        grouped: bool = False,
    ) -> list[InboxItem]:
        """The documents under `tab` of the caller's inbox (None: under any open tab), newest
        first (by arrival; under done by when they left), after the page ending at the document
        `after`; with `all_users` (admins only), of every user. Each with what is open in it,
        and under done how, when and by whom it left. `grouped` (but under done): each once in
        each of its groups, by group, then newest first (`InboxRepository.query`); the page
        before ended at `after` in `after_group`. ValidationError for a page of done after a
        document that is no longer done (seen marks taken back), and for a grouped page after a
        document without its group."""
        limit = max(1, min(limit, PAGE_LIMIT))
        grouped = grouped and tab is not InboxTab.DONE
        if grouped and after is not None and after_group is None:
            raise ValidationError("cursor: it names no group; start from the first page")
        async with self._uow() as uow:
            user = await load_lister(uow, actor, all_users, Action.SEE_ALL_INBOXES)
            since = self._clock.now() - DONE_PERIOD
            position = await _position(uow, user, tab, after, everyone=all_users)
            entries = await uow.inbox.query(
                actor.id,
                editor=None if all_users else actor.id,
                tab=tab,
                since=since,
                after=None if position is None else replace(position, group=after_group),
                limit=limit,
                grouped=grouped,
            )
            spaces: dict[SpaceId, Space] = {}
            opened: dict[DocumentId, tuple[OpenNode, ...]] = {}
            items = []
            for entry in entries:
                document = entry.document
                state = inbox_state(
                    document,
                    viewer=actor.id,
                    seen_at=entry.seen_at,
                    confirmation=entry.confirmation,
                    since=since,
                    silent=entry.silent,
                    seen_via=entry.seen_via,
                )
                if state is None:
                    log.error(
                        "the repository listed a document that is not in the inbox",
                        extra={"document_id": str(document.id), "user_id": str(actor.id)},
                    )
                    continue
                access = await listed_access(uow, user, document, spaces)
                if access is None:
                    continue
                if document.id not in opened:  # a document listed in several groups
                    opened[document.id] = await _open(uow, user, document)
                items.append(InboxItem(document, access, opened[document.id], state, entry.group))
        return items

    async def order(self, actor: Actor, *, all_users: bool = False) -> InboxOrder:
        """The order of what is open in the caller's inbox (with `all_users`, admins only: in
        every user's), as `items` lists it by group, each document where it stands first: to
        step through it. No document is read."""
        async with self._uow() as uow:
            await load_lister(uow, actor, all_users, Action.SEE_ALL_INBOXES)
            editor = None if all_users else actor.id
            found = await uow.inbox.order(actor.id, editor=editor, limit=ORDER_LIMIT)
            total = len(found)
            if total == ORDER_LIMIT:
                counts = await uow.inbox.count(
                    actor.id, editor=editor, since=self._clock.now() - DONE_PERIOD
                )
                total = sum(counts[tab] for tab in OPEN_TABS)
        return InboxOrder(tuple((id, group.tab) for id, group in found), total)

    async def summary(
        self, actor: Actor, *, all_users: bool = False, grouped: bool = False
    ) -> InboxSummary:
        """How many documents stand under each tab of the caller's inbox (with `all_users`,
        admins only: every user's), and the worst lane among the open ones; with `grouped`, how
        many entries stand in each group of what is open, as `items` lists them by group."""
        async with self._uow() as uow:
            await load_lister(
                uow, actor, all_users, Action.SEE_ALL_INBOXES, TokenRight.ADMIN_COUNT_ALL
            )
            editor = None if all_users else actor.id
            counts = await uow.inbox.count(
                actor.id, editor=editor, since=self._clock.now() - DONE_PERIOD
            )
            groups = await uow.inbox.count_groups(actor.id, editor=editor) if grouped else {}
        return InboxSummary(counts, worst_lane(counts), groups)

    async def mark_seen(self, actor: Actor, id: DocumentId, *, via: ViaToken | None = None) -> None:
        """The caller saw the document (through the API token `via`): the web UI reports it
        when the document view opens (reading a document through the API or MCP does not).
        NotFoundError if they cannot read it. Only a document that is new and unseen by the
        caller counts: one they saw since it became new keeps when they saw it (it left their
        inbox then), and nothing changes for one that is new for no one, or that cannot stand
        in the caller's inbox (a document in reach through reading its space only)."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, space = await readable_document(uow, user, id, with_trash=True)
            if document.trash is not None:
                return  # read there, out of every inbox
            if document.new_at is None or not can_edit_document(user, document, space):
                return
            seen = await uow.inbox.seen(actor.id, [id])
            if not is_unseen(document, seen.get(id)):
                return
            await uow.inbox.mark_seen(actor.id, id, self._clock.now(), via=via)
            await uow.commit()

    async def mark_unseen(self, actor: Actor, id: DocumentId) -> None:
        """Mark the document as new again: the caller's seen is forgotten, and it stands new in
        their inbox while it is new. NotFoundError if they cannot read it."""
        async with self._uow() as uow:
            await readable_document(uow, await load_actor(uow, actor), id)
            await uow.inbox.unmark_seen(actor.id, id)
            await uow.commit()

    async def mark_all_seen(
        self, actor: Actor, *, all_users: bool = False, via: ViaToken | None = None
    ) -> int:
        """Mark everything new in the caller's inbox (with `all_users`, admins only: in every
        user's) as seen by them (through `via`); returns how many documents."""
        async with self._uow() as uow:
            await load_lister(uow, actor, all_users, Action.SEE_ALL_INBOXES)
            count = await uow.inbox.mark_all_seen(
                actor.id, editor=None if all_users else actor.id, at=self._clock.now(), via=via
            )
            await uow.commit()
        return count


async def in_inbox(
    uow: UnitOfWork, viewer: UserId, documents: Sequence[Document], *, all_users: bool
) -> set[DocumentId]:
    """Those of `documents` that stand open in `viewer`'s inbox (with `all_users`, an admin's:
    of every user), for marking them in lists and search: one query for the viewer's seen marks
    of the new ones."""
    edited = set() if all_users else await edited_spaces(uow, viewer)
    theirs = [document for document in documents if all_users or document.space_id in edited]
    new = [item.id for item in theirs if item.lane is Lane.GREEN and item.new_at is not None]
    seen = await uow.inbox.seen(viewer, new) if new else {}
    return {item.id for item in theirs if open_tab(item, seen.get(item.id)) is not None}


def inbox_filter(
    filter: DocumentFilter, viewer: UserId, in_inbox: InboxWanted, *, all_users: bool
) -> DocumentFilter:
    """`filter` with the documents that stand open in `viewer`'s inbox (`in_inbox` true) or do
    not (false), as `in_inbox` marks them, or those open under one tab: without `all_users` in the
    spaces `viewer` edits, with it in every user's inbox, new by `viewer`'s own seen marks; None
    leaves it as it is (.knowledge/plans/inbox-filter.md)."""
    if in_inbox is None:
        return filter
    tab = in_inbox if isinstance(in_inbox, InboxTab) else None
    return replace(
        filter,
        inbox=InboxCriterion(viewer, everyone=all_users, open=in_inbox is not False, tab=tab),
    )


async def arrived(
    uow: UnitOfWork, document: Document, source: Space, now: datetime, by: UserId | None = None
) -> None:
    """`document` was moved out of `source` into the space it lies in now: while green, it is
    new for the editors there who could not read it before. The members of `source` keep
    their state (whoever had nothing new in it is marked as having seen it now, moving is no
    seeing); `by`, who moved it from outside the space (an admin), has seen it. These marks
    are silent: the document does not stand under done for anyone who did not look at it."""
    if document.lane is not Lane.GREEN:
        return
    unseen = {
        user: is_unseen(document, (await uow.inbox.seen(user, [document.id])).get(document.id))
        for user in source.members
    }
    document.mark_new(now)
    outside = [] if by is None or by in source.members else [by]
    for user in [*(user for user, new in unseen.items() if not new), *outside]:
        await uow.inbox.mark_seen(user, document.id, now, silent=True)


async def confirmed_into(
    uow: UnitOfWork,
    document: Document,
    source: Space,
    target: Space,
    now: datetime,
    by: UserId,
    via: ViaToken | None = None,
) -> None:
    """`document`, decided in the inbox by `by`, was moved out of `source` into `target`: once
    processing ends green it is new for the editors of `target` who could not read it in
    `source`, where it waited for a decision (a hand-over arrives as new for the receiver).
    The editors of `source` had it before them (a silent mark: done only for who decided);
    `by` decided it (through `via`); confirming makes it new for no one else."""
    newcomers = target.editors - source.editors - {by}
    if not newcomers:
        return
    document.mark_new(now)
    for user in sorted(source.editors - {by}, key=str):
        await uow.inbox.mark_seen(user, document.id, now, silent=True)
    await uow.inbox.mark_seen(by, document.id, now, via=via)


async def _position(
    uow: UnitOfWork, viewer: User, tab: InboxTab | None, after: DocumentId | None, *, everyone: bool
) -> InboxPosition | None:
    """Where a page of the inbox ended: by the last document's id, and under done when it left
    the viewer's inbox (`domain.inbox.left_at`), looked up as `GET /documents` looks up a sort
    value: within the viewer's reach (`everyone`: all documents), one they may not read counts
    as gone."""
    if after is None:
        return None
    if tab is not InboxTab.DONE:
        return InboxPosition(after)
    entry = await uow.inbox.entry(viewer.id, after)
    if entry is not None and not await ended_at(uow, viewer, entry.document, everyone=everyone):
        entry = None
    left = (
        None
        if entry is None
        else left_at(entry.document, None if entry.silent else entry.seen_at, entry.confirmation)
    )
    if left is None:
        raise ValidationError("cursor: its document is no longer done; start from the first page")
    return InboxPosition(after, left)


async def _open(uow: UnitOfWork, user: User, document: Document) -> tuple[OpenNode, ...]:
    """What is open in the document, as `user` may see it (`_access.readable_log`); its log is
    read only if a node is uncertain or failed."""
    if not any(outcome.open for outcome in document.processing.outcomes.values()):
        return ()
    entries = await readable_log(uow, user, await uow.processing_log.list_for(document.id))
    return open_nodes(document, entries)
