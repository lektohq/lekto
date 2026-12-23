"""The Authlib adapter against a simulated provider: the contract, and every check of the ID
token. No network.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import time
from pathlib import Path
from typing import Any

import httpx2
import pytest

from lekto.adapters.outbound.oidc import AuthlibOidcProvider
from lekto.adapters.outbound.oidc.provider import ENDPOINTS
from lekto.core.domain.errors import AuthenticationError, IdentityProviderError
from tests.builders import DEFAULT_SETTINGS
from tests.contracts.identity import Consent, OidcProviderContract
from tests.oidc_idp import CLIENT_ID, CLIENT_SECRET, ISSUER, REDIRECT_URI, SimulatedIdp

VERIFIER = "v" * 64
NONCE = "n" * 43


@pytest.fixture
def idp() -> SimulatedIdp:
    return SimulatedIdp()


def provider_for(idp: SimulatedIdp, **options: Any) -> AuthlibOidcProvider:
    arguments: dict[str, Any] = {
        "scopes": DEFAULT_SETTINGS.oidc_scopes.split(),
        "username_claim": DEFAULT_SETTINGS.oidc_username_claim,
        **options,
    }
    return AuthlibOidcProvider(
        issuer=ISSUER,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=idp.transport,
        **arguments,
    )


@pytest.fixture
def oidc_provider(idp: SimulatedIdp) -> AuthlibOidcProvider:
    return provider_for(idp)


@pytest.fixture
def oidc_consent(idp: SimulatedIdp) -> Consent:
    def consent(url: str, subject: str, username: str | None) -> str:
        claims = {} if username is None else {"preferred_username": username}
        return idp.consent(url, subject, **claims)

    return consent


class TestAuthlibOidcProvider(OidcProviderContract):
    pass


async def sign_in(provider: AuthlibOidcProvider, idp: SimulatedIdp, **claims: Any) -> Any:
    url = await provider.authorization_url(state="s" * 43, nonce=NONCE, code_verifier=VERIFIER)
    code = idp.consent(url, "subject-1", **claims)
    return await provider.authenticate(code=code, code_verifier=VERIFIER, nonce=NONCE)


async def test_identity_with_claims(oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp) -> None:
    identity = await sign_in(
        oidc_provider, idp, preferred_username="alice", email="a@example.org", name="Alice"
    )
    assert (identity.issuer, identity.subject) == (ISSUER, "subject-1")
    assert (identity.username, identity.email, identity.name) == ("alice", "a@example.org", "Alice")
    url = await oidc_provider.authorization_url(state="s" * 43, nonce=NONCE, code_verifier=VERIFIER)
    assert f"redirect_uri={REDIRECT_URI.replace(':', '%3A').replace('/', '%2F')}" in url


async def test_another_username_claim(idp: SimulatedIdp) -> None:
    provider = provider_for(idp, username_claim="email")
    identity = await sign_in(provider, idp, email="a@example.org")
    assert identity.username == "a@example.org"


async def test_the_groups_claim(idp: SimulatedIdp, caplog: pytest.LogCaptureFixture) -> None:
    provider = provider_for(idp, groups_claim="groups")
    assert (await sign_in(provider, idp, groups=["Intake", " Staff "])).groups == (
        "Intake",
        "Staff",
    )
    assert (await sign_in(provider, idp, groups="Intake")).groups == ("Intake",)
    # A provider leaves out an empty claim: no groups.
    assert (await sign_in(provider, idp)).groups == ()
    assert (await sign_in(provider, idp, groups=[])).groups == ()
    assert not caplog.records
    # Groups sent elsewhere (an overage) or a claim with something else: unread, with a warning.
    overage = {"_claim_names": {"groups": "src1"}, "_claim_sources": {"src1": {"endpoint": "x"}}}
    assert (await sign_in(provider, idp, **overage)).groups is None
    assert "overage" in caplog.text
    caplog.clear()
    for other in ({"names": ["Intake"]}, ["Intake", 7], None):
        assert (await sign_in(provider, idp, groups=other)).groups is None
    assert len([r for r in caplog.records if "holds no names" in r.getMessage()]) == 3
    # Without the setting, no groups are read.
    assert (await sign_in(provider_for(idp), idp, groups=["Intake"])).groups is None


async def test_discovery_and_keys_are_fetched_once(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp
) -> None:
    await sign_in(oidc_provider, idp)
    await sign_in(oidc_provider, idp)
    assert idp.requests.count("GET /.well-known/openid-configuration") == 1
    assert idp.requests.count("GET /jwks") == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://evil.example"},
        {"aud": "another-client"},
        {"aud": [CLIENT_ID, "another-client"]},  # several audiences need azp
        {"aud": [CLIENT_ID, "another-client"], "azp": "another-client"},
        {"azp": "another-client"},
        # Fixed ids, the same in every collection (pytest-xdist).
        pytest.param({"exp": int(time.time()) - 120}, id="exp=past"),
        pytest.param({"iat": int(time.time()) + 600}, id="iat=future"),
        {"exp": None},
        {"iat": None},
        {"nonce": None},
        {"nonce": "another nonce"},
        {"sub": None},
        {"sub": ""},
    ],
    ids=lambda overrides: ",".join(f"{k}={v}" for k, v in overrides.items()),
)
async def test_invalid_claims_are_rejected(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp, overrides: dict[str, Any]
) -> None:
    idp.claim_overrides = overrides
    with pytest.raises(AuthenticationError):
        await sign_in(oidc_provider, idp)


async def test_several_audiences_with_azp(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp
) -> None:
    idp.claim_overrides = {"aud": [CLIENT_ID, "another-client"], "azp": CLIENT_ID}
    await sign_in(oidc_provider, idp)


async def test_a_token_signed_with_an_unpublished_key_is_rejected(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp
) -> None:
    idp.signing_key = "attacker"
    with pytest.raises(AuthenticationError):
        await sign_in(oidc_provider, idp)
    idp.signing_key, idp.header_overrides = "attacker", {"kid": "key-1"}  # claims a known key
    with pytest.raises(AuthenticationError):
        await sign_in(oidc_provider, idp)


async def test_rotated_keys_are_fetched_again(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp
) -> None:
    await sign_in(oidc_provider, idp)
    idp.published_keys, idp.signing_key = ["key-1", "key-2"], "key-2"
    await sign_in(oidc_provider, idp)
    assert idp.requests.count("GET /jwks") == 2


async def test_only_announced_asymmetric_algorithms(idp: SimulatedIdp) -> None:
    idp.algorithms = ["HS256", "none"]
    with pytest.raises(IdentityProviderError):
        await sign_in(provider_for(idp), idp)
    idp.algorithms = ["RS256"]
    idp.header_overrides = {"alg": "RS512"}  # valid signature, algorithm not announced
    with pytest.raises(AuthenticationError):
        await sign_in(provider_for(idp), idp)


async def test_discovery_must_name_the_configured_issuer(idp: SimulatedIdp) -> None:
    idp.announced_issuer = "https://evil.example"
    with pytest.raises(IdentityProviderError):
        await provider_for(idp).authorization_url(state="s", nonce="n", code_verifier=VERIFIER)


@pytest.mark.parametrize("field", ENDPOINTS)
async def test_discovery_names_https_endpoints_only(
    idp: SimulatedIdp, field: str, caplog: pytest.LogCaptureFixture
) -> None:
    # Behind a proxy that does not pass the scheme on, a provider names http.
    idp.announced_endpoints = {field: "http://idp.example/elsewhere"}
    with pytest.raises(IdentityProviderError, match=field):
        await provider_for(idp).authorization_url(state="s", nonce="n", code_verifier=VERIFIER)
    [record] = [r for r in caplog.records if "without https" in r.getMessage()]
    assert record.__dict__["field"] == field
    assert "idp.example" not in caplog.text


async def test_endpoints_on_another_host(idp: SimulatedIdp) -> None:
    # Large providers keep their keys on another host than the issuer.
    idp.announced_endpoints = {"jwks_uri": "https://keys.example/jwks"}
    url = await provider_for(idp).authorization_url(state="s", nonce="n", code_verifier=VERIFIER)
    assert url.startswith(f"{ISSUER}/authorize?")


async def test_an_unreachable_provider(idp: SimulatedIdp) -> None:
    idp.unreachable = True
    with pytest.raises(IdentityProviderError):
        await provider_for(idp).authorization_url(state="s", nonce="n", code_verifier=VERIFIER)


async def test_certificates_that_cannot_be_read_once_the_provider_is_known(
    idp: SimulatedIdp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The file was replaced while Lekto runs: sending the browser to the provider makes a client
    too, without a request."""
    provider = provider_for(idp)
    await provider.authorization_url(state="s", nonce="n", code_verifier=VERIFIER)
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "gone.crt"))
    with pytest.raises(IdentityProviderError):
        await provider.authorization_url(state="s", nonce="n", code_verifier=VERIFIER)


