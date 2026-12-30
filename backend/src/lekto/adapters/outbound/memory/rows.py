"""The generic in-memory repository: rows of one table of the unit of work, keyed by UUID
(`MemoryRows`), with optimistic locking on `version` where the rows change
(`MemoryRepository`)."""

import dataclasses
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from lekto.adapters.outbound.memory.database import Table
from lekto.adapters.outbound.memory.private_copy import private
from lekto.core.domain.entity import Entity, Identified
from lekto.core.domain.errors import ConcurrencyError, NotFoundError

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork

_REMOVED = None


def _copy[E](entity: E) -> E:
    """A private copy. `replace` drops transient state such as recorded domain events."""
    return private(dataclasses.replace(entity))  # type: ignore[type-var]


class MemoryRows[K: UUID, E: Identified[UUID]]:
    """Rows that are added, found, listed and removed; what only inserts builds on this."""

    def __init__(self, uow: MemoryUnitOfWork, table: Table[E]) -> None:
        self._uow = uow
        self._table = table

    async def get(self, id: K) -> E:
        entity = await self.find(id)
        if entity is None:
            raise NotFoundError(self._table.name, id)
        return entity

    async def find(self, id: K) -> E | None:
        self._uow._check_open()
        row = self._uow._row(self._table, id)
        return None if row is _REMOVED else _copy(row)

    async def add(self, entity: E) -> None:
        id = entity.id
        if self._uow._row(self._table, id) is not _REMOVED:
            raise self._uow._violated(f"{self._table.name} {id} already exists")
        self._uow._unique_or_fail(self._table, [*self._uow._rows(self._table), entity])
        self._uow._write(self._table, id, _copy(entity))

    async def list_all(self) -> list[E]:
        return [_copy(row) for row in self._all()]

    async def remove(self, id: K) -> None:
        """NotFoundError if missing; ConflictError if a row still refers to it."""
        await self.get(id)
        self._uow._check_unreferenced(self._table, id)
        self._uow._write(self._table, id, _REMOVED)

    def _all(self) -> list[E]:
        self._uow._check_open()
        return self._uow._rows(self._table)

    def _remove_rows(self, rows: list[E]) -> int:
        """Remove the given rows (from `_all`); returns how many."""
        for row in rows:
            self._uow._write(self._table, row.id, _REMOVED)
        return len(rows)

    async def _replace(self, entity: E) -> None:
        """Write the row anew, for rows without a version (`LoginFailures`): none to check."""
        self._uow._check_open()
        if self._uow._row(self._table, entity.id) is _REMOVED:
            raise NotFoundError(self._table.name, entity.id)
        self._uow._write(self._table, entity.id, _copy(entity))

    def _touch(self, id: K, field: str, value: datetime) -> None:
        """Move a usage timestamp forward without changing the version (`MemoryUnitOfWork._touch`):
        no change, so it conflicts with none."""
        row = self._uow._row(self._table, id)
        if row is _REMOVED:
            return
        current = getattr(row, field)
        if current is None or current < value:
            changed = _copy(row)
            setattr(changed, field, value)
            self._uow._touch(self._table, id, field, value, changed)


class MemoryRepository[K: UUID, E: Entity[UUID]](MemoryRows[K, E]):
    """Rows that change: `update` checks the version and raises it."""

    async def update(self, entity: E) -> None:
        self._uow._check_open()
        id = entity.id
        current = self._uow._row(self._table, id)
        if current is _REMOVED:
            raise NotFoundError(self._table.name, id)
        if current.version != entity.version:
            raise ConcurrencyError(f"{self._table.name} {id} was changed concurrently")
        others = [row for row in self._uow._rows(self._table) if row is not current]
        self._uow._unique_or_fail(self._table, [*others, entity])
        entity.version += 1
        self._uow._write(self._table, id, _copy(entity))
