"""Signing in and the caller's own account: password, TOTP, sessions and API tokens.

Sign-in (`login`):
- Unknown and deactivated users are checked against a dummy hash: all failures take the same
  time and give the same answer.
- Failures are counted per account (also for unknown names) and per source address. Each
  attempt is counted atomically before it is checked, as if it fails, and taken back if it
  does not fail: attempts that arrive together cannot pass the throttle at once. While the
  account is blocked, every attempt is refused with TooManyAttemptsError before anything is
  checked (also a correct password). While the source is blocked, the attempt is still
  checked: a correct sign-in succeeds and counts nothing, a wrong one is refused with
  TooManyAttemptsError instead of AuthenticationError and does not count for the source again.
- A browser that signed in with the password before keeps a known device's token (`devices`).
  Its attempts as that user count under the device instead of the account, by the same rule.
- With TOTP on, a correct password without a code raises SecondFactorRequiredError; the caller
  sends password and code (or a recovery code) again. A wrong code counts as a failure, one that
  cannot be checked (the secret does not open with the key) too.
- Success starts a new session (never reuses one) and clears the failures of the account, or of
  the known device the attempt counted under. It makes the browser a known device of the user,
  or keeps it one for another `KNOWN_DEVICE_LIFETIME`. A password hash made with older
  parameters is replaced.

Sessions end after the idle time or the maximum age, at sign-out, and when the password
changes (except the caller's own, which is renewed). API tokens survive a password change
unless the caller asks to revoke them. Deactivated users are rejected however they come.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-auth.md`.
"""

import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from lekto.core.domain.errors import (
    AuthenticationError,
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    SecondFactorRequiredError,
    TooManyAttemptsError,
    ValidationError,
)
from lekto.core.domain.identity import (
    ACCOUNT_THROTTLE,
    KNOWN_DEVICE_LIFETIME,
    KNOWN_DEVICES_PER_BROWSER,
    KNOWN_DEVICES_PER_USER,
    SOURCE_THROTTLE,
    ApiToken,
    Credential,
    KnownDevice,
    LoginMethod,
    Session,
    ThrottleRule,
    TokenScope,
    TotpSetting,
    ViaToken,
    account_key,
    check_new_password,
    check_token_rights,
    csrf_token,
    device_key,
    hash_token,
    new_recovery_codes,
    normalize_password,
    normalize_recovery_code,
    source_key,
)
from lekto.core.domain.ids import ApiTokenId, SessionId, UserId
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import AREA_RIGHTS, READ_RIGHTS, Actor, TokenRight, holds
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, PasswordHasher, SecretCipher, Totp
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import load_actor
from lekto.core.services.webhooks.management import remove_made_through

log = logging.getLogger(__name__)

TOTP_ISSUER = "Lekto"


@dataclass(frozen=True, kw_only=True)
class SessionPolicy:
    """`idle` and `max_age` have no defaults here: the composition sets them from the
    settings."""

    idle: timedelta
    max_age: timedelta
    # Last use is written at most this often, not on every request.
    touch_interval: timedelta = timedelta(minutes=1)


@dataclass(frozen=True)
class _Known:
    """The valid known devices a browser holds (token and device, in its order), and the one of
    the user who signs in."""

    held: tuple[tuple[str, KnownDevice], ...]
    own: tuple[str, KnownDevice] | None


@dataclass(frozen=True)
class SignedIn:
    """A new session. `token` goes to the client (cookie) and is not stored; so do `devices`
    after a sign-in with the password: the tokens of the known devices the browser keeps, its
    own for this user last."""

    user: User
    session: Session
    token: str
    devices: tuple[str, ...] = ()

    @property
    def csrf_token(self) -> str:
        return csrf_token(self.token)


