"""Signing in (`AuthService`): sessions, throttles, known devices, TOTP and API tokens.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakePasswordHasher
from lekto.adapters.outbound.memory.crypto import FakeCipher
from lekto.core.domain.errors import (
    AuthenticationError,
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    SecondFactorRequiredError,
    TooManyAttemptsError,
    ValidationError,
)
from lekto.core.domain.identity import (
    KNOWN_DEVICE_LIFETIME,
    KNOWN_DEVICES_PER_BROWSER,
    KNOWN_DEVICES_PER_USER,
    Credential,
    TokenScope,
    ViaToken,
    csrf_token,
    hash_token,
)
from lekto.core.domain.ids import ApiTokenId, UserId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from lekto.core.ports.identity import PasswordHasher
from lekto.core.services.auth import AuthService
from tests import builders
from tests.builders import PASSWORD
from tests.contracts.push import a_device
from tests.unit.services.support import World

NEW_PASSWORD = "another long passphrase"
SOURCE = "203.0.113.1"


async def set_active(world: World, user: User, active: bool) -> None:
    async with world.uow() as uow:
        stored = await uow.users.get(user.id)
        stored.active = active
        await uow.users.update(stored)
        await uow.commit()


async def enable_totp(world: World, user: User) -> tuple[str, list[str]]:
    setup = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    codes = await world.auth.confirm_totp(
        Actor(user.id), world.totp.code(setup.secret, world.clock.now())
    )
    world.clock.advance(timedelta(seconds=30))  # the confirming code is used up
    return setup.secret, codes


# --- password sign-in ---------------------------------------------------------------------------


async def test_login_starts_a_session(world: World) -> None:
    user = await world.account("alice")
    signed_in = await world.auth.login("ALICE", PASSWORD)
    assert signed_in.user.id == user.id
    assert signed_in.session.token_hash == hash_token(signed_in.token)
    assert signed_in.csrf_token == csrf_token(signed_in.token) != signed_in.token
    principal = await world.auth.authenticate_session(signed_in.token)
    assert principal.id == user.id
    assert principal.may(TokenRight.DOCUMENTS_WRITE)
    assert principal.session is not None and principal.session.id == signed_in.session.id


async def test_every_login_starts_a_new_session(world: World) -> None:
    await world.account("alice")
    first = await world.auth.login("alice", PASSWORD)
    second = await world.auth.login("alice", PASSWORD)
    assert first.session.id != second.session.id
    assert first.token != second.token


async def test_failures_look_alike_and_take_a_hash_each(world: World) -> None:
    """Unknown user, wrong password and deactivated account: same error, same work."""
    inactive = await world.account("bob")
    await set_active(world, inactive, False)
    await world.account("alice")
    messages = []
    for username, password in [
        ("nobody", PASSWORD),
        ("alice", "wrong password!"),
        ("bob", PASSWORD),
    ]:
        before = world.hasher.verified
        with pytest.raises(AuthenticationError) as info:
            await world.auth.login(username, password)
        assert world.hasher.verified == before + 1
        messages.append(str(info.value))
    assert len(set(messages)) == 1


async def test_passwords_are_normalised(world: World) -> None:
    await world.account("alice", password="Pássword long enough")  # P, a, combining acute
    await world.auth.login("alice", "Pássword long enough")  # precomposed á


async def test_outdated_hashes_are_replaced_at_login(world: World) -> None:
    user = await world.account("alice")
    world.hasher.round = 2
    await world.auth.login("alice", PASSWORD)
    async with world.uow() as uow:
        credential = await uow.credentials.get(user.id)
    assert credential.password_hash is not None
    assert not world.hasher.needs_rehash(credential.password_hash)
    await world.auth.login("alice", PASSWORD)


async def test_an_account_without_password_cannot_log_in(world: World) -> None:
    await world.user("oidc-only")
    with pytest.raises(AuthenticationError):
        await world.auth.login("oidc-only", PASSWORD)


# --- guessing -----------------------------------------------------------------------------------


async def test_failures_per_account_back_off(world: World) -> None:
    await world.account("alice")
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", "wrong password!")
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!")  # sixth: blocks for 1 s
    with pytest.raises(TooManyAttemptsError) as info:
        await world.auth.login("alice", PASSWORD)  # refused even with the right password
    assert info.value.retry_after == timedelta(seconds=1)
    world.clock.advance(timedelta(seconds=1))
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!")  # seventh: 2 s
    with pytest.raises(TooManyAttemptsError) as info:
        await world.auth.login("alice", PASSWORD)
    assert info.value.retry_after == timedelta(seconds=2)
    world.clock.advance(timedelta(seconds=2))
    await world.auth.login("alice", PASSWORD)
    # Success clears the account's count.
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", "wrong password!")
    await world.auth.login("alice", PASSWORD)


async def test_unknown_usernames_are_throttled_like_known_ones(world: World) -> None:
    for _ in range(6):
        with pytest.raises(AuthenticationError):
            await world.auth.login("nobody", "wrong password!")
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("Nobody", "wrong password!")


async def test_the_backoff_is_capped_at_fifteen_minutes(world: World) -> None:
    await world.account("alice")
    for _ in range(20):
        with pytest.raises((AuthenticationError, TooManyAttemptsError)):
            await world.auth.login("alice", "wrong password!")
        world.clock.advance(timedelta(minutes=15))
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!")
    with pytest.raises(TooManyAttemptsError) as info:
        await world.auth.login("alice", PASSWORD)
    assert info.value.retry_after == timedelta(minutes=15)


# --- known devices ------------------------------------------------------------------------------


async def test_a_sign_in_with_the_password_makes_the_browser_a_known_device(world: World) -> None:
    user = await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    [token] = signed_in.devices
    async with world.uow() as uow:
        device = await uow.known_devices.find_by_token(hash_token(token))
    assert device is not None and device.user_id == user.id
    assert device.expires_at == world.clock.now() + KNOWN_DEVICE_LIFETIME
    world.clock.advance(timedelta(days=200))
    again = await world.auth.login("alice", PASSWORD, devices=signed_in.devices)
    assert again.devices == signed_in.devices  # the same device, known for a year again
    async with world.uow() as uow:
        renewed = await uow.known_devices.find_by_token(hash_token(token))
    assert renewed is not None and renewed.expires_at == world.clock.now() + KNOWN_DEVICE_LIFETIME


async def test_guesses_from_elsewhere_do_not_lock_out_a_known_device(world: World) -> None:
    await world.account("alice")
    known = (await world.auth.login("alice", PASSWORD)).devices
    for _ in range(20):
        with pytest.raises((AuthenticationError, TooManyAttemptsError)):
            await world.auth.login("alice", "wrong password!")
        world.clock.advance(timedelta(minutes=15))
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!")
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD)  # an unknown browser
    await world.auth.login("alice", PASSWORD, devices=known)
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD)  # the account stays blocked


async def test_a_known_device_backs_off_by_itself(world: World) -> None:
    await world.account("alice")
    known = (await world.auth.login("alice", PASSWORD)).devices
    for _ in range(6):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", "wrong password!", devices=known)
    with pytest.raises(TooManyAttemptsError) as info:
        await world.auth.login("alice", PASSWORD, devices=known)
    assert info.value.retry_after == timedelta(seconds=1)
    await world.auth.login("alice", PASSWORD)  # the account counted none of them


async def test_a_device_known_for_another_user_counts_under_the_account(world: World) -> None:
    await world.account("alice")
    await world.account("bob")
    bobs = (await world.auth.login("bob", PASSWORD)).devices
    for _ in range(6):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", "wrong password!", devices=bobs)
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD, devices=bobs)
    await world.auth.login("bob", PASSWORD, devices=bobs)  # Bob's device counted nothing


async def test_a_user_keeps_their_newest_known_devices(world: World) -> None:
    """Each known device counts its failed sign-ins by itself: a user has at most
    `KNOWN_DEVICES_PER_USER`, a new one replaces the oldest."""
    await world.account("alice")
    signed = []
    for _ in range(KNOWN_DEVICES_PER_USER + 1):
        signed.append((await world.auth.login("alice", PASSWORD)).devices[-1])
        world.clock.advance(timedelta(seconds=1))
    async with world.uow() as uow:
        found = [await uow.known_devices.find_by_token(hash_token(token)) for token in signed]
    assert found[0] is None
    assert all(device is not None for device in found[1:])


async def test_changing_the_password_forgets_the_known_devices(world: World) -> None:
    """Who knew the old password keeps no device that counts their guesses by itself; the
    browser the password is changed in is known again, by a new token."""
    user = await world.account("alice")
    here = await world.auth.login("alice", PASSWORD)
    elsewhere = (await world.auth.login("alice", PASSWORD)).devices
    changed = await world.auth.change_password(
        Actor(user.id), PASSWORD, NEW_PASSWORD, session=here.session.id, devices=here.devices
    )
    assert changed is not None
    [token] = changed.devices
    assert token not in (*here.devices, *elsewhere)
    async with world.uow() as uow:
        for gone in (*here.devices, *elsewhere):
            assert await uow.known_devices.find_by_token(hash_token(gone)) is None
        device = await uow.known_devices.find_by_token(hash_token(token))
    assert device is not None and device.user_id == user.id
    for _ in range(6):
        with pytest.raises((AuthenticationError, TooManyAttemptsError)):
            await world.auth.login("alice", "wrong password!", devices=elsewhere)
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", NEW_PASSWORD)  # their guesses counted on the account


async def test_a_known_device_still_needs_the_second_factor(world: World) -> None:
    user = await world.account("alice")
    secret, _ = await enable_totp(world, user)
    code = world.totp.code(secret, world.clock.now())
    known = (await world.auth.login("alice", PASSWORD, code=code)).devices
    world.clock.advance(timedelta(seconds=30))
    with pytest.raises(SecondFactorRequiredError):
        await world.auth.login("alice", PASSWORD, devices=known)


async def test_a_browser_keeps_the_devices_of_its_users(world: World) -> None:
    await world.account("alice")
    await world.account("bob")
    alices = (await world.auth.login("alice", PASSWORD)).devices
    both = (await world.auth.login("bob", PASSWORD, devices=alices)).devices
    assert len(both) == 2 and both[0] == alices[0]
    again = await world.auth.login("alice", PASSWORD, devices=(*both, "made-up"))
    assert again.devices == (both[1], both[0])  # unknown tokens go, the own one comes last
    held: tuple[str, ...] = ()
    for number in range(KNOWN_DEVICES_PER_BROWSER + 1):
        await world.account(f"user{number}")
        held = (await world.auth.login(f"user{number}", PASSWORD, devices=held)).devices
    assert len(held) == KNOWN_DEVICES_PER_BROWSER  # the oldest went


async def test_a_device_unused_for_its_lifetime_is_known_no_longer(world: World) -> None:
    await world.account("alice")
    known = (await world.auth.login("alice", PASSWORD)).devices
    world.clock.advance(KNOWN_DEVICE_LIFETIME)
    for _ in range(6):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", "wrong password!", devices=known)
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD)  # counted under the account


async def test_a_blocked_source_refuses_only_wrong_sign_ins(world: World) -> None:
    """Thirty failures block the address for wrong sign-ins only (429 instead of 401, not
    counted for the address again); a correct sign-in from there still works."""
    alice = await world.account("alice")
    await world.account("bob")
    for number in range(30):
        with pytest.raises(AuthenticationError):
            await world.auth.login(f"guess-{number}", "wrong password!", source="192.0.2.7")
    with pytest.raises(TooManyAttemptsError) as info:
        await world.auth.login("bob", "wrong password!", source="192.0.2.7")
    assert info.value.retry_after == timedelta(minutes=15)
    async with world.uow() as uow:
        failures = await uow.login_failures.find("source:192.0.2.7")
        assert failures is not None and failures.failures == 30  # not counted again
        bob = await uow.login_failures.find("account:bob")
        assert bob is not None and bob.failures == 1  # the account counts as before
    signed_in = await world.auth.login("alice", PASSWORD, source="192.0.2.7")
    assert signed_in.user.id == alice.id
    await world.auth.login("alice", PASSWORD, source="198.51.100.1")
    world.clock.advance(timedelta(minutes=15))
    with pytest.raises(AuthenticationError):
        await world.auth.login("bob", "wrong password!", source="192.0.2.7")


async def test_failures_from_one_address_do_not_refuse_other_accounts(world: World) -> None:
    """Thirty wrong guesses from one address refuse no correct sign-in to an account without
    failures."""
    await world.account("alice")
    for number in range(30):
        with pytest.raises(AuthenticationError):
            await world.auth.login(f"guess-{number}", "wrong password!", source="203.0.113.1")
    await world.auth.login("alice", PASSWORD, source="203.0.113.1")


async def test_a_blocked_source_refuses_wrong_codes(world: World) -> None:
    user = await world.account("alice")
    secret, _ = await enable_totp(world, user)
    for number in range(30):
        with pytest.raises(AuthenticationError):
            await world.auth.login(f"guess-{number}", "wrong password!", source="192.0.2.7")
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD, code="000000", source="192.0.2.7")
    code = world.totp.code(secret, world.clock.now())
    await world.auth.login("alice", PASSWORD, code=code, source="192.0.2.7")


class GatedHasher:
    """Verifies only once `release` is set, so that many sign-ins can be in flight at once;
    counts how many callers wait."""

    def __init__(self, inner: PasswordHasher) -> None:
        self._inner = inner
        self.release = asyncio.Event()
        self.waiting = 0

    async def hash(self, password: str) -> str:
        return await self._inner.hash(password)

    async def verify(self, hash: str, password: str) -> bool:
        self.waiting += 1
        await self.release.wait()
        return await self._inner.verify(hash, password)

    def needs_rehash(self, hash: str) -> bool:
        return self._inner.needs_rehash(hash)


async def _burst(world: World, attempts: int) -> tuple[list[object], GatedHasher]:
    gate = GatedHasher(world.hasher)
    auth = AuthService(
        world.uow,
        world.clock,
        hasher=gate,
        cipher=world.cipher,
        totp=world.totp,
        sessions=builders.SESSIONS,
    )
    tasks = [
        asyncio.create_task(auth.login("alice", "wrong password!", source=SOURCE))
        for _ in range(attempts)
    ]
    # Let every attempt either be refused or reach the (blocked) hash; one that hangs fails
    # the test instead of hanging it.
    async with asyncio.timeout(5):
        while gate.waiting + sum(task.done() for task in tasks) < attempts:
            await asyncio.sleep(0)
    gate.release.set()
    return list(await asyncio.gather(*tasks, return_exceptions=True)), gate


# --- attempts that arrive together ----------------------------------------------------------------


async def test_a_concurrent_burst_does_not_bypass_the_throttle(world: World) -> None:
    """Of 60 concurrent attempts against one account from one address, at least 60 - 30
    (source cap) are refused."""
    await world.account("alice")
    attempts = 60
    results, _ = await _burst(world, attempts)
    refused = sum(isinstance(result, TooManyAttemptsError) for result in results)
    assert refused >= attempts - 30, f"{refused} of {attempts} concurrent attempts were refused"


async def test_failed_sign_ins_do_not_log_the_typed_username(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    typed_into_the_wrong_field = "my secret passphrase 42"
    with (
        caplog.at_level(logging.INFO, logger="lekto.core.services.auth"),
        pytest.raises(AuthenticationError),
    ):
        await world.auth.login(typed_into_the_wrong_field, "x", source=SOURCE)
    [record] = [r for r in caplog.records if r.getMessage() == "sign-in failed"]
    assert record.__dict__["account_known"] is False
    # In no record, under no field.
    for record in caplog.records:
        logged = record.getMessage() + repr(record.__dict__)
        assert typed_into_the_wrong_field.casefold() not in logged.casefold(), logged


async def test_failed_sign_ins_log_the_user_id_of_known_accounts(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    user = await world.account("alice")
    with (
        caplog.at_level(logging.INFO, logger="lekto.core.services.auth"),
        pytest.raises(AuthenticationError),
    ):
        await world.auth.login("alice", "wrong password!", source=SOURCE)
    [record] = [r for r in caplog.records if r.getMessage() == "sign-in failed"]
    assert record.__dict__["user_id"] == str(user.id)
    assert record.__dict__["source"] == SOURCE
    assert "alice" not in repr(record.__dict__)


# --- sessions -----------------------------------------------------------------------------------


async def test_sessions_end_when_idle_or_too_old(world: World) -> None:
    await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    for _ in range(29):  # used daily: lasts until the maximum age
        world.clock.advance(timedelta(hours=23))
        await world.auth.authenticate_session(signed_in.token)
    world.clock.advance(timedelta(days=4))
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_session(signed_in.token)

    idle = await world.auth.login("alice", PASSWORD)
    world.clock.advance(timedelta(days=1))
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_session(idle.token)
    async with world.uow() as uow:
        assert await uow.sessions.find_by_token(hash_token(idle.token)) is None


async def test_last_use_is_written_at_most_once_a_minute(world: World) -> None:
    await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    world.clock.advance(timedelta(seconds=30))
    await world.auth.authenticate_session(signed_in.token)
    async with world.uow() as uow:
        session = await uow.sessions.find_by_token(signed_in.session.token_hash)
        assert session is not None and session.last_seen_at == signed_in.session.last_seen_at
    world.clock.advance(timedelta(seconds=30))
    await world.auth.authenticate_session(signed_in.token)
    async with world.uow() as uow:
        session = await uow.sessions.find_by_token(signed_in.session.token_hash)
        assert session is not None and session.last_seen_at == world.clock.now()


async def test_logout_and_unknown_tokens(world: World) -> None:
    await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    await world.auth.logout(signed_in.session.id)
    for token in (signed_in.token, "made-up", ""):
        with pytest.raises(AuthenticationError):
            await world.auth.authenticate_session(token)


async def test_deactivated_users_lose_their_sessions(world: World) -> None:
    user = await world.account("alice")
    signed_in = await world.auth.login("alice", PASSWORD)
    await set_active(world, user, False)
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_session(signed_in.token)


async def test_end_other_sessions(world: World) -> None:
    user = await world.account("alice")
    mine = await world.auth.login("alice", PASSWORD)
    other = await world.auth.login("alice", PASSWORD)
    assert await world.auth.end_other_sessions(Actor(user.id), keep=mine.session.id) == 1
    await world.auth.authenticate_session(mine.token)
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_session(other.token)


# --- own password -------------------------------------------------------------------------------


async def test_changing_the_password_ends_other_sessions_and_keeps_tokens(world: World) -> None:
    user = await world.account("alice")
    mine = await world.auth.login("alice", PASSWORD)
    other = await world.auth.login("alice", PASSWORD)
    _, token = await world.auth.create_api_token(Actor(user.id), "cli", TokenScope.READ)

    renewed = await world.auth.change_password(
        Actor(user.id), PASSWORD, NEW_PASSWORD, session=mine.session.id
    )

    assert renewed is not None and renewed.token != mine.token
    await world.auth.authenticate_session(renewed.token)
    for old in (mine, other):
        with pytest.raises(AuthenticationError):
            await world.auth.authenticate_session(old.token)
    await world.auth.authenticate_token(token)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD)
    await world.auth.login("alice", NEW_PASSWORD)


async def _reset_by_an_admin(world: World, user: User, *, revoke_tokens: bool) -> None:
    admin = await world.account("root", Role.ADMIN)
    await world.users.reset_password(
        Actor(admin.id), user.id, NEW_PASSWORD, revoke_tokens=revoke_tokens
    )


async def _changed_by_the_user(world: World, user: User, *, revoke_tokens: bool) -> None:
    await world.auth.change_password(
        Actor(user.id), PASSWORD, NEW_PASSWORD, revoke_tokens=revoke_tokens
    )


@pytest.mark.parametrize("revoke_tokens", [False, True])
@pytest.mark.parametrize("renew", [_reset_by_an_admin, _changed_by_the_user])
async def test_a_new_password_ends_sessions_and_known_devices_and_on_request_revokes_tokens(
    world: World,
    renew: Callable[..., Awaitable[None]],
    revoke_tokens: bool,
) -> None:
    """Resetting by an admin and changing it oneself end every session and forget every known
    device; the tokens stay, unless they are revoked, and then go with their push devices and
    webhooks."""
    user = await world.account("alice", Role.ADMIN)
    signed_in = await world.auth.login("alice", PASSWORD)
    rights = frozenset({TokenRight.WEBHOOKS_WRITE, TokenRight.MANAGE_PRIVATE_WEBHOOKS})
    token, secret = await world.auth.create_api_token(Actor(user.id), "cli", rights)
    created = await world.webhooks.create(
        Actor(user.id, rights),
        name="made",
        url="http://n8n.lan:5678/webhook/lekto",
        event_types=["*"],
        via=ViaToken.of(token),
    )
    async with world.uow() as uow:
        device = a_device(user.id, api_token_id=token.id)
        await uow.push_devices.add(device)
        await uow.commit()

    await renew(world, user, revoke_tokens=revoke_tokens)

    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_session(signed_in.token)
    async with world.uow() as uow:
        for known in signed_in.devices:
            assert await uow.known_devices.find_by_token(hash_token(known)) is None
        assert await uow.sessions.find_by_token(signed_in.session.token_hash) is None
        kept_device = await uow.push_devices.find(device.id)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD)
    if revoke_tokens:
        with pytest.raises(AuthenticationError):
            await world.auth.authenticate_token(secret)
        assert kept_device is None
        with pytest.raises(NotFoundError):
            await world.webhooks.get(Actor(user.id), created.webhook.id)
    else:
        await world.auth.authenticate_token(secret)
        assert kept_device is not None
        assert (await world.webhooks.get(Actor(user.id), created.webhook.id)).name == "made"


async def _with_the_account(world: World) -> User:
    admin = await world.account("root", Role.ADMIN)
    return await world.users.create_user(Actor(admin.id), "alice", Role.USER, NEW_PASSWORD)


async def _as_the_first_admin(world: World) -> User:
    user = await world.users.bootstrap_admin("alice", NEW_PASSWORD)
    assert user is not None
    return user


async def _by_an_admin(world: World) -> User:
    user = await world.account("alice")
    await _reset_by_an_admin(world, user, revoke_tokens=False)
    return user


async def _for_the_first_time_by_an_admin(world: World) -> User:
    user = await world.user("alice")
    await _reset_by_an_admin(world, user, revoke_tokens=False)
    return user


async def _by_the_user(world: World) -> User:
    user = await world.account("alice")
    await _changed_by_the_user(world, user, revoke_tokens=False)
    return user


@pytest.mark.parametrize(
    "set_it",
    [
        _with_the_account,
        _as_the_first_admin,
        _by_an_admin,
        _for_the_first_time_by_an_admin,
        _by_the_user,
    ],
)
async def test_every_way_to_set_a_password_stores_it_with_its_time(
    world: World, set_it: Callable[[World], Awaitable[User]]
) -> None:
    world.clock.advance(timedelta(hours=1))
    user = await set_it(world)
    async with world.uow() as uow:
        credential = await uow.credentials.get(user.id)
    assert credential.password_changed_at == world.clock.now()
    await world.auth.login("alice", NEW_PASSWORD)


async def test_without_a_password_changing_it_fails_and_counts_confirming_it_does_neither(
    world: World,
) -> None:
    user = await world.user("alice")
    with pytest.raises(ConflictError):
        await world.auth.begin_totp(Actor(user.id), PASSWORD)
    async with world.uow() as uow:
        assert await uow.login_failures.find("account:alice") is None
    with pytest.raises(PermissionDeniedError) as refused:
        await world.auth.change_password(Actor(user.id), PASSWORD, NEW_PASSWORD)
    assert refused.value.reason.code is ReasonCode.WRONG_PASSWORD
    async with world.uow() as uow:
        assert await uow.login_failures.find("account:alice") is not None


async def test_changing_the_password_needs_the_current_one_and_the_policy(world: World) -> None:
    user = await world.account("alice")
    with pytest.raises(PermissionDeniedError):
        await world.auth.change_password(Actor(user.id), "wrong password!", NEW_PASSWORD)
    for weak in ("short", "alice", "ALICE"):
        with pytest.raises(ValidationError):
            await world.auth.change_password(Actor(user.id), PASSWORD, weak)
    with pytest.raises(ValidationError):
        await world.auth.change_password(Actor(user.id), PASSWORD, "x" * 257)
    await world.auth.login("alice", PASSWORD)


async def test_rejected_new_passwords_do_not_count_as_failures(world: World) -> None:
    user = await world.account("alice")
    for _ in range(10):
        with pytest.raises(ValidationError):
            await world.auth.change_password(Actor(user.id), PASSWORD, "short")
    async with world.uow() as uow:
        assert await uow.login_failures.find("account:alice") is None
    await world.auth.login("alice", PASSWORD)


class ChangingHasher:
    """Runs `meanwhile` while a password is being verified."""

    def __init__(self, inner: FakePasswordHasher) -> None:
        self.inner = inner
        self.meanwhile: Callable[[], Awaitable[None]] | None = None

    async def hash(self, password: str) -> str:
        return await self.inner.hash(password)

    async def verify(self, hash: str, password: str) -> bool:
        result = await self.inner.verify(hash, password)
        if self.meanwhile is not None:
            action, self.meanwhile = self.meanwhile, None
            await action()
        return result

    def needs_rehash(self, hash: str) -> bool:
        return self.inner.needs_rehash(hash)


@pytest.mark.parametrize("change", ["reset", "deactivate"])
async def test_a_sign_in_does_not_outlive_a_reset_or_deactivation(
    world: World, change: str
) -> None:
    """A sign-in whose password check overlaps a reset or deactivation starts no session."""
    admin, user = await world.account("root", Role.ADMIN), await world.account("alice")
    world.hasher.round = 2  # the sign-in would also rehash the old password
    hasher = ChangingHasher(world.hasher)
    auth = AuthService(
        world.uow,
        world.clock,
        hasher=hasher,
        cipher=world.cipher,
        totp=world.totp,
        sessions=builders.SESSIONS,
    )

    async def meanwhile() -> None:
        if change == "reset":
            await world.users.reset_password(Actor(admin.id), user.id, NEW_PASSWORD)
        else:
            await world.users.update(Actor(admin.id), user.id, active=False)

    hasher.meanwhile = meanwhile
    with pytest.raises(AuthenticationError):
        await auth.login("alice", PASSWORD)
    async with world.uow() as uow:
        assert await uow.sessions.remove_for_user(user.id) == 0
    if change == "reset":
        await world.auth.login("alice", NEW_PASSWORD)  # the reset was not undone


BY_ADMIN = "set by the admin meanwhile"


async def test_a_change_of_the_password_does_not_undo_a_reset_during_its_check(
    world: World,
) -> None:
    admin, user = await world.account("root", Role.ADMIN), await world.account("alice")
    hasher = ChangingHasher(world.hasher)
    hasher.meanwhile = lambda: world.users.reset_password(Actor(admin.id), user.id, BY_ADMIN)
    auth = world.wired(password_hasher=hasher).auth
    with pytest.raises(ConcurrencyError):
        await auth.change_password(Actor(user.id), PASSWORD, NEW_PASSWORD)
    await world.auth.login("alice", BY_ADMIN)


async def test_a_change_of_the_password_does_not_undo_a_reset_before_it_is_stored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reset commits once the change has seen that the password is still the one checked."""
    admin, user = await world.account("root", Role.ADMIN), await world.account("alice")
    async with world.uow() as uow:
        credentials: Any = type(uow.credentials)
    get = credentials.get
    seen: list[UserId] = []

    async def then_reset(repository: Any, id: UserId) -> Credential:
        found: Credential = await get(repository, id)
        if not seen:
            seen.append(id)
            await world.users.reset_password(Actor(admin.id), user.id, BY_ADMIN)
        return found

    monkeypatch.setattr(credentials, "get", then_reset)
    with pytest.raises(ConcurrencyError):
        await world.auth.change_password(Actor(user.id), PASSWORD, NEW_PASSWORD)
    assert seen == [user.id]
    await world.auth.login("alice", BY_ADMIN)


