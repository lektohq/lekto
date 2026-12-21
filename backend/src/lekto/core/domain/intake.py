"""What the intake channels share: a mailbox and a folder alike are looked into every
`interval`, ask their rules in one order and, without a rule that takes a thing, go by their
fallback (`.knowledge/decisions/2026-11-04-mail.md`, `.knowledge/plans/intake-folder.md`).

A rule of either channel is an `IntakeRule`: a name, a priority, its conditions in the tree
every rule has, the person it takes a thing for and the space, switched on or paused with a
reason; its conditions come from JSON through one reader (`condition_from_json`), to which the
channel gives its fields and operators. A mail rule and a folder rule add what is their own.

A mailbox and a folder are each an `IntakeChannel`: a name, an interval, a fallback and why
Lekto dropped it, switched on or off, and the `ChannelStatus` of their last runs; they add their
own settings and what their runs count.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, ClassVar, Protocol, Self
from uuid import UUID

from lekto.core.domain.changes import UNSET, Unset, apply_changes
from lekto.core.domain.condition_tree import Group, check_limits, group_from_json, group_to_json
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import SpaceId, UserId
from lekto.core.domain.json_value import JsonObject, JsonValue, require_object
from lekto.core.domain.permissions import can_file_into
from lekto.core.domain.reasons import Reason, ReasonCode
from lekto.core.domain.rules import DEFAULT_PRIORITY, check_priority
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.domain.validation import require_name, require_utc

MIN_INTERVAL = timedelta(minutes=1)
MAX_INTERVAL = timedelta(hours=24)
MAX_NAME = 100


class Fallback(StrEnum):
    """What a thing no rule takes brings in: nothing, or everything for one person."""

    NOTHING = "nothing"
    EVERYTHING = "everything"


class Decider(StrEnum):
    """Who would decide an item of a channel now, as a dry run of a rule shows it."""

    RULE = "rule"  # the rule of the dry run
    OTHER = "other"  # another rule of the channel, before it
    FALLBACK = "fallback"  # no rule: the channel's fallback takes everything
    NOTHING = "nothing"  # no rule, and the fallback takes nothing


class ChannelRule(Protocol):
    """A rule of an intake channel, as far as its order goes."""

    @property
    def id(self) -> UUID: ...

    @property
    def name(self) -> str: ...

    @property
    def priority(self) -> int: ...

    @property
    def enabled(self) -> bool: ...


def rule_order(rule: ChannelRule) -> tuple[int, str, str]:
    """The order in which a channel's rules are asked, and listed: by priority (higher first),
    the same priority by name as every list sorts names (`sort_key`, DIN 5007), then by id."""
    return (-rule.priority, sort_key(rule.name), str(rule.id))


def active[R: ChannelRule](rules: Iterable[R]) -> list[R]:
    """The rules that are switched on, in the order given."""
    return [rule for rule in rules if rule.enabled]


def first_match[R: ChannelRule, F](
    rules: Iterable[R], facts: F, matches: Callable[[R, F], bool]
) -> R | None:
    """The first active rule that `matches` the `facts`, in `rule_order`."""
    ordered = sorted(active(rules), key=rule_order)
    return next((rule for rule in ordered if matches(rule, facts)), None)


def megabytes(size: int) -> int:
    """Whole megabytes of `size` bytes, rounded up: what a reason about a size says."""
    return -(-size // (1024 * 1024))


class IntakeCondition[F](Protocol):
    """A condition of a channel's rule: a field, an operator and, but for some, a value; it
    holds on the facts of a thing or not."""

    @property
    def field(self) -> StrEnum: ...

    @property
    def op(self) -> StrEnum: ...

    @property
    def value(self) -> str | None: ...

    def holds(self, facts: F, /) -> bool: ...


def condition_to_json(condition: IntakeCondition[Any]) -> JsonObject:
    data: JsonObject = {"field": condition.field.value, "op": condition.op.value}
    if condition.value is not None:
        data["value"] = condition.value
    return data


def condition_from_json[Field: StrEnum, Operator: StrEnum, C](
    data: JsonValue,
    where: str,
    *,
    fields: type[Field],
    operators: type[Operator],
    build: Callable[[Field, Operator, str | None], C],
    without_value: bool = False,
) -> C:
    """The condition of `data`, built by the channel (`build`) from one of its `fields`, one of
    its `operators` and a text (none only `without_value`); ValidationError otherwise, naming
    `where`. The keys come first, then the field, the operator and the value; what `build`
    refuses comes with the place."""
    object_ = require_object(data, where)
    unknown = sorted(set(object_) - {"field", "op", "value"})
    if unknown:
        raise ValidationError(f"{where}: unknown key '{unknown[0]}'")
    field, op, value = (object_.get(key) for key in ("field", "op", "value"))
    if str(field) not in fields:
        raise ValidationError(f"{where}.field: no field '{field}'")
    if str(op) not in operators:
        raise ValidationError(f"{where}.op: no operator '{op}'")
    if not (isinstance(value, str) or (value is None and without_value)):
        raise ValidationError(f"{where}.value: expected a text")
    try:
        return build(fields(str(field)), operators(str(op)), value)
    except ValidationError as error:
        raise ValidationError(f"{where}: {error}") from None


def conditions_to_json[C: IntakeCondition[Any]](conditions: Group[C] | None) -> JsonObject | None:
    """The tree in the JSON form of every rule's; None: every thing."""
    return None if conditions is None else group_to_json(conditions, condition_to_json)


