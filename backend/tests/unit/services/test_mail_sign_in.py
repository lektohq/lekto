"""Signing in for a mailbox at its OAuth provider: who may, what the callback takes, and that the
mailbox is fetched with the access from then on.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`."""

from dataclasses import replace
from datetime import timedelta

import pytest

from lekto.core.domain.encoding import query_parameters
from lekto.core.domain.errors import (
    AuthenticationError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.mail import Mailbox, MailboxChanges
from lekto.core.domain.mail_oauth import OAuthPart, oauth_context
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.users import Role, User
from lekto.core.ports.mail_oauth import MailOAuthError
from lekto.core.services.mail_intake import FETCH_JOB
from lekto.core.services.mail_sign_in import SIGN_IN_LIFETIME
from lekto.core.services.mailboxes import OAuthSetting
from tests.mails import LOGIN, OAUTH_CLIENT
from tests.unit.services.support import World

SETTING = OAuthSetting(OAUTH_CLIENT, secret="client-secret")


async def _mailbox(world: World, *, enabled: bool = True) -> tuple[User, Mailbox]:
    """A mailbox with OAuth nobody signed in for yet."""
    admin = await world.user("admin", role=Role.ADMIN)
    mailbox = await world.mailboxes.create(
        Actor(admin.id),
        name="Household",
        host=LOGIN.host,
        port=LOGIN.port,
        security=LOGIN.security,
        username=LOGIN.username,
        oauth=SETTING,
        changes=MailboxChanges(enabled=enabled),
    )
    return admin, mailbox


async def _sign_in(world: World, user: User, mailbox: Mailbox) -> Mailbox:
    start = await world.mail_sign_in.begin(Actor(user.id), mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    return await world.mail_sign_in.complete(Actor(user.id), start.flow, state=state, code=code)


def _fetches(world: World) -> int:
    return len(world.jobs_of(FETCH_JOB, status=JobStatus.QUEUED))


async def test_the_access_is_kept_encrypted_and_the_mailbox_fetched_at_once(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    assert _fetches(world) == 0
    signed_in = await _sign_in(world, admin, mailbox)
    assert _fetches(world) == 1
    assert signed_in.oauth is not None and signed_in.oauth.grant is not None
    grant = signed_in.oauth.grant
    assert grant.granted_at == world.clock.now()
    assert grant.expires_at == world.clock.now() + timedelta(hours=1)
    stored = {
        OAuthPart.SECRET: (signed_in.oauth.encrypted_secret, b"client-secret"),
        OAuthPart.REFRESH_TOKEN: (grant.encrypted_refresh_token, b"refresh-1"),
        OAuthPart.ACCESS_TOKEN: (grant.encrypted_access_token, b"access-1"),
    }
    for part, (sealed, plain) in stored.items():
        assert plain not in sealed
        assert world.cipher.decrypt(sealed, context=oauth_context(mailbox.id, part)) == plain


async def test_a_paused_mailbox_stays_paused(world: World) -> None:
    admin, mailbox = await _mailbox(world, enabled=False)
    signed_in = await _sign_in(world, admin, mailbox)
    assert signed_in.signed_in and not signed_in.enabled
    assert _fetches(world) == 0


async def test_the_browser_goes_to_the_provider_with_pkce_and_lektos_address(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    start = await world.mail_sign_in.begin(Actor(admin.id), mailbox.id)
    assert start.url.startswith("https://login.example.test/authorize?")
    query = query_parameters(start.url)
    redirect_uri = await world.mail_sign_in.redirect_uri(Actor(admin.id))
    assert query["redirect_uri"] == redirect_uri
    assert redirect_uri is not None and redirect_uri.endswith("/api/v1/mailboxes/oauth/callback")
    assert (query["client_id"], query["code_challenge_method"]) == ("lekto-mail", "S256")
    assert query["state"] not in start.flow
    assert "client-secret" not in start.url


async def test_only_who_manages_the_intake_signs_in_and_finishes_what_they_began(
    world: World,
) -> None:
    admin, mailbox = await _mailbox(world)
    clerk, jane = await world.user("clerk"), await world.user("jane")
    await world.give(admin, clerk, TokenRight.MANAGE_INTAKE)
    with pytest.raises(PermissionDeniedError):
        await world.mail_sign_in.begin(Actor(jane.id), mailbox.id)
    with pytest.raises(PermissionDeniedError):
        await world.mail_sign_in.redirect_uri(Actor(jane.id))

    start = await world.mail_sign_in.begin(Actor(clerk.id), mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    for other in (admin, jane):
        with pytest.raises(AuthenticationError):
            await world.mail_sign_in.complete(Actor(other.id), start.flow, state=state, code=code)
    done = await world.mail_sign_in.complete(Actor(clerk.id), start.flow, state=state, code=code)
    assert done.signed_in


async def test_a_sign_in_that_does_not_match_is_refused(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    actor = Actor(admin.id)
    start = await world.mail_sign_in.begin(actor, mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    for flow, given in ((None, state), ("nonsense", state), (start.flow, "other")):
        with pytest.raises(AuthenticationError) as refused:
            await world.mail_sign_in.complete(actor, flow, state=given, code=code)
        assert refused.value.reason.code is ReasonCode.OIDC_MISMATCH
    world.clock.advance(SIGN_IN_LIFETIME)
    with pytest.raises(AuthenticationError):
        await world.mail_sign_in.complete(actor, start.flow, state=state, code=code)
    assert world.mail_provider.given == 0


async def test_an_access_for_a_mailbox_that_changed_is_not_kept(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    actor = Actor(admin.id)
    start = await world.mail_sign_in.begin(actor, mailbox.id)
    code = world.mail_provider.consent(start.url)
    state = query_parameters(start.url)["state"]
    await world.mailboxes.change(actor, mailbox.id, MailboxChanges(username="other@example.test"))
    with pytest.raises(AuthenticationError):
        await world.mail_sign_in.complete(actor, start.flow, state=state, code=code)
    assert not (await world.mailboxes.get(actor, mailbox.id)).signed_in
    await world.mailboxes.delete(actor, mailbox.id)
    with pytest.raises(NotFoundError):
        await world.mail_sign_in.complete(actor, start.flow, state=state, code=code)


async def test_an_access_that_does_not_last_is_not_kept(world: World) -> None:
    """Without a refresh token the mailbox would be fetched for an hour and never again."""
    admin, mailbox = await _mailbox(world)
    actor = Actor(admin.id)
    start = await world.mail_sign_in.begin(actor, mailbox.id)
    code = world.mail_provider.consent(start.url, lasting=False)
    with pytest.raises(MailOAuthError) as refused:
        await world.mail_sign_in.complete(
            actor, start.flow, state=query_parameters(start.url)["state"], code=code
        )
    assert refused.value.reason == because(
        ReasonCode.MAIL_OAUTH_NOT_LASTING, provider="login.example.test"
    )
    assert not (await world.mailboxes.get(actor, mailbox.id)).signed_in


async def test_a_mailbox_with_a_password_has_no_sign_in(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    actor = Actor(admin.id)
    await world.mailboxes.change(actor, mailbox.id, MailboxChanges(), password="right")
    with pytest.raises(ValidationError):
        await world.mail_sign_in.begin(actor, mailbox.id)


async def test_without_a_public_url_nobody_signs_in(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    service = world.wired(settings={"public_url": None}).mail_sign_in
    assert await service.redirect_uri(Actor(admin.id)) is None
    with pytest.raises(ValidationError) as refused:
        await service.begin(Actor(admin.id), mailbox.id)
    assert refused.value.reason.code is ReasonCode.MAIL_OAUTH_NO_PUBLIC_URL


async def test_signing_in_anew_takes_the_place_of_the_old_access(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    first = await _sign_in(world, admin, mailbox)
    world.clock.advance(timedelta(days=1))
    second = await _sign_in(world, admin, mailbox)
    assert first.oauth is not None and second.oauth is not None
    assert second.oauth.client == first.oauth.client
    assert second.oauth.grant != first.oauth.grant
    assert second.oauth.grant is not None
    assert second.oauth.grant.granted_at == world.clock.now()


async def test_another_client_ends_the_access_a_new_secret_does_not(world: World) -> None:
    admin, mailbox = await _mailbox(world)
    actor = Actor(admin.id)
    await _sign_in(world, admin, mailbox)
    rotated = await world.mailboxes.change(
        actor, mailbox.id, MailboxChanges(), oauth=OAuthSetting(OAUTH_CLIENT, secret="new-secret")
    )
    assert rotated.signed_in
    kept = await world.mailboxes.change(
        actor, mailbox.id, MailboxChanges(), oauth=OAuthSetting(OAUTH_CLIENT)
    )
    assert kept.signed_in and rotated.oauth is not None and kept.oauth is not None
    assert kept.oauth.encrypted_secret == rotated.oauth.encrypted_secret
    another = replace(OAUTH_CLIENT, client_id="another")
    with pytest.raises(ValidationError) as refused:
        await world.mailboxes.change(
            actor, mailbox.id, MailboxChanges(), oauth=OAuthSetting(another)
        )
    assert refused.value.reason.code is ReasonCode.MAIL_OAUTH_SECRET_AGAIN
    changed = await world.mailboxes.change(
        actor, mailbox.id, MailboxChanges(), oauth=OAuthSetting(another, secret="its-secret")
    )
    assert not changed.signed_in
