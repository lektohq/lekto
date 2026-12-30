"""In-memory rule repositories, on the tables of the in-memory unit of work."""

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID

from lekto.adapters.outbound.memory.database import (
    RULE_APPLICATIONS,
    RULE_DATE_MARKS,
    RULE_VERSIONS,
    DateMarkRow,
    Table,
    date_mark_row_id,
    row_key,
)
from lekto.adapters.outbound.memory.private_copy import private
from lekto.adapters.outbound.memory.rows import _REMOVED, MemoryRepository, MemoryRows, _copy
from lekto.core.domain.bulk import BulkOperation
from lekto.core.domain.date_trigger import DateMark
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.ids import (
    BulkOperationId,
    DocumentId,
    RuleApplicationId,
    RuleId,
    SpaceId,
    UserId,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rules import Rule, RuleApplication, RuleScope, RuleVersion
from lekto.core.ports.repository import (
    BulkOperationRepository,
    RuleApplicationRepository,
    RuleRepository,
)

if TYPE_CHECKING:
    from collections.abc import Collection

    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


@dataclass
class RuleVersionRow:
    """A stored rule version (a row keyed by `rule_version_row_id`)."""

    id: UUID
    item: RuleVersion


def rule_version_row_id(rule: RuleId, number: int) -> UUID:
    """The key of the row of version `number` of `rule`."""
    return row_key("rule-version", rule, number)


class MemoryRuleRepository(MemoryRepository[RuleId, Rule], RuleRepository):
    def __init__(self, uow: MemoryUnitOfWork, table: Table[Rule]) -> None:
        super().__init__(uow, table)
        self._versions = MemoryRows[UUID, RuleVersionRow](uow, RULE_VERSIONS)
        self._applications = MemoryRepository[RuleApplicationId, RuleApplication](
            uow, RULE_APPLICATIONS
        )
        self._marks = MemoryRows[UUID, DateMarkRow](uow, RULE_DATE_MARKS)

    async def add(self, rule: Rule) -> None:
        await super().add(rule)
        await self._store_version(rule.current)

    async def update(self, rule: Rule) -> None:
        await super().update(rule)
        await self._store_version(rule.current)
        if rule.deleted_at is not None:
            # The marks of the dates go with their rule.
            self._marks._remove_rows(
                [row for row in self._marks._all() if row.mark.rule_id == rule.id]
            )

    async def list_for(
        self, *, spaces: Collection[SpaceId] | None, include_global: bool
    ) -> list[Rule]:
        wanted = None if spaces is None else set(spaces)
        return [
            _copy(row)
            for row in self._all()
            if row.deleted_at is None
            and (
                (row.scope is RuleScope.GLOBAL and include_global)
                or (row.scope is RuleScope.SPACE and (wanted is None or row.space_id in wanted))
            )
        ]

    async def versions(self, id: RuleId) -> list[RuleVersion]:
        await self.get(id)
        found = [_copy(row).item for row in self._versions._all() if row.item.rule_id == id]
        return sorted(found, key=lambda version: version.number)

    async def get_version(self, id: RuleId, number: int) -> RuleVersion:
        await self.get(id)
        row = await self._versions.find(rule_version_row_id(id, number))
        if row is None:
            raise NotFoundError(
                "rule version",
                id,
                because(ReasonCode.RULE_VERSION_NOT_FOUND, number=number, id=str(id)),
            )
        return row.item

    async def remove_applications_by(self, user: UserId) -> int:
        return self._applications._remove_rows(
            [row for row in self._applications._all() if row.user_id == user]
        )

    async def date_marks(self, rule: RuleId, documents: Collection[DocumentId]) -> list[DateMark]:
        wanted = set(documents)
        return sorted(
            (
                row.mark
                for row in self._marks._all()
                if row.mark.rule_id == rule and row.mark.document_id in wanted
            ),
            key=_mark_order,
        )

    async def pending_date_marks(self) -> list[DateMark]:
        return sorted((row.mark for row in self._marks._all() if row.mark.pending), key=_mark_order)

    async def mark_dates(self, marks: Collection[DateMark]) -> None:
        for mark in marks:
            id = date_mark_row_id(mark.rule_id, mark.document_id, mark.day)
            self._uow._write(RULE_DATE_MARKS, id, DateMarkRow(id, private(mark)))

    async def unmark_date(self, rule: RuleId, document: DocumentId, day: date) -> None:
        self._marks._remove_rows(
            [row for row in self._marks._all() if row.id == date_mark_row_id(rule, document, day)]
        )

    async def _store_version(self, version: RuleVersion) -> None:
        id = rule_version_row_id(version.rule_id, version.number)
        if self._uow._row(RULE_VERSIONS, id) is _REMOVED:
            await self._versions.add(RuleVersionRow(id, version))


def _mark_order(mark: DateMark) -> tuple[UUID, UUID, date]:
    return mark.rule_id, mark.document_id, mark.day


class MemoryRuleApplicationRepository(
    MemoryRepository[RuleApplicationId, RuleApplication], RuleApplicationRepository
):
    pass


class MemoryBulkOperationRepository(
    MemoryRepository[BulkOperationId, BulkOperation], BulkOperationRepository
):
    async def remove_for_user(self, user: UserId) -> int:
        return self._remove_rows([row for row in self._all() if row.user_id == user])
