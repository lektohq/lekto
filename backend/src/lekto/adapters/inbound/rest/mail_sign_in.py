"""`/mailboxes/oauth`, `/mailboxes/{id}/oauth/sign-in`: signing in for a mailbox at its provider
(OAuth 2.0), with the browser of who manages the intake."""

from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from lekto.adapters.inbound.rest.auth import (
    MAIL_FLOW,
    PROTECTED,
    SYSTEM_AREA,
    CurrentUser,
    SessionPrincipal,
    optional_session,
)
from lekto.adapters.inbound.rest.context import ApiContext, Context
from lekto.adapters.inbound.rest.params import SESSION_ONLY_NOTE, needs
from lekto.adapters.inbound.rest.paths import MAIL_CALLBACK_PATH, PREFIX
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.account import AuthorizationUrl
from lekto.adapters.inbound.rest.schemas.mailboxes import MailOAuthInfo, MailSignInFailure
from lekto.adapters.inbound.rest.ui import UI_PREFIX
from lekto.core.domain.errors import DomainError
from lekto.core.domain.ids import MailboxId
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.mail_oauth import MailOAuthError
from lekto.core.services.auth import Principal

WHO = needs(TokenRight.MANAGE_INTAKE)
MAX_CODE = 8000
"""Characters of an authorization code; Microsoft's have some thousand."""
MAX_STATE = 200
MAX_ERROR = 200
AFTER = f"{UI_PREFIX}/system"
"""The page of the web UI the browser comes back to: the tab of the intake channels."""

# Reached without a session as well: the browser comes back to a page, not to an error.
public = APIRouter(tags=["mailboxes"])
router = APIRouter(
    route_class=SYSTEM_AREA, prefix="/mailboxes", tags=["mailboxes"], dependencies=PROTECTED
)


@router.get(
    "/oauth",
    summary="What signing in to mailboxes with OAuth needs",
    description=(
        "Where a provider sends the browser back after the sign-in: the redirect URI to enter "
        f"there with the client. Null without `LEKTO_PUBLIC_URL`: nobody signs in then. {WHO}"
    ),
    response_model=MailOAuthInfo,
    responses=problem_responses(401, 403),
)
async def mail_oauth_info(user: CurrentUser, context: Context) -> MailOAuthInfo:
    return MailOAuthInfo(redirect_uri=await context.services.mail_sign_in.redirect_uri(user))


@router.post(
    "/{id}/oauth/sign-in",
    summary="Sign in for a mailbox at its provider",
    description=(
        "Returns where to send the browser and sets a short-lived cookie; the callback keeps the "
        "access the provider gives at the mailbox and fetches it at once. 422 for a mailbox with "
        f"a password, and without `LEKTO_PUBLIC_URL` (`mail_oauth_no_public_url`). {WHO}"
        + SESSION_ONLY_NOTE
    ),
    response_model=AuthorizationUrl,
    responses=problem_responses(401, 403, 404, 422),
)
async def begin_mail_sign_in(
    id: UUID, principal: SessionPrincipal, response: Response, context: Context
) -> AuthorizationUrl:
    start = await context.services.mail_sign_in.begin(principal.actor, MailboxId(id))
    MAIL_FLOW.set(response, context, start.flow)
    return AuthorizationUrl(authorization_url=start.url)


@public.get(
    MAIL_CALLBACK_PATH.removeprefix(PREFIX),
    status_code=303,
    summary="Return from the provider of a mailbox",
    description=(
        "The provider sends the browser here. Keeps the access at the mailbox, then redirects to "
        f"the web UI: `{AFTER}?tab=intake&signed_in=<id of the mailbox>`, or if that fails "
        f"`{AFTER}?tab=intake&error=<code>` with `{MailSignInFailure.DENIED}` (the provider did "
        f"not sign in), `{MailSignInFailure.FAILED}` (the sign-in expired or does not match the "
        f"one started, or the mailbox changed), `{MailSignInFailure.CLIENT}` (the provider "
        f"refused the client ID or its secret), `{MailSignInFailure.NOT_LASTING}` (it gave no "
        f"refresh token) or `{MailSignInFailure.PROVIDER}` (it cannot be reached or answered with "
        "an error); the codes stand in the document's `x-mail-sign-in-errors`."
    ),
    response_class=RedirectResponse,
    responses={303: {"description": "To the web UI."}, **problem_responses(422)},
)
async def mail_sign_in_callback(
    request: Request,
    context: Context,
    caller: Annotated[Principal | None, Depends(optional_session)],
    code: Annotated[str | None, Query(max_length=MAX_CODE)] = None,
    state: Annotated[str | None, Query(max_length=MAX_STATE)] = None,
    error: Annotated[str | None, Query(max_length=MAX_ERROR)] = None,
) -> RedirectResponse:
    if error is not None or code is None or state is None:
        return _back(context, error=MailSignInFailure.DENIED)
    if caller is None:
        return _back(context, error=MailSignInFailure.FAILED)
    try:
        mailbox = await context.services.mail_sign_in.complete(
            caller.actor, MAIL_FLOW.read(request, context), state=state, code=code
        )
    except MailOAuthError as refused:
        return _back(context, error=_FAILURES.get(refused.reason.code, MailSignInFailure.PROVIDER))
    except DomainError:
        return _back(context, error=MailSignInFailure.FAILED)
    return _back(context, signed_in=str(mailbox.id))


_FAILURES = {
    ReasonCode.MAIL_OAUTH_CLIENT_REFUSED: MailSignInFailure.CLIENT,
    ReasonCode.MAIL_OAUTH_UNREADABLE: MailSignInFailure.CLIENT,
    ReasonCode.MAIL_OAUTH_NOT_LASTING: MailSignInFailure.NOT_LASTING,
}


def _back(context: ApiContext, **outcome: str) -> RedirectResponse:
    """To the intake channels of the web UI with the `outcome`, and the flow's cookie gone."""
    query = urlencode({"tab": "intake", **outcome})
    response = RedirectResponse(f"{AFTER}?{query}", status_code=303)
    MAIL_FLOW.clear(response, context)
    return response
