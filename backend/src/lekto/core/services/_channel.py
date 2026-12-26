"""The job of an intake channel, once for a mailbox and a folder (`ChannelIntake`).

Each channel has one job (`ChannelJob`): it runs, then queues the next after the channel's
interval; reading now brings the waiting one forward. A run of a channel that is deleted, paused
or not ready yet ends its job and queues none. Any error a run does not expect ends it with the
error at the channel, and the next one, at its time, tries again; at most `MAX_PER_RUN` things a
run, with more the next run comes at once. The end of a run records what it found at the channel,
tells who holds `manage:intake` when the channel fails after it worked, ends the job and queues
the next, in one commit (`JobRunner.storing`).

What a thing brings in, the first of the channel's rules that matches decides, read anew for each
thing, else the channel's fallback; a rule that cannot take it (its person or space gone) is
paused with the reason, and the next one asked.

A channel gives what is its own: what a run does (`_read`) and which of its errors it expects
(`_known`), what the run counts and records at the channel (`_record`, `_event`), whether a
rule's conditions hold for a thing's facts (`matches`), a rule as stored now (`_stored`), and
what a rule needs to take a thing (`_unfit`).

The setup of a channel lists the channels by name (`by_name`) and lets its fallback take only for
an active person (`check_fallback`). A channel's log is read a page at a time (`log_page`), and
shows, for a thing waiting for a rule, the rule that takes it at the next run (`next_rule`,
`waiting_by_rule`, by the channel's `matches`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-mail.md`.
"""

import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.events import DomainEvent
from lekto.core.domain.ids import DocumentId, SpaceId, UserId
from lekto.core.domain.intake import ChannelRule, ChannelStatus, Fallback, first_match
from lekto.core.domain.jobs import Job, JobKind, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.push import PushKind, subject_params
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import PAGE_LIMIT
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, readable_document, require_right
from lekto.core.services._jobs import STORE_ATTEMPTS, JobRunner, retrying
from lekto.core.services._push_queue import holders, queue_push

LEASE = timedelta(minutes=30)
"""How long a channel's run holds its job."""
MAX_PER_RUN = 50
"""The things a run takes at most; with more, the next run comes at once."""


@dataclass(frozen=True)
class ChannelJob[I: UUID]:
    """The one job of each channel of a kind: its payload names the channel under `field`, its
    dedup key is `prefix:id`."""

    kind: JobKind
    field: str
    prefix: str
    id: Callable[[UUID], I]

    def payload(self, id: UUID) -> JsonObject:
        return {self.field: str(id)}

    def of(self, payload: JsonObject) -> I:
        """The channel of a `payload`; KeyError or ValueError for a payload that is none."""
        return self.id(payload_id(payload, self.field))

    def key(self, id: UUID) -> str:
        """The dedup key of the channel's one job."""
        return f"{self.prefix}:{id}"

    async def schedule(self, uow: UnitOfWork, id: UUID, run_at: datetime) -> None:
        """Queue the channel's run at `run_at`, or bring the queued one forward to it."""
        if not await uow.jobs.hasten(self.key(id), run_at=run_at):
            await uow.jobs.enqueue(
                self.kind, self.payload(id), run_at=run_at, dedup_key=self.key(id)
            )


@dataclass
class RunCount:
    """What a run counts; a channel adds its own."""

    documents: int = 0  # documents made
    more: bool = False  # things were left for the next run


class Channel(Protocol):
    """A mailbox or a folder, as far as its job goes."""

    @property
    def id(self) -> UUID: ...

    @property
    def name(self) -> str: ...

    @property
    def interval(self) -> timedelta: ...

    @property
    def enabled(self) -> bool: ...

    @property
    def ready(self) -> bool: ...

    @property
    def fallback(self) -> Fallback: ...

    @property
    def fallback_user_id(self) -> UserId | None: ...

    @property
    def status(self) -> ChannelStatus: ...


class Rule(ChannelRule, Protocol):
    """A rule of a channel, as far as deciding goes."""

    @property
    def user_id(self) -> UserId | None: ...

    @property
    def space_id(self) -> SpaceId | None: ...

    def pause(self, reason: Reason, *, now: datetime) -> None: ...


class Origin(Protocol):
    """Where a document came from: the record of the thing that made it."""

    @property
    def record_id(self) -> UUID: ...


