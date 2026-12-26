"""The OAuth provider of a mailbox through Authlib: the address of its sign-in page, and the
tokens for a code or a refresh token.

Google and Microsoft take the client's secret in the body, as they document it; a provider of
one's own in the header (HTTP Basic), which RFC 6749 demands of every one. No redirect is
followed: the secret goes to the token address and nowhere else. Nothing of tokens, codes or
secrets is logged; failures are logged by kind only.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`.
"""

import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from datetime import timedelta
from typing import Any

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.httpx_client import AsyncOAuth2Client

from lekto.adapters.outbound.http_client import client_options, failure_text
from lekto.core.domain.mail_oauth import OAuthClient
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.ports.mail_oauth import MailOAuthError, MailOAuthProvider, OAuthTokens

log = logging.getLogger(__name__)

TIMEOUT = 10.0  # seconds per request to the provider
CLIENT_REFUSED = frozenset({"invalid_client", "unauthorized_client", "deleted_client"})
"""The errors of a token request that mean the client or its secret (RFC 6749, 5.2; the last one
is Google's)."""
ENDED = frozenset({"invalid_grant", "interaction_required", "login_required", "consent_required"})
"""The errors that mean a refresh token no longer counts, or not without a person."""
OUT_OF_SERVICE = frozenset({"server_error", "temporarily_unavailable"})
UNUSABLE = "an answer without a token"
MAX_ERROR = 100
_ERROR_CODE = re.compile(r"[\w.:/ -]+")


class AuthlibMailOAuth(MailOAuthProvider):
    def __init__(self, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """`transport` replaces the network in tests."""
        self._transport = transport

    def authorization_url(
        self,
        client: OAuthClient,
        *,
        redirect_uri: str,
        state: str,
        code_verifier: str,
        username: str,
    ) -> str:
        parameters = dict(client.known.parameters) if client.known else {}
        if client.known and client.known.hint:
            parameters["login_hint"] = username
        oauth = self._client(client, "", redirect_uri=redirect_uri)
        url, _ = oauth.create_authorization_url(
            client.authorize_address, state=state, code_verifier=code_verifier, **parameters
        )
        return str(url)

    async def exchange(
        self, client: OAuthClient, *, secret: str, redirect_uri: str, code: str, code_verifier: str
    ) -> OAuthTokens:
        async def ask(oauth: AsyncOAuth2Client) -> object:
            return await oauth.fetch_token(
                client.token_address,
                grant_type="authorization_code",
                code=code,
                code_verifier=code_verifier,
            )

        return await self._tokens(client, secret, ask, redirect_uri=redirect_uri)

    async def refresh(self, client: OAuthClient, *, secret: str, refresh_token: str) -> OAuthTokens:
        async def ask(oauth: AsyncOAuth2Client) -> object:
            return await oauth.refresh_token(client.token_address, refresh_token=refresh_token)

        return await self._tokens(client, secret, ask, ended=ENDED)

    async def _tokens(
        self,
        client: OAuthClient,
        secret: str,
        ask: Callable[[AsyncOAuth2Client], Awaitable[object]],
        *,
        redirect_uri: str | None = None,
        ended: frozenset[str] = frozenset(),
    ) -> OAuthTokens:
        """What the provider answers to `ask`; `ended`: the errors that mean the access is
        over."""
        try:
            async with self._client(client, secret, redirect_uri=redirect_uri) as oauth:
                answer = await ask(oauth)
        except AuthlibBaseError as error:
            raise MailOAuthError(_refusal(client, str(error.error), ended)) from None
        except httpx2.HTTPError as error:
            log.warning("mail provider unreachable", extra={"error": failure_text(error)})
            if isinstance(error, httpx2.HTTPStatusError) and error.response.status_code < 500:
                # Someone answers, but not as a token address does: the address is wrong.
                raise MailOAuthError(
                    _failed(client, f"HTTP {error.response.status_code}")
                ) from None
            raise MailOAuthError(
                because(ReasonCode.MAIL_OAUTH_UNREACHABLE, provider=client.name)
            ) from None
        except (ValueError, TypeError, AttributeError) as error:
            # An answer Authlib cannot read as a token.
            log.warning("mail provider answered unusably", extra={"error": type(error).__name__})
            raise MailOAuthError(_failed(client, UNUSABLE)) from None
        access_token = _text(answer, "access_token")
        if access_token is None:
            log.warning("mail provider answered unusably", extra={"error": "no access token"})
            raise MailOAuthError(_failed(client, UNUSABLE))
        return OAuthTokens(
            access_token=access_token,
            refresh_token=_text(answer, "refresh_token"),
            expires_in=_seconds(answer, "expires_in"),
        )

    def _client(
        self, client: OAuthClient, secret: str, *, redirect_uri: str | None
    ) -> AsyncOAuth2Client:
        return AsyncOAuth2Client(
            client_id=client.client_id,
            client_secret=secret,
            token_endpoint_auth_method=(
                "client_secret_post" if client.known else "client_secret_basic"
            ),
            # Only for the sign-in page: a renewal without scopes keeps those granted.
            scope=None if redirect_uri is None else " ".join(client.asked_scopes) or None,
            redirect_uri=redirect_uri,
            code_challenge_method="S256",
            transport=self._transport,
            **client_options(TIMEOUT, proxy=True, connect=TIMEOUT),
        )


def _refusal(client: OAuthClient, error: str, ended: frozenset[str]) -> Reason:
    """Why the provider gave no token, by its error code."""
    log.warning("mail provider refused a token", extra={"error": error[:MAX_ERROR]})
    if error in CLIENT_REFUSED:
        return because(ReasonCode.MAIL_OAUTH_CLIENT_REFUSED, provider=client.name)
    if error in ended:
        return because(ReasonCode.MAIL_OAUTH_ENDED, provider=client.name)
    if error in OUT_OF_SERVICE:
        return because(ReasonCode.MAIL_OAUTH_UNREACHABLE, provider=client.name)
    return _failed(client, error[:MAX_ERROR] if _ERROR_CODE.fullmatch(error) else UNUSABLE)


def _failed(client: OAuthClient, detail: str) -> Reason:
    return because(ReasonCode.MAIL_OAUTH_FAILED, provider=client.name, detail=detail)


def _text(answer: object, name: str) -> str | None:
    value: Any = answer.get(name) if isinstance(answer, Mapping) else None
    return value if isinstance(value, str) and value else None


def _seconds(answer: object, name: str) -> timedelta | None:
    """A number of seconds, also one written as text."""
    value: Any = answer.get(name) if isinstance(answer, Mapping) else None
    try:
        seconds = int(value)
    except TypeError, ValueError:
        return None
    return timedelta(seconds=seconds) if 0 < seconds <= 10**8 else None
