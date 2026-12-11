"""Folder records, sightings and origins on SQL tables."""

from collections.abc import Collection, Iterable
from typing import Any

from sqlalchemy import Row, delete, func, insert, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.folder_intake import (
    FileAfter,
    FileType,
    FolderOrigin,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
)
from lekto.core.domain.ids import (
    DocumentId,
    FolderRecordId,
    FolderRuleId,
    IntakeFolderId,
)
from lekto.core.domain.reasons import Reason
from lekto.core.ports.repository import (
    PAGE_SIZE,
    FolderOriginRepository,
    FolderRecordRepository,
    FolderSightingRepository,
)

_records, _sightings, _origins = t.folder_records, t.folder_sightings, t.folder_origins


class SqlFolderRecordRepository(FolderRecordRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def find(self, id: FolderRecordId) -> FolderRecord | None:
        row = (await self._tx.read(select(_records).where(_records.c.id == id))).first()
        return None if row is None else _record(row)

    async def put(self, record: FolderRecord) -> None:
        await self._tx.write(delete(_records).where(_records.c.id == record.id))
        await self._tx.write(insert(_records).values(_values(record)))

    async def page(
        self,
        folder: IntakeFolderId,
        *,
        outcomes: Collection[FolderOutcome] | None = None,
        rule: FolderRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> list[FolderRecord]:
        query = select(_records).where(*_chosen(folder, rule))
        if outcomes:
            query = query.where(_records.c.outcome.in_([item.value for item in outcomes]))
        rows = await self._tx.read(
            query.order_by(_records.c.read_at.desc(), _records.c.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return [_record(row) for row in rows]

    async def counts(
        self, folder: IntakeFolderId, *, rule: FolderRuleId | None = None
    ) -> dict[FolderOutcome, int]:
        rows = await self._tx.read(
            select(_records.c.outcome, func.count().label("records"))
            .where(*_chosen(folder, rule))
            .group_by(_records.c.outcome)
        )
        return {FolderOutcome(row.outcome): int(row.records) for row in rows}

    async def present(self, folder: IntakeFolderId) -> list[FolderRecord]:
        rows = await self._tx.read(
            select(_records)
            .where(_records.c.folder_id == folder, *_present())
            .order_by(_records.c.read_at.desc(), _records.c.id.desc())
        )
        return [_record(row) for row in rows]

    async def prune(self, folder: IntakeFolderId, *, keep: int) -> int:
        latest = (
            select(_records.c.id)
            .where(_records.c.folder_id == folder)
            .order_by(_records.c.read_at.desc(), _records.c.id.desc())
            .limit(keep)
        )
        present = select(_records.c.id).where(_records.c.folder_id == folder, *_present())
        result = await self._tx.write(
            delete(_records).where(
                _records.c.folder_id == folder,
                _records.c.id.not_in(latest),
                _records.c.id.not_in(present),
            )
        )
        return int(result.rowcount)


def _chosen(folder: IntakeFolderId, rule: FolderRuleId | None) -> list[Any]:
    """The folder's records, those `rule` took where given."""
    return [
        _records.c.folder_id == folder,
        *([] if rule is None else [_records.c.rule_id == rule]),
    ]


def _present() -> list[Any]:
    """Records of files that lie in the folder still (`FolderRecord.present`)."""
    return [_records.c.after.is_(None), _records.c.gone_at.is_(None)]


def _values(record: FolderRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "folder_id": record.folder_id,
        "path": record.path,
        "size": record.size,
        "modified_at": record.modified_at,
        "file_type": None if record.file_type is None else record.file_type.value,
        "outcome": record.outcome.value,
        "reason": None if record.reason is None else record.reason.to_json(),
        "rule": record.rule,
        "rule_id": record.rule_id,
        "document_id": record.document_id,
        "read_at": record.read_at,
        "decided_at": record.decided_at,
        "after": None if record.after is None else record.after.value,
        "moved_to": record.moved_to,
        "gone_at": record.gone_at,
        "after_failed_at": record.after_failed_at,
    }


def _record(row: Row[Any]) -> FolderRecord:
    return FolderRecord(
        id=FolderRecordId(row.id),
        folder_id=IntakeFolderId(row.folder_id),
        path=row.path,
        size=int(row.size),
        modified_at=row.modified_at,
        file_type=None if row.file_type is None else FileType(row.file_type),
        outcome=FolderOutcome(row.outcome),
        reason=None if row.reason is None else Reason.from_json(row.reason),
        rule=row.rule,
        rule_id=None if row.rule_id is None else FolderRuleId(row.rule_id),
        document_id=None if row.document_id is None else DocumentId(row.document_id),
        read_at=row.read_at,
        decided_at=row.decided_at,
        after=None if row.after is None else FileAfter(row.after),
        moved_to=row.moved_to,
        gone_at=row.gone_at,
        after_failed_at=row.after_failed_at,
    )


class SqlFolderSightingRepository(FolderSightingRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def of_folder(self, folder: IntakeFolderId) -> list[FolderSighting]:
        rows = await self._tx.read(
            select(_sightings).where(_sightings.c.folder_id == folder).order_by(_sightings.c.path)
        )
        return [
            FolderSighting(
                path=row.path,
                size=int(row.size),
                modified_at=row.modified_at,
                seen_at=row.seen_at,
            )
            for row in rows
        ]

    async def replace(self, folder: IntakeFolderId, sightings: Iterable[FolderSighting]) -> None:
        await self._tx.write(delete(_sightings).where(_sightings.c.folder_id == folder))
        rows = [
            {
                "folder_id": folder,
                "path": item.path,
                "size": item.size,
                "modified_at": item.modified_at,
                "seen_at": item.seen_at,
            }
            for item in {item.path: item for item in sightings}.values()
        ]
        if rows:
            await self._tx.write(insert(_sightings), rows)


class SqlFolderOriginRepository(FolderOriginRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def add(self, origin: FolderOrigin) -> None:
        await self._tx.write(
            insert(_origins).values(
                document_id=origin.document_id,
                record_id=origin.record_id,
                folder_id=origin.folder_id,
                folder=origin.folder,
                rule=origin.rule,
                path=origin.path,
                read_at=origin.read_at,
            )
        )

    async def find(self, document: DocumentId) -> FolderOrigin | None:
        row = (
            await self._tx.read(select(_origins).where(_origins.c.document_id == document))
        ).first()
        return None if row is None else _origin(row)

    async def list_all(self) -> list[FolderOrigin]:
        return [_origin(row) for row in await self._tx.read(select(_origins))]


def _origin(row: Row[Any]) -> FolderOrigin:
    return FolderOrigin(
        document_id=DocumentId(row.document_id),
        record_id=FolderRecordId(row.record_id),
        folder_id=IntakeFolderId(row.folder_id),
        folder=row.folder,
        rule=row.rule,
        path=row.path,
        read_at=row.read_at,
    )
