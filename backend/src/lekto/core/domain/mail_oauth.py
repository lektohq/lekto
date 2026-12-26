"""Signing in to a mail server with OAuth 2.0 instead of a password.

A mailbox names the client an admin registered at a provider (`OAuthClient`): at Google or
Microsoft, whose addresses, permissions and mail server Lekto knows, or at a provider of one's
own with its addresses. Someone who manages the intake signs in there once; what the provider
gives Lekto then (`OAuthGrant`) stays at the mailbox: an access token to sign in to the mail
server with (SASL XOAUTH2) and a refresh token for the next one. The client's secret and both
tokens are stored encrypted (`SecretCipher`, bound to the mailbox's id) and never shown.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from urllib.parse import urlsplit

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import MailboxId
from lekto.core.domain.webhooks import validate_url

MAX_CLIENT_ID = 500
MAX_TENANT = 100
MAX_SCOPES = 20
MAX_SCOPE = 200
DEFAULT_TENANT = "common"
"""Microsoft's address for accounts of any organisation and personal ones."""
RENEW_BEFORE = timedelta(minutes=5)
"""How long before its end an access token is no longer used."""

_CLIENT_ID = re.compile(r"[\x21-\x7e]+")
_TENANT = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?")
_SCOPE = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+")  # RFC 6749, 3.3


class OAuthProvider(StrEnum):
    """Who signs the account in: Google, Microsoft, or a provider with addresses of one's own."""

    GOOGLE = "google"
    MICROSOFT = "microsoft"
    CUSTOM = "custom"


@dataclass(frozen=True)
class KnownProvider:
    """What Lekto knows of a provider: its name, the mail server of its accounts, its addresses
    (with `{tenant}` where they have one), the permissions Lekto asks for, and what else its
    sign-in page takes."""

    name: str
    mail_host: str
    mail_port: int
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    parameters: Mapping[str, str]
    hint: bool  # whether the sign-in page is told the mailbox's user name


KNOWN_PROVIDERS: Mapping[OAuthProvider, KnownProvider] = MappingProxyType(
    {
        OAuthProvider.GOOGLE: KnownProvider(
            name="Google",
            mail_host="imap.gmail.com",
            mail_port=993,
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            scopes=("https://mail.google.com/",),
            # A refresh token comes only for `offline`, and again only with `consent`.
            parameters=MappingProxyType({"access_type": "offline", "prompt": "consent"}),
            hint=True,
        ),
        OAuthProvider.MICROSOFT: KnownProvider(
            name="Microsoft",
            mail_host="outlook.office365.com",
            mail_port=993,
            authorize_url="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
            token_url="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            scopes=("https://outlook.office.com/IMAP.AccessAsUser.All", "offline_access"),
            # The user of a shared mailbox is its address, which nobody signs in with.
            parameters=MappingProxyType({"prompt": "select_account"}),
            hint=False,
        ),
    }
)


@dataclass(frozen=True, kw_only=True)
class OAuthClient:
    """The client Lekto signs in as, registered by an admin at `provider`. `tenant` counts only
    for Microsoft, the addresses and `scopes` only for a provider of one's own: otherwise they
    are cleared. ValidationError if it is not valid."""

    provider: OAuthProvider
    client_id: str
    tenant: str | None = None
    authorize_url: str | None = None
    token_url: str | None = None
    scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        client_id = self.client_id.strip()
        if len(client_id) > MAX_CLIENT_ID or not _CLIENT_ID.fullmatch(client_id):
            raise ValidationError(f"client_id: 1 to {MAX_CLIENT_ID} characters, no spaces")
        own = self.provider is OAuthProvider.CUSTOM
        tenant = None
        if self.provider is OAuthProvider.MICROSOFT:
            tenant = (self.tenant or "").strip() or DEFAULT_TENANT
            if len(tenant) > MAX_TENANT or not _TENANT.fullmatch(tenant):
                raise ValidationError("tenant: an id, a domain, or `common`")
        scopes = tuple(dict.fromkeys(scope.strip() for scope in self.scopes)) if own else ()
        if len(scopes) > MAX_SCOPES or any(
            len(scope) > MAX_SCOPE or not _SCOPE.fullmatch(scope) for scope in scopes
        ):
            raise ValidationError(f"scopes: at most {MAX_SCOPES}, none with spaces or quotes")
        for name, value in {
            "client_id": client_id,
            "tenant": tenant,
            "authorize_url": _https_url("authorize_url", self.authorize_url) if own else None,
            "token_url": _https_url("token_url", self.token_url) if own else None,
            "scopes": scopes,
        }.items():
            object.__setattr__(self, name, value)

    @property
    def known(self) -> KnownProvider | None:
        """What Lekto knows of the provider; None for one's own."""
        return KNOWN_PROVIDERS.get(self.provider)

    @property
    def name(self) -> str:
        """The provider as a reason names it: by its name, one's own by the host of its token
        address."""
        return self.known.name if self.known else str(urlsplit(self.token_address).hostname)

    @property
    def authorize_address(self) -> str:
        """Where the browser goes to sign in."""
        return self._address(self.known.authorize_url if self.known else self.authorize_url)

    @property
    def token_address(self) -> str:
        """Where Lekto gets its tokens, and sends the client's secret to."""
        return self._address(self.known.token_url if self.known else self.token_url)

    @property
    def asked_scopes(self) -> tuple[str, ...]:
        """The permissions Lekto asks for."""
        return self.known.scopes if self.known else self.scopes

    @property
    def secret_target(self) -> tuple[object, ...]:
        """Whose secret it is and where it may go: a stored one goes only to the client and the
        address it was given for (Microsoft's tenants share theirs)."""
        return (self.provider, self.client_id, self.token_url)

    def _address(self, url: str | None) -> str:
        assert url is not None  # `__post_init__` holds a provider of one's own to it
        return url.replace("{tenant}", self.tenant) if self.tenant else url


@dataclass(frozen=True, kw_only=True)
class OAuthGrant:
    """The access a provider gave Lekto to the mailbox, encrypted; `granted_at`: when someone
    signed in for it, which renewing leaves."""

    encrypted_refresh_token: bytes = field(repr=False)
    encrypted_access_token: bytes = field(repr=False)
    expires_at: datetime | None  # the access token's end; none: the provider did not say
    granted_at: datetime

    def usable(self, now: datetime) -> bool:
        """Whether the access token still signs in, with `RENEW_BEFORE` to spare."""
        return self.expires_at is not None and now < self.expires_at - RENEW_BEFORE


@dataclass(frozen=True, kw_only=True)
class MailOAuth:
    """How a mailbox signs in with OAuth: the client, its secret (encrypted), and the access
    given; none until someone signed in."""

    client: OAuthClient
    encrypted_secret: bytes = field(repr=False)
    grant: OAuthGrant | None = None

    def without_grant(self) -> MailOAuth:
        return replace(self, grant=None)


class OAuthPart(StrEnum):
    """What of a mailbox's sign-in is stored encrypted, each bound to its own context."""

    SECRET = "secret"
    REFRESH_TOKEN = "refresh"
    ACCESS_TOKEN = "access"


def oauth_context(id: MailboxId, part: OAuthPart) -> bytes:
    """Binds an encrypted part of the sign-in to its mailbox."""
    return f"mailbox-oauth-{part}:".encode() + id.bytes


def _https_url(name: str, url: str | None) -> str:
    if url is None or not url.strip():
        raise ValidationError(f"{name}: required for a provider of one's own")
    checked = validate_url(url)
    if urlsplit(checked).scheme != "https":
        raise ValidationError(f"{name}: an https address")
    return checked
