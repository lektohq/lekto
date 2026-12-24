"""The frame of every service's background jobs: claim, end, repeat, give back.

A service keeps what its jobs do; `JobRunner` does the rest the same way for all. A job claimed
is given back at once when the worker stops (the interrupted claim does not count as an
attempt); a job whose claim was lost (its lease ran out and another worker took it) is logged
and changes nothing; an attempt that failed runs again when a `RetryPolicy` says.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-pipeline.md`.
"""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Self

from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.ids import DocumentId, JobId
from lekto.core.domain.jobs import Job, JobKey, JobKind, JobStatus, RetryPolicy, payload_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import Node
from lekto.core.domain.push import PushKind
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._push_queue import PUSH_JOB, holders, queue_push

log = logging.getLogger(__name__)

LEASE = timedelta(minutes=10)
"""Lease of a job that takes seconds to minutes; one that may take longer has its own."""
RETRY = RetryPolicy(max_attempts=5, delay=timedelta(minutes=1))
"""How a job whose attempt failed runs again, unless it has its own way."""
STOPPED = "interrupted: the worker stopped"
"""The error a job given back when the worker stops carries."""
CONFLICT_ATTEMPTS = 5
"""Attempts of a long operation's job (bulk, a rule's application) a concurrent change may end
while the job is still held, each run again at once; then the operation stops."""
STORE_ATTEMPTS = 10
STORE_BACKOFF = 0.02
"""Storing a result again while a row changed meanwhile: at most `STORE_ATTEMPTS` times, waiting
up to `STORE_BACKOFF` seconds times the attempt, at random."""

type Step = Callable[[UnitOfWork], Awaitable[None]]
"""More to do in the commit that ends a job."""
type Compute = Callable[[UnitOfWork, DocumentId], Awaitable[JsonObject]]
"""What a job does to a document, in the commit that ends it; what the job reports."""


NODE_JOB = JobKind.PIPELINE_NODE
"""Job kind of a pipeline node; payload: `NodeJob`."""


@dataclass(frozen=True)
class NodeJob:
    """The payload of a job that runs a node of a document in a processing run."""

    document_id: DocumentId
    node: Node
    run: int

    def to_json(self) -> JsonObject:
        return document_payload(self.document_id) | {JobKey.NODE: self.node.value, "run": self.run}

    @classmethod
    def from_json(cls, payload: JsonObject) -> Self:
        """KeyError, TypeError or ValueError for a payload that is none."""
        run = payload["run"]
        if not isinstance(run, int):
            raise ValueError(f"invalid node job payload {payload!r}")
        return cls(payload_document(payload), Node(str(payload[JobKey.NODE])), run)


async def enqueue_nodes(
    uow: UnitOfWork, document: Document, nodes: Iterable[Node], now: datetime
) -> list[JobId]:
    """One job per node, due now, in the document's current run."""
    run = document.processing.run
    jobs = []
    for node in nodes:
        job = await uow.jobs.enqueue(
            NODE_JOB,
            NodeJob(document.id, node, run).to_json(),
            run_at=now,
            dedup_key=f"{document.id}:{run}:{node.value}",
        )
        if job is not None:
            jobs.append(job)
    return jobs


def document_payload(id: DocumentId) -> JsonObject:
    """The payload of a job about one document."""
    return {JobKey.DOCUMENT: str(id)}


def payload_document(payload: JsonObject) -> DocumentId:
    """The document of a `document_payload`; KeyError or ValueError for a payload that is
    none."""
    return DocumentId(payload_id(payload, JobKey.DOCUMENT))


