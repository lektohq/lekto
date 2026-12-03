"""Recognising the relations of a document (the node `relate`, issue #145 PR 11;
`.knowledge/decisions/2026-10-25-relations.md`, decisions 7 to 9): the older documents it refers to,
and the newer ones already there that refer to it, from what both show.

- A number it refers to (`Ihre Rechnung Nr. 4711`, role `refers`) that another document carries
  as its own (an invoice, credit note or order number), and the other way round.
- A contract or customer number it shares with a document of a type that is a relation target
  (a contract, a policy; `DocumentType.relation_target`), and, for such a document, the documents
  that share its number.
- The same contact, type and period (a field of type period) at another document date: the
  correction of the original.
- The day of a letter it answers (`Ihr Schreiben vom 18.06.2026`, `letter_date`) as the document
  date of a document of the same contact, and the other way round.
- A file reference, claim or ticket number (role `thread`) the same contact's documents share:
  each relates to the oldest of them, which starts the matter (`_threads`).

A source that finds exactly one document of the same contact sets the relation; several, or a
document without a contact, give suggestions; a document of another contact is none, but for
a number it refers to that only one document anywhere carries as its own (a debt collector's
reminder of another contact's invoice): a suggestion. A relation never makes a document
yellow. A pair a person decided, or Lekto related before, stays as it is:
only a suggestion of Lekto's becomes set when a source is sure now. Relations go from the newer
to the older document, whichever of the two came in first."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from lekto.core.domain.classification import (
    RELATED,
    RELATED_DOCUMENT,
    RELATED_DROPPED,
)
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactCriterion,
    FactRole,
    FactState,
    role_of,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentId, DocumentTypeId
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail_intake import OriginRole
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import NodeResult, Outcome
from lekto.core.domain.relations import (
    EvidenceKind,
    Relation,
    RelationOrigin,
    RelationState,
    age,
    ordered,
)
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._jobs import document_payload
from lekto.core.services.relations import RELATIONS_LOCK, Direction, find_pair, relation_events

RELATE = "relate-1"
"""The version of the recognition, in the log entries of the node."""

RELATE_JOB = "pipeline.relate"
"""Job kind of finding a document's relations outside processing: after a person decided its
contact, type, date, fields or facts, and for every document (`lekto relate`); payload: the
document id. Processing and log stay as they are."""

PERIOD_BEFORE = 31
PERIOD_AFTER = 400
"""Days before a period's start and after its end in which a document of that period is
looked for (`_periods`)."""

LIMIT = 200
"""The most documents a source looks at for one value: a contract number every invoice of a
series shows connects many, a number far more common than that is no evidence."""

TARGET_KINDS: frozenset[IdentifierKind] = frozenset(
    {kind for kind in IdentifierKind if role_of(kind) is FactRole.TARGET}
    | {IdentifierKind.CUSTOMER_NUMBER}
)
"""The numbers that connect a document with a relation target: contract, policy and the like,
and the customer number (decision 8)."""

OWN_KINDS: frozenset[IdentifierKind] = frozenset(
    kind for kind in IdentifierKind if role_of(kind) is FactRole.OWN
)
"""The numbers that mark a document itself: invoice, credit note, order number."""

THREAD_DIGITS = 4
"""The fewest digits a file reference, claim or ticket number needs to join a matter: a
clerk's initials as "our reference" (`SD-H/kr`) join every letter they sign."""

ACROSS_LENGTH = 6
"""The fewest characters a number another contact's document carries as its own needs to be
suggested across contacts: `1001` is many senders' first invoice, `RE-2026-04711` one."""


@dataclass(frozen=True)
class Found:
    """A document a source relates the document with, how sure, and why."""

    other: Document
    state: RelationState
    evidence: JsonObject


async def recognise(uow: UnitOfWork, document: Document) -> list[Found]:
    """The documents the sources relate `document` with, one entry each (a sure source wins)."""
    kept = await _kept(uow, document)
    targets = frozenset(
        item.id for item in await uow.document_types.list_all() if item.relation_target
    )
    found: dict[DocumentId, Found] = {}
    for item in [
        *await _numbers(uow, document, kept),
        *await _targets(uow, document, kept, targets),
        *await _periods(uow, document, kept),
        *await _letters(uow, document, kept),
        *await _threads(uow, document, kept),
        *await _mail(uow, document),
    ]:
        known = found.get(item.other.id)
        if known is None or (
            known.state is RelationState.SUGGESTED and item.state is RelationState.SET
        ):
            found[item.other.id] = item
    return list(found.values())


