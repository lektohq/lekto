"""Recognising the relations of a document (the node `relate`;
`.knowledge/decisions/2026-10-25-relations.md`, decisions 7 to 9): the older documents it refers to,
and the newer ones already there that refer to it, from what both show. The sources are modules
of their own (`relation_sources`): the same value, the relation target in force, the period,
the day of a letter, the mail.

What holds for all of them: a source that finds exactly one document of the same contact sets
the relation; several, or a document without a contact, give suggestions; a document of another
contact is none, but for a long number only one other contact's documents carry. A relation
never makes a document yellow. A pair a person decided, or Lekto related before, stays as it
is: only a suggestion of Lekto's becomes set when a source is sure now. Relations go from the
newer to the older document, whichever of the two came in first. A relation with a document in
the trash stays as it is, until that one is restored or deleted for good.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-relations.md`."""

from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lekto.core.domain.classification import (
    RELATED,
    RELATED_DOCUMENT,
    RELATED_DROPPED,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.jobs import JobKind
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.pipeline import NodeResult, Outcome
from lekto.core.domain.relations import (
    EvidenceKind,
    Relation,
    RelationOrigin,
    RelationState,
    evidence_to_json,
    ordered,
)
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._jobs import document_payload
from lekto.core.services.relation_sources import SOURCES, Found, Seen
from lekto.core.services.relation_sources.base import kept
from lekto.core.services.relations import RELATIONS_LOCK, Direction, find_pair, relation_events

RELATE = "relate-2"
"""The version of the recognition, in the log entries of the node."""

RELATE_JOB = JobKind.PIPELINE_RELATE
"""Job kind of finding a document's relations outside processing: after a person decided its
contact, type, date, fields or facts, and for every document (`lekto relate`); payload: the
document id. Processing and log stay as they are."""

TAKING_OVER = frozenset(source.evidence for source in SOURCES if source.takes_over)
"""The kinds of evidence of the sources that relate a star to its centre."""


async def recognise(uow: UnitOfWork, document: Document, zone: ZoneInfo) -> list[Found]:
    """The documents the sources relate `document` with, one entry each (a sure source wins)."""
    return _best((await _candidates(uow, document, zone))[1])


def _best(candidates: list[Found]) -> list[Found]:
    """One entry for each document the sources found: a sure find wins over a suggestion."""
    found: dict[DocumentId, Found] = {}
    for item in candidates:
        known = found.get(item.other.id)
        if known is None or (
            known.state is RelationState.SUGGESTED and item.state is RelationState.SET
        ):
            found[item.other.id] = item
    return list(found.values())


async def _candidates(
    uow: UnitOfWork, document: Document, zone: ZoneInfo
) -> tuple[Seen, list[Found]]:
    """What each source is given for `document` and finds, in the order of the sources."""
    targets = frozenset(
        item.id for item in await uow.document_types.list_all() if item.relation_target
    )
    seen = Seen(document, await kept(uow, document.id), targets, zone)
    return seen, [item for source in SOURCES for item in await source.find(uow, seen)]


@dataclass(frozen=True)
class Relating:
    """What `relate` changed: the relations made or made sure, those of Lekto's no person
    decided that no source finds any more (a contact corrected since, a fact rejected), and
    such relations of other documents to the centre of a star the document took over
    (`_taken_over`)."""

    made: tuple[Relation, ...]
    dropped: tuple[Relation, ...]
    taken_over: tuple[Relation, ...] = ()

    @property
    def changed(self) -> list[Relation]:
        """Every relation made, made sure or gone: each tells both its documents."""
        return [*self.made, *self.dropped, *self.taken_over]


async def relate(uow: UnitOfWork, document: Document, now: datetime, *, zone: ZoneInfo) -> Relating:
    """Store what the sources find for `document` (`recognise`) in the unit, which holds
    `RELATIONS_LOCK`, and drop Lekto's undecided relations of it that neither end finds any
    more (`_keeps`). `zone` (`TZ`): of the day a document without a date came in."""
    seen, candidates = await _candidates(uow, document, zone)
    found = _best(candidates)
    others = {item.other.id for item in found}
    dropped = []
    for relation in await uow.document_relations.of_document(document.id):
        other = relation.other(document.id)
        if (
            relation.origin is RelationOrigin.LEKTO
            and relation.decided_at is None
            and relation.state is not RelationState.REJECTED
            and other not in others
            # One of a mail holds once made.
            and relation.evidence_kind is not EvidenceKind.MAIL
            and not await _keeps(uow, other, document.id, zone)
        ):
            await uow.document_relations.remove(relation.newer, relation.older)
            dropped.append(relation)
            if relation.evidence_kind in TAKING_OVER:
                # The document is no longer the centre (the first of a matter, the target in
                # force: its date, contact or number corrected): the other relates to the one
                # that is now.
                await queue_relate(uow, other, now)
    made: list[Relation] = []
    for item in found:
        known = await find_pair(uow, document.id, item.other.id)
        if known is not None:
            if (
                known.origin is RelationOrigin.LEKTO
                and known.state is RelationState.SUGGESTED
                and item.state is RelationState.SET
            ):
                sure = replace(known, state=RelationState.SET, evidence=item.evidence)
                await uow.document_relations.put(sure)
                made.append(sure)
            continue
        newer, older = ordered(
            (document.id, document.document_date, document.created_at),
            (item.other.id, item.other.document_date, item.other.created_at),
            zone,
        )
        relation = Relation(
            newer=newer,
            older=older,
            origin=RelationOrigin.LEKTO,
            state=item.state,
            evidence=item.evidence,
            created_at=now,
        )
        await uow.document_relations.put(relation)
        made.append(relation)
    taken = await _taken_over(uow, seen, candidates)
    return Relating(tuple(made), tuple(dropped), tuple(taken))


async def _taken_over(uow: UnitOfWork, seen: Seen, candidates: list[Found]) -> list[Relation]:
    """Drop what the document makes stale where it became the centre of a star (it starts a matter
    that had begun later, it is the relation target in force from its date): the relations of
    the newer documents it found to the centre before, unless a source of either end still
    finds them."""
    document, zone = seen.document, seen.zone
    dropped: list[Relation] = []
    for item in candidates:
        kind = item.evidence.kind
        if kind not in TAKING_OVER or seen.age(item.other) < seen.age(document):
            continue
        for relation in await uow.document_relations.of_document(item.other.id):
            other = relation.other(item.other.id)
            if (
                other != document.id
                and relation.origin is RelationOrigin.LEKTO
                and relation.decided_at is None
                and relation.state is not RelationState.REJECTED
                and relation.evidence_kind is kind
                and not await _keeps(uow, item.other.id, other, zone)
                and not await _keeps(uow, other, item.other.id, zone)
            ):
                await uow.document_relations.remove(relation.newer, relation.older)
                dropped.append(relation)
    return dropped


def relates_between(before: Document, after: Document) -> bool:
    """Whether what the sources find may differ between two states of a completed document:
    its contact, type, date or fields changed, by a person, by rules (change rules, the rules
    of a space it entered, a rule applied to existing documents) or by both
    (`.knowledge/closed/relate-after-rules.md`)."""
    return (
        before.contact_id != after.contact_id
        or before.document_type_id != after.document_type_id
        or before.document_date != after.document_date
        or before.fields != after.fields
    )


async def queue_relate(uow: UnitOfWork, document: DocumentId, now: datetime) -> None:
    """A `RELATE_JOB` for the document, once while one waits; while one runs, another is
    queued."""
    await uow.jobs.enqueue(
        RELATE_JOB, document_payload(document), run_at=now, coalesce_key=f"{document}:relate"
    )


class RelateNode:
    """The node `relate`: recognises the document's relations when its run stores the result,
    on the documents as they are then. `zone`: `TZ` (`relate`)."""

    def __init__(self, *, zone: ZoneInfo) -> None:
        self._zone = zone

    async def run(self, document: Document) -> RelateResult:
        return RelateResult(self._zone)


@dataclass(frozen=True)
class RelateResult:
    zone: ZoneInfo

    async def apply(self, uow: UnitOfWork, document: Document, now: datetime) -> NodeResult:
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, document, now, zone=self.zone)
        await uow.outbox.add(relation_events(related.changed, now))
        output: JsonObject = {RELATED: [relation_json(item, document.id) for item in related.made]}
        if related.dropped:
            output[RELATED_DROPPED] = [relation_json(item, document.id) for item in related.dropped]
        return NodeResult(outcome=Outcome.OK, model_version=RELATE, output=output)


def relation_json(relation: Relation, document: DocumentId) -> JsonObject:
    """A relation as the log of `document` names it: the other document, which way, how sure,
    and why."""
    return {
        RELATED_DOCUMENT: str(relation.other(document)),
        "direction": (
            Direction.REFERS_TO if relation.newer == document else Direction.REFERRED_BY
        ).value,
        "state": relation.state.value,
        "evidence": evidence_to_json(relation.evidence),
    }


async def _keeps(uow: UnitOfWork, id: DocumentId, other: DocumentId, zone: ZoneInfo) -> bool:
    """Whether the document `id` keeps Lekto's relation with `other`: the sources find `other`
    for it, or it lies in the trash, where its relations stay as they are until it is restored
    (the sources see no document there). False if it is gone."""
    document = await uow.documents.find_with_trash(id)
    if document is None:
        return False
    if document.trash is not None:
        return True
    return any(item.other.id == other for item in await recognise(uow, document, zone))
