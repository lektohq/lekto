"""The document aggregate: metadata, processing state machine and lane.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-documents.md`.
"""

import hashlib
import json
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum
from pathlib import PurePath
from typing import Self
from uuid import UUID

from lekto.core.domain import media_types

# `UNSET` marks a field of DocumentChanges that is left as it is (`domain.changes`); taken from
# here by what changes documents.
from lekto.core.domain.changes import UNSET as UNSET
from lekto.core.domain.changes import Unset as Unset
from lekto.core.domain.classification import (
    CHANGE_FIELDS,
    CONFIRMING,
    CONTACT,
    CUSTOM_FIELDS,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    SPACE,
    TAGS,
    TITLE,
    TOPIC,
    field_key,
    open_fields,
)
from lekto.core.domain.errors import InvalidTransitionError, NotFoundError, ValidationError
from lekto.core.domain.events import (
    DocumentConfirmed,
    DocumentDeleted,
    DocumentEvent,
    DocumentFiled,
    DocumentHidden,
    DocumentMoved,
    DocumentReceived,
    DocumentRestored,
    DocumentTrashed,
    DocumentUnhidden,
    DocumentUpdated,
    LaneChanged,
    NodeCompleted,
    NodeDeferred,
    NodeDelegated,
    NodeStarted,
    ReviewRequired,
)
from lekto.core.domain.fields import FieldDefinition, FieldValue, field_to_json
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    new_id,
)
from lekto.core.domain.json_value import JsonObject, JsonValue, as_list, as_object
from lekto.core.domain.pipeline import (
    CURRENT_SIGNALS,
    NOT_GREEN,
    SIGNALS,
    Lane,
    Node,
    NodeResult,
    NodeState,
    NodeStatus,
    Outcome,
    Processing,
    ProcessingStatus,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.resubmission import RESUBMISSION, Resubmission
from lekto.core.domain.retention import Retention
from lekto.core.domain.trash import Trash, TrashReason, holds, merged_detail
from lekto.core.domain.validation import require_name, require_utc

_SHA256 = re.compile(r"[0-9a-f]{64}")


_NOT_REPEATABLE = {
    Node.RECEIVE: ReasonCode.RECEIVE_NOT_REPEATABLE,
    Node.SEPARATE: ReasonCode.SEPARATE_NOT_REPEATABLE,
}
"""The nodes that run only when a document comes in, with why they cannot run again."""
REPROCESSABLE_NODES = tuple(node for node in Node if node not in _NOT_REPEATABLE)
"""The nodes processing can restart from (`Document.reprocess_from`)."""
RESUMABLE_NODES = (Node.FIELDS, Node.APPLY_RULES)
"""The nodes processing can resume with after a confirmation (`Document.confirm`)."""


@dataclass(frozen=True)
class Sha256:
    """SHA-256 of a document's original, lower-case hex. Also the original's object key."""

    hex: str

    def __post_init__(self) -> None:
        if not isinstance(self.hex, str) or not _SHA256.fullmatch(self.hex):
            raise ValidationError(f"invalid SHA-256 {self.hex!r}")

    @classmethod
    def of(cls, data: bytes) -> Self:
        return cls(hashlib.sha256(data).hexdigest())

    def __str__(self) -> str:
        return self.hex


MAX_TAGS = 50
"""Tags a person gives a document at most in one change: by hand, in bulk, in an import, in
REST and MCP alike. Rules may add more."""
MAX_TITLE = 500
"""Characters of a document's title; the REST schemas, the MCP tool and the model's answers
keep to it."""

MAX_DOCUMENT_PAGES = 1_000
"""Pages a document has at most; the node `separate` fails a longer one before anything reads
its pages, and an edit makes no document longer (`editing.check_parts`)."""


class Channel(StrEnum):
    """How a document came in (its intake channel)."""

    WEB = "web"  # uploaded with a session (web UI)
    API = "api"  # uploaded with an API token
    MIGRATION = "migration"  # taken over from another system with its metadata
    MAIL = "mail"  # fetched from a mailbox
    FOLDER = "folder"  # read from an intake folder


@dataclass(frozen=True, kw_only=True)
class DocumentChanges:
    """A metadata change. Fields left UNSET stay unchanged.

    `fields` maps field ids to new raw values (checked against the definition) or to
    None to remove the value.
    """

    title: str | Unset = UNSET
    contact_id: ContactId | Unset | None = UNSET
    document_type_id: DocumentTypeId | Unset | None = UNSET
    tag_ids: frozenset[TagId] | Unset = UNSET
    document_date: date | Unset | None = UNSET
    fields: Mapping[FieldId, object] = field(default_factory=dict)
    topic_id: TagId | Unset | None = UNSET
    # When the document came in (`Document.created_at`, the receipt), corrected by a person. Not
    # in the future.
    created_at: datetime | Unset = UNSET

    @property
    def only_receipt(self) -> bool:
        """Whether all it changes is when the document came in: no metadata a person
        confirms, and nothing the rules decide on."""
        return (
            self.created_at is not UNSET
            and not self.fields
            and all(
                value is UNSET
                for value in (
                    self.title,
                    self.contact_id,
                    self.document_type_id,
                    self.tag_ids,
                    self.document_date,
                    self.topic_id,
                )
            )
        )


@dataclass(frozen=True)
class RuleReview:
    """A rule asks the editors to look at the document outside processing (a change, a date,
    applying it; `Document.ask_review`): why (its reason, `Reason.by_rule`), which rule in which
    version, and since when."""

    reason: Reason
    rule_id: RuleId
    version: int
    since: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "since", require_utc(self.since, "since"))

    def to_json(self) -> JsonObject:
        return {
            "reason": self.reason.to_json(),
            "rule_id": str(self.rule_id),
            "version": self.version,
            "since": self.since.isoformat(),
        }

    @classmethod
    def from_json(cls, data: JsonValue) -> Self:
        item = as_object(data) or {}
        return cls(
            reason=Reason.from_json(item.get("reason")),
            rule_id=RuleId(UUID(str(item.get("rule_id")))),
            version=int(str(item.get("version"))),
            since=datetime.fromisoformat(str(item.get("since"))),
        )


def reviews_to_json(reviews: Iterable[RuleReview]) -> list[JsonValue] | None:
    """The reviews as stored; None without any."""
    return [review.to_json() for review in reviews] or None


