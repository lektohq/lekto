"""What Lekto takes from a mail (`.knowledge/decisions/2026-11-04-mail.md`, decisions 6, 9 to 11).

A mail that only wraps an attached mail is unwrapped, layer by layer, to the innermost (at most
`MAX_FORWARDS`: one attached deeper is an attachment of the last, `mail_message`); its forwarders
form the chain of its origin. A mail with several attached mails gives a letter of each, and one of
its own where it has text of its own. Of a letter Lekto takes its text (as the `.eml` it stands in,
set as PDF) and its attachments it can read (PDF, images, mails), small images aside (logos,
signatures); the rest stays and the head of the PDF names it ("Nicht übernommen").

Why it is built so: `.knowledge/architecture/lekto-reasons-core-mail.md`.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid5

from lekto.core.domain import media_types
from lekto.core.domain.ids import (
    DocumentId,
    DocumentTypeId,
    MailboxId,
    MailRecordId,
    MailRuleId,
    SpaceId,
    UserId,
)
from lekto.core.domain.mail import MailStep, StepOutcome
from lekto.core.domain.mail_message import MAX_FORWARDS, Address, MailMessage, MailPart
from lekto.core.domain.mail_traits import Importance, MailMarks
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.validation import require_utc

HEADROOM = 1024 * 1024
"""Bytes a mail has beyond its attachments: its header, its text."""


def mail_limit(upload_max: int) -> int:
    """The largest mail Lekto fetches: one whose attachment is as large as an upload may be
    (`LEKTO_API_MAX_UPLOAD_SIZE`), in Base64 (a third larger), with its header and text. A larger
    one is not fetched; its record and the mailbox say so."""
    return upload_max * 4 // 3 + HEADROOM


MAX_ATTACHMENTS = 100
"""The attachments of one letter Lekto makes documents of at most; the others are named in the
head of its cover letter, as those it cannot read."""

SMALL_IMAGE = 20 * 1024
"""An image smaller than this (bytes) is a logo or a signature: left out without a word."""
SMALL_EDGE = 300
"""So is one whose longer edge has fewer pixels than this, whatever its bytes."""


@dataclass(frozen=True)
class Letter:
    """A mail Lekto takes as one cover letter with its attachments. `forwarded_by`: who
    forwarded it, outermost first; `outer`: the wrapping mail's own text beside the others."""

    message: MailMessage
    forwarded_by: tuple[Address, ...] = ()
    outer: bool = False

    @property
    def taken(self) -> tuple[MailPart, ...]:
        """The attachments Lekto takes: those it can read, the first `MAX_ATTACHMENTS`."""
        return self._parted[0]

    @property
    def left(self) -> tuple[MailPart, ...]:
        """Attachments Lekto cannot read or takes no more of, named in the head of the cover
        letter, in the mail's order."""
        return self._parted[1]

    @property
    def _parted(self) -> tuple[tuple[MailPart, ...], tuple[MailPart, ...]]:
        taken: list[MailPart] = []
        left: list[MailPart] = []
        for part in self.message.attachments:
            if kept(part):
                fits = len(taken) < MAX_ATTACHMENTS and readable(part)
                (taken if fits else left).append(part)
        return tuple(taken), tuple(left)


def attachments_left(message: MailMessage) -> Reason | None:
    """The note on a mail's record that Lekto took no more of its attachments: how many it could
    read beyond `MAX_ATTACHMENTS` in a letter, across its letters; None for none."""
    count = sum(
        sum(1 for part in letter.message.attachments if kept(part) and readable(part))
        - len(letter.taken)
        for letter in letters(message)
    )
    if count == 0:
        return None
    return because(ReasonCode.MAIL_ATTACHMENTS_LEFT, count=count, max=MAX_ATTACHMENTS)


def readable(part: MailPart) -> bool:
    """A file Lekto takes: by its content, as an upload."""
    return media_types.detect(part.data[: media_types.SNIFF_SIZE]) is not None


def kept(part: MailPart) -> bool:
    """Not a small image (a logo, a signature): one of fewer than `SMALL_IMAGE` bytes, or
    whose head names a longer edge of fewer than `SMALL_EDGE` pixels."""
    if not part.media_type.startswith("image/"):
        return True
    if len(part.data) < SMALL_IMAGE:
        return False
    size = part.pixels
    return size is None or max(size) >= SMALL_EDGE


