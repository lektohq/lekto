"""Domain events. They are created by the aggregates and stored with the state change
(transactional outbox). Receivers recognise repeated deliveries by the event id. One is not
stored: `SearchMeaningReady` goes from the search straight to the searcher's event streams.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-events.md`.
"""

import datetime as dt
from dataclasses import dataclass, field, fields
from datetime import datetime
from typing import ClassVar

from lekto.core.domain.ids import (
    DocumentId,
    EventId,
    IntakeFolderId,
    MailboxId,
    ProposalId,
    SpaceId,
    UserId,
    new_id,
)
from lekto.core.domain.pipeline import Lane, Node, Outcome
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.resubmission import RESUBMISSION
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.trash import TrashReason
from lekto.core.domain.validation import require_utc

INTERNAL = {"internal": True}
"""The metadata of a field that only says who hears of an event: pushed events and webhook
requests do not carry it."""


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    type: ClassVar[str]
    occurred_at: datetime
    id: EventId = field(default_factory=lambda: EventId(new_id()))

    def __post_init__(self) -> None:
        object.__setattr__(self, "occurred_at", require_utc(self.occurred_at, "occurred_at"))

    def told(self) -> dict[str, object]:
        """What the event says to who hears of it (event streams): its fields but the
        `INTERNAL` ones."""
        return {
            item.name: getattr(self, item.name)
            for item in fields(self)
            if not item.metadata.get("internal")
        }


@dataclass(frozen=True, kw_only=True)
class SystemEvent(DomainEvent):
    """An event about no document: for the event streams that do not follow one, not for
    webhooks."""

    @property
    def right(self) -> TokenRight:
        """Who holds it hears of the event."""
        raise NotImplementedError

    @property
    def named(self) -> tuple[UserId, ...]:
        """Who hears of it without the right."""
        return ()


@dataclass(frozen=True, kw_only=True)
class DocumentEvent(DomainEvent):
    document_id: DocumentId

    @property
    def for_editors(self) -> bool:
        """Whether only who may edit the document hears of it, not who only reads it (event
        streams, webhooks): the review a rule asked of a green document, which its readers
        keep, and its resubmission."""
        return False


@dataclass(frozen=True, kw_only=True)
class DocumentReceived(DocumentEvent):
    type: ClassVar[str] = "document.received"


@dataclass(frozen=True, kw_only=True)
class NodeStarted(DocumentEvent):
    """A worker took the node up; again after a lost lease."""

    type: ClassVar[str] = "document.node_started"
    node: Node
    run: int


@dataclass(frozen=True, kw_only=True)
class NodeDeferred(DocumentEvent):
    """An attempt of the node failed with an error; the node waits and runs again at
    `retry_at`."""

    type: ClassVar[str] = "document.node_deferred"
    node: Node
    run: int
    retry_at: datetime

    def __post_init__(self) -> None:
        super().__post_init__()
        object.__setattr__(self, "retry_at", require_utc(self.retry_at, "retry_at"))


@dataclass(frozen=True, kw_only=True)
class NodeDelegated(DocumentEvent):
    """The node waits for answers to its tasks ("running externally"); `deadline`: when the
    last of its open tasks ends at the latest (None while they wait to be sent)."""

    type: ClassVar[str] = "document.node_delegated"
    node: Node
    run: int
    deadline: datetime | None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.deadline is not None:
            object.__setattr__(self, "deadline", require_utc(self.deadline, "deadline"))


@dataclass(frozen=True, kw_only=True)
class NodeCompleted(DocumentEvent):
    type: ClassVar[str] = "document.node_completed"
    node: Node
    run: int
    outcome: Outcome


@dataclass(frozen=True, kw_only=True)
class LaneChanged(DocumentEvent):
    """`None` means no lane: the document is being processed."""

    type: ClassVar[str] = "document.lane_changed"
    old: Lane | None
    new: Lane | None


