"""Signing in to a mailbox at its OAuth provider (Authorization Code Flow with PKCE).

1. `begin` creates state and PKCE verifier and seals them, with the mailbox and who began it, into
   an encrypted value for a short-lived cookie. The browser goes to the provider.
2. `complete`, at the callback, opens the sealed value (only the browser that began holds it),
   compares the state, exchanges the code for the tokens and keeps them, encrypted, at the
   mailbox, whose first fetch then comes at once.

Both need `manage:intake`, and who completes is who began. A mailbox whose server, user or client
changed in between is not signed in: the access would be for another one.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`.
"""

import hashlib
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from lekto.core.domain.encoding import base64url, from_base64url
from lekto.core.domain.errors import AuthenticationError, ValidationError
from lekto.core.domain.identity import same_secret
from lekto.core.domain.ids import MailboxId, UserId
from lekto.core.domain.mail import Mailbox
from lekto.core.domain.mail_oauth import MailOAuth
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, SecretCipher
from lekto.core.ports.mail_oauth import MailOAuthError, MailOAuthProvider
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._access import require_right
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, retrying
from lekto.core.services._mail_access import MailAccess
from lekto.core.services.mail_intake import schedule_fetch

log = logging.getLogger(__name__)

SIGN_IN_LIFETIME = timedelta(minutes=10)
"""How long someone may take at the provider."""
_FLOW_CONTEXT = b"lekto-mailbox-oauth-flow"


@dataclass(frozen=True)
class SignInStart:
    """`url`: where to send the browser; `flow`: the sealed flow, for an HTTP-only cookie."""

    url: str
    flow: str


@dataclass(frozen=True)
class _Flow:
    state: str
    code_verifier: str
    mailbox: MailboxId
    user: UserId
    asked_for: str  # what the access is for (`_asked_for`)
    started_at: datetime


class MailSignInService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        cipher: SecretCipher,
        access: MailAccess,
        provider: MailOAuthProvider,
        *,
        redirect_uri: str | None,
    ) -> None:
        """`redirect_uri`: where the provider sends the browser back, to be entered there with
        the client; None without `LEKTO_PUBLIC_URL`."""
        self._uow = uow
        self._clock = clock
        self._cipher = cipher
        self._access = access
        self._provider = provider
        self._redirect_uri = redirect_uri

    async def redirect_uri(self, actor: Actor) -> str | None:
        """Where the provider sends the browser back (`manage:intake`); None without
        `LEKTO_PUBLIC_URL`, and then nobody signs in."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
        return self._redirect_uri

    async def begin(self, actor: Actor, id: MailboxId) -> SignInStart:
        """Start signing in for the mailbox. ValidationError for one with a password, and
        without `LEKTO_PUBLIC_URL`."""
        redirect_uri = self._returns()
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = await uow.mailboxes.get(id)
        oauth = _oauth_of(mailbox)
        flow = _Flow(
            state=secrets.token_urlsafe(32),
            code_verifier=secrets.token_urlsafe(48),  # 64 characters, RFC 7636: 43 to 128
            mailbox=id,
            user=user.id,
            asked_for=_asked_for(mailbox),
            started_at=self._clock.now(),
        )
        url = self._provider.authorization_url(
            oauth.client,
            redirect_uri=redirect_uri,
            state=flow.state,
            code_verifier=flow.code_verifier,
            username=mailbox.username,
        )
        return SignInStart(url=url, flow=self._seal(flow))

    async def complete(
        self, actor: Actor, sealed_flow: str | None, *, state: str, code: str
    ) -> Mailbox:
        """Finish at the callback: keep the access at the mailbox and fetch it.

        AuthenticationError if the flow is missing, expired, does not match or was begun by
        another user, or the mailbox changed in between; MailOAuthError if the provider gives no
        access, or none that lasts; NotFoundError if the mailbox is gone."""
        redirect_uri = self._returns()
        flow = self._open(sealed_flow)
        if flow.user != actor.id or not same_secret(flow.state, state):
            raise AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            mailbox = await uow.mailboxes.get(flow.mailbox)
        if _asked_for(mailbox) != flow.asked_for:
            raise AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
        oauth = _oauth_of(mailbox)
        tokens = await self._provider.exchange(
            oauth.client,
            secret=self._access.secret(mailbox.id, oauth),
            redirect_uri=redirect_uri,
            code=code,
            code_verifier=flow.code_verifier,
        )
        if tokens.refresh_token is None:
            raise MailOAuthError(
                because(ReasonCode.MAIL_OAUTH_NOT_LASTING, provider=oauth.client.name)
            )
        now = self._clock.now()
        grant = self._access.grant(
            mailbox.id, tokens, refresh_token=tokens.refresh_token, granted_at=now
        )

        async def store() -> Mailbox:
            async with self._uow() as uow:
                current = await uow.mailboxes.get(flow.mailbox)
                if _asked_for(current) != flow.asked_for:
                    raise AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
                current.sign_in(grant)
                await uow.mailboxes.update(current)
                if current.ready:
                    await schedule_fetch(uow, current, now)
                await uow.commit()
                return current

        signed_in = await retrying(store, attempts=CONFLICT_ATTEMPTS)
        log.info(
            "signed in for a mailbox",
            extra={"user_id": str(actor.id), "mailbox_id": str(flow.mailbox)},
        )
        return signed_in

    def _returns(self) -> str:
        if self._redirect_uri is None:
            raise ValidationError(because(ReasonCode.MAIL_OAUTH_NO_PUBLIC_URL))
        return self._redirect_uri

    def _seal(self, flow: _Flow) -> str:
        data = json.dumps(
            {
                "state": flow.state,
                "verifier": flow.code_verifier,
                "mailbox": str(flow.mailbox),
                "user": str(flow.user),
                "asked_for": flow.asked_for,
                "started_at": flow.started_at.isoformat(),
            }
        ).encode()
        return base64url(self._cipher.encrypt(data, context=_FLOW_CONTEXT))

    def _open(self, sealed: str | None) -> _Flow:
        expired = AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
        if not sealed:
            raise expired
        try:
            data = json.loads(self._cipher.decrypt(from_base64url(sealed), context=_FLOW_CONTEXT))
            flow = _Flow(
                state=data["state"],
                code_verifier=data["verifier"],
                mailbox=MailboxId(UUID(data["mailbox"])),
                user=UserId(UUID(data["user"])),
                asked_for=data["asked_for"],
                started_at=datetime.fromisoformat(data["started_at"]),
            )
        except DecryptionError, ValueError, KeyError, TypeError:
            raise expired from None
        if not (flow.started_at <= self._clock.now() < flow.started_at + SIGN_IN_LIFETIME):
            raise expired
        return flow


def _oauth_of(mailbox: Mailbox) -> MailOAuth:
    if mailbox.oauth is None:
        raise ValidationError("oauth: the mailbox signs in with a password")
    return mailbox.oauth


def _asked_for(mailbox: Mailbox) -> str:
    """What an access is for, short: the server, the user and the client. Another one needs a
    sign-in of its own."""
    client = None if mailbox.oauth is None else mailbox.oauth.client
    return hashlib.sha256(repr((mailbox.target, client)).encode()).hexdigest()
