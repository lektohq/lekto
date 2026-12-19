"""Identity: stored credentials, sessions, API tokens, known devices and links to identity
providers, all reached through the unit of work; and the cryptography they need.

Common rules for the repositories (as in `repository.py`): reads return copies; `update`
checks the version; uniqueness (session, token and device hashes; issuer and subject of an
external identity) raises ConflictError at the latest on commit. `touch` and `renew` only move
a timestamp forward and do not count as a change: they neither check nor increment the
version, and concurrent requests never conflict on them. `remove` of something missing is a
no-op.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`.
"""

from datetime import datetime, timedelta
from typing import Protocol

from lekto.core.domain.identity import (
    ApiToken,
    Credential,
    ExternalIdentity,
    KnownDevice,
    LoginFailures,
    OidcIdentity,
    Session,
    ThrottleRule,
)
from lekto.core.domain.ids import (
    ApiTokenId,
    KnownDeviceId,
    SessionId,
    UserId,
)


class CredentialRepository(Protocol):
    """One credential per user."""

    async def get(self, user: UserId) -> Credential: ...

    async def find(self, user: UserId) -> Credential | None: ...

    async def add(self, credential: Credential) -> None: ...

    async def update(self, credential: Credential) -> None: ...

    async def remove(self, user: UserId) -> None: ...


class SessionRepository(Protocol):
    async def add(self, session: Session) -> None: ...

    async def find_by_token(self, token_hash: str) -> Session | None: ...

    async def touch(self, id: SessionId, last_seen_at: datetime) -> None: ...

    async def remove(self, id: SessionId) -> None: ...

    async def remove_for_user(self, user: UserId, *, keep: SessionId | None = None) -> int:
        """End all sessions of the user except `keep`; returns how many ended."""
        ...

    async def purge(self, *, now: datetime, idle_before: datetime) -> int:
        """Remove sessions that expired (`expires_at <= now`) or were last seen at or before
        `idle_before`; returns how many."""
        ...


class ApiTokenRepository(Protocol):
    async def add(self, token: ApiToken) -> None: ...

    async def find(self, id: ApiTokenId) -> ApiToken | None: ...

    async def find_by_token(self, token_hash: str) -> ApiToken | None: ...

    async def list_for(self, user: UserId) -> list[ApiToken]:
        """The user's tokens, oldest first."""
        ...

    async def touch(self, id: ApiTokenId, last_used_at: datetime) -> None: ...

    async def remove(self, id: ApiTokenId) -> None: ...

    async def remove_for_user(self, user: UserId) -> int: ...


class KnownDeviceRepository(Protocol):
    async def add(self, device: KnownDevice) -> None: ...

    async def find_by_token(self, token_hash: str) -> KnownDevice | None: ...

    async def renew(self, id: KnownDeviceId, expires_at: datetime) -> None:
        """Move the device's `expires_at` forward (never back)."""
        ...

    async def remove_for_user(self, user: UserId) -> int: ...

    async def keep_newest(self, user: UserId, count: int) -> int:
        """Remove the user's devices but the `count` newest (by `created_at`, then id);
        returns how many went."""
        ...

    async def purge(self, *, now: datetime) -> int:
        """Remove devices that expired (`expires_at <= now`); returns how many."""
        ...


class ExternalIdentityRepository(Protocol):
    async def add(self, identity: ExternalIdentity) -> None: ...

    async def find(self, issuer: str, subject: str) -> ExternalIdentity | None: ...

    async def list_for(self, user: UserId) -> list[ExternalIdentity]: ...

    async def linked_users(self) -> set[UserId]:
        """The users with at least one link."""
        ...

    async def remove_for_user(self, user: UserId) -> int: ...


