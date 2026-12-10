"""The source "period": the same contact and period (a field of type period). Of the same type
at another document date it is the correction of the original; of another type a companion (the
time sheet of a payslip's month). Not where their numbers tell they are two people's or about
two things (`apart`). The only one of a type sets the relation, several suggest it."""

from datetime import timedelta
from typing import ClassVar

from lekto.core.domain.documents import Document
from lekto.core.domain.ids import DocumentTypeId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.periods import Period
from lekto.core.domain.relations import EvidenceKind, RelationState
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.relation_sources import base
from lekto.core.services.relation_sources.base import Found, Seen, apart, kept_of

PERIOD_BEFORE = 31
PERIOD_AFTER = 400
"""Days before a period's start and after its end in which a document of that period is
looked for."""


class Periods:
    evidence: ClassVar[EvidenceKind] = EvidenceKind.PERIOD
    takes_over: ClassVar[bool] = False

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]:
        document = seen.document
        periods = [
            (id, value) for id, value in document.fields.items() if isinstance(value, Period)
        ]
        if not periods or document.contact_id is None or document.document_type_id is None:
            return []
        found: list[Found] = []
        for field, period in periods:
            others = await uow.documents.query(
                DocumentFilter(
                    contacts=frozenset({document.contact_id}),
                    document_dates=Period(
                        period.start - timedelta(days=PERIOD_BEFORE),
                        period.end + timedelta(days=PERIOD_AFTER),
                    ),
                ),
                limit=base.LIMIT,
            )
            same = [
                item for item in others if item.id != document.id and period in item.fields.values()
            ]
            facts = await kept_of(uow, same)
            same = [item for item in same if not apart(seen.kept, facts[item.id])]
            evidence: JsonObject = {
                "kind": self.evidence.value,
                "field_id": str(field),
                "period": period.notation,
            }
            by_type: dict[DocumentTypeId, list[Document]] = {}
            for item in same:
                kind = item.document_type_id
                # Of the same type only a correction: another document date, both dated.
                if kind is None or (
                    kind == document.document_type_id
                    and (
                        document.document_date is None
                        or item.document_date is None
                        or item.document_date == document.document_date
                    )
                ):
                    continue
                by_type.setdefault(kind, []).append(item)
            for items in by_type.values():
                state = RelationState.SET if len(items) == 1 else RelationState.SUGGESTED
                found += [Found(item, state, evidence) for item in items]
        return found