class JobRunner:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def run_next(
        self, kinds: Sequence[str], lease: timedelta, handle: Callable[[Job], Awaitable[None]]
    ) -> bool:
        """Claim the most overdue job of `kinds` for `lease` and let `handle` run it; False if
        none was due. If the caller is cancelled meanwhile (the worker stops), the job is given
        back to run again at once."""
        async with self._uow() as uow:
            job = await uow.jobs.claim(now=self._clock.now(), lease=lease, kinds=list(kinds))
            await uow.commit()
        if job is None:
            return False
        try:
            await handle(job)
        except asyncio.CancelledError:
            await asyncio.shield(self.release(job))
            raise
        return True

    async def end(
        self,
        job: Job,
        *,
        error: str | None = None,
        also: Step | None = None,
        result: JsonObject | None = None,
    ) -> None:
        """Complete the job (with what it reports, `result`), or fail it with `error`; `also`
        adds to the same commit."""
        try:
            async with self._uow() as uow:
                if error is None:
                    await uow.jobs.complete(job, now=self._clock.now(), result=result)
                else:
                    await uow.jobs.fail(job, now=self._clock.now(), error=error)
                    await _tell_admins(uow, job, self._clock.now())
                if also is not None:
                    await also(uow)
                await uow.commit()
        except ConcurrencyError:
            lost(job)

    async def invalid(self, job: Job, error: Exception) -> None:
        """Fail a job whose payload cannot be read, without running it again."""
        log.error(
            "invalid job", extra={"job_id": str(job.id), "kind": job.kind, "error": str(error)}
        )
        await self.end(job, error=f"invalid payload: {error}")

    async def again(
        self, job: Job, error: str, run_at: datetime | None, *, also: Step | None = None
    ) -> None:
        """Run the job again at `run_at` after a failed attempt, or (None) give it up, failed
        with `error`; `also` adds to the same commit."""
        if run_at is None:
            log.error(
                "job given up", extra={"job_id": str(job.id), "kind": job.kind, "error": error}
            )
        try:
            async with self._uow() as uow:
                if run_at is None:
                    await uow.jobs.fail(job, now=self._clock.now(), error=error)
                    await _tell_admins(uow, job, self._clock.now())
                else:
                    await uow.jobs.reschedule(job, run_at=run_at, error=error)
                if also is not None:
                    await also(uow)
                await uow.commit()
        except ConcurrencyError:
            lost(job)

    async def release(self, job: Job) -> None:
        """Give an interrupted job back to run again at once. Nothing to do if it was ended or
        lost its claim meanwhile."""
        try:
            async with self._uow() as uow:
                await uow.jobs.release(job, run_at=self._clock.now(), error=STOPPED)
                await uow.commit()
        except ConcurrencyError:
            pass
        except Exception:
            log.warning(
                "could not release an interrupted job", extra={"job_id": str(job.id)}, exc_info=True
            )

    async def document_job(
        self, job: Job, compute: Compute, message: str, *, policy: RetryPolicy = RETRY
    ) -> None:
        """Do a job about one document (`document_payload`): `compute` and completing the job
        with its result commit together, again while a row changed meanwhile (`storing`); an
        attempt that raised runs again as `policy` says (`failed`, with `message`)."""
        try:
            id = payload_document(job.payload)
        except (KeyError, ValueError) as error:
            await self.invalid(job, error)
            return

        async def store() -> None:
            async with self._uow() as uow:
                result = await compute(uow, id)
                await uow.jobs.complete(job, now=self._clock.now(), result=result)
                await uow.commit()

        try:
            await self.storing(job, store)
        except Exception as error:
            await self.failed(job, error, policy, message, document_id=str(id))

    async def failed(
        self, job: Job, error: Exception, policy: RetryPolicy, message: str, **extra: str
    ) -> None:
        """An attempt of `job` raised `error`: logged (`message`, with `extra`), and the job runs
        again as `policy` says, or is given up after its attempts."""
        log.warning(
            message,
            extra={"job_id": str(job.id), "kind": job.kind, "attempt": job.tries, **extra},
            exc_info=error,
        )
        await self.again(job, reason_of(error), policy.next_run(job.tries, self._clock.now()))

    async def schedule(self, kind: str, run_at: datetime) -> None:
        """Make sure the recurring job `kind` is queued: due at `run_at`, unless one is queued
        already."""
        async with self._uow() as uow:
            await uow.jobs.enqueue(kind, {}, run_at=run_at, dedup_key=kind)
            await uow.commit()

    async def round_done(self, uow: UnitOfWork, job: Job, next_run: datetime) -> None:
        """Complete a round of a recurring job and queue the next one, in the transaction of
        what it did."""
        await uow.jobs.complete(job, now=self._clock.now())
        await uow.jobs.enqueue(job.kind, {}, run_at=next_run, dedup_key=job.kind)

    async def round_failed(
        self, job: Job, error: Exception, next_run: datetime, message: str
    ) -> None:
        """A round of a recurring job raised `error`: logged, and the job runs again at
        `next_run`, unless its claim was lost."""
        if await self.claim_lost(job, error):
            return
        log.error(message, extra={"job_id": str(job.id), "kind": job.kind}, exc_info=error)
        await self.again(job, reason_of(error), next_run)

    async def still_claimed(self, job: Job) -> bool:
        async with self._uow() as uow:
            current = await uow.jobs.get(job.id)
        return current.status is JobStatus.RUNNING and current.attempts == job.attempts

    async def claim_lost(self, job: Job, error: Exception) -> bool:
        """Whether `error` ended the attempt because the job's claim was lost: a
        ConcurrencyError while another worker owns the job now (logged). Any other
        ConcurrencyError (a deadlock, a row changed meanwhile) failed this attempt like any
        error, and the caller runs the job again as it does after one."""
        if isinstance(error, ConcurrencyError) and not await self.still_claimed(job):
            lost(job)
            return True
        return False

    async def storing(self, job: Job, store: Callable[[], Awaitable[None]]) -> None:
        """Store what a job did with `store`, again while a row changed meanwhile, unless the
        job's claim was lost: then another worker owns the job and nothing is stored."""
        for attempt in range(1, STORE_ATTEMPTS + 1):
            try:
                await store()
                return
            except ConcurrencyError:
                if not await self.still_claimed(job):
                    lost(job)
                    return
                if attempt == STORE_ATTEMPTS:
                    raise
                await _backoff(attempt)


def reason_of(error: BaseException) -> str:
    """What an attempt that raised `error` failed of, as its job keeps it."""
    return f"{type(error).__name__}: {error}"


def lost(job: Job) -> None:
    log.warning("lost the claim of a job", extra={"job_id": str(job.id), "kind": job.kind})


async def retrying[T](
    step: Callable[[], Awaitable[T]], *, attempts: int, backoff: bool = False
) -> T:
    """`step` again while a row changed meanwhile (ConcurrencyError), at most `attempts`
    times; then the error goes on. `backoff`: wait a little before the next time."""
    for attempt in range(1, attempts + 1):
        try:
            return await step()
        except ConcurrencyError:
            if attempt == attempts:
                raise
            log.info("a row changed meanwhile; trying again", extra={"attempt": attempt})
            if backoff:
                await _backoff(attempt)
    raise AssertionError("unreachable")


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(random.uniform(0, STORE_BACKOFF * attempt))


async def _tell_admins(uow: UnitOfWork, job: Job, now: datetime) -> None:
    """A job was given up: who holds `manage:system` hears of it (the jobs of the system page),
    within the quiet once for any number. Not of a notification's own job."""
    if job.kind != PUSH_JOB:
        kind = PushKind.JOB_FAILED
        await queue_push(uow, now, await holders(uow, kind), kind, {"kind": job.kind})
