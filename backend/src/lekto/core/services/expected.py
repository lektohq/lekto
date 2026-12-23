"""The documents expected next (`.knowledge/decisions/2026-10-25-relations.md`, decisions
10 to 12): the series among the documents a person may read, each with its next date. Derived on
each call, nothing stored, no events.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-relations.md`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo

from lekto.core.domain.document_facts import DocumentFact, FactState, HolderKind
from lekto.core.domain.documents import Document
from lekto.core.domain.identifiers import TARGET_KINDS, IdentifierKind, type_of
from lekto.core.domain.ids import ContactId, DocumentId, DocumentTypeId, UserId
from lekto.core.domain.periods import Period, local_day
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.reasons import Action
from lekto.core.domain.relations import Aged, age
from lekto.core.domain.rights import Actor
from lekto.core.domain.series import Dated, Series, SeriesKey, SeriesState, series_of
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, load_lister, readable_document
from lekto.core.services._pages import documents_in


@dataclass(frozen=True)
class Place:
    """Where a document stands in its series: the series, the documents before and after it
    (of those the caller reads), and for its newest document where the next stands today."""

    series: Series
    previous: Document | None
    next: Document | None
    state: SeriesState | None


@dataclass(frozen=True)
class Expected:
    """A series with the names of its contact and type, its newest document and where its next
    document stands today."""

    series: Series
    contact: str
    document_type: str
    last: Document
    state: SeriesState


class ExpectedService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def expected(
        self, actor: Actor, *, all_users: bool = False, zone: tzinfo = UTC
    ) -> list[Expected]:
        """The series among the documents the caller may read (with `all_users`, an admin's,
        of every user), the overdue first, then by their next date (the ended newest first);
        today as it is in `zone`."""
        async with self._uow() as uow:
            await load_lister(uow, actor, all_users, Action.LIST_ALL_DOCUMENTS)
            documents = await _dated(uow, None if all_users else actor.id)
            facts = await uow.document_facts.of_documents([item.id for item in documents])
            contacts = {item.id: item.name for item in await uow.contacts.list_all()}
            types = {item.id: item.name for item in await uow.document_types.list_all()}
        by_id = {item.id: item for item in documents}
        groups = series_groups(documents, facts)
        today = local_day(self._clock.now(), zone)
        found = []
        for key, items in groups.items():
            series = series_of(key, items)
            if series is None:
                continue
            found.append(
                Expected(
                    series=series,
                    contact=contacts.get(key.contact_id, ""),
                    document_type=types.get(key.document_type_id, ""),
                    last=by_id[series.last.id],
                    state=series.state(today),
                )
            )
        order = list(SeriesState)
        return sorted(
            found,
            key=lambda item: (
                order.index(item.state),
                -item.series.next_date.toordinal()
                if item.state is SeriesState.ENDED
                else item.series.next_date.toordinal(),
            ),
        )

    async def place(self, actor: Actor, id: DocumentId, *, zone: tzinfo = UTC) -> Place | None:
        """Where the document stands in its series among the documents the caller reads; None
        for one in no series. NotFoundError if they do not read it."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            document, _ = await readable_document(uow, user, id)
            if document.contact_id is None or document.document_type_id is None:
                return None
            wanted = DocumentFilter(
                lanes=frozenset(Lane),
                dated=True,
                hidden=False,
                contacts=frozenset({document.contact_id}),
                document_types=frozenset({document.document_type_id}),
            )
            documents = await documents_in(uow, wanted, visible_to=actor.id)
            facts = await uow.document_facts.of_documents([item.id for item in documents])
        by_id = {item.id: item for item in documents}
        for key, items in series_groups(documents, facts).items():
            if all(item.id != id for item in items):
                continue
            series = series_of(key, items)
            if series is None:
                return None
            ordered = sorted(
                (by_id[item.id] for item in items),
                key=lambda item: in_series((item.id, item.document_date, item.created_at)),
            )
            at = next(index for index, item in enumerate(ordered) if item.id == id)
            newest = at == len(ordered) - 1
            today = local_day(self._clock.now(), zone)
            return Place(
                series=series,
                previous=ordered[at - 1] if at > 0 else None,
                next=None if newest else ordered[at + 1],
                state=series.state(today) if newest else None,
            )
        return None


