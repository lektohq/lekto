"""Relations between documents (`.knowledge/decisions/2026-10-25-relations.md`): a
directed link from the newer document to the older one it refers to (a reminder to its invoice, a
correction to the original, an invoice to its contract). Two documents stay two documents; relations
are n:m and have no kind of their own, the types at both ends give their sense.

A relation is set (sure), suggested (unsure: shown at the document, never yellow), or rejected
by a person (recognition does not suggest it again). It comes from a person or from Lekto,
with the evidence Lekto had (a shared number, a period). Only who reads both documents sees it;
who edits the newer and reads the older sets or removes it by hand.

The pair is stored in the order of when it was made; the direction is read from the documents'
dates now (`services.relations`), and a pair is looked up in either order.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-relations.md`."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from enum import StrEnum
from typing import ClassVar, Self

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, FieldId, UserId
from lekto.core.domain.json_value import (
    JsonObject,
    as_date,
    as_text,
    require_date,
    require_member,
    require_text,
    require_uuid,
)
from lekto.core.domain.periods import dated_day
from lekto.core.domain.validation import require_utc


class EvidenceKind(StrEnum):
    """What a relation Lekto made rests on; each has its class of `Evidence` (the web UI words
    each, revision 0071 reads them)."""

    MAIL = "mail"  # one mail brought both: it holds once made
    FACT = "fact"  # both carry the same number of one matter: an invoice, order or file number
    TARGET = "target"  # both are about the same contract, policy, meter, account or employment
    PERIOD = "period"  # both cover the same period of a field
    LETTER_DATE = "letter_date"  # one answers the other's letter of that day


@dataclass(frozen=True)
class MailEvidence:
    """The mail that brought both."""

    kind: ClassVar[EvidenceKind] = EvidenceKind.MAIL
    message_id: str | None
    subject: str

    @classmethod
    def from_json(cls, data: JsonObject) -> Self:
        return cls(as_text(data.get("message_id")), as_text(data.get("subject")) or "")

    def to_json(self) -> JsonObject:
        return {"kind": self.kind.value, "message_id": self.message_id, "subject": self.subject}


@dataclass(frozen=True)
class FactEvidence:
    """The number both carry, as it is printed."""

    kind: ClassVar[EvidenceKind] = EvidenceKind.FACT
    fact_kind: IdentifierKind
    value: str

    @classmethod
    def from_json(cls, data: JsonObject) -> Self:
        return cls(
            require_member(IdentifierKind, data.get("fact_kind"), "fact_kind"),
            require_text(data.get("value"), "value"),
        )

    def to_json(self) -> JsonObject:
        return {
            "kind": self.kind.value,
            "fact_kind": self.fact_kind.value,
            "value": self.value,
        }


@dataclass(frozen=True)
class TargetEvidence:
    """The number both carry that names the target (`number`), or the document date of the
    target in force (`since`); neither for a target of no contact."""

    kind: ClassVar[EvidenceKind] = EvidenceKind.TARGET
    number: FactEvidence | None = None
    since: date | None = None

    @classmethod
    def from_json(cls, data: JsonObject) -> Self:
        number = None if data.get("fact_kind") is None else FactEvidence.from_json(data)
        return cls(number, as_date(data.get("date")))

    def to_json(self) -> JsonObject:
        number = {} if self.number is None else self.number.to_json()
        since = {} if self.since is None else {"date": self.since.isoformat()}
        return {**number, **since, "kind": self.kind.value}


@dataclass(frozen=True)
class PeriodEvidence:
    """The period both cover (`periods.Period.notation`) and the document's field it is of."""

    kind: ClassVar[EvidenceKind] = EvidenceKind.PERIOD
    field_id: FieldId
    period: str

    @classmethod
    def from_json(cls, data: JsonObject) -> Self:
        return cls(
            FieldId(require_uuid(data.get("field_id"), "field_id")),
            require_text(data.get("period"), "period"),
        )

    def to_json(self) -> JsonObject:
        return {"kind": self.kind.value, "field_id": str(self.field_id), "period": self.period}


@dataclass(frozen=True)
class LetterDateEvidence:
    """The day of the letter one answers."""

    kind: ClassVar[EvidenceKind] = EvidenceKind.LETTER_DATE
    day: date

    @classmethod
    def from_json(cls, data: JsonObject) -> Self:
        return cls(require_date(data.get("date"), "date"))

    def to_json(self) -> JsonObject:
        return {"kind": self.kind.value, "date": self.day.isoformat()}


type Evidence = MailEvidence | FactEvidence | TargetEvidence | PeriodEvidence | LetterDateEvidence

_EVIDENCE: Mapping[str, type[Evidence]] = {
    item.kind.value: item
    for item in (MailEvidence, FactEvidence, TargetEvidence, PeriodEvidence, LetterDateEvidence)
}


def evidence_from_json(data: JsonObject) -> Evidence | None:
    """From what `evidence_to_json` made; None for `{}` and for what no class reads."""
    read = _EVIDENCE.get(as_text(data.get("kind")) or "")
    try:
        return None if read is None else read.from_json(data)
    except ValidationError:
        return None


def evidence_to_json(evidence: Evidence | None) -> JsonObject:
    """`evidence` as it is stored and logged; `{}` for none."""
    return {} if evidence is None else evidence.to_json()


class RelationOrigin(StrEnum):
    PERSON = "person"  # a person set it
    LEKTO = "lekto"  # Lekto recognised it (`relate`)


class RelationState(StrEnum):
    SET = "set"  # it holds
    SUGGESTED = "suggested"  # Lekto is unsure: a person decides
    REJECTED = "rejected"  # a person said it does not hold: not suggested again


@dataclass(frozen=True, kw_only=True)
class Relation:
    """`newer` refers to `older` (`bezieht sich auf`). `evidence`: what Lekto had, None
    for a person's. `decided_by`, `decided_at`, `decided_via`: the
    person who set, accepted or rejected it last, when, and through which API token."""

    newer: DocumentId
    older: DocumentId
    origin: RelationOrigin
    state: RelationState
    created_at: datetime
    evidence: Evidence | None = None
    decided_by: UserId | None = None
    decided_at: datetime | None = None
    decided_via: ViaToken | None = None

    def __post_init__(self) -> None:
        if self.newer == self.older:
            raise ValidationError("a document does not refer to itself")
        object.__setattr__(self, "created_at", require_utc(self.created_at, "created_at"))
        if self.decided_at is not None:
            object.__setattr__(self, "decided_at", require_utc(self.decided_at, "decided_at"))

    @property
    def key(self) -> tuple[DocumentId, DocumentId]:
        return self.newer, self.older

    @property
    def evidence_kind(self) -> EvidenceKind | None:
        return None if self.evidence is None else self.evidence.kind

    def other(self, document: DocumentId) -> DocumentId:
        """The other end of the relation, seen from `document`."""
        return self.older if document == self.newer else self.newer


type Aged = tuple[DocumentId, date | None, datetime]
"""A document's id, its document date and when it came in: what tells the older of two."""


def age(item: Aged, zone: tzinfo) -> tuple[date, datetime, str]:
    """Where a document stands in time: by the document date, else the day in `zone` (`TZ`) it
    came in; then when it came in and its id: no two stand at the same place."""
    id, dated, came = item
    return (dated_day(dated, came, zone), came, str(id))


def ordered(first: Aged, second: Aged, zone: tzinfo) -> tuple[DocumentId, DocumentId]:
    """Which of two documents is the newer and which the older (`age`); the newer first."""
    newer, older = sorted((first, second), key=lambda item: age(item, zone), reverse=True)
    return newer[0], older[0]
