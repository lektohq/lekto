"""`/auth`: signing in and out, the caller's account, TOTP, API tokens, OpenID Connect
(`.knowledge/architecture/lekto-reasons-rest.md`)."""

from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from lekto import __version__
from lekto.adapters.inbound.rest.auth import (
    ANY,
    PROTECTED,
    Authenticated,
    MarkedRoute,
    SessionPrincipal,
    clear_flow_cookie,
    clear_session_cookie,
    client_address,
    flow_cookie_name,
    known_devices,
    optional_session,
    right,
    session_cookie_name,
    set_device_cookie,
    set_flow_cookie,
    set_session_cookie,
)
from lekto.adapters.inbound.rest.context import ApiContext, Context, Oidc
from lekto.adapters.inbound.rest.params import SESSION_ONLY_NOTE
from lekto.adapters.inbound.rest.paths import OIDC_CALLBACK_PATH, PREFIX
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.account import (
    AuthorizationUrl,
    CodeIn,
    LinkOut,
    LoginRequest,
    Me,
    OidcFailure,
    OidcInfo,
    OidcLinkBegin,
    PasswordChange,
    PreferencesBody,
    RecoveryCodes,
    Removed,
    SessionOut,
    SessionsEnded,
    TokenCreate,
    TokenCreated,
    TokenOut,
    TotpBegin,
    TotpSetupOut,
    UserOut,
)
from lekto.adapters.inbound.rest.schemas.profiles import PERSON_NOTE, ProfileOut, ProfilePatch
from lekto.adapters.inbound.rest.ui import UI_PREFIX
from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.core.domain.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    IdentityProviderError,
    UnsupportedMediaTypeError,
)
from lekto.core.domain.identity import TokenScope, csrf_token
from lekto.core.domain.ids import ApiTokenId
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.validation import MAX_URL_LENGTH, to_utc
from lekto.core.services.auth import Principal, SignedIn

MAX_OIDC_CODE = 2000
"""Characters of the code a provider hands back after signing in (`code`)."""
MAX_OIDC_STATE = 200
"""Characters of the state Lekto sent the provider (`state`)."""
MAX_OIDC_ERROR = 200
"""Characters of the error code a provider sends instead (`error`)."""

public = APIRouter(route_class=MarkedRoute, prefix="/auth", tags=["auth"])
router = APIRouter(route_class=MarkedRoute, prefix="/auth", tags=["auth"], dependencies=PROTECTED)


def _session_out(signed_in: SignedIn) -> SessionOut:
    return SessionOut(
        user=UserOut.of(signed_in.user),
        method=signed_in.session.method,
        expires_at=signed_in.session.expires_at,
        csrf_token=signed_in.csrf_token,
    )


