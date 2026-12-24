"""The devices of web push in SQL."""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import SqlRepository, Values, chunks
from lekto.core.domain.ids import ApiTokenId, DocumentId, PushDeviceId, UserId
from lekto.core.domain.push import PendingNotice, PushDevice, PushKind, PushPreferences
from lekto.core.ports.push import PushDeviceRepository, PushPreferencesRepository


class SqlPushDeviceRepository(SqlRepository[PushDeviceId, PushDevice], PushDeviceRepository):
    kind = "push device"
    table = t.push_devices

    async def find_by_endpoint(self, endpoint: str) -> PushDevice | None:
        found = await self._load(self.table.c.endpoint == endpoint)
        return found[0] if found else None

    async def list_for(self, user: UserId) -> list[PushDevice]:
        rows = await self._tx.read(
            select(self.table)
            .where(self.table.c.user_id == user)
            .order_by(self.table.c.created_at, self.table.c.id)
        )
        return await self._entities(rows.all())

    async def remove_for_user(self, user: UserId) -> int:
        result = await self._tx.write(delete(self.table).where(self.table.c.user_id == user))
        return result.rowcount

    async def remove_for_tokens(self, tokens: Collection[ApiTokenId]) -> int:
        removed = 0
        for chunk in chunks(tokens):
            result = await self._tx.write(
                delete(self.table).where(self.table.c.api_token_id.in_(chunk))
            )
            removed += result.rowcount
        return removed

    def _values(self, entity: PushDevice) -> Values:
        return {
            "id": entity.id,
            "user_id": entity.user_id,
            "endpoint": entity.endpoint,
            "p256dh": entity.p256dh,
            "auth": entity.auth,
            "name": entity.name,
            "locale": entity.locale,
            "created_at": entity.created_at,
            "last_success_at": entity.last_success_at,
            "failures": entity.failures,
            "api_token_id": entity.api_token_id,
            "version": entity.version,
        }

    def _entity(self, row: Row[Any]) -> PushDevice:
        return PushDevice(
            id=PushDeviceId(row.id),
            user_id=UserId(row.user_id),
            endpoint=row.endpoint,
            p256dh=row.p256dh,
            auth=row.auth,
            name=row.name,
            locale=row.locale,
            created_at=row.created_at,
            last_success_at=row.last_success_at,
            failures=row.failures,
            api_token_id=None if row.api_token_id is None else ApiTokenId(row.api_token_id),
            version=row.version,
        )


class SqlPushPreferencesRepository(
    SqlRepository[UserId, PushPreferences], PushPreferencesRepository
):
    kind = "push preferences"
    table = t.push_preferences
    key = "user_id"

    async def save(self, preferences: PushPreferences) -> None:
        if await self.find(preferences.id) is None:
            await self.add(preferences)
        else:
            await self.update(preferences)

    async def remove_for_user(self, user: UserId) -> int:
        result = await self._tx.write(delete(self.table).where(self.table.c.user_id == user))
        return result.rowcount

    def _values(self, entity: PushPreferences) -> Values:
        return {
            "user_id": entity.id,
            "kinds": sorted(kind.value for kind in entity.kinds),
            "titles": entity.titles,
            "pending": [str(document) for document in entity.pending],
            "notices": [notice.to_json() for notice in entity.notices],
            "version": entity.version,
        }

    def _entity(self, row: Row[Any]) -> PushPreferences:
        return PushPreferences(
            id=UserId(row.user_id),
            kinds=frozenset(PushKind(kind) for kind in row.kinds if kind in PushKind),
            titles=row.titles,
            pending=tuple(DocumentId(UUID(document)) for document in row.pending),
            notices=tuple(
                notice
                for item in row.notices or []
                if (notice := PendingNotice.from_json(item)) is not None
            ),
            version=row.version,
        )
