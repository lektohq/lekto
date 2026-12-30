"""In-memory repository of the documents' versions."""

import dataclasses
from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.database import (
    DOCUMENT_VERSIONS,
    DocumentVersionRow,
    document_version_row_id,
)
from lekto.adapters.outbound.memory.private_copy import private
from lekto.adapters.outbound.memory.rows import _REMOVED
from lekto.core.domain.documents import Sha256
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.ids import (
    DocumentId,
)
from lekto.core.domain.versions import DocumentVersion
from lekto.core.ports.repository import (
    DocumentVersionRepository,
)

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


class MemoryDocumentVersionRepository(DocumentVersionRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow

    async def add(self, version: DocumentVersion) -> None:
        self._uow._check_open()
        id = document_version_row_id(version.document_id, version.number)
        if self._uow._row(DOCUMENT_VERSIONS, id) not in (None, _REMOVED):
            raise self._uow._violated(f"document version already exists: {version.number}")
        self._uow._write(DOCUMENT_VERSIONS, id, DocumentVersionRow(id, private(version)))

    async def of_document(self, document: DocumentId) -> list[DocumentVersion]:
        self._uow._check_open()
        found = [
            private(row.version)
            for row in self._uow._rows(DOCUMENT_VERSIONS)
            if row.version.document_id == document
        ]
        return sorted(found, key=lambda item: item.number)

    async def find_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        self._uow._check_open()
        return next(
            (
                private(row.version)
                for row in self._uow._rows(DOCUMENT_VERSIONS)
                if row.version.sha256 == sha256 and not row.trashed
            ),
            None,
        )

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        self._uow._check_open()
        found = sorted(
            (
                row.version
                for row in self._uow._rows(DOCUMENT_VERSIONS)
                if row.version.sha256 == sha256 and row.trashed
            ),
            key=lambda version: (version.document_id, version.number),
        )
        return private(found[0]) if found else None

    async def mark_trashed(self, document: DocumentId, trashed: bool) -> None:
        self._uow._check_open()
        for row in self._uow._rows(DOCUMENT_VERSIONS):
            if row.version.document_id == document:
                self._uow._write(
                    DOCUMENT_VERSIONS, row.id, dataclasses.replace(row, trashed=trashed)
                )

    async def move(self, version: DocumentVersion, to: DocumentVersion) -> None:
        self._uow._check_open()
        id = document_version_row_id(version.document_id, version.number)
        if self._uow._row(DOCUMENT_VERSIONS, id) in (None, _REMOVED):
            raise NotFoundError("document version", f"{version.document_id}/{version.number}")
        self._uow._write(DOCUMENT_VERSIONS, id, _REMOVED)
        await self.add(to)
