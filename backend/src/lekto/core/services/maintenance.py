"""Housekeeping as jobs.

- The recurring cleanup removes finished jobs, delivered events, ended sessions, stale counts
  of failed sign-ins, old webhook deliveries, the previous secrets of webhooks whose grace
  period is over, what only the inbox's done needs once it is older than `DONE_PERIOD`, and the
  records of an intake folder beyond its latest (`folder_intake.KEPT_RECORDS`), and the marks
  of the rules by date before the window of the next run (`rules.dates`).
- The cleanup deletes for good what lay in the trash for its time (`TrashService.purge_due`).
- `documents.remove_files`, queued with the deletion of a document, removes its derivatives
  and its original, unless another document (of any owner) has the same file. Deleting the
  original and storing it for a new upload lock the original's key (`UnitOfWork.lock`), so an
  upload of the same file at that moment never ends up without its original.

The cleanup is a job in the job queue under a fixed dedup key, so with several workers only one
of them runs it at a time. After each run it schedules the next one, in the same transaction
that completes the current run.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-pipeline.md`.
"""

import logging
from datetime import datetime, timedelta

from lekto.core.domain import folder_intake
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identity import ACCOUNT_THROTTLE, SOURCE_THROTTLE
from lekto.core.domain.inbox import DONE_PERIOD
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.mail_intake import KEPT_RECORDS
from lekto.core.ports.clock import Clock
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.object_store import ObjectStore
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._jobs import LEASE, JobRunner
from lekto.core.services.objects import (
    REMOVE_FILES_JOB,
    RemoveFiles,
    derivative_keys,
    remove_unnamed,
)
from lekto.core.services.trash import TrashService

log = logging.getLogger(__name__)

CLEANUP_JOB = "maintenance.cleanup"
# Removing the files of a deleted document: five attempts, waiting a minute, doubling.
_REMOVE_RETRY = RetryPolicy(max_attempts=5, delay=timedelta(minutes=1))

# Failed sign-ins older than this count no more (see the throttle windows).
_FAILURE_RETENTION = max(ACCOUNT_THROTTLE.window, SOURCE_THROTTLE.window)


