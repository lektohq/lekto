"""The service of an intake channel's rules, once for mail and folder rules (`ChannelRuleService`).

The rules are global and only who manages the intake (`manage:intake`) sees and changes them, as
the channels. A rule's person must be active and its space one the person files into, and it
names what else the channel asks (`unfit_says`); the channel's run pauses a rule whose one is gone
by the time a thing needs it. A rule switched on brings the channel's next run forward, unless
the channel is paused, so that it takes at once what waits for a rule. A dry run shows what a rule
would do with the channel's latest things and those still waiting for a rule, as their records
keep them.

A channel gives what is its own: how a rule is made, drafted and changed (`_change`), the records
a dry run reads, the facts of a record as the rules ask them, whether a rule's conditions hold
for them (`matches`), and what a rule needs besides its person and space.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.intake import Decider, Fallback, IntakeRule, first_match
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import require_right
from lekto.core.services._channel import Channel, ChannelJob, ChannelStore, Rule


def unfit_says(
    rule: type[IntakeRule[Any, Any, Any]], also: Mapping[ReasonCode, str] | None = None
) -> dict[ReasonCode, str]:
    """What saving a rule that a run would pause says, by the part it names: its person, its
    space, and `also` what the channel asks besides."""
    return {
        rule.PERSON_GONE: "user_id: no such active user",
        rule.SPACE_UNREACHABLE: "space_id: a space the person files into",
        **(also or {}),
    }


class Record(Protocol):
    """What a channel's log keeps of a thing, as far as a dry run goes."""

    @property
    def id(self) -> UUID: ...

    @property
    def waiting(self) -> bool: ...


class RuleStore[K, R](Protocol):
    async def get(self, id: K) -> R: ...

    async def add(self, rule: R) -> None: ...

    async def update(self, rule: R) -> None: ...

    async def remove(self, id: K) -> None: ...

    async def list_all(self) -> list[R]: ...


@dataclass(frozen=True)
class DryRunItem[Rec]:
    """A thing a channel took lately, or one still waiting for a rule, and what would become of
    it with the rule: whether its conditions hold, who would decide it (the rule, another before
    it, `rule` by name and `rule_id`, or the fallback). `waiting`: no rule took it yet, so the
    next run gives it to the rule that decides it now."""

    record: Rec
    matches: bool
    decider: Decider
    rule: str | None = None
    rule_id: UUID | None = None
    waiting: bool = False


