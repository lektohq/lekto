"""Actions on many documents at once, in `bulk_operations`."""

from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import (
    SqlRepository,
    Values,
    reason_column,
    rights_column,
    stored_rights,
    via_columns,
)
from lekto.core.domain.bulk import BulkAction, BulkOperation
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.ids import BulkOperationId, DocumentId, UserId
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.progress import ProgressStatus
from lekto.core.domain.reasons import read_reason
from lekto.core.ports.repository import BulkOperationRepository


class SqlBulkOperationRepository(
    SqlRepository[BulkOperationId, BulkOperation], BulkOperationRepository
):
    kind = "bulk operation"
    table = t.bulk_operations

    async def remove_for_user(self, user: UserId) -> int:
        result = await self._tx.write(delete(self.table).where(self.table.c.user_id == user))
        return result.rowcount

    def _entity(self, row: Row[Any]) -> BulkOperation:
        return BulkOperation(
            id=BulkOperationId(row.id),
            user_id=UserId(row.user_id),
            action=BulkAction.from_json(row.action),
            documents=tuple(DocumentId(UUID(item)) for item in row.documents),
            via=ViaToken.stored(row.via_token_id, row.via_token_name),
            rights=stored_rights(row.rights),
            status=ProgressStatus(row.status),
            position=row.position,
            changed=row.changed,
            unchanged=row.unchanged,
            skipped=[(DocumentId(UUID(item[0])), read_reason(item[1])) for item in row.skipped],
            error=row.error,
            created_at=row.created_at,
            finished_at=row.finished_at,
            version=row.version,
        )

    def _values(self, entity: BulkOperation) -> Values:
        return {
            "id": entity.id,
            "user_id": entity.user_id,
            "action": entity.action.to_json(),
            "documents": [str(id) for id in entity.documents],
            **via_columns(entity.via),
            "rights": rights_column(entity.rights),
            "created_at": entity.created_at,
            "version": entity.version,
            **self._changed(entity),
        }

    def _changed(self, entity: BulkOperation) -> Values:
        """How far the operation is: the action and its documents (up to `MAX_DOCUMENTS` ids)
        are written once, not again with each document done."""
        skipped: list[JsonValue] = [
            [str(id), reason_column(reason)] for id, reason in entity.skipped
        ]
        return {
            "status": entity.status.value,
            "position": entity.position,
            "changed": entity.changed,
            "unchanged": entity.unchanged,
            "skipped": skipped,
            "error": entity.error,
            "finished_at": entity.finished_at,
        }
