"""In-memory job queue, on the jobs of the in-memory unit of work."""

import copy
import dataclasses
from collections import Counter
from collections.abc import Collection, Mapping
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.ids import (
    JobId,
    new_id,
)
from lekto.core.domain.jobs import FinishedJob, Job, JobCount, JobOverview, JobState, JobStatus
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.validation import require_utc
from lekto.core.ports.job_queue import JobQueue
from lekto.core.ports.wakeup import Channel

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


class MemoryJobQueue(JobQueue):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def enqueue(
        self,
        kind: str,
        payload: Mapping[str, JsonValue],
        *,
        run_at: datetime,
        dedup_key: str | None = None,
        coalesce_key: str | None = None,
    ) -> JobId | None:
        if dedup_key is not None and coalesce_key is not None:
            raise ValueError("a job has a dedup key or a coalesce key, not both")
        if dedup_key is not None and any(
            job.dedup_key == dedup_key and job.status.is_active for job in self._all()
        ):
            return None
        if coalesce_key is not None and any(
            job.coalesce_key == coalesce_key for job in self._all()
        ):
            return None
        job = Job(
            id=JobId(new_id()),
            kind=kind,
            payload=copy.deepcopy(dict(payload)),
            dedup_key=dedup_key,
            coalesce_key=coalesce_key,
            status=JobStatus.QUEUED,
            attempts=0,
            run_at=require_utc(run_at, "run_at"),
        )
        self._write(job, queued=True)
        return job.id

    async def hasten(self, dedup_key: str, *, run_at: datetime) -> bool:
        queued = [
            job
            for job in self._all()
            if job.dedup_key == dedup_key and job.status is JobStatus.QUEUED
        ]
        if not queued:
            return False
        (job,) = queued
        if job.run_at > require_utc(run_at, "run_at"):
            self._write(dataclasses.replace(job, run_at=run_at), queued=True)
        return True

    async def claim(
        self, *, now: datetime, lease: timedelta, kinds: Collection[str] | None = None
    ) -> Job | None:
        due = [job for job in self._all() if (at := _due_at(job, kinds)) is not None and at <= now]
        if not due:
            return None
        job = min(due, key=lambda job: (job.run_at, job.id))
        claimed = dataclasses.replace(
            job,
            status=JobStatus.RUNNING,
            attempts=job.attempts + 1,
            locked_until=now + lease,
            coalesce_key=None,
            started_at=now,
        )
        self._write(claimed)
        return copy.deepcopy(claimed)

    async def next_due(self, *, kinds: Collection[str] | None = None) -> datetime | None:
        times = [due for job in self._all() if (due := _due_at(job, kinds)) is not None]
        return min(times, default=None)

    async def extend(self, job: Job, *, until: datetime) -> None:
        current = await self._claimed(job)
        self._write(dataclasses.replace(current, locked_until=require_utc(until, "until")))

    async def complete(self, job: Job, *, now: datetime, result: JsonObject | None = None) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.DONE,
                locked_until=None,
                finished_at=require_utc(now, "now"),
                result=copy.deepcopy(dict(result)) if result is not None else None,
            )
        )

    async def reschedule(self, job: Job, *, run_at: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.QUEUED,
                run_at=require_utc(run_at, "run_at"),
                locked_until=None,
                last_error=error,
            ),
            queued=True,
        )

    async def release(self, job: Job, *, run_at: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.QUEUED,
                releases=current.releases + 1,
                run_at=require_utc(run_at, "run_at"),
                locked_until=None,
                last_error=error,
            ),
            queued=True,
        )

    async def fail(self, job: Job, *, now: datetime, error: str) -> None:
        current = await self._claimed(job)
        self._write(
            dataclasses.replace(
                current,
                status=JobStatus.FAILED,
                locked_until=None,
                last_error=error,
                finished_at=require_utc(now, "now"),
            )
        )

    async def retry(self, job: JobId, *, now: datetime) -> Job:
        current = await self.get(job)
        if current.status is not JobStatus.FAILED:
            raise ConflictError(because(ReasonCode.JOB_NOT_FAILED))
        if current.dedup_key is not None and any(
            other.dedup_key == current.dedup_key and other.status.is_active for other in self._all()
        ):
            raise ConflictError(because(ReasonCode.JOB_ALREADY_QUEUED))
        queued = dataclasses.replace(
            current,
            status=JobStatus.QUEUED,
            run_at=require_utc(now, "now"),
            attempts=0,
            releases=0,
            locked_until=None,
            started_at=None,
            finished_at=None,
            result=None,
        )
        self._write(queued, queued=True)
        return copy.deepcopy(queued)

    async def overview(self, *, now: datetime) -> JobOverview:
        counts = Counter((job.kind, job.state(now)) for job in self._all())
        started = [job.started_at for job in self._all() if job.started_at is not None]
        return JobOverview(
            counts=tuple(
                JobCount(kind, state, count) for (kind, state), count in sorted(counts.items())
            ),
            last_started=max(started, default=None),
        )

    async def find(
        self,
        *,
        now: datetime,
        states: Collection[JobState],
        kind: str | None = None,
        offset: int = 0,
        limit: int,
    ) -> list[Job]:
        found = [
            job
            for job in self._all()
            if job.state(now) in states and (kind is None or job.kind == kind)
        ]
        found.sort(key=lambda job: _job_order(job, now))
        return copy.deepcopy(found[offset : offset + limit])

    async def finished(
        self, *, since: datetime, kinds: Collection[str] | None = None, limit: int | None = None
    ) -> list[FinishedJob]:
        done = [
            job
            for job in self._all()
            if job.status is JobStatus.DONE
            and job.started_at is not None
            and job.finished_at is not None
            and job.finished_at >= since
            and (kinds is None or job.kind in kinds)
        ]
        done.sort(key=lambda job: (job.finished_at, job.id))
        if limit is not None:
            done = done[max(0, len(done) - limit) :]
        return [
            FinishedJob(
                kind=job.kind,
                run_at=job.run_at,
                started_at=job.started_at,
                finished_at=job.finished_at,
                result=copy.deepcopy(job.result),
            )
            for job in done
            if job.started_at is not None and job.finished_at is not None
        ]

    async def _claimed(self, job: Job) -> Job:
        current = await self.get(job.id)
        if current.status is not JobStatus.RUNNING or current.attempts != job.attempts:
            raise ConcurrencyError(f"job {job.id} is no longer held by this claim")
        return current

    async def get(self, job: JobId) -> Job:
        self._uow._check_open()
        found = self._uow._jobs.get(job) or self._uow._db.jobs.get(job)
        if found is None or job in self._uow._purged_jobs:
            raise NotFoundError("job", job)
        return copy.deepcopy(found)

    async def purge(self, *, before: datetime) -> int:
        finished = [
            job.id
            for job in self._all()
            if job.status in {JobStatus.DONE, JobStatus.FAILED} and job.run_at < before
        ]
        self._uow._purged_jobs.update(finished)
        return len(finished)

    def _all(self) -> list[Job]:
        self._uow._check_open()
        jobs = {**self._uow._db.jobs, **self._uow._jobs}
        return [job for id, job in jobs.items() if id not in self._uow._purged_jobs]

    def _write(self, job: Job, *, queued: bool = False) -> None:
        """`queued`: the job becomes queued, which the commit signals (`Wakeup`)."""
        self._uow._check_open()
        if job.id not in self._uow._job_base:
            self._uow._job_base[job.id] = self._uow._db.jobs.get(job.id)
        self._uow._jobs[job.id] = job
        if queued:
            self._uow._signals.add((Channel.JOBS, job.kind))


def _due_at(job: Job, kinds: Collection[str] | None) -> datetime | None:
    """When `claim` finds the job: a queued job at `run_at`, a running one when its lease
    ends; None for a finished job or one of another kind."""
    if kinds is not None and job.kind not in kinds:
        return None
    if job.status is JobStatus.QUEUED:
        return job.run_at
    if job.status is JobStatus.RUNNING:
        return job.locked_until
    return None


_JOB_RANKS = {
    JobState.RUNNING: 0,
    JobState.DUE: 1,
    JobState.PLANNED: 2,
    JobState.FAILED: 3,
    JobState.DONE: 4,
}


def _job_order(job: Job, now: datetime) -> tuple[Any, ...]:
    """The order of `JobQueue.find`: by state, then by when it started (running), is due
    (queued) or finished, latest first (failed, done); then by id."""
    state = job.state(now)
    if state is JobState.RUNNING:
        when = (job.started_at or datetime.max.replace(tzinfo=UTC)).timestamp()
    elif state in {JobState.DUE, JobState.PLANNED}:
        when = job.run_at.timestamp()
    else:
        when = -(job.finished_at.timestamp()) if job.finished_at is not None else float("inf")
    return (_JOB_RANKS[state], when, job.id)