async def _json_body(request: Request) -> None:
    """Refuses a sign-in whose body is not JSON (415)."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise UnsupportedMediaTypeError(because(ReasonCode.SIGN_IN_AS_JSON))


# --- password sign-in ---------------------------------------------------------------------------

_UNREADABLE = (
    "A code cannot be checked once `LEKTO_SECRET_KEY` changed: 409 `totp_secret_unreadable`; "
)
UNREADABLE_NOTE = _UNREADABLE + "a recovery code still counts."
UNREADABLE_SETUP_NOTE = _UNREADABLE + "begin the setup again (`POST /auth/totp`)."
LOGIN_MAX_BODY = 8 * 1024
"""Bytes of a sign-in's body: a username, a password and a code, each bounded, even with every
character escaped."""


@public.post(
    "/login",
    summary="Sign in with username and password",
    description=(
        "Starts a session: the cookie is HTTP-only, `SameSite=Lax` and, in production, "
        "`Secure`. With TOTP on, a correct password without `code` (or `recovery_code`) "
        "answers 401 with `second_factor_required: true`. A session this browser had ends. "
        "Failed attempts are counted per account and per address; too many answer 429 with "
        "`Retry-After`. A browser that signed in here before is a known device of the account "
        "(cookie `__Secure-lekto_device`, HTTP-only, sent only to this address; `lekto_device` "
        "without `Secure` cookies): its attempts count apart from the account's; failures from "
        "elsewhere do not lock it out. " + UNREADABLE_NOTE
    ),
    response_model=SessionOut,
    responses={
        200: {
            "headers": {
                "Set-Cookie": {"description": "The session cookie and the known device's cookie."}
            }
        },
        **problem_responses(401, 409, 415, 422, 429),
    },
    dependencies=[Depends(_json_body)],
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    context: Context,
    previous: Annotated[Principal | None, Depends(optional_session)],
) -> SessionOut:
    signed_in = await context.services.auth.login(
        body.username,
        body.password.get_secret_value(),
        code=body.code or None,
        recovery_code=body.recovery_code or None,
        source=client_address(request),
        devices=known_devices(request, context),
    )
    if previous is not None and previous.session is not None:
        await context.services.auth.logout(previous.session.id)  # the browser's former session
    set_session_cookie(response, context, signed_in)
    set_device_cookie(response, context, signed_in)
    return _session_out(signed_in)


@router.post(
    "/logout",
    status_code=204,
    summary="Sign out",
    description="Ends the session and removes its cookie." + SESSION_ONLY_NOTE,
    responses=problem_responses(401, 403),
)
async def logout(principal: SessionPrincipal, response: Response, context: Context) -> None:
    assert principal.session is not None
    await context.services.auth.logout(principal.session.id)
    clear_session_cookie(response, context)


@router.get(
    "/me",
    openapi_extra=right(ANY),
    summary="The caller",
    description="Who is signed in and how; with a session also its CSRF token; the version of "
    "Lekto.",
    response_model=Me,
    responses=problem_responses(401),
)
async def me(principal: Authenticated, request: Request, context: Context) -> Me:
    account = await context.services.users.own_account(principal.actor)
    session, token = principal.session, principal.api_token
    cookie = request.cookies.get(session_cookie_name(context)) if session else None
    return Me(
        user=UserOut.of(principal.user, roles_from_provider=account.roles_from_provider),
        authenticated_with="session" if session else "token",
        csrf_token=csrf_token(cookie) if cookie else None,
        session_expires_at=session.expires_at if session else None,
        token_scope=(
            TokenScope.matching(token.rights, held=principal.user.held) if token else None
        ),
        rights=sorted(right for right in TokenRight if principal.may(right)),
        has_password=account.has_password,
        totp_enabled=account.totp_enabled,
        linked_accounts=[LinkOut.of(link) for link in account.external_identities],
        lekto_version=__version__,
        api_version=API_VERSION,
        instance_id=await context.services.users.instance_id(principal.actor),
        currency=context.currency,
        shortcut_url=context.shortcut_url,
        preferences=PreferencesBody.of(principal.user),
    )


@router.put(
    "/me/preferences",
    summary="Change the own preferences",
    description="The caller's preferences of the web UI; `GET /auth/me` names them."
    + SESSION_ONLY_NOTE,
    response_model=PreferencesBody,
    responses=problem_responses(401, 403, 422),
)
async def change_own_preferences(
    body: PreferencesBody, principal: SessionPrincipal, context: Context
) -> PreferencesBody:
    user = await context.services.users.set_preferences(
        principal.actor, character_keys=body.character_keys
    )
    return PreferencesBody.of(user)


@router.get(
    "/me/profile",
    summary="The own profile",
    description="The caller's display name and private profile." + PERSON_NOTE + SESSION_ONLY_NOTE,
    response_model=ProfileOut,
    responses=problem_responses(401, 403),
)
async def own_profile(principal: SessionPrincipal, context: Context) -> ProfileOut:
    return ProfileOut.of(await context.services.profiles.get(principal.actor, principal.id))


@router.patch(
    "/me/profile",
    summary="Change the own profile",
    description=(
        "Display name, aliases, birth date, e-mail, identifiers and the numbers at contacts; "
        "what is given changes." + PERSON_NOTE + SESSION_ONLY_NOTE
    ),
    response_model=ProfileOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_own_profile(
    body: ProfilePatch, principal: SessionPrincipal, context: Context
) -> ProfileOut:
    changed = await context.services.profiles.update(principal.actor, principal.id, body.changes())
    return ProfileOut.of(changed)


@router.post(
    "/password",
    summary="Change the own password",
    description=(
        "Ends all sessions and starts a new one for the caller (new cookie and CSRF token). "
        "The caller's known devices are forgotten; this browser is known again by a new "
        "device cookie. API tokens stay unless `revoke_tokens`." + SESSION_ONLY_NOTE
    ),
    response_model=SessionOut,
    responses=problem_responses(401, 403, 422, 429),
)
async def change_password(
    body: PasswordChange,
    principal: SessionPrincipal,
    request: Request,
    response: Response,
    context: Context,
) -> SessionOut:
    assert principal.session is not None
    signed_in = await context.services.auth.change_password(
        principal.actor,
        body.current_password.get_secret_value(),
        body.new_password.get_secret_value(),
        session=principal.session.id,
        revoke_tokens=body.revoke_tokens,
        devices=known_devices(request, context),
    )
    assert signed_in is not None
    set_session_cookie(response, context, signed_in)
    set_device_cookie(response, context, signed_in)
    return _session_out(signed_in)


@router.delete(
    "/sessions",
    summary="End all other sessions",
    description="Signs out every other browser of the caller." + SESSION_ONLY_NOTE,
    response_model=SessionsEnded,
    responses=problem_responses(401, 403),
)
async def end_other_sessions(principal: SessionPrincipal, context: Context) -> SessionsEnded:
    assert principal.session is not None
    ended = await context.services.auth.end_other_sessions(
        principal.actor, keep=principal.session.id
    )
    return SessionsEnded(ended=ended)


# --- TOTP ---------------------------------------------------------------------------------------


@router.post(
    "/totp",
    status_code=201,
    summary="Start setting up TOTP",
    description=(
        "A new secret for the authenticator app, shown only now. TOTP is on once a code "
        "confirms it (`POST /auth/totp/confirm`). Needs the caller's password (403 "
        "`wrong_password`, counted as a failed sign-in); 409 `totp_needs_password` for an "
        "account without one." + SESSION_ONLY_NOTE
    ),
    response_model=TotpSetupOut,
    responses=problem_responses(401, 403, 409, 422, 429),
)
async def begin_totp(
    body: TotpBegin, principal: SessionPrincipal, context: Context
) -> TotpSetupOut:
    setup = await context.services.auth.begin_totp(
        principal.actor, body.password.get_secret_value()
    )
    return TotpSetupOut(secret=setup.secret, otpauth_uri=setup.uri)


@router.post(
    "/totp/confirm",
    summary="Turn TOTP on",
    description="With a code from the authenticator; returns recovery codes, shown only now. "
    + UNREADABLE_SETUP_NOTE
    + SESSION_ONLY_NOTE,
    response_model=RecoveryCodes,
    responses=problem_responses(401, 403, 409, 422),
)
async def confirm_totp(
    body: CodeIn, principal: SessionPrincipal, context: Context
) -> RecoveryCodes:
    return RecoveryCodes(
        recovery_codes=await context.services.auth.confirm_totp(principal.actor, body.code)
    )


@router.post(
    "/totp/disable",
    status_code=204,
    summary="Turn TOTP off",
    description="Needs a current code or a recovery code. " + UNREADABLE_NOTE + SESSION_ONLY_NOTE,
    responses=problem_responses(401, 403, 409, 422, 429),
)
async def disable_totp(body: CodeIn, principal: SessionPrincipal, context: Context) -> None:
    await context.services.auth.disable_totp(principal.actor, body.code)


@router.post(
    "/totp/recovery-codes",
    summary="New recovery codes",
    description="Replaces the old ones; needs a current code or a recovery code. "
    + UNREADABLE_NOTE
    + SESSION_ONLY_NOTE,
    response_model=RecoveryCodes,
    responses=problem_responses(401, 403, 409, 422, 429),
)
async def renew_recovery_codes(
    body: CodeIn, principal: SessionPrincipal, context: Context
) -> RecoveryCodes:
    codes = await context.services.auth.renew_recovery_codes(principal.actor, body.code)
    return RecoveryCodes(recovery_codes=codes)


# --- API tokens ---------------------------------------------------------------------------------


@router.get(
    "/tokens",
    summary="The caller's API tokens",
    description="Without the tokens themselves." + SESSION_ONLY_NOTE,
    response_model=list[TokenOut],
    responses=problem_responses(401, 403),
)
async def list_tokens(principal: SessionPrincipal, context: Context) -> list[TokenOut]:
    held = principal.user.held
    tokens = await context.services.auth.list_api_tokens(principal.actor)
    return [TokenOut.of(token, held=held) for token in tokens]


@router.post(
    "/tokens",
    status_code=201,
    summary="Create an API token",
    description=(
        "With the rights of a preset (`scope`) or chosen one by one (`rights`); each operation "
        "names the right it needs (`x-right`). `read` allows reading only; `read_write` "
        "everything the caller may do, except managing the own sign-in; `upload` only "
        "uploading. `read` and `read_write` carry the rights the caller holds beyond the areas: "
        "an admin's every admin right and every right of a role, another user's those their "
        "roles give. 422 without rights, for admin rights of a user who is no admin "
        "(`token_admin_rights`) and for a right of a role the caller does not hold "
        "(`token_right_not_held`). A token can never do more than its user can now. The token "
        "is shown only now." + SESSION_ONLY_NOTE
    ),
    response_model=TokenCreated,
    responses=problem_responses(401, 403, 422),
)
async def create_token(
    body: TokenCreate, principal: SessionPrincipal, context: Context
) -> TokenCreated:
    token, value = await context.services.auth.create_api_token(
        principal.actor,
        body.name,
        body.chosen(),
        expires_at=None if body.expires_at is None else to_utc(body.expires_at, "expires_at"),
    )
    return TokenCreated.of(token, held=principal.user.held, token=value)


@router.delete(
    "/tokens/{id}",
    status_code=204,
    summary="Revoke an API token",
    description="Also deletes the webhooks created through it." + SESSION_ONLY_NOTE,
    responses=problem_responses(401, 403, 404, 422),
)
async def revoke_token(id: UUID, principal: SessionPrincipal, context: Context) -> None:
    await context.services.auth.revoke_api_token(principal.actor, ApiTokenId(id))


# --- OpenID Connect -----------------------------------------------------------------------------


Next = Annotated[
    str | None,
    Query(max_length=MAX_URL_LENGTH, description="Where to go afterwards: a path on this site."),
]


@public.get(
    "/oidc",
    summary="Sign-in through an identity provider",
    description="Whether OpenID Connect is configured, and the provider's name.",
    response_model=OidcInfo,
    responses=problem_responses(),
)
async def oidc_info(context: Context) -> OidcInfo:
    oidc = context.services.oidc
    return OidcInfo(enabled=oidc is not None, display_name=oidc.display_name if oidc else None)


@public.get(
    "/oidc/login",
    status_code=302,
    summary="Sign in through the identity provider",
    description="Redirects the browser to the provider (Authorization Code Flow with PKCE).",
    response_class=RedirectResponse,
    responses={
        302: {"description": "To the identity provider; sets a short-lived cookie."},
        **problem_responses(404, 422, 502),
    },
)
async def oidc_login(context: Context, oidc: Oidc, next: Next = None) -> RedirectResponse:
    start = await oidc.begin(next)
    response = RedirectResponse(start.url, status_code=302)
    set_flow_cookie(response, context, start.flow)
    return response


@public.get(
    OIDC_CALLBACK_PATH.removeprefix(PREFIX + public.prefix),
    status_code=303,
    summary="Return from the identity provider",
    description=(
        "The provider sends the browser here. Signs in (new session cookie; a session the "
        "browser had ends) or completes a link, then redirects to the path given at the start. "
        "If that fails, the browser goes to the web UI instead: `/ui/login?error=<code>` (while "
        f"linking: `/ui/settings?error=<code>`) with `{OidcFailure.DENIED}` (the provider did not "
        f"sign the user in), `{OidcFailure.FAILED}` (the flow expired or does not match, no "
        "account is linked to this sign-in, or none can be made of it), "
        f"`{OidcFailure.CONFLICT}` (the provider's account is linked to another user) or "
        f"`{OidcFailure.PROVIDER}` (the provider cannot be reached or answered wrongly); the codes "
        "stand in the document's `x-oidc-errors`."
    ),
    response_class=RedirectResponse,
    responses={
        303: {"description": "To the path given at the start, or to the web UI on a failure."},
        **problem_responses(404, 422),
    },
)
async def oidc_callback(
    request: Request,
    context: Context,
    oidc: Oidc,
    caller: Annotated[Principal | None, Depends(optional_session)],
    code: Annotated[str | None, Query(max_length=MAX_OIDC_CODE)] = None,
    state: Annotated[str | None, Query(max_length=MAX_OIDC_STATE)] = None,
    error: Annotated[str | None, Query(max_length=MAX_OIDC_ERROR)] = None,
) -> RedirectResponse:
    # The browser lands on a page of the web UI, not on a problem document: a failure comes back
    # as a code in the page's address (`/ui/login?error=<code>`, or the settings while linking).
    failed = f"{UI_PREFIX}/settings" if caller is not None else f"{UI_PREFIX}/login"
    if error is not None or code is None or state is None:
        return _oidc_failure(failed, OidcFailure.DENIED, context)
    try:
        outcome = await oidc.complete(
            request.cookies.get(flow_cookie_name(context)),
            state=state,
            code=code,
            caller=None if caller is None else caller.id,
            current_session=None if caller is None or caller.session is None else caller.session.id,
        )
    except AuthenticationError:
        return _oidc_failure(failed, OidcFailure.FAILED, context)
    except ConflictError:
        return _oidc_failure(failed, OidcFailure.CONFLICT, context)
    except IdentityProviderError:
        return _oidc_failure(failed, OidcFailure.PROVIDER, context)
    except DomainError:
        # Any other refusal, such as a user name of the provider Lekto refuses for an account
        # it creates: the browser goes back as well, not to a problem document.
        return _oidc_failure(failed, OidcFailure.FAILED, context)
    response = RedirectResponse(outcome.redirect_to, status_code=303)
    clear_flow_cookie(response, context)
    if outcome.signed_in is not None:
        set_session_cookie(response, context, outcome.signed_in)
    return response


def _oidc_failure(path: str, code: OidcFailure, context: ApiContext) -> RedirectResponse:
    """Back to the web UI with the reason, and the flow's cookie gone."""
    response = RedirectResponse(f"{path}?{urlencode({'error': code})}", status_code=303)
    clear_flow_cookie(response, context)
    return response


