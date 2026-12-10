"""The source "date": the day of a letter the document answers (a fact of a kind that dates a
document, `DATES_DOCUMENT`: "Ihr Schreiben vom 18.06.2026") as the document date of a document
of the same contact, and the documents of the contact that answer a letter of its date."""

from datetime import date
from typing import ClassVar

from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.identifiers import DATING_KINDS
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.periods import Period
from lekto.core.domain.relations import EvidenceKind, RelationState
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.relation_sources import base
from lekto.core.services.relation_sources.base import Found, Seen


class Dates:
    evidence: ClassVar[EvidenceKind] = EvidenceKind.LETTER_DATE
    takes_over: ClassVar[bool] = False

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]:
        document = seen.document
        if document.contact_id is None:
            return []
        contact = frozenset({document.contact_id})
        found: list[Found] = []
        for fact in seen.kept:
            if fact.kind not in DATING_KINDS:
                continue
            day = date.fromisoformat(fact.value)
            dated = [
                item
                for item in await uow.documents.query(
                    DocumentFilter(contacts=contact, document_dates=Period.day(day)),
                    limit=base.LIMIT,
                )
                if item.id != document.id
            ]
            evidence: JsonObject = {"kind": self.evidence.value, "date": fact.value}
            state = RelationState.SET if len(dated) == 1 else RelationState.SUGGESTED
            found += [Found(item, state, evidence) for item in dated]
        if document.document_date is not None:
            day_value = document.document_date.isoformat()
            same_day = await uow.documents.query(
                DocumentFilter(contacts=contact, document_dates=Period.day(document.document_date)),
                limit=base.LIMIT,
            )
            evidence = {"kind": self.evidence.value, "date": day_value}
            state = RelationState.SET if len(same_day) <= 1 else RelationState.SUGGESTED
            for kind in DATING_KINDS:
                referring = await uow.documents.query(
                    DocumentFilter(
                        contacts=contact, facts=(FactCriterion(kind=kind, value=day_value),)
                    ),
                    limit=base.LIMIT,
                )
                found += [
                    Found(item, state, evidence) for item in referring if item.id != document.id
                ]
        return found
