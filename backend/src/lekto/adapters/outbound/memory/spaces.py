"""In-memory repository of the spaces."""

from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.rows import MemoryRepository, _copy
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.ids import (
    SpaceId,
    UserId,
)
from lekto.core.domain.spaces import Space
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import (
    SpaceRepository,
)

if TYPE_CHECKING:
    pass


class MemorySpaceRepository(MemoryRepository[SpaceId, Space], SpaceRepository):
    async def get_personal(self, user: UserId) -> Space:
        for row in self._all():
            if row.personal_of == user:
                return _copy(row)
        raise NotFoundError("personal space of user", user)

    async def personal_ids(self) -> dict[UserId, SpaceId]:
        return {row.personal_of: row.id for row in self._all() if row.personal_of is not None}

    async def find_by_name(self, name: str) -> Space | None:
        key = name_key(name)
        return next(
            (
                _copy(row)
                for row in self._all()
                if row.personal_of is None and name_key(row.name) == key
            ),
            None,
        )

    async def list_accessible(self, user: UserId) -> list[Space]:
        return [_copy(row) for row in self._all() if user in row.members]
