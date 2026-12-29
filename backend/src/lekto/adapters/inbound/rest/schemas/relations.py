"""The relations between documents (`GET /documents/{id}/relations`)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field

from lekto.adapters.inbound.schemas import RequestBody, ResponseBody
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.relations import (
    Evidence,
    EvidenceKind,
    FactEvidence,
    LetterDateEvidence,
    MailEvidence,
    PeriodEvidence,
    RelationOrigin,
    RelationState,
    TargetEvidence,
)
from lekto.core.services.relations import DocumentRelations, Related

_Date = date  # for a field named `date`


class RelatedDocumentOut(ResponseBody):
    """The document at the other end of a relation, as a list shows it."""

    id: UUID
    title: str
    document_type_id: UUID | None
    contact_id: UUID | None
    document_date: date | None
    in_trash: bool = Field(
        default=False, description="It lies in the trash: read only, and the relation with it."
    )
    hidden: bool = Field(
        default=False, description="It is hidden (`PUT /documents/{id}/hidden`): shown dimmed."
    )


class MailEvidenceOut(ResponseBody):
    """One mail brought both documents."""

    kind: Literal[EvidenceKind.MAIL]
    message_id: str | None
    subject: str


class FactEvidenceOut(ResponseBody):
    """Both carry the same number of one matter: an invoice, order or file number."""

    kind: Literal[EvidenceKind.FACT]
    fact_kind: IdentifierKind
    value: str = Field(description="The number as it is printed.")


class TargetEvidenceOut(ResponseBody):
    """Both are about the same contract, policy, meter, account or employment."""

    kind: Literal[EvidenceKind.TARGET]
    fact_kind: IdentifierKind | None = Field(
        description="The kind of the number both carry; null without one."
    )
    value: str | None = Field(description="The number as it is printed; null without one.")
    date: _Date | None = Field(
        description="Without a number: the document date of the target in force."
    )


class PeriodEvidenceOut(ResponseBody):
    """Both cover the same period."""

    kind: Literal[EvidenceKind.PERIOD]
    field_id: UUID = Field(description="The field of type `period`.")
    period: str = Field(description="The period as a field's value has it.", examples=["2026-09"])


class LetterDateEvidenceOut(ResponseBody):
    """One answers the other's letter of that day."""

    kind: Literal[EvidenceKind.LETTER_DATE]
    date: _Date


EvidenceOut = Annotated[
    MailEvidenceOut
    | FactEvidenceOut
    | TargetEvidenceOut
    | PeriodEvidenceOut
    | LetterDateEvidenceOut,
    Field(discriminator="kind"),
]


def evidence_out(evidence: Evidence | None) -> EvidenceOut | None:
    match evidence:
        case None:
            return None
        case MailEvidence(message_id, subject):
            return MailEvidenceOut(kind=EvidenceKind.MAIL, message_id=message_id, subject=subject)
        case FactEvidence(fact_kind, value):
            return FactEvidenceOut(kind=EvidenceKind.FACT, fact_kind=fact_kind, value=value)
        case TargetEvidence(number, since):
            return TargetEvidenceOut(
                kind=EvidenceKind.TARGET,
                fact_kind=None if number is None else number.fact_kind,
                value=None if number is None else number.value,
                date=since,
            )
        case PeriodEvidence(field_id, period):
            return PeriodEvidenceOut(kind=EvidenceKind.PERIOD, field_id=field_id, period=period)
        case LetterDateEvidence(day):
            return LetterDateEvidenceOut(kind=EvidenceKind.LETTER_DATE, date=day)


class RelatedOut(ResponseBody):
    document: RelatedDocumentOut
    origin: RelationOrigin = Field(description="`person` set it, `lekto` recognised it.")
    state: RelationState = Field(description="`set`, or `suggested` (a person decides).")
    evidence: EvidenceOut | None = Field(
        description="What Lekto had, by its `kind`; null for a person's."
    )
    created_at: datetime
    decided_at: datetime | None = Field(description="When a person last decided it.")
    changeable: bool = Field(
        description="Whether the caller edits the newer of the two: then they accept, reject or "
        "remove it."
    )

    @classmethod
    def of(cls, item: Related) -> RelatedOut:
        other, relation = item.other, item.relation
        return cls(
            document=RelatedDocumentOut(
                id=other.id,
                title=other.title,
                document_type_id=other.document_type_id,
                contact_id=other.contact_id,
                document_date=other.document_date,
                in_trash=other.trash is not None,
                hidden=other.hidden is not None,
            ),
            origin=relation.origin,
            state=relation.state,
            evidence=evidence_out(relation.evidence),
            created_at=relation.created_at,
            decided_at=relation.decided_at,
            changeable=item.changeable,
        )


class RelationsOut(ResponseBody):
    """The relations of a document whose other end the caller reads."""

    refers_to: list[RelatedOut] = Field(
        description="The older documents it refers to (bezieht sich auf), the newest first."
    )
    referred_by: list[RelatedOut] = Field(
        description="The newer documents that refer to it (darauf beziehen sich)."
    )
    suggested: list[RelatedOut] = Field(
        description="Relations Lekto suggests in either direction: a person accepts or rejects "
        "them."
    )
    editable: bool = Field(
        description="Whether the caller edits the document: then they relate it with another "
        "(the newer of the two must be one they edit, 403 otherwise)."
    )

    @classmethod
    def of(cls, relations: DocumentRelations) -> RelationsOut:
        return cls(
            refers_to=[RelatedOut.of(item) for item in relations.refers_to],
            referred_by=[RelatedOut.of(item) for item in relations.referred_by],
            suggested=[RelatedOut.of(item) for item in relations.suggested],
            editable=relations.editable,
        )


class RelateIn(RequestBody):
    """The document to relate the document with; Lekto points the relation from the newer to the
    older."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"document_id": "01999d5e-4444-7c1e-b6a3-2f4d5e6f7a8b"}]},
    )

    document_id: UUID