def conditions_from_json[C](
    data: JsonValue, condition: Callable[[JsonValue, str], C]
) -> Group[C] | None:
    """The tree of `data`, each condition read by `condition`; None: every thing."""
    return None if data is None else group_from_json(data, condition)


@dataclass(frozen=True, kw_only=True)
class IntakeRuleChanges[C, U: UserId | None]:
    """A change of a channel's rule; parts left UNSET stay as they are."""

    name: str | Unset = UNSET
    priority: int | Unset = UNSET
    conditions: Group[C] | Unset | None = UNSET
    user_id: U | Unset = UNSET
    space_id: SpaceId | Unset | None = UNSET
    enabled: bool | Unset = UNSET


@dataclass(kw_only=True)
class IntakeRule[C: IntakeCondition[Any], F, U: UserId | None]:
    """A rule of an intake channel: `C` its conditions, `F` the facts they look at, `U` whom it
    takes a thing for. The channel names its reasons (`UNREADABLE`, `PERSON_GONE`,
    `SPACE_UNREACHABLE`) and what a rule read without them needs anew (`READ_ANEW`: each part of
    a change, with its word)."""

    UNREADABLE: ClassVar[ReasonCode]
    PERSON_GONE: ClassVar[ReasonCode]
    SPACE_UNREACHABLE: ClassVar[ReasonCode]
    READ_ANEW: ClassVar[tuple[tuple[str, str], ...]] = (("conditions", "conditions"),)

    name: str
    priority: int
    conditions: Group[C] | None  # none: every thing
    user_id: U  # whom it takes the thing for
    space_id: SpaceId | None  # where to; none: the person's personal space
    enabled: bool
    disabled_reason: Reason | None
    created_at: datetime
    updated_at: datetime
    version: int = 0

    @classmethod
    def _create(cls, changes: IntakeRuleChanges[C, U], *, now: datetime, **own: Any) -> Self:
        """A new rule with `own` parts of the channel, then `changes`."""
        require_utc(now, "now")
        rule = cls(
            name="",
            priority=DEFAULT_PRIORITY,
            conditions=None,
            space_id=None,
            enabled=True,
            disabled_reason=None,
            created_at=now,
            updated_at=now,
            **own,
        )
        rule.change(changes, now=now)
        return rule

    @property
    def unreadable(self) -> bool:
        """Read without what `READ_ANEW` names (`UNREADABLE`)."""
        reason = self.disabled_reason
        return reason is not None and reason.code is self.UNREADABLE

    def change(self, changes: IntakeRuleChanges[C, U], *, now: datetime) -> None:
        """Apply `changes`; ValidationError if the result is not a valid rule (nothing changes
        then). Switching it on clears the reason it was paused for. A rule read without what
        `READ_ANEW` names takes a change only with all of it anew; that ends the pause, and the
        rule stays off until switched on."""
        require_utc(now, "now")
        unreadable = self.unreadable
        if unreadable and any(getattr(changes, part) is UNSET for part, _ in self.READ_ANEW):
            anew = " and ".join(word for _, word in self.READ_ANEW)
            raise ValidationError(f"the stored rule cannot be read; save it anew with its {anew}")
        apply_changes(self, changes, self._check)
        if self.enabled or unreadable:
            self.disabled_reason = None
        self.updated_at = now

    def pause(self, reason: Reason, *, now: datetime) -> None:
        """Switched off by Lekto, with the reason."""
        self.enabled = False
        self.disabled_reason = reason
        self.updated_at = now

    def matches(self, facts: F) -> bool:
        if self.conditions is None:
            return True
        return self.conditions.holds(lambda condition: condition.holds(facts))

    def unfit_for(self, person: User | None, space: Space | None) -> ReasonCode | None:
        """Why the rule cannot take a thing for `person` into `space` (those it names, as far
        as they exist): the person is gone or inactive (`PERSON_GONE`), its space is gone or not
        one the person files into (`SPACE_UNREACHABLE`); None if it can."""
        if person is None or not person.active:
            return self.PERSON_GONE
        if self.space_id is not None and (space is None or not can_file_into(person, space)):
            return self.SPACE_UNREACHABLE
        return None

    def _check(self) -> None:
        self.name = require_name(self.name, "rule name")
        check_priority(self.priority)
        if self.conditions is not None:
            check_limits([self.conditions])