@dataclass(frozen=True, kw_only=True)
class DocumentFiled(DocumentEvent):
    type: ClassVar[str] = "document.filed"
    space_id: SpaceId


@dataclass(frozen=True, kw_only=True)
class ReviewRequired(DocumentEvent):
    """The document waits in the inbox for its editors: uncertain (yellow), failed (red), or
    green under a review a rule asked for (`Document.ask_review`); of the green one only they
    hear (`for_editors`)."""

    type: ClassVar[str] = "document.review_required"
    lane: Lane

    @property
    def for_editors(self) -> bool:
        return self.lane is Lane.GREEN


@dataclass(frozen=True, kw_only=True)
class DateReached(DocumentEvent):
    """A date of the document reached its day `day` (in the time zone of `TZ`): its document
    date (`date` `document_date`), its resubmission (`resubmission`, which only its editors
    hear of: `for_editors`), its retention date (`retention`), a date field (`field.<key>`) or
    the start or end of a period field (`field.<key>.start`, `.end`). Once per document, date
    and day, from the daily run of the dates (`rules.dates`): today; the day of the run before,
    for a date set to it after that run; or a past day the run makes up for after it did not
    run."""

    type: ClassVar[str] = "document.date_reached"
    date: str
    day: dt.date  # the module: `date` is the field above

    @property
    def for_editors(self) -> bool:
        return self.date == RESUBMISSION

    def details(self) -> dict[str, str]:
        """What it says beyond its document, as JSON: the date and the day."""
        return {"date": self.date, "day": self.day.isoformat()}


@dataclass(frozen=True, kw_only=True)
class DocumentConfirmed(DocumentEvent):
    """A person confirmed the document in the inbox; processing goes on from there. `review`:
    it ended the review a rule asked of a green document (`Document.confirm_review`), which
    only its editors hear of (`for_editors`)."""

    type: ClassVar[str] = "document.confirmed"
    review: bool = field(default=False, metadata=INTERNAL)

    @property
    def for_editors(self) -> bool:
        return self.review


@dataclass(frozen=True, kw_only=True)
class DocumentMoved(DocumentEvent):
    """The document lies in another space (`space_id`): a person moved or handed it over
    (`by_person`), or processing or a rule did. `handed_over`: into the personal space of
    another user than the one who moved it (or, moved by processing or a rule, uploaded it)."""

    type: ClassVar[str] = "document.moved"
    space_id: SpaceId
    by_person: bool
    handed_over: bool


@dataclass(frozen=True, kw_only=True)
class DocumentUpdated(DocumentEvent):
    """What of the document changed (`fields`). `related`: for a changed relation (`relations`),
    the other document; only who may read both hears of it. Of a changed resubmission, which
    changes alone (`Document.resubmit`), only its editors hear (`for_editors`)."""

    type: ClassVar[str] = "document.updated"
    fields: tuple[str, ...]
    related: DocumentId | None = field(default=None, metadata=INTERNAL)

    @property
    def for_editors(self) -> bool:
        return self.fields == (RESUBMISSION,)


@dataclass(frozen=True, kw_only=True)
class DocumentDeleted(DocumentEvent):
    """`readers`: who could read the document when it was deleted."""

    type: ClassVar[str] = "document.deleted"
    readers: tuple[UserId, ...] = field(default=(), metadata=INTERNAL)


@dataclass(frozen=True, kw_only=True)
class DocumentTrashed(DocumentEvent):
    """The document lies in the trash (`domain.trash`): lists,
    searches and rules leave it out from now on. `readers`: who could read the document when
    it went there."""

    type: ClassVar[str] = "document.trashed"
    reason: TrashReason
    readers: tuple[UserId, ...] = field(default=(), metadata=INTERNAL)


@dataclass(frozen=True, kw_only=True)
class DocumentRestored(DocumentEvent):
    """The document came back out of the trash, as it was when it went there."""

    type: ClassVar[str] = "document.restored"


