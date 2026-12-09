"""What the intake channels share: a mailbox and a folder alike are looked into every
`interval`, ask their rules in one order and, without a rule that takes a thing, go by their
fallback (`.knowledge/decisions/2026-11-04-mail.md`, `.knowledge/plans/intake-folder.md`).
"""

from collections.abc import Callable, Iterable
from datetime import timedelta
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from lekto.core.domain.sorting import sort_key

MIN_INTERVAL = timedelta(minutes=1)
MAX_INTERVAL = timedelta(hours=24)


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


def first_match[R: ChannelRule](rules: Iterable[R], matches: Callable[[R], bool]) -> R | None:
    """The first active rule that `matches`, in `rule_order`."""
    ordered = sorted((rule for rule in rules if rule.enabled), key=rule_order)
    return next((rule for rule in ordered if matches(rule)), None)


def megabytes(size: int) -> int:
    """Whole megabytes of `size` bytes, rounded up: what a reason about a size says."""
    return -(-size // (1024 * 1024))
