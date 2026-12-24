"""In-memory repositories of the master data: contacts, document types, tags and fields."""

from typing import TYPE_CHECKING
from uuid import UUID

from lekto.adapters.outbound.memory.rows import MemoryRepository, _copy
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentTypeId,
    FieldId,
    TagId,
    UserId,
)
from lekto.core.domain.master_data import Contact, DocumentType, MasterData, Tag, TagScope
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import (
    ContactRepository,
    DocumentTypeRepository,
    FieldDefinitionRepository,
    TagRepository,
)

if TYPE_CHECKING:
    pass


class MemoryNamedRepository[K: UUID, E: MasterData](MemoryRepository[K, E]):
    async def find_by_name(self, name: str) -> E | None:
        key = name_key(name)
        return next((_copy(row) for row in self._all() if name_key(row.name) == key), None)


class MemoryContactRepository(MemoryNamedRepository[ContactId, Contact], ContactRepository):
    async def remove_identifiers_of(self, user: UserId) -> None:
        for contact in self._all():
            if any(item.user_id == user for item in contact.identifiers):
                updated = _copy(contact)
                updated.identifiers = [item for item in contact.identifiers if item.user_id != user]
                updated.version += 1
                self._uow._write(self._table, contact.id, updated)

    async def find_by_identifier(self, kind: IdentifierKind, value: str) -> Contact | None:
        key = (kind, value)
        return next(
            (_copy(row) for row in self._all() if any(item.key == key for item in row.identifiers)),
            None,
        )


class MemoryDocumentTypeRepository(
    MemoryNamedRepository[DocumentTypeId, DocumentType], DocumentTypeRepository
):
    pass


class MemoryFieldDefinitionRepository(
    MemoryNamedRepository[FieldId, FieldDefinition], FieldDefinitionRepository
):
    pass


class MemoryTagRepository(MemoryNamedRepository[TagId, Tag], TagRepository):
    async def find_by_name(self, name: str, scope: TagScope = TagScope.DOCUMENT) -> Tag | None:
        key = name_key(name)
        return next(
            (_copy(row) for row in self._all() if row.scope is scope and name_key(row.name) == key),
            None,
        )