def reviews_from_json(data: JsonValue) -> tuple[RuleReview, ...]:
    return tuple(RuleReview.from_json(item) for item in as_list(data))


RETENTION = "retention"
"""The name `DocumentUpdated` gives a changed retention date (`Document.keep`)."""

RECEIPT = "created_at"
"""The attribute of `Document` and `DocumentChanges` that holds when the document came in, as
`Document.apply_changes` names it among the changed fields."""


def is_done(lane: Lane | None, status: ProcessingStatus) -> bool:
    """Whether a document in `lane` whose processing stands at `status` is done
    (`Document.done`): green and out of processing."""
    return lane is Lane.GREEN and status is ProcessingStatus.COMPLETED


def received_at(value: datetime, now: datetime) -> datetime:
    """When a document came in, as given (by a person, or a migration from the source
    system): in UTC and not in the future."""
    value = require_utc(value, RECEIPT)
    if value > now:
        raise ValidationError(because(ReasonCode.RECEIPT_IN_FUTURE))
    return value


def confirms(
    changed: Collection[str],
    tags_before: Collection[TagId],
    tags_after: Collection[TagId],
    manual: Collection[TagId],
) -> bool:
    """Whether a person's change confirms the metadata: it changed a value in `CONFIRMING`
    (`changed` as `Document.apply_changes` names them), unless all it changed are tags set by
    hand (`manual`), added or removed. A change that also adds or removes an automatic tag, or
    changes any other confirming value, confirms."""
    touched = CONFIRMING & set(changed)
    if touched != {CHANGE_FIELDS[TAGS]}:
        return bool(touched)
    return not set(tags_before) ^ set(tags_after) <= set(manual)


def checked_fields(
    changes: DocumentChanges,
    definitions: Mapping[FieldId, FieldDefinition],
    document_type_id: DocumentTypeId | None,
) -> dict[FieldId, FieldValue]:
    """The field values `changes` sets, checked against their definitions and the document
    type after the change; a field it removes (None) needs a definition, but no check.
    NotFoundError for a field without a definition, ValidationError for a value that does not
    fit its definition or a field that does not apply to the type."""
    checked: dict[FieldId, FieldValue] = {}
    for field_id, raw in changes.fields.items():
        definition = _definition(definitions, field_id)
        if raw is None:
            continue
        if not definition.applies_to(document_type_id):
            raise ValidationError(because(ReasonCode.FIELD_NOT_FOR_TYPE, field=definition.name))
        checked[field_id] = definition.validate(raw)
    return checked