@dataclass(frozen=True)
class Principal:
    """An authenticated caller: through a session or an API token."""

    user: User
    session: Session | None = None
    api_token: ApiToken | None = None

    @property
    def id(self) -> UserId:
        return self.user.id

    @property
    def rights(self) -> frozenset[TokenRight] | None:
        """The rights the caller acts with: their token's; None in a session (every right)."""
        return None if self.api_token is None else self.api_token.rights

    @property
    def actor(self) -> Actor:
        """The caller as the services take them, with the rights they act with."""
        return Actor(self.user.id, self.rights)

    def may(self, right: TokenRight) -> bool:
        """Whether the caller's rights include `right` (a right of a role or an admin right
        also needs the user to hold it now, `User.may`)."""
        return holds(self.rights, right) and self.user.may(right)

    def lacks(self, right: TokenRight, *, reads: bool) -> Reason:
        """Why the caller's token does not do what needs `right`, which it does not carry; a
        token whose rights only read is told so, unless what is asked for only `reads` too."""
        areas = (self.rights or frozenset()) & AREA_RIGHTS
        if not reads and areas <= READ_RIGHTS:
            return because(ReasonCode.READ_ONLY_TOKEN)
        return because(ReasonCode.TOKEN_LACKS_RIGHT, right=right.value)

    @property
    def only_uploads(self) -> bool:
        """Whether the caller's token may do nothing but upload documents."""
        return self.rights is not None and self.rights <= {TokenRight.DOCUMENTS_UPLOAD}

    @property
    def via(self) -> ViaToken | None:
        """The token the caller acts through, for what records their decisions; None in a
        session."""
        return ViaToken.of(self.api_token)


@dataclass(frozen=True)
class TotpSetup:
    """Shown once while setting up TOTP: the secret for manual entry and as `otpauth://` URI."""

    secret: str
    uri: str