def letters(message: MailMessage) -> list[Letter]:
    """The letters of a mail: unwrapped, and one for each of several attached mails."""
    chain: list[Address] = []
    current = message
    while len(current.messages) == 1 and not current.attachments and len(chain) < MAX_FORWARDS:
        chain.extend(current.sender[:1])
        current = current.messages[0]
    if not current.messages:
        return [Letter(current, tuple(chain))]
    found = []
    if _has_text(current) or current.attachments:
        found.append(Letter(current, tuple(chain), outer=True))
    for inner in current.messages:
        for letter in letters(inner):
            found.append(
                Letter(letter.message, (*chain, *current.sender[:1], *letter.forwarded_by))
            )
    return found


def taken_names(message: MailMessage) -> tuple[str, ...]:
    """The names of the attachments Lekto takes of a mail, across its letters (empty for one
    without a name)."""
    return tuple(part.filename or "" for letter in letters(message) for part in letter.taken)


def _has_text(message: MailMessage) -> bool:
    return bool((message.text or "").strip()) or bool((message.html or "").strip())


class MailParts(StrEnum):
    """What of a mail a rule takes."""

    ALL = "all"  # the text and the attachments
    ATTACHMENTS = "attachments"
    TEXT = "text"
    NOTHING = "nothing"


@dataclass(frozen=True, kw_only=True)
class MailDecision:
    """What becomes of a mail: taken for `user` (into `space`, else their personal one), which
    parts, the type of the text (`body_type_id`, none: open), and the steps on the server
    afterwards, in order. `rule` and `rule_id`: the rule that decided; None for the mailbox's
    fallback."""

    user_id: UserId | None  # none when it takes nothing
    space_id: SpaceId | None = None
    parts: MailParts = MailParts.ALL
    body_type_id: DocumentTypeId | None = None
    after: tuple[MailStep, ...] = ()
    rule: str | None = None
    rule_id: MailRuleId | None = None


KEPT_RECORDS = 500
"""A mailbox's records that keep what the mail's head said: the dry run of a
mail rule looks at the latest fifty, a rule switched on later takes the mails without a rule
among them (only these); the rest let go of it (`MailRecord.forget`) and stay, so no mail is
fetched twice."""


def room_left(latest: Sequence[MailRecord]) -> int:
    """How many more mails a mailbox may read that takes none (no rule switched on, no fallback)
    before the oldest waiting one of its `latest` records (`KEPT_RECORDS` at most, the latest
    first) would let go of its head: a rule switched on later would not take it then."""
    waiting = [place for place, record in enumerate(latest, 1) if record.waiting]
    return KEPT_RECORDS - max(waiting, default=0)


# The namespace of the records' ids (UUID v5); it never changes.
_RECORDS = UUID("97260f53-1afd-57cc-9c58-5e76a4079414")


def record_id(mailbox: MailboxId, folder: str, uidvalidity: int, uid: int) -> MailRecordId:
    """The id of the record of the mail at `uid` in `folder` under `uidvalidity`: the same at
    every fetch of it. A mail taken again after an interrupted run keeps its record, and the
    origins of the documents both runs made name that one record."""
    key = json.dumps([str(mailbox), folder, uidvalidity, uid])
    return MailRecordId(uuid5(_RECORDS, key))


class MailOutcome(StrEnum):
    """What became of a fetched mail."""

    TAKEN = "taken"  # documents made (or found: duplicates)
    NO_RULE = "no_rule"  # no rule took it, and the fallback takes nothing
    NOTHING = "nothing"  # taken, but nothing in it to take
    KNOWN = "known"  # its Message-ID came before (another folder or mailbox)
    TOO_LARGE = "too_large"
    FAILED = "failed"


TAKEN_OUTCOMES = frozenset({MailOutcome.TAKEN, MailOutcome.NOTHING})
"""What became of a mail that was taken: another mail with its Message-ID is `KNOWN`. One no rule
took, or that failed, may still be taken in another folder or mailbox."""


