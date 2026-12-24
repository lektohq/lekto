"""In-memory repositories of the users, their roles and profiles."""

from typing import TYPE_CHECKING

from lekto.adapters.outbound.memory.database import (
    ROLES,
)
from lekto.adapters.outbound.memory.rows import MemoryRepository, _copy
from lekto.core.domain.ids import (
    RoleId,
    UserId,
)
from lekto.core.domain.profiles import Profile
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.users import User
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import (
    ProfileRepository,
    RoleRepository,
    UserRepository,
)

if TYPE_CHECKING:
    pass


class MemoryProfileRepository(MemoryRepository[UserId, Profile], ProfileRepository):
    pass


class MemoryUserRepository(MemoryRepository[UserId, User], UserRepository):
    """Reads with each user what their roles give (`User.granted`), as the SQL adapter does."""

    async def find(self, id: UserId) -> User | None:
        found = await super().find(id)
        return None if found is None else self._granted(found)

    async def list_all(self) -> list[User]:
        return [self._granted(user) for user in await super().list_all()]

    async def find_by_username(self, username: str) -> User | None:
        key = name_key(username)
        found = next((_copy(row) for row in self._all() if name_key(row.username) == key), None)
        return None if found is None else self._granted(found)

    def _granted(self, user: User) -> User:
        roles = (self._uow._row(ROLES, id) for id in user.roles)
        user.granted = frozenset(
            right for role in roles if role is not None for right in role.rights
        )
        return user


class MemoryRoleRepository(MemoryRepository[RoleId, CustomRole], RoleRepository):
    async def find_by_name(self, name: str) -> CustomRole | None:
        key = name_key(name)
        return next((_copy(row) for row in self._all() if name_key(row.name) == key), None)