@router.post(
    "/oidc/link",
    summary="Link the own account to the identity provider",
    description=(
        "Returns where to send the browser and sets a short-lived cookie; the callback links "
        "the provider's account to the caller, who must still be signed in there. Needs the "
        "caller's password (403 `wrong_password`, counted as a failed sign-in); 409 "
        "`oidc_password_first` for an account without one, which signs in through the provider "
        "and is linked already." + SESSION_ONLY_NOTE
    ),
    response_model=AuthorizationUrl,
    responses=problem_responses(401, 403, 404, 409, 422, 429, 502),
)
async def oidc_link(
    body: OidcLinkBegin,
    principal: SessionPrincipal,
    response: Response,
    context: Context,
    oidc: Oidc,
    next: Next = None,
) -> AuthorizationUrl:
    start = await oidc.begin_link(principal.actor, body.password.get_secret_value(), next)
    set_flow_cookie(response, context, start.flow)
    return AuthorizationUrl(authorization_url=start.url)


@router.delete(
    "/oidc/link",
    summary="Remove the own links to the identity provider",
    description="Only for an account with a password (409 `oidc_password_first`)."
    + SESSION_ONLY_NOTE,
    response_model=Removed,
    responses=problem_responses(401, 403, 404, 409),
)
async def oidc_unlink(principal: SessionPrincipal, oidc: Oidc) -> Removed:
    return Removed(removed=await oidc.unlink(principal.actor))
