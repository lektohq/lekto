"""Accounts: created and managed by admins; the first admin comes from configuration.

Deleting keeps the user, deleted (`User.deleted_at`): history keeps naming them and their names
stay taken; an admin restores them. The last active admin can be neither demoted, deactivated
nor deleted. A change that takes away
admin rights also writes the other active admins (version check): of two admins demoting each
other at the same time, one fails.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from lekto.core.domain.documents import Document
from lekto.core.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.identity import (
    ExternalIdentity,
    ProviderGroups,
    check_new_password,
)
from lekto.core.domain.ids import DocumentId, RoleId, SpaceId, UserId
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import Rule
from lekto.core.domain.sorting import sort_key
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import (
    BlockingSpace,
    Role,
    SeenUser,
    Settle,
    Settlement,
    User,
    UserDeletionBlockedError,
    display_name_of,
)
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import PasswordHasher
from lekto.core.ports.repository import PAGE_LIMIT, DocumentFilter, TrashPosition
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor, require_admin
from lekto.core.services._moves import check_receiver, move_by_person
from lekto.core.services._pages import documents_in
from lekto.core.services.auth import set_password
from lekto.core.services.profiles import USER_NAMES_LOCK, check_display_name, check_username
from lekto.core.services.roles import linked_users
from lekto.core.services.rules.changes import ChangeRules
from lekto.core.services.rules.references import (
    disable_rules,
    drop_fallbacks_of_person,
    pause_intake_rules_into,
    pause_intake_rules_of_person,
    refers_to,
)
from lekto.core.services.rules.running import Prepared
from lekto.core.services.webhooks.management import remove_webhooks

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Account:
    """A user with the state of their sign-in methods, for admins."""

    user: User
    has_password: bool
    totp_enabled: bool
    external_identities: list[ExternalIdentity]
    roles_from_provider: bool = False
    """Whether the identity provider gives the user's roles (`ProviderGroups`)."""
    admin_from_provider: bool = False
    """Whether it gives their role admin too (`ProviderGroups.admin_group`)."""


