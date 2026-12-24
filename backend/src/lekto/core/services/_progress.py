"""The jobs of work through the documents a person selected (`domain.progress`): a bulk action or a
rule applied to them. A job takes `BATCH` documents, one after the other, and hands the worker back;
the next job continues. A service gives what is done to one document (`step`)."""

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol
from uuid import UUID

from lekto.core.domain.errors import ConcurrencyError
from lekto.core.domain.jobs import Job, payload_id
from lekto.core.domain.progress import Progress
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, LEASE, JobRunner, reason_of

log = logging.getLogger(__name__)

BATCH = 25
"""Documents per job; the next job continues."""
STOPPED_BY_ERROR = "stopped by an internal error"
"""Why work ended whose job an unexpected error stopped."""


class Stored[Id: UUID, Of: Progress](Protocol):
    """Where the work is kept."""

    async def get(self, id: Id, /) -> Of: ...

    async def find(self, id: Id, /) -> Of | None: ...

    async def update(self, work: Of, /) -> None: ...


class ProgressJobs[Id: UUID, Of: Progress]:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        *,
        kind: str,
        key: str,
        id: Callable[[UUID], Id],
        stored: Callable[[UnitOfWork], Stored[Id, Of]],
        step: Callable[[Id, Of], Awaitable[bool]],
    ) -> None:
        """`kind`: of the jobs, `key`: of the work's `id` in their payload; `stored`: where the
        work is kept. `step`: does what is to be done to the next document of the work and records
        it; True if the work ended with it."""
        self._uow = uow
        self._clock = clock
        self._kind = kind
        self._key = key
        self._id = id
        self._stored = stored
        self._step = step
        self._jobs = JobRunner(uow, clock)

    async def enqueue(self, uow: UnitOfWork, id: Id) -> None:
        """Queue the next job of the work, due now."""
        await uow.jobs.enqueue(
            self._kind,
            {self._key: str(id)},
            run_at=self._clock.now(),
            dedup_key=f"{self._kind}:{id}",
        )

    async def run_next(self, kinds: Sequence[str]) -> bool:
        """Claim and run a due job. Returns False if none was due."""
        return await self._jobs.run_next(kinds, LEASE, self._attempt)

    async def next_document(self, id: Id) -> bool:
        """Do the next document of the work; True if it is finished."""
        async with self._uow() as uow:
            work = await self._stored(uow).find(id)
        if work is None or work.finished:
            return True
        if not work.remaining:
            await self.finish(id)
            return True
        return await self._step(id, work)

    async def finish(self, id: Id, error: str | None = None) -> None:
        """End the work: done, or stopped by `error`."""
        async with self._uow() as uow:
            await self._end(uow, id, error)
            await uow.commit()

    async def _end(self, uow: UnitOfWork, id: Id, error: str | None) -> None:
        work = await self._stored(uow).find(id)
        if work is not None and not work.finished:
            work.finish(self._clock.now(), error=error)
            await self._stored(uow).update(work)

    async def _attempt(self, job: Job) -> None:
        try:
            id = self._id(payload_id(job.payload, self._key))
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        try:
            await self._run(job, id)
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            if isinstance(error, ConcurrencyError) and job.tries < CONFLICT_ATTEMPTS:
                # Tried again, as a deadlock.
                await self._jobs.again(job, reason_of(error), self._clock.now())
                return
            log.exception(
                "work through documents failed", extra={"job_id": str(job.id), "kind": job.kind}
            )
            # The admins are told, as of every job given up.
            await self._jobs.end(
                job,
                error=reason_of(error),
                also=lambda uow: self._end(uow, id, STOPPED_BY_ERROR),
            )

    async def _run(self, job: Job, id: Id) -> None:
        for _ in range(BATCH):
            if await self.next_document(id):
                await self._jobs.end(job)
                return
        await self._jobs.end(job, also=lambda uow: self.enqueue(uow, id))