async def test_a_refused_code(oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp) -> None:
    await oidc_provider.authorization_url(state="s", nonce=NONCE, code_verifier=VERIFIER)
    with pytest.raises(AuthenticationError):
        await oidc_provider.authenticate(code="made-up", code_verifier=VERIFIER, nonce=NONCE)


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(200, text="<html>maintenance</html>"),
        httpx2.Response(403, text="<html>forbidden</html>"),
        httpx2.Response(200, json=["not", "a", "token"]),
        httpx2.Response(500, json="broken"),
    ],
    ids=["html", "html-403", "list", "text-500"],
)
async def test_an_unusable_token_answer(idp: SimulatedIdp, answer: httpx2.Response) -> None:
    """The provider answers unusably, not the sign-in refused, and no raw exception."""
    idp.token_answer = answer
    with pytest.raises(IdentityProviderError):
        await sign_in(provider_for(idp), idp)


async def test_a_wrong_client_secret(idp: SimulatedIdp) -> None:
    provider = AuthlibOidcProvider(
        issuer=ISSUER,
        client_id=CLIENT_ID,
        client_secret="wrong",
        redirect_uri=REDIRECT_URI,
        scopes=DEFAULT_SETTINGS.oidc_scopes.split(),
        username_claim=DEFAULT_SETTINGS.oidc_username_claim,
        transport=idp.transport,
    )
    with pytest.raises(AuthenticationError):
        await sign_in(provider, idp)


async def test_nothing_secret_is_logged(
    oidc_provider: AuthlibOidcProvider, idp: SimulatedIdp, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    idp.claim_overrides = {"nonce": "another nonce"}
    url = await oidc_provider.authorization_url(state="s" * 43, nonce=NONCE, code_verifier=VERIFIER)
    code = idp.consent(url, "subject-1")
    with pytest.raises(AuthenticationError):
        await oidc_provider.authenticate(code=code, code_verifier=VERIFIER, nonce=NONCE)
    text = caplog.text + str([record.__dict__ for record in caplog.records])
    for secret in (CLIENT_SECRET, VERIFIER, NONCE, code, "eyJ"):
        assert secret not in text