async def _mail(uow: UnitOfWork, document: Document) -> list[Found]:
    """The documents of the same mail: a letter's text and its attachments, an outer letter
    and the others, and the attachments Lekto had already that a letter refers to."""
    origin = await uow.mail_origins.find(document.id)
    if origin is None:
        return []
    evidence: JsonObject = {
        "kind": EvidenceKind.MAIL.value,
        "message_id": origin.message_id,
        "subject": origin.subject,
    }
    others: list[DocumentId] = []
    cover = origin.role is OriginRole.COVER
    for item in await uow.mail_origins.of_record(origin.record_id):
        if item.document_id == document.id:
            continue
        same = item.letter == origin.letter and (cover or item.role is OriginRole.COVER)
        outer = cover and item.role is OriginRole.COVER and (origin.outer or item.outer)
        if same or outer:
            others.append(item.document_id)
    if cover:
        others.extend(origin.related)
    found = []
    for id in others:
        other = await uow.documents.find(id)
        if other is not None:
            found.append(Found(other, RelationState.SET, evidence))
    return found


@dataclass(frozen=True)
class Relating:
    """What `relate` changed: the relations made or made sure, those of Lekto's no person
    decided that no source finds any more (a contact corrected since, a fact rejected), and
    such relations between two other documents of a matter the document now starts
    (`_restarted`)."""

    made: tuple[Relation, ...]
    dropped: tuple[Relation, ...]
    restarted: tuple[Relation, ...] = ()

    @property
    def changed(self) -> list[Relation]:
        """Every relation made, made sure or gone: each tells both its documents."""
        return [*self.made, *self.dropped, *self.restarted]


async def relate(uow: UnitOfWork, document: Document, now: datetime) -> Relating:
    """Store what the sources find for `document` (`recognise`) in the unit, which holds
    `RELATIONS_LOCK`, and drop Lekto's undecided relations of it that neither end finds any
    more: a document without a contact finds one of a contact that does not find it back
    (`_with_fact`), and its suggestion stays when the other end looks again."""
    found = await recognise(uow, document)
    seen = {item.other.id for item in found}
    dropped = []
    for relation in await uow.document_relations.of_document(document.id):
        other = relation.other(document.id)
        if (
            relation.origin is RelationOrigin.LEKTO
            and relation.decided_at is None  # its person may be gone (decided_by NULL)
            and relation.state is not RelationState.REJECTED
            and other not in seen
            # It holds once made, as the mail did (an attachment Lekto had before has no
            # origin to find it again by).
            and relation.evidence.get("kind") != EvidenceKind.MAIL
            and not await _finds(uow, other, document.id)
        ):
            await uow.document_relations.remove(relation.newer, relation.older)
            dropped.append(relation)
            if relation.evidence.get("kind") == EvidenceKind.THREAD:
                # The document no longer starts the matter (its date, contact or number
                # corrected): the other relates to the one that does now.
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
    restarted = await _restarted(uow, document)
    return Relating(tuple(made), tuple(dropped), tuple(restarted))


async def _restarted(uow: UnitOfWork, document: Document) -> list[Relation]:
    """Drop what `document` makes stale when it starts a matter that had begun later: the
    relations of the matter's other documents to the one that was the oldest before, unless a
    source of either end still finds them."""
    dropped: list[Relation] = []
    for item in await _threads(uow, document, await _kept(uow, document)):
        if _older(item.other, document):
            continue
        for relation in await uow.document_relations.of_document(item.other.id):
            other = relation.other(item.other.id)
            if (
                other != document.id
                and relation.origin is RelationOrigin.LEKTO
                and relation.decided_at is None
                and relation.state is not RelationState.REJECTED
                and relation.evidence.get("kind") == EvidenceKind.THREAD
                and not await _finds(uow, item.other.id, other)
                and not await _finds(uow, other, item.other.id)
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
    """A `RELATE_JOB` for the document, once while one waits; one that runs already finds
    what it found before the change, so another one is queued."""
    await uow.jobs.enqueue(
        RELATE_JOB, document_payload(document), run_at=now, coalesce_key=f"{document}:relate"
    )


class RelateNode:
    """The node `relate`: recognises the document's relations when its run stores the result,
    on the documents as they are then."""

    async def run(self, document: Document) -> RelateResult:
        return RelateResult()


@dataclass(frozen=True)
class RelateResult:
    async def apply(self, uow: UnitOfWork, document: Document, now: datetime) -> NodeResult:
        await uow.lock(RELATIONS_LOCK)
        related = await relate(uow, document, now)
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
        "evidence": dict(relation.evidence),
    }


