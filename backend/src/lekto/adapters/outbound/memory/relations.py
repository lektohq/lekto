"""In-memory repository of the relations between documents."""

import copy
from collections.abc import Collection
from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.database import (
    DOCUMENT_RELATIONS,
    RelationRow,
    relation_row_id,
)
from lekto.adapters.outbound.memory.rows import _REMOVED
from lekto.core.domain.ids import (
    DocumentId,
)
from lekto.core.domain.relations import Relation
from lekto.core.ports.repository import (
    DocumentRelationRepository,
)

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


class MemoryDocumentRelationRepository(DocumentRelationRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    def _relations(self) -> list[Relation]:
        """The relations, copied."""
        return [copy.deepcopy(row.relation) for row in self._uow._rows(DOCUMENT_RELATIONS)]

    async def of_document(self, document: DocumentId) -> list[Relation]:
        return await self.of_documents([document])

    async def of_documents(self, documents: Collection[DocumentId]) -> list[Relation]:
        self._uow._check_open()
        wanted = set(documents)
        found = [item for item in self._relations() if item.newer in wanted or item.older in wanted]
        return sorted(found, key=lambda item: (item.created_at, item.key), reverse=True)

    async def find(self, newer: DocumentId, older: DocumentId) -> Relation | None:
        self._uow._check_open()
        return next((item for item in self._relations() if item.key == (newer, older)), None)

    async def put(self, relation: Relation) -> None:
        self._uow._check_open()
        id = relation_row_id(relation.newer, relation.older)
        current = self._uow._row(DOCUMENT_RELATIONS, id)
        version = 1 if current is _REMOVED else current.version + 1
        self._uow._write(DOCUMENT_RELATIONS, id, RelationRow(id, copy.deepcopy(relation), version))

    async def remove(self, newer: DocumentId, older: DocumentId) -> None:
        self._uow._check_open()
        id = relation_row_id(newer, older)
        if self._uow._row(DOCUMENT_RELATIONS, id) is not _REMOVED:
            self._uow._write(DOCUMENT_RELATIONS, id, _REMOVED)