@dataclass(kw_only=True)
class MailRecord:
    """A mail Lekto fetched from a mailbox's folder: it is not fetched again (by the folder's
    UIDVALIDITY and its UID), nor taken again once taken (by its Message-ID across folders and
    mailboxes, `TAKEN_OUTCOMES`)."""

    id: MailRecordId
    mailbox_id: MailboxId
    folder: str
    uidvalidity: int
    uid: int
    message_id: str | None
    sender: str
    subject: str
    sent_at: datetime | None
    arrived_at: datetime
    size: int
    outcome: MailOutcome
    reason: Reason | None = None
    rule: str | None = None
    documents: int = 0
    fetched_at: datetime
    senders: tuple[str, ...] = ()
    """The sender's addresses and names, as the conditions of a mail rule look at them."""
    recipients: tuple[str, ...] = ()
    """The addresses and names it went to (To, Cc), likewise."""
    attachments: tuple[str, ...] = ()
    """The names of the attachments Lekto takes of it (empty for one without a name)."""
    to: tuple[str, ...] = ()
    """The addresses and names in To, as `recipients`; Cc likewise."""
    cc: tuple[str, ...] = ()
    importance: Importance | None = None
    """As its header gave it; none for a mail fetched before Lekto read it, or too large."""
    marks: MailMarks | None = None
    """Its keywords and flag on the server when it was fetched; none likewise."""
    forgotten_at: datetime | None = None
    """When the record let go of what the mail's head said (`forget`); none while it keeps it."""
    rule_id: MailRuleId | None = None
    """The rule that took it (`rule`: its name then); none for the fallback or no rule."""
    decided_at: datetime | None = None
    """When a rule or the fallback took it: at its fetch, or later, when a rule switched on
    afterwards took it from the mails no rule had taken."""
    steps: tuple[StepOutcome, ...] = ()
    """The steps on the mail on the server, in order, each with why it failed (none: done)."""
    gone_at: datetime | None = None
    """When a fetch found it no longer in its folder while no rule had taken it."""
    steps_due: tuple[MailStep, ...] = ()
    """The steps on the server still to run: stored with what became of the mail, emptied when
    they ran. A fetch interrupted in between leaves them to the next."""

    def __post_init__(self) -> None:
        require_utc(self.fetched_at, "fetched_at")

    def forget(self, *, now: datetime) -> None:
        """Let go of what the mail's head said: sender, subject, recipients, attachments,
        importance, marks and the reason. The record stays, with its UIDs, Message-ID and
        outcome: the mail is still not fetched twice."""
        require_utc(now, "now")
        self.sender = ""
        self.subject = ""
        self.reason = None
        self.senders = ()
        self.recipients = ()
        self.to = ()
        self.cc = ()
        self.attachments = ()
        self.importance = None
        self.marks = None
        self.forgotten_at = now

    @property
    def later(self) -> bool:
        """Whether a later fetch took it: a rule switched on after it came."""
        return self.decided_at is not None and self.decided_at > self.fetched_at

    @property
    def waiting(self) -> bool:
        """Whether a rule may still take it: no rule took it, it lies in its folder, and the
        record keeps what the mail's head said (the latest `KEPT_RECORDS`)."""
        return (
            self.outcome is MailOutcome.NO_RULE
            and self.gone_at is None
            and self.forgotten_at is None
        )


SETTLED = (
    "outcome",
    "reason",
    "rule",
    "rule_id",
    "documents",
    "decided_at",
    "steps",
    "gone_at",
    "steps_due",
)
"""What a record's `MailRecordRepository.settle` stores: what became of the mail."""


class OriginRole(StrEnum):
    COVER = "cover"  # the letter's text
    ATTACHMENT = "attachment"


@dataclass(kw_only=True)
class MailOrigin:
    """Where a document came from: the mail, the mailbox and the rule that took it. `letter`
    numbers the letters of the mail (`letters`); an outer one (`outer`) refers to the others.
    `related`: documents Lekto had already that a cover letter refers to (duplicates)."""

    document_id: DocumentId
    record_id: MailRecordId
    mailbox_id: MailboxId
    mailbox: str
    rule: str | None
    role: OriginRole
    letter: int
    outer: bool = False
    message_id: str | None
    sender: tuple[Address, ...]
    to: tuple[Address, ...]
    cc: tuple[Address, ...]
    subject: str
    sent_at: datetime | None
    arrived_at: datetime
    forwarded_by: tuple[Address, ...] = ()
    filename: str | None = None
    related: tuple[DocumentId, ...] = field(default_factory=tuple)
    body_type_id: DocumentTypeId | None = None
    """The type the cover letter gets (the rules node sets it, before the document rules)."""
    importance: Importance | None = None
    """The letter's importance, as its header gives it; none for a document taken before."""
    marks: MailMarks | None = None
    """The keywords and flag the mail had on the server when it was fetched; none likewise."""

    @property
    def id(self) -> DocumentId:
        return self.document_id
