"""A stand-in OAuth provider for mailboxes: the test decides who signs in and what goes wrong.

The access tokens are `access-1`, `access-2`, ... in the order they are given; `MemoryMailAccount.
tokens` names those an account of the memory mail server takes."""

import hmac
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

from lekto.core.domain.encoding import pkce_challenge, query_parameters
from lekto.core.domain.mail_oauth import OAuthClient
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.ports.mail_oauth import MailOAuthError, MailOAuthProvider, OAuthTokens


@dataclass(frozen=True)
class _Code:
    challenge: str
    redirect_uri: str
    lasting: bool


@dataclass
class FakeMailOAuth(MailOAuthProvider):
    """`consent` plays the account signing in at the provider and returns the code the browser
    brings back. `secret`: the one of every client; `failing`: why the next requests fail."""

    secret: str = "client-secret"
    lifetime: timedelta | None = timedelta(hours=1)
    rotating: bool = False  # whether every renewal gives a new refresh token for the old one
    failing: Reason | None = None
    refresh_tokens: set[str] = field(default_factory=set)  # those that count
    given: int = 0  # the access tokens given
    _codes: dict[str, _Code] = field(default_factory=dict)

    def authorization_url(
        self,
        client: OAuthClient,
        *,
        redirect_uri: str,
        state: str,
        code_verifier: str,
        username: str,
    ) -> str:
        query = {
            "response_type": "code",
            "client_id": client.client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(client.asked_scopes),
            "state": state,
            "code_challenge": pkce_challenge(code_verifier),
            "code_challenge_method": "S256",
        }
        return f"{client.authorize_address}?{urlencode(query)}"

    def consent(self, url: str, *, lasting: bool = True) -> str:
        """`lasting` False: the provider gives no refresh token."""
        query = query_parameters(url)
        code = f"code-{len(self._codes) + 1}"
        self._codes[code] = _Code(query["code_challenge"], query["redirect_uri"], lasting)
        return code

    async def exchange(
        self, client: OAuthClient, *, secret: str, redirect_uri: str, code: str, code_verifier: str
    ) -> OAuthTokens:
        self._check(client, secret)
        found = self._codes.pop(code, None)
        if (
            found is None
            or found.redirect_uri != redirect_uri
            or not hmac.compare_digest(found.challenge, pkce_challenge(code_verifier))
        ):
            raise MailOAuthError(
                because(ReasonCode.MAIL_OAUTH_FAILED, provider=client.name, detail="invalid_grant")
            )
        return self._give(refresh=found.lasting)

    async def refresh(self, client: OAuthClient, *, secret: str, refresh_token: str) -> OAuthTokens:
        self._check(client, secret)
        if refresh_token not in self.refresh_tokens:
            raise MailOAuthError(because(ReasonCode.MAIL_OAUTH_ENDED, provider=client.name))
        if self.rotating:
            self.refresh_tokens.remove(refresh_token)
        return self._give(refresh=self.rotating)

    def _check(self, client: OAuthClient, secret: str) -> None:
        if self.failing is not None:
            raise MailOAuthError(self.failing)
        if secret != self.secret:
            raise MailOAuthError(
                because(ReasonCode.MAIL_OAUTH_CLIENT_REFUSED, provider=client.name)
            )

    def _give(self, *, refresh: bool) -> OAuthTokens:
        self.given += 1
        refresh_token = f"refresh-{self.given}" if refresh else None
        if refresh_token is not None:
            self.refresh_tokens.add(refresh_token)
        return OAuthTokens(
            access_token=f"access-{self.given}",
            refresh_token=refresh_token,
            expires_in=self.lifetime,
        )
