"""What every source of relations shares: its interface, what it is given and what it gives,
and the questions all of them ask (`.knowledge/architecture/fact-kinds-and-relation-sources.md`).

A source knows only general traits: the contact, the type and whether it is a relation target,
the document date, fields of type period, the facts by the capabilities of their kinds, the
origin from a mail; never the name of a type or of a kind."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import ClassVar, Protocol

from lekto.core.domain.document_facts import DocumentFact, FactCriterion, FactState, HolderKind
from lekto.core.domain.documents import Document
from lekto.core.domain.identifiers import PERSON_ONLY_KINDS, TARGET_KINDS, IdentifierKind
from lekto.core.domain.ids import DocumentId, DocumentTypeId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.relations import EvidenceKind, RelationState, age
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork

LIMIT = 200
"""The most documents a source looks at for one value."""


@dataclass(frozen=True)
class Found:
    """A document a source relates the document with, how sure, and why."""

    other: Document
    state: RelationState
    evidence: JsonObject


@dataclass(frozen=True)
class Seen:
    """What a source is given: the document, its facts no person rejected, and the types that
    are relation targets."""

    document: Document
    kept: Sequence[DocumentFact]
    targets: frozenset[DocumentTypeId]


class Source(Protocol):
    """A source of relations: the documents it relates a document with (`find`).

    `evidence` is the kind of evidence it gives. A source that `takes_over` relates the
    documents of a star to its centre (the first of a matter, the relation target in force): a
    document that becomes the centre takes the relations of the others from the one before
    (`relating._taken_over`)."""

    evidence: ClassVar[EvidenceKind]
    takes_over: ClassVar[bool]

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]: ...


async def kept(uow: UnitOfWork, document: DocumentId) -> list[DocumentFact]:
    """The document's facts no person rejected."""
    return [
        fact
        for fact in await uow.document_facts.of_document(document)
        if fact.state is not FactState.REJECTED
    ]


async def kept_of(
    uow: UnitOfWork, documents: Iterable[Document]
) -> dict[DocumentId, list[DocumentFact]]:
    """`kept` for each of `documents` at once; one without facts has none."""
    facts = await uow.document_facts.of_documents([item.id for item in documents])
    return {
        item.id: [fact for fact in facts.get(item.id, []) if fact.state is not FactState.REJECTED]
        for item in documents
    }


def fits(document: Document, other: Document) -> bool | None:
    """Whether the two are of the same contact: None where one has none (then only a
    suggestion)."""
    if document.contact_id is None or other.contact_id is None:
        return None
    return document.contact_id == other.contact_id


def sure(fit: bool | None, alone: bool) -> RelationState:
    """Set for the only one of the same contact, else suggested."""
    return RelationState.SET if fit and alone else RelationState.SUGGESTED


async def with_fact(
    uow: UnitOfWork,
    document: Document,
    kind: IdentifierKind,
    value: str,
    *,
    document_types: frozenset[DocumentTypeId] | None = None,
) -> list[Document]:
    """The documents with the fact, of `document`'s contact where it has one (before the limit:
    the oldest of a long series count too), of `document_types` if given."""
    return await uow.documents.query(
        DocumentFilter(
            facts=(FactCriterion(kind=kind, value=value),),
            contacts=None if document.contact_id is None else frozenset({document.contact_id}),
            document_types=document_types or None,
        ),
        limit=LIMIT,
    )


def of_contact(documents: Iterable[Document], document: Document) -> list[Document]:
    """The documents of `document`'s contact; all of them where it has none."""
    return [
        item
        for item in documents
        if document.contact_id is None or item.contact_id == document.contact_id
    ]


def age_of(document: Document) -> tuple[date, datetime, str]:
    """Where the document stands in time, as relations point (`age`)."""
    return age((document.id, document.document_date, document.created_at))


def older(document: Document, other: Document) -> bool:
    """Whether `document` stands before `other` in time."""
    return age_of(document) < age_of(other)


IDENTITY_KINDS: frozenset[IdentifierKind] = TARGET_KINDS | PERSON_ONLY_KINDS
"""Numbers that tell whose a document is or what it is about: two payslips of one month with
different personnel numbers, or tax IDs, are two people's, not a correction of the other."""


def own(fact: DocumentFact) -> bool:
    """Whether the number is the document's own, not a third party's (a payee's customer number
    in the bookings of a statement): a third party's tells no target, sets no relation and
    keeps no two documents apart."""
    return fact.holder is None or fact.holder.kind is not HolderKind.THIRD_PARTY


def apart(mine: Sequence[DocumentFact], theirs: Sequence[DocumentFact]) -> bool:
    """Whether the two show different numbers of their own of a kind that tells whose they
    are."""
    for kind in IDENTITY_KINDS:
        own_values = {fact.value for fact in mine if fact.kind is kind and own(fact)}
        other = {fact.value for fact in theirs if fact.kind is kind and own(fact)}
        if own_values and other and not own_values & other:
            return True
    return False
