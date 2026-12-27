"""Reading the fields that came with another type of a done document.

A person gives a done document another type, or the type they proposed for it is created
(`services.proposals`): a job (`_filling.queue_filling`) reads the fields of the new type the
old one had not, beside processing, with the checks of the fields node (`FieldReader`). The
document stays as it is meanwhile. Only empty fields are filled; what a person entered or
emptied since the change stays theirs, and what is read is nobody's decision.

What is sure is set, and the change rules run on it (`ChangeRules.after_filling`), with the
type's title pattern. If something is unsure, the document turns yellow with it
(`Document.fields_filled`); its rules run once a person confirmed it.

Nothing is read without a language model, where a webhook serves as the model call, or in a
document taken over from another system. If reading fails for good, the fields stay empty and
the log says why.

Why it is built so: `.knowledge/architecture/fields-of-another-type.md`.
"""

import copy
import logging
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import field_key
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import FieldId
from lekto.core.domain.imports import imported_with
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.pipeline import (
    TRIGGER,
    TRIGGER_TYPE,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.template_fields import Cause, Computed
from lekto.core.ports.clock import Clock
from lekto.core.ports.templates import TemplateRenderer
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import checked_changes, field_definitions
from lekto.core.services._filling import FILL_JOB, FillJob
from lekto.core.services._intake import log_run
from lekto.core.services._jobs import LEASE, RETRY, JobRunner
from lekto.core.services._template_fields import compute_document, log_computed
from lekto.core.services.relating import queue_relate, relates_between
from lekto.core.services.retention import retain
from lekto.core.services.rules.changes import ChangeRules
from lekto.core.services.rules.running import Prepared, decided_after

log = logging.getLogger(__name__)

PROCESSED_DELAY = timedelta(minutes=1)
"""How long a document in processing is left alone before the job looks again."""


class ReadFields(Protocol):
    """What was read of the fields: the result with their checks, and the values that are
    sure."""

    @property
    def result(self) -> NodeResult: ...

    @property
    def values(self) -> Mapping[FieldId, Any]: ...

    def only(self, fields: Collection[FieldId]) -> ReadFields | None:
        """What was read of `fields`; None if nothing was."""
        ...


class FieldReader(Protocol):
    """Reads single fields of a document (`classification.nodes.FieldsNode`)."""

    async def fill(
        self, document: Document, fields: Collection[FieldId]
    ) -> NodeResult | ReadFields | None:
        """What was read, or why reading failed; None where nothing reads them."""
        ...


class FillingService:
    job_kinds = (FILL_JOB,)
    """The kinds of jobs `run_next_job` runs."""

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        reader: FieldReader,
        rules: ChangeRules,
        templates: TemplateRenderer,
        *,
        pipeline_version: str,
        zone: ZoneInfo,
        retry: RetryPolicy = RETRY,
        lease: timedelta = LEASE,
    ) -> None:
        """`retry`: how a reading that failed runs again; `lease`: longer than one may take;
        `zone` (`TZ`): in which days are counted."""
        self._uow = uow
        self._clock = clock
        self._reader = reader
        self._rules = rules
        self._templates = templates
        self._version = pipeline_version
        self._zone = zone
        self._retry = retry
        self._lease = lease
        self._jobs = JobRunner(uow, clock)

    async def run_next_job(self) -> bool:
        """Run the most overdue job of `job_kinds`; False if none was due."""
        return await self._jobs.run_next(self.job_kinds, self._lease, self._run)

    async def _run(self, job: Job) -> None:
        try:
            target = FillJob.from_json(job.payload)
        except (KeyError, TypeError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        started = self._clock.now()
        async with self._uow() as uow:
            document = await uow.documents.find(target.document_id)
            entries = [] if document is None else await uow.processing_log.list_for(document.id)
            definitions = await field_definitions(uow)
        if document is not None and document.processing.status is ProcessingStatus.PROCESSING:
            await self._later(job, target)
            return
        if document is None or imported_with(entries) is not None:
            await self._jobs.end(job)
            return
        wanted = _still_empty(document, entries, definitions, target)
        if not wanted:
            await self._jobs.end(job)
            return
        try:
            read = await self._reader.fill(document, wanted)
        except UnprocessableDocumentError as error:
            read = _failed(error.reason)
        except Exception as error:
            if self._retry.next_run(job.tries, self._clock.now()) is None:
                crashed = because(
                    ReasonCode.NODE_CRASHED, error=type(error).__name__, detail=str(error)
                )
                await self._log_failure(document, _failed(crashed), started)
            await self._jobs.failed(
                job,
                error,
                self._retry,
                "reading the fields of another type failed",
                document_id=str(document.id),
            )
            return
        if read is None:  # nothing reads them
            await self._jobs.end(job)
        elif isinstance(read, NodeResult):
            await self._log_failure(document, read, started)
            await self._jobs.end(job)
        else:
            await self._store(job, target, read, started)

    async def _later(self, job: Job, target: FillJob) -> None:
        """Look again once the document is out of processing."""

        async def queue(uow: UnitOfWork) -> None:
            await uow.jobs.enqueue(
                FILL_JOB, target.to_json(), run_at=self._clock.now() + PROCESSED_DELAY
            )

        await self._jobs.end(job, also=queue)

    async def _log_failure(self, document: Document, result: NodeResult, started: datetime) -> None:
        async with self._uow() as uow:
            if await uow.documents.find(document.id) is None:
                return
            await self._log(uow, document, result, started, self._clock.now())
            await uow.commit()

    async def _store(self, job: Job, target: FillJob, read: ReadFields, started: datetime) -> None:
        """Store what was read, on the document as it is now, again while it changes meanwhile;
        what no longer fits it is read anew (the job runs again)."""

        async def store() -> None:
            async with self._uow() as uow:
                document = await uow.documents.find(target.document_id)
                rules = [] if document is None else await self._rules.candidates(uow, document)
            prepared = Prepared()
            if document is not None:
                prepared = await self._rules.prepare(rules, document)
            async with self._uow() as uow:
                await self._apply(uow, target, read, prepared, started)
                await uow.jobs.complete(job, now=self._clock.now())
                await uow.commit()

        try:
            await self._jobs.storing(job, store)
        except Exception as error:
            await self._jobs.failed(
                job,
                error,
                self._retry,
                "storing the fields of another type failed",
                document_id=str(target.document_id),
            )

    async def _apply(
        self,
        uow: UnitOfWork,
        target: FillJob,
        read: ReadFields,
        prepared: Prepared,
        started: datetime,
    ) -> None:
        document = await uow.documents.find(target.document_id)
        if document is None:
            return
        now = self._clock.now()
        if document.processing.status is ProcessingStatus.PROCESSING:
            await uow.jobs.enqueue(FILL_JOB, target.to_json(), run_at=now + PROCESSED_DELAY)
            return
        definitions = await field_definitions(uow)
        entries = await uow.processing_log.list_for(document.id)
        kept = read.only(_still_empty(document, entries, definitions, target))
        if kept is None:
            return
        before = copy.deepcopy(document)
        changes = await checked_changes(uow, DocumentChanges(fields=kept.values), document)
        document.apply_changes(changes, definitions, now)
        document.fields_filled(kept.result, now)
        await self._log(uow, document, kept.result, started, now)
        # The rules see the template fields computed; what they change computes them again.
        computed = await self._compute(uow, document, definitions, now)
        if document.done:
            await self._rules.after_filling(
                uow,
                before=before,
                document=document,
                prepared=prepared,
                definitions=definitions,
                now=now,
            )
            computed = await self._compute(uow, document, definitions, now)
        await log_computed(
            uow,
            document,
            computed,
            before.fields,
            Cause.CHANGE,
            version=self._version,
            now=now,
            changed=[field_key(id) for id in kept.values],
        )
        await retain(uow, document, self._zone, now)
        await uow.documents.update(document)
        await uow.outbox.add(document.pull_events())
        if relates_between(before, document):
            await queue_relate(uow, document.id, now)
        log.info(
            "fields of another type read",
            extra={"document_id": str(document.id), "outcome": kept.result.outcome},
        )

    async def _compute(
        self,
        uow: UnitOfWork,
        document: Document,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
    ) -> Computed | None:
        return await compute_document(
            uow, self._templates, document, now, zone=self._zone, definitions=definitions
        )

    async def _log(
        self,
        uow: UnitOfWork,
        document: Document,
        result: NodeResult,
        started: datetime,
        now: datetime,
    ) -> None:
        await log_run(
            uow,
            document.id,
            Node.FIELDS,
            document.processing.run,
            result,
            version=self._version,
            started=started,
            now=now,
        )


def _still_empty(
    document: Document,
    entries: Sequence[NodeRun],
    definitions: Mapping[FieldId, FieldDefinition],
    target: FillJob,
) -> list[FieldId]:
    """The fields of the job that `document`, if it is done, still lacks: they are read by
    Lekto, apply to its type and have no value, and no person decided them since its type
    changed."""
    if not document.done:
        return []
    decided = decided_after(entries, target.since)
    return [
        id
        for id in target.fields
        if (item := definitions.get(id)) is not None
        and item.is_read
        and item.applies_to(document.document_type_id)
        and id not in document.fields
        and field_key(id) not in decided
    ]


def _failed(reason: Reason) -> NodeResult:
    """Why nothing was read, as the log keeps it."""
    return NodeResult(outcome=Outcome.FAILED, reasons=(reason,), input={TRIGGER: TRIGGER_TYPE})