class AuthService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        *,
        hasher: PasswordHasher,
        cipher: SecretCipher,
        totp: Totp,
        sessions: SessionPolicy,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._hasher = hasher
        self._cipher = cipher
        self._totp = totp
        self._policy = sessions
        self._dummy_hash: str | None = None

    @property
    def session_policy(self) -> SessionPolicy:
        return self._policy

    # --- sign-in --------------------------------------------------------------------------------

    async def login(
        self,
        username: str,
        password: str,
        *,
        code: str | None = None,
        recovery_code: str | None = None,
        source: str | None = None,
        devices: Sequence[str] = (),
    ) -> SignedIn:
        """Sign in with password and, if the account has TOTP, a code or a recovery code.
        `devices`: the tokens of known devices the browser keeps (`SignedIn.devices`)."""
        now = self._clock.now()
        known = await self._known_devices(username, devices, now)
        own = None if known.own is None else known.own[1]
        reserved, source_blocked = await self._reserve(_throttles(username, source, own), now)

        async with self._uow() as uow:
            user = await uow.users.find_by_username(username)
            credential = None if user is None else await uow.credentials.find(user.id)
        stored = None if credential is None else credential.password_hash
        valid = await self._hasher.verify(
            stored or await self._dummy(), normalize_password(password)
        )
        if user is None or credential is None or stored is None or not valid or not user.active:
            _log_failure(None if user is None else user.id, source)
            if source_blocked is not None:
                raise TooManyAttemptsError(source_blocked)
            raise AuthenticationError(because(ReasonCode.INVALID_CREDENTIALS))

        if credential.totp_enabled and not code and not recovery_code:
            async with self._uow() as uow:
                await _release(uow, reserved)  # no failure: the code is still to come
                await uow.commit()
            raise SecondFactorRequiredError(because(ReasonCode.SECOND_FACTOR_REQUIRED))
        new_hash = None
        if self._hasher.needs_rehash(stored):
            new_hash = await self._hasher.hash(normalize_password(password))
        return await self._complete_login(
            user.id,
            reserved,
            now,
            verified=stored,
            code=code,
            recovery_code=recovery_code,
            new_hash=new_hash,
            source_blocked=source_blocked,
            source=source,
            known=known,
        )

    async def _known_devices(self, username: str, tokens: Sequence[str], now: datetime) -> _Known:
        """The valid known devices among the browser's tokens (the last few only), and the one
        of the user named `username`, if any."""
        held: list[tuple[str, KnownDevice]] = []
        async with self._uow() as uow:
            user = await uow.users.find_by_username(username)
            for token in dict.fromkeys(tokens[-KNOWN_DEVICES_PER_BROWSER:]):
                device = await uow.known_devices.find_by_token(hash_token(token))
                if device is not None and device.is_valid(now):
                    held.append((token, device))
        own = next((each for each in held if user is not None and each[1].user_id == user.id), None)
        return _Known(held=tuple(held), own=own)

    async def _complete_login(
        self,
        user_id: UserId,
        reserved: Sequence[tuple[str, ThrottleRule]],
        now: datetime,
        *,
        verified: str,
        code: str | None,
        recovery_code: str | None,
        new_hash: str | None,
        source_blocked: timedelta | None,
        source: str | None,
        known: _Known,
    ) -> SignedIn:
        async with self._uow() as uow:
            user = await uow.users.get(user_id)
            credential = await uow.credentials.get(user_id)
            if credential.password_hash != verified or not user.active:
                # Reset, changed or deactivated while the password was checked.
                raise AuthenticationError(because(ReasonCode.INVALID_CREDENTIALS))
            valid = not credential.totp_enabled or self._second_factor(
                credential, code, recovery_code, now
            )
            if valid:
                if new_hash is not None:
                    credential.password_hash = new_hash
                await uow.credentials.update(credential)
                signed_in = await self._start_session(uow, user, LoginMethod.PASSWORD, now)
                signed_in = replace(signed_in, devices=await _keep_known(uow, user, known, now))
                first, *others = reserved
                await uow.login_failures.remove(first[0])  # clears the account or the device
                await _release(uow, others)
                await uow.commit()
        if not valid:
            _log_failure(user_id, source)
            if source_blocked is not None:
                raise TooManyAttemptsError(source_blocked)
            raise AuthenticationError(because(ReasonCode.INVALID_ONE_TIME_CODE))
        log.info("signed in", extra={"user_id": str(user.id), "method": "password"})
        return signed_in

    async def start_session(self, uow: UnitOfWork, user: User, method: LoginMethod) -> SignedIn:
        """A session for `user`, authenticated elsewhere (identity provider) and allowed to sign
        in (`may_sign_in`), in the caller's unit of work, which commits it."""
        return await self._start_session(uow, user, method, self._clock.now())

    async def logout(self, session: SessionId) -> None:
        async with self._uow() as uow:
            await uow.sessions.remove(session)
            await uow.commit()

    # --- authenticating requests ----------------------------------------------------------------

    async def authenticate_session(self, token: str) -> Principal:
        """The caller behind a session token; AuthenticationError if it is unknown, expired,
        idle for too long, or the user is deactivated."""
        now = self._clock.now()
        async with self._uow() as uow:
            session = await uow.sessions.find_by_token(hash_token(token))
            if session is None:
                raise AuthenticationError(because(ReasonCode.AUTHENTICATION_REQUIRED))
            user = await uow.users.find(session.user_id)
            if not session.is_valid(now, self._policy.idle):
                await uow.sessions.remove(session.id)
                await uow.commit()
                raise AuthenticationError(because(ReasonCode.SESSION_EXPIRED))
            if user is None or not user.active:
                raise AuthenticationError(because(ReasonCode.AUTHENTICATION_REQUIRED))
            if now - session.last_seen_at >= self._policy.touch_interval:
                await uow.sessions.touch(session.id, now)
                await _commit_quietly(uow)
        return Principal(user=user, session=session)

    async def authenticate_token(self, token: str) -> Principal:
        """The caller behind an API token; AuthenticationError if it is unknown, expired,
        revoked, or the user is deactivated."""
        now = self._clock.now()
        async with self._uow() as uow:
            api_token = await uow.api_tokens.find_by_token(hash_token(token))
            if api_token is None or not api_token.is_valid(now):
                raise AuthenticationError(because(ReasonCode.TOKEN_INVALID))
            user = await uow.users.find(api_token.user_id)
            if user is None or not user.active:
                raise AuthenticationError(because(ReasonCode.TOKEN_INVALID))
            last = api_token.last_used_at
            if last is None or now - last >= self._policy.touch_interval:
                await uow.api_tokens.touch(api_token.id, now)
                await _commit_quietly(uow)
        return Principal(user=user, api_token=api_token)

    # --- own password ---------------------------------------------------------------------------

    async def change_password(
        self,
        actor: Actor,
        current: str,
        new: str,
        *,
        session: SessionId | None = None,
        revoke_tokens: bool = False,
        devices: Sequence[str] = (),
    ) -> SignedIn | None:
        """Change the caller's password. All sessions end; if the caller uses `session`, it is
        replaced by a new one, which is returned. API tokens stay unless `revoke_tokens`. The
        user's known devices go; the browser of `session` (`devices`: the tokens it keeps) is
        known again, by a new token (`SignedIn.devices`)."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            credential = await uow.credentials.find(actor.id)
        new_password = check_new_password(new, user.username)  # before anything is counted
        stored = None if credential is None else credential.password_hash
        reserved = await self._check_current(user, stored, current, now)
        new_hash = await self._hasher.hash(new_password)
        known = await self._known_devices(user.username, devices, now)

        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            credential = await uow.credentials.get(actor.id)
            if credential.password_hash != stored:
                await _release(uow, reserved)  # the current password was right
                await uow.commit()
                raise ConcurrencyError("the password was changed meanwhile")
            await _release(uow, reserved)
            await set_password(
                uow, actor.id, credential, new_hash, now, revoke_tokens=revoke_tokens
            )
            signed_in = None
            if session is not None:
                signed_in = await self._start_session(uow, user, LoginMethod.PASSWORD, now)
                kept = await _keep_known(uow, user, replace(known, own=None), now)
                signed_in = replace(signed_in, devices=kept)
            await uow.commit()
        log.info(
            "password changed", extra={"user_id": str(actor.id), "tokens_revoked": revoke_tokens}
        )
        return signed_in

    async def end_other_sessions(self, actor: Actor, *, keep: SessionId | None) -> int:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            ended = await uow.sessions.remove_for_user(actor.id, keep=keep)
            await uow.commit()
        return ended

    # --- TOTP -----------------------------------------------------------------------------------

    async def begin_totp(self, actor: Actor, password: str) -> TotpSetup:
        """Start setting up TOTP with a new secret; it takes effect when a code confirms it.
        Replaces a setup that was not confirmed. Needs the caller's `password` too; a wrong one
        counts as a failed sign-in, PermissionDeniedError. ConflictError if TOTP is on already,
        and for an account without a password."""
        user = await self.confirm_password(
            actor, password, without=because(ReasonCode.TOTP_NEEDS_PASSWORD)
        )
        async with self._uow() as uow:
            credential = await _credential(uow, actor.id)
            if credential.totp_enabled:
                raise ConflictError(because(ReasonCode.TOTP_ALREADY_ON))
            secret = self._totp.new_secret()
            credential.totp = TotpSetting(secret=self._encrypt(actor.id, secret))
            await uow.credentials.update(credential)
            await uow.commit()
        uri = self._totp.provisioning_uri(secret, account=user.username, issuer=TOTP_ISSUER)
        return TotpSetup(secret=secret, uri=uri)

    async def confirm_password(self, actor: Actor, password: str, *, without: Reason) -> User:
        """Check the caller's `password` before a change of how they sign in (a factor, a link
        to an identity provider). A wrong one counts as a failed sign-in, PermissionDeniedError;
        ConflictError with `without` for an account without a password."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            stored = await uow.credentials.find(actor.id)
        if stored is None or stored.password_hash is None:
            raise ConflictError(without)
        reserved = await self._check_current(user, stored.password_hash, password, now)
        async with self._uow() as uow:
            await _release(uow, reserved)
            await uow.commit()
        return user

    async def confirm_totp(self, actor: Actor, code: str) -> list[str]:
        """Turn TOTP on with a code from the authenticator; returns new recovery codes, shown
        only now."""
        now = self._clock.now()
        async with self._uow() as uow:
            await load_actor(uow, actor)
            credential = await _credential(uow, actor.id)
            totp = credential.totp
            if totp is None or totp.confirmed:
                raise ConflictError(because(ReasonCode.NO_TOTP_SETUP))
            step = self._matching_step(credential, code, now)
            if step is None:
                raise ValidationError(because(ReasonCode.CODE_INVALID))
            totp.confirmed, totp.last_step = True, step
            codes = new_recovery_codes()
            credential.recovery_codes = {hash_token(normalize_recovery_code(c)) for c in codes}
            await uow.credentials.update(credential)
            await uow.commit()
        log.info("TOTP turned on", extra={"user_id": str(actor.id)})
        return codes

    async def disable_totp(self, actor: Actor, code: str) -> None:
        """Turn TOTP off; needs a current code or a recovery code."""
        await self._with_second_factor(actor, code, Credential.turn_off_totp)
        log.info("TOTP turned off", extra={"user_id": str(actor.id)})

    async def renew_recovery_codes(self, actor: Actor, code: str) -> list[str]:
        """New recovery codes in place of the old ones; needs a current code or a recovery
        code."""
        codes = new_recovery_codes()

        def renew(credential: Credential) -> None:
            credential.recovery_codes = {hash_token(normalize_recovery_code(c)) for c in codes}

        await self._with_second_factor(actor, code, renew)
        return codes

    async def _with_second_factor(
        self, actor: Actor, code: str, change: Callable[[Credential], None]
    ) -> None:
        now = self._clock.now()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
        reserved, _ = await self._reserve(_throttles(user.username, None), now)
        async with self._uow() as uow:
            await load_actor(uow, actor)
            credential = await _credential(uow, actor.id)
            if not credential.totp_enabled:
                await _release(uow, reserved)
                await uow.commit()
                raise ConflictError(because(ReasonCode.TOTP_OFF))
            valid = self._second_factor(credential, code, code, now)
            if valid:
                change(credential)
                await uow.credentials.update(credential)
                await _release(uow, reserved)
                await uow.commit()
        if not valid:
            _log_failure(actor.id, None)
            raise PermissionDeniedError(because(ReasonCode.CODE_INVALID))

    # --- API tokens -----------------------------------------------------------------------------

    async def create_api_token(
        self,
        actor: Actor,
        name: str,
        rights: TokenScope | frozenset[TokenRight],
        *,
        expires_at: datetime | None = None,
    ) -> tuple[ApiToken, str]:
        """A new token with `rights`, or the rights of a preset for the caller (with the rights
        they hold beyond the areas, `User.held`); the second value is the token itself, shown
        only now. ValidationError for no rights, and for an admin right or a right of a role the
        caller does not hold (`check_token_rights`)."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await load_actor(uow, actor)
            held = user.held if user.active else frozenset()
            chosen = rights.rights(held=held) if isinstance(rights, TokenScope) else rights
            api_token, token = ApiToken.issue(
                user_id=actor.id,
                name=name,
                rights=check_token_rights(chosen, held=held),
                now=now,
                expires_at=expires_at,
            )
            await uow.api_tokens.add(api_token)
            await uow.commit()
        log.info(
            "API token created",
            extra={
                "user_id": str(actor.id),
                "token_id": str(api_token.id),
                "rights": sorted(api_token.rights),
            },
        )
        return api_token, token

    async def list_api_tokens(self, actor: Actor) -> list[ApiToken]:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            return await uow.api_tokens.list_for(actor.id)

    async def revoke_api_token(self, actor: Actor, id: ApiTokenId) -> None:
        async with self._uow() as uow:
            await load_actor(uow, actor)
            api_token = await uow.api_tokens.find(id)
            if api_token is None or api_token.user_id != actor.id:
                raise NotFoundError("API token", id)
            await remove_made_through(uow, [id], self._clock.now())
            await uow.api_tokens.remove(id)
            await uow.commit()
        log.info("API token revoked", extra={"user_id": str(actor.id), "token_id": str(id)})

    # --- helpers --------------------------------------------------------------------------------

    async def _start_session(
        self, uow: UnitOfWork, user: User, method: LoginMethod, now: datetime
    ) -> SignedIn:
        session, token = Session.start(
            user_id=user.id, method=method, now=now, max_age=self._policy.max_age
        )
        await uow.sessions.add(session)
        return SignedIn(user=user, session=session, token=token)

    def _second_factor(
        self, credential: Credential, code: str | None, recovery_code: str | None, now: datetime
    ) -> bool:
        """Whether one of them is valid, which it then no longer is. ConflictError where only
        the secret would tell and it cannot be read (`_matching_step`)."""
        unreadable = None
        if code:
            try:
                step = self._matching_step(credential, code, now)
            except ConflictError as error:
                unreadable = error
            else:
                if step is not None and credential.accept_totp_step(step):
                    return True
        if recovery_code and credential.use_recovery_code(recovery_code):
            return True
        if unreadable is not None:
            raise unreadable
        return False

    def _matching_step(self, credential: Credential, code: str, now: datetime) -> int | None:
        """The time step `code` stands for, None if it is wrong. ConflictError if the secret
        cannot be read: it was encrypted with another `LEKTO_SECRET_KEY`."""
        assert credential.totp is not None
        try:
            secret = self._cipher.decrypt(
                credential.totp.secret, context=credential.user_id.bytes
            ).decode()
        except DecryptionError:
            log.warning(
                "the secret of the second factor cannot be read; was the secret key changed?",
                extra={"user_id": str(credential.user_id)},
            )
            raise ConflictError(because(ReasonCode.TOTP_SECRET_UNREADABLE)) from None
        return self._totp.matching_step(secret, code, now)

    def _encrypt(self, user: UserId, secret: str) -> bytes:
        return self._cipher.encrypt(secret.encode(), context=user.bytes)

    async def _dummy(self) -> str:
        """A hash with the current parameters to verify against when there is no user."""
        if self._dummy_hash is None:
            self._dummy_hash = await self._hasher.hash(secrets.token_urlsafe(16))
        return self._dummy_hash

    async def _check_current(
        self, user: User, stored: str | None, password: str, now: datetime
    ) -> list[tuple[str, ThrottleRule]]:
        """Count an attempt, then check `password` against the `stored` hash; what was counted,
        for the caller to release. A wrong password, and an account without one, stay counted:
        PermissionDeniedError."""
        reserved, _ = await self._reserve(_throttles(user.username, None), now)
        if stored is None or not await self._hasher.verify(stored, normalize_password(password)):
            _log_failure(user.id, None)
            raise PermissionDeniedError(because(ReasonCode.WRONG_PASSWORD))
        return reserved

    async def _reserve(
        self, throttles: Sequence[tuple[str, ThrottleRule]], now: datetime
    ) -> tuple[list[tuple[str, ThrottleRule]], timedelta | None]:
        """Count the attempt before it is checked: under the account or the known device
        (TooManyAttemptsError while it is blocked; nothing is counted then) and under the
        source, if given. Returns what was counted, to be released if the attempt does not
        fail, and how long the source stays blocked (then it is not counted)."""
        (account, rule), *sources = throttles
        async with self._uow() as uow:
            wait = await uow.login_failures.reserve(account, rule, now)
            if wait is not None:
                raise TooManyAttemptsError(wait)
            reserved = [(account, rule)]
            source_blocked = None
            for key, source_rule in sources:
                source_blocked = await uow.login_failures.reserve(key, source_rule, now)
                if source_blocked is None:
                    reserved.append((key, source_rule))
            await uow.commit()
        return reserved, source_blocked


async def set_password(
    uow: UnitOfWork,
    user: UserId,
    credential: Credential | None,
    password_hash: str,
    now: datetime,
    *,
    revoke_tokens: bool,
) -> None:
    """Store the user's password and end what the one before opened, in `uow`: their sessions
    and known devices; with `revoke_tokens` also their API tokens, with what was made through
    them (`remove_made_through`). `credential`: theirs as the caller read it in `uow`, None
    without one; if it changed since, storing fails (ConcurrencyError)."""
    if credential is None:
        await uow.credentials.add(
            Credential(user_id=user, password_hash=password_hash, password_changed_at=now)
        )
    else:
        credential.password_hash = password_hash
        credential.password_changed_at = now
        await uow.credentials.update(credential)
    await uow.sessions.remove_for_user(user)
    await uow.known_devices.remove_for_user(user)
    if revoke_tokens:
        tokens = await uow.api_tokens.list_for(user)
        await remove_made_through(uow, [token.id for token in tokens], now)
        await uow.api_tokens.remove_for_user(user)


def may_sign_in(user: User | None) -> User:
    """`user` if the account may sign in: it is there and active. AuthenticationError
    otherwise (`ACCOUNT_INACTIVE`)."""
    if user is None or not user.active:
        raise AuthenticationError(because(ReasonCode.ACCOUNT_INACTIVE))
    return user


def _throttles(
    username: str, source: str | None, device: KnownDevice | None = None
) -> list[tuple[str, ThrottleRule]]:
    """The account, or the user's known device the attempt comes from, first; then the source."""
    first = account_key(username) if device is None else device_key(device.id)
    throttles = [(first, ACCOUNT_THROTTLE)]
    if source:
        throttles.append((source_key(source), SOURCE_THROTTLE))
    return throttles


