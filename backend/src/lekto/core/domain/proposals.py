"""Names proposed for master data by who may not create them: a contact, a document type or a
document tag that does not exist yet, proposed from a document (`ProposedAt`). One proposal per
kind and name, regardless of case (`key`): who proposes the same name from another document joins
it. Who may create the kind decides: creating the name, by any way, makes it done
(`Proposal.settle`), and Lekto then sets it in its documents where they hold none; or they
reject it with a note (`Proposal.reject`), which its proposers see at their documents. A rejected
name proposed again is open again.

Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.ids import DocumentId, ProposalId, UserId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import CONTACTS, DOCUMENT_TYPES, TAGS, TokenRight
from lekto.core.domain.validation import MAX_NAME, name_key, one_line, require_name, require_utc

MAX_NOTE = 500
"""Characters of the note a rejection gives."""

MAX_PROPOSAL_DOCUMENTS = 1000
"""Documents one proposal holds at most; a document past them is refused."""


class ProposalKind(StrEnum):
    """What a name is proposed as. A tag is a document tag: a topic must be enabled at a
    contact, a group is set at contacts and types, not at documents."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TAG = "tag"

    @property
    def right(self) -> TokenRight:
        """Who holds it sees the proposals of the kind and decides them: who may create it."""
        return _RIGHTS[self]


_RIGHTS = {
    ProposalKind.CONTACT: CONTACTS.create,
    ProposalKind.DOCUMENT_TYPE: DOCUMENT_TYPES.create,
    ProposalKind.TAG: TAGS.create,
}


PROPOSAL_RIGHTS = frozenset(_RIGHTS.values())
"""Who holds one of these decides proposals of some kind."""


def proposal_right(params: Mapping[str, object]) -> TokenRight:
    """Who may hear of a proposal whose notification carries `params`: who may create its kind
    (`proposal_kind`); for a kind it does not name, admins alone."""
    try:
        return ProposalKind(str(params.get(PROPOSAL_KIND))).right
    except ValueError:
        return TokenRight.ADMIN_MANAGE


def proposal_key(name: str) -> str:
    """What makes a name one proposal of its kind: regardless of case and of runs of white space
    (a proposal keeps its name on one line, `one_line`)."""
    return name_key(one_line(name))


PROPOSAL_KIND = "proposal_kind"
"""Key of the kind in the params of a proposal's notification (`push.PushKind.PROPOSALS`)."""
PROPOSAL_ID = "proposal_id"
"""Key of its id there."""
PROPOSED_NAME = "name"
"""Key of the name proposed there."""
PROPOSED_BY = "by"
"""Key of who proposed it there."""


class ProposalStatus(StrEnum):
    OPEN = "open"
    REJECTED = "rejected"
    DONE = "done"  # the name was created


@dataclass(frozen=True, kw_only=True)
class ProposedAt:
    """A document the name was proposed for, by whom and when. Lekto sets the name there as
    their change once it is created."""

    document_id: DocumentId
    user_id: UserId
    at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", require_utc(self.at, "at"))


@dataclass(kw_only=True)
class Proposal:
    id: ProposalId
    kind: ProposalKind
    name: str
    status: ProposalStatus
    documents: tuple[ProposedAt, ...]
    created_at: datetime
    decided_at: datetime | None = None  # when it was rejected or created
    decided_by: UserId | None = None  # who rejected or created it (None: none, or a preset)
    note: str = ""  # of a rejection
    made_id: UUID | None = None  # the contact, type or tag created from it
    version: int = 1

    def __post_init__(self) -> None:
        self.name = one_line(require_name(self.name, "proposed name", max_length=MAX_NAME))
        self.created_at = require_utc(self.created_at, "created_at")
        if self.decided_at is not None:
            self.decided_at = require_utc(self.decided_at, "decided_at")
        self.note = _note(self.note)

    @classmethod
    def create(
        cls, *, kind: ProposalKind, name: str, document: DocumentId, user: UserId, now: datetime
    ) -> Self:
        return cls(
            id=ProposalId(new_id()),
            kind=kind,
            name=name,
            status=ProposalStatus.OPEN,
            documents=(ProposedAt(document_id=document, user_id=user, at=now),),
            created_at=now,
        )

    @property
    def key(self) -> str:
        """What makes it one of its kind: its name regardless of case (`proposal_key`)."""
        return proposal_key(self.name)

    @property
    def proposers(self) -> frozenset[UserId]:
        return frozenset(item.user_id for item in self.documents)

    def at(self, document: DocumentId) -> ProposedAt | None:
        """Who proposed it for `document`, and when; None if nobody did."""
        return next((item for item in self.documents if item.document_id == document), None)

    def propose(self, document: DocumentId, user: UserId, now: datetime) -> bool:
        """`user` proposes it for `document` too. A rejected one is open again, without its
        note, with its documents; one created begins anew (its name went since), with this
        document alone: its documents were set. Whether it opened: then those who decide hear
        of it. Proposed for the document before, it stays as it was then."""
        opened = self.status is not ProposalStatus.OPEN
        if self.status is ProposalStatus.DONE:
            self.documents = ()
        if opened:
            self.status = ProposalStatus.OPEN
            self.decided_at = self.decided_by = self.made_id = None
            self.note = ""
        if self.at(document) is None:
            if len(self.documents) >= MAX_PROPOSAL_DOCUMENTS:
                raise ValidationError(
                    because(ReasonCode.INPUT_TOO_MANY, max=MAX_PROPOSAL_DOCUMENTS)
                )
            self.documents = (
                *self.documents,
                ProposedAt(document_id=document, user_id=user, at=now),
            )
        return opened

    def leave(self, document: DocumentId) -> bool:
        """`document` went for good: it is out of the proposal. Whether the proposal goes with
        it: an open one that holds no document any more (a decided one stays, as it was
        decided)."""
        self.documents = tuple(item for item in self.documents if item.document_id != document)
        return self.status is ProposalStatus.OPEN and not self.documents

    def reject(self, user: UserId, note: str, now: datetime) -> None:
        """`user` does not create it; its proposers see `note`. ConflictError unless open."""
        self._require_open()
        self.note = _note(note)
        self.status = ProposalStatus.REJECTED
        self.decided_at = require_utc(now, "decided_at")
        self.decided_by = user

    def settle(self, made: UUID, user: UserId | None, now: datetime) -> None:
        """The name was created as `made` by `user`: done, also when it was rejected before."""
        if self.status is ProposalStatus.DONE:
            raise ConflictError(because(ReasonCode.PROPOSAL_DECIDED, name=self.name))
        self.status = ProposalStatus.DONE
        self.note = ""
        self.decided_at = require_utc(now, "decided_at")
        self.decided_by = user
        self.made_id = made

    def _require_open(self) -> None:
        if self.status is not ProposalStatus.OPEN:
            raise ConflictError(because(ReasonCode.PROPOSAL_DECIDED, name=self.name))


def _note(note: str) -> str:
    text = note.strip() if isinstance(note, str) else ""
    if len(text) > MAX_NOTE:
        raise ValidationError(because(ReasonCode.INPUT_TOO_LONG, max=MAX_NOTE))
    return text
