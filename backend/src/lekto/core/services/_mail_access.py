"""Signing in to a mailbox's server with what is stored for it: its password, or the access a
provider gave (`domain.mail_oauth`). The test of a connection and the fetch go through here alike.

An access token is used until shortly before its end, then renewed with the refresh token; a new
refresh token takes the old one's place. A server that refuses an access token used before gets a
new one, once: the provider then also says whether the access ended.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime

from lekto.core.domain.ids import MailboxId
from lekto.core.domain.mail import Mailbox, MailLogin, password_context
from lekto.core.domain.mail_oauth import MailOAuth, OAuthGrant, OAuthPart, oauth_context
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, SecretCipher
from lekto.core.ports.mail_oauth import MailOAuthError, MailOAuthProvider, OAuthTokens
from lekto.core.ports.mail_server import MailAccount, MailServer, MailServerError, MailSession
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from lekto.core.services._jobs import STORE_ATTEMPTS, retrying

log = logging.getLogger(__name__)

SIGN_IN_ERRORS = (MailServerError, MailOAuthError)
"""What signing in to a mailbox raises, each with the reason."""


class MailAccess:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        cipher: SecretCipher,
        server: MailServer,
        provider: MailOAuthProvider,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._cipher = cipher
        self._server = server
        self._provider = provider

    async def account(self, mailbox: Mailbox) -> MailAccount:
        """The folders of the mailbox's account (`MailServer.account`). Raises
        `SIGN_IN_ERRORS`."""
        login, renewed = await self._login(mailbox)
        try:
            return await self._server.account(login)
        except MailServerError as error:
            if renewed or not _token_refused(error):
                raise
        return await self._server.account(await self._renewed_login(mailbox))

    @asynccontextmanager
    async def session(self, mailbox: Mailbox) -> AsyncIterator[MailSession]:
        """Signed in to the mailbox for the time of the `async with` (`MailServer.session`).
        Raises `SIGN_IN_ERRORS`."""
        login, renewed = await self._login(mailbox)
        async with AsyncExitStack() as stack:
            try:
                session = await stack.enter_async_context(self._server.session(login))
            except MailServerError as error:
                if renewed or not _token_refused(error):
                    raise
                session = await stack.enter_async_context(
                    self._server.session(await self._renewed_login(mailbox))
                )
            yield session

    # --- what is stored -------------------------------------------------------------------------

    def encrypt_password(self, id: MailboxId, password: str) -> bytes:
        return self._cipher.encrypt(password.encode(), context=password_context(id))

    def encrypt_secret(self, id: MailboxId, secret: str) -> bytes:
        """The secret of the mailbox's client."""
        return self._encrypt(id, OAuthPart.SECRET, secret)

    def secret(self, id: MailboxId, oauth: MailOAuth) -> str:
        """The secret of the mailbox's client. Raises MailOAuthError."""
        return self._decrypt(id, OAuthPart.SECRET, oauth.encrypted_secret)

    def grant(
        self, id: MailboxId, tokens: OAuthTokens, *, refresh_token: str, granted_at: datetime
    ) -> OAuthGrant:
        """`tokens` as the mailbox keeps them; `refresh_token`: the one that counts from now
        on."""
        ends = tokens.expires_in
        return OAuthGrant(
            encrypted_refresh_token=self._encrypt(id, OAuthPart.REFRESH_TOKEN, refresh_token),
            encrypted_access_token=self._encrypt(id, OAuthPart.ACCESS_TOKEN, tokens.access_token),
            expires_at=None if ends is None else self._clock.now() + ends,
            granted_at=granted_at,
        )

    def _password(self, mailbox: Mailbox) -> str:
        try:
            return self._cipher.decrypt(
                mailbox.encrypted_password, context=password_context(mailbox.id)
            ).decode()
        except DecryptionError as error:
            raise MailServerError(because(ReasonCode.MAIL_PASSWORD_UNREADABLE)) from error

    def _encrypt(self, id: MailboxId, part: OAuthPart, value: str) -> bytes:
        return self._cipher.encrypt(value.encode(), context=oauth_context(id, part))

    def _decrypt(self, id: MailboxId, part: OAuthPart, sealed: bytes) -> str:
        try:
            return self._cipher.decrypt(sealed, context=oauth_context(id, part)).decode()
        except DecryptionError as error:
            raise MailOAuthError(because(ReasonCode.MAIL_OAUTH_UNREADABLE)) from error

    # --- signing in -----------------------------------------------------------------------------

    async def _login(self, mailbox: Mailbox) -> tuple[MailLogin, bool]:
        """What to sign in with, and whether its access token is a new one."""
        if mailbox.oauth is None:
            return _login_of(mailbox, password=self._password(mailbox)), False
        grant = _granted(mailbox.oauth)
        if grant.usable(self._clock.now()):
            return _login_of(mailbox, access_token=self._token(mailbox.id, grant)), False
        return await self._renewed_login(mailbox), True

    async def _renewed_login(self, mailbox: Mailbox) -> MailLogin:
        return _login_of(mailbox, access_token=await self._renew(mailbox))

    async def _renew(self, mailbox: Mailbox) -> str:
        """A new access token, stored at the mailbox. Where the refresh token no longer counts
        because another process renewed the access meanwhile, that one's."""
        assert mailbox.oauth is not None
        used = _granted(mailbox.oauth)
        refresh_token = self._decrypt(
            mailbox.id, OAuthPart.REFRESH_TOKEN, used.encrypted_refresh_token
        )
        try:
            tokens = await self._provider.refresh(
                mailbox.oauth.client,
                secret=self.secret(mailbox.id, mailbox.oauth),
                refresh_token=refresh_token,
            )
        except MailOAuthError as error:
            if error.reason.code is ReasonCode.MAIL_OAUTH_ENDED:
                newer = await self._newer(mailbox.id, used)
                if newer is not None:
                    return self._token(mailbox.id, newer)
            raise
        renewed = self.grant(
            mailbox.id,
            tokens,
            refresh_token=tokens.refresh_token or refresh_token,
            granted_at=used.granted_at,
        )

        async def store() -> None:
            async with self._uow() as uow:
                current = await uow.mailboxes.find(mailbox.id)
                # Signed in anew, renewed by another process or changed meanwhile: that counts.
                if current is None or current.oauth is None or current.oauth.grant != used:
                    return
                current.renew(renewed)
                await uow.mailboxes.update(current)
                await uow.commit()

        await retrying(store, attempts=STORE_ATTEMPTS, backoff=True)
        log.info("access to a mailbox renewed", extra={"mailbox_id": str(mailbox.id)})
        return tokens.access_token

    async def _newer(self, id: MailboxId, used: OAuthGrant) -> OAuthGrant | None:
        """The access stored meanwhile in place of `used`, if it signs in."""
        async with self._uow() as uow:
            current = await uow.mailboxes.find(id)
        grant = None if current is None or current.oauth is None else current.oauth.grant
        if grant is None or grant == used or not grant.usable(self._clock.now()):
            return None
        return grant

    def _token(self, id: MailboxId, grant: OAuthGrant) -> str:
        return self._decrypt(id, OAuthPart.ACCESS_TOKEN, grant.encrypted_access_token)


def _granted(oauth: MailOAuth) -> OAuthGrant:
    """MailOAuthError until someone signed in."""
    if oauth.grant is None:
        raise MailOAuthError(because(ReasonCode.MAIL_SIGN_IN_FIRST))
    return oauth.grant


def _token_refused(error: MailServerError) -> bool:
    return error.reason.code is ReasonCode.MAIL_OAUTH_LOGIN_FAILED


def _login_of(
    mailbox: Mailbox, *, password: str = "", access_token: str | None = None
) -> MailLogin:
    return MailLogin(
        host=mailbox.host,
        port=mailbox.port,
        security=mailbox.security,
        username=mailbox.username,
        password=password,
        access_token=access_token,
    )
