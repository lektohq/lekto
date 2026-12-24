"""Jobs beside processing: they change neither a document's nodes nor its lane, but one that
judges it again, which processes it anew from there (`PipelineService` queues them, the worker
runs them with the jobs of the nodes)."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import CONTACT, FieldCheck
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import InvalidTransitionError, UnprocessableDocumentError
from lekto.core.domain.events import DocumentUpdated
from lekto.core.domain.first_runs import FACTS
from lekto.core.domain.identifiers import Identifier
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId
from lekto.core.domain.jobs import Job, RetryPolicy
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import Lane, Node, NodeResult, NodeStatus, Outcome, ProcessingStatus
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._executors import NodeExecutor, failed
from lekto.core.services._intake import log_run, start_run
from lekto.core.services._jobs import STORE_ATTEMPTS, JobRunner, NodeJob, payload_document, retrying
from lekto.core.services._pages import document_pages
from lekto.core.services._rejudge import REJUDGE_JOB, RejudgeJob, names_it, rejudge_entry, shows
from lekto.core.services.inbox import open_nodes
from lekto.core.services.relating import RELATE_JOB, relate
from lekto.core.services.relations import RELATIONS_LOCK, relation_events

QUIET = "quiet"
"""Key of a relate job's payload: what it finds raises no events (the run over the stock)."""
REPARSE_JOB = "pipeline.reparse"
"""Job kind of reading a document's text again (`PipelineService.reparse`); payload: `NodeJob`
of the node `parse`."""
FACTS_JOB = "pipeline.facts"
"""Job kind of reading a document's facts outside processing (`read-facts`): the codes on its
pages and the identifiers it shows; payload: document id. Processing and log stay as they are."""
WAITING = DocumentFilter(lanes=frozenset({Lane.YELLOW, Lane.RED}), confirmed=False)
"""The documents that may wait for a person to decide what the judge proposed (`_rejudge`):
yellow or red, their metadata nobody's yet."""


def reparsable(document: Document, run: int) -> bool:
    """Whether the document's text can be read again in `run`: it is its current run, the text
    was read in it, and the document is not being processed."""
    processing = document.processing
    return (
        processing.run == run
        and processing.status is not ProcessingStatus.PROCESSING
        and processing.nodes[Node.PARSE].status is NodeStatus.DONE
    )