class UserService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        hasher: PasswordHasher | None = None,
        *,
        rules: ChangeRules | None = None,
        groups: ProviderGroups | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._hasher = hasher
        self._rules = rules  # logs the moves of deleting a user, as `DocumentService.move`
        self._groups = groups  # whether the identity provider gives the linked users' roles

    # --- reading --------------------------------------------------------------------------------

    async def list_users(self, actor: Actor) -> list[SeenUser]:
        """Every user, deactivated and deleted ones too, so that history names them; admins see
        them whole, others by id, name and state (`SeenUser`). A choice offers only the active
        ones."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            users = await uow.users.list_all()
            linked = await linked_users(uow, self._groups)
        admin = user.may(TokenRight.ADMIN_MANAGE)
        seen = [SeenUser.of(u, by_admin=admin, from_provider=u.id in linked) for u in users]
        return sorted(seen, key=lambda u: sort_key(u.label))

    async def get(self, actor: Actor, id: UserId) -> SeenUser:
        """Like `list_users`."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            found = await uow.users.find(id)
            linked = await linked_users(uow, self._groups)
        if found is None:
            raise NotFoundError("user", id)
        admin = user.may(TokenRight.ADMIN_MANAGE)
        return SeenUser.of(found, by_admin=admin, from_provider=found.id in linked)

    async def personal_spaces(self, actor: Actor) -> dict[UserId, SpaceId]:
        """The personal space of every user, by user: where a document is handed over to them
        (`DocumentService.move`). Every signed-in user may know them."""
        async with self._uow() as uow:
            await load_actor(uow, actor)
            return await uow.spaces.personal_ids()

    async def own_account(self, actor: Actor) -> Account:
        """The caller's own account."""
        async with self._uow() as uow:
            return await _account(uow, await load_actor(uow, actor), self._groups)

    async def set_preferences(self, actor: Actor, *, character_keys: bool) -> User:
        """The caller's own preferences of the web UI: whether its shortcuts of a single
        character key act."""
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            if user.character_keys is not character_keys:
                user.character_keys = character_keys
                await uow.users.update(user)
                await uow.commit()
            return user

    async def instance_id(self, actor: Actor) -> UUID:
        """The id of this instance, for every caller (`GET /auth/me`;
        `.knowledge/closed/instance-id-fas.md`)."""
        async with self._uow() as uow:
            await load_actor(uow, actor)
            id = await uow.instance.id()
            await uow.commit()  # made now if it was missing
            return id

    async def account(self, actor: Actor, id: UserId) -> Account:
        """Admins only."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            return await _account(uow, await uow.users.get(id), self._groups)

    # --- changes by admins ----------------------------------------------------------------------

    async def create_user(
        self,
        actor: Actor,
        username: str,
        role: Role,
        password: str | None = None,
        *,
        display_name: str | None = None,
    ) -> User:
        """Admins only. Creates the user together with their personal space and, if
        given, a password (which must meet the policy) and a display name (ConflictError if it
        is another user's name).

        With an API token (as a migration uses) only a user with the role `user` and no password
        can be created."""
        if not actor.in_session and (password is not None or role is not Role.USER):
            raise PermissionDeniedError(because(ReasonCode.SESSION_NEEDED_CREATE_USER))
        async with self._uow() as uow:
            # Before the work: a non-admin gets 403, not what is wrong with the password, and
            # no hash is made.
            await require_admin(uow, actor, Action.MANAGE_USERS)
        password_hash = await self._hash(username, password)
        now = self._clock.now()
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            user = await add_user(uow, username, role, now, display_name=display_name)
            if password_hash is not None:
                await set_password(uow, user.id, None, password_hash, now, revoke_tokens=False)
            await uow.commit()
        log.info("user created", extra={"user_id": str(user.id), "role": role.value})
        return user

    async def update(
        self,
        actor: Actor,
        id: UserId,
        *,
        role: Role | None = None,
        active: bool | None = None,
        roles: frozenset[RoleId] | None = None,
    ) -> User:
        """Admins only; role, state and roles (exactly `roles`; NotFoundError for one that does
        not exist) in one transaction. Rights follow the roles at once (every request reads the
        user anew); sessions and tokens stay. The identity provider alone changes the roles of a
        user linked to it while its groups give roles, and their role with an admin group
        (ConflictError `roles_from_provider`). Deactivating ends the
        user's sessions; their API tokens are refused while the account is inactive. The mail
        and folder rules that take items for them pause, and a mailbox or folder whose fallback
        takes everything for them takes nothing without a rule (`rules.references`).

        An API token changes no role and neither deactivates nor reactivates an admin; it only
        deactivates and reactivates users, as a migration does. ConflictError for a deleted
        user (`restore` first)."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            user = (await uow.users.get(id)).require_undeleted()
            new_role = user.role if role is None else role
            new_active = user.active if active is None else active
            new_roles = user.roles if roles is None else roles
            if not actor.in_session and (
                new_role is not user.role
                or new_roles != user.roles
                or (user.is_admin and new_active is not user.active)
            ):
                raise PermissionDeniedError(because(ReasonCode.SESSION_NEEDED_ROLE))
            led = (new_role is not user.role and self._admin_group) or new_roles != user.roles
            if led and user.id in await linked_users(uow, self._groups):
                raise ConflictError(because(ReasonCode.ROLES_FROM_PROVIDER, username=user.label))
            for given in new_roles - user.roles:
                await uow.roles.get(given)
            if (new_role, new_active, new_roles) != (user.role, user.active, user.roles):
                if user.is_active_admin and not (new_active and new_role is Role.ADMIN):
                    await keep_an_admin(uow, user)
                user.role, user.active, user.roles = new_role, new_active, new_roles
                await uow.users.update(user)
                if not new_active:
                    await uow.sessions.remove_for_user(id)
                    await pause_intake_rules_of_person(uow, self._clock.now(), id)
                    await drop_fallbacks_of_person(uow, self._clock.now(), user)
                await uow.commit()
                log.info(
                    "account changed",
                    extra={
                        "user_id": str(id),
                        "role": user.role.value,
                        "active": user.active,
                        "roles": sorted(str(role) for role in user.roles),
                    },
                )
        return user

    @property
    def _admin_group(self) -> bool:
        """Whether the identity provider gives the role admin by a group."""
        return self._groups is not None and self._groups.admin_group is not None

    async def reset_password(
        self, actor: Actor, id: UserId, password: str, *, revoke_tokens: bool = False
    ) -> None:
        """Admins only, not for their own account (that is `AuthService.change_password`, which
        needs the current password). All sessions of the user end and no browser stays a known
        device of theirs; API tokens stay unless `revoke_tokens`. ConflictError for a deleted
        user."""
        _not_own(actor, id, Action.RESET_OWN_PASSWORD)
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            user = (await uow.users.get(id)).require_undeleted()
        password_hash = await self._hash(user.username, password)
        assert password_hash is not None
        now = self._clock.now()
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            (await uow.users.get(id)).require_undeleted()
            credential = await uow.credentials.find(id)
            await set_password(uow, id, credential, password_hash, now, revoke_tokens=revoke_tokens)
            await uow.commit()
        log.info("password reset", extra={"user_id": str(id), "tokens_revoked": revoke_tokens})

    async def disable_totp(self, actor: Actor, id: UserId) -> None:
        """Admins only, for a user who lost their authenticator and recovery codes; not for
        their own account (that is `AuthService.disable_totp`, which needs a code)."""
        _not_own(actor, id, Action.TURN_OFF_OWN_TOTP)
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            await uow.users.get(id)
            credential = await uow.credentials.find(id)
            if credential is not None and credential.totp is not None:
                credential.turn_off_totp()
                await uow.credentials.update(credential)
                await uow.commit()
                log.info("TOTP turned off by an admin", extra={"user_id": str(id)})

    async def unlink_external_identities(self, actor: Actor, id: UserId) -> int:
        """Admins only: remove the user's links to identity providers; not for their own account
        (that is `OidcService.unlink`, which needs a password)."""
        _not_own(actor, id, Action.REMOVE_OWN_LINK)
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            await uow.users.get(id)
            removed = await uow.external_identities.remove_for_user(id)
            await uow.commit()
        return removed

    async def removal(self, actor: Actor, id: UserId) -> list[BlockingSpace]:
        """Admins: the spaces that stop deleting the user until the deletion settles them
        (`delete_user`); empty if nothing does. ConflictError for a deleted user."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            (await uow.users.get(id)).require_undeleted()
            return [blocking for blocking, _ in await _blocking(uow, id)]

    async def delete_user(
        self,
        actor: Actor,
        id: UserId,
        settle: Mapping[SpaceId, Settlement] | None = None,
    ) -> None:
        """Admins only. A space that would stop it needs a decision in `settle` (`removal` lists
        them, UserDeletionBlockedError names those left open): the user's personal space while it
        holds documents moves them into another space (`move_to`); a shared space the user alone
        edits goes with the user if it is empty (`remove`), moves its documents (`move_to`) and
        goes, or gets another editor (`editor`) and stays. Documents move as an admin moves them by
        hand, signed in with a session: an API token deletes no user (REST). All at once: nothing
        happens if one fails.

        Keeps the user, deleted (`User.delete`): inactive, with their names, where history names
        them. Removes the personal space with its rules, the user's memberships of other spaces,
        their webhooks, lenses, actions on many documents and applications of rules, all their
        sign-in data, their push devices and settings, their profile and the contacts'
        identifiers that name them, and what they saw in the inbox. Rules that file into a space
        that goes are disabled; mail and folder rules for them pause, and a mailbox's or folder's
        fallback for them becomes nothing (`rules.references`). ConflictError if the user is
        deleted already."""
        chosen = dict(settle or {})
        async with self._uow() as uow:
            # Before the work: a non-admin is refused before the documents of the spaces named
            # are read and the target's rules run on their texts.
            await require_admin(uow, actor, Action.MANAGE_USERS)
        prepared = await self._arrivals(chosen)
        async with self._uow() as uow:
            admin = await require_admin(uow, actor, Action.MANAGE_USERS)
            user = (await uow.users.get(id)).require_undeleted()
            if user.is_active_admin:
                await keep_an_admin(uow, user)
            now = self._clock.now()
            leaving = await self._settle_spaces(uow, user, chosen, prepared, by=admin, now=now)
            await _remove_spaces(uow, user, leaving, now)
            await _remove_belongings(uow, user, now)
            user.delete(now)
            await uow.users.update(user)
            await uow.commit()
        log.info("user deleted", extra={"user_id": str(id)})

    async def _settle_spaces(
        self,
        uow: UnitOfWork,
        user: User,
        chosen: Mapping[SpaceId, Settlement],
        prepared: Mapping[DocumentId, Prepared],
        *,
        by: User,
        now: datetime,
    ) -> set[SpaceId]:
        """Settle the spaces that stop deleting `user` as `chosen` says, each with a decision
        (`delete_user`): what is moved is moved, who edits instead edits; the spaces that go with
        the user, empty now."""
        blocking = await _blocking(uow, user.id)
        spaces = {space.id: space for _, space in blocking}
        unknown = sorted(set(chosen) - set(spaces), key=str)
        if unknown:
            raise ValidationError(f"spaces: {unknown[0]} does not stop deleting the user")
        if open_ := [item for item, _ in blocking if item.id not in chosen]:
            raise UserDeletionBlockedError(tuple(open_))
        leaving = {
            space.id
            for space in await uow.spaces.list_accessible(user.id)
            if space.personal_of == user.id
        }
        leaving |= {key for key, item in chosen.items() if item.how is not Settle.EDITOR}
        for item, space in blocking:
            settlement = chosen[item.id]
            if settlement.how not in item.choices:
                raise ValidationError(
                    f"spaces: '{space.name}' cannot be settled by {settlement.how.value}"
                )
            if settlement.move_to is not None:
                target = await _move_target(uow, settlement.move_to, leaving)
                for document in await _documents_in(uow, space.id):
                    await move_by_person(
                        uow,
                        document,
                        space,
                        target,
                        by=by,
                        now=now,
                        rules=self._rules,
                        prepared=prepared.get(document.id),
                    )
                # Those in the trash go along, unseen: no one hears of them there.
                for document in await _trash_in(uow, space.id):
                    document.move_to(target.id, now, by_person=True)
                    document.pull_events()
                    await uow.documents.update(document)
            elif settlement.editor is not None:
                editor = await uow.users.find(settlement.editor)
                if editor is None or not editor.active or editor.id == user.id:
                    raise NotFoundError("user", settlement.editor)
                space.set_member(editor.id, SpaceRole.EDIT)
                await uow.spaces.update(space)
        return leaving

    async def restore(self, actor: Actor, id: UserId) -> User:
        """Admins only: bring a deleted user back, inactive, with the role `user` (also a deleted
        admin), a new, empty personal space and nothing else (no password, profile, spaces,
        lenses or webhooks); an admin activates them and gives a role (`update`). ConflictError
        if the user is not deleted."""
        async with self._uow() as uow:
            await require_admin(uow, actor, Action.MANAGE_USERS)
            user = await uow.users.get(id)
            if not user.deleted:
                raise ConflictError(because(ReasonCode.USER_NOT_DELETED, username=user.username))
            user.restore()
            await uow.users.update(user)
            await uow.spaces.add(Space.create_personal(user=id, now=self._clock.now()))
            await uow.commit()
        log.info("user restored", extra={"user_id": str(id)})
        return user

    async def _arrivals(self, chosen: Mapping[SpaceId, Settlement]) -> dict[DocumentId, Prepared]:
        """Outside a transaction: for each document a deletion moves, what the rules of the
        space it moves into need (`ChangeRules.arrival_rules`, as `DocumentService.move`)."""
        if self._rules is None:
            return {}
        arriving: list[tuple[Document, list[Rule]]] = []
        async with self._uow() as uow:
            for space, settlement in chosen.items():
                target = (
                    None
                    if settlement.move_to is None
                    else await uow.spaces.find(settlement.move_to)
                )
                if target is None:
                    continue  # the deletion refuses it
                for document in await _documents_in(uow, space):
                    arriving.append(
                        (document, await self._rules.arrival_rules(uow, document, target))
                    )
        return {
            document.id: await self._rules.prepare(rules, document) for document, rules in arriving
        }

    # --- first admin ----------------------------------------------------------------------------

    async def bootstrap_admin(self, username: str, password: str) -> User | None:
        """Create the first admin, if there is no active admin; otherwise do nothing and return
        None (an existing account is never changed, also not a deactivated admin: the operator
        names a new one to get back in). ConflictError if the name is taken (`add_user`)."""
        async with self._uow() as uow:
            if any(user.is_active_admin for user in await uow.users.list_all()):
                return None
        password_hash = await self._hash(username, password)
        assert password_hash is not None
        now = self._clock.now()
        async with self._uow() as uow:
            if any(user.is_active_admin for user in await uow.users.list_all()):
                return None
            user = await add_user(uow, username, Role.ADMIN, now)
            await set_password(uow, user.id, None, password_hash, now, revoke_tokens=False)
            await uow.commit()
        log.info("first admin created", extra={"user_id": str(user.id)})
        return user

    async def _hash(self, username: str, password: str | None) -> str | None:
        if password is None:
            return None
        if self._hasher is None:
            raise RuntimeError("UserService needs a password hasher to set passwords")
        return await self._hasher.hash(check_new_password(password, username))


def _not_own(actor: Actor, id: UserId, what: Action) -> None:
    if actor.id == id:
        raise PermissionDeniedError(because(ReasonCode.ADMINS_CANNOT, action=what.value))


async def add_user(
    uow: UnitOfWork, username: str, role: Role, now: datetime, *, display_name: str | None = None
) -> User:
    """Add a user with their personal space; ConflictError if the name is taken (looked up for
    the message; the repository's rule catches two requests at once, `core.ports.repository`),
    is another user's display name, or the display name is another user's name. Takes
    `USER_NAMES_LOCK`: the unit must not have written yet."""
    user = User.create(username=username, role=role, now=now)
    user.display_name = display_name_of(display_name)
    await uow.lock(USER_NAMES_LOCK)
    if await uow.users.find_by_username(user.username) is not None:
        raise ConflictError(because(ReasonCode.USERNAME_TAKEN, username=user.username))
    await check_username(uow, user.username)
    await check_display_name(uow, user.id, user.display_name)
    await uow.users.add(user)
    await uow.spaces.add(Space.create_personal(user=user.id, now=user.created_at))
    return user


async def _remove_spaces(
    uow: UnitOfWork, user: User, leaving: Collection[SpaceId], now: datetime
) -> None:
    """Take `user` out of every space, and the spaces `leaving` away with their rules; what files
    into one of them, or names the user, is disabled or paused."""
    for space in await uow.spaces.list_accessible(user.id):
        if space.id not in leaving:
            space.remove_member(user.id)
            await uow.spaces.update(space)
    for space_id in sorted(leaving, key=str):
        gone = await uow.spaces.get(space_id)
        await uow.spaces.remove(space_id)
        await disable_rules(
            uow,
            now,
            because(ReasonCode.RULE_DISABLED_PERSONAL_SPACE, user=user.username)
            if gone.personal_of == user.id
            else because(ReasonCode.RULE_DISABLED_DELETED, kind="space", name=gone.name),
            refers_to(lambda refs: refs.spaces, space_id),
        )
        await pause_intake_rules_into(uow, now, space_id)
    await pause_intake_rules_of_person(uow, now, user.id)
    await drop_fallbacks_of_person(uow, now, user)


async def _remove_belongings(uow: UnitOfWork, user: User, now: datetime) -> None:
    """Delete what is the user's own besides their spaces: what they made for themselves, what
    they started, their ways in, and what is known of them. The user's row stays (`User.delete`),
    so the database removes none of it."""
    id = user.id
    await uow.rules.remove_applications_by(id)
    await remove_webhooks(uow, await uow.webhooks.list_for_owner(id), now)
    await uow.lenses.remove_for_owner(id)
    await uow.sessions.remove_for_user(id)
    await uow.api_tokens.remove_for_user(id)
    await uow.known_devices.remove_for_user(id)
    await uow.push_devices.remove_for_user(id)
    await uow.push_preferences.remove_for_user(id)
    await uow.external_identities.remove_for_user(id)
    await uow.credentials.remove(id)
    await uow.inbox.remove_for_user(id)
    await uow.bulk_operations.remove_for_user(id)
    if await uow.profiles.find(id) is not None:
        await uow.profiles.remove(id)
    await uow.contacts.remove_identifiers_of(id)


async def _blocking(uow: UnitOfWork, id: UserId) -> list[tuple[BlockingSpace, Space]]:
    """The spaces that stop deleting the user (`UserService.delete_user`), by name."""
    found: list[tuple[BlockingSpace, Space]] = []
    for space in await uow.spaces.list_accessible(id):
        personal = space.personal_of == id
        if not personal and space.editors != {id}:
            continue
        documents = await uow.documents.count(DocumentFilter(spaces=frozenset({space.id})), None)
        documents += await uow.documents.count_trash(None, space=space.id)
        if personal and not documents:
            continue  # goes with the user
        if personal:
            choices: tuple[Settle, ...] = (Settle.MOVE_TO,)
        elif documents:
            choices = (Settle.MOVE_TO, Settle.EDITOR)
        else:
            choices = (Settle.REMOVE, Settle.EDITOR)
        found.append((BlockingSpace(space.id, space.name, personal, documents, choices), space))
    return sorted(found, key=lambda pair: (not pair[0].personal, sort_key(pair[0].name)))


async def _documents_in(uow: UnitOfWork, space: SpaceId) -> list[Document]:
    """Every document in the space, whoever may read it."""
    return await documents_in(uow, DocumentFilter(spaces=frozenset({space})))


async def _trash_in(uow: UnitOfWork, space: SpaceId) -> list[Document]:
    """Every document of the space that lies in the trash."""
    found: list[Document] = []
    while True:
        after = None if not found else _position(found[-1])
        page = await uow.documents.query_trash(None, space=space, after=after, limit=PAGE_LIMIT)
        found += page
        if len(page) < PAGE_LIMIT:
            return found


def _position(document: Document) -> TrashPosition:
    assert document.trash is not None
    return TrashPosition(at=document.trash.at, id=document.id)


async def _move_target(uow: UnitOfWork, id: SpaceId, leaving: set[SpaceId]) -> Space:
    """The space documents of a deleted user's space move into: one that stays, and no
    deactivated user's personal space (as a move by hand)."""
    target = await uow.spaces.find(id)
    if target is None or target.id in leaving:
        raise NotFoundError("space", id)
    await check_receiver(uow, target)
    return target


async def keep_an_admin(uow: UnitOfWork, leaving: User) -> None:
    """ConflictError unless another active admin remains. Writes the remaining ones: a
    concurrent change that relies on them fails its version check."""
    others = [
        user
        for user in await uow.users.list_all()
        if user.is_active_admin and user.id != leaving.id
    ]
    if not others:
        raise ConflictError(because(ReasonCode.LAST_ADMIN))
    for other in others:
        await uow.users.update(other)


async def _account(uow: UnitOfWork, user: User, groups: ProviderGroups | None) -> Account:
    credential = await uow.credentials.find(user.id)
    linked = await uow.external_identities.list_for(user.id)
    from_provider = groups is not None and bool(linked)
    return Account(
        user=user,
        has_password=credential is not None and credential.password_hash is not None,
        totp_enabled=credential is not None and credential.totp_enabled,
        external_identities=linked,
        roles_from_provider=from_provider,
        admin_from_provider=from_provider and groups is not None and groups.admin_group is not None,
    )
