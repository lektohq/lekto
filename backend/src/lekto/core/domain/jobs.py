"""Background jobs: retryable units of work, e.g. one pipeline node for one document."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from lekto.core.domain.ids import JobId
from lekto.core.domain.json_value import JsonObject


class JobKind(StrEnum):
    """What a job does. The service that runs a kind names it (`job_kinds`)."""

    PIPELINE_CATCH_UP = "pipeline.catch_up"
    PIPELINE_FACTS = "pipeline.facts"
    PIPELINE_NODE = "pipeline.node"
    PIPELINE_REJUDGE = "pipeline.rejudge"
    PIPELINE_RELATE = "pipeline.relate"
    PIPELINE_REPARSE = "pipeline.reparse"
    PROPOSALS_SETTLE = "proposals.settle"
    FIELDS_COMPUTE = "fields.compute"
    FIELDS_FILL = "fields.fill"
    FIELDS_FOLLOW = "fields.follow"
    FIELDS_RECOMPUTE = "fields.recompute"
    SEARCH_INDEX = "search.index"
    SEARCH_REBUILD = "search.rebuild"
    SEARCH_RECONCILE = "search.reconcile"
    SEARCH_REFRESH = "search.refresh"
    CLASSIFIER_CHECK = "classifier.check"
    CLASSIFIER_TRAIN = "classifier.train"
    CONTACTS_LOGO = "contacts.logo"
    WEBHOOKS_DELIVER = "webhooks.deliver"
    TAGS_NORMALISE = "tags.normalise"
    RULES_APPLY = "rules.apply"
    RULES_DATES = "rules.dates"
    RETENTION_COMPUTE = "retention.compute"
    RETENTION_SOURCE = "retention.source"
    MAINTENANCE_CLEANUP = "maintenance.cleanup"
    UPDATES_CHECK = "updates.check"
    DOCUMENTS_BULK = "documents.bulk"
    DOCUMENTS_REMOVE_FILES = "documents.remove_files"
    MAIL_FETCH = "mail.fetch"
    FOLDER_SCAN = "folder.scan"
    PUSH_SEND = "push.send"
    TASKS_EXPIRE = "tasks.expire"


class JobKey(StrEnum):
    """The keys under which a payload names what a job is about: the page of the jobs shows
    it."""

    DOCUMENT = "document_id"
    CONTACT = "contact_id"
    NODE = "node"


def payload_id(payload: JsonObject, key: str) -> UUID:
    """The id under `key` of a job's payload; KeyError or ValueError without one."""
    return UUID(str(payload[key]))


def optional_id(payload: JsonObject, key: str) -> UUID | None:
    """As `payload_id`; None for one that is not there."""
    return None if payload.get(key) is None else payload_id(payload, key)


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"  # claimed by a worker until `locked_until`
    DONE = "done"
    FAILED = "failed"  # given up

    @property
    def is_active(self) -> bool:
        return self in {JobStatus.QUEUED, JobStatus.RUNNING}


class JobState(StrEnum):
    """Where a job stands for the people looking at it: a queued job is due once its time has
    come, planned before (a repetition, a recurring job)."""

    RUNNING = "running"
    DUE = "due"
    PLANNED = "planned"
    DONE = "done"
    FAILED = "failed"

    @property
    def rank(self) -> int:
        """The place of its jobs in the list: what failed before what is done."""
        return _STATE_ORDER.index(self)

    @property
    def is_open(self) -> bool:
        return self in OPEN_STATES


_STATE_ORDER = (
    JobState.RUNNING,
    JobState.DUE,
    JobState.PLANNED,
    JobState.FAILED,
    JobState.DONE,
)
OPEN_STATES = frozenset({JobState.RUNNING, JobState.DUE, JobState.PLANNED})


@dataclass(frozen=True, kw_only=True)
class Job:
    """A snapshot of a job as stored by the job queue.

    `dedup_key`: while a job with this key is queued or running, enqueueing another one with the
    same key does nothing.
    `coalesce_key`: while a job with this key is queued, enqueueing another one with the same key
    does nothing; claiming the job clears it, so a change that comes after its work has begun
    queues a new job. For work that reads the current state when it runs (the search index).
    `started_at`: when the latest claim took it; `finished_at`: when it was done or given up;
    `result`: what a done job reports of its work (the search index: how many sections it
    embedded). None in jobs from before revision 0041.
    """

    id: JobId
    kind: str
    payload: JsonObject
    dedup_key: str | None
    status: JobStatus
    attempts: int  # claims so far, including the current one
    run_at: datetime
    locked_until: datetime | None = None
    last_error: str | None = None
    releases: int = 0  # claims given back unfinished (`JobQueue.release`)
    coalesce_key: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: JsonObject | None = None

    @property
    def tries(self) -> int:
        """Claims that counted: the attempts without the released ones."""
        return self.attempts - self.releases

    def state(self, now: datetime) -> JobState:
        match self.status:
            case JobStatus.RUNNING:
                return JobState.RUNNING
            case JobStatus.QUEUED:
                return JobState.DUE if self.run_at <= now else JobState.PLANNED
            case JobStatus.DONE:
                return JobState.DONE
            case JobStatus.FAILED:
                return JobState.FAILED


@dataclass(frozen=True)
class JobCount:
    """How many jobs of a kind stand in a state."""

    kind: str
    state: JobState
    count: int


@dataclass(frozen=True)
class JobOverview:
    """The jobs by kind and state, and when a worker last claimed one (None: never, or only
    before revision 0041)."""

    counts: tuple[JobCount, ...]
    last_started: datetime | None


@dataclass(frozen=True, kw_only=True)
class FinishedJob:
    """A done job's times and result, for its durations: due at `run_at`, started at
    `started_at` (by its last claim), done at `finished_at`."""

    kind: str
    run_at: datetime
    started_at: datetime
    finished_at: datetime
    result: JsonObject | None = None


WORK_LEASE_MARGIN = timedelta(minutes=2)
"""Time a node or indexing job may take beyond the time limits of what it calls (OCR, a model,
the search index): downloading and uploading its files, the preview, the bookkeeping in the
database."""


@dataclass(frozen=True, kw_only=True)
class RetryPolicy:
    """Repeating work whose attempt failed (a job, an event's delivery): at most
    `max_attempts` attempts in total; before attempt n+1 it waits `delay * 2^(n-1)`, at most
    `max_delay` if one is given."""

    max_attempts: int
    delay: timedelta
    max_delay: timedelta | None = None

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")

    def next_run(self, attempts: int, now: datetime) -> datetime | None:
        """When to try again after `attempts` attempts; None to give up."""
        if attempts >= self.max_attempts:
            return None
        wait = self.delay * (1 << min(max(attempts - 1, 0), 40))
        return now + (wait if self.max_delay is None else min(wait, self.max_delay))