async def _keep_known(uow: UnitOfWork, user: User, known: _Known, now: datetime) -> tuple[str, ...]:
    """After a sign-in with the password: the browser stays, or becomes, a known device of
    `user`. Returns the tokens it keeps: the other users' it held, then its own."""
    if known.own is None:
        device, token = KnownDevice.issue(user_id=user.id, now=now)
        await uow.known_devices.add(device)
        await uow.known_devices.keep_newest(user.id, KNOWN_DEVICES_PER_USER)
    else:
        token, device = known.own
        await uow.known_devices.renew(device.id, now + KNOWN_DEVICE_LIFETIME)
    others = [held for held, each in known.held if each.user_id != user.id]
    return (*others, token)[-KNOWN_DEVICES_PER_BROWSER:]


async def _release(uow: UnitOfWork, reserved: Sequence[tuple[str, ThrottleRule]]) -> None:
    for key, rule in reserved:
        await uow.login_failures.release(key, rule)


def _log_failure(user: UserId | None, source: str | None) -> None:
    """Never with the name as typed."""
    who: dict[str, object] = {"account_known": False} if user is None else {"user_id": str(user)}
    log.info("sign-in failed", extra={**who, "source": source})


async def _credential(uow: UnitOfWork, user: UserId) -> Credential:
    credential = await uow.credentials.find(user)
    if credential is None:
        credential = Credential(user_id=user, password_hash=None)
        await uow.credentials.add(credential)
    return credential


async def _commit_quietly(uow: UnitOfWork) -> None:
    """Commit a usage timestamp; a conflict with a concurrent change drops it."""
    try:
        await uow.commit()
    except ConcurrencyError, ConflictError:
        log.debug("usage timestamp not stored")
