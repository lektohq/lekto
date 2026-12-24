"""Roles an admin makes give their members rights of roles (`manage:…`) at once and take them at
once; a user linked to the identity provider gets the roles its groups name
(`.knowledge/plans/roles-and-proposals.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import pytest

from lekto.adapters.outbound.memory.users import MemoryUserRepository
from lekto.core.domain.errors import (
    AuthenticationError,
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.identity import ProviderGroups
from lekto.core.domain.ids import RoleId, UserId, new_id
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from lekto.core.services.auth import AuthService
from tests.builders import PASSWORD
from tests.unit.services.support import World
from tests.unit.services.test_oidc import link, round_trip

CREATE = TokenRight.MANAGE_CONTACTS_CREATE
MAINTAIN = TokenRight.MANAGE_CONTACTS


def _code(error: pytest.ExceptionInfo[Exception]) -> ReasonCode | None:
    reason = getattr(error.value, "reason", None)
    return None if reason is None else reason.code


async def _rights(world: World, user: User) -> frozenset[TokenRight]:
    async with world.uow() as uow:
        found = await uow.users.get(user.id)
    return frozenset(right for right in TokenRight if found.may(right))


async def test_a_role_gives_its_rights_at_once_and_takes_them_at_once(world: World) -> None:
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    with pytest.raises(PermissionDeniedError) as refused:
        await world.master_data.create_contact(Actor(clerk.id), "ACME")
    assert _code(refused) is ReasonCode.RIGHT_MISSING

    made = await world.roles.create(Actor(admin.id), "Master data", [CREATE], [clerk.id])
    assert made.members == {clerk.id}
    assert {CREATE} <= await _rights(world, clerk)
    assert MAINTAIN not in await _rights(world, clerk)
    acme = await world.master_data.create_contact(Actor(clerk.id), "ACME")
    with pytest.raises(PermissionDeniedError) as refused:
        await world.master_data.change_contact(Actor(clerk.id), acme.id, name="ACME Ltd")
    assert _code(refused) is ReasonCode.RIGHT_MISSING

    # Maintaining includes creating.
    await world.roles.change(Actor(admin.id), made.role.id, rights=[MAINTAIN])
    assert {CREATE, MAINTAIN} <= await _rights(world, clerk)
    await world.master_data.change_contact(Actor(clerk.id), acme.id, name="ACME Ltd")

    await world.roles.delete(Actor(admin.id), made.role.id)
    assert not {CREATE, MAINTAIN} & await _rights(world, clerk)
    async with world.uow() as uow:
        assert not (await uow.users.get(clerk.id)).roles


async def test_only_admins_manage_roles(world: World) -> None:
    admin, user = await world.user("admin", role=Role.ADMIN), await world.user("user")
    made = await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    for attempt in (
        world.roles.list_roles(Actor(user.id)),
        world.roles.get(Actor(user.id), made.role.id),
        world.roles.create(Actor(user.id), "Mine", [MAINTAIN]),
        world.roles.change(Actor(user.id), made.role.id, members=[user.id]),
        world.roles.delete(Actor(user.id), made.role.id),
    ):
        with pytest.raises(PermissionDeniedError) as refused:
            await attempt
        assert _code(refused) is ReasonCode.ADMINS_ONLY
    assert [view.role.name for view in await world.roles.list_roles(Actor(admin.id))] == ["Intake"]


async def test_a_role_has_a_free_name_and_rights_of_roles_alone(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    made = await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    with pytest.raises(ConflictError):
        await world.roles.create(Actor(admin.id), "INTAKE", [])
    other = await world.roles.create(Actor(admin.id), "System", [TokenRight.MANAGE_SYSTEM])
    with pytest.raises(ConflictError) as taken:
        await world.roles.change(Actor(admin.id), other.role.id, name="intake")
    assert _code(taken) is ReasonCode.NAME_TAKEN
    for right in (TokenRight.ADMIN_MANAGE, TokenRight.DOCUMENTS_READ):
        with pytest.raises(ValidationError) as refused:
            await world.roles.create(Actor(admin.id), "More", [right])
        assert _code(refused) is ReasonCode.ROLE_RIGHT_INVALID
    renamed = await world.roles.change(Actor(admin.id), made.role.id, name="Eingang")
    assert renamed.role.name == "Eingang" and renamed.role.rights == {TokenRight.MANAGE_INTAKE}


async def test_members_are_users_who_exist_and_are_not_deleted(world: World) -> None:
    admin, gone = await world.user("admin", role=Role.ADMIN), await world.user("gone")
    with pytest.raises(NotFoundError):
        await world.roles.create(Actor(admin.id), "Intake", [], [UserId(new_id())])
    await world.users.delete_user(Actor(admin.id), gone.id)
    with pytest.raises(ConflictError):
        await world.roles.create(Actor(admin.id), "Intake", [], [gone.id])


async def test_an_admin_gives_roles_at_the_user_too(world: World) -> None:
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    intake = await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])

    changed = await world.users.update(Actor(admin.id), clerk.id, roles=frozenset({intake.role.id}))
    assert changed.roles == {intake.role.id}
    assert TokenRight.MANAGE_INTAKE in await _rights(world, clerk)
    seen = await world.users.get(Actor(admin.id), clerk.id)
    assert seen.roles == frozenset({intake.role.id}) and seen.roles_from_provider is False
    assert (await world.users.get(Actor(clerk.id), clerk.id)).roles is None

    with pytest.raises(NotFoundError):
        await world.users.update(Actor(admin.id), clerk.id, roles=frozenset({RoleId(new_id())}))
    # Not through an API token, as with the role.
    with pytest.raises(PermissionDeniedError) as refused:
        await world.users.update(
            Actor(admin.id, frozenset(TokenRight)), clerk.id, roles=frozenset()
        )
    assert _code(refused) is ReasonCode.SESSION_NEEDED_ROLE
    assert (await world.users.update(Actor(admin.id), clerk.id, roles=frozenset())).roles == set()


async def test_an_admin_holds_every_right_of_a_role_without_one(world: World) -> None:
    admin = await world.user("admin", role=Role.ADMIN)
    assert {right for right in TokenRight if right.for_roles} <= await _rights(world, admin)


async def test_a_token_carries_only_role_rights_its_user_holds(world: World) -> None:
    admin, clerk = await world.account("admin", role=Role.ADMIN), await world.account("clerk")
    with pytest.raises(ValidationError) as refused:
        await world.auth.create_api_token(
            Actor(clerk.id), "script", frozenset({TokenRight.MASTER_DATA_WRITE, MAINTAIN})
        )
    assert _code(refused) is ReasonCode.TOKEN_RIGHT_NOT_HELD

    made = await world.roles.create(Actor(admin.id), "Master data", [MAINTAIN], [clerk.id])
    _, secret = await world.auth.create_api_token(
        Actor(clerk.id), "script", frozenset({TokenRight.MASTER_DATA_WRITE, MAINTAIN})
    )
    assert (await world.auth.authenticate_token(secret)).may(MAINTAIN)
    # The token keeps the right, but gives it only while the user holds it.
    await world.roles.change(Actor(admin.id), made.role.id, members=[])
    principal = await world.auth.authenticate_token(secret)
    assert not principal.may(MAINTAIN)
    with pytest.raises(PermissionDeniedError) as lacking:
        await world.master_data.create_contact(principal.actor, "ACME")
    assert _code(lacking) is ReasonCode.RIGHT_MISSING


GROUPS = ProviderGroups(claim="groups", admin_group="lekto-admins")


async def test_the_identity_provider_s_groups_give_roles_at_sign_in() -> None:
    world = World(groups=GROUPS)
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    intake = await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    system = await world.roles.create(Actor(admin.id), "System", [TokenRight.MANAGE_SYSTEM])
    await link(world, clerk, "sub-clerk")
    service = world.oidc()

    await round_trip(service, world, await service.begin(), "sub-clerk", groups=("intake", "staff"))
    async with world.uow() as uow:
        found = await uow.users.get(clerk.id)
    assert found.roles == {intake.role.id} and found.role is Role.USER

    # Groups that cannot be read (sent elsewhere, no names) leave the roles as they are.
    await round_trip(service, world, await service.begin(), "sub-clerk")
    async with world.uow() as uow:
        assert (await uow.users.get(clerk.id)).roles == {intake.role.id}

    await round_trip(
        service, world, await service.begin(), "sub-clerk", groups=("System", "lekto-admins")
    )
    async with world.uow() as uow:
        found = await uow.users.get(clerk.id)
    assert found.roles == {system.role.id} and found.role is Role.ADMIN

    # Lekto leaves them to the provider then.
    with pytest.raises(ConflictError) as refused:
        await world.users.update(Actor(admin.id), clerk.id, roles=frozenset())
    assert _code(refused) is ReasonCode.ROLES_FROM_PROVIDER
    with pytest.raises(ConflictError):
        await world.users.update(Actor(admin.id), clerk.id, role=Role.USER)
    with pytest.raises(ConflictError):
        await world.roles.change(Actor(admin.id), intake.role.id, members=[clerk.id])
    assert (await world.users.get(Actor(admin.id), clerk.id)).roles_from_provider is True
    account = await world.users.account(Actor(admin.id), clerk.id)
    assert account.roles_from_provider and account.admin_from_provider


async def test_the_last_active_admin_stays_one_whatever_the_groups() -> None:
    world = World(groups=GROUPS)
    admin = await world.user("admin", role=Role.ADMIN)
    await link(world, admin, "sub-admin")
    service = world.oidc()
    await round_trip(service, world, await service.begin(), "sub-admin", groups=())
    async with world.uow() as uow:
        assert (await uow.users.get(admin.id)).role is Role.ADMIN


async def test_an_admin_who_signs_in_without_the_admin_group_becomes_a_user() -> None:
    world = World(groups=GROUPS)
    kept, left = (
        await world.user("kept", role=Role.ADMIN),
        await world.user("left", role=Role.ADMIN),
    )
    await link(world, kept, "sub-kept")
    await link(world, left, "sub-left")
    service = world.oidc()

    await round_trip(service, world, await service.begin(), "sub-kept", groups=("lekto-admins",))
    await round_trip(service, world, await service.begin(), "sub-left", groups=("staff",))
    async with world.uow() as uow:
        assert (await uow.users.get(left.id)).role is Role.USER
        assert (await uow.users.get(kept.id)).role is Role.ADMIN


async def test_only_users_linked_to_the_provider_have_their_roles_from_it() -> None:
    world = World(groups=GROUPS)
    admin, linked = await world.user("admin", role=Role.ADMIN), await world.user("linked")
    other = await world.user("other")
    await link(world, linked, "sub-linked")
    by_name = {seen.username: seen for seen in await world.users.list_users(Actor(admin.id))}
    assert by_name["linked"].roles_from_provider is True
    assert by_name["other"].roles_from_provider is False
    assert (await world.users.get(Actor(admin.id), other.id)).roles_from_provider is False
    account = await world.users.account(Actor(admin.id), other.id)
    assert not account.roles_from_provider and not account.admin_from_provider


async def test_without_groups_no_roles_come_from_the_provider() -> None:
    world = World()
    admin, linked = await world.user("admin", role=Role.ADMIN), await world.user("linked")
    await link(world, linked, "sub-linked")
    for seen in await world.users.list_users(Actor(admin.id)):
        assert seen.roles_from_provider is False
    assert (await world.users.get(Actor(admin.id), linked.id)).roles_from_provider is False
    account = await world.users.account(Actor(admin.id), linked.id)
    assert not account.roles_from_provider and not account.admin_from_provider


async def test_a_new_or_newly_linked_account_takes_its_groups() -> None:
    world = World(groups=ProviderGroups(claim="groups"))
    admin = await world.account("admin", role=Role.ADMIN)
    intake = await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    service = world.oidc(oidc_auto_create=True)

    outcome = await round_trip(
        service, world, await service.begin(), "sub-bob", username="bob", groups=("Intake",)
    )
    assert outcome.signed_in is not None
    assert outcome.signed_in.user.roles == {intake.role.id}

    # Without an admin group, the role stays Lekto's to change.
    account = await world.users.account(Actor(admin.id), outcome.signed_in.user.id)
    assert account.roles_from_provider and not account.admin_from_provider
    await world.users.update(Actor(admin.id), outcome.signed_in.user.id, role=Role.ADMIN)

    start = await service.begin_link(Actor(admin.id), PASSWORD, "/settings")
    await round_trip(service, world, start, "sub-admin", caller=admin, groups=("Intake",))
    async with world.uow() as uow:
        assert (await uow.users.get(admin.id)).roles == {intake.role.id}


async def test_a_refused_sign_in_takes_no_groups() -> None:
    world = World(groups=GROUPS)
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    await link(world, clerk, "sub-clerk")
    await world.users.update(Actor(admin.id), clerk.id, active=False)
    service = world.oidc()
    with pytest.raises(AuthenticationError):
        await round_trip(
            service, world, await service.begin(), "sub-clerk", groups=("Intake", "lekto-admins")
        )
    async with world.uow() as uow:
        found = await uow.users.get(clerk.id)
    assert found.roles == frozenset() and found.role is Role.USER


async def test_the_groups_and_the_session_are_one_unit(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(groups=GROUPS)
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    await link(world, clerk, "sub-clerk")
    service = world.oidc()

    async def broken(*_: object) -> None:
        raise RuntimeError("the session store failed")

    monkeypatch.setattr(AuthService, "start_session", broken)
    with pytest.raises(RuntimeError):
        await round_trip(service, world, await service.begin(), "sub-clerk", groups=("Intake",))
    async with world.uow() as uow:
        assert (await uow.users.get(clerk.id)).roles == frozenset()


async def test_a_user_changed_meanwhile_signs_in_without_their_groups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(groups=GROUPS)
    admin, clerk = await world.user("admin", role=Role.ADMIN), await world.user("clerk")
    await world.roles.create(Actor(admin.id), "Intake", [TokenRight.MANAGE_INTAKE])
    await link(world, clerk, "sub-clerk")
    service = world.oidc()

    async def changed(*_: object) -> None:
        raise ConcurrencyError("the user was changed concurrently")

    monkeypatch.setattr(MemoryUserRepository, "update", changed)
    outcome = await round_trip(
        service, world, await service.begin(), "sub-clerk", groups=("Intake",)
    )
    assert outcome.signed_in is not None
    assert outcome.signed_in.user.roles == frozenset()
    await world.auth.authenticate_session(outcome.signed_in.token)
