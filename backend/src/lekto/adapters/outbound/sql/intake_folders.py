"""Intake folder and folder rule repositories on SQL tables."""

from datetime import timedelta
from typing import Any

from sqlalchemy import Row, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import SqlRepository, Values
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_rules import FolderRule, conditions_from_json, conditions_to_json
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, SpaceId, UserId
from lekto.core.domain.intake import Fallback, rule_order
from lekto.core.domain.intake_folders import AfterTaking, IntakeFolder, IntakeFolderStatus
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import FolderRuleRepository, IntakeFolderRepository


class SqlIntakeFolderRepository(
    SqlRepository[IntakeFolderId, IntakeFolder], IntakeFolderRepository
):
    kind = "intake folder"
    table = t.intake_folders

    async def list_all(self) -> list[IntakeFolder]:
        rows = await self._tx.read(select(self.table))
        return [self._entity(row) for row in rows]

    def _entity(self, row: Row[Any]) -> IntakeFolder:
        return IntakeFolder(
            id=IntakeFolderId(row.id),
            name=row.name,
            path=row.path,
            recursive=row.recursive,
            interval=timedelta(seconds=row.interval_seconds),
            fallback=Fallback(row.fallback),
            fallback_user_id=None if row.fallback_user_id is None else UserId(row.fallback_user_id),
            fallback_reason=_reason(row.fallback_reason),
            after=AfterTaking(row.after),
            move_to=row.move_to,
            failed_to=row.failed_to,
            enabled=row.enabled,
            status=IntakeFolderStatus(
                last_attempt_at=row.last_attempt_at,
                last_success_at=row.last_success_at,
                error=_reason(row.error),
                files=row.files,
                documents=row.documents,
                file_failed_at=row.file_failed_at,
                file_failed=_reason(row.file_failed),
            ),
            created_at=row.created_at,
            updated_at=row.updated_at,
            version=row.version,
        )

    def _values(self, entity: IntakeFolder) -> Values:
        status = entity.status
        return {
            "id": entity.id,
            "name": entity.name,
            "name_key": name_key(entity.name),
            "path": entity.path,
            "recursive": entity.recursive,
            "interval_seconds": int(entity.interval.total_seconds()),
            "fallback": entity.fallback.value,
            "fallback_user_id": entity.fallback_user_id,
            "fallback_reason": (
                None if entity.fallback_reason is None else entity.fallback_reason.to_json()
            ),
            "after": entity.after.value,
            "move_to": entity.move_to,
            "failed_to": entity.failed_to,
            "enabled": entity.enabled,
            "last_attempt_at": status.last_attempt_at,
            "last_success_at": status.last_success_at,
            "error": None if status.error is None else status.error.to_json(),
            "files": status.files,
            "documents": status.documents,
            "file_failed_at": status.file_failed_at,
            "file_failed": None if status.file_failed is None else status.file_failed.to_json(),
            "created_at": entity.created_at,
            "updated_at": entity.updated_at,
            "version": entity.version,
        }


class SqlFolderRuleRepository(SqlRepository[FolderRuleId, FolderRule], FolderRuleRepository):
    kind = "folder rule"
    table = t.folder_rules

    async def of_folder(self, folder: IntakeFolderId) -> list[FolderRule]:
        return await self._ordered(self.table.c.folder_id == folder)

    async def list_all(self) -> list[FolderRule]:
        return await self._ordered(None)

    async def _ordered(self, where: Any) -> list[FolderRule]:
        query = select(self.table)
        if where is not None:
            query = query.where(where)
        # Ordered here by `rule_order`, not by the database.
        rules = [self._entity(row) for row in await self._tx.read(query)]
        return sorted(rules, key=lambda rule: (str(rule.folder_id), *rule_order(rule)))

    def _entity(self, row: Row[Any]) -> FolderRule:
        enabled: bool = row.enabled
        reason = _reason(row.disabled_reason)
        try:
            conditions = conditions_from_json(row.conditions)
        except ValidationError as error:
            # A limit tightened without a revision, or a row written by hand: the rule comes
            # paused and without its conditions; it takes a change only with them anew.
            conditions = None
            enabled, reason = False, because(ReasonCode.FOLDER_RULE_UNREADABLE, detail=str(error))
        return FolderRule(
            id=FolderRuleId(row.id),
            folder_id=IntakeFolderId(row.folder_id),
            name=row.name,
            priority=row.priority,
            conditions=conditions,
            user_id=UserId(row.user_id),
            space_id=None if row.space_id is None else SpaceId(row.space_id),
            enabled=enabled,
            disabled_reason=reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
            version=row.version,
        )

    def _values(self, entity: FolderRule) -> Values:
        return {
            "id": entity.id,
            "folder_id": entity.folder_id,
            "name": entity.name,
            "priority": entity.priority,
            "conditions": conditions_to_json(entity.conditions),
            "user_id": entity.user_id,
            "space_id": entity.space_id,
            "enabled": entity.enabled,
            "disabled_reason": (
                None if entity.disabled_reason is None else entity.disabled_reason.to_json()
            ),
            "created_at": entity.created_at,
            "updated_at": entity.updated_at,
            "version": entity.version,
        }


def _reason(value: Any) -> Reason | None:
    return None if value is None else Reason.from_json(value)
