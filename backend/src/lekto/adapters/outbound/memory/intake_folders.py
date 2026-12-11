"""In-memory intake folders with their rules, records, sightings and origins, on the tables of
the in-memory unit of work."""

from collections import Counter
from collections.abc import Collection, Iterable
from typing import Any
from uuid import UUID

from lekto.adapters.outbound.memory.database import (
    DOCUMENTS,
    FOLDER_RECORDS,
    FOLDER_RULES,
    FOLDER_SIGHTINGS,
    INTAKE_FOLDERS,
    SightingRow,
    Table,
    sighting_row_id,
)
from lekto.adapters.outbound.memory.rows import _REMOVED, MemoryRepository, MemoryRows, _copy
from lekto.core.domain.folder_intake import (
    FolderOrigin,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
)
from lekto.core.domain.folder_rules import FolderRule
from lekto.core.domain.ids import DocumentId, FolderRecordId, FolderRuleId, IntakeFolderId
from lekto.core.domain.intake import rule_order
from lekto.core.domain.intake_folders import IntakeFolder
from lekto.core.ports.repository import (
    PAGE_SIZE,
    FolderOriginRepository,
    FolderRecordRepository,
    FolderRuleRepository,
    FolderSightingRepository,
    IntakeFolderRepository,
)


class MemoryIntakeFolderRepository(
    MemoryRepository[IntakeFolderId, IntakeFolder], IntakeFolderRepository
):
    async def list_all(self) -> list[IntakeFolder]:
        return [_copy(row) for row in self._all()]

    async def remove(self, id: IntakeFolderId) -> None:
        """Its rules, records and sightings go with it, as the foreign keys' cascades do."""
        await super().remove(id)
        tables: tuple[Table[Any], ...] = (FOLDER_RULES, FOLDER_RECORDS, FOLDER_SIGHTINGS)
        for table in tables:
            for row in self._uow._rows(table):
                if row.folder_id == id:
                    self._uow._write(table, row.id, _REMOVED)


class MemoryFolderRuleRepository(MemoryRepository[FolderRuleId, FolderRule], FolderRuleRepository):
    async def add(self, rule: FolderRule) -> None:
        self._folder_exists(rule.folder_id)
        await super().add(rule)

    async def of_folder(self, folder: IntakeFolderId) -> list[FolderRule]:
        return [rule for rule in await self.list_all() if rule.folder_id == folder]

    async def list_all(self) -> list[FolderRule]:
        rows = sorted(self._all(), key=lambda rule: (str(rule.folder_id), *rule_order(rule)))
        return [_copy(row) for row in rows]

    def _folder_exists(self, folder: IntakeFolderId) -> None:
        if self._uow._row(INTAKE_FOLDERS, folder) is _REMOVED:
            raise self._uow._violated(f"{self._table.name}: no such intake folder")


class MemoryFolderRecordRepository(
    MemoryRows[FolderRecordId, FolderRecord], FolderRecordRepository
):
    async def put(self, record: FolderRecord) -> None:
        self._uow._check_open()
        if self._uow._row(INTAKE_FOLDERS, record.folder_id) is _REMOVED:
            raise self._uow._violated("folder record: no such intake folder")  # as the key
        self._uow._write(self._table, record.id, _copy(record))

    async def page(
        self,
        folder: IntakeFolderId,
        *,
        outcomes: Collection[FolderOutcome] | None = None,
        rule: FolderRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[FolderRecord]:
        rows = [
            row for row in self._chosen(folder, rule) if not outcomes or row.outcome in outcomes
        ]
        return [_copy(row) for row in _latest(rows)[offset : offset + limit]]

    async def counts(
        self, folder: IntakeFolderId, *, rule: FolderRuleId | None = None
    ) -> dict[FolderOutcome, int]:
        return dict(Counter(row.outcome for row in self._chosen(folder, rule)))

    async def present(self, folder: IntakeFolderId) -> list[FolderRecord]:
        rows = [row for row in self._all() if row.folder_id == folder and row.present]
        return [_copy(row) for row in _latest(rows)]

    async def prune(self, folder: IntakeFolderId, *, keep: int) -> int:
        rows = _latest([row for row in self._all() if row.folder_id == folder])
        return self._remove_rows([row for row in rows[keep:] if not row.present])

    def _chosen(self, folder: IntakeFolderId, rule: FolderRuleId | None) -> list[FolderRecord]:
        return [
            row
            for row in self._all()
            if row.folder_id == folder and (rule is None or row.rule_id == rule)
        ]


def _latest(rows: list[FolderRecord]) -> list[FolderRecord]:
    return sorted(rows, key=lambda row: (row.read_at, row.id), reverse=True)


class MemoryFolderSightingRepository(MemoryRows[UUID, SightingRow], FolderSightingRepository):
    async def of_folder(self, folder: IntakeFolderId) -> list[FolderSighting]:
        found = [row.sighting for row in self._all() if row.folder_id == folder]
        return sorted(found, key=lambda item: item.path)

    async def replace(self, folder: IntakeFolderId, sightings: Iterable[FolderSighting]) -> None:
        if self._uow._row(INTAKE_FOLDERS, folder) is _REMOVED:
            raise self._uow._violated("folder sighting: no such intake folder")  # as the key
        self._remove_rows([row for row in self._all() if row.folder_id == folder])
        for item in {item.path: item for item in sightings}.values():
            id = sighting_row_id(folder, item.path)
            self._uow._write(self._table, id, SightingRow(id=id, folder_id=folder, sighting=item))


class MemoryFolderOriginRepository(MemoryRows[DocumentId, FolderOrigin], FolderOriginRepository):
    """An origin goes with its document, as the foreign key's cascade does."""

    async def add(self, origin: FolderOrigin) -> None:
        if self._uow._row(DOCUMENTS, origin.document_id) is _REMOVED:
            raise self._uow._violated("folder origin: no such document")  # as the foreign key
        await super().add(origin)

    async def find(self, document: DocumentId) -> FolderOrigin | None:
        if self._uow._row(DOCUMENTS, document) is _REMOVED:
            return None
        return await super().find(document)

    async def list_all(self) -> list[FolderOrigin]:
        return [
            origin
            for origin in await super().list_all()
            if (document := self._uow._row(DOCUMENTS, origin.document_id)) is not None
            and document is not _REMOVED
        ]