class LoginFailureRepository(Protocol):
    """Counts of failed sign-ins. Attempts are counted atomically before they are checked
    (`reserve`) and taken back if they did not fail (`release`); attempts that arrive at the
    same time cannot pass a throttle together."""

    async def find(self, key: str) -> LoginFailures | None:
        """The counts under `key`, for tests and diagnosis; no service reads them, they count
        through `reserve` and `release` alone."""
        ...

    async def reserve(self, key: str, rule: ThrottleRule, now: datetime) -> timedelta | None:
        """Atomically: if `key` is blocked at `now`, count nothing and return how long it
        stays blocked. Otherwise count one attempt (a new window if the last one has passed),
        set the block `rule` gives for the new count as if the attempt fails, return None."""
        ...

    async def release(self, key: str, rule: ThrottleRule) -> None:
        """Take back one attempt counted by `reserve` (it did not fail); lift the block if
        `rule` gives none for the remaining count."""
        ...

    async def remove(self, key: str) -> None: ...

    async def purge(self, *, before: datetime) -> int:
        """Remove entries whose first failure is before `before` and that block no longer
        (`blocked_until` unset or before `before`); returns how many."""
        ...


# --- cryptography -------------------------------------------------------------------------------


class PasswordHasher(Protocol):
    """Hashes passwords for storage. First adapter: Argon2id (argon2-cffi).

    Hashing is slow; adapters run it outside the event loop. A hash carries its
    parameters, so hashes made with older parameters still verify and `needs_rehash` tells
    when to replace them.
    """

    async def hash(self, password: str) -> str: ...

    async def verify(self, hash: str, password: str) -> bool:
        """False for a wrong password or a malformed hash; never raises for those."""
        ...

    def needs_rehash(self, hash: str) -> bool: ...


class DecryptionError(Exception):
    """The ciphertext is damaged, belongs to another context or another key."""


class SecretCipher(Protocol):
    """Authenticated encryption of small secrets at rest (TOTP secrets). First adapter:
    AES-256-GCM with the configured key. `context` is bound to the ciphertext (e.g. the user
    id), so a ciphertext copied to another context does not decrypt."""

    def encrypt(self, plaintext: bytes, *, context: bytes) -> bytes: ...

    def decrypt(self, ciphertext: bytes, *, context: bytes) -> bytes:
        """Raises DecryptionError."""
        ...


class RefCipher(Protocol):
    """Opaque references to short values (an IBAN, an invoice number) for addresses
    (`.knowledge/architecture/no-plain-data-in-urls.md`): a URL names the value without showing
    it. Deterministic: the same value in the same context gives the same reference, so equal
    references mean equal values and a reference stays valid while the key stays. Authenticated:
    a made-up reference, or one of another context, does not open. URL-safe (base64url). First
    adapter: AES-SIV with a key derived from the configured secret key."""

    def seal(self, value: str, *, context: str) -> str: ...

    def open(self, ref: str, *, context: str) -> str:
        """Raises DecryptionError."""
        ...


TOTP_STEP = 30
"""Seconds per time step of a one-time password (RFC 6238); the adapters and the contract
count with it."""


class Totp(Protocol):
    """Time-based one-time passwords (RFC 6238: 6 digits, steps of `TOTP_STEP` seconds).
    First adapter: pyotp."""

    def new_secret(self) -> str:
        """A new random secret, base32."""
        ...

    def code(self, secret: str, at: datetime) -> str:
        """The code valid at `at`. For tests: the core only verifies codes (`matching_step`)."""
        ...

    def matching_step(self, secret: str, code: str, at: datetime) -> int | None:
        """The time step (Unix time // `TOTP_STEP`) whose code is `code`, looking one step
        before and after `at`; None if none matches."""
        ...

    def provisioning_uri(self, secret: str, *, account: str, issuer: str) -> str:
        """`otpauth://` URI for authenticator apps (QR code)."""
        ...


# --- identity provider --------------------------------------------------------------------------


class OidcProvider(Protocol):
    """An OpenID Connect provider, Authorization Code Flow with PKCE (S256). First adapter:
    Authlib with joserfc.

    The adapter knows its client registration (id, secret, scopes, redirect URI). It checks the
    ID token completely: signature against the provider's published keys (asymmetric algorithms
    only), issuer, audience (and `azp` with several audiences), expiry, issue time and nonce.
    """

    @property
    def issuer(self) -> str: ...

    async def authorization_url(self, *, state: str, nonce: str, code_verifier: str) -> str:
        """Where to send the browser to sign in."""
        ...

    async def authenticate(self, *, code: str, code_verifier: str, nonce: str) -> OidcIdentity:
        """Exchange the code for tokens and check the ID token. AuthenticationError if the
        provider refuses or the token is not valid; IdentityProviderError if the provider
        cannot be reached or answers unusably."""
        ...
