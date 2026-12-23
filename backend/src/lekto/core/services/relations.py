"""Relations between documents (`domain.relations`, `.knowledge/decisions/2026-10-25-relations.md`):
which a person sees, sets, accepts and removes.

Only who reads both documents sees a relation. Who edits the newer and reads the older sets one
by hand, accepts a suggestion or removes one: a relation Lekto made is rejected then (it is not
suggested again), one a person set goes. The first decision about the relations of a document
(the newer one) is a verdict on them (`first_runs.RELATIONS`): added, accepted, or corrected.
A relation that is set, changes or goes tells both of its documents (`relation_events`:
`document.updated` with `relations`, to whoever may read both; the run over the stock sends
none).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-relations.md`."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from lekto.core.domain.documents import Document
from lekto.core.domain.errors import ConflictError, NotFoundError
from lekto.core.domain.events import DocumentUpdated
from lekto.core.domain.first_runs import RELATIONS, Verdict
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import DocumentId, DocumentTypeId, SpaceId, UserId
from lekto.core.domain.permissions import can_edit_document, can_read_document
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState, ordered
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import Space
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    cached_space,
    controllable_document,
    load_actor,
    readable_document,
)
from lekto.core.services._first_runs import keep_verdict

RELATIONS_LOCK = "relations"
"""One change of relations at a time, Lekto's (`relating`) or a person's."""


class Direction(StrEnum):
    REFERS_TO = "refers_to"  # the document refers to the other ("bezieht sich auf")
    REFERRED_BY = "referred_by"  # the other refers to the document ("darauf beziehen sich")


@dataclass(frozen=True)
class Related:
    """A relation of a document with the document at its other end, seen from it;
    `changeable`: whether the caller edits the newer of the two (then they accept, reject or
    remove it)."""

    relation: Relation
    other: Document
    direction: Direction
    changeable: bool


@dataclass(frozen=True)
class DocumentRelations:
    """The relations of a document the caller sees: those that hold in either direction, and
    the suggestions; `editable`: whether the caller edits the document (then they relate it
    with another: the newer of the two must be one they edit)."""

    refers_to: tuple[Related, ...]
    referred_by: tuple[Related, ...]
    suggested: tuple[Related, ...]
    editable: bool


class RelationService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, *, zone: ZoneInfo) -> None:
        """`zone` (`TZ`): of the day a document without a date came in (`relations.age`)."""
        self._uow = uow
        self._clock = clock
        self._zone = zone

    async def relations(self, actor: Actor, id: DocumentId) -> DocumentRelations:
        """The relations of the document whose other end the caller reads, rejected ones aside.
        NotFoundError if they do not read the document."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, space = await readable_document(uow, user, id, with_trash=True)
            visible = await visible_relations(
                uow, user, document, space, zone=self._zone, with_trash=True
            )
        refers = [item for item in visible if item.relation.state is RelationState.SET]
        return DocumentRelations(
            refers_to=tuple(item for item in refers if item.direction is Direction.REFERS_TO),
            referred_by=tuple(item for item in refers if item.direction is Direction.REFERRED_BY),
            suggested=tuple(
                item for item in visible if item.relation.state is RelationState.SUGGESTED
            ),
            editable=can_edit_document(user, document, space) and document.trash is None,
        )

    async def relate(
        self, actor: Actor, id: DocumentId, other: DocumentId, *, via: ViaToken | None = None
    ) -> None:
        """Set the relation between the two documents, from the newer to the older (by their
        document dates, else when they came in), or accept Lekto's suggestion of it (through the
        API token `via`).
        NotFoundError if the caller reads neither, PermissionDeniedError if they do not edit
        the newer; ConflictError if it is set already."""
        now = self._clock.now()
        async with self._uow() as uow:
            await uow.lock(RELATIONS_LOCK)
            user = await load_actor(uow, actor)
            newer, older = await _pair(uow, user, id, other, self._zone)
            known = await find_pair(uow, newer.id, older.id)
            if known is not None and known.state is RelationState.SET:
                raise ConflictError(because(ReasonCode.RELATION_EXISTS))
            accepting = known is not None and known.state is RelationState.SUGGESTED
            # One Lekto made stays Lekto's (a suggestion accepted, a rejection taken back):
            # removed again, it is rejected again, not forgotten.
            relation = (
                replace(
                    known,
                    state=RelationState.SET,
                    decided_by=user.id,
                    decided_at=now,
                    decided_via=via,
                )
                if known is not None
                else Relation(
                    newer=newer.id,
                    older=older.id,
                    origin=RelationOrigin.PERSON,
                    state=RelationState.SET,
                    created_at=now,
                    decided_by=user.id,
                    decided_at=now,
                    decided_via=via,
                )
            )
            await uow.document_relations.put(relation)
            verdict = Verdict.ACCEPTED if accepting else Verdict.ADDED
            await _verdict(uow, newer, verdict, now, via)
            await uow.outbox.add(relation_events([relation], now))
            await uow.commit()

    async def unrelate(
        self, actor: Actor, id: DocumentId, other: DocumentId, *, via: ViaToken | None = None
    ) -> None:
        """Remove the relation between the two documents, or reject Lekto's suggestion of it
        (through the API token `via`): one Lekto made is kept as rejected (it is not suggested
        again), one a person set goes.
        NotFoundError if there is none (or the caller reads neither document),
        PermissionDeniedError if they do not edit the newer."""
        now = self._clock.now()
        async with self._uow() as uow:
            await uow.lock(RELATIONS_LOCK)
            user = await load_actor(uow, actor)
            newer, older = await _pair(uow, user, id, other, self._zone)
            known = await find_pair(uow, newer.id, older.id)
            if known is None or known.state is RelationState.REJECTED:
                raise NotFoundError(
                    "relation", f"{newer.id}:{older.id}", because(ReasonCode.RELATION_NOT_FOUND)
                )
            if known.origin is RelationOrigin.LEKTO:
                rejected = replace(
                    known,
                    state=RelationState.REJECTED,
                    decided_by=user.id,
                    decided_at=now,
                    decided_via=via,
                )
                await uow.document_relations.put(rejected)
                await _verdict(uow, newer, Verdict.CORRECTED, now, via)
            else:
                await uow.document_relations.remove(known.newer, known.older)
            await uow.outbox.add(relation_events([known], now))
            await uow.commit()


