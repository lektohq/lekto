"""The provider that signs a mailbox in with OAuth 2.0 (Authorization Code Flow with PKCE, S256).

First adapter: Authlib. The client is the mailbox's (`OAuthClient`), so every call names it. What
goes wrong comes back as a `MailOAuthError` with a reason an admin can act on: the access ended,
the client or its secret refused, the provider not reached, or its own error. No token and no
secret stands in one.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from lekto.core.domain.errors import DomainError
from lekto.core.domain.mail_oauth import OAuthClient
from lekto.core.domain.reasons import Reason


class MailOAuthError(DomainError):
    """The provider did not give a token; `reason` says why (`MAIL_OAUTH_...`)."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)


@dataclass(frozen=True, kw_only=True)
class OAuthTokens:
    """What a provider answers: the access token, how long it holds (none: it did not say), and
    a refresh token (none: it gave none, or the one used stays)."""

    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_in: timedelta | None


class MailOAuthProvider(Protocol):
    def authorization_url(
        self,
        client: OAuthClient,
        *,
        redirect_uri: str,
        state: str,
        code_verifier: str,
        username: str,
    ) -> str:
        """Where to send the browser to sign in; `username`: the mailbox's, for a provider whose
        page takes it as a hint (`KnownProvider.hint`)."""
        ...

    async def exchange(
        self, client: OAuthClient, *, secret: str, redirect_uri: str, code: str, code_verifier: str
    ) -> OAuthTokens:
        """The tokens for the code the browser came back with. Raises MailOAuthError."""
        ...

    async def refresh(self, client: OAuthClient, *, secret: str, refresh_token: str) -> OAuthTokens:
        """A new access token. Raises MailOAuthError: `MAIL_OAUTH_ENDED` once the refresh token
        no longer counts and someone has to sign in again."""
        ...
