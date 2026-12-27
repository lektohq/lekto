"""The client of a mailbox that signs in with OAuth: what is valid, what Lekto knows of a provider,
and where the secret may go.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`."""

from dataclasses import replace
from typing import Any

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.mail_oauth import (
    MAX_CLIENT_ID,
    MAX_SCOPE,
    MAX_SCOPES,
    MAX_TENANT,
    RENEW_BEFORE,
    MailOAuth,
    OAuthClient,
    OAuthGrant,
    OAuthProvider,
)
from tests.builders import HOUR, NOW
from tests.mails import OAUTH_CLIENT


def _client(provider: OAuthProvider, **parts: Any) -> OAuthClient:
    return OAuthClient(provider=provider, client_id="lekto", **parts)


def test_a_known_provider_brings_its_addresses_and_permissions() -> None:
    """What a provider of one's own needs is cleared, so it counts for no comparison."""
    given: dict[str, Any] = {
        "tenant": "example.test",
        "authorize_url": "https://login.example.test/a",
        "token_url": "https://login.example.test/t",
        "scopes": ("x",),
    }
    google = _client(OAuthProvider.GOOGLE, **given)
    assert google == _client(OAuthProvider.GOOGLE)
    assert google.name == "Google"
    assert google.asked_scopes == ("https://mail.google.com/",)
    microsoft = _client(OAuthProvider.MICROSOFT, **given)
    assert microsoft == _client(OAuthProvider.MICROSOFT, tenant=" example.test ")
    base = "https://login.microsoftonline.com/example.test/oauth2/v2.0"
    assert microsoft.authorize_address == f"{base}/authorize"
    assert microsoft.token_address == f"{base}/token"
    assert "offline_access" in microsoft.asked_scopes
    assert _client(OAuthProvider.MICROSOFT, tenant=" ").tenant == "common"


def test_a_provider_of_ones_own_goes_by_its_addresses() -> None:
    client = replace(OAUTH_CLIENT, tenant="ignored", scopes=(" a ", "b", "a"))
    assert (client.tenant, client.scopes, client.asked_scopes) == (None, ("a", "b"), ("a", "b"))
    assert client.name == "login.example.test"
    assert client.authorize_address == "https://login.example.test/authorize"
    assert client.token_address == "https://login.example.test/token"


@pytest.mark.parametrize(
    "parts",
    [
        {"client_id": " "},
        {"client_id": "a b"},
        {"client_id": "x" * (MAX_CLIENT_ID + 1)},
        {"authorize_url": None},
        {"token_url": " "},
        {"authorize_url": "http://login.example.test/authorize"},
        {"token_url": "http://login.example.test/token"},
        {"token_url": "ftp://login.example.test/token"},
        {"scopes": ("a b",)},
        {"scopes": ('"a"',)},
        {"scopes": ("x" * (MAX_SCOPE + 1),)},
        {"scopes": tuple(f"scope-{n}" for n in range(MAX_SCOPES + 1))},
        {"provider": OAuthProvider.MICROSOFT, "tenant": "example.test/other"},
        {"provider": OAuthProvider.MICROSOFT, "tenant": ".."},
        {"provider": OAuthProvider.MICROSOFT, "tenant": "x" * (MAX_TENANT + 1)},
    ],
    ids=str,
)
def test_a_bad_client_is_refused(parts: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(OAUTH_CLIENT, **parts)


def test_a_stored_secret_goes_only_to_its_client_and_address() -> None:
    """Scopes, the sign-in page and Microsoft's tenant do not count: the secret never goes to
    another host with them."""
    target = OAUTH_CLIENT.secret_target
    same = replace(OAUTH_CLIENT, authorize_url="https://other.example.test/a", scopes=())
    assert same.secret_target == target
    for parts in (
        {"client_id": "another"},
        {"token_url": "https://other.example.test/token"},
        {"provider": OAuthProvider.GOOGLE},
    ):
        assert replace(OAUTH_CLIENT, **parts).secret_target != target
    one, other = (_client(OAuthProvider.MICROSOFT, tenant=tenant) for tenant in ("a", "b"))
    assert one.secret_target == other.secret_target


def test_an_access_token_is_used_until_shortly_before_its_end() -> None:
    grant = OAuthGrant(
        encrypted_refresh_token=b"r",
        encrypted_access_token=b"a",
        expires_at=NOW + HOUR,
        granted_at=NOW,
    )
    end = NOW + HOUR - RENEW_BEFORE
    assert grant.usable(NOW) and not grant.usable(end)
    assert not replace(grant, expires_at=None).usable(NOW)  # the provider did not say


def test_no_secret_and_no_token_shows_in_a_repr() -> None:
    grant = OAuthGrant(
        encrypted_refresh_token=b"sealed-refresh",
        encrypted_access_token=b"sealed-access",
        expires_at=None,
        granted_at=NOW,
    )
    shown = repr(MailOAuth(client=OAUTH_CLIENT, encrypted_secret=b"sealed-secret", grant=grant))
    assert "sealed" not in shown
