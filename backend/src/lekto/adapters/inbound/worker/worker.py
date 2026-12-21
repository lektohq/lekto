"""The worker service: runs background jobs, delivers events and keeps the cleanup scheduled.

- `concurrency` job loops run due jobs (the cleanup when due, tasks whose deadline passed, then
  pipeline nodes, the daily run of the rules by date, rule applications, changes of many
  documents, search indexing, normalising
  tags after a move, logos of contacts, and last the classifier's check and training), each
  until it finds nothing.
- `webhook_concurrency` further loops deliver webhooks, apart from the job loops: a receiver that
  does not answer holds up deliveries, never the pipeline.
- The loops do not poll. For each group a coordinator asks the queue once when the next job of
  the group's kinds is due (`JobQueue.next_due`) and waits until then, or until a commit
  signals a job of those kinds (`Wakeup`), or at most `waiting.SAFETY_NET`; where signals of
  other processes do not arrive (SQLite) it polls, from `poll_interval` up to
  `waiting.IDLE_BACKOFF_MAX`. Once a job is due, every free loop of the group runs until it
  finds nothing; the coordinator looks again as soon as one of them is free again, a signal
  comes or the next job is due: a loop on a long job (an OCR, the vision model) holds up none
  of the others. An idle worker reads the database only at the safety net, and a job starts as
  soon as its commit is signalled and a loop is free.
- A round in which the woken loops find nothing is normal: a busy loop or another worker took
  the job, and until that claim is committed the queue still shows the job due. The
  coordinator looks again at once; while the same job stays due, it looks again only at a
  signal, when a loop is free or after `poll_interval` (a job no loop can take is not polled
  at once), and it warns once the job has stayed so for `poll_interval`.
- One loop dispatches the outbox (`EventBus.dispatch`) the same way (`waiting.dispatch_events`).
- After an error, a loop waits longer, doubling up to `backoff.MAX_BACKOFF`, and ends its round;
  the coordinator looks again when the queue says: a job that keeps failing is not polled.

`stop()` (on SIGTERM) ends the loops after their current job and every wait at once. Jobs still
running after `shutdown_timeout` are cancelled: each service gives its job back to run again at
once.

Each loop runs its units of work one after another, never nested.

Why it is built so: `.knowledge/architecture/lekto-reasons-inbound.md`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from lekto.adapters.inbound.backoff import backoff
from lekto.adapters.inbound.waiting import (
    Idle,
    dispatch_events,
    sleep_unless_stopped,
    unless_stopped,
)
from lekto.core.ports.clock import Clock
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.ports.wakeup import Channel, Wakeup
from lekto.core.services.bulk import BulkService
from lekto.core.services.classifier import ClassifierService
from lekto.core.services.folder_intake import FolderIntakeService
from lekto.core.services.indexing import IndexingService
from lekto.core.services.logos import LogoService
from lekto.core.services.mail_intake import MailIntakeService
from lekto.core.services.maintenance import MaintenanceService
from lekto.core.services.master_data import MasterDataService
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.proposals import ProposalService
from lekto.core.services.push import PushService
from lekto.core.services.retention import RetentionService
from lekto.core.services.rules.dates import DateRules
from lekto.core.services.rules.retroactive import RuleApplicationService
from lekto.core.services.tasks.service import TaskService
from lekto.core.services.template_fields import TemplateFieldsService
from lekto.core.services.updates import UpdateService
from lekto.core.services.webhooks import WebhookDeliveryService

log = logging.getLogger(__name__)


class _JobRunner(Protocol):
    """A service whose jobs the worker runs."""

    @property
    def job_kinds(self) -> tuple[str, ...]: ...

    async def run_next_job(self) -> bool: ...


@dataclass
class _Member:
    """One loop of a group: told to `go`, `done` (free) once it found nothing more, and
    whether it `worked` on the way."""

    name: str
    go: asyncio.Event = field(default_factory=asyncio.Event)
    done: asyncio.Event = field(default_factory=asyncio.Event)
    worked: bool = False

    def __post_init__(self) -> None:
        self.done.set()  # free until told to go


@dataclass(frozen=True)
class _Group:
    """Loops that run the same work, woken by one coordinator."""

    name: str
    work: Callable[[], Awaitable[bool]]
    kinds: tuple[str, ...]
    members: tuple[_Member, ...]


class Worker:
    def __init__(
        self,
        *,
        pipeline: PipelineService,
        maintenance: MaintenanceService,
        event_bus: EventBus,
        unit_of_work: UnitOfWorkFactory,
        clock: Clock,
        wakeup: Wakeup,
        concurrency: int,
        poll_interval: timedelta,
        dispatch_interval: timedelta,
        shutdown_timeout: timedelta,
        indexing: IndexingService | None = None,
        rules: RuleApplicationService | None = None,
        dates: DateRules | None = None,
        bulk: BulkService | None = None,
        webhooks: WebhookDeliveryService | None = None,
        tasks: TaskService | None = None,
        webhook_concurrency: int,
        classifier: ClassifierService | None = None,
        logos: LogoService | None = None,
        master_data: MasterDataService | None = None,
        proposals: ProposalService | None = None,
        mail: MailIntakeService | None = None,
        folders: FolderIntakeService | None = None,
        push: PushService | None = None,
        updates: UpdateService | None = None,
        template_fields: TemplateFieldsService | None = None,
        retention: RetentionService | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._template_fields = template_fields
        self._retention = retention
        self._master_data = master_data
        self._proposals = proposals
        self._mail = mail
        self._folders = folders
        self._push = push
        self._updates = updates
        self._logos = logos
        self._classifier = classifier
        self._rules = rules
        self._dates = dates
        self._bulk = bulk
        self._maintenance = maintenance
        self._indexing = indexing
        self._webhooks = webhooks
        self._tasks = tasks
        self._webhook_concurrency = webhook_concurrency
        self._bus = event_bus
        self._uow = unit_of_work
        self._clock = clock
        self._wakeup = wakeup
        self._concurrency = concurrency
        self._poll = poll_interval
        self._dispatch_interval = dispatch_interval
        self._shutdown_timeout = shutdown_timeout
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Ask the worker to finish; `run` returns once it has."""
        if not self._stopping.is_set():
            log.info("worker stopping")
        self._stopping.set()

    async def run(self) -> None:
        """Run until `stop()`."""
        log.info("worker started", extra={"concurrency": self._concurrency})
        await self._maintenance.schedule()
        if self._updates is not None:
            await self._updates.schedule()
        if self._dates is not None:
            await self._dates.schedule()
        if self._indexing is not None:
            await self._indexing.schedule()
        if self._classifier is not None:
            await self._classifier.schedule()
        if self._mail is not None:
            await self._mail.schedule()
        if self._folders is not None:
            await self._folders.schedule()
        groups = self._groups()
        events = self._wakeup.subscribe(Channel.EVENTS)
        loops = [
            *(asyncio.create_task(self._coordinate(group)) for group in groups),
            *(
                asyncio.create_task(self._loop(group, member))
                for group in groups
                for member in group.members
            ),
            asyncio.create_task(
                dispatch_events(self._bus, events, self._dispatch_interval, self._stopping)
            ),
        ]
        try:
            await self._stopping.wait()
        finally:
            await self._finish(loops)
        log.info("worker stopped")

    async def _finish(self, loops: Sequence[asyncio.Task[None]]) -> None:
        _, pending = await asyncio.wait(loops, timeout=self._shutdown_timeout.total_seconds())
        if pending:
            log.warning("cancelling running jobs", extra={"count": len(pending)})
            for task in pending:
                task.cancel()
            await asyncio.wait(pending)

    async def _coordinate(self, group: _Group) -> None:
        """Wake the group's free loops whenever a job of its kinds is due, and wait in
        between: for the first of them to be free again, a signal or the next due job."""
        signal = self._wakeup.subscribe(Channel.JOBS, kinds=group.kinds)
        idle = Idle(signal, self._poll, self._stopping)
        failures = 0
        missed: tuple[datetime, datetime] | None = None  # a due time not taken, and since when
        while not self._stopping.is_set():
            try:
                due = await self._next_due(group.kinds)
            except Exception:
                failures += 1
                log.exception(
                    "looking for due jobs failed", extra={"loop": group.name, "failures": failures}
                )
                await sleep_unless_stopped(self._stopping, backoff(self._poll, failures))
                continue
            failures = 0
            now = self._clock.now()
            due_in = None if due is None else due - now
            free = [member for member in group.members if member.done.is_set()]
            if due is not None and due <= now and free:
                for member in free:
                    member.done.clear()
                    member.worked = False
                    member.go.set()
                woken = free
                await self._first_free(group)
                finished = [member for member in woken if member.done.is_set()]
                if any(member.worked for member in finished):
                    idle.found()
                    missed = None
                    continue
                if len(finished) < len(woken) or self._stopping.is_set():
                    continue
                # No loop took it: normal while the claim of a busy loop or another worker is
                # not committed yet. Look again at once; while the same job stays due, rather
                # in a while (below), and warn once it has stayed so for the poll interval.
                if missed is None or missed[0] != due:
                    missed = (due, self._clock.now())
                    continue
                if self._clock.now() - missed[1] >= self._poll:
                    log.warning(
                        "due jobs were not claimed", extra={"loop": group.name, "due": str(due)}
                    )
                due_in = self._poll
            elif not free:
                await self._first_free(group)  # every loop is busy: nothing to wake
                continue
            busy = [member.done.wait() for member in group.members if not member.done.is_set()]
            if busy:
                # A loop still at work may be free before the next due job or a signal.
                await unless_stopped(
                    self._stopping,
                    _first_of([idle.wait(due_in=due_in), *busy]),
                )
            else:
                await idle.wait(due_in=due_in)

    async def _first_free(self, group: _Group) -> None:
        """Wait until a loop of the group is free (at once if one is), or the worker stops."""
        await unless_stopped(
            self._stopping, _first_of([member.done.wait() for member in group.members])
        )

    async def _next_due(self, kinds: Sequence[str]) -> datetime | None:
        async with self._uow() as uow:
            return await uow.jobs.next_due(kinds=kinds)

    async def _loop(self, group: _Group, member: _Member) -> None:
        """Once told to go, call `work` until it has nothing to do or fails; then report done."""
        failures = 0
        while not self._stopping.is_set():
            if await unless_stopped(self._stopping, member.go.wait()) is None:
                break
            member.go.clear()
            try:
                while not self._stopping.is_set():
                    try:
                        busy = await group.work()
                    except Exception:
                        failures += 1
                        log.exception(
                            "worker loop failed", extra={"loop": member.name, "failures": failures}
                        )
                        await sleep_unless_stopped(self._stopping, backoff(self._poll, failures))
                        break
                    failures = 0
                    if not busy:
                        break
                    member.worked = True
            finally:
                member.done.set()

    @property
    def job_kinds(self) -> tuple[str, ...]:
        """The kinds of jobs the worker's loops run, over all their groups."""
        return tuple(kind for group in self._groups() for kind in group.kinds)

    def _groups(self) -> list[_Group]:
        """The groups of loops: the jobs', and the webhooks' where there are webhooks."""
        groups = [_group("jobs", self._run_job, self._job_kinds(), self._concurrency)]
        if self._webhooks is not None:
            groups.append(
                _group(
                    "webhooks", self._deliver, self._webhooks.job_kinds, self._webhook_concurrency
                )
            )
        return groups

    def _job_services(self) -> tuple[_JobRunner, ...]:
        """The services that run jobs, in the order a free worker loop asks them (one list for
        `_job_kinds` and `_run_job`): the cleanup first, a mailbox's fetch and a folder's run
        before the pipeline, the pipeline, the template fields and the retention dates, rule
        applications and changes of many documents before the index (the daily run of the
        dates with the rule applications), training late, the look for a newer Lekto last."""
        services: tuple[_JobRunner | None, ...] = (
            self._maintenance,
            self._tasks,
            self._mail,
            self._folders,
            self._push,
            self._pipeline,
            self._template_fields,
            self._retention,
            self._dates,
            self._rules,
            self._bulk,
            self._indexing,
            self._master_data,
            self._proposals,
            self._logos,
            self._classifier,
            self._updates,
        )
        return tuple(service for service in services if service is not None)

    def _job_kinds(self) -> tuple[str, ...]:
        return tuple(kind for service in self._job_services() for kind in service.job_kinds)

    async def _run_job(self) -> bool:
        for service in self._job_services():
            if await service.run_next_job():
                return True
        return False

    async def _deliver(self) -> bool:
        return self._webhooks is not None and await self._webhooks.run_next_job()


async def _first_of(waits: Sequence[Awaitable[object]]) -> None:
    """Return once the first of `waits` is done; the others are cancelled."""
    tasks = [asyncio.ensure_future(wait) for wait in waits]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _group(
    name: str, work: Callable[[], Awaitable[bool]], kinds: Sequence[str], concurrency: int
) -> _Group:
    members = tuple(_Member(f"{name}-{n}") for n in range(1, concurrency + 1))
    return _Group(name, work, tuple(kinds), members)