# --- the sources ------------------------------------------------------------------------------


async def _kept(uow: UnitOfWork, document: Document) -> list[DocumentFact]:
    return [
        fact
        for fact in await uow.document_facts.of_document(document.id)
        if fact.state is not FactState.REJECTED
    ]


def _fits(document: Document, other: Document) -> bool | None:
    """Whether the two are of the same contact: None where one has none (then only a
    suggestion)."""
    if document.contact_id is None or other.contact_id is None:
        return None
    return document.contact_id == other.contact_id


def _sure(fit: bool | None, alone: bool) -> RelationState:
    return RelationState.SET if fit and alone else RelationState.SUGGESTED


async def _finds(uow: UnitOfWork, id: DocumentId, other: DocumentId) -> bool:
    """Whether the sources find `other` for the document `id` (False if it is gone)."""
    document = await uow.documents.find(id)
    return document is not None and any(
        item.other.id == other for item in await recognise(uow, document)
    )


async def _with_fact(
    uow: UnitOfWork,
    document: Document,
    kind: IdentifierKind,
    value: str,
    role: FactRole | None = None,
    *,
    document_types: frozenset[DocumentTypeId] | None = None,
) -> list[Document]:
    """The documents with the fact, of `document`'s contact where it has one (before the limit:
    the oldest of a long series count too), of `document_types` if given."""
    return await uow.documents.query(
        DocumentFilter(
            facts=(FactCriterion(kind=kind, value=value, role=role),),
            contacts=None if document.contact_id is None else frozenset({document.contact_id}),
            document_types=document_types or None,
        ),
        limit=LIMIT,
    )


def _of_contact(documents: Iterable[Document], document: Document) -> list[Document]:
    """The documents of `document`'s contact; all of them where it has none."""
    return [
        item
        for item in documents
        if document.contact_id is None or item.contact_id == document.contact_id
    ]


async def _numbers(
    uow: UnitOfWork, document: Document, kept: Sequence[DocumentFact]
) -> list[Found]:
    """A number it refers to that another document carries as its own, and the documents that
    refer to its own number."""
    found: list[Found] = []
    for fact in kept:
        if fact.kind not in OWN_KINDS:
            continue
        evidence: JsonObject = {
            "kind": EvidenceKind.FACT.value,
            "fact_kind": fact.kind.value,
            "value": fact.shown,
        }
        if fact.role is FactRole.REFERS:
            owners = [
                item
                for item in await _with_fact(uow, document, fact.kind, fact.value, FactRole.OWN)
                if item.id != document.id and _fits(document, item) is not False
            ]
            alone = len(_of_contact(owners, document)) == 1
            found += [Found(item, _sure(_fits(document, item), alone), evidence) for item in owners]
            found += [
                Found(item, RelationState.SUGGESTED, evidence)
                for item in await _only_owner(uow, document, fact)
                if _fits(document, item) is False
            ]
        elif fact.role is FactRole.OWN:
            owners = await _with_fact(uow, document, fact.kind, fact.value, FactRole.OWN)
            alone = len(_of_contact(owners, document)) == 1
            for item in await _with_fact(uow, document, fact.kind, fact.value, FactRole.REFERS):
                fit = _fits(document, item)
                if item.id != document.id and fit is not False:
                    found.append(Found(item, _sure(fit, alone), evidence))
            if [item.id for item in await _only_owner(uow, document, fact)] == [document.id]:
                found += [
                    Found(item, RelationState.SUGGESTED, evidence)
                    for item in await _anywhere(uow, fact.kind, fact.value, FactRole.REFERS, LIMIT)
                    if _fits(document, item) is False
                ]
    return found


