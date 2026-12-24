"""In-memory repository of the documents' facts."""

from collections.abc import Callable, Collection, Iterable
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from lekto.adapters.outbound.memory.database import (
    DOCUMENT_FACTS,
    DOCUMENTS,
    SPACES,
    FactsRow,
)
from lekto.adapters.outbound.memory.rows import _REMOVED
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactState,
    check_decided,
    check_found,
    merged,
    reading_order,
    withdrawn,
)
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
)
from lekto.core.domain.open_identifiers import Sighting
from lekto.core.domain.periods import local_day
from lekto.core.ports.repository import (
    DocumentFactRepository,
)

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


class MemoryDocumentFactRepository(DocumentFactRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def of_document(self, document: DocumentId) -> list[DocumentFact]:
        self._uow._check_open()
        row = self._uow._row(DOCUMENT_FACTS, document)
        return [] if row is _REMOVED else list(row.facts)

    async def of_documents(
        self, documents: Collection[DocumentId]
    ) -> dict[DocumentId, list[DocumentFact]]:
        found = {id: await self.of_document(id) for id in documents}
        return {id: facts for id, facts in found.items() if facts}

    async def replace_found(self, document: DocumentId, found: Collection[DocumentFact]) -> None:
        self._uow._check_open()
        check_found(found)
        self._keep(document, lambda kept: merged(kept, found))

    async def decide(self, document: DocumentId, fact: DocumentFact) -> None:
        self._uow._check_open()
        check_decided(fact)
        self._keep(
            document,
            lambda kept: sorted(
                [item for item in kept if item.key != fact.key] + [fact], key=reading_order
            ),
        )

    async def withdraw(self, document: DocumentId, key: tuple[IdentifierKind, str]) -> None:
        self._uow._check_open()

        def change(kept: tuple[DocumentFact, ...]) -> list[DocumentFact]:
            facts = []
            for fact in kept:
                if fact.key != key or not fact.state.by_person:
                    facts.append(fact)
                elif (found := withdrawn(fact)) is not None:
                    facts.append(found)
            return facts

        self._keep(document, change)

    def _keep(
        self,
        document: DocumentId,
        change: Callable[[tuple[DocumentFact, ...]], Iterable[DocumentFact]],
    ) -> None:
        current = self._uow._row(DOCUMENT_FACTS, document)
        kept = () if current is _REMOVED else current.facts
        version = 1 if current is _REMOVED else current.version + 1
        facts = tuple(change(kept))
        self._uow._write(
            DOCUMENT_FACTS, document, FactsRow(id=document, facts=facts, version=version)
        )

    async def contacts_of(
        self, identifiers: Collection[tuple[IdentifierKind, str]]
    ) -> dict[tuple[IdentifierKind, str], frozenset[ContactId]]:
        self._uow._check_open()
        wanted = set(identifiers)
        found: dict[tuple[IdentifierKind, str], set[ContactId]] = {}
        for document in self._uow._rows(DOCUMENTS):
            if document.confirmed_at is None or document.contact_id is None or document.trash:
                continue
            row = self._uow._row(DOCUMENT_FACTS, document.id)
            shown = {
                fact.key
                for fact in (() if row is _REMOVED else row.facts)
                if fact.state is not FactState.REJECTED
            }
            for key in wanted & shown:
                found.setdefault(key, set()).add(document.contact_id)
        return {key: frozenset(contacts) for key, contacts in found.items()}

    async def sightings(
        self, kinds: Collection[IdentifierKind], *, zone: ZoneInfo
    ) -> list[Sighting]:
        self._uow._check_open()
        wanted = set(kinds)
        seen = []
        for document in self._uow._rows(DOCUMENTS):
            if document.confirmed_at is None or document.contact_id is None or document.trash:
                continue
            row = self._uow._row(DOCUMENT_FACTS, document.id)
            for fact in () if row is _REMOVED else row.facts:
                if fact.kind in wanted and fact.state is not FactState.REJECTED:
                    dated = document.document_date or local_day(document.created_at, zone)
                    space = self._uow._row(SPACES, document.space_id)
                    owner = None if space is _REMOVED or space is None else space.personal_of
                    seen.append(Sighting(document.id, document.contact_id, dated, fact, owner))
        return seen
