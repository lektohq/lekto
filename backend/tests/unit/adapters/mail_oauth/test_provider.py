"""The Authlib adapter for the OAuth provider of a mailbox, against simulated token addresses: how
the client signs in there, what it asks for, and what each answer means. No network.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`."""

import base64
import json
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from lekto.adapters.outbound.mail_oauth import AuthlibMailOAuth
from lekto.core.domain.encoding import pkce_challenge, query_parameters
from lekto.core.domain.mail_oauth import OAuthClient, OAuthProvider
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.mail_oauth import MailOAuthError, OAuthTokens
from tests.mails import OAUTH_CLIENT

SECRET = "client-secret"
VERIFIER = "v" * 64
REDIRECT_URI = "https://lekto.example/api/v1/mailboxes/oauth/callback"
GOOGLE = OAuthClient(provider=OAuthProvider.GOOGLE, client_id="lekto-mail")
MICROSOFT = OAuthClient(
    provider=OAuthProvider.MICROSOFT, client_id="lekto-mail", tenant="example.test"
)
TOKENS = {
    "access_token": "access-1",
    "refresh_token": "refresh-1",
    "expires_in": 3599,
    "token_type": "Bearer",
}


@dataclass
class TokenAddress:
    """What the token address answers, and what it was asked."""

    status: int = 200
    answer: Any = field(default_factory=lambda: dict(TOKENS))
    headers: dict[str, str] = field(default_factory=dict)
    unreachable: bool = False
    requests: list[httpx2.Request] = field(default_factory=list)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.unreachable:
            raise httpx2.ConnectError("unreachable", request=request)
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        headers = {"content-type": "application/json", **self.headers}
        return httpx2.Response(self.status, text=content, headers=headers)

    @property
    def form(self) -> dict[str, str]:
        """The fields of the last request."""
        body = self.requests[-1].content.decode()
        return {name: values[0] for name, values in parse_qs(body).items()}


@pytest.fixture
def address() -> TokenAddress:
    return TokenAddress()


@pytest.fixture
def provider(address: TokenAddress) -> AuthlibMailOAuth:
    return AuthlibMailOAuth(transport=httpx2.MockTransport(address.handle))


async def _exchange(provider: AuthlibMailOAuth, client: OAuthClient = GOOGLE) -> OAuthTokens:
    return await provider.exchange(
        client, secret=SECRET, redirect_uri=REDIRECT_URI, code="the-code", code_verifier=VERIFIER
    )


async def _refresh(provider: AuthlibMailOAuth, client: OAuthClient = GOOGLE) -> OAuthTokens:
    return await provider.refresh(client, secret=SECRET, refresh_token="refresh-1")


@pytest.mark.parametrize(
    ("client", "own"),
    [
        (
            GOOGLE,
            {
                "scope": "https://mail.google.com/",
                "access_type": "offline",
                "prompt": "consent",
                "login_hint": "someone@example.test",
            },
        ),
        (
            MICROSOFT,
            {
                "scope": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access",
                "prompt": "select_account",
            },
        ),
        (OAUTH_CLIENT, {"scope": "mail.read offline_access"}),
    ],
    ids=["google", "microsoft", "own"],
)
def test_the_sign_in_page_gets_what_the_provider_wants(
    provider: AuthlibMailOAuth, client: OAuthClient, own: dict[str, str]
) -> None:
    url = provider.authorization_url(
        client,
        redirect_uri=REDIRECT_URI,
        state="the-state",
        code_verifier=VERIFIER,
        username="someone@example.test",
    )
    assert url.startswith(client.authorize_address + "?")
    assert query_parameters(url) == {
        "response_type": "code",
        "client_id": "lekto-mail",
        "redirect_uri": REDIRECT_URI,
        "state": "the-state",
        "code_challenge": pkce_challenge(VERIFIER),
        "code_challenge_method": "S256",
        **own,
    }


async def test_a_code_becomes_tokens(provider: AuthlibMailOAuth, address: TokenAddress) -> None:
    assert await _exchange(provider) == OAuthTokens(
        access_token="access-1",
        refresh_token="refresh-1",
        expires_in=timedelta(seconds=3599),
    )
    form = address.form
    assert str(address.requests[-1].url) == GOOGLE.token_address
    assert (form["grant_type"], form["code"]) == ("authorization_code", "the-code")
    assert (form["code_verifier"], form["redirect_uri"]) == (VERIFIER, REDIRECT_URI)


@pytest.mark.parametrize("client", [GOOGLE, MICROSOFT], ids=["google", "microsoft"])
async def test_a_known_provider_gets_the_secret_in_the_body(
    provider: AuthlibMailOAuth, address: TokenAddress, client: OAuthClient
) -> None:
    for ask in (_exchange, _refresh):
        await ask(provider, client)
        assert (address.form["client_id"], address.form["client_secret"]) == ("lekto-mail", SECRET)
        assert "authorization" not in address.requests[-1].headers


async def test_a_provider_of_ones_own_gets_the_secret_in_the_header(
    provider: AuthlibMailOAuth, address: TokenAddress
) -> None:
    expected = "Basic " + base64.b64encode(f"lekto-mail:{SECRET}".encode()).decode()
    for ask in (_exchange, _refresh):
        await ask(provider, OAUTH_CLIENT)
        assert address.requests[-1].headers["authorization"] == expected
        assert "client_secret" not in address.form


