"""OpenID Connect provider through Authlib.

- Endpoints and keys come from the provider's discovery document
  (`<issuer>/.well-known/openid-configuration`), fetched once; its `issuer` must equal the
  configured one exactly, and its endpoints (`ENDPOINTS`) must be https URLs, on any host
  (`.knowledge/closed/m13-hardening.md`). The keys (JWKS) are fetched again once when a token
  names an unknown key.
- The ID token is checked here, completely: signature with an asymmetric algorithm the provider
  announces (never `none` or HMAC), `iss`, `aud` (contains the client id; with several
  audiences `azp` must be the client id), `exp` and `iat` with one minute of leeway, and the
  nonce of this flow.
- Nothing of tokens or codes is logged; failures are logged by kind only.

Why it is built so: `.knowledge/architecture/authentication.md`.
"""

import asyncio
import hmac
import logging
import time
from collections.abc import Callable, Collection, Mapping
from typing import Any, TypeGuard

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.httpx_client import AsyncOAuth2Client
from joserfc import jwt
from joserfc.errors import InvalidKeyIdError, JoseError, MissingKeyError
from joserfc.jwk import KeySet

from lekto.adapters.outbound.http_client import async_client, client_options, failure_text
from lekto.core.domain.errors import AuthenticationError, IdentityProviderError
from lekto.core.domain.identity import OidcIdentity
from lekto.core.ports.identity import OidcProvider

log = logging.getLogger(__name__)