@dataclass(kw_only=True)
class Document:
    """A file with metadata.

    Invariants: exactly one space; at most one contact, one document type and one topic (a
    tag of scope `topic` its contact enables; the services see to that, `_access`); field
    values fit their definition, and type-bound fields only exist while the document has a
    matching type. `lane` is None while the pipeline runs and is set when it completes or
    fails; `first_lane` keeps the lane the first run ended in.

    State changes record domain events; `pull_events()` hands them over for the outbox.
    """

    id: DocumentId
    # Who put it into Lekto: information only, no rights come with it (`permissions`); kept
    # when their account is deleted.
    uploaded_by: UserId | None
    space_id: SpaceId
    sha256: Sha256
    title: str
    original_filename: str
    media_type: str
    contact_id: ContactId | None = None
    document_type_id: DocumentTypeId | None = None
    topic_id: TagId | None = None
    tag_ids: set[TagId] = field(default_factory=set)
    fields: dict[FieldId, FieldValue] = field(default_factory=dict)
    document_date: date | None = None
    channel: Channel = Channel.API
    lane: Lane | None = None
    # The lane its first processing run ended in by itself (`record_result`), kept for good:
    # neither a person's confirmation nor a later run changes it. None while the first run runs,
    # and for documents whose first run is not known (from before revision 0036, if their log
    # does not tell).
    first_lane: Lane | None = None
    processing: Processing
    page_count: int | None = None  # known once the pages node has rendered the page images
    # When a person last set or confirmed its metadata (in the inbox, or by changing contact,
    # type, topic, tags, date or fields; tags set by hand alone do not count, `confirms`), or
    # it was taken over with the source system's; None while its metadata is the pipeline's
    # own. Confirmed documents train the classifier.
    confirmed_at: datetime | None = None
    # When a person last decided its space: confirmed it in the inbox, moved or handed it over,
    # chose it on upload, or it was taken over from the source system (its permissions). None
    # while the space is where it landed or where the pipeline put it. A decided space trains
    # the classifier's space and the judge leaves it (`verdict.judge_space`).
    space_confirmed_at: datetime | None = None
    # When processing last made it new for the inbox: a run ended green without a person's
    # decision in it (`Processing.decided`) that started on a document that was not green (its
    # first run, a retry from red, a reprocessing of a yellow one), or on a green one whose
    # metadata differ afterwards (`Processing.baseline`). None: new for no one (a person
    # confirmed it out of yellow or red since, or it never was).
    # Who saw it since is per user (`domain.inbox`).
    new_at: datetime | None = None
    # Since when and why it lies in the trash (`domain.trash`); None while it is in use.
    trash: Trash | None = None
    # What rules asked the editors to look at outside processing (`ask_review`), one for each
    # rule; it stands in their inbox under review until a person confirms it.
    reviews: tuple[RuleReview, ...] = ()
    # The day its editors want to look at it again, with a note (`domain.resubmission`); None:
    # none. Only its editors see it.
    resubmission: Resubmission | None = None
    # Until when Lekto keeps it (`domain.retention`): from the periods of its type, groups and
    # tags once it is done, or by hand; None: none holds (yet).
    retention: Retention | None = None
    # Since when and by whom it is hidden (`domain.hiding`); None: shown.
    hidden: Hidden | None = None
    # When it came in: when it was received, unless a migration took over the source system's
    # date or a person corrected it since (`DocumentChanges.created_at`). The id still tells
    # when Lekto received it.
    created_at: datetime
    updated_at: datetime
    version: int = 1
    _events: list[DocumentEvent] = field(
        default_factory=list, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        self.title = require_name(self.title, "title", max_length=MAX_TITLE)
        self.original_filename = require_name(
            self.original_filename, "original filename", max_length=None
        )
        self.media_type = require_name(self.media_type, "media type", max_length=None)
        self.created_at = require_utc(self.created_at, "created_at")
        self.updated_at = require_utc(self.updated_at, "updated_at")
        if self.new_at is not None:
            self.new_at = require_utc(self.new_at, "new_at")
        if self.confirmed_at is not None:
            self.confirmed_at = require_utc(self.confirmed_at, "confirmed_at")
        if self.space_confirmed_at is not None:
            self.space_confirmed_at = require_utc(self.space_confirmed_at, "space_confirmed_at")

    # --- creation -------------------------------------------------------------------------------

    @property
    def file_title(self) -> str:
        """The name of the file it came in without the extension: the title it is received
        with."""
        return file_title(self.original_filename)

    @classmethod
    def receive(
        cls,
        *,
        uploaded_by: UserId | None,
        space_id: SpaceId,
        sha256: Sha256,
        original_filename: str,
        media_type: str,
        result: NodeResult,
        now: datetime,
        channel: Channel = Channel.API,
        received: datetime | None = None,
        space_chosen: bool = False,
        edited: bool = False,
    ) -> Self:
        """A newly received document. The receive node (hash, duplicate check, storage) is done;
        the nodes after it are due. `received`: when it came in, if not now (a migration takes
        over the source system's date, a part split off another document that one's).
        `space_chosen`: a person chose its space on upload. `edited`: its file is pages a person
        split off another document (`domain.editing`): its run ends in the inbox, as one of a
        new version (`Processing.new_version`), and is no run that migrates a document, though
        it came in as a migrated one did (`Processing.vision_by_setting`). A receive node that
        failed because the file lies in the trash (`trash.holds`) holds it red: no node is due
        until a person takes it in (`take_in`)."""
        if result.outcome is Outcome.FAILED and not holds(result):
            raise ValidationError("a document whose receive node failed is not created")
        filename = require_name(original_filename, "original filename", max_length=None)
        document = cls(
            id=DocumentId(new_id()),
            uploaded_by=uploaded_by,
            space_id=space_id,
            sha256=sha256,
            title=file_title(filename),
            original_filename=filename,
            media_type=media_type,
            channel=channel,
            processing=Processing.new(),
            space_confirmed_at=now if space_chosen else None,
            created_at=now if received is None else received_at(received, now),
            updated_at=now,
        )
        document.processing.new_version = edited
        document.processing.vision_by_setting = edited or channel is not Channel.MIGRATION
        document._record(DocumentReceived(document_id=document.id, occurred_at=now))
        document.record_result(Node.RECEIVE, 1, result, now)
        return document

    # --- processing state machine ---------------------------------------------------------------

    def is_awaiting(self, node: Node, run: int) -> bool:
        """True if `node` of processing run `run` may run or is running; otherwise a job for it
        is stale. After a failure, the nodes still running finish, but nothing new starts."""
        processing = self.processing
        if run != processing.run:
            return False
        if processing.nodes[node].status is NodeStatus.RUNNING:
            return processing.status in (ProcessingStatus.PROCESSING, ProcessingStatus.FAILED)
        return processing.status is ProcessingStatus.PROCESSING and node in processing.due()

    def start_node(self, node: Node, run: int, now: datetime) -> None:
        """A worker takes the due node up (again, after a lost lease or a deferral)."""
        self._require_awaiting(node, run)
        self.processing.nodes[node] = NodeState(status=NodeStatus.RUNNING, started_at=now)
        self._record(NodeStarted(document_id=self.id, occurred_at=now, node=node, run=run))
        self._touch(now)

    def defer_node(self, node: Node, run: int, retry_at: datetime, now: datetime) -> None:
        """An attempt of the running node failed with an error: it waits until `retry_at`,
        when a worker takes it up again (`start_node`)."""
        self._require_awaiting(node, run)
        if self.processing.nodes[node].status is not NodeStatus.RUNNING:
            raise InvalidTransitionError(f"document {self.id}: node {node} is not running")
        self.processing.nodes[node] = NodeState()
        self._record(
            NodeDeferred(
                document_id=self.id, occurred_at=now, node=node, run=run, retry_at=retry_at
            )
        )
        self._touch(now)

    def delegate_node(self, node: Node, run: int, deadline: datetime | None, now: datetime) -> None:
        """The running node handed work to tasks: it waits for their answers without a worker
        ("running externally") until `resume_node`. `deadline`: when the last of its open
        tasks ends at the latest (None while they wait to be sent)."""
        self._require_awaiting(node, run)
        state = self.processing.nodes[node]
        if state.status is not NodeStatus.RUNNING:
            raise InvalidTransitionError(f"document {self.id}: node {node} is not running")
        self.processing.nodes[node] = NodeState(
            status=NodeStatus.DELEGATED, started_at=state.started_at, deadline=deadline
        )
        self._record(
            NodeDelegated(
                document_id=self.id, occurred_at=now, node=node, run=run, deadline=deadline
            )
        )
        self._touch(now)

    def resume_node(self, node: Node, run: int, now: datetime) -> bool:
        """A task of `node` in `run` was answered, ended or may be sent now: a delegated node
        is due again and runs anew with what its tasks brought. Returns whether it is due (a
        job is to run it). In any other state the document is only touched, so a run of the
        node that read its tasks before this change stores nothing (its version is stale) and
        reads them again."""
        self._touch(now)
        processing = self.processing
        if run != processing.run or processing.nodes[node].status is not NodeStatus.DELEGATED:
            return False
        processing.nodes[node] = NodeState()
        return processing.status is ProcessingStatus.PROCESSING and node in processing.due()

    def record_result(
        self, node: Node, run: int, result: NodeResult, now: datetime
    ) -> tuple[Node, ...]:
        """Store the result of a due or running node (a due node that was not started counts
        as started now). Returns the nodes that became due with it."""
        self._require_awaiting(node, run)
        processing = self.processing
        state = processing.nodes[node]
        processing.nodes[node] = NodeState(
            status=NodeStatus.DONE,
            outcome=result.outcome,
            started_at=state.started_at or now,
            finished_at=now,
            open_fields=open_fields(result),
        )
        self._record(
            NodeCompleted(
                document_id=self.id, occurred_at=now, node=node, run=run, outcome=result.outcome
            )
        )
        self._touch(now)
        if result.outcome is Outcome.FAILED:
            processing.status = ProcessingStatus.FAILED
            self._stopped(Lane.RED, now)
            return ()
        if processing.status is ProcessingStatus.FAILED:
            return ()  # a node that was still running after another failed
        if node is Node.FILE and result.outcome is Outcome.OK:
            self._record(
                DocumentFiled(document_id=self.id, occurred_at=now, space_id=self.space_id)
            )
        due = processing.due()
        if not due:
            if processing.is_open():
                return ()  # the rest waits for nodes still running
            processing.status = ProcessingStatus.COMPLETED
            lane = Lane.from_outcomes(processing.outcomes.values())
            self._stopped(lane, now)
            if lane is Lane.GREEN and self._becomes_new():
                self.new_at = now
            return ()
        if Node.FILE in due and self._uncertain_before(Node.FILE):
            # Filed only once an editor has confirmed what is uncertain.
            processing.status = ProcessingStatus.REVIEW
            self._stopped(Lane.YELLOW, now)
            return ()
        return tuple(following for following in due if node in following.waits_for)

    def retry(self, now: datetime) -> tuple[Node, ...]:
        """Repeat the failed nodes; processing then continues with the nodes after them.
        Returns the nodes that are due now. One held for the trash is taken in instead
        (`take_in`)."""
        if self.processing.status is not ProcessingStatus.FAILED:
            raise InvalidTransitionError(because(ReasonCode.ONLY_FAILED_RETRIED, id=str(self.id)))
        if self.held_for_trash:
            raise InvalidTransitionError(because(ReasonCode.RECEIVE_NOT_REPEATABLE))
        return self._reset(set(self.processing.failed()), now)

    @property
    def held_for_trash(self) -> bool:
        """Whether it came in red because its file lies in the trash (`trash.holds`), and
        nothing ran since."""
        return self.processing.outcome(Node.RECEIVE) is Outcome.FAILED

    def take_in(self, now: datetime) -> tuple[Node, ...]:
        """A person takes it in, though its file lies in the trash: its receive node counts as
        done, and a new run processes it from the nodes after it. Returns the nodes due now;
        InvalidTransitionError (`no_trashed_twin`) if it is not held so."""
        if not self.held_for_trash:
            raise InvalidTransitionError(because(ReasonCode.NO_TRASHED_TWIN, id=str(self.id)))
        return self._run_held((), now)

    def _run_held(self, nodes: Iterable[Node], now: datetime) -> tuple[Node, ...]:
        """Start a new run of `nodes` for a document held for the trash: its receive node counts
        as done. Returns the nodes due now."""
        state = self.processing.nodes[Node.RECEIVE]
        self.processing.nodes[Node.RECEIVE] = NodeState(
            status=NodeStatus.DONE,
            outcome=Outcome.OK,
            started_at=state.started_at or now,
            finished_at=now,
        )
        due = self._reset(nodes, now)
        self._record(
            NodeCompleted(
                document_id=self.id,
                occurred_at=now,
                node=Node.RECEIVE,
                run=self.processing.run,
                outcome=Outcome.OK,
            )
        )
        return due

    def reprocess_from(self, node: Node, now: datetime) -> tuple[Node, ...]:
        """Discard the results of `node` and the nodes after it and process them again.
        Signals `node` needs that were skipped (a document from before they existed) run first,
        and so do those that ask no language model (`CURRENT_SIGNALS`). The run may have pages
        read by the vision language model as the setting says, a migrated document's too
        (`Processing.vision_by_setting`). Returns the nodes that are due now."""
        processing = self.processing
        if processing.status is ProcessingStatus.PROCESSING:
            raise InvalidTransitionError(because(ReasonCode.BEING_PROCESSED, id=str(self.id)))
        if node in _NOT_REPEATABLE:
            raise InvalidTransitionError(because(_NOT_REPEATABLE[node]))
        again = self._reset_set({node})
        skipped = [failed for failed in processing.failed() if failed not in again]
        if skipped:
            raise InvalidTransitionError(because(ReasonCode.CANNOT_SKIP, nodes=skipped))
        if node is Node.FILE and self._uncertain_before(Node.FILE):
            raise InvalidTransitionError(
                because(ReasonCode.UNCERTAIN_BEFORE_FILING, id=str(self.id))
            )
        signals = {
            signal
            for signal in node.requires & SIGNALS
            if signal in CURRENT_SIGNALS or processing.nodes[signal].status is NodeStatus.SKIPPED
        }
        processing.vision = False
        processing.vision_by_setting = True
        processing.new_version = False
        return self._reset({node, *signals}, now)

    def require_idle(self) -> None:
        """InvalidTransitionError while it is processed: a new version of its original waits
        until the run is over (checked before its file is stored, too)."""
        if self.processing.status is ProcessingStatus.PROCESSING:
            raise InvalidTransitionError(because(ReasonCode.BEING_PROCESSED, id=str(self.id)))

    def new_version(
        self, sha256: Sha256, original_filename: str, media_type: str, now: datetime
    ) -> tuple[Node, ...]:
        """A new version of its original came in (a person replaced the file or edited the
        pages, `domain.versions`): it names that file now, and processing runs every node after
        receiving again (the pages too, which run beside OCR), in a run that keeps what a person
        confirmed and ends in the inbox (`Processing.new_version`). Also after a failure; one
        held for the trash is taken in with it (`take_in`). InvalidTransitionError while it is
        processed; returns the nodes that are due now."""
        self.require_idle()
        filename = require_name(original_filename, "original filename", max_length=None)
        kind = require_name(media_type, "media type", max_length=None)
        self.sha256, self.original_filename, self.media_type = sha256, filename, kind
        self.page_count = None
        self.processing.vision = False
        self.processing.vision_by_setting = True
        run = self._run_held if self.held_for_trash else self._reset
        due = run(Node.RECEIVE.descendants, now)
        self.processing.new_version = True
        return due

    def separate(self, sha256: Sha256, original_filename: str, now: datetime) -> None:
        """The node `separate` split the stack it came in as at its separator sheets
        (`domain.separating`): it names the first part's file, a PDF, from now on, and the nodes
        after it read that one. Only while that node runs."""
        if self.processing.nodes[Node.SEPARATE].status is not NodeStatus.RUNNING:
            raise InvalidTransitionError(f"document {self.id}: {Node.SEPARATE} is not running")
        filename = require_name(original_filename, "original filename", max_length=None)
        self.sha256, self.original_filename, self.media_type = sha256, filename, media_types.PDF
        self.page_count = None
        self._touch(now)

    def read_with_vision(self, now: datetime) -> tuple[Node, ...]:
        """A person asked that the vision language model read the pages: process again from
        OCR, which reads every page with the model in this run and its retries. As
        `reprocess_from`; returns the nodes that are due now."""
        due = self.reprocess_from(Node.OCR, now)
        self.processing.vision = True
        return due

    @property
    def _undecided(self) -> bool:
        """In the inbox by its lane, and not being processed."""
        return self.lane in (Lane.YELLOW, Lane.RED) and self.processing.status in (
            ProcessingStatus.REVIEW,
            ProcessingStatus.FAILED,
            ProcessingStatus.COMPLETED,
        )

    @property
    def confirmable(self) -> bool:
        """Whether a person can confirm it now: out of yellow or red (`confirm`), or a green
        one under a review (`confirm_review`)."""
        at_work = self.processing.running() + self.processing.delegated()
        return self.under_review or (self._undecided and not at_work)

    def confirm(self, resume_at: Node, now: datetime) -> tuple[Node, ...]:
        """A person has decided what was uncertain or failed (the inbox): the results of the
        nodes that are not run again count as OK from now on, processing runs again from
        `resume_at` (applying rules, or extracting fields after a type correction) up to filing.
        Nodes that never ran and are not needed to resume (the pages after a failed OCR) run
        now. The metadata and the space count as confirmed, and the document is new for no
        one: the run a person decided in never makes it new.
        Returns the nodes whose results the person overruled.

        Only for documents in the inbox (yellow or red, not being processed, no node still
        running after a failure). Extracting fields needs a parsed text."""
        processing = self.processing
        if not self._undecided:
            raise InvalidTransitionError(
                because(ReasonCode.NOT_WAITING_FOR_CONFIRMATION, id=str(self.id))
            )
        if running := processing.running() + processing.delegated():
            raise InvalidTransitionError(
                because(ReasonCode.STILL_RUNNING, id=str(self.id), nodes=list(running))
            )
        if resume_at not in RESUMABLE_NODES:
            raise InvalidTransitionError(
                f"processing resumes with {' or '.join(RESUMABLE_NODES)}, not {resume_at}"
            )
        if resume_at is Node.FIELDS and not processing.has_text:
            raise InvalidTransitionError(because(ReasonCode.NO_TEXT_TO_EXTRACT, id=str(self.id)))
        again = self._reset_set({resume_at})
        overruled = []
        for node, state in processing.nodes.items():
            if node in again or state.status is NodeStatus.SKIPPED or state.outcome is Outcome.OK:
                continue
            if state.status is NodeStatus.WAITING and node not in resume_at.ancestors:
                continue  # never ran and not needed to resume: it runs now
            overruled.append(node)
            processing.nodes[node] = NodeState(
                status=NodeStatus.DONE,
                outcome=Outcome.OK,
                started_at=state.started_at or now,
                finished_at=state.finished_at or now,
            )
        self._reset({resume_at}, now)
        self.confirmed_at = require_utc(now, "confirmed_at")
        self.space_confirmed_at = self.confirmed_at
        processing.decided = True
        self.new_at = None
        self.reviews = ()
        self._record(DocumentConfirmed(document_id=self.id, occurred_at=now))
        return tuple(overruled)

    @property
    def under_review(self) -> bool:
        """A green document rules asked a review of (`reviews`): it waits for its editors."""
        return self.lane is Lane.GREEN and bool(self.reviews)

    def ask_review(self, reviews: Iterable[RuleReview], now: datetime) -> None:
        """Rules ask the editors to look at the document outside processing: it keeps its lane
        (readers keep a green one) and stands in their inbox under review with the reasons
        until a person confirms it (`confirm_review`; out of yellow or red, `confirm`). A rule
        that asks again while its review is open gives its reason anew, since its first asking.
        A green document that comes to wait so is `ReviewRequired`."""
        asked = {review.rule_id: review for review in self.reviews}
        before = self.under_review
        for review in reviews:
            earlier = asked.get(review.rule_id)
            asked[review.rule_id] = (
                review if earlier is None else replace(review, since=earlier.since)
            )
        if tuple(asked.values()) == self.reviews:
            return
        self.reviews = tuple(asked.values())
        if self.under_review and not before:
            self._record(ReviewRequired(document_id=self.id, occurred_at=now, lane=Lane.GREEN))
        self._touch(now)

    def confirm_review(self, now: datetime) -> None:
        """A person looked at a green document under review (`ask_review`): the review ends, the
        metadata and the space count as confirmed, and it is new for no one, out of every inbox
        (as `confirm` out of yellow). InvalidTransitionError if it is not under review."""
        if not self.under_review:
            raise InvalidTransitionError(
                because(ReasonCode.NOT_WAITING_FOR_CONFIRMATION, id=str(self.id))
            )
        self.reviews = ()
        self.confirmed_at = require_utc(now, "confirmed_at")
        self.space_confirmed_at = self.confirmed_at
        self.new_at = None
        self._record(DocumentConfirmed(document_id=self.id, occurred_at=now, review=True))
        self._touch(now)

    # --- resubmission, retention, hidden -------------------------------------------------------

    @property
    def done(self) -> bool:
        """Done with processing and green: filed by itself or confirmed out of the inbox. Only
        a done document gets a retention date from the periods (`keep`)."""
        return is_done(self.lane, self.processing.status)

    @property
    def resubmission_day(self) -> date | None:
        return None if self.resubmission is None else self.resubmission.day

    @property
    def retain_until(self) -> date | None:
        """The day of its retention date; `KEPT_FOR_GOOD` for good."""
        return None if self.retention is None else self.retention.until

    def resubmit(self, resubmission: Resubmission, now: datetime) -> None:
        """Set the day its editors want to look at it again, replacing one it had. Permissions,
        and that a person's day is not before today (`Resubmission.require_ahead`), are the
        caller's. InvalidTransitionError in the trash."""
        self.require_in_use()
        if resubmission != self.resubmission:
            self._set_resubmission(resubmission, now)

    def clear_resubmission(self, now: datetime) -> None:
        """Remove its resubmission, if it has one. InvalidTransitionError in the trash."""
        self.require_in_use()
        if self.resubmission is not None:
            self._set_resubmission(None, now)

    def clear_due_resubmission(self, today: date, now: datetime) -> None:
        """A person confirmed the document: a due resubmission (its day `today` or before) is
        done; a later one stays."""
        if self.resubmission is not None and self.resubmission.due(today):
            self._set_resubmission(None, now)

    def later(
        self, resubmission: Resubmission, rules: Collection[RuleId], today: date, now: datetime
    ) -> None:
        """ "Later" in the inbox: the due resubmission moves to the day of `resubmission`, and the
        reviews the rules `rules` asked for end (those that count from the resubmission); the
        others stay. It confirms nothing. InvalidTransitionError (`resubmission_not_due`)
        without a due one, or in the trash."""
        self.require_in_use()
        if self.resubmission is None or not self.resubmission.due(today):
            raise InvalidTransitionError(because(ReasonCode.RESUBMISSION_NOT_DUE, id=str(self.id)))
        self.reviews = tuple(review for review in self.reviews if review.rule_id not in rules)
        self._set_resubmission(resubmission, now)

    def _set_resubmission(self, resubmission: Resubmission | None, now: datetime) -> None:
        """Not a touch: a reader of the document must not learn from `updated_at` when its
        editors changed a resubmission, which carries its own `at`."""
        self.resubmission = resubmission
        self._record(DocumentUpdated(document_id=self.id, occurred_at=now, fields=(RESUBMISSION,)))

    def keep(self, retention: Retention | None, now: datetime) -> None:
        """The retention date the periods give it now (`retention_periods.retained`; None: none),
        unless a person set one (that holds)."""
        if retention is not None and retention.manual:
            raise ValueError("keep takes the date of the periods; by hand is set_retention")
        if self.retention is None or not self.retention.manual:
            self._set_retention(retention, now)

    def set_retention(self, retention: Retention, now: datetime) -> None:
        """A person set the retention date: it holds over every period, an earlier one too.
        InvalidTransitionError in the trash."""
        if not retention.manual:
            raise ValueError("set_retention takes a date by hand")
        self.require_in_use()
        self._set_retention(retention, now)

    def reset_retention(self, retention: Retention | None, now: datetime) -> None:
        """A person let go of the date they set: the one of the periods (`retention`) holds
        again. InvalidTransitionError in the trash."""
        self.require_in_use()
        if retention is not None and retention.manual:
            raise ValueError("reset_retention takes the date of the periods")
        self._set_retention(retention, now)

    def _set_retention(self, retention: Retention | None, now: datetime) -> None:
        if retention != self.retention:
            self.retention = retention
            self._record(DocumentUpdated(document_id=self.id, occurred_at=now, fields=(RETENTION,)))
            self._touch(now)

    def hide(self, hidden: Hidden) -> None:
        """Hide it (`domain.hiding`); nothing changes if it is hidden already. It is new for no
        one then (out of the inbox's new; under review it stays). Permissions are the caller's.
        InvalidTransitionError in the trash."""
        self.require_in_use()
        if self.hidden is None:
            self.hidden = hidden
            self.new_at = None
            self._record(
                DocumentHidden(
                    document_id=self.id, occurred_at=hidden.at, by_rule=hidden.rule_id is not None
                )
            )
            self._touch(hidden.at)

    def unhide(self, now: datetime) -> None:
        """Show it again; nothing changes if it is not hidden. InvalidTransitionError in the
        trash."""
        self.require_in_use()
        if self.hidden is not None:
            self.hidden = None
            self._record(DocumentUnhidden(document_id=self.id, occurred_at=now))
            self._touch(now)

    def settle(self, node: Node, now: datetime) -> None:
        """A later node of the run answered what `node` left uncertain (the rules filed the
        document into the space the judge suggested): its result counts as OK."""
        state = self.processing.nodes[node]
        if state.status is NodeStatus.DONE and state.outcome is Outcome.UNCERTAIN:
            self.processing.nodes[node] = NodeState(
                status=NodeStatus.DONE,
                outcome=Outcome.OK,
                started_at=state.started_at,
                finished_at=state.finished_at,
            )
            self._touch(now)

    def set_page_count(self, count: int, now: datetime) -> None:
        """The pages node rendered `count` page images."""
        if count < 1:
            raise ValidationError(f"a document has at least one page, not {count}")
        self.page_count = count
        self._touch(now)

    def is_skipped(self, node: Node, run: int) -> bool:
        """True if `node` is skipped in run `run`: a catch-up may record its result
        (`catch_up`), also while other nodes of the run are processed."""
        processing = self.processing
        return run == processing.run and processing.nodes[node].status is NodeStatus.SKIPPED

    def catch_up(
        self, node: Node, run: int, result: NodeResult, started: datetime, now: datetime
    ) -> None:
        """Record the result of a node that is skipped in the current run, beside processing
        (the command `render-pages` catching up on page images). Status and lane stay as they
        are. A failure is recorded in the event and the log only: the node stays skipped, so
        nothing waits on it, nothing is blocked by it, and the next catch-up tries again."""
        if not self.is_skipped(node, run):
            raise InvalidTransitionError(
                f"document {self.id}: node {node} of run {run} is not skipped "
                f"({self.processing.nodes[node].status}, run {self.processing.run})"
            )
        if result.outcome is not Outcome.FAILED:
            self.processing.nodes[node] = NodeState(
                status=NodeStatus.DONE,
                outcome=result.outcome,
                started_at=started,
                finished_at=now,
                open_fields=open_fields(result),
            )
        self._record(
            NodeCompleted(
                document_id=self.id, occurred_at=now, node=node, run=run, outcome=result.outcome
            )
        )
        self._touch(now)

    def fields_filled(self, result: NodeResult, now: datetime) -> None:
        """Fields that came with another type of a done document were read beside processing
        (`services.filling`, which applies the values). What is unsure (`result` uncertain) is a
        person's to decide: the document turns yellow, filing waits for them, and its values
        stay confirmed. Otherwise its nodes, status and lane stay as they are. The times of the
        node stay those of its run."""
        self.require_in_use()
        if not self.done:
            raise InvalidTransitionError(f"document {self.id} is not done")
        processing = self.processing
        self._record(
            NodeCompleted(
                document_id=self.id,
                occurred_at=now,
                node=Node.FIELDS,
                run=processing.run,
                outcome=result.outcome,
            )
        )
        if result.outcome is Outcome.UNCERTAIN:
            processing.nodes[Node.FIELDS] = replace(
                processing.nodes[Node.FIELDS],
                status=NodeStatus.DONE,
                outcome=result.outcome,
                open_fields=open_fields(result),
            )
            processing.nodes[Node.FILE] = NodeState()
            processing.status = ProcessingStatus.REVIEW
            self._set_lane(Lane.YELLOW, now)
        self._touch(now)

    def text_read_again(self, run: int, outcome: Outcome, now: datetime) -> None:
        """Its text was read again beside processing (the command `reparse`, after an update of
        the parser): an event for those who follow the document, so the search index takes up
        the new text. Its nodes, status and lane stay as they are."""
        if run != self.processing.run:
            raise InvalidTransitionError(
                f"document {self.id}: run {run} is not its current run {self.processing.run}"
            )
        self._record(
            NodeCompleted(
                document_id=self.id, occurred_at=now, node=Node.PARSE, run=run, outcome=outcome
            )
        )
        self._touch(now)

    def _require_awaiting(self, node: Node, run: int) -> None:
        if not self.is_awaiting(node, run):
            processing = self.processing
            raise InvalidTransitionError(
                f"document {self.id}: node {node} of run {run} is not due "
                f"({processing.status}, {processing.nodes[node].status}, run {processing.run})"
            )

    def _reset_set(self, nodes: Iterable[Node]) -> frozenset[Node]:
        """`nodes`, the nodes after them, and the nodes still running or delegated: what a new
        run repeats."""
        chosen = set(nodes)
        return frozenset(
            chosen
            | {later for node in chosen for later in node.descendants}
            | set(self.processing.running())
            | set(self.processing.delegated())
        )

    def _reset(self, nodes: Iterable[Node], now: datetime) -> tuple[Node, ...]:
        processing = self.processing
        for node in self._reset_set(nodes):
            processing.nodes[node] = NodeState()
        processing.run += 1
        processing.status = ProcessingStatus.PROCESSING
        processing.baseline = metadata_digest(self) if self.lane is Lane.GREEN else NOT_GREEN
        processing.decided = False
        self._set_lane(None, now)
        self._touch(now)
        return processing.due()

    def _uncertain_before(self, node: Node) -> bool:
        return any(
            self.processing.outcome(earlier) is Outcome.UNCERTAIN for earlier in node.ancestors
        )

    def _becomes_new(self) -> bool:
        """Whether the run that just ended green makes the document new (`Processing`); a
        hidden one never is."""
        processing = self.processing
        if processing.decided or self.hidden is not None:
            return False
        return processing.baseline == NOT_GREEN or processing.baseline != metadata_digest(self)

    # --- metadata -------------------------------------------------------------------------------

    def apply_changes(
        self,
        changes: DocumentChanges,
        definitions: Mapping[FieldId, FieldDefinition],
        now: datetime,
    ) -> tuple[str, ...]:
        """Apply a metadata change; returns the names of the changed fields.

        `definitions` must contain the definitions of all fields in the change and of all
        fields the document has. References to contacts, types, topics and tags are checked by
        the caller, and so is that the contact enables the topic (`_access.checked_changes`).
        Values of type-bound fields that no longer apply after a type change are removed.
        """
        title = require_name(_pick(changes.title, self.title), "title", max_length=MAX_TITLE)
        contact_id = _pick(changes.contact_id, self.contact_id)
        document_type_id = _pick(changes.document_type_id, self.document_type_id)
        topic_id = _pick(changes.topic_id, self.topic_id)
        tag_ids = set(_pick(changes.tag_ids, frozenset(self.tag_ids)))
        document_date = _pick(changes.document_date, self.document_date)
        created_at = (
            self.created_at
            if isinstance(changes.created_at, Unset)
            else received_at(changes.created_at, now)
        )

        checked = checked_fields(changes, definitions, document_type_id)
        fields = dict(self.fields)
        for field_id in changes.fields.keys() - checked.keys():  # removed
            fields.pop(field_id, None)
        fields.update(checked)
        fields = {
            field_id: value
            for field_id, value in fields.items()
            if _definition(definitions, field_id).applies_to(document_type_id)
        }

        # Everything is valid; apply it.
        new_values: dict[str, object] = {
            CHANGE_FIELDS[TITLE]: title,
            CHANGE_FIELDS[CONTACT]: contact_id,
            CHANGE_FIELDS[DOCUMENT_TYPE]: document_type_id,
            CHANGE_FIELDS[TOPIC]: topic_id,
            CHANGE_FIELDS[TAGS]: tag_ids,
            CHANGE_FIELDS[DOCUMENT_DATE]: document_date,
            CUSTOM_FIELDS: fields,
            RECEIPT: created_at,
        }
        changed = [name for name, value in new_values.items() if getattr(self, name) != value]
        self.title = title
        self.contact_id = contact_id
        self.document_type_id = document_type_id
        self.topic_id = topic_id
        self.tag_ids = tag_ids
        self.document_date = document_date
        self.fields = fields
        self.created_at = created_at
        if changed:
            self._record(
                DocumentUpdated(document_id=self.id, occurred_at=now, fields=tuple(changed))
            )
            self._touch(now)
        return tuple(changed)

    def mark_confirmed(self, now: datetime) -> None:
        """A person set or confirmed the metadata (or it was taken over); during processing,
        a decision in its run (`decided`)."""
        self.confirmed_at = require_utc(now, "confirmed_at")
        self.record_decision()
        self._touch(now)

    def record_decision(self) -> None:
        """A person changed what is confirmed (`CONFIRMING`), also tags set by hand alone, or
        it was taken over: while processing runs, a decision in its run (`Processing.decided`),
        which never makes the document new."""
        if self.processing.status is ProcessingStatus.PROCESSING:
            self.processing.decided = True

    def drop_confirmation(self) -> None:
        """The pipeline derived contact, type, topic or tags anew: they are no longer a
        person's."""
        self.confirmed_at = None

    def mark_new(self, now: datetime) -> None:
        """It became new for the inbox outside processing: moved into a space whose editors
        could not read it before (who could keeps their seen, `services.inbox.arrived`); a
        hidden one does not."""
        if self.hidden is not None:
            return
        self.new_at = require_utc(now, "new_at")
        self._touch(now)

    def confirm_space(self, now: datetime) -> None:
        """A person decided the space where it lies (or it was taken over with the source
        system's permissions)."""
        self.space_confirmed_at = require_utc(now, "space_confirmed_at")
        self._touch(now)

    def move_to(
        self,
        space_id: SpaceId,
        now: datetime,
        *,
        by_person: bool = False,
        handed_over: bool = False,
    ) -> None:
        """File the document into another space. Permissions are checked by the caller.
        `by_person`: a person moved or handed it over, which decides its space; a move of the
        pipeline (the judge, a rule) leaves the space undecided. `handed_over`: the space is
        another user's personal one (`events.DocumentMoved`)."""
        if space_id == self.space_id:
            if by_person:
                self.confirm_space(now)
            return
        self.space_id = space_id
        self.space_confirmed_at = require_utc(now, "space_confirmed_at") if by_person else None
        self._record(DocumentFiled(document_id=self.id, occurred_at=now, space_id=space_id))
        self._record(
            DocumentMoved(
                document_id=self.id,
                occurred_at=now,
                space_id=space_id,
                by_person=by_person,
                handed_over=handed_over,
            )
        )
        self._touch(now)

    def put_in_trash(self, trash: Trash, readers: Iterable[UserId] = ()) -> None:
        """Lay it in the trash; InvalidTransitionError if it lies there already. `readers`: the
        users who may read the document now, for the event."""
        if self.trash is not None:
            raise InvalidTransitionError(because(ReasonCode.IN_TRASH, id=str(self.id)))
        self.trash = trash
        self._record(
            DocumentTrashed(
                document_id=self.id,
                occurred_at=trash.at,
                reason=trash.reason,
                readers=tuple(dict.fromkeys(readers)),
            )
        )
        self._touch(trash.at)

    def restore(self, now: datetime) -> tuple[Node, ...]:
        """Take it out of the trash, as it was when it went there; InvalidTransitionError if it
        does not lie there. Processing that ran then starts a new run with the nodes it had not
        finished (their jobs ended while it lay there); returns the nodes due now."""
        if self.trash is None:
            raise InvalidTransitionError(because(ReasonCode.NOT_IN_TRASH, id=str(self.id)))
        self.trash = None
        self._record(DocumentRestored(document_id=self.id, occurred_at=now))
        self._touch(now)
        if self.processing.status is ProcessingStatus.PROCESSING:
            return self._reset((), now)
        return ()

    def merged_on(self, into: DocumentId, title: str) -> None:
        """Lying in the trash merged into another document, which was restored without the
        versions it held of this one: they lie in `into` now, from which this one takes them
        back and with which it goes for good. InvalidTransitionError if it lies not there so."""
        trash = self.trash
        if trash is None or trash.reason is not TrashReason.MERGED:
            raise InvalidTransitionError(because(ReasonCode.NOT_IN_TRASH, id=str(self.id)))
        self.trash = replace(trash, detail={**trash.detail, **merged_detail(into, title)})

    def require_in_use(self) -> None:
        """InvalidTransitionError while it lies in the trash: it is read there, not changed."""
        if self.trash is not None:
            raise InvalidTransitionError(because(ReasonCode.IN_TRASH, id=str(self.id)))

    def delete(self, now: datetime, readers: Iterable[UserId] = ()) -> None:
        """Record the deletion; the caller removes the document from the repository.
        `readers`: the users who may read the document now, for the event."""
        self._record(
            DocumentDeleted(
                document_id=self.id, occurred_at=now, readers=tuple(dict.fromkeys(readers))
            )
        )

    @property
    def first_run_open(self) -> bool:
        """Its first run has not stopped yet: where it stops is its first lane, and what a
        person decides meanwhile is early (`first_runs.Verdict.EARLY`), nothing to judge."""
        return self.processing.run == 1 and self.first_lane is None

    # --- events ---------------------------------------------------------------------------------

    def pull_events(self) -> list[DocumentEvent]:
        """Hand over the recorded events and forget them."""
        events, self._events = self._events, []
        return events

    def _record(self, event: DocumentEvent) -> None:
        self._events.append(event)

    def _stopped(self, lane: Lane, now: datetime) -> None:
        """Processing stopped in `lane`; where the first run first stopped is kept for good."""
        if self.first_run_open:
            self.first_lane = lane
        self._set_lane(lane, now)

    def _set_lane(self, lane: Lane | None, now: datetime) -> None:
        if lane is self.lane:
            return
        old, self.lane = self.lane, lane
        self._record(LaneChanged(document_id=self.id, occurred_at=now, old=old, new=lane))
        if lane in (Lane.YELLOW, Lane.RED) or (lane is Lane.GREEN and self.reviews):
            self._record(ReviewRequired(document_id=self.id, occurred_at=now, lane=lane))

    def _touch(self, now: datetime) -> None:
        self.updated_at = require_utc(now, "updated_at")


def _pick[T](change: T | Unset, current: T) -> T:
    return current if isinstance(change, Unset) else change


def _definition(
    definitions: Mapping[FieldId, FieldDefinition], field_id: FieldId
) -> FieldDefinition:
    try:
        return definitions[field_id]
    except KeyError:
        raise NotFoundError("field", field_id) from None


def changed_fields(before: Document, after: Document) -> list[str]:
    """What a change set or removed, by the names of checks: the fields of `CHANGE_FIELDS` in
    their order, the space, then the custom fields (`field_key`) by id. What REST and MCP report
    of a change; a field a later version adds reaches both."""
    values: dict[str, tuple[object, object]] = {
        name: (getattr(before, attribute), getattr(after, attribute))
        for name, attribute in CHANGE_FIELDS.items()
    }
    values[SPACE] = (before.space_id, after.space_id)
    for id in sorted({*before.fields, *after.fields}, key=str):
        values[field_key(id)] = (before.fields.get(id), after.fields.get(id))
    return [name for name, (old, new) in values.items() if old != new]


def file_title(filename: str) -> str:
    """A file name without its extension (all of it if that leaves nothing)."""
    return PurePath(filename).stem or filename


def metadata_digest(document: Document) -> str:
    """A digest of the metadata a person confirms (`CONFIRMING`): contact, type, topic, tags,
    date and fields. Equal metadata, equal digest; any change of them changes it."""
    values = {
        CHANGE_FIELDS[CONTACT]: _text(document.contact_id),
        CHANGE_FIELDS[DOCUMENT_TYPE]: _text(document.document_type_id),
        CHANGE_FIELDS[TOPIC]: _text(document.topic_id),
        CHANGE_FIELDS[TAGS]: sorted(str(tag) for tag in document.tag_ids),
        CHANGE_FIELDS[DOCUMENT_DATE]: _text(document.document_date),
        CUSTOM_FIELDS: {str(id): field_to_json(value) for id, value in document.fields.items()},
    }
    assert set(values) == CONFIRMING
    data = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _text(value: object | None) -> str | None:
    return None if value is None else str(value)
