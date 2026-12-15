"""What `document.date_reached` went out for, in `date_event_marks`."""

from collections.abc import Collection
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import KEYS_PER_QUERY
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.ids import DocumentId, FieldId
from lekto.core.ports.repository import (
    DateColumn,
    DateEventMark,
    DateEventMarkRepository,
    DateSource,
)

_END = ".end"


class SqlDateEventMarkRepository(DateEventMarkRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def within(self, first: date, last: date) -> set[DateEventMark]:
        marks = t.date_event_marks
        rows = await self._tx.read(select(marks).where(marks.c.day >= first, marks.c.day <= last))
        return {_mark(row) for row in rows}

    async def add(self, marks: Collection[DateEventMark]) -> None:
        table = t.date_event_marks
        values = [
            {"document_id": mark.document_id, "source": _source(mark.source), "day": mark.day}
            for mark in marks
        ]
        for start in range(0, len(values), KEYS_PER_QUERY):
            statement = self._tx.database.insert(table).values(
                values[start : start + KEYS_PER_QUERY]
            )
            await self._tx.write(statement.on_conflict_do_nothing())

    async def purge(self, before: date) -> int:
        marks = t.date_event_marks
        result = await self._tx.write(delete(marks).where(marks.c.day < before))
        return int(result.rowcount)


def _source(source: DateSource) -> str:
    """The column `source`: a date of the document's own (`DateColumn`: `document_date`,
    `resubmission`, `retention`), or the field's id, with `.end` for an end."""
    named = source.column.value if source.field_id is None else str(source.field_id)
    return named + _END if source.end else named


def _mark(row: Row[Any]) -> DateEventMark:
    source: str = row.source
    end = source.endswith(_END)
    named = source.removesuffix(_END)
    if named in DateColumn:
        kept = DateSource(column=DateColumn(named))
    else:
        kept = DateSource(FieldId(UUID(named)), end=end)
    return DateEventMark(document_id=DocumentId(row.document_id), source=kept, day=row.day)