def in_series(item: Aged) -> tuple[date, datetime, str]:
    """Where a document stands in its series (`relations.age`): each has a document date there,
    so no zone counts."""
    return age(item, UTC)


def series_groups(
    documents: Sequence[Document], facts: Mapping[DocumentId, Sequence[DocumentFact]]
) -> dict[SeriesKey, list[Dated]]:
    """The documents with contact, type and date by what their series share: contact, type and
    number, compared by value whatever its kind. A document without a number belongs to the
    only numbered group of its contact and type, if there is one."""
    dated = [
        document
        for document in documents
        if document.contact_id is not None
        and document.document_type_id is not None
        and document.document_date is not None
    ]
    numbers = series_numbers(
        [(item.id, item.contact_id, item.document_type_id) for item in dated], facts
    )
    groups: dict[SeriesKey, list[Dated]] = {}
    for document in dated:
        assert document.contact_id is not None and document.document_type_id is not None
        assert document.document_date is not None
        key = SeriesKey(document.contact_id, document.document_type_id, numbers[document.id])
        groups.setdefault(key, []).append(
            Dated(document.id, document.document_date, period_of(document))
        )
    return groups


def series_numbers(
    documents: Sequence[tuple[DocumentId, ContactId | None, DocumentTypeId | None]],
    facts: Mapping[DocumentId, Sequence[DocumentFact]],
) -> dict[DocumentId, tuple[IdentifierKind, str] | None]:
    """The number each document's series follows (`series_groups`), by its id, its contact and
    type: one of the same value names one series, a contract number before a customer number;
    without one, the only number of its contact and type, if there is one."""
    numbers: dict[tuple[ContactId | None, DocumentTypeId | None], dict[str, IdentifierKind]] = {}
    shown: dict[DocumentId, tuple[IdentifierKind, str] | None] = {}
    for id, contact, kind in documents:
        found = shown[id] = number(facts.get(id, []))
        if found is not None:
            kinds = numbers.setdefault((contact, kind), {})
            # A contract number names the series before a customer number of the same value.
            if found[1] not in kinds or not type_of(found[0]).spans_targets:
                kinds[found[1]] = found[0]
    followed: dict[DocumentId, tuple[IdentifierKind, str] | None] = {}
    for id, contact, kind in documents:
        kinds = numbers.get((contact, kind), {})
        found = shown[id]
        if found is None and len(kinds) == 1:
            (value,) = kinds
            found = (kinds[value], value)
        elif found is not None:
            found = (kinds[found[1]], found[1])
        followed[id] = found
    return followed


def number(facts: Sequence[DocumentFact]) -> tuple[IdentifierKind, str] | None:
    """The number a document's series follows: the first it shows of a kind that names a
    target (`TARGET_KINDS`: a contract, a meter, an employment), one for all of the contact's
    targets (a customer number) only where it shows none other; none a person rejected, none of
    a third party (in bookings) and no person's."""
    kept = [
        fact
        for fact in facts
        if fact.kind in TARGET_KINDS
        and fact.state is not FactState.REJECTED
        and (fact.holder is None or fact.holder.kind is not HolderKind.THIRD_PARTY)
    ]
    found = next((fact for fact in kept if not type_of(fact.kind).spans_targets), None)
    found = found or next(iter(kept), None)
    return None if found is None else (found.kind, found.value)


async def _dated(uow: UnitOfWork, user: UserId | None) -> list[Document]:
    """The documents with contact, type and date, of `user`'s reach (None: all), through
    processing and not hidden."""
    # Filtered by the repository: with a lane (through processing), contact, type and date.
    wanted = DocumentFilter(lanes=frozenset(Lane), dated=True, hidden=False)
    return await documents_in(uow, wanted, visible_to=user)


def period_of(document: Document) -> Period | None:
    """The first period among its fields, by field id."""
    return next(
        (
            value
            for _, value in sorted(document.fields.items(), key=lambda item: str(item[0]))
            if isinstance(value, Period)
        ),
        None,
    )