async def _anywhere(
    uow: UnitOfWork, kind: IdentifierKind, value: str, role: FactRole, limit: int
) -> list[Document]:
    """The documents of any contact with the fact in `role`."""
    return await uow.documents.query(
        DocumentFilter(facts=(FactCriterion(kind=kind, value=value, role=role),)), limit=limit
    )


async def _only_owner(uow: UnitOfWork, document: Document, fact: DocumentFact) -> list[Document]:
    """The one document anywhere that carries the number of `fact` as its own, if only one
    does and the number is long enough to tell (`ACROSS_LENGTH`), and only for a document with a
    contact: a debt collector's reminder and the invoice of another contact it is about, the
    one way and the other. Without a contact, `document` looks at every contact anyway."""
    if document.contact_id is None or len(fact.value) < ACROSS_LENGTH:
        return []
    owners = await _anywhere(uow, fact.kind, fact.value, FactRole.OWN, 2)
    return owners if len(owners) == 1 else []


async def _targets(
    uow: UnitOfWork,
    document: Document,
    kept: Sequence[DocumentFact],
    targets: frozenset[DocumentTypeId],
) -> list[Found]:
    """A contract or customer number it shares with a document of a relation target's type, and,
    for a relation target, the documents that share its number."""
    if not targets:
        return []
    found: list[Found] = []
    seen: set[tuple[IdentifierKind, str]] = set()
    for fact in kept:
        if fact.kind not in TARGET_KINDS or fact.key in seen or fact.role is FactRole.PERSON:
            continue
        seen.add(fact.key)
        evidence: JsonObject = {
            "kind": EvidenceKind.TARGET.value,
            "fact_kind": fact.kind.value,
            "value": fact.shown,
        }
        aimed = [
            item
            for item in await _with_fact(
                uow, document, fact.kind, fact.value, document_types=targets
            )
            if item.id != document.id and _fits(document, item) is not False
        ]
        alone = len(_of_contact(aimed, document)) == 1
        if document.document_type_id not in targets:
            found += [Found(item, _sure(_fits(document, item), alone), evidence) for item in aimed]
            continue
        # Two relation targets (a car and a house policy) share a customer number of their
        # contact, which tells nothing; a contract number of both only suggests a relation.
        if fact.kind is not IdentifierKind.CUSTOMER_NUMBER:
            found += [Found(item, RelationState.SUGGESTED, evidence) for item in aimed]
        # The target came: those that share its number refer to it, sure while it is the only
        # target that has it.
        alone = not _of_contact(aimed, document)
        found += [
            Found(item, _sure(_fits(document, item), alone), evidence)
            for item in await _with_fact(uow, document, fact.kind, fact.value)
            if item.id != document.id
            and item.document_type_id not in targets
            and _fits(document, item) is not False
        ]
    return found


IDENTITY_KINDS: frozenset[IdentifierKind] = (
    TARGET_KINDS
    | {IdentifierKind.PERSONNEL_NUMBER}
    | {kind for kind in IdentifierKind if role_of(kind) is FactRole.PERSON}
)
"""Numbers that tell whose a document is: two payslips of one month with different personnel
numbers, or tax IDs, are two people's, not a correction of the other."""


def _apart(mine: Sequence[DocumentFact], theirs: Sequence[DocumentFact]) -> bool:
    """Whether the two show different numbers of a kind that tells whose they are."""
    for kind in IDENTITY_KINDS:
        own = {fact.value for fact in mine if fact.kind is kind}
        other = {fact.value for fact in theirs if fact.kind is kind}
        if own and other and not own & other:
            return True
    return False


