"""The source "same value": a number of a kind that links documents (`LINKS_DOCUMENTS`: an
invoice, order or file number) the same contact's documents share; each relates to the oldest
of them, which starts the matter (a star, not each with each: ten letters of one claim are nine
relations; the reminder relates to its invoice). The oldest finds the others; one older still
starts it anew (`takes_over`). A long number only one other contact's documents carry relates
the first of each as a suggestion: a debt collector's letter and the invoice it is about."""

from typing import ClassVar

from lekto.core.domain.document_facts import DocumentFact, FactCriterion
from lekto.core.domain.documents import Document
from lekto.core.domain.identifiers import Capability, kinds_with
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.relations import EvidenceKind, RelationState
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.relation_sources import base
from lekto.core.services.relation_sources.base import Found, Seen, fits, sure

LINKING_KINDS = frozenset(kinds_with(Capability.LINKS_DOCUMENTS))
"""The numbers the same on several documents make one matter: invoice, order, file number."""

LINK_DIGITS = 4
"""The fewest digits a number needs to join a matter (a clerk's initials join none)."""

ACROSS_LENGTH = 6
"""The fewest characters a number needs to relate documents of two contacts."""


class SameValue:
    evidence: ClassVar[EvidenceKind] = EvidenceKind.FACT
    takes_over: ClassVar[bool] = True

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]:
        document = seen.document
        found: list[Found] = []
        for fact in seen.kept:
            if fact.kind not in LINKING_KINDS or sum(c.isdigit() for c in fact.value) < LINK_DIGITS:
                continue
            evidence: JsonObject = {
                "kind": self.evidence.value,
                "fact_kind": fact.kind.value,
                "value": fact.shown,
            }
            shared = await base.with_fact(uow, document, fact.kind, fact.value)
            # As many as the limit: no matter.
            if len(shared) >= base.LIMIT:
                continue
            others = [
                item
                for item in shared
                if item.id != document.id and fits(document, item) is not False
            ]
            first = min(others, key=seen.age) if others else None
            if first is not None and seen.age(first) <= seen.age(document):
                found.append(Found(first, sure(fits(document, first), True), evidence))
                continue
            found += [Found(item, sure(fits(document, item), True), evidence) for item in others]
            found += [
                Found(item, RelationState.SUGGESTED, evidence)
                for item in await _across(uow, seen, fact)
            ]
        return found


async def _across(uow: UnitOfWork, seen: Seen, fact: DocumentFact) -> list[Document]:
    """For the first document of its contact with `fact`: the first of the one other contact
    whose documents carry it too, if the number is long enough to tell (`ACROSS_LENGTH`)."""
    document = seen.document
    if document.contact_id is None or len(fact.value) < ACROSS_LENGTH:
        return []
    anywhere = await uow.documents.query(
        DocumentFilter(facts=(FactCriterion(kind=fact.kind, value=fact.value),)),
        limit=base.LIMIT,
    )
    elsewhere = [
        item
        for item in anywhere
        if item.contact_id is not None and item.contact_id != document.contact_id
    ]
    if len(anywhere) >= base.LIMIT or len({item.contact_id for item in elsewhere}) != 1:
        return []
    return [min(elsewhere, key=seen.age)]
