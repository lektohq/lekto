"""The roles an admin makes (`domain.roles`): listing, making, changing and deleting them, with
who has each. Admins only; a role gives what it gives at once, and takes it at once when it is
changed or deleted (every request reads the user anew). Who has which role an admin changes
here or at the user (`UserService.update`); for a user linked to the identity provider while
its groups give roles (`ProviderGroups`), the provider alone does (ConflictError
`roles_from_provider`).

Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
"""

import logging
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from lekto.core.domain.errors import ConflictError
from lekto.core.domain.identity import ProviderGroups
from lekto.core.domain.ids import RoleId, UserId
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import require_admin

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RoleView:
    """A role with the users who have it, by id."""

    role: CustomRole
    members: frozenset[UserId]


class RoleService:
    def __init__(
        self, uow: UnitOfWorkFactory, clock: Clock, *, groups: ProviderGroups | None = None
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._groups = groups

    async def list_roles(self, actor: Actor) -> list[RoleView]:
        """Every role, by name."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_ROLES)
            roles = await uow.roles.list_all()
            users = await uow.users.list_all()
        views = [_view(role, users) for role in roles]
        return sorted(views, key=lambda view: (sort_key(view.role.name), str(view.role.id)))

    async def get(self, actor: Actor, id: RoleId) -> RoleView:
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_ROLES)
            return _view(await uow.roles.get(id), await uow.users.list_all())

    async def create(
        self,
        actor: Actor,
        name: str,
        rights: Iterable[TokenRight],
        members: Collection[UserId] = (),
    ) -> RoleView:
        """A role of `name` (ConflictError if another has it, regardless of case) that gives
        `rights` (ValidationError for one that is no right of a role) to `members`."""
        role = CustomRole.create(name=name, rights=rights, now=self._clock.now())
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_ROLES)
            await _check_name_free(uow, role)
            await uow.roles.add(role)
            users = await self._give(uow, role.id, frozenset(members))
            await uow.commit()
        log.info("role created", extra={"role_id": str(role.id), "rights": sorted(role.rights)})
        return _view(role, users)

    async def change(
        self,
        actor: Actor,
        id: RoleId,
        *,
        name: str | None = None,
        rights: Iterable[TokenRight] | None = None,
        members: Collection[UserId] | None = None,
    ) -> RoleView:
        """What is given changes: the name, the rights it gives, who has it (exactly
        `members`)."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_ROLES)
            role = await uow.roles.get(id)
            changed = CustomRole(
                id=role.id,
                name=role.name if name is None else name,
                rights=role.rights if rights is None else frozenset(rights),
                created_at=role.created_at,
                version=role.version,
            )
            if (changed.name, changed.rights) != (role.name, role.rights):
                await _check_name_free(uow, changed)
                await uow.roles.update(changed)
            if members is None:
                users = await uow.users.list_all()
            else:
                users = await self._give(uow, id, frozenset(members))
            await uow.commit()
        log.info("role changed", extra={"role_id": str(id), "rights": sorted(changed.rights)})
        return _view(changed, users)

    async def delete(self, actor: Actor, id: RoleId) -> None:
        """The role goes, and with it what it gave its users, at once."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_ROLES)
            await uow.roles.remove(id)
            await uow.commit()
        log.info("role deleted", extra={"role_id": str(id)})

    async def _give(self, uow: UnitOfWork, id: RoleId, members: frozenset[UserId]) -> list[User]:
        """Exactly `members` have the role `id` from now on; the users, as they are then.
        NotFoundError for one who does not exist, ConflictError for a deleted one and for one
        whose roles the identity provider gives."""
        users = await uow.users.list_all()
        known = {user.id: user for user in users}
        for member in members:
            if member not in known:
                await uow.users.get(member)  # NotFoundError
        linked = await linked_users(uow, self._groups)
        for user in users:
            has, gets = id in user.roles, user.id in members
            if has == gets:
                continue
            user.require_undeleted()
            if user.id in linked:
                raise ConflictError(because(ReasonCode.ROLES_FROM_PROVIDER, username=user.label))
            user.roles = user.roles | {id} if gets else user.roles - {id}
            await uow.users.update(user)
        return users


async def linked_users(uow: UnitOfWork, groups: ProviderGroups | None) -> set[UserId]:
    """The users whose roles the identity provider gives (`ProviderGroups`): those linked to
    it, while its groups give roles; none otherwise."""
    return set() if groups is None else await uow.external_identities.linked_users()


async def _check_name_free(uow: UnitOfWork, role: CustomRole) -> None:
    other = await uow.roles.find_by_name(role.name)
    if other is not None and other.id != role.id:
        raise ConflictError(because(ReasonCode.NAME_TAKEN, name=role.name))


def _view(role: CustomRole, users: Iterable[User]) -> RoleView:
    return RoleView(role, frozenset(user.id for user in users if role.id in user.roles))