@dataclass(frozen=True, kw_only=True)
class DocumentHidden(DocumentEvent):
    """A person or a rule (`by_rule`) hid the document (`domain.hiding`): it is missing wherever
    people browse or count from now on."""

    type: ClassVar[str] = "document.hidden"
    by_rule: bool = False


@dataclass(frozen=True, kw_only=True)
class DocumentUnhidden(DocumentEvent):
    """A person showed the hidden document again."""

    type: ClassVar[str] = "document.unhidden"


@dataclass(frozen=True, kw_only=True)
class ClassifierTrained(SystemEvent):
    """A new model of the classifier was stored."""

    type: ClassVar[str] = "classifier.trained"
    number: int
    examples: int

    @property
    def right(self) -> TokenRight:
        return TokenRight.SYSTEM_READ


@dataclass(frozen=True, kw_only=True)
class MailboxFetched(SystemEvent):
    """A fetch of a mailbox ended: its page and the intake channels show what
    became of its mails anew. `mails`: the new mails it took in, `later`: the mails without a rule
    a rule switched on since took."""

    type: ClassVar[str] = "mailbox.fetched"
    mailbox_id: MailboxId
    mails: int = 0
    later: int = 0

    @property
    def right(self) -> TokenRight:
        return TokenRight.MANAGE_INTAKE


@dataclass(frozen=True, kw_only=True)
class IntakeFolderScanned(SystemEvent):
    """A run of an intake folder ended: its page and the intake channels show what became of
    its files anew. `files`: the files it took in."""

    type: ClassVar[str] = "intake_folder.scanned"
    folder_id: IntakeFolderId
    files: int = 0

    @property
    def right(self) -> TokenRight:
        return TokenRight.MANAGE_INTAKE


@dataclass(frozen=True, kw_only=True)
class ProposalChanged(SystemEvent):
    """A name was proposed, or a proposal was rejected or created (`domain.proposals`): the
    lists of proposals and the documents' reviews show it anew. Who decides it hears of it (who
    may create the kind), and its `proposers`."""

    type: ClassVar[str] = "proposal.changed"
    proposal_id: ProposalId
    proposal_kind: ProposalKind
    proposers: tuple[UserId, ...] = field(default=(), metadata=INTERNAL)

    @property
    def right(self) -> TokenRight:
        return self.proposal_kind.right

    @property
    def named(self) -> tuple[UserId, ...]:
        return self.proposers


@dataclass(frozen=True, kw_only=True)
class SearchMeaningReady(DomainEvent):
    """The meaning of a query that a search of `user_id` had to do without (it was not ready in
    time) is ready now: a search for it again takes the meaning into account. Not stored, for
    the user's event streams only (the API process that searched hands it on)."""

    type: ClassVar[str] = "search.meaning_ready"
    user_id: UserId = field(metadata=INTERNAL)
    query: str


DOCUMENT_EVENT_TYPES: dict[str, type[DocumentEvent]] = {
    kind.type: kind
    for kind in (
        DocumentReceived,
        NodeStarted,
        NodeDeferred,
        NodeDelegated,
        NodeCompleted,
        LaneChanged,
        ReviewRequired,
        DocumentConfirmed,
        DateReached,
        DocumentFiled,
        DocumentMoved,
        DocumentUpdated,
        DocumentDeleted,
        DocumentTrashed,
        DocumentRestored,
        DocumentHidden,
        DocumentUnhidden,
    )
}
"""The events about a document: those webhooks subscribe to."""

EVENT_TYPES: dict[str, type[DomainEvent]] = {
    **DOCUMENT_EVENT_TYPES,
    ClassifierTrained.type: ClassifierTrained,
    MailboxFetched.type: MailboxFetched,
    IntakeFolderScanned.type: IntakeFolderScanned,
    ProposalChanged.type: ProposalChanged,
}
