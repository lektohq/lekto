"""Users with their roles, the roles, and the users' profiles."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, select

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import (
    SqlRepository,
    Values,
    chunks,
    rights_column,
    stored_rights,
)
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.ids import RoleId, UserId
from lekto.core.domain.profiles import Profile
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.users import Role, User
from lekto.core.domain.validation import name_key
from lekto.core.ports.repository import ProfileRepository, RoleRepository, UserRepository


class SqlUserRepository(SqlRepository[UserId, User], UserRepository):
    kind = "user"
    table = t.users

    async def find_by_username(self, username: str) -> User | None:
        found = await self._load(t.users.c.username_key == name_key(username))
        return found[0] if found else None

    def _values(self, entity: User) -> Values:
        return {
            "id": entity.id,
            "username": entity.username,
            "username_key": name_key(entity.username),
            "role": entity.role.value,
            "created_at": entity.created_at,
            "active": entity.active,
            "deleted_at": entity.deleted_at,
            "version": entity.version,
            "display_name": entity.display_name,
            "display_name_key": None
            if entity.display_name is None
            else name_key(entity.display_name),
            "character_keys": entity.character_keys,
        }

    async def _entities(self, rows: Sequence[Row[Any]]) -> list[User]:
        ids = [row.id for row in rows]
        roles: dict[UUID, set[RoleId]] = {id: set() for id in ids}
        granted: dict[UUID, set[TokenRight]] = {id: set() for id in ids}
        for chunk in chunks(ids):
            given = (
                select(t.user_roles.c.user_id, t.user_roles.c.role_id, t.roles.c.rights)
                .join(t.roles, t.roles.c.id == t.user_roles.c.role_id)
                .where(t.user_roles.c.user_id.in_(chunk))
            )
            for row in (await self._tx.read(given)).all():
                roles[row.user_id].add(RoleId(row.role_id))
                granted[row.user_id] |= stored_rights(row.rights) or frozenset()
        return [
            User(
                id=UserId(row.id),
                username=row.username,
                role=Role(row.role),
                created_at=row.created_at,
                active=row.active,
                deleted_at=row.deleted_at,
                display_name=row.display_name,
                character_keys=row.character_keys,
                roles=frozenset(roles[row.id]),
                granted=frozenset(granted[row.id]),
                version=row.version,
            )
            for row in rows
        ]

    async def _write_children(self, entity: User) -> None:
        await self._insert_many(
            t.user_roles,
            [{"user_id": entity.id, "role_id": role} for role in sorted(entity.roles)],
        )

    async def _delete_children(self, id: UUID) -> None:
        await self._tx.write(delete(t.user_roles).where(t.user_roles.c.user_id == id))


class SqlRoleRepository(SqlRepository[RoleId, CustomRole], RoleRepository):
    kind = "role"
    table = t.roles

    async def find_by_name(self, name: str) -> CustomRole | None:
        found = await self._load(t.roles.c.name_key == name_key(name))
        return found[0] if found else None

    def _values(self, entity: CustomRole) -> Values:
        return {
            "id": entity.id,
            "name": entity.name,
            "name_key": name_key(entity.name),
            "rights": rights_column(entity.rights),
            "created_at": entity.created_at,
            "version": entity.version,
        }

    def _entity(self, row: Row[Any]) -> CustomRole:
        return CustomRole(
            id=RoleId(row.id),
            name=row.name,
            rights=stored_rights(row.rights) or frozenset(),
            created_at=row.created_at,
            version=row.version,
        )


class SqlProfileRepository(SqlRepository[UserId, Profile], ProfileRepository):
    kind = "profile"
    table = t.user_profiles
    key = "user_id"

    def _values(self, entity: Profile) -> Values:
        return {
            "user_id": entity.id,
            "birth_date": entity.birth_date,
            "email": entity.email,
            "version": entity.version,
        }

    async def _entities(self, rows: Sequence[Row[Any]]) -> list[Profile]:
        ids = [row.user_id for row in rows]
        aliases = await self._children(t.user_aliases, "user_id", ids)
        identifiers = await self._children(t.user_identifiers, "user_id", ids)
        declined = await self._children(t.user_declined_identifiers, "user_id", ids)
        return [
            Profile(
                id=UserId(row.user_id),
                aliases=[
                    alias.name for alias in sorted(aliases[row.user_id], key=lambda a: a.position)
                ],
                birth_date=row.birth_date,
                email=row.email,
                identifiers=sorted(
                    (
                        Identifier(IdentifierKind(item.kind), item.value)
                        for item in identifiers[row.user_id]
                    ),
                    key=lambda item: (item.kind.value, item.value),
                ),
                declined=[
                    Identifier(IdentifierKind(item.kind), item.value)
                    for item in declined[row.user_id]
                ],
                version=row.version,
            )
            for row in rows
        ]

    async def _write_children(self, entity: Profile) -> None:
        await self._insert_many(
            t.user_aliases,
            [
                {
                    "user_id": entity.id,
                    "name": alias,
                    "name_key": name_key(alias),
                    "position": position,
                }
                for position, alias in enumerate(entity.aliases)
            ],
        )
        await self._insert_many(
            t.user_identifiers,
            [
                {"user_id": entity.id, "kind": item.kind.value, "value": item.value}
                for item in entity.identifiers
            ],
        )
        await self._insert_many(
            t.user_declined_identifiers,
            [
                {"user_id": entity.id, "kind": item.kind.value, "value": item.value}
                for item in entity.declined
            ],
        )

    async def remove(self, id: UserId) -> None:
        """The aliases and identifiers hang on the user, not on the profile: deleted first."""
        await self._delete_children(id)
        await super().remove(id)

    async def _delete_children(self, id: UUID) -> None:
        for table in (t.user_aliases, t.user_identifiers, t.user_declined_identifiers):
            await self._tx.write(delete(table).where(table.c.user_id == id))
