"""Spaces: listing, creating, changing and deleting them, and choosing their members.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-permissions.md`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from lekto.core.domain.changes import UNSET, Unset
from lekto.core.domain.errors import ConflictError, NotFoundError, PermissionDeniedError
from lekto.core.domain.ids import SpaceId, UserId
from lekto.core.domain.permissions import can_choose_members, can_manage_space
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space, SpaceRole, space_label
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    load_actor,
    load_lister,
    require_right,
    user_labels,
    visible_space,
)
from lekto.core.services._template_fields import queue_recompute_space
from lekto.core.services.rules.references import (
    disable_rules,
    pause_intake_rules_into,
    refers_to,
)


@dataclass(frozen=True)
class IntakeSpace:
    """What who manages the intake sees of a space, also of one that is not theirs: enough for a
    mail or folder rule to file into it for one of its editors, or for an admin."""

    id: SpaceId
    name: str
    personal_of: UserId | None
    editors: frozenset[UserId]


class SpaceService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def list_spaces(self, actor: Actor, all_users: bool = False) -> list[Space]:
        """The spaces the user is a member of, admins too; with `all_users` (admins only)
        every space. An admin's rights reach every space either way; the list follows the
        reach the admin chose, as the lists of documents, inboxes and rules do. By how they read
        (`space_label`: a personal space by its person's name), as every list sorts names
        (`sort_key`), for REST and MCP alike."""
        async with self._uow() as uow:
            await load_lister(uow, actor, all_users, Action.LIST_ALL_SPACES)
            if all_users:
                spaces = await uow.spaces.list_all()
            else:
                spaces = await uow.spaces.list_accessible(actor.id)
            return await _by_name(uow, spaces)

    async def list_for_intake(self, actor: Actor) -> list[IntakeSpace]:
        """Every space for the rules of the intake, which file for anyone (`manage:intake`), in
        the order of `list_spaces`. Its description and who reads it stay with its members."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            spaces = await _by_name(uow, await uow.spaces.list_all())
        return [
            IntakeSpace(space.id, space.name, space.personal_of, space.editors) for space in spaces
        ]

    async def members(self, actor: Actor, spaces: Iterable[Space]) -> dict[UserId, User]:
        """The members of `spaces`, which the service gave the caller, by id: their names and
        whether they are active (a deactivated member keeps their place until an editor removes
        them)."""
        wanted = {member for space in spaces for member in space.members}
        async with self._uow() as uow:
            await load_actor(uow, actor)
            users = await uow.users.list_all()
        return {user.id: user for user in users if user.id in wanted}

    async def get(self, actor: Actor, id: SpaceId) -> Space:
        """A space the user is a member of, any space for admins; NotFoundError otherwise."""
        async with self._uow() as uow:
            return await visible_space(uow, await load_actor(uow, actor), id)

    async def delete(self, actor: Actor, id: SpaceId) -> None:
        """Editors and admins; never a personal space, and only while it holds no documents,
        also none in the trash (`space_has_trash`). Its rules go with it; other rules that file
        into it are disabled."""
        async with self._uow() as uow:
            space = await _managed_space(uow, await load_actor(uow, actor), id)
            if space.is_personal:
                raise ConflictError(because(ReasonCode.PERSONAL_SPACE_UNDELETABLE))
            if await uow.documents.exists(space=id):
                # Its documents in the trash go for good first (an admin there, or their time).
                if await uow.documents.count_trash(
                    None, space=id
                ) and not await uow.documents.query(
                    DocumentFilter(spaces=frozenset({id})), limit=1
                ):
                    raise ConflictError(because(ReasonCode.SPACE_HAS_TRASH, space=space.name))
                raise ConflictError(because(ReasonCode.SPACE_NOT_EMPTY, space=space.name))
            await uow.spaces.remove(id)
            await disable_rules(
                uow,
                self._clock.now(),
                because(ReasonCode.RULE_DISABLED_DELETED, kind="space", name=space.name),
                refers_to(lambda refs: refs.spaces, id),
            )
            await pause_intake_rules_into(uow, self._clock.now(), id)
            await uow.commit()

    async def create(
        self,
        actor: Actor,
        name: str,
        *,
        members: Mapping[UserId, SpaceRole] | None = None,
        description: str | None = None,
    ) -> Space:
        """A space the caller edits, shared with `members`. An admin may give the members
        alone (without being one), as long as one of them edits; everyone else is always an
        editor of what they create. Members are active users."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            chosen = dict(members or {})
            if not user.may(TokenRight.ADMIN_DOCUMENTS_ALL) or not chosen:
                chosen[user.id] = SpaceRole.EDIT
            for member in chosen:
                await _active_user(uow, member)
            space = Space.create(
                name=name, members=chosen, now=self._clock.now(), description=description
            )
            await _check_name_free(uow, space)
            await uow.spaces.add(space)
            await uow.commit()
        return space

    async def change(
        self,
        actor: Actor,
        id: SpaceId,
        *,
        name: str | None = None,
        description: str | Unset | None = UNSET,
    ) -> Space:
        """Rename (not a personal space) or describe a space: editors and admins; a personal
        space's description its user (and admins), as its members. None (name) or UNSET
        (description) leaves it; None or empty removes the description."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            space = await _managed_space(uow, user, id)
            if (
                space.is_personal
                and not isinstance(description, Unset)
                and not can_choose_members(user, space)
            ):
                raise PermissionDeniedError(because(ReasonCode.PERSONAL_SPACE_DESCRIBE, id=str(id)))
            if name is not None:
                space.rename(name)
                await _check_name_free(uow, space)
            if not isinstance(description, Unset):
                space.describe(description)
            await uow.spaces.update(space)
            await uow.commit()
        return space

    async def set_member(self, actor: Actor, id: SpaceId, member: UserId, role: SpaceRole) -> Space:
        """Add `member` or change their role: editors and admins; in a personal space its user
        and admins. The member is an active user. Template fields that read other documents
        are computed anew (who reads a document decides what they see of others)."""
        async with self._uow() as uow:
            space = await _members_space(uow, await load_actor(uow, actor), id)
            await _active_user(uow, member)
            space.set_member(member, role)
            await uow.spaces.update(space)
            await queue_recompute_space(uow, space.id, self._clock.now())
            await uow.commit()
        return space

    async def remove_member(self, actor: Actor, id: SpaceId, member: UserId) -> Space:
        """As `set_member`; and every member leaves a space themselves, a reader too. A space
        keeps one editor; the user of a personal space stays."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            if member == user.id and (found := await uow.spaces.find(id)) is not None:
                space = found if found.role_of(user.id) is not None else None
            else:
                space = None
            if space is None:
                space = await _members_space(uow, user, id)
            space.remove_member(member)
            await uow.spaces.update(space)
            await queue_recompute_space(uow, space.id, self._clock.now())
            await uow.commit()
        return space


async def _by_name(uow: UnitOfWork, spaces: Iterable[Space]) -> list[Space]:
    """`spaces` as every list sorts them: by how they read (`space_label`)."""
    people = await user_labels(uow)
    return sorted(spaces, key=lambda space: (sort_key(space_label(space, people)), str(space.id)))


async def _managed_space(uow: UnitOfWork, user: User, id: SpaceId) -> Space:
    space = await visible_space(uow, user, id)
    if not can_manage_space(user, space):
        raise PermissionDeniedError(because(ReasonCode.SPACE_MANAGE, id=str(id)))
    return space


async def _members_space(uow: UnitOfWork, user: User, id: SpaceId) -> Space:
    space = await visible_space(uow, user, id)
    if not can_choose_members(user, space):
        code = ReasonCode.SPACE_MEMBERS_PERSONAL if space.is_personal else ReasonCode.SPACE_MEMBERS
        raise PermissionDeniedError(because(code, id=str(id)))
    return space


async def _active_user(uow: UnitOfWork, id: UserId) -> User:
    user = await uow.users.find(id)
    if user is None or not user.active:
        # Only an active user is chosen; a deactivated or deleted one is none to choose.
        raise NotFoundError("user", id)
    return user


async def _check_name_free(uow: UnitOfWork, space: Space) -> None:
    """Names of the spaces that are nobody's personal one are unique. The repository holds
    that rule too (`core.ports.repository`); this look-up gives the message."""
    if space.is_personal:
        return
    other = await uow.spaces.find_by_name(space.name)
    if other is not None and other.id != space.id:
        raise ConflictError(because(ReasonCode.SPACE_NAME_TAKEN, space=space.name))
