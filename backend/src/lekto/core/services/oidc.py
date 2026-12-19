"""Signing in through an OpenID Connect provider, and linking local accounts to it.

The flow (Authorization Code with PKCE):

1. `begin` creates state, nonce and PKCE verifier and seals them, with where to go afterwards
   and, for linking, the user, into an encrypted value for a short-lived cookie. The browser
   goes to the provider.
2. `complete`, at the callback, opens the sealed value (only the browser that began holds it),
   compares the state, and lets the provider adapter exchange the code and check the ID token.
3. The account is found by issuer and subject, never by e-mail address. Without a link, an
   account is created only if configured (`auto_create`); otherwise the sign-in is refused.
   Linking needs the user who began it to be signed in at the callback.

Signing in through the provider asks for no local TOTP code.

With `ProviderGroups` (`LEKTO_OIDC_GROUPS_CLAIM`) the provider's groups give a linked user their
roles, at every sign-in, at linking and when the account is created: exactly the roles whose
names are among the groups (regardless of case), and with an admin group the role admin while
it is among them. A token without the claim names no groups; groups the provider sends elsewhere
(an overage) or a claim that holds no names change nothing (a warning in the log). The last
active admin stays an admin (a warning too). Taking a group away takes effect at the next
sign-in through the provider. Signing in is one unit: whether the account may sign in, its
roles, the session; where the user changes meanwhile time and again, it signs in without the
groups.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

import json
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from lekto.core.domain.encoding import base64url, from_base64url
from lekto.core.domain.errors import AuthenticationError, ConcurrencyError, ConflictError
from lekto.core.domain.identity import (
    ExternalIdentity,
    LoginMethod,
    OidcIdentity,
    ProviderGroups,
    safe_redirect,
    same_secret,
)
from lekto.core.domain.ids import SessionId, UserId
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import Role, User
from lekto.core.domain.validation import name_key
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, OidcProvider, SecretCipher
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor
from lekto.core.services._jobs import CONFLICT_ATTEMPTS, retrying

# Signing in through a provider composes the sign-in and the account use cases.
from lekto.core.services.auth import AuthService, SignedIn, may_sign_in
from lekto.core.services.profiles import new_profile_hints
from lekto.core.services.users import add_user, keep_an_admin

log = logging.getLogger(__name__)

FLOW_LIFETIME = timedelta(minutes=10)
_FLOW_CONTEXT = b"lekto-oidc-flow"


@dataclass(frozen=True)
class OidcStart:
    """`url`: where to send the browser; `flow`: the sealed flow, for an HTTP-only cookie."""

    url: str
    flow: str


@dataclass(frozen=True)
class OidcOutcome:
    """After the callback: a new session (sign-in) or none (an account was linked), and where
    to send the browser."""

    signed_in: SignedIn | None
    redirect_to: str


@dataclass(frozen=True)
class _Flow:
    state: str
    nonce: str
    code_verifier: str
    redirect_to: str
    link_user: UserId | None
    started_at: datetime


class OidcService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        auth: AuthService,
        provider: OidcProvider,
        cipher: SecretCipher,
        *,
        display_name: str,
        auto_create: bool = False,
        groups: ProviderGroups | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._auth = auth
        self._provider = provider
        self._cipher = cipher
        self.display_name = display_name
        self.auto_create = auto_create
        self._groups = groups

    async def begin(self, redirect_to: str | None = None) -> OidcStart:
        """Start signing in; afterwards the browser goes to `redirect_to` (a path here)."""
        return await self._begin(_new_flow(safe_redirect(redirect_to), None, self._clock.now()))

    async def begin_link(
        self, actor: Actor, password: str, redirect_to: str | None = None
    ) -> OidcStart:
        """Start linking the caller's account to an account at the provider, with the caller's
        `password` (`.knowledge/closed/m13-hardening.md`). A wrong one counts as a failed
        sign-in, PermissionDeniedError; ConflictError for an account without a password."""
        await self._auth.confirm_password(
            actor, password, without=because(ReasonCode.OIDC_PASSWORD_FIRST)
        )
        return await self._begin(_new_flow(safe_redirect(redirect_to), actor.id, self._clock.now()))

    async def complete(
        self,
        sealed_flow: str | None,
        *,
        state: str,
        code: str,
        caller: UserId | None = None,
        current_session: SessionId | None = None,
    ) -> OidcOutcome:
        """Finish at the callback. `caller` is the user signed in on this browser, if any; it
        must be the user who began a link. Signing in ends `current_session`, the session
        the browser had, before the new one starts.

        AuthenticationError if the flow is missing, expired or does not match, the provider
        refuses, or no account may sign in; ConflictError if the provider's account is linked
        to another user."""
        flow = self._open(sealed_flow)
        if not same_secret(flow.state, state):
            raise AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
        identity = await self._provider.authenticate(
            code=code, code_verifier=flow.code_verifier, nonce=flow.nonce
        )
        now = self._clock.now()

        if flow.link_user is not None:
            if caller != flow.link_user:
                raise AuthenticationError(because(ReasonCode.OIDC_RELINK))
            async with self._uow() as uow:
                user = await load_actor(uow, Actor(caller))
                existing = await uow.external_identities.find(identity.issuer, identity.subject)
                if existing is not None and existing.user_id != caller:
                    raise ConflictError(because(ReasonCode.OIDC_LINKED_ELSEWHERE))
                if existing is None:
                    await uow.external_identities.add(
                        ExternalIdentity.link(
                            issuer=identity.issuer,
                            subject=identity.subject,
                            user_id=caller,
                            now=now,
                        )
                    )
                await self._take_groups(uow, user, identity)
                await uow.commit()
            log.info("identity provider linked", extra={"user_id": str(caller)})
            return OidcOutcome(signed_in=None, redirect_to=flow.redirect_to)

        try:
            signed_in = await retrying(
                lambda: self._sign_in(identity, current_session, groups=True),
                attempts=CONFLICT_ATTEMPTS,
            )
        except ConcurrencyError:
            # The user changed meanwhile, time and again: the sign-in goes on without the groups.
            log.warning("the roles from the identity provider could not be stored; roles unchanged")
            signed_in = await self._sign_in(identity, current_session, groups=False)
        log.info(
            "signed in",
            extra={"user_id": str(signed_in.user.id), "method": LoginMethod.OIDC.value},
        )
        return OidcOutcome(signed_in=signed_in, redirect_to=flow.redirect_to)

    async def _sign_in(
        self, identity: OidcIdentity, current_session: SessionId | None, *, groups: bool
    ) -> SignedIn:
        """Signing in as one unit: the account linked to `identity` (or a new one, with
        `auto_create`), once it may sign in its roles from the groups (with `groups`), the end of
        `current_session` and the new session."""
        now = self._clock.now()
        created = False
        async with self._uow() as uow:
            link = await uow.external_identities.find(identity.issuer, identity.subject)
            if link is not None:
                user = may_sign_in(await uow.users.find(link.user_id))
            elif self.auto_create and identity.username:
                user = await add_user(uow, identity.username, Role.USER, now)
                await new_profile_hints(uow, user, identity.name, identity.email)
                await uow.external_identities.add(
                    ExternalIdentity.link(
                        issuer=identity.issuer, subject=identity.subject, user_id=user.id, now=now
                    )
                )
                created = True
            else:
                raise AuthenticationError(because(ReasonCode.OIDC_NO_ACCOUNT))
            if groups:
                user = await self._take_groups(uow, user, identity)
            if current_session is not None:
                await uow.sessions.remove(current_session)
            signed_in = await self._auth.start_session(uow, user, LoginMethod.OIDC)
            await uow.commit()
        if created:
            log.info("user created at first sign-in", extra={"user_id": str(user.id)})
        return signed_in

    async def unlink(self, actor: Actor) -> int:
        """Remove the caller's links to the provider. ConflictError if the caller has no
        password."""
        async with self._uow() as uow:
            await load_actor(uow, actor)
            credential = await uow.credentials.find(actor.id)
            if credential is None or credential.password_hash is None:
                raise ConflictError(because(ReasonCode.OIDC_PASSWORD_FIRST))
            removed = await uow.external_identities.remove_for_user(actor.id)
            await uow.commit()
        return removed

    async def links(self, actor: Actor) -> list[ExternalIdentity]:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            return await uow.external_identities.list_for(actor.id)

    async def _take_groups(self, uow: UnitOfWork, user: User, identity: OidcIdentity) -> User:
        """`user` with the roles the provider's groups give (`ProviderGroups`), as stored."""
        groups = self._groups
        if groups is None:
            return user
        id = user.id
        if identity.groups is None:
            log.info(
                "identity provider's groups unread; roles unchanged",
                extra={"user_id": str(id), "claim": groups.claim},
            )
            return user
        if user.deleted:
            return user
        named = {name_key(group) for group in identity.groups}
        roles = frozenset(
            role.id for role in await uow.roles.list_all() if name_key(role.name) in named
        )
        role = user.role
        if groups.admin_group is not None:
            role = Role.ADMIN if name_key(groups.admin_group) in named else Role.USER
        if user.is_active_admin and role is not Role.ADMIN:
            try:
                await keep_an_admin(uow, user)
            except ConflictError:
                log.warning(
                    "the last active admin stays an admin despite their groups",
                    extra={"user_id": str(id)},
                )
                role = Role.ADMIN
        if (role, roles) == (user.role, user.roles):
            return user
        user.role, user.roles = role, roles
        await uow.users.update(user)
        log.info(
            "roles from the identity provider",
            extra={
                "user_id": str(id),
                "role": role.value,
                "roles": sorted(str(item) for item in roles),
            },
        )
        return await uow.users.get(id)

    async def _begin(self, flow: _Flow) -> OidcStart:
        url = await self._provider.authorization_url(
            state=flow.state, nonce=flow.nonce, code_verifier=flow.code_verifier
        )
        return OidcStart(url=url, flow=self._seal(flow))

    def _seal(self, flow: _Flow) -> str:
        data = json.dumps(
            {
                "state": flow.state,
                "nonce": flow.nonce,
                "verifier": flow.code_verifier,
                "redirect_to": flow.redirect_to,
                "link_user": None if flow.link_user is None else str(flow.link_user),
                "started_at": flow.started_at.isoformat(),
            }
        ).encode()
        sealed = self._cipher.encrypt(data, context=_FLOW_CONTEXT)
        return base64url(sealed)

    def _open(self, sealed: str | None) -> _Flow:
        expired = AuthenticationError(because(ReasonCode.OIDC_MISMATCH))
        if not sealed:
            raise expired
        try:
            raw = from_base64url(sealed)
            data = json.loads(self._cipher.decrypt(raw, context=_FLOW_CONTEXT))
            flow = _Flow(
                state=data["state"],
                nonce=data["nonce"],
                code_verifier=data["verifier"],
                redirect_to=safe_redirect(data["redirect_to"]),
                link_user=None if data["link_user"] is None else UserId(_uuid(data["link_user"])),
                started_at=datetime.fromisoformat(data["started_at"]),
            )
        except DecryptionError, ValueError, KeyError, TypeError:
            raise expired from None
        if not (flow.started_at <= self._clock.now() < flow.started_at + FLOW_LIFETIME):
            raise expired
        return flow


def _new_flow(redirect_to: str, link_user: UserId | None, now: datetime) -> _Flow:
    return _Flow(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(48),  # 64 characters, RFC 7636: 43 to 128
        redirect_to=redirect_to,
        link_user=link_user,
        started_at=now,
    )


def _uuid(value: str) -> UUID:
    return UUID(value)