class AsideJobs:
    job_kinds = (REPARSE_JOB, FACTS_JOB, RELATE_JOB, REJUDGE_JOB)

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        jobs: JobRunner,
        retry: RetryPolicy,
        executors: Mapping[Node, NodeExecutor],
        *,
        facts: NodeExecutor | None,
        suggest_contact: float,
        pipeline_version: str,
        zone: ZoneInfo,
    ) -> None:
        """As `PipelineService` takes them; `executors`: what runs the nodes, looked up when a
        job runs."""
        self._uow = uow
        self._clock = clock
        self._jobs = jobs
        self._retry = retry
        self._executors = executors
        self._facts = facts
        self._suggest_contact = suggest_contact
        self._version = pipeline_version
        self._zone = zone

    @property
    def handlers(self) -> Mapping[str, Callable[[Job], Awaitable[None]]]:
        """What runs a job of each of `job_kinds`."""
        return {
            REPARSE_JOB: self._reparse,
            FACTS_JOB: self._read_facts,
            RELATE_JOB: self._relate,
            REJUDGE_JOB: self._rejudge,
        }

    async def _read_facts(self, job: Job) -> None:
        """Read a document's facts outside processing and keep what they apply (the
        identifiers it shows); the result itself is not recorded. An attempt that raises runs
        again later, like a node."""
        try:
            document_id = payload_document(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        async with self._uow() as uow:
            document = await uow.documents.find(document_id)
        if document is None or self._facts is None:
            await self._jobs.end(job)
            return
        try:
            outcome = await self._facts.run(document)
        except Exception as error:
            await self._failed(job, "reading the facts failed", document_id, error)
            return
        if isinstance(outcome, NodeResult):
            await self._jobs.end(job)
            return

        async def apply(uow: UnitOfWork) -> None:
            current = await uow.documents.find(document_id)
            if current is not None:
                now = self._clock.now()
                await outcome.apply(uow, current, now)
                # Its facts changed outside processing: the search index takes them in.
                updated = DocumentUpdated(document_id=document_id, occurred_at=now, fields=(FACTS,))
                await uow.outbox.add([updated])

        await self._jobs.end(job, also=apply)

    async def _relate(self, job: Job) -> None:
        """Find a document's relations outside processing (`relating.RELATE_JOB`); nothing is
        recorded in its log. An attempt that raises runs again later, like a node."""
        try:
            document_id = payload_document(job.payload)
        except (KeyError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return

        async def store() -> None:
            async with self._uow() as uow:
                await uow.lock(RELATIONS_LOCK)
                document = await uow.documents.find(document_id)
                now = self._clock.now()
                related = (
                    None if document is None else await relate(uow, document, now, zone=self._zone)
                )
                # The run over the stock (`relate`, `QUIET`) raises no events.
                if related is not None and job.payload.get(QUIET) is not True:
                    await uow.outbox.add(relation_events(related.changed, now))
                result: JsonObject = (
                    {}
                    if related is None
                    else {"relations": len(related.made), "dropped": len(related.dropped)}
                )
                await uow.jobs.complete(job, now=now, result=result)
                await uow.commit()

        # A conflict is a lost claim only if another worker owns the job now; else (a deadlock,
        # a row changed meanwhile) it is tried again.
        try:
            await self._jobs.storing(job, store)
        except Exception as error:
            await self._failed(job, "finding the relations failed", document_id, error)

    async def _rejudge(self, job: Job) -> None:
        """Judge again the documents waiting for a person whose open check proposed one of the
        job's names that its contact or type still carries, or whose open check of the contact
        stands beside a fact that is one of the job's identifiers the contact still has
        (`_rejudge.REJUDGE_JOB`), each in a transaction of its own; the job reports how many.
        One that is gone has nothing to judge again. An attempt that raises runs again later,
        like a node; what it judged again meanwhile is not waiting any more."""
        try:
            target = RejudgeJob.from_json(job.payload)
        except (KeyError, TypeError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        again = 0
        try:
            names, held = await self._carried(target)
            if names or held:
                async for page in document_pages(self._uow, WAITING):
                    showing = await self._showing(page, held)
                    for document in page:
                        if document.id == target.spared:
                            continue
                        shown = document.id in showing

                        def wanted(check: FieldCheck, shown: bool = shown) -> bool:
                            return check.field == target.field and (
                                shown
                                or names_it(check, names, suggest_contact=self._suggest_contact)
                            )

                        if await self._judge_again(document.id, target, wanted):
                            again += 1
        except Exception as error:
            await self._jobs.failed(
                job, error, self._retry, "judging again failed", id=str(target.id)
            )
            return
        await self._jobs.end(job, result={"judged_again": again})

    async def _carried(self, target: RejudgeJob) -> tuple[list[str], list[Identifier]]:
        """The job's names the contact or type of `target` still carries, and the job's
        identifiers the contact still has and that count; none if it is gone."""
        async with self._uow() as uow:
            if target.field == CONTACT:
                contact = await uow.contacts.find(ContactId(target.id))
                if contact is None:
                    return [], []
                return target.still(contact.names()), target.held(contact.identifiers)
            kind = await uow.document_types.find(DocumentTypeId(target.id))
            return ([] if kind is None else target.still([kind.name])), []

    async def _showing(
        self, page: Sequence[Document], held: Sequence[Identifier]
    ) -> set[DocumentId]:
        """The documents of `page` whose facts hold one of `held` (`_rejudge.shows`); all
        facts of the page at once."""
        if not held:
            return set()
        async with self._uow() as uow:
            facts = await uow.document_facts.of_documents([item.id for item in page])
        return {id for id, kept in facts.items() if shows(kept, held)}

    async def _judge_again(
        self, id: DocumentId, target: RejudgeJob, wanted: Callable[[FieldCheck], bool]
    ) -> bool:
        """Process the document again from the judge if it still waits for a person (its
        metadata nobody's, not being processed) and an open check of the judge is `wanted`
        (one that proposed a name now known, or that an identifier now known may decide);
        whether it was. The run begins with an entry that names `target`: it carries on the
        run before it (`_rejudge.rejudged`)."""

        async def attempt() -> bool:
            async with self._uow() as uow:
                document = await uow.documents.find(id)
                if document is None or document.confirmed_at is not None:
                    return False
                if document.processing.status not in (
                    ProcessingStatus.REVIEW,
                    ProcessingStatus.FAILED,
                ):
                    return False
                log = await uow.processing_log.list_for(id)
                if not any(
                    wanted(check)
                    for item in open_nodes(document, log)
                    if item.node is Node.JUDGE
                    for check in item.fields
                ):
                    return False
                now = self._clock.now()
                try:
                    document.reprocess_from(Node.JUDGE, now)
                except InvalidTransitionError:
                    return False
                run = document.processing.run
                entry = rejudge_entry(target)
                await log_run(
                    uow, id, Node.JUDGE, run, entry, version=self._version, started=now, now=now
                )
                await start_run(uow, document, now)
                await uow.commit()
                return True

        return await retrying(attempt, attempts=STORE_ATTEMPTS, backoff=True)

    async def _reparse(self, job: Job) -> None:
        """Read a document's text again (`PipelineService.reparse`) and record the reading beside
        processing. An attempt that raises runs again later, like a node; the reading of a
        document that was changed meanwhile is recorded again."""
        try:
            target = NodeJob.from_json(job.payload)
        except (KeyError, TypeError, ValueError) as error:
            await self._jobs.invalid(job, error)
            return
        document_id, run = target.document_id, target.run
        async with self._uow() as uow:
            document = await uow.documents.find(document_id)
        if document is None or not reparsable(document, run):
            await self._jobs.end(job)
            return
        started = self._clock.now()
        try:
            outcome = await self._executors[Node.PARSE].run(document)
        except UnprocessableDocumentError as error:
            outcome = failed(error.reason)
        except Exception as error:
            await self._failed(job, "reading the text again failed", document_id, error)
            return
        assert isinstance(outcome, NodeResult), "parsing applies nothing"
        result = replace(outcome, input={**outcome.input, "reparse": True})

        async def record() -> None:
            now = self._clock.now()
            async with self._uow() as uow:
                document = await uow.documents.find(document_id)
                if document is not None and reparsable(document, run):
                    document.text_read_again(run, result.outcome, now)
                    await uow.documents.update(document)
                    await log_run(
                        uow,
                        document.id,
                        Node.PARSE,
                        run,
                        result,
                        version=self._version,
                        started=started,
                        now=now,
                    )
                    await uow.outbox.add(document.pull_events())
                if result.outcome is Outcome.FAILED:
                    await uow.jobs.fail(job, now=now, error=result.reason or "failed")
                else:
                    await uow.jobs.complete(job, now=now)
                await uow.commit()

        await self._jobs.storing(job, record)

    async def _failed(
        self, job: Job, message: str, document_id: DocumentId, error: Exception
    ) -> None:
        """An attempt of a job beside processing (facts, reading again) raised: it runs again
        later, like a node, and is given up after as many attempts."""
        await self._jobs.failed(job, error, self._retry, message, document_id=str(document_id))