async def test_a_renewal_asks_for_what_was_granted(
    provider: AuthlibMailOAuth, address: TokenAddress
) -> None:
    address.answer = {**TOKENS, "access_token": "access-2", "refresh_token": "refresh-2"}
    renewed = await _refresh(provider, MICROSOFT)
    assert (renewed.access_token, renewed.refresh_token) == ("access-2", "refresh-2")
    form = address.form
    assert (form["grant_type"], form["refresh_token"]) == ("refresh_token", "refresh-1")
    assert "scope" not in form


@pytest.mark.parametrize(
    ("given", "expected"),
    [("3600", timedelta(hours=1)), (None, None), (-1, None), (10**12, None)],
)
async def test_the_end_of_a_token_is_read_or_not_known(
    provider: AuthlibMailOAuth, address: TokenAddress, given: Any, expected: timedelta | None
) -> None:
    address.answer = {**TOKENS, "expires_in": given}
    assert (await _exchange(provider)).expires_in == expected


@pytest.mark.parametrize(
    ("status", "error", "at_sign_in", "at_renewal"),
    [
        (
            401,
            "invalid_client",
            ReasonCode.MAIL_OAUTH_CLIENT_REFUSED,
            ReasonCode.MAIL_OAUTH_CLIENT_REFUSED,
        ),
        (
            400,
            "unauthorized_client",
            ReasonCode.MAIL_OAUTH_CLIENT_REFUSED,
            ReasonCode.MAIL_OAUTH_CLIENT_REFUSED,
        ),
        (400, "invalid_grant", ReasonCode.MAIL_OAUTH_FAILED, ReasonCode.MAIL_OAUTH_ENDED),
        (400, "interaction_required", ReasonCode.MAIL_OAUTH_FAILED, ReasonCode.MAIL_OAUTH_ENDED),
        (
            400,
            "temporarily_unavailable",
            ReasonCode.MAIL_OAUTH_UNREACHABLE,
            ReasonCode.MAIL_OAUTH_UNREACHABLE,
        ),
        (400, "invalid_scope", ReasonCode.MAIL_OAUTH_FAILED, ReasonCode.MAIL_OAUTH_FAILED),
    ],
)
async def test_a_refusal_means_the_client_the_access_or_neither(
    provider: AuthlibMailOAuth,
    address: TokenAddress,
    status: int,
    error: str,
    at_sign_in: ReasonCode,
    at_renewal: ReasonCode,
) -> None:
    address.status, address.answer = status, {"error": error, "error_description": "AADSTS1"}
    for ask, code in ((_exchange, at_sign_in), (_refresh, at_renewal)):
        with pytest.raises(MailOAuthError) as refused:
            await ask(provider)
        detail = {"detail": error} if code is ReasonCode.MAIL_OAUTH_FAILED else {}
        assert refused.value.reason == because(code, provider="Google", **detail)


@pytest.mark.parametrize(
    ("status", "answer"),
    [
        (200, {"token_type": "Bearer"}),
        (200, {"access_token": ""}),
        (200, {"access_token": 7}),
        (200, {**TOKENS, "expires_in": "soon"}),
        (200, "<html>Wartung</html>"),
        (200, []),
        (400, {"error": "<script>"}),
        (400, "<html>Bad Request</html>"),
    ],
    ids=str,
)
async def test_an_unusable_answer_is_a_failure_of_the_provider(
    provider: AuthlibMailOAuth, address: TokenAddress, status: int, answer: Any
) -> None:
    address.status, address.answer = status, answer
    for ask in (_exchange, _refresh):
        with pytest.raises(MailOAuthError) as refused:
            await ask(provider)
        assert refused.value.reason.code is ReasonCode.MAIL_OAUTH_FAILED
        assert "<" not in str(refused.value.reason.params["detail"])


@pytest.mark.parametrize("status", [None, 500, 503])
async def test_a_provider_out_of_reach_ends_no_access(
    provider: AuthlibMailOAuth, address: TokenAddress, status: int | None
) -> None:
    if status is None:
        address.unreachable = True
    else:
        address.status, address.answer = status, "<html>down</html>"
    for ask in (_exchange, _refresh):
        with pytest.raises(MailOAuthError) as refused:
            await ask(provider)
        assert refused.value.reason == because(ReasonCode.MAIL_OAUTH_UNREACHABLE, provider="Google")


async def test_a_wrong_token_address_says_what_it_answered(
    provider: AuthlibMailOAuth, address: TokenAddress
) -> None:
    address.status, address.answer = 404, "<html>Not Found</html>"
    with pytest.raises(MailOAuthError) as refused:
        await _refresh(provider, OAUTH_CLIENT)
    assert refused.value.reason == because(
        ReasonCode.MAIL_OAUTH_FAILED, provider="login.example.test", detail="HTTP 404"
    )


async def test_the_secret_follows_no_redirect(
    provider: AuthlibMailOAuth, address: TokenAddress
) -> None:
    address.status, address.answer = 307, ""
    address.headers = {"location": "https://elsewhere.example/token"}
    with pytest.raises(MailOAuthError):
        await _refresh(provider)
    assert [request.url.host for request in address.requests] == ["oauth2.googleapis.com"]


async def test_nothing_secret_is_logged(
    provider: AuthlibMailOAuth, address: TokenAddress, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await _exchange(provider)
    await _refresh(provider)
    address.status, address.answer = (
        400,
        {"error": "invalid_grant", "error_description": "the-code"},
    )
    for ask in (_exchange, _refresh):
        with pytest.raises(MailOAuthError):
            await ask(provider)
    logged = " ".join(str(record.__dict__) for record in caplog.records)
    assert "invalid_grant" in logged
    for secret in (SECRET, "the-code", "access-1", "refresh-1", VERIFIER):
        assert secret not in logged