async def referred_types(
    uow: UnitOfWork, document: Document, readers: Collection[UserId | None], *, zone: ZoneInfo
) -> dict[UserId | None, tuple[DocumentTypeId | None, ...]]:
    """For each of `readers` (the authors of rules), the types of the documents `document`
    refers to by a set relation (the direction as the dates are now, in `zone`; a suggestion
    does not count) that they may read: what the rules' condition `relation` sees. A rule tells
    nothing of a document its author may not read (a deleted author reads none)."""
    relations = [
        relation
        for relation in await uow.document_relations.of_document(document.id)
        if relation.state is RelationState.SET
    ]
    ends = await uow.documents.find_many([item.other(document.id) for item in relations])
    spaces: dict[SpaceId, Space] = {}
    others: list[tuple[Document, Space]] = []
    for relation in relations:
        other = ends.get(relation.other(document.id))
        if other is not None and _newer(document, other, zone) == document.id:
            others.append((other, await cached_space(uow, spaces, other.space_id)))
    found: dict[UserId | None, tuple[DocumentTypeId | None, ...]] = {}
    for reader in readers:
        user = None if reader is None or not others else await uow.users.find(reader)
        found[reader] = tuple(
            other.document_type_id
            for other, space in others
            if user is not None and can_read_document(user, other, space)
        )
    return found


def relation_events(relations: Iterable[Relation], now: datetime) -> list[DocumentUpdated]:
    """`document.updated` with `relations` for both documents of each relation that changed,
    each naming the other (`related`): only who may read both hears of it."""
    pairs = dict.fromkeys(
        (end, other)
        for relation in relations
        for end, other in ((relation.newer, relation.older), (relation.older, relation.newer))
    )
    return [
        DocumentUpdated(document_id=end, occurred_at=now, fields=(RELATIONS,), related=other)
        for end, other in pairs
    ]


async def find_pair(uow: UnitOfWork, first: DocumentId, second: DocumentId) -> Relation | None:
    """The relation between the two documents, stored in either order."""
    found = await uow.document_relations.find(first, second)
    return found or await uow.document_relations.find(second, first)


async def visible_relations(
    uow: UnitOfWork,
    user: User,
    document: Document,
    space: Space,
    *,
    zone: ZoneInfo,
    with_trash: bool = False,
) -> list[Related]:
    """The relations of the document `user` reads whose other end they read too, rejected ones
    aside, the newest first. `with_trash`: also those set with a document in the trash, which
    nobody changes until it is restored."""
    found: list[Related] = []
    spaces = {space.id: space}
    relations = [
        relation
        for relation in await uow.document_relations.of_document(document.id)
        if relation.state is not RelationState.REJECTED
    ]
    # The other ends at once, not one query each.
    ends = await uow.documents.find_many(
        [item.other(document.id) for item in relations], with_trash=with_trash
    )
    for relation in relations:
        other = ends.get(relation.other(document.id))
        if other is None or (other.trash is not None and relation.state is not RelationState.SET):
            continue
        if not can_read_document(user, other, await cached_space(uow, spaces, other.space_id)):
            continue
        # The direction as the documents' dates are now (`find_pair`).
        newer = document if _newer(document, other, zone) == document.id else other
        found.append(
            Related(
                relation,
                other,
                Direction.REFERS_TO if newer is document else Direction.REFERRED_BY,
                can_edit_document(user, newer, spaces[newer.space_id])
                and document.trash is None
                and other.trash is None,
            )
        )
    return found


async def _pair(
    uow: UnitOfWork, user: User, id: DocumentId, other: DocumentId, zone: ZoneInfo
) -> tuple[Document, Document]:
    """The two documents, the newer first, checked: the caller reads both and edits the newer."""
    if id == other:
        raise ConflictError(because(ReasonCode.RELATION_TO_ITSELF))
    first, _ = await readable_document(uow, user, id)
    second, _ = await readable_document(uow, user, other)
    newer, older = (first, second) if _newer(first, second, zone) == first.id else (second, first)
    await controllable_document(uow, user, newer.id, Action.RELATE_DOCUMENTS)
    return newer, older


def _newer(first: Document, second: Document, zone: ZoneInfo) -> DocumentId:
    """Which of the two is the newer, by their document dates now (`relations.ordered`)."""
    newer, _ = ordered(
        (first.id, first.document_date, first.created_at),
        (second.id, second.document_date, second.created_at),
        zone,
    )
    return newer


async def _verdict(
    uow: UnitOfWork, newer: Document, verdict: Verdict, now: datetime, via: ViaToken | None
) -> None:
    """The first decision about the newer document's relations (through the API token `via`);
    before its first run stopped, early."""
    await keep_verdict(uow, newer, RELATIONS, verdict, now, via)