class ChannelStore[I, C](Protocol):
    async def get(self, id: I) -> C: ...

    async def find(self, id: I) -> C | None: ...

    async def update(self, channel: C) -> None: ...

    async def list_all(self) -> list[C]: ...


class RuleStore[R](Protocol):
    async def update(self, rule: R) -> None: ...


class OriginStore[O](Protocol):
    async def find(self, document: DocumentId) -> O | None: ...


class Waiting(Protocol):
    """A record of a channel's log, as far as waiting for a rule goes."""

    @property
    def waiting(self) -> bool: ...


class LogStore[I, O, K, Rec](Protocol):
    """The records of a channel's log, with their outcomes `O`, of the rules `K`."""

    async def page(
        self,
        channel: I,
        /,
        *,
        outcomes: Collection[O] | None = None,
        rule: K | None = None,
        offset: int = 0,
        limit: int = ...,
    ) -> list[Rec]: ...

    async def counts(self, channel: I, /, *, rule: K | None = None) -> dict[O, int]: ...


def by_name[C: Channel](channels: Iterable[C]) -> list[C]:
    """By name, as every list sorts names (`sort_key`): `Ärzte` beside `Arzt`, in every
    database alike."""
    return sorted(channels, key=lambda channel: (sort_key(channel.name), str(channel.id)))


async def check_fallback(uow: UnitOfWork, channel: Channel) -> None:
    """The person the channel's fallback takes everything for is active; ValidationError
    otherwise."""
    if channel.fallback_user_id is not None:
        person = await uow.users.find(channel.fallback_user_id)
        if person is None or not person.active:
            raise ValidationError("fallback_user_id: no such active user")


async def log_page[I, O, K, Rec, V](
    records: LogStore[I, O, K, Rec],
    channel: I,
    view: Callable[[Rec], Awaitable[V]],
    *,
    outcomes: Collection[O] | None,
    rule: K | None,
    offset: int,
    limit: int,
) -> tuple[tuple[V, ...], int]:
    """A page of the channel's log, the latest first, `offset` in (none before the first),
    `limit` at most (1 to `PAGE_LIMIT`), each entry as `view` shows it; only `outcomes` (none
    or empty: every outcome) and those `rule` took where given. And how many entries match in
    all."""
    found = await records.page(
        channel,
        outcomes=outcomes,
        rule=rule,
        offset=max(0, offset),
        limit=max(1, min(limit, PAGE_LIMIT)),
    )
    counts = await records.counts(channel, rule=rule)
    views = tuple([await view(record) for record in found])
    return views, sum(n for outcome, n in counts.items() if not outcomes or outcome in outcomes)


async def next_rule[R: Rule, Rec: Waiting, F](
    active: list[R],
    record: Rec,
    facts: Callable[[Rec], Awaitable[F]],
    matches: Callable[[R, F], bool],
) -> R | None:
    """The rule of `active` that takes the thing of `record` at the next run, by its `facts`
    and the channel's `matches`; None for a thing that does not wait for a rule, or that none
    of them takes."""
    if not record.waiting:
        return None
    return first_match(active, await facts(record), matches)


async def waiting_by_rule[R: Rule, Rec: Waiting, F](
    active: list[R],
    records: Iterable[Rec],
    facts: Callable[[Rec], Awaitable[F]],
    matches: Callable[[R, F], bool],
) -> tuple[tuple[R, int], ...]:
    """How many of the things of `records` waiting for a rule each rule of `active` takes at
    the next run (`next_rule`), in the order of `active`; rules without any left out."""
    taking: Counter[UUID] = Counter()
    for record in records:
        if (found := await next_rule(active, record, facts, matches)) is not None:
            taking[found.id] += 1
    return tuple((rule, taking[rule.id]) for rule in active if taking[rule.id])


async def named(uow: UnitOfWork, rule: Rule) -> tuple[User | None, Space | None]:
    """The person and the space a rule names, as far as they exist."""
    person = None if rule.user_id is None else await uow.users.find(rule.user_id)
    space = None if rule.space_id is None else await uow.spaces.find(rule.space_id)
    return person, space