@dataclass(frozen=True, kw_only=True)
class ChannelStatus:
    """What the runs of a channel found; nothing before the first. The channel adds what it
    counts besides the documents."""

    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    error: Reason | None = None  # why the last attempt failed; none after a success
    documents: int = 0  # documents made from what it took


@dataclass(frozen=True, kw_only=True)
class IntakeChannelChanges:
    """A change of a channel; parts left UNSET stay as they are. `fallback_user_id` counts only
    with `EVERYTHING`: otherwise it is cleared."""

    name: str | Unset = UNSET
    interval: timedelta | Unset = UNSET
    fallback: Fallback | Unset = UNSET
    fallback_user_id: UserId | Unset | None = UNSET
    enabled: bool | Unset = UNSET


@dataclass(kw_only=True)
class IntakeChannel[X: IntakeChannelChanges, S: ChannelStatus]:
    """An intake channel: `X` its changes, `S` its status. The channel checks its own settings
    in `_normalise`, with `_normalise_name`, `_check_interval` and `_normalise_fallback` for the
    shared ones."""

    name: str
    interval: timedelta
    fallback: Fallback
    fallback_user_id: UserId | None  # with `EVERYTHING`
    enabled: bool
    status: S
    created_at: datetime
    updated_at: datetime
    fallback_reason: Reason | None = None  # why Lekto set the fallback to nothing (`drop_fallback`)
    version: int = 0

    def change(self, changes: X, *, now: datetime) -> None:
        """Apply `changes`; ValidationError if the result is not a valid channel (nothing is
        changed then). Choosing the fallback clears why Lekto dropped it."""
        require_utc(now, "now")
        apply_changes(self, changes, self._normalise)
        if changes.fallback is not UNSET or changes.fallback_user_id is not UNSET:
            self.fallback_reason = None
        self.updated_at = now

    def drop_fallback(self, reason: Reason, *, now: datetime) -> None:
        """Take nothing without a rule from now on, and keep why: the person the fallback took
        everything for is gone."""
        require_utc(now, "now")
        self.fallback, self.fallback_user_id = Fallback.NOTHING, None
        self.fallback_reason = reason
        self.updated_at = now

    def record(self, status: S) -> None:
        """What a run found (no change of the settings: `updated_at` stays)."""
        self.status = status

    def _normalise(self) -> None:
        self._normalise_name()
        self._check_interval()
        self._normalise_fallback()

    def _normalise_name(self) -> None:
        self.name = self.name.strip()
        if not self.name or len(self.name) > MAX_NAME:
            raise ValidationError(f"name: 1 to {MAX_NAME} characters")

    def _check_interval(self) -> None:
        if not MIN_INTERVAL <= self.interval <= MAX_INTERVAL:
            raise ValidationError("interval: from one minute to one day")

    def _normalise_fallback(self) -> None:
        if self.fallback is not Fallback.EVERYTHING:
            self.fallback_user_id = None
        elif self.fallback_user_id is None:
            raise ValidationError("fallback_user_id: the person everything is taken for")
