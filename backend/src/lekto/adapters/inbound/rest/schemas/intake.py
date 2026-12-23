"""What the intake channels share: a mailbox's and a folder's settings, status, log and the dry run
of their rules. A base holds the fields both channels have and how they come from the service or
become changes; the channel adds its own fields and declares a field again where it describes it
its own way (`fallback`, `decider`, `waiting`). A base's fields come first, except in a dry run,
where the thing's fields lead."""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Protocol, Self, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field

from lekto.adapters.inbound.rest.schemas.common import following_offset
from lekto.adapters.inbound.schemas import ReasonOut, RequestBody
from lekto.core.domain.changes import UNSET, Unset
from lekto.core.domain.ids import UserId
from lekto.core.domain.intake import (
    MAX_INTERVAL,
    MIN_INTERVAL,
    ChannelRule,
    ChannelStatus,
    Decider,
    Fallback,
)

_MINUTE = timedelta(minutes=1)


def minutes(value: timedelta) -> int:
    """An interval in whole minutes, as the API gives it."""
    return int(value / _MINUTE)


def every(interval: timedelta) -> str:
    """`interval` for the texts of the API: `every minute`, `every 5 minutes`."""
    count = minutes(interval)
    return "every minute" if count == 1 else f"every {count} minutes"


FallbackReason = Annotated[
    ReasonOut | None,
    Field(
        description="Why Lekto set the fallback to nothing: the person it took everything for "
        "was deleted or deactivated. Null otherwise; choosing the fallback anew clears it."
    ),
]
"""Why Lekto dropped a channel's fallback, in its answer."""


class SharedChanges(TypedDict):
    """The changes of `ChannelSettings`, for the channel's changes to unpack."""

    interval: timedelta | Unset
    fallback: Fallback | Unset
    fallback_user_id: UserId | Unset | None
    enabled: bool | Unset


class ChannelSettings(RequestBody):
    """The settings of a channel, in a body that creates or changes it; the channel adds its own
    and describes `fallback`."""

    interval_minutes: int | None = Field(
        default=None,
        ge=minutes(MIN_INTERVAL),
        le=minutes(MAX_INTERVAL),
        description="Minutes between two runs.",
    )
    fallback: Fallback | None = None
    fallback_user_id: UUID | None = Field(default=None, description="With `fallback: everything`.")
    enabled: bool | None = Field(default=None, description="Whether Lekto reads it.")

    def shared_changes(self) -> SharedChanges:
        """The settings given; `fallback_user_id` also when given as null."""
        return SharedChanges(
            interval=(
                UNSET if self.interval_minutes is None else timedelta(minutes=self.interval_minutes)
            ),
            fallback=UNSET if self.fallback is None else self.fallback,
            fallback_user_id=(
                (None if self.fallback_user_id is None else UserId(self.fallback_user_id))
                if "fallback_user_id" in self.model_fields_set
                else UNSET
            ),
            enabled=UNSET if self.enabled is None else self.enabled,
        )


class IntakeRuleRefOut(BaseModel):
    """A rule of an intake channel (a mail rule, a folder rule) as a log names it."""

    id: UUID
    name: str
    enabled: bool

    @classmethod
    def of(cls, rule: ChannelRule) -> IntakeRuleRefOut:
        return cls(id=rule.id, name=rule.name, enabled=rule.enabled)


class ChannelStatusOut(BaseModel):
    """The head of what a channel's runs found; the channel adds what it counts."""

    last_attempt_at: datetime | None
    last_success_at: datetime | None
    error: ReasonOut | None = Field(
        description="Why the last attempt failed; none after a success."
    )


class StatusHead(TypedDict):
    """The fields of `ChannelStatusOut`, for the channel's status to unpack."""

    last_attempt_at: datetime | None
    last_success_at: datetime | None
    error: ReasonOut | None