# --- TOTP ---------------------------------------------------------------------------------------


async def test_totp_setup_is_confirmed_by_a_code(world: World) -> None:
    user = await world.account("alice")
    setup = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    assert setup.secret in setup.uri and "alice" in setup.uri
    async with world.uow() as uow:
        credential = await uow.credentials.get(user.id)
    assert credential.totp is not None and not credential.totp.confirmed
    assert setup.secret.encode() not in credential.totp.secret  # stored encrypted
    await world.auth.login("alice", PASSWORD)  # not required before confirmation

    with pytest.raises(ValidationError):
        await world.auth.confirm_totp(Actor(user.id), "000000")
    codes = await world.auth.confirm_totp(
        Actor(user.id), world.totp.code(setup.secret, world.clock.now())
    )

    assert len(codes) == 10 and len(set(codes)) == 10
    async with world.uow() as uow:
        credential = await uow.credentials.get(user.id)
    assert credential.totp_enabled
    assert all(code not in str(credential.recovery_codes) for code in codes)  # only hashes
    with pytest.raises(ConflictError):
        await world.auth.begin_totp(Actor(user.id), PASSWORD)


async def test_login_with_totp(world: World) -> None:
    user = await world.account("alice")
    secret, _ = await enable_totp(world, user)
    with pytest.raises(SecondFactorRequiredError):
        await world.auth.login("alice", PASSWORD)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", "wrong password!", code="123456")  # password first
    code = world.totp.code(secret, world.clock.now())
    await world.auth.login("alice", PASSWORD, code=code)
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD, code=code)  # used already
    world.clock.advance(timedelta(seconds=30))
    await world.auth.login("alice", PASSWORD, code=world.totp.code(secret, world.clock.now()))


