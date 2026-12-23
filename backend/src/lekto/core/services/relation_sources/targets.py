"""The source "relation target": the document of a type that is a relation target (a contract,
a policy; `DocumentType.relation_target`) in force for a document of the same contact: of the
targets whose numbers do not tell another one (`apart`), those that share a number naming what
it is about (`NAMES_TARGET`: a contract, meter or personnel number) if any, the youngest up to
the document's date. A shared number sets the relation, the only target of the contact does
too; else it is suggested. A target finds the documents it is in force for, until a younger one
takes over (`takes_over`). Two targets sharing a number that is not one for all of a contact's
targets (a customer number) are suggested to each other. A third party's number (in the
bookings of a statement) tells no target and sets nothing."""

from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import ClassVar

from lekto.core.domain.document_facts import DocumentFact
from lekto.core.domain.documents import Document
from lekto.core.domain.identifiers import TARGET_KINDS, type_of
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.relations import EvidenceKind, RelationState
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services.relation_sources import base
from lekto.core.services.relation_sources.base import (
    Found,
    Seen,
    apart,
    fits,
    kept_of,
    own,
    sure,
)

EVIDENCE = EvidenceKind.TARGET


class Targets:
    evidence: ClassVar[EvidenceKind] = EVIDENCE
    takes_over: ClassVar[bool] = True

    async def find(self, uow: UnitOfWork, seen: Seen) -> list[Found]:
        if not seen.targets:
            return []
        if seen.document.document_type_id in seen.targets:
            return [*await _between(uow, seen), *await _governed(uow, seen)]
        return await _governing(uow, seen)


def _naming(fact: DocumentFact) -> bool:
    """A number naming a target that is the document's own: a third party's tells none."""
    return fact.kind in TARGET_KINDS and own(fact)


def _narrowing(fact: DocumentFact) -> bool:
    """A number that tells which target: the document's own naming a target, not one for all
    of a contact's."""
    return _naming(fact) and not type_of(fact.kind).spans_targets


def current(
    document: Document,
    kept: Sequence[DocumentFact],
    targets: Sequence[tuple[Document, Sequence[DocumentFact]]],
    age: Callable[[Document], tuple[date, datetime, str]],
) -> Found | None:
    """The target in force for `document` among `targets` (each with its kept facts), by where
    each stands in time (`Seen.age`)."""
    pool = [
        (target, facts)
        for target, facts in targets
        if target.id != document.id
        and fits(document, target) is not False
        and not apart(kept, facts)
    ]
    mine = {fact.key for fact in kept if _narrowing(fact)}
    shared = [(target, facts) for target, facts in pool if mine & {fact.key for fact in facts}]
    chosen = shared or pool
    before = [target for target, _ in chosen if age(target) <= age(document)]
    if before:
        target = max(before, key=age)
    elif shared:
        # Before the first target: the first that shares its number.
        target = min((item for item, _ in shared), key=age)
    else:
        return None
    theirs = {fact.key for fact in dict((item.id, facts) for item, facts in chosen)[target.id]}
    common = next((fact for fact in kept if _naming(fact) and fact.key in theirs), None)
    evidence: JsonObject = {"kind": EVIDENCE.value}
    if common is not None:
        evidence |= {"fact_kind": common.kind.value, "value": common.shown}
    elif target.document_date is not None:
        evidence["date"] = target.document_date.isoformat()
    return Found(target, sure(fits(document, target), bool(shared) or len(pool) == 1), evidence)


async def _targets_of(uow: UnitOfWork, seen: Seen) -> list[tuple[Document, Sequence[DocumentFact]]]:
    """The targets of the document's contact, each with its kept facts; without a contact those
    of any contact that share one of its own numbers naming a target."""
    document = seen.document
    if document.contact_id is not None:
        targets = await uow.documents.query(
            DocumentFilter(contacts=frozenset({document.contact_id}), document_types=seen.targets),
            limit=base.LIMIT,
        )
    else:
        found: dict[DocumentId, Document] = {}
        for fact in seen.kept:
            if _naming(fact):
                for item in await base.with_fact(
                    uow, document, fact.kind, fact.value, document_types=seen.targets
                ):
                    found[item.id] = item
        targets = list(found.values())
    facts = await kept_of(uow, targets)
    return [(item, facts[item.id]) for item in targets]


async def _governing(uow: UnitOfWork, seen: Seen) -> list[Found]:
    """For a document of another type: the target in force for it."""
    found = current(seen.document, seen.kept, await _targets_of(uow, seen), seen.age)
    return [] if found is None else [found]


async def _governed(uow: UnitOfWork, seen: Seen) -> list[Found]:
    """For a target: the documents of other types it is in force for. Without a contact, those
    that share one of its own numbers naming a target as their own, as suggestions."""
    document = seen.document
    if document.contact_id is None:
        mine = {fact.key for fact in seen.kept if _naming(fact)}
        others: dict[DocumentId, Document] = {}
        for fact in seen.kept:
            if _naming(fact):
                for item in await base.with_fact(uow, document, fact.kind, fact.value):
                    if item.document_type_id not in seen.targets:
                        others[item.id] = item
        theirs = await kept_of(uow, others.values())
        evidence: JsonObject = {"kind": EVIDENCE.value}
        return [
            Found(item, RelationState.SUGGESTED, evidence)
            for item in others.values()
            if mine & {fact.key for fact in theirs[item.id] if _naming(fact)}
        ]
    targets = await _targets_of(uow, seen)
    documents = [
        item
        for item in await uow.documents.query(
            DocumentFilter(contacts=frozenset({document.contact_id})), limit=base.LIMIT
        )
        if item.document_type_id not in seen.targets
    ]
    facts = await kept_of(uow, documents)
    found: list[Found] = []
    for item in documents:
        governing = current(item, facts[item.id], targets, seen.age)
        if governing is not None and governing.other.id == document.id:
            found.append(Found(item, governing.state, governing.evidence))
    return found


async def _between(uow: UnitOfWork, seen: Seen) -> list[Found]:
    """For a target: the other targets that share a number of it that tells which (not a
    customer number), as suggestions."""
    document = seen.document
    found: list[Found] = []
    for fact in seen.kept:
        if not _narrowing(fact):
            continue
        evidence: JsonObject = {
            "kind": EVIDENCE.value,
            "fact_kind": fact.kind.value,
            "value": fact.shown,
        }
        found += [
            Found(item, RelationState.SUGGESTED, evidence)
            for item in await base.with_fact(
                uow, document, fact.kind, fact.value, document_types=seen.targets
            )
            if item.id != document.id and fits(document, item) is not False
        ]
    return found
