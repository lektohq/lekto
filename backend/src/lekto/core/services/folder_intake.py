"""Reading intake folders: a job per folder that lists its files, takes those that stand still and
plans the next run (`.knowledge/plans/intake-folder.md`).

Each folder has one job (`scan_key`): it runs, then queues the next after the folder's interval;
"Jetzt einlesen" brings the waiting one forward (`IntakeFolderService.scan_now`). A run lists the
folder's files (with its subfolders where it reads them; hidden and temporary files and the folder's
own targets left out). A file seen the first time, or changed since, is noted (`FolderSighting`) and
looked at again once `STABLE_AFTER` has passed: the next run comes then, not only after the
interval. A file that stands still is taken, at most `MAX_PER_RUN` a run; with more, the next run
comes at once.

What a file brings in, the first folder rule that matches decides, else the folder's fallback:
nothing (the file stays and is asked again at every run), or everything for one person into their
personal space. A file becomes a document through `PipelineService.receive` with the channel
`folder`, its origin kept beside it; one Lekto has already counts as known. Then it is deleted or
moved, as the folder says; a file Lekto cannot take (too large, of a type it does not read, not
readable) is moved to the folder's `failed_to`. A file that could not be deleted or moved is tried
again at the next run. A failure of the folder (missing, not readable) ends the run and shows at the
folder; who holds `manage:intake` hears of it once, of every file Lekto could not take, and of every
file it could not delete or move the first time it failed (`after_failed_at`), not at each run that
tries again."""

import asyncio
import logging
import tempfile
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import UUID

from lekto.core.domain import media_types
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import DomainError, DuplicateDocumentError
from lekto.core.domain.events import IntakeFolderScanned
from lekto.core.domain.folder_intake import (
    MAX_PER_RUN,
    STABLE_AFTER,
    FileAfter,
    FolderDecision,
    FolderFacts,
    FolderFile,
    FolderOrigin,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
    file_type,
    record_id,
)
from lekto.core.domain.folder_rules import FolderRule, first_match, unfit
from lekto.core.domain.ids import DocumentId, IntakeFolderId, new_id
from lekto.core.domain.intake import Fallback, megabytes
from lekto.core.domain.intake_folders import AfterTaking, IntakeFolder, IntakeFolderStatus
from lekto.core.domain.jobs import Job
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.ports.clock import Clock
from lekto.core.ports.folder_files import FolderFiles, FolderFilesError
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, readable_document
from lekto.core.services._jobs import JobRunner, retrying
from lekto.core.services._path_patterns import folder_facts
from lekto.core.services._push_queue import holders, queue_push
from lekto.core.services.pipeline import IncomingFile, PipelineService

log = logging.getLogger(__name__)

SCAN_JOB = "folder.scan"
"""Job kind of a folder's run; payload: `scan_payload`."""
LEASE = timedelta(minutes=30)
STORE_ATTEMPTS = 5


def scan_payload(id: IntakeFolderId) -> JsonObject:
    """The payload of a `SCAN_JOB`."""
    return {"folder_id": str(id)}


def payload_scan(payload: JsonObject) -> IntakeFolderId:
    """The folder of a `scan_payload`; KeyError or ValueError for a payload that is none."""
    return IntakeFolderId(UUID(str(payload["folder_id"])))


def scan_key(id: IntakeFolderId) -> str:
    """The dedup key of a folder's one job."""
    return f"folder:{id}"


async def schedule_scan(uow: UnitOfWork, folder: IntakeFolder, run_at: datetime) -> None:
    """Queue the folder's run at `run_at`, or bring the queued one forward to it."""
    if not await uow.jobs.hasten(scan_key(folder.id), run_at=run_at):
        await uow.jobs.enqueue(
            SCAN_JOB, scan_payload(folder.id), run_at=run_at, dedup_key=scan_key(folder.id)
        )