async def test_codes_of_neighbouring_steps_and_not_older(world: World) -> None:
    user = await world.account("alice")
    secret, _ = await enable_totp(world, user)
    world.clock.advance(timedelta(minutes=1))
    now = world.clock.now()
    late = world.totp.code(secret, now - timedelta(seconds=30))
    await world.auth.login("alice", PASSWORD, code=late)  # clock drift: one step back
    await world.auth.login("alice", PASSWORD, code=world.totp.code(secret, now))
    with pytest.raises(AuthenticationError):  # not later than the last step used
        await world.auth.login("alice", PASSWORD, code=late)
    with pytest.raises(AuthenticationError):  # two steps back
        await world.auth.login(
            "alice", PASSWORD, code=world.totp.code(secret, now - timedelta(seconds=60))
        )


async def test_recovery_codes_work_once(world: World) -> None:
    user = await world.account("alice")
    _, codes = await enable_totp(world, user)
    await world.auth.login("alice", PASSWORD, recovery_code=codes[0].lower().replace("-", " "))
    with pytest.raises(AuthenticationError):
        await world.auth.login("alice", PASSWORD, recovery_code=codes[0])
    await world.auth.login("alice", PASSWORD, recovery_code=codes[1])


async def test_wrong_codes_count_as_failures(world: World) -> None:
    user = await world.account("alice")
    await enable_totp(world, user)
    for _ in range(6):
        with pytest.raises(AuthenticationError):
            await world.auth.login("alice", PASSWORD, code="000000")
    with pytest.raises(TooManyAttemptsError):
        await world.auth.login("alice", PASSWORD, code="000000")