class ChannelRuleService[I: UUID, K: UUID, C: Channel, R: Rule, X, Rec: Record, F]:
    """The rules `R` (with the id `K`, changed by `X`) of the channels `C` (with the id `I`);
    a dry run reads the records `Rec` and asks the rules with their facts `F`."""

    job: ChannelJob[I]  # the channel's run, brought forward by a rule switched on
    unfit_says: Mapping[ReasonCode, str]  # what saving a rule a run would pause says
    latest: int  # the latest records of a channel a dry run looks at
    fallback_takes_waiting: bool  # whether the fallback takes a thing that waits for a rule
    matches: Callable[[R, F], bool]  # whether a rule's conditions hold for facts

    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    # --- what a channel gives -------------------------------------------------------------------

    def _rules(self, uow: UnitOfWork) -> RuleStore[K, R]:
        raise NotImplementedError

    def _channels(self, uow: UnitOfWork) -> ChannelStore[I, C]:
        raise NotImplementedError

    def _channel_of(self, rule: R) -> I:
        raise NotImplementedError

    def _change(self, rule: R, changes: X, now: datetime) -> None:
        """Apply `changes` to the rule (as the rule does)."""
        raise NotImplementedError

    async def _of_channel(self, uow: UnitOfWork, channel: C) -> list[R]:
        raise NotImplementedError

    async def _records(self, uow: UnitOfWork, channel: C) -> tuple[list[Rec], list[Rec]]:
        """The channel's latest `latest` records, and those waiting for a rule."""
        raise NotImplementedError

    def _when(self, record: Rec) -> datetime:
        """When the channel took the thing of `record`."""
        raise NotImplementedError

    async def _facts(self, rules: list[R], record: Rec) -> F:
        """The facts of the thing of `record` as `rules` ask them."""
        raise NotImplementedError

    async def _unfit(self, uow: UnitOfWork, rule: R) -> ReasonCode | None:
        """Why the rule could not take a thing, with what it names loaded; None if it can."""
        raise NotImplementedError

    # --- the service ----------------------------------------------------------------------------

    async def list_rules(self, actor: Actor) -> list[R]:
        """Every rule, by channel, priority and name."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await self._rules(uow).list_all()

    async def get(self, actor: Actor, id: K) -> R:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await self._rules(uow).get(id)

    async def _create(self, actor: Actor, channel: I, make: Callable[[datetime], R]) -> R:
        """The rule `make` makes for `channel`, which must exist."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await self._channels(uow).get(channel)
            rule = make(self._clock.now())
            await self._check(uow, rule)
            await self._rules(uow).add(rule)
            if rule.enabled:
                await self._run_soon(uow, rule)
            await uow.commit()
            return rule

    async def change(self, actor: Actor, id: K, changes: X) -> R:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            rules = self._rules(uow)
            rule = await rules.get(id)
            was_on = rule.enabled
            self._change(rule, changes, self._clock.now())
            await self._check(uow, rule)
            await rules.update(rule)
            if rule.enabled and not was_on:
                await self._run_soon(uow, rule)
            await uow.commit()
            return rule

    async def delete(self, actor: Actor, id: K) -> None:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await self._rules(uow).remove(id)
            await uow.commit()

    async def _run_soon(self, uow: UnitOfWork, rule: R) -> None:
        """A rule switched on takes what waits for a rule at the next run: it comes at once (the
        channel's, if it is not paused)."""
        channel = await self._channels(uow).get(self._channel_of(rule))
        if channel.enabled:
            await self.job.schedule(uow, channel.id, self._clock.now())

    async def _dry_run(
        self, actor: Actor, channel: I, draft: Callable[[datetime], R], rule: K | None
    ) -> list[DryRunItem[Rec]]:
        """What the rule `draft` makes (in place of `rule`, a stored one being edited) would do
        with the channel's latest things and those still waiting for a rule, as their records
        keep them, the latest first; reads only. `draft` counts as active. ValidationError if
        it is no valid rule."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            stored = await self._channels(uow).get(channel)
            made = draft(self._clock.now())
            others = [item for item in await self._of_channel(uow, stored) if item.id != rule]
            latest, waiting = await self._records(uow, stored)
        seen = {record.id for record in latest}
        records = sorted(
            [*latest, *(record for record in waiting if record.id not in seen)],
            key=lambda record: (self._when(record), record.id),
            reverse=True,
        )
        rules = [*others, made]
        found = []
        for record in records:
            facts = await self._facts(rules, record)
            first = first_match(rules, facts, self.matches)
            other = None if first is None or first is made else first
            if first is made:
                decider = Decider.RULE
            elif other is not None:
                decider = Decider.OTHER
            elif stored.fallback is Fallback.EVERYTHING and (
                self.fallback_takes_waiting or not record.waiting
            ):
                decider = Decider.FALLBACK
            else:
                decider = Decider.NOTHING
            found.append(
                DryRunItem(
                    record,
                    self.matches(made, facts),
                    decider,
                    rule=None if other is None else other.name,
                    rule_id=None if other is None else other.id,
                    waiting=record.waiting,
                )
            )
        return found

    async def _check(self, uow: UnitOfWork, rule: R) -> None:
        """What the rule names exists and fits, as a run asks (`_unfit`); ValidationError
        naming the part otherwise."""
        code = await self._unfit(uow, rule)
        if code is not None:
            raise ValidationError(self.unfit_says[code])