class MaintenanceService:
    job_kinds = (
        CLEANUP_JOB,
        REMOVE_FILES_JOB,
    )
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        event_bus: EventBus,
        *,
        interval: timedelta,
        retention: timedelta,
        session_idle: timedelta,
        object_store: ObjectStore | None = None,
        trash: TrashService | None = None,
    ) -> None:
        """Every `interval`, remove finished jobs, delivered events, webhook deliveries and
        ended tasks older than `retention`, sessions that expired or were idle for
        `session_idle`, and counts of failed sign-ins that no longer matter; with `trash`,
        delete for good what lay there for its time (`TrashService.purge_due`)."""
        self._uow = uow
        self._clock = clock
        self._bus = event_bus
        self._interval = interval
        self._retention = retention
        self._session_idle = session_idle
        self._store = object_store
        self._trash = trash
        self._jobs = JobRunner(uow, clock)

    @property
    def interval(self) -> timedelta:
        """The time between two cleanups."""
        return self._interval

    @property
    def retention(self) -> timedelta:
        """How long finished jobs and delivered events are kept."""
        return self._retention

    async def schedule(self) -> None:
        """Make sure a cleanup is queued; due at once unless one is queued already."""
        async with self._uow() as uow:
            await uow.jobs.enqueue(CLEANUP_JOB, {}, run_at=self._clock.now(), dedup_key=CLEANUP_JOB)
            await uow.commit()

    async def run_next_job(self) -> bool:
        """Run a due housekeeping job. Returns False if none was due."""
        return await self._jobs.run_next(self.job_kinds, LEASE, self._run)

    async def _run(self, job: Job) -> None:
        if job.kind == REMOVE_FILES_JOB:
            await self._remove_files(job)
        else:
            await self._cleanup(job)

    async def _remove_files(self, job: Job) -> None:
        try:
            files = RemoveFiles.from_json(job.payload)
        except (KeyError, ValueError, ValidationError) as error:
            await self._jobs.invalid(job, error)
            return
        assert self._store is not None, "removing files needs the object store"
        document, pages = files.document_id, files.page_count
        try:
            for key in derivative_keys(document, pages):
                await self._store.delete(key)
            # Another document may have come in with the same file meanwhile: it stays. A retry
            # after a failure deletes what is left.
            kept = await remove_unnamed(self._uow, self._store, files.originals)
            async with self._uow() as uow:
                await uow.jobs.complete(job, now=self._clock.now())
                await uow.commit()
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            log.warning(
                "removing files failed", extra={"document_id": str(document)}, exc_info=True
            )
            run_at = _REMOVE_RETRY.next_run(job.tries, self._clock.now())
            await self._jobs.again(job, repr(error), run_at)
            return
        log.info(
            "files of a deleted document removed",
            extra={
                "document_id": str(document),
                "originals_removed": len(files.originals) - len(kept),
                "originals_kept": len(kept),
            },
        )

    async def _cleanup(self, job: Job) -> None:
        now = self._clock.now()
        before = now - self._retention
        next_run = now + self._interval
        try:
            events = await self._bus.purge(before=before)
            # In transactions of its own: after a failure, the next run goes on from there.
            purged = 0 if self._trash is None else await self._trash.purge_due(now)
            async with self._uow() as uow:
                jobs = await uow.jobs.purge(before=before)
                sessions = await uow.sessions.purge(now=now, idle_before=now - self._session_idle)
                failures = await uow.login_failures.purge(before=now - _FAILURE_RETENTION)
                devices = await uow.known_devices.purge(now=now)
                deliveries = await uow.webhooks.purge_deliveries(before=before)
                tasks = await uow.tasks.purge(before=before)
                secrets = await _drop_expired_secrets(uow, now)
                inbox = await uow.inbox.purge(before=now - DONE_PERIOD)
                mails = await _forget_old_mails(uow, now)
                files = await _prune_folder_records(uow)
                marks = await _purge_date_marks(uow)
                await uow.jobs.complete(job, now=now)
                await uow.jobs.enqueue(CLEANUP_JOB, {}, run_at=next_run, dedup_key=CLEANUP_JOB)
                await uow.commit()
        except Exception as error:
            if await self._jobs.claim_lost(job, error):
                return
            log.exception("cleanup failed")
            await self._jobs.again(job, repr(error), next_run)
            return
        log.info(
            "cleanup done",
            extra={
                "jobs_removed": jobs,
                "events_removed": events,
                "sessions_removed": sessions,
                "login_failures_removed": failures,
                "known_devices_removed": devices,
                "webhook_deliveries_removed": deliveries,
                "tasks_removed": tasks,
                "webhook_secrets_dropped": secrets,
                "inbox_marks_removed": inbox,
                "mail_records_forgotten": mails,
                "folder_records_removed": files,
                "date_marks_removed": marks,
                "trashed_documents_purged": purged,
            },
        )


async def _forget_old_mails(uow: UnitOfWork, now: datetime) -> int:
    """A mailbox's records beyond its latest `KEPT_RECORDS` let go of what the mail's head said;
    the rows stay."""
    forgotten = 0
    for mailbox in await uow.mailboxes.list_all():
        forgotten += await uow.mail_records.forget_beyond(mailbox.id, keep=KEPT_RECORDS, now=now)
    return forgotten


async def _prune_folder_records(uow: UnitOfWork) -> int:
    """A folder's records beyond its latest `KEPT_RECORDS` go, but none of a file that lies in
    it still."""
    removed = 0
    for folder in await uow.intake_folders.list_all():
        removed += await uow.folder_records.prune(folder.id, keep=folder_intake.KEPT_RECORDS)
    return removed


async def _purge_date_marks(uow: UnitOfWork) -> int:
    """The marks of the rules by date before the day of the last run: no run looks back that
    far (`rules.dates`); pending ones stay."""
    last = await uow.instance.date_run()
    return 0 if last is None else await uow.rules.purge_date_marks(before=last.day)


async def _drop_expired_secrets(uow: UnitOfWork, now: datetime) -> int:
    """A renewed webhook secret's predecessor signs until the grace period ends; after that it
    is removed from the database. Every webhook is read."""
    dropped = 0
    for webhook in await uow.webhooks.list_all():
        if webhook.drop_expired_secret(now):
            webhook.updated_at = now
            await uow.webhooks.update(webhook)
            dropped += 1
    return dropped
