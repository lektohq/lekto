"""The generic repository on SQL tables, with the explicit mapping between domain objects and
rows; the repositories by area (users, spaces, master data, documents) build on it.

`update` is optimistic: `UPDATE ... WHERE id = :id AND version = :version`. If no row matches,
the entity is missing (NotFoundError) or was changed by someone else (ConcurrencyError). On
Postgres, a concurrent update of the same row waits for the other transaction and then finds
the new version; on SQLite, writers are serialized by the write lock. Why it is built so:
`.knowledge/architecture/lekto-reasons-sql.md`.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import batched
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import ColumnElement, Row, Table, delete, insert, select, true, update

from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.entity import Entity
from lekto.core.domain.errors import ConcurrencyError, NotFoundError, ValidationError
from lekto.core.domain.identity import ViaToken
from lekto.core.domain.json_value import JsonObject, JsonValue, as_object, as_text
from lekto.core.domain.reasons import Reason, reasons_from_json, written
from lekto.core.domain.rights import TokenRight

type Values = dict[str, Any]


def rights_column(rights: frozenset[TokenRight] | None) -> list[str] | None:
    """Rights as stored: their names in order; None for every right."""
    return None if rights is None else sorted(right.value for right in rights)


def stored_rights(value: list[str] | None) -> frozenset[TokenRight] | None:
    """Rights as `rights_column` stored them."""
    return None if value is None else frozenset(TokenRight(item) for item in value)


def reason_column(reason: Reason | None) -> JsonObject | None:
    """A reason as stored; None for none."""
    return None if reason is None else reason.to_json()


def stored_reason(value: JsonValue, text: str | None = None) -> Reason | None:
    """A reason as `reason_column` stored it, read by `read_reason`; None for none."""
    return None if value is None else read_reason(value, text)


def stored_reasons(value: JsonValue, text: str | None) -> tuple[Reason, ...]:
    """The reasons stored next to their English `text` (`reasons_from_json`); each by
    `read_reason` where they have no text."""
    if value is None or text:
        return reasons_from_json(value, text)
    return tuple(read_reason(item) for item in (value if isinstance(value, list) else [value]))


def read_reason(value: JsonValue, text: str | None = None) -> Reason:
    """A stored reason. One this version cannot read (a code of a newer version, parameters
    that do not fit) stays a reason, for what hangs on it: as written in `text`, the English
    stored next to it, or else one that names its code, still with its subject, rule and field."""
    try:
        return Reason.from_json(value)
    except ValidationError:
        if text:
            return written(text)
    found = as_object(value) or {}
    return replace(
        written(f"a reason this version of Lekto cannot read: {found.get('code')}"),
        subject=as_text(found.get("subject")),
        rule=as_text(found.get("rule")),
        field=as_text(found.get("field")),
    )


def via_columns(via: ViaToken | None) -> Values:
    """The columns of `tables._via_token` for `via`."""
    return {
        "via_token_id": None if via is None else via.id,
        "via_token_name": None if via is None else via.name,
    }


KEYS_PER_QUERY = 200
"""Keys a query takes as parameters at most."""


def chunks[T](ids: Iterable[T]) -> Iterator[list[T]]:
    """`ids` in pieces of at most `KEYS_PER_QUERY`, one for each query; none for no ids."""
    return (list(piece) for piece in batched(ids, KEYS_PER_QUERY, strict=False))


class SqlRepository[K: UUID, E: Entity[UUID]]:
    """Common part: a main table with its key (`key`, `id` unless a table names it otherwise)
    and `version`, optionally child tables."""

    kind: ClassVar[str]
    table: ClassVar[Table]
    key: ClassVar[str] = "id"

    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def get(self, id: K) -> E:
        entity = await self.find(id)
        if entity is None:
            raise NotFoundError(self.kind, id)
        return entity

    async def find(self, id: K) -> E | None:
        found = await self._load(self.table.c[self.key] == id)
        return found[0] if found else None

    async def add(self, entity: E) -> None:
        await self._tx.write(insert(self.table).values(self._values(entity)))
        await self._write_children(entity)

    async def update(self, entity: E) -> None:
        id, version = entity.id, entity.version
        key = self.table.c[self.key]
        result = await self._tx.write(
            update(self.table)
            .where(key == id, self.table.c.version == version)
            .values({**self._changed(entity), "version": version + 1})
        )
        if result.rowcount == 0:
            exists = await self._tx.read(select(key).where(key == id))
            if exists.first() is None:
                raise NotFoundError(self.kind, id)
            raise ConcurrencyError(f"{self.kind} {id} was changed concurrently")
        entity.version = version + 1
        await self._delete_children([id])
        await self._write_children(entity)

    def _changed(self, entity: E) -> Values:
        """The columns `update` writes: all of them, unless a repository keeps a column that
        never changes after `add` out of it (a large one, written once)."""
        return self._values(entity)

    async def list_all(self) -> list[E]:
        return await self._load(true())

    async def remove(self, id: K) -> None:
        """Child tables go with the row (ON DELETE CASCADE)."""
        result = await self._tx.write(delete(self.table).where(self.table.c[self.key] == id))
        if result.rowcount == 0:
            raise NotFoundError(self.kind, id)

    async def _load(self, where: ColumnElement[bool]) -> list[E]:
        rows = (await self._tx.read(select(self.table).where(where))).all()
        return await self._entities(rows)

    async def _entities(self, rows: Sequence[Row[Any]]) -> list[E]:
        return [self._entity(row) for row in rows]

    # --- mapping, implemented per entity -------------------------------------------------------

    def _values(self, entity: E) -> Values:
        """Column values of the main table, including id and version."""
        raise NotImplementedError

    def _entity(self, row: Row[Any]) -> E:
        raise NotImplementedError

    async def _write_children(self, entity: E) -> None:
        """Insert the rows of child tables."""

    async def _delete_children(self, ids: list[UUID]) -> None:
        """Delete the rows of child tables."""

    async def _insert_many(self, table: Table, rows: list[Values]) -> None:
        if rows:
            await self._tx.write(insert(table), rows)

    async def _children(
        self, table: Table, parent: str, ids: Iterable[UUID]
    ) -> dict[UUID, list[Row[Any]]]:
        """Rows of a child table, grouped by the parent column."""
        grouped: dict[UUID, list[Row[Any]]] = defaultdict(list)
        column = table.c[parent]
        for chunk in chunks(dict.fromkeys(ids)):
            for row in (await self._tx.read(select(table).where(column.in_(chunk)))).all():
                grouped[row._mapping[parent]].append(row)
        return grouped