async def _periods(
    uow: UnitOfWork, document: Document, kept: Sequence[DocumentFact]
) -> list[Found]:
    """The same contact, type and period at another document date: the correction and the
    original, unless their numbers tell they are two people's (`IDENTITY_KINDS`)."""
    periods = [(id, value) for id, value in document.fields.items() if isinstance(value, Period)]
    if (
        not periods
        or document.contact_id is None
        or document.document_type_id is None
        or document.document_date is None
    ):
        return []
    found: list[Found] = []
    for field, period in periods:
        # The original lies near its period; corrections up to a year later.
        others = await uow.documents.query(
            DocumentFilter(
                contacts=frozenset({document.contact_id}),
                document_types=frozenset({document.document_type_id}),
                field=field,
                document_dates=Period(
                    period.start - timedelta(days=PERIOD_BEFORE),
                    period.end + timedelta(days=PERIOD_AFTER),
                ),
            ),
            limit=LIMIT,
        )
        same = [
            item
            for item in others
            if item.id != document.id
            and item.fields.get(field) == period
            and item.document_date is not None
            and item.document_date != document.document_date
            and not _apart(kept, await _kept(uow, item))
        ]
        evidence: JsonObject = {
            "kind": EvidenceKind.PERIOD.value,
            "field_id": str(field),
            "period": period.notation,
        }
        state = RelationState.SET if len(same) == 1 else RelationState.SUGGESTED
        found += [Found(item, state, evidence) for item in same]
    return found


async def _threads(
    uow: UnitOfWork, document: Document, kept: Sequence[DocumentFact]
) -> list[Found]:
    """A file reference, claim or ticket number (role `thread`) the same contact's documents
    share: each relates to the oldest of them, which starts the matter (a star, not each with
    each: ten letters of one claim are nine relations). The oldest finds the others; one older
    still starts it anew (`_restarted`)."""
    found: list[Found] = []
    for fact in kept:
        if fact.role is not FactRole.THREAD or sum(c.isdigit() for c in fact.value) < THREAD_DIGITS:
            continue
        evidence: JsonObject = {
            "kind": EvidenceKind.THREAD.value,
            "fact_kind": fact.kind.value,
            "value": fact.shown,
        }
        shared = await _with_fact(uow, document, fact.kind, fact.value, FactRole.THREAD)
        others = [
            item for item in shared if item.id != document.id and _fits(document, item) is not False
        ]
        # As many as the limit: no matter (and the oldest beyond it unknown).
        if not others or len(shared) >= LIMIT:
            continue
        first = min(others, key=_age)
        if _older(document, first):
            found += [Found(item, _sure(_fits(document, item), True), evidence) for item in others]
        else:
            found.append(Found(first, _sure(_fits(document, first), True), evidence))
    return found


def _age(document: Document) -> tuple[date, datetime, str]:
    return age((document.id, document.document_date, document.created_at))


def _older(document: Document, other: Document) -> bool:
    """Whether `document` stands before `other` in time, as relations point (`age`)."""
    return _age(document) < _age(other)


async def _letters(
    uow: UnitOfWork, document: Document, kept: Sequence[DocumentFact]
) -> list[Found]:
    """The day of a letter it answers as the document date of a document of the same contact,
    and the documents of the contact that answer a letter of its date."""
    if document.contact_id is None:
        return []
    contact = frozenset({document.contact_id})
    found: list[Found] = []
    for fact in kept:
        if fact.kind is not IdentifierKind.LETTER_DATE or fact.role is not FactRole.REFERS:
            continue
        day = date.fromisoformat(fact.value)
        dated = [
            item
            for item in await uow.documents.query(
                DocumentFilter(contacts=contact, document_dates=Period.day(day)), limit=LIMIT
            )
            if item.id != document.id
        ]
        evidence: JsonObject = {"kind": EvidenceKind.LETTER_DATE.value, "date": fact.value}
        state = RelationState.SET if len(dated) == 1 else RelationState.SUGGESTED
        found += [Found(item, state, evidence) for item in dated]
    if document.document_date is not None:
        day_value = document.document_date.isoformat()
        same_day = await uow.documents.query(
            DocumentFilter(contacts=contact, document_dates=Period.day(document.document_date)),
            limit=LIMIT,
        )
        evidence = {"kind": EvidenceKind.LETTER_DATE.value, "date": day_value}
        state = RelationState.SET if len(same_day) <= 1 else RelationState.SUGGESTED
        referring = await uow.documents.query(
            DocumentFilter(
                contacts=contact,
                facts=(
                    FactCriterion(
                        kind=IdentifierKind.LETTER_DATE, value=day_value, role=FactRole.REFERS
                    ),
                ),
            ),
            limit=LIMIT,
        )
        found += [Found(item, state, evidence) for item in referring if item.id != document.id]
    return found