async def test_turning_totp_off_needs_a_code(world: World) -> None:
    user = await world.account("alice")
    secret, codes = await enable_totp(world, user)
    with pytest.raises(PermissionDeniedError):
        await world.auth.disable_totp(Actor(user.id), "000000")
    renewed = await world.auth.renew_recovery_codes(Actor(user.id), codes[0])
    with pytest.raises(PermissionDeniedError):
        await world.auth.disable_totp(Actor(user.id), codes[1])  # replaced by the renewed ones
    await world.auth.disable_totp(Actor(user.id), renewed[0])
    await world.auth.login("alice", PASSWORD)
    with pytest.raises(ConflictError):
        await world.auth.disable_totp(Actor(user.id), world.totp.code(secret, world.clock.now()))


def with_another_key(world: World) -> AuthService:
    """The sign-in as after a change of `LEKTO_SECRET_KEY`."""
    return AuthService(
        world.uow,
        world.clock,
        hasher=world.hasher,
        cipher=FakeCipher(b"another key"),
        totp=world.totp,
        sessions=builders.SESSIONS,
    )


async def test_a_code_cannot_be_checked_once_the_secret_key_changed(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    user = await world.account("alice")
    secret, codes = await enable_totp(world, user)
    auth = with_another_key(world)
    actor, code = Actor(user.id), world.totp.code(secret, world.clock.now())

    for attempt in (
        auth.login("alice", PASSWORD, code=code),
        auth.login("alice", PASSWORD, code=code, recovery_code="0000-0000"),
        auth.disable_totp(actor, code),
        auth.renew_recovery_codes(actor, code),
    ):
        caplog.clear()
        with pytest.raises(ConflictError) as refused:
            await attempt
        assert refused.value.reason is not None
        assert refused.value.reason.code is ReasonCode.TOTP_SECRET_UNREADABLE
        [record] = [each for each in caplog.records if each.levelno == logging.WARNING]
        assert record.__dict__["user_id"] == str(user.id) and code not in record.getMessage()

    # A recovery code still counts, also beside a code; with it the factor is turned off.
    await auth.login("alice", PASSWORD, code=code, recovery_code=codes[0])
    renewed = await auth.renew_recovery_codes(actor, codes[1])
    await auth.disable_totp(actor, renewed[0])
    await auth.login("alice", PASSWORD)


async def test_codes_that_cannot_be_checked_count_as_failures(world: World) -> None:
    user = await world.account("alice")
    await enable_totp(world, user)
    auth = with_another_key(world)
    for _ in range(6):
        with pytest.raises(ConflictError):
            await auth.login("alice", PASSWORD, code="000000")
    with pytest.raises(TooManyAttemptsError):
        await auth.login("alice", PASSWORD, code="000000")


async def test_a_setup_begun_with_another_key_is_set_up_again(world: World) -> None:
    user = await world.account("alice")
    setup = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    auth, actor = with_another_key(world), Actor(user.id)
    with pytest.raises(ConflictError) as refused:
        await auth.confirm_totp(actor, world.totp.code(setup.secret, world.clock.now()))
    assert refused.value.reason is not None
    assert refused.value.reason.code is ReasonCode.TOTP_SECRET_UNREADABLE
    again = await auth.begin_totp(actor, PASSWORD)
    await auth.confirm_totp(actor, world.totp.code(again.secret, world.clock.now()))


async def test_another_setup_replaces_an_unconfirmed_one(world: World) -> None:
    user = await world.account("alice")
    first = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    second = await world.auth.begin_totp(Actor(user.id), PASSWORD)
    with pytest.raises(ValidationError):
        await world.auth.confirm_totp(
            Actor(user.id), world.totp.code(first.secret, world.clock.now())
        )
    await world.auth.confirm_totp(Actor(user.id), world.totp.code(second.secret, world.clock.now()))


async def test_totp_is_set_up_with_the_password_alone(world: World) -> None:
    """Who only holds the session (a browser left open) sets up no factor of their own; a
    wrong password counts as a failed sign-in."""
    user = await world.account("alice")
    with pytest.raises(PermissionDeniedError) as wrong:
        await world.auth.begin_totp(Actor(user.id), "not the password")
    assert wrong.value.reason == because(ReasonCode.WRONG_PASSWORD)
    async with world.uow() as uow:
        stored = await uow.credentials.get(user.id)
        assert stored.totp is None
    # An account without a password signs in through its provider: it sets up no TOTP.
    linked = await world.user()
    with pytest.raises(ConflictError) as none:
        await world.auth.begin_totp(Actor(linked.id), PASSWORD)
    assert none.value.reason == because(ReasonCode.TOTP_NEEDS_PASSWORD)


# --- API tokens ---------------------------------------------------------------------------------


async def test_api_tokens(world: World) -> None:
    user = await world.account("alice")
    read, read_token = await world.auth.create_api_token(Actor(user.id), "cli", TokenScope.READ)
    world.clock.advance(timedelta(seconds=1))  # listed oldest first
    write, write_token = await world.auth.create_api_token(
        Actor(user.id),
        "mcp",
        TokenScope.READ_WRITE,
        expires_at=world.clock.now() + timedelta(days=1),
    )
    assert read_token.startswith("lekto_") and read.token_hash == hash_token(read_token)
    assert [t.id for t in await world.auth.list_api_tokens(Actor(user.id))] == [read.id, write.id]

    principal = await world.auth.authenticate_token(read_token)
    assert principal.id == user.id and not principal.may(TokenRight.DOCUMENTS_WRITE)
    assert (await world.auth.authenticate_token(write_token)).may(TokenRight.DOCUMENTS_WRITE)
    [stored, _] = await world.auth.list_api_tokens(Actor(user.id))
    assert stored.last_used_at == world.clock.now()

    world.clock.advance(timedelta(days=1))
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_token(write_token)  # expired
    await world.auth.revoke_api_token(Actor(user.id), read.id)
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_token(read_token)
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_token("lekto_made-up")


async def test_tokens_of_others_cannot_be_revoked(world: World) -> None:
    alice, bob = await world.account("alice"), await world.account("bob")
    token, _ = await world.auth.create_api_token(Actor(alice.id), "cli", TokenScope.READ)
    for id in (token.id, ApiTokenId(new_id())):
        with pytest.raises(NotFoundError):
            await world.auth.revoke_api_token(Actor(bob.id), id)


async def test_tokens_of_deactivated_users_are_refused(world: World) -> None:
    user = await world.account("alice")
    _, token = await world.auth.create_api_token(Actor(user.id), "cli", TokenScope.READ)
    await set_active(world, user, False)
    with pytest.raises(AuthenticationError):
        await world.auth.authenticate_token(token)
    await set_active(world, user, True)
    await world.auth.authenticate_token(token)


async def test_token_names_and_expiry_are_checked(world: World) -> None:
    user = await world.account("alice")
    with pytest.raises(ValidationError):
        await world.auth.create_api_token(Actor(user.id), " ", TokenScope.READ)
    with pytest.raises(ValidationError):
        await world.auth.create_api_token(
            Actor(user.id), "old", TokenScope.READ, expires_at=world.clock.now()
        )