# Asymmetric signature algorithms accepted for ID tokens.
SIGNATURE_ALGORITHMS = frozenset(
    {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"}
)
LEEWAY = 60  # seconds
TIMEOUT = 10.0  # seconds per request to the provider
ENDPOINTS = ("authorization_endpoint", "token_endpoint", "jwks_uri")
"""The endpoints Lekto takes from the discovery document."""


class AuthlibOidcProvider(OidcProvider):
    def __init__(
        self,
        *,
        issuer: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        scopes: Collection[str],
        username_claim: str,
        groups_claim: str | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        """`scopes`, `username_claim` and `groups_claim` (None: groups are not read) come from
        the settings. `transport` replaces the network in tests; `now` the clock for token
        times."""
        self._issuer = issuer
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._scope = " ".join(scopes)
        self._username_claim = username_claim
        self._groups_claim = groups_claim
        self._transport = transport
        self._now = now
        self._metadata: dict[str, Any] | None = None
        self._keys: KeySet | None = None
        self._lock = asyncio.Lock()

    @property
    def issuer(self) -> str:
        return self._issuer

    async def authorization_url(self, *, state: str, nonce: str, code_verifier: str) -> str:
        metadata = await self._discover()
        try:
            async with self._client() as client:
                url, _ = client.create_authorization_url(
                    metadata["authorization_endpoint"],
                    state=state,
                    code_verifier=code_verifier,
                    nonce=nonce,
                )
        except httpx2.HTTPError as error:  # no request, but a client that cannot be made
            raise _unreachable(error) from None
        return str(url)

    async def authenticate(self, *, code: str, code_verifier: str, nonce: str) -> OidcIdentity:
        metadata = await self._discover()
        try:
            async with self._client() as client:
                token = await client.fetch_token(
                    metadata["token_endpoint"],
                    grant_type="authorization_code",
                    code=code,
                    code_verifier=code_verifier,
                )
        except AuthlibBaseError as error:
            log.warning(
                "identity provider refused the code", extra={"error": str(error.error)[:100]}
            )
            raise AuthenticationError("the identity provider refused the sign-in") from None
        except httpx2.HTTPError as error:
            raise _unreachable(error) from None
        except (ValueError, TypeError, AttributeError) as error:
            # An answer Authlib cannot read as a token.
            log.warning(
                "identity provider answered unusably", extra={"error": type(error).__name__}
            )
            raise IdentityProviderError("the identity provider answered unusably") from None
        if not isinstance(token, Mapping):
            log.warning(
                "identity provider answered unusably", extra={"error": type(token).__name__}
            )
            raise IdentityProviderError("the identity provider answered unusably")
        id_token = token.get("id_token")
        if not isinstance(id_token, str):
            log.warning("identity provider sent no ID token")
            raise AuthenticationError("the identity provider sent no ID token")
        claims = await self._verify(id_token, metadata)
        self._check_claims(claims, nonce)
        return OidcIdentity(
            issuer=claims["iss"],
            subject=claims["sub"],
            username=_text(claims.get(self._username_claim)),
            email=_text(claims.get("email")),
            name=_text(claims.get("name")),
            groups=None if self._groups_claim is None else _groups(claims, self._groups_claim),
        )

    # --- ID token -------------------------------------------------------------------------------

    async def _verify(self, id_token: str, metadata: dict[str, Any]) -> dict[str, Any]:
        announced = metadata.get("id_token_signing_alg_values_supported") or ["RS256"]
        algorithms = sorted(SIGNATURE_ALGORITHMS & set(announced))
        if not algorithms:
            raise IdentityProviderError("the identity provider signs with no accepted algorithm")
        for attempt in range(2):
            keys = await self._key_set(refresh=attempt > 0)
            try:
                return dict(jwt.decode(id_token, keys, algorithms=algorithms).claims)
            except JoseError as error:
                # An unknown key id: fetch the keys again, once.
                if attempt == 0 and _unknown_key(error):
                    continue
                log.warning("invalid ID token", extra={"error": type(error).__name__})
                raise AuthenticationError("the ID token is not valid") from None
            except ValueError:
                log.warning("malformed ID token")
                raise AuthenticationError("the ID token is not valid") from None
        raise AuthenticationError("the ID token is not valid")

    def _check_claims(self, claims: dict[str, Any], nonce: str) -> None:
        now = self._now()
        audience = claims.get("aud")
        audiences = [audience] if isinstance(audience, str) else audience
        problems = []
        if claims.get("iss") != self._issuer:
            problems.append("iss")
        if not isinstance(claims.get("sub"), str) or not claims["sub"]:
            problems.append("sub")
        if not isinstance(audiences, list) or self._client_id not in audiences:
            problems.append("aud")
        elif len(audiences) > 1 and claims.get("azp") != self._client_id:
            problems.append("azp")
        if "azp" in claims and claims["azp"] != self._client_id:
            problems.append("azp")
        expires, issued = claims.get("exp"), claims.get("iat")
        if not _number(expires) or expires + LEEWAY <= now:
            problems.append("exp")
        if not _number(issued) or issued - LEEWAY > now:
            problems.append("iat")
        token_nonce = claims.get("nonce")
        if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, nonce):
            problems.append("nonce")
        if problems:
            log.warning("ID token rejected", extra={"claims": sorted(set(problems))})
            raise AuthenticationError("the ID token is not valid")

    # --- discovery and keys ---------------------------------------------------------------------

    async def _discover(self) -> dict[str, Any]:
        async with self._lock:
            if self._metadata is None:
                url = self._issuer.rstrip("/") + "/.well-known/openid-configuration"
                metadata = await self._get_json(url)
                if metadata.get("issuer") != self._issuer:
                    log.error("discovery names another issuer")
                    raise IdentityProviderError("the identity provider names another issuer")
                for field in ENDPOINTS:
                    if not isinstance(metadata.get(field), str):
                        raise IdentityProviderError(f"the discovery document has no {field}")
                    if not metadata[field].startswith("https://"):
                        log.error(
                            "discovery names an endpoint without https", extra={"field": field}
                        )
                        raise IdentityProviderError(f"the {field} of the provider is no https URL")
                self._metadata = metadata
            return self._metadata

    async def _key_set(self, *, refresh: bool = False) -> KeySet:
        metadata = await self._discover()
        async with self._lock:
            if self._keys is None or refresh:
                document = await self._get_json(metadata["jwks_uri"])
                try:
                    self._keys = KeySet.import_key_set(document)  # type: ignore[arg-type]
                except JoseError, ValueError, KeyError, TypeError:
                    raise IdentityProviderError(
                        "the identity provider's keys are invalid"
                    ) from None
            return self._keys

    async def _get_json(self, url: str) -> dict[str, Any]:
        try:
            async with async_client(
                TIMEOUT, self._transport, proxy=True, connect=TIMEOUT
            ) as client:
                response = await client.get(url, headers={"Accept": "application/json"})
                response.raise_for_status()
                document = response.json()
        except (httpx2.HTTPError, ValueError) as error:
            why = (
                failure_text(error) if isinstance(error, httpx2.HTTPError) else type(error).__name__
            )
            log.warning("identity provider unreachable", extra={"url": url, "error": why})
            raise IdentityProviderError("the identity provider cannot be reached") from None
        if not isinstance(document, dict):
            raise IdentityProviderError("the identity provider answered unusably")
        return document

    def _client(self) -> AsyncOAuth2Client:
        return AsyncOAuth2Client(
            client_id=self._client_id,
            client_secret=self._client_secret,
            scope=self._scope,
            redirect_uri=self._redirect_uri,
            code_challenge_method="S256",
            transport=self._transport,
            **client_options(TIMEOUT, proxy=True, connect=TIMEOUT),
        )


def _unreachable(error: httpx2.HTTPError) -> IdentityProviderError:
    log.warning("identity provider unreachable", extra={"error": failure_text(error)})
    return IdentityProviderError("the identity provider cannot be reached")


def _unknown_key(error: JoseError) -> bool:
    return isinstance(error, InvalidKeyIdError | MissingKeyError)


def _number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _groups(claims: Mapping[str, Any], claim: str) -> tuple[str, ...] | None:
    """The groups the claim `claim` lists: a list of names (or one name), none where the token
    lacks it (a provider leaves an empty one out). None, with a warning, where they cannot be
    read: the provider sends them elsewhere (an overage: `_claim_names` names the claim), or
    the claim holds something else."""
    referred = claims.get("_claim_names")
    if isinstance(referred, Mapping) and claim in referred:
        log.warning("identity provider sent the groups elsewhere (overage)", extra={"claim": claim})
        return None
    if claim not in claims:
        return ()
    value = claims[claim]
    if isinstance(value, str):
        value = [value]
    names = (
        [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if isinstance(value, list)
        else []
    )
    if not isinstance(value, list) or len(names) != len(value):
        log.warning("identity provider's groups claim holds no names", extra={"claim": claim})
        return None
    return tuple(names)
