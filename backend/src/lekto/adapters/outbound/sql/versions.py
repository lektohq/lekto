"""The versions of each document's original, in `document_versions`."""

from typing import Any

from sqlalchemy import Row, delete, insert, not_, select, update

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.documents import Sha256
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.repository import DocumentVersionRepository


class SqlDocumentVersionRepository(DocumentVersionRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def add(self, version: DocumentVersion) -> None:
        # A number or file taken already: the transaction's ConflictError.
        await self._tx.write(insert(t.document_versions), [_row(version)])

    async def of_document(self, document: DocumentId) -> list[DocumentVersion]:
        table = t.document_versions
        rows = await self._tx.read(
            select(table).where(table.c.document_id == document).order_by(table.c.number)
        )
        return [_version(row) for row in rows]

    async def find_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        table = t.document_versions
        rows = list(
            await self._tx.read(
                select(table).where(table.c.sha256 == sha256.hex, not_(table.c.trashed))
            )
        )
        return _version(rows[0]) if rows else None

    async def find_in_trash_by_sha256(self, sha256: Sha256) -> DocumentVersion | None:
        table = t.document_versions
        rows = list(
            await self._tx.read(
                select(table)
                .where(table.c.sha256 == sha256.hex, table.c.trashed)
                .order_by(table.c.document_id, table.c.number)
                .limit(1)
            )
        )
        return _version(rows[0]) if rows else None

    async def mark_trashed(self, document: DocumentId, trashed: bool) -> None:
        table = t.document_versions
        # Back in use, a version whose file came in again meanwhile: the transaction's
        # ConflictError (the services check first, `duplicate_of`).
        await self._tx.write(
            update(table).where(table.c.document_id == document).values(trashed=trashed)
        )

    async def move(self, version: DocumentVersion, to: DocumentVersion) -> None:
        table = t.document_versions
        removed = await self._tx.write(
            delete(table).where(
                table.c.document_id == version.document_id, table.c.number == version.number
            )
        )
        if removed.rowcount != 1:
            raise NotFoundError("document version", f"{version.document_id}/{version.number}")
        # A number taken already: the transaction's ConflictError.
        await self._tx.write(insert(t.document_versions), [_row(to)])


def _row(version: DocumentVersion) -> dict[str, Any]:
    return {
        "document_id": version.document_id,
        "number": version.number,
        "sha256": version.sha256.hex,
        "original_filename": version.original_filename,
        "media_type": version.media_type,
        "kind": version.kind.value,
        "created_at": version.created_at,
        "created_by": version.created_by,
        "detail": dict(version.detail),
    }


def _version(row: Row[Any]) -> DocumentVersion:
    return DocumentVersion(
        document_id=DocumentId(row.document_id),
        number=row.number,
        sha256=Sha256(row.sha256),
        original_filename=row.original_filename,
        media_type=row.media_type,
        kind=VersionKind(row.kind),
        created_at=row.created_at,
        created_by=None if row.created_by is None else UserId(row.created_by),
        detail=dict(row.detail or {}),
    )
