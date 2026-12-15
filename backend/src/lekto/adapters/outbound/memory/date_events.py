"""What `document.date_reached` went out for, on a table of the in-memory unit of work."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, UUID, uuid5

from lekto.adapters.outbound.memory.database import DATE_EVENT_MARKS
from lekto.adapters.outbound.memory.rows import MemoryRows
from lekto.core.ports.repository import DateEventMark, DateEventMarkRepository

if TYPE_CHECKING:
    from lekto.adapters.outbound.memory.unit_of_work import MemoryUnitOfWork


@dataclass(frozen=True)
class DateEventMarkRow:
    """A mark (a row keyed by `_row_id`)."""

    id: UUID
    mark: DateEventMark


def _row_id(mark: DateEventMark) -> UUID:
    """The key of the row of `mark`: its document, date (the column of its own, or the field) and
    day, as the SQL table's."""
    source = mark.source
    return uuid5(
        NAMESPACE_URL,
        f"lekto:date-event:{mark.document_id}:{source.column}:{source.field_id}:{source.end}:{mark.day}",
    )


class MemoryDateEventMarkRepository(DateEventMarkRepository):
    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._rows = MemoryRows[UUID, DateEventMarkRow](uow, DATE_EVENT_MARKS)

    async def within(self, first: date, last: date) -> set[DateEventMark]:
        return {row.mark for row in self._rows._all() if first <= row.mark.day <= last}

    async def add(self, marks: Collection[DateEventMark]) -> None:
        for mark in marks:
            row = DateEventMarkRow(_row_id(mark), mark)
            if await self._rows.find(row.id) is None:
                await self._rows.add(row)

    async def purge(self, before: date) -> int:
        return self._rows._remove_rows([row for row in self._rows._all() if row.mark.day < before])