class ChannelIntake[I: UUID, C: Channel, R: Rule, F, D, N: RunCount, O: Origin]:
    """The job of a kind of channel `C` with the id `I`: its rules `R` decide over the facts `F`
    of a thing (`D`), a run counts `N`, and a document keeps its origin `O`."""

    job: ChannelJob[I]
    paused: ReasonCode  # why a paused channel is not read now
    run_failed: ReasonCode  # why a run that broke failed
    told: PushKind  # who hears of a channel that fails
    broke: str  # what the log says of a run that broke
    failed: str  # what the log says of a run that failed
    rule_paused: str  # what the log says of a rule paused
    matches: Callable[[R, F], bool]  # whether a rule's conditions hold for facts

    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock
        self._jobs = JobRunner(uow, clock)
        self._log = logging.getLogger(type(self).__module__)

    @property
    def job_kinds(self) -> tuple[JobKind, ...]:
        """The kinds of jobs `run_next_job` runs."""
        return (self.job.kind,)

    # --- what a channel gives -------------------------------------------------------------------

    def _channels(self, uow: UnitOfWork) -> ChannelStore[I, C]:
        raise NotImplementedError

    def _rule_store(self, uow: UnitOfWork) -> RuleStore[R]:
        raise NotImplementedError

    async def _stored(self, uow: UnitOfWork, rule: R) -> R | None:
        """The rule as stored now; None if it is gone."""
        raise NotImplementedError

    def _origins(self, uow: UnitOfWork) -> OriginStore[O]:
        raise NotImplementedError

    async def _rules(self, uow: UnitOfWork, channel: C) -> list[R]:
        raise NotImplementedError

    def _count(self) -> N:
        raise NotImplementedError

    async def _read(self, channel: C, count: N) -> None:
        """The run: what it found goes into `count`. An error it raises ends it."""
        raise NotImplementedError

    def _known(self, error: Exception) -> Reason | None:
        """Why a run failed of an error the channel expects; None for any other."""
        raise NotImplementedError

    def _record(self, channel: C, started: datetime, count: N, error: Reason | None) -> None:
        """Record at the channel what the run that started at `started` found."""
        raise NotImplementedError

    def _event(self, channel: C, count: N, now: datetime) -> DomainEvent:
        raise NotImplementedError

    def _result(self, count: N) -> JsonObject:
        """What the job of a run reports."""
        raise NotImplementedError

    def _also_tell(self, count: N) -> bool:
        """Whether who holds `manage:intake` hears of the run even when the channel did not
        fail after it worked; not by default."""
        return False

    def _told(self, count: N, error: Reason | None) -> JsonObject:
        """What the channel adds to what they hear."""
        return {}

    def _idle(self, channel: C) -> ReasonCode:
        """Why a channel that is not ready is not read now."""
        return self.paused

    def _next(self, channel: C, count: N, error: Reason | None, now: datetime) -> datetime:
        """When the next run comes: at once with things left over, else after the interval."""
        return now if count.more and error is None else now + channel.interval

    async def _facts(self, rules: list[R], facts: F) -> F:
        """The facts of a thing as the rules ask them."""
        return facts

    def _decision(self, rule: R) -> D:
        raise NotImplementedError

    def _fallback(self, channel: C, person: User) -> D:
        """What the channel's fallback takes for `person`."""
        raise NotImplementedError

    async def _unfit(self, uow: UnitOfWork, rule: R) -> ReasonCode | None:
        """Why the rule cannot take a thing now, with what it names loaded; None if it can."""
        raise NotImplementedError

    # --- the job --------------------------------------------------------------------------------

    async def schedule(self) -> None:
        """Make sure every channel that is ready has its job (at the worker's start)."""
        async with self._uow() as uow:
            for channel in await self._channels(uow).list_all():
                if channel.ready and not await uow.jobs.hasten(
                    self.job.key(channel.id), run_at=self._clock.now() + channel.interval
                ):
                    await self.job.schedule(uow, channel.id, self._clock.now())
            await uow.commit()

    async def _read_now(self, actor: Actor, id: I) -> None:
        """Run the channel as soon as a worker can (`manage:intake`). ValidationError if it is
        not ready (`_idle`)."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            channel = await self._channels(uow).get(id)
            if not channel.ready:
                raise ValidationError(because(self._idle(channel)))
            await self.job.schedule(uow, channel.id, self._clock.now())
            await uow.commit()

    async def origin(self, actor: Actor, id: DocumentId) -> O | None:
        """Where the document came from if the channel brought it. NotFoundError if the caller
        does not read the document."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await readable_document(uow, user, id, with_trash=True)
            return await self._origins(uow).find(id)

    async def run_next_job(self) -> bool:
        return await self._jobs.run_next(self.job_kinds, LEASE, self._run)

    async def _run(self, job: Job) -> None:
        try:
            id = self.job.of(job.payload)
        except (KeyError, ValueError) as invalid:
            await self._jobs.invalid(job, invalid)
            return
        async with self._uow() as uow:
            channel = await self._channels(uow).find(id)
        if channel is None or not channel.ready:
            await self._jobs.end(job)  # deleted or paused: no next run until it is ready
            return
        started = self._clock.now()
        count = self._count()
        error: Reason | None = None
        try:
            await self._read(channel, count)
        except Exception as failure:
            error = self._known(failure)
            if error is None:
                # Anything else (the database gone for a moment, a bug): the run ends with the
                # error at the channel, and the next one, at its time, tries the same things
                # again. Stopping the worker (`CancelledError`) is no `Exception` and goes
                # through.
                self._log.exception(self.broke, extra={self.job.field: str(id)})
                error = because(self.run_failed)
        if error is not None:
            self._log.info(self.failed, extra={self.job.field: str(id), "reason": error.text})
        await self._finish(job, id, started, count, error)

    async def _finish(
        self, job: Job, id: I, started: datetime, count: N, error: Reason | None
    ) -> None:
        """Record what the run found at the channel, end the job and queue the next one."""

        async def store() -> None:
            now = self._clock.now()
            async with self._uow() as uow:
                channels = self._channels(uow)
                channel = await channels.find(id)
                if channel is not None:
                    worked = channel.status.error is None
                    self._record(channel, started, count, error)
                    await channels.update(channel)
                    # Failing now, after it worked: who holds `manage:intake` hears of it once,
                    # not at every run that fails again; of what else, the channel says.
                    if (error is not None and worked) or self._also_tell(count):
                        params = subject_params(self.told, channel.id, channel.name)
                        await queue_push(
                            uow,
                            now,
                            await holders(uow, self.told),
                            self.told,
                            params | self._told(count, error),
                        )
                    await uow.outbox.add([self._event(channel, count, now)])
                await uow.jobs.complete(job, now=now, result=self._result(count))
                if channel is not None and channel.ready:
                    await self.job.schedule(uow, channel.id, self._next(channel, count, error, now))
                await uow.commit()

        await self._jobs.storing(job, store)

    # --- deciding -------------------------------------------------------------------------------

    async def _decide(self, channel: C, facts: F, *, fallback: bool = True) -> D | None:
        """The first of the channel's rules that matches, else the channel's fallback (unless
        `fallback` is False); None for nothing. The rules are read anew for each thing. A rule
        that cannot take it now is paused with the reason, and the next one asked."""
        async with self._uow() as uow:
            rules = await self._rules(uow, channel)
        facts = await self._facts(rules, facts)
        while (rule := first_match(rules, facts, self.matches)) is not None:
            async with self._uow() as uow:
                code = await self._unfit(uow, rule)
            if code is None:
                return self._decision(rule)
            await self._pause(rule, because(code))
            rules = [item for item in rules if item.id != rule.id]
        if (
            not fallback
            or channel.fallback is not Fallback.EVERYTHING
            or channel.fallback_user_id is None
        ):
            return None
        async with self._uow() as uow:
            person = await uow.users.find(channel.fallback_user_id)
        if person is None or not person.active:
            return None
        return self._fallback(channel, person)

    async def _pause(self, rule: R, reason: Reason) -> None:
        async def store() -> None:
            async with self._uow() as uow:
                current = await self._stored(uow, rule)
                if current is not None and current.enabled:
                    current.pause(reason, now=self._clock.now())
                    await self._rule_store(uow).update(current)
                    await uow.commit()

        self._log.info(self.rule_paused, extra={"rule_id": str(rule.id), "reason": reason.text})
        await retrying(store, attempts=STORE_ATTEMPTS, backoff=True)

    async def _made_by(self, record: UUID, document: DocumentId) -> bool:
        """Whether the thing of `record` made `document`: a run interrupted before it kept the
        record did. Else the document is one Lekto had before."""
        async with self._uow() as uow:
            origin = await self._origins(uow).find(document)
        return origin is not None and origin.record_id == record