async def folder_rule_unfit(uow: UnitOfWork, rule: FolderRule) -> ReasonCode | None:
    """Why the rule cannot take a file (`folder_rules.unfit`), with what it names loaded."""
    person = await uow.users.find(rule.user_id)
    space = None if rule.space_id is None else await uow.spaces.find(rule.space_id)
    return unfit(rule, person, space)


@dataclass
class _Count:
    files: int = 0  # files taken in: made a document, or one Lekto had
    documents: int = 0  # documents made
    looked: int = 0  # files looked at: taken, failed, or left for a rule
    more: bool = False  # files were left for the next run
    soon: bool = False  # files seen that do not stand still yet
    file_failed: Reason | None = None  # the latest file not taken, deleted or moved
    failed_file: str = ""  # its name

    @property
    def room(self) -> bool:
        return self.looked < MAX_PER_RUN

    def failed(self, reason: Reason, file: str) -> None:
        self.file_failed, self.failed_file = reason, file


@dataclass
class _Rules:
    """A folder's rules as a run asks them: a rule paused on the way is asked no more."""

    rules: list[FolderRule]


class FolderIntakeService:
    job_kinds = (SCAN_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        files: FolderFiles,
        pipeline: PipelineService,
        *,
        patterns: PatternMatcher,
        max_file: int,
    ) -> None:
        """`patterns`: runs the patterns of the rules (`_path_patterns`). `max_file`: the
        largest file taken, as an upload (`LEKTO_API_MAX_UPLOAD_SIZE`)."""
        self._uow = uow
        self._clock = clock
        self._files = files
        self._pipeline = pipeline
        self._patterns = patterns
        self._max_file = max_file
        self._jobs = JobRunner(uow, clock)

    async def schedule(self) -> None:
        """Make sure every enabled folder has its job (at the worker's start)."""
        async with self._uow() as uow:
            for folder in await uow.intake_folders.list_all():
                if folder.enabled and not await uow.jobs.hasten(
                    scan_key(folder.id), run_at=self._clock.now() + folder.interval
                ):
                    await schedule_scan(uow, folder, self._clock.now())
            await uow.commit()

    async def origin(self, actor: Actor, id: DocumentId) -> FolderOrigin | None:
        """Where the document came from if a folder brought it. NotFoundError if the caller
        does not read the document."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            await readable_document(uow, user, id, with_trash=True)
            return await uow.folder_origins.find(id)

    async def run_next_job(self) -> bool:
        return await self._jobs.run_next(self.job_kinds, LEASE, self._run)

    async def _run(self, job: Job) -> None:
        try:
            id = payload_scan(job.payload)
        except (KeyError, ValueError) as invalid:
            await self._jobs.invalid(job, invalid)
            return
        async with self._uow() as uow:
            folder = await uow.intake_folders.find(id)
        if folder is None or not folder.enabled:
            await self._jobs.end(job)  # deleted or paused: no next run until it is enabled
            return
        started = self._clock.now()
        count = _Count()
        error: Reason | None = None
        try:
            await self._scan(folder, count)
        except FolderFilesError as failure:
            error = failure.reason
        except Exception:
            # Anything else (the database gone for a moment, a bug): the run ends with the error
            # at the folder, and the next one, at its time, tries the same files again.
            # Stopping the worker (`CancelledError`) is no `Exception` and goes through.
            log.exception("reading a folder broke", extra={"folder_id": str(id)})
            error = because(ReasonCode.FOLDER_SCAN_FAILED)
        if error is not None:
            log.info("reading a folder failed", extra={"folder_id": str(id), "reason": error.text})
        await self._finish(job, id, started, count, error)

    async def _finish(
        self,
        job: Job,
        id: IntakeFolderId,
        started: datetime,
        count: _Count,
        error: Reason | None,
    ) -> None:
        """Record what the run found at the folder, end the job and queue the next one."""

        async def store() -> None:
            now = self._clock.now()
            async with self._uow() as uow:
                folder = await uow.intake_folders.find(id)
                if folder is not None:
                    status = folder.status
                    folder.record(
                        IntakeFolderStatus(
                            last_attempt_at=started,
                            last_success_at=status.last_success_at if error else started,
                            error=error,
                            files=status.files + count.files,
                            documents=status.documents + count.documents,
                            file_failed_at=(
                                started if count.file_failed else status.file_failed_at
                            ),
                            file_failed=count.file_failed or status.file_failed,
                        )
                    )
                    await uow.intake_folders.update(folder)
                    # Failing now, after it worked: who holds `manage:intake` hears of it once, not
                    # at every run that fails again. A file it could not take they hear of at each
                    # run, one it could not delete or move only the first time (`_after`).
                    if (error is not None and status.error is None) or count.file_failed:
                        await queue_push(
                            uow,
                            now,
                            await holders(uow, PushKind.FOLDER_FAILED),
                            PushKind.FOLDER_FAILED,
                            {
                                "folder_id": str(folder.id),
                                "name": folder.name,
                                "file": "" if error is not None else count.failed_file,
                            },
                        )
                    await uow.outbox.add(
                        [
                            IntakeFolderScanned(
                                occurred_at=now, folder_id=folder.id, files=count.files
                            )
                        ]
                    )
                await uow.jobs.complete(
                    job, now=now, result={"files": count.files, "documents": count.documents}
                )
                if folder is not None and folder.enabled:
                    await schedule_scan(uow, folder, self._next(folder, count, error, now))
                await uow.commit()

        await self._jobs.storing(job, store)

    @staticmethod
    def _next(folder: IntakeFolder, count: _Count, error: Reason | None, now: datetime) -> datetime:
        """At once with files left over; once a file seen stands still long enough; else after
        the interval."""
        if error is not None:
            return now + folder.interval
        if count.more:
            return now
        if count.soon:
            return now + min(STABLE_AFTER, folder.interval)
        return now + folder.interval

    async def _scan(self, folder: IntakeFolder, count: _Count) -> None:
        listed = await self._files.files(
            PurePosixPath(folder.path), recursive=folder.recursive, left_out=folder.left_out
        )
        now = self._clock.now()
        by_id = {record_id(folder.id, file): file for file in listed}
        async with self._uow() as uow:
            present = await uow.folder_records.present(folder.id)
            seen = {item.path: item for item in await uow.folder_sightings.of_folder(folder.id)}
            rules = _Rules(await uow.folder_rules.of_folder(folder.id))
        # Files with a record that lie in the folder still: one gone is noted so; one that should
        # have left is deleted or moved again; one waiting is asked again below.
        recorded: set[UUID] = set()
        waiting: list[FolderRecord] = []
        for record in present:
            if record.id not in by_id:
                await self._put(replace(record, gone_at=now))
                continue
            recorded.add(record.id)
            if record.leaving:
                await self._after(folder, record, count)
            elif record.waiting:
                waiting.append(record)
        # Files without one: taken once they stand still.
        sightings: list[FolderSighting] = []
        for id, file in by_id.items():
            if id in recorded:
                continue
            sighting = seen.get(file.path)
            if sighting is None or (sighting.size, sighting.modified_at) != (
                file.size,
                file.modified_at,
            ):
                sighting = FolderSighting(
                    path=file.path, size=file.size, modified_at=file.modified_at, seen_at=now
                )
            if not sighting.stands_still(file, now):
                sightings.append(sighting)
                count.soon = True
            elif not count.room:
                sightings.append(sighting)
                count.more = True
            else:
                await self._new(folder, file, rules, count)
        for record in waiting:
            if not count.room:
                count.more = True
                break
            decision = await self._decide(folder, record.facts, rules)
            if decision is not None:
                # A rule switched on since, or the fallback changed, takes it now.
                count.looked += 1
                await self._take(folder, record, decision, count)
        async with self._uow() as uow:
            await uow.folder_sightings.replace(folder.id, sightings)
            await uow.commit()

    async def _new(
        self, folder: IntakeFolder, file: FolderFile, rules: _Rules, count: _Count
    ) -> None:
        """Look at a file that stands still: take it, leave it for a rule, or move it to the
        failed ones."""
        count.looked += 1
        now = self._clock.now()
        record = FolderRecord(
            id=record_id(folder.id, file),
            folder_id=folder.id,
            path=file.path,
            size=file.size,
            modified_at=file.modified_at,
            file_type=None,
            outcome=FolderOutcome.FAILED,
            read_at=now,
        )
        if file.size > self._max_file:
            reason = because(
                ReasonCode.FOLDER_FILE_TOO_LARGE,
                size=megabytes(file.size),
                max=megabytes(self._max_file),
            )
            await self._failed(folder, replace(record, reason=reason), count)
            return
        try:
            head = await self._files.head(
                PurePosixPath(folder.path), file.path, media_types.SNIFF_SIZE
            )
            media_types.of_upload(head)
        except FolderFilesError as error:
            if error.reason.code is not ReasonCode.FOLDER_FILE_GONE:
                await self._failed(folder, replace(record, reason=error.reason), count)
            return  # gone meanwhile: looked at anew if it comes back
        except DomainError as error:  # empty, or of a type Lekto does not read
            await self._failed(folder, replace(record, reason=error.reason), count)
            return
        record = replace(record, file_type=file_type(head))
        decision = await self._decide(folder, record.facts, rules)
        if decision is None:
            await self._put(replace(record, outcome=FolderOutcome.NO_RULE))
            return
        await self._take(folder, record, decision, count)

    async def _take(
        self,
        folder: IntakeFolder,
        record: FolderRecord,
        decision: FolderDecision,
        count: _Count,
    ) -> None:
        """Make the document of the file and send the file where it goes after."""
        decided = replace(
            record,
            rule=decision.rule,
            rule_id=decision.rule_id,
            decided_at=self._clock.now(),
        )
        try:
            document, new = await self._receive(folder, decided, decision)
        except FolderFilesError as error:
            if error.reason.code is ReasonCode.FOLDER_FILE_GONE:
                if record.waiting:
                    await self._put(replace(record, gone_at=self._clock.now()))
                return
            await self._failed(folder, replace(decided, reason=error.reason), count)
            return
        except DomainError as error:
            log.warning(
                "a file could not be taken",
                extra={"folder_id": str(folder.id), "reason": error.reason.text},
            )
            await self._failed(folder, replace(decided, reason=error.reason), count)
            return
        count.files += 1
        if new:
            count.documents += 1
        taken = replace(
            decided,
            outcome=FolderOutcome.TAKEN if new else FolderOutcome.KNOWN,
            reason=None,
            document_id=document,
        )
        await self._put(taken)
        await self._after(folder, taken, count)

    async def _receive(
        self, folder: IntakeFolder, record: FolderRecord, decision: FolderDecision
    ) -> tuple[DocumentId | None, bool]:
        """The document made of the file, and whether it is new; for a file Lekto has already
        the one the person reads (None where they read it not). A new document gets its origin
        in the transaction that creates it. A document a run interrupted before it kept the
        record made counts as made."""
        origin = FolderOrigin(
            document_id=DocumentId(new_id()),
            record_id=record.id,
            folder_id=folder.id,
            folder=folder.name,
            rule=decision.rule,
            path=record.path,
            read_at=record.read_at,
        )

        async def keep_origin(uow: UnitOfWork, document: Document) -> None:
            await uow.folder_origins.add(replace(origin, document_id=document.id))

        with tempfile.TemporaryDirectory(prefix="lekto-folder-") as temporary:
            path = Path(temporary) / "file"
            await self._files.copy(PurePosixPath(folder.path), record.path, path)
            file = await asyncio.to_thread(IncomingFile.of, path)
            try:
                document = await self._pipeline.receive(
                    Actor(decision.user_id),
                    file,
                    filename=record.filename,
                    space=decision.space_id,
                    channel=Channel.FOLDER,
                    also=keep_origin,
                )
            except DuplicateDocumentError as duplicate:
                if duplicate.existing is None:
                    return None, False
                existing = DocumentId(duplicate.existing)
                async with self._uow() as uow:
                    made = await uow.folder_origins.find(existing)
                return existing, made is not None and made.record_id == record.id
        return document.id, True

    async def _failed(self, folder: IntakeFolder, record: FolderRecord, count: _Count) -> None:
        """A file Lekto could not take: noted at the folder, and moved to the failed ones."""
        assert record.reason is not None
        log.info(
            "a file could not be taken",
            extra={"folder_id": str(folder.id), "reason": record.reason.text},
        )
        count.failed(
            because(ReasonCode.FOLDER_FILE_FAILED, file=record.filename, detail=record.reason.text),
            record.filename,
        )
        failed = replace(record, outcome=FolderOutcome.FAILED)
        await self._put(failed)
        await self._after(folder, failed, count)

    async def _after(self, folder: IntakeFolder, record: FolderRecord, count: _Count) -> None:
        """Delete the file or move it, as the folder says; a failed one to `failed_to`. What
        goes wrong the first time is noted at the folder and at the record (`after_failed_at`);
        the next runs try again without a word. A file gone counts as gone."""
        root = PurePosixPath(folder.path)
        try:
            if record.outcome is not FolderOutcome.FAILED and folder.after is AfterTaking.DELETE:
                await self._files.delete(root, record.path)
                done = replace(record, after=FileAfter.DELETED)
            else:
                to = folder.failed_to if record.outcome is FolderOutcome.FAILED else folder.move_to
                moved = await self._files.move(root, record.path, folder.target(to))
                shown = moved.relative_to(root) if moved.is_relative_to(root) else moved
                done = replace(record, after=FileAfter.MOVED, moved_to=shown.as_posix())
        except FolderFilesError as error:
            if error.reason.code is ReasonCode.FOLDER_FILE_GONE:
                await self._put(replace(record, gone_at=self._clock.now()))
                return
            log.warning(
                "a file could not be deleted or moved",
                extra={"folder_id": str(folder.id), "reason": error.reason.text},
            )
            if record.after_failed_at is None:
                count.failed(
                    because(
                        ReasonCode.FOLDER_AFTER_FAILED,
                        file=record.filename,
                        detail=error.reason.text,
                    ),
                    record.filename,
                )
                await self._put(replace(record, after_failed_at=self._clock.now()))
            return
        await self._put(done)

    async def _decide(
        self, folder: IntakeFolder, facts: FolderFacts, rules: _Rules
    ) -> FolderDecision | None:
        """The first of the folder's rules that matches, else the folder's fallback; None for
        nothing. A rule whose person or space is gone or out of reach is paused with the reason,
        and the next one asked."""
        facts = await folder_facts(self._patterns, rules.rules, facts)
        while (rule := first_match(rules.rules, facts)) is not None:
            async with self._uow() as uow:
                code = await folder_rule_unfit(uow, rule)
            if code is None:
                return rule.decision()
            await self._pause(rule, because(code))
            rules.rules = [item for item in rules.rules if item.id != rule.id]
        if folder.fallback is not Fallback.EVERYTHING or folder.fallback_user_id is None:
            return None
        async with self._uow() as uow:
            person = await uow.users.find(folder.fallback_user_id)
        if person is None or not person.active:
            return None
        return FolderDecision(user_id=person.id)

    async def _pause(self, rule: FolderRule, reason: Reason) -> None:
        async def store() -> None:
            async with self._uow() as uow:
                current = await uow.folder_rules.find(rule.id)
                if current is not None and current.enabled:
                    current.pause(reason, now=self._clock.now())
                    await uow.folder_rules.update(current)
                    await uow.commit()

        log.info("a folder rule paused", extra={"rule_id": str(rule.id), "reason": reason.text})
        await retrying(store, attempts=STORE_ATTEMPTS, backoff=True)

    async def _put(self, record: FolderRecord) -> None:
        async with self._uow() as uow:
            await uow.folder_records.put(record)
            await uow.commit()