def status_head(status: ChannelStatus) -> StatusHead:
    """The head of a channel's status as its answer shows it."""
    return StatusHead(
        last_attempt_at=status.last_attempt_at,
        last_success_at=status.last_success_at,
        error=None if status.error is None else ReasonOut.of(status.error),
    )


class LogPageOut[I: BaseModel](BaseModel):
    """A page of a channel's log; the channel says what `total` counts."""

    items: list[I]
    total: int
    next_offset: int | None = Field(
        description="Pass as `offset` for the next page; null on the last page."
    )

    @classmethod
    def page(cls, items: list[I], total: int, offset: int) -> Self:
        """The page of `items` from `offset` among `total`."""
        return cls(
            items=items, total=total, next_offset=following_offset(offset, len(items), total)
        )


class RuleWaitingOut(BaseModel):
    """A rule and the things waiting for it; the channel names and counts them."""

    rule: IntakeRuleRefOut


class LogSummary[O: StrEnum](Protocol):
    """What a channel's log holds, as its service counts it."""

    @property
    def counts(self) -> Mapping[O, int]: ...

    @property
    def rules(self) -> Sequence[ChannelRule]: ...

    @property
    def waiting(self) -> Sequence[tuple[ChannelRule, int]]: ...


class LogSummaryOut[O: StrEnum, W: RuleWaitingOut](BaseModel):
    """What a channel's log holds; the channel describes each field."""

    counts: dict[O, int]
    rules: list[IntakeRuleRefOut]
    waiting: list[W]
    kept: int

    @classmethod
    def summing(
        cls, summary: LogSummary[O], waiting: Callable[[IntakeRuleRefOut, int], W], kept: int
    ) -> Self:
        """`summary` with the things waiting for each rule as `waiting` makes them."""
        return cls(
            counts=dict(summary.counts),
            rules=[IntakeRuleRefOut.of(rule) for rule in summary.rules],
            waiting=[waiting(IntakeRuleRefOut.of(rule), count) for rule, count in summary.waiting],
            kept=kept,
        )


class DryRunVerdict(Protocol):
    """What would become of a thing with a rule in a dry run, as the service finds it."""

    @property
    def matches(self) -> bool: ...

    @property
    def decider(self) -> Decider: ...

    @property
    def rule(self) -> str | None: ...

    @property
    def rule_id(self) -> UUID | None: ...

    @property
    def waiting(self) -> bool: ...


EditedRuleId = Annotated[
    UUID | None,
    Field(description="The rule being edited: the dry run puts this one in its place."),
]
"""The stored rule a rule in a dry run stands for."""


def decider_help(channel: str) -> str:
    """The description of `decider` in a dry run of the rules of a `channel`."""
    return (
        "Who would decide it now: `rule` (this one), `other` (another rule before it: "
        f"`rule`, `rule_id`), `fallback` (the {channel} takes everything), `nothing` (no rule, "
        f"the {channel} takes nothing)."
    )


class Verdict(TypedDict):
    """The fields of `DryRunOut`, for the channel's answer to unpack."""

    matches: bool
    decider: Decider
    rule: str | None
    rule_id: UUID | None
    waiting: bool


class DryRunOut(BaseModel):
    """What would become of a thing with the rule in a dry run; the channel describes `decider` and
    `waiting`. Its answer names `DryRunOut` before a base with the thing's fields, which then come
    first."""

    matches: bool = Field(description="Whether the rule's conditions hold.")
    decider: Decider
    rule: str | None = Field(description="The name of the rule before it; null otherwise.")
    rule_id: UUID | None = Field(description="The rule before it; null otherwise.")
    waiting: bool

    @staticmethod
    def verdict(item: DryRunVerdict) -> Verdict:
        """What the service found for a thing in a dry run, as the answer shows it."""
        return Verdict(
            matches=item.matches,
            decider=item.decider,
            rule=item.rule,
            rule_id=item.rule_id,
            waiting=item.waiting,
        )
