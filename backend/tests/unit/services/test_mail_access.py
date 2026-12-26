"""Signing in to a mailbox with what is stored for it: the access a provider gave is renewed in
time, stored for the next fetch, and says why when it ended.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`."""

import logging
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.core.domain.encoding import query_parameters
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.intake import Fallback
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.mail import Mailbox, MailboxChanges, MailSecurity
from lekto.core.domain.mail_oauth import RENEW_BEFORE, OAuthGrant, OAuthPart, oauth_context
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.services._mail_access import MailAccess
from lekto.core.services.mail_intake import FETCH_JOB
from lekto.core.services.mailboxes import ConnectionTest, OAuthSetting
from tests import mails
from tests.builders import drain
from tests.mails import LOGIN, OAUTH_CLIENT
from tests.unit.services.support import World

PROVIDER = "login.example.test"
LIFETIME = timedelta(hours=1)


async def _signed_in(world: World) -> tuple[User, Mailbox]:
    """A mailbox someone signed in for, at an account that takes `access-1` and holds a mail."""
    admin = await world.user("admin", role=Role.ADMIN)
    account = world.mail_server.add_account(LOGIN)
    account.tokens = {"access-1"}
    actor = Actor(admin.id)
    mailbox = await world.mailboxes.create(
        actor,
        name="Household",
        host=LOGIN.host,
        port=LOGIN.port,
        security=LOGIN.security,
        username=LOGIN.username,
        oauth=OAuthSetting(OAUTH_CLIENT, secret="client-secret"),
        changes=MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=admin.id),
    )
    start = await world.mail_sign_in.begin(actor, mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    done = await world.mail_sign_in.complete(actor, start.flow, state=state, code=code)
    account.deliver(
        "INBOX", mails.plain_mail(), arrived_at=world.clock.now() + timedelta(minutes=1)
    )
    return admin, done


def _tokens(world: World, *tokens: str) -> None:
    """What the account takes from now on."""
    world.mail_server.servers[(LOGIN.host, LOGIN.port)][LOGIN.username].tokens = set(tokens)


async def _test(world: World, admin: User, mailbox: Mailbox, **target: Any) -> ConnectionTest:
    where: dict[str, Any] = {
        "host": LOGIN.host,
        "port": LOGIN.port,
        "security": LOGIN.security,
        "username": LOGIN.username,
        **target,
    }
    return await world.mailboxes.test_connection(Actor(admin.id), **where, mailbox_id=mailbox.id)


async def _stored(world: World, mailbox: Mailbox) -> Mailbox:
    async with world.uow() as uow:
        return await uow.mailboxes.get(mailbox.id)


async def _grant(world: World, mailbox: Mailbox) -> OAuthGrant:
    oauth = (await _stored(world, mailbox)).oauth
    assert oauth is not None and oauth.grant is not None
    return oauth.grant


def _refresh_token(world: World, mailbox: Mailbox, grant: OAuthGrant) -> bytes:
    context = oauth_context(mailbox.id, OAuthPart.REFRESH_TOKEN)
    return world.cipher.decrypt(grant.encrypted_refresh_token, context=context)


async def _fetch(world: World, after: timedelta = timedelta(minutes=2)) -> None:
    world.clock.advance(after)
    await drain(world.mail_intake())


async def test_a_mailbox_is_fetched_with_the_access(world: World) -> None:
    _, mailbox = await _signed_in(world)
    await _fetch(world)
    status = (await _stored(world, mailbox)).status
    assert (status.error, status.mails) == (None, 1)
    assert world.mail_provider.given == 1  # the token of the sign-in was good for it


async def test_a_mailbox_nobody_signed_in_for_is_not_fetched(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    actor = Actor(admin.id)
    await drain(world.mail_intake())
    client = replace(OAUTH_CLIENT, client_id="another")
    await world.mailboxes.change(
        actor, mailbox.id, MailboxChanges(), oauth=OAuthSetting(client, secret="client-secret")
    )
    before = (await _stored(world, mailbox)).status
    await _fetch(world, timedelta(hours=1))
    assert (await _stored(world, mailbox)).status == before
    assert world.jobs_of(FETCH_JOB, status=JobStatus.QUEUED) == []
    refused = await _refusal(world, admin, mailbox)
    assert refused.code is ReasonCode.MAIL_SIGN_IN_FIRST
    assert (await _test(world, admin, mailbox)).error == refused


async def _refusal(world: World, admin: User, mailbox: Mailbox) -> Reason:
    """Why reading now is refused."""
    with pytest.raises(ValidationError) as refused:
        await world.mail_intake().fetch_now(Actor(admin.id), mailbox.id)
    return refused.value.reason


async def test_the_access_is_renewed_shortly_before_its_end(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    signed_in = await _grant(world, mailbox)
    world.clock.advance(LIFETIME - RENEW_BEFORE - timedelta(seconds=1))
    assert (await _test(world, admin, mailbox)).error is None
    assert await _grant(world, mailbox) == signed_in
    world.clock.advance(timedelta(seconds=1))
    _tokens(world, "access-2")
    assert (await _test(world, admin, mailbox)).error is None
    renewed = await _grant(world, mailbox)
    assert renewed.expires_at == world.clock.now() + LIFETIME
    assert renewed.granted_at == signed_in.granted_at  # nobody signed in anew
    assert _refresh_token(world, mailbox, renewed) == b"refresh-1"
    assert (await _test(world, admin, mailbox)).error is None
    assert world.mail_provider.given == 2


async def test_a_new_refresh_token_takes_the_old_ones_place(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    world.mail_provider.rotating = True
    for given in (2, 3):
        world.clock.advance(LIFETIME)
        _tokens(world, f"access-{given}")
        assert (await _test(world, admin, mailbox)).error is None
        grant = await _grant(world, mailbox)
        assert _refresh_token(world, mailbox, grant) == f"refresh-{given}".encode()


async def test_a_token_the_server_refuses_early_is_renewed_once(world: World) -> None:
    """A provider may end a token before its time."""
    admin, mailbox = await _signed_in(world)
    _tokens(world, "access-2")
    assert (await _test(world, admin, mailbox)).error is None
    _tokens(world)  # none counts: a new one does not help either
    await _fetch(world)
    status = (await _stored(world, mailbox)).status
    assert status.error == because(ReasonCode.MAIL_OAUTH_LOGIN_FAILED)
    assert world.mail_provider.given == 3


async def test_an_ended_access_says_so_until_someone_signs_in_anew(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    world.mail_provider.refresh_tokens.clear()
    await _fetch(world, LIFETIME)
    ended = because(ReasonCode.MAIL_OAUTH_ENDED, provider=PROVIDER)
    assert (await _stored(world, mailbox)).status.error == ended
    start = await world.mail_sign_in.begin(Actor(admin.id), mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    await world.mail_sign_in.complete(Actor(admin.id), start.flow, state=state, code=code)
    assert (await _stored(world, mailbox)).status.error is None
    _tokens(world, "access-2")
    await _fetch(world)
    status = (await _stored(world, mailbox)).status
    assert (status.error, status.mails) == (None, 1)


@pytest.mark.parametrize(
    "code", [ReasonCode.MAIL_OAUTH_UNREACHABLE, ReasonCode.MAIL_OAUTH_CLIENT_REFUSED]
)
async def test_a_provider_that_fails_shows_at_the_mailbox_and_is_asked_again(
    world: World, code: ReasonCode
) -> None:
    _, mailbox = await _signed_in(world)
    before = await _grant(world, mailbox)
    world.mail_provider.failing = because(code, provider=PROVIDER)
    await _fetch(world, LIFETIME)
    assert (await _stored(world, mailbox)).status.error == because(code, provider=PROVIDER)
    assert await _grant(world, mailbox) == before
    world.mail_provider.failing = None
    _tokens(world, "access-2")
    await _fetch(world, timedelta(minutes=10))
    assert (await _stored(world, mailbox)).status.error is None


def _access(world: World) -> MailAccess:
    container = world.container
    return MailAccess(
        world.uow, world.clock, container.cipher, container.mail_server, container.mail_oauth
    )


async def test_of_two_processes_that_renew_the_later_takes_the_access_of_the_first(
    world: World,
) -> None:
    """The provider ends the refresh token once it was used: the mailbox still works."""
    _, mailbox = await _signed_in(world)
    world.mail_provider.rotating = True
    world.clock.advance(LIFETIME)
    _tokens(world, "access-2")
    stale = await _stored(world, mailbox)
    await _access(world).account(stale)
    renewed = await _grant(world, mailbox)
    await _access(world).account(stale)
    assert await _grant(world, mailbox) == renewed
    assert world.mail_provider.given == 2


async def test_a_renewal_does_not_bring_back_what_changed_meanwhile(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    world.clock.advance(LIFETIME)
    _tokens(world, "access-2")
    stale = await _stored(world, mailbox)
    await world.mailboxes.change(
        Actor(admin.id), mailbox.id, MailboxChanges(username="other@example.test")
    )
    await _access(world).account(stale)
    assert not (await _stored(world, mailbox)).signed_in


async def test_an_access_goes_only_where_it_was_given_for(world: World) -> None:
    admin, mailbox = await _signed_in(world)
    others: list[dict[str, Any]] = [
        {"host": "imap.example.net"},
        {"port": 143},
        {"security": MailSecurity.STARTTLS},
        {"username": "other@example.test"},
    ]
    for other in others:
        with pytest.raises(ValidationError) as refused:
            await _test(world, admin, mailbox, **other)
        assert refused.value.reason.code is ReasonCode.MAIL_SIGN_IN_FIRST


async def test_what_cannot_be_decrypted_says_so(world: World) -> None:
    """After another `LEKTO_SECRET_KEY`."""
    admin, mailbox = await _signed_in(world)
    async with world.uow() as uow:
        stored = await uow.mailboxes.get(mailbox.id)
        assert stored.oauth is not None and stored.oauth.grant is not None
        stored.oauth = replace(
            stored.oauth, grant=replace(stored.oauth.grant, encrypted_access_token=b"garbage")
        )
        await uow.mailboxes.update(stored)
        await uow.commit()
    assert (await _test(world, admin, mailbox)).error == because(ReasonCode.MAIL_OAUTH_UNREADABLE)


async def test_no_secret_and_no_token_reaches_the_log(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    admin, mailbox = await _signed_in(world)
    world.mail_provider.rotating = True
    world.clock.advance(LIFETIME)
    _tokens(world, "access-2")
    assert (await _test(world, admin, mailbox)).error is None
    world.mail_provider.refresh_tokens.clear()
    await _fetch(world, LIFETIME)
    assert any("renewed" in record.getMessage() for record in caplog.records)
    logged = [str(record.__dict__) for record in caplog.records]
    for secret in ("client-secret", "access-1", "access-2", "refresh-1", "refresh-2"):
        assert not any(secret in line for line in logged)
