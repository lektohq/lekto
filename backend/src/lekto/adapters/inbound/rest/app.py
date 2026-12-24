"""The FastAPI application. All routes of the API live below `/api/v1`; the web UI, if there is
one, below `/ui` (`.knowledge/architecture/lekto-reasons-rest.md`)."""

import asyncio
import base64
import contextlib
import hashlib
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from typing import Protocol, cast

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute

from lekto import __version__
from lekto.adapters.inbound.rest import (
    account,
    automation,
    bulk,
    classifier,
    configuration,
    document_states,
    documents,
    expected,
    external,
    folder_rules,
    health,
    identifiers,
    intake_folders,
    jobs,
    lenses,
    mail_rules,
    mailboxes,
    master_data,
    origins,
    outgoing,
    pipeline,
    presets,
    problems,
    proposals,
    push,
    relations,
    releases,
    roles,
    rules,
    search,
    spaces,
    stream,
    streams,
    users,
    webhooks,
)
from lekto.adapters.inbound.rest.auth import (
    FILE_SIGNATURE,
    SECURITY,
    SECURITY_SCHEMES,
    SESSION_ONLY,
    TASK_TOKEN,
    authenticate,
    session_principal,
)
from lekto.adapters.inbound.rest.context import ApiContext
from lekto.adapters.inbound.rest.events import EventHub
from lekto.adapters.inbound.rest.middleware import Compress, LimitRequestBody, NoStore
from lekto.adapters.inbound.rest.paths import HEALTH_PATH, LOGIN_PATH, MCP_PATH, PREFIX
from lekto.adapters.inbound.rest.schemas.documents import ImportedMetadataIn
from lekto.adapters.inbound.rest.schemas.events import EventMessage
from lekto.adapters.inbound.rest.schemas.external import TaskAnswer
from lekto.adapters.inbound.rest.ui import UI_PREFIX, ui_routes
from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.adapters.inbound.waiting import dispatch_events
from lekto.core.domain.bulk import MAX_DOCUMENTS
from lekto.core.domain.condition_tree import MAX_DEPTH
from lekto.core.domain.fields import SORTABLE_TYPES
from lekto.core.domain.folder_rules import OPERATORS as FOLDER_OPERATORS
from lekto.core.domain.identifiers import catalog as identifier_kinds
from lekto.core.domain.links import TASK_RESULT
from lekto.core.domain.mail_rules import OPERATORS as MAIL_OPERATORS
from lekto.core.domain.mail_traits import MAX_KEYWORD, MAX_MAIL_TEXT
from lekto.core.domain.names import LEGAL_FORMS
from lekto.core.domain.reasons import Action, Thing
from lekto.core.domain.reasons import catalog as reasons_catalog
from lekto.core.domain.rights import ADMIN_RIGHTS, ROLE_RIGHTS, TokenRight
from lekto.core.domain.rules import MAX_PATTERN
from lekto.core.domain.text_match import MAX_STARS
from lekto.core.ports.wakeup import Channel

__all__ = ["PREFIX", "create_app"]


def _named(rights: frozenset[TokenRight]) -> str:
    """The names of `rights`, in the order of the core."""
    return ", ".join(f"`{right.value}`" for right in TokenRight if right in rights)


DESCRIPTION = f"""\
Lekto is a headless document management system; this API is the only way in.

Errors are problem details (RFC 9457, `application/problem+json`).

Authentication: a session cookie from `POST /auth/login` (web UI; changing requests also send
the header `X-CSRF-Token`) or a personal API token as `Authorization: Bearer lekto_…`. Every
endpoint needs one of them (401 without), except health, the sign-in endpoints (`POST
/auth/login` and, below `/auth/oidc`, information, start and callback) and the answer to a task
(`/external/tasks/{{id}}/result`, with the task's own token).

An API token carries rights: the read and write right of each area (`documents`,
`master_data`, `rules`, `spaces`, `webhooks`, `lenses`, `push`, `system`), `documents:upload`,
`documents:count` (the numbers alone).

Beyond the areas, a role gives its users rights, and an admin holds them all:
{_named(ROLE_RIGHTS)}. What only an admin may is split into rights for an admin's token:
{_named(ADMIN_RIGHTS)}. A token takes only those its user holds when it is created, and they
count only while the user still holds them (403 `right_missing`, `admins_only`). They work
together with the right of the area: changing a contact takes `manage:contacts` and
`master_data:write`.

Each operation names the right of its area as `x-right` (`any`: every token; `session`: no
token), and in its description the right of a role or of an admin it needs beside it; without
them a token gets 403 (`token_lacks_right`). The presets `read`, `read_write` and `upload` give
a token the rights it had as a scope (`POST /auth/tokens`).

A session is needed, and a token gets 403, for the own account (profile, password, sessions,
TOTP, API tokens, provider links) and, for admins, for creating a user with a password or the
role admin, resetting a user's sign-in, deleting and restoring a user, and making, changing and
deleting a role. Documents and spaces the caller may
not see are "not found" (404), the same as ones that do not exist.

The same services are available to AI clients over MCP (Streamable HTTP, stateless) at
`{MCP_PATH}`, with the same API tokens as bearer; it is not part of this OpenAPI document.
Tools are named `<area>_<verb>` (such as `documents_search` or `inbox_confirm`); each needs the
right of its area, a tool for admins also an admin right, one for a role the right the role
gives. `tools/list` names the tools the
caller may use.
"""


EVENT_ITEM = {
    "type": "object",
    "required": ["event", "id", "data"],
    "properties": {
        "event": {"type": "string", "description": "The event type, as in `data.type`."},
        "id": {"type": "string", "description": "The event id, as in `data.id`."},
        "data": {
            "type": "string",
            "contentMediaType": "application/json",
            "contentSchema": {"$ref": "#/components/schemas/EventMessage"},
        },
    },
}


log = logging.getLogger(__name__)

DISPATCHER_TIMEOUT = 5
"""Seconds the event dispatch may take to end when the app stops, before it is cancelled."""

DOCS_PATH = f"{PREFIX}/docs"
FAVICON_PATH = f"{UI_PREFIX}/favicon.svg"
SWAGGER_PATH = f"{UI_PREFIX}/swagger"
"""Where the web UI ships Swagger UI's script and style (`web/vite-swagger.js`)."""
_INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.DOTALL)


class Mount(Protocol):
    """Something the app serves besides the API, below its prefix (the MCP endpoint): its
    routes, and `run()` around the app's lifetime."""

    @property
    def routes(self) -> Sequence[BaseRoute]: ...

    def run(self) -> contextlib.AbstractAsyncContextManager[None]: ...


def create_app(context: ApiContext, mounts: Sequence[Mount] = ()) -> FastAPI:
    """The API on the given services, with the mounts after its routes. While the app runs
    (lifespan), it delivers outbox events to its event streams and runs the mounts."""
    hub = EventHub(context.services.documents)
    hub.attach(context.event_bus)
    if context.services.search is not None:
        context.services.search.listen(hub.deliver)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stopping = asyncio.Event()
        dispatcher = asyncio.create_task(
            dispatch_events(
                context.event_bus,
                context.wakeup.subscribe(Channel.EVENTS),
                context.events_poll_interval,
                stopping,
            )
        )
        try:
            async with contextlib.AsyncExitStack() as stack:
                for mount in mounts:
                    await stack.enter_async_context(mount.run())
                yield
        finally:
            hub.close()
            stopping.set()
            try:
                await asyncio.wait_for(dispatcher, timeout=DISPATCHER_TIMEOUT)
            except TimeoutError:
                log.warning("event dispatch did not end in time; cancelling it")
                dispatcher.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await dispatcher

    app = FastAPI(
        title="Lekto DMS API",
        version=API_VERSION,
        description=DESCRIPTION,
        lifespan=lifespan,
        openapi_url=f"{PREFIX}/openapi.json",
        docs_url=None,  # below, with Lekto's favicon
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,  # no OAuth flow to try out
    )
    app.state.context = context
    app.state.hub = hub
    problems.install(app)
    app.add_middleware(
        LimitRequestBody,
        limit=context.max_request_size,
        # The uploads (every route that reads one with `read_upload(s)`) and the answers to
        # tasks have their own limits.
        exempt={
            ("POST", f"{PREFIX}/documents"),
            ("POST", f"{PREFIX}/documents/{{id}}/versions"),
            ("POST", f"{PREFIX}/documents/{{id}}/edit"),
            ("POST", f"{PREFIX}/documents/{{id}}/edit/pages"),
            ("PUT", master_data.LOGO_PATH),
            ("POST", PREFIX + TASK_RESULT),
        },
        # The sign-in reads at most `LOGIN_MAX_BODY`.
        limits={("POST", LOGIN_PATH): account.LOGIN_MAX_BODY},
    )
    app.add_middleware(
        NoStore,
        prefix=PREFIX,
        public=(HEALTH_PATH, DOCS_PATH, f"{PREFIX}/openapi.json"),
        # Logos may be cached; a logo's URL changes with it.
        cacheable=(master_data.LOGO_PATH,),
    )
    # Outermost: it compresses every answer as it leaves, the web UI's files too.
    app.add_middleware(Compress, plain=(f"{PREFIX}/auth/",))
    for router in (
        account.public,
        account.router,
        users.router,
        roles.router,
        proposals.router,
        *master_data.ROUTERS,
        identifiers.router,
        identifiers.refs_router,
        identifiers.kinds_router,
        identifiers.places_router,
        spaces.router,
        rules.router,
        rules.applications,
        rules.templates,
        search.router,  # `/documents/search` before documents' `/documents/{id}`
        bulk.router,  # likewise `/documents/bulk`
        stream.router,  # likewise `/documents/stream`
        classifier.router,
        document_states.router,
        documents.router,
        documents.inbox,
        pipeline.router,
        streams.router,
        webhooks.router,
        external.router,
        lenses.router,
        push.router,
        mailboxes.router,
        mail_rules.router,
        intake_folders.router,
        folder_rules.router,
        origins.router,
        relations.router,
        expected.router,
        expected.series_router,
        jobs.router,
        releases.router,
        presets.router,
        configuration.router,
        automation.router,
        health.router,
    ):
        app.include_router(router, prefix=PREFIX)
    app.add_route(
        DOCS_PATH, _docs(app.title, ui=context.ui_directory is not None), include_in_schema=False
    )
    outgoing.describe(app)
    for mount in mounts:
        app.router.routes.extend(mount.routes)
    # After the API: its paths never reach the UI.
    if context.ui_directory is not None:
        app.router.routes.extend(ui_routes(context.ui_directory))

    original_openapi = app.openapi

    def openapi() -> dict[str, object]:
        schema = original_openapi()
        # The version of the API is `info.version`; Lekto's release stands beside it.
        cast(dict[str, object], schema["info"])["x-lekto-version"] = __version__
        outgoing.delivered(schema)
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        components.setdefault("EventMessage", EventMessage.model_json_schema())
        # Read by the route itself (an invalid answer uses the token up); described here.
        answer = TaskAnswer.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in answer.pop("$defs", {}).items():
            components.setdefault(name, definition)
        components.setdefault("TaskAnswer", answer)
        # The JSON of the form field `metadata` of `POST /documents` (its `contentSchema`), as a
        # component of its own.
        imported = ImportedMetadataIn.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in imported.pop("$defs", {}).items():
            components.setdefault(name, definition)
        components.setdefault("ImportedMetadataIn", imported)
        problem = problems.Problem.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in problem.pop("$defs", {}).items():  # the spaces deleting a user
            components.setdefault(name, definition)
        components.setdefault("Problem", problem)
        # The stream: a string for OpenAPI 3.1 tools, `itemSchema` (OpenAPI 3.2) per event,
        # whose `data` is the JSON of an EventMessage.
        stream = schema["paths"][f"{PREFIX}/events"]["get"]["responses"]["200"]["content"]
        stream["text/event-stream"] = {
            "schema": {"type": "string", "description": "Server-sent events"},
            "itemSchema": EVENT_ITEM,
            "example": stream["text/event-stream"]["example"],
        }
        # Validation errors are problems too; FastAPI's own schemas for them are unused.
        for unused in ("HTTPValidationError", "ValidationError"):
            components.pop(unused, None)
        schema["components"]["securitySchemes"] = SECURITY_SCHEMES
        # The reasons' codes with their parameters and how each is written (`ReasonOut`).
        schema["x-reasons"] = reasons_catalog()
        # The actions a reason of the kind `action` names (`reasons.Action`), for clients to word.
        schema["x-actions"] = sorted(action.value for action in Action)
        # The nouns a reason of the kind `thing` names (`reasons.Thing`), for clients to word.
        schema["x-things"] = sorted(thing.value for thing in Thing)
        # The kinds of identifiers and whose they are (clients offer them by these).
        schema["x-identifier-kinds"] = identifier_kinds()
        # The legal forms a name is compared without (clients leave them out of initials).
        schema["x-legal-forms"] = sorted(LEGAL_FORMS)
        # The data types of the fields a list sorts by (clients offer a sort by these).
        schema["x-sortable-field-types"] = sorted(kind.value for kind in SORTABLE_TYPES)
        # The operators each field of a mail takes in a condition (`mail_rules.OPERATORS`).
        schema["x-mail-operators"] = {
            field.value: sorted(op.value for op in ops) for field, ops in MAIL_OPERATORS.items()
        }
        # The operators each field of a file takes in a condition (`folder_rules.OPERATORS`).
        schema["x-folder-operators"] = {
            field.value: sorted(op.value for op in ops) for field, ops in FOLDER_OPERATORS.items()
        }
        # The limits no field of a schema can say, by name (clients check their forms by them).
        schema["x-limits"] = {
            "pattern_stars": MAX_STARS,  # `*` in one level of a pattern of paths
            "regex_length": MAX_PATTERN,  # characters of a condition's regular expression
            "condition_depth": MAX_DEPTH,  # groups of conditions in one another
            "mail_text_length": MAX_MAIL_TEXT,  # characters a mail's text is compared with
            "keyword_length": MAX_KEYWORD,  # characters of a mail's keyword
            "bulk_documents": MAX_DOCUMENTS,  # documents of one action on many
        }
        for route_context in iter_route_contexts(app.routes):
            route = route_context.original_route
            if isinstance(route, APIRoute) and route.include_in_schema:
                security = security_of(route)
                for method in route_context.methods or ():
                    operation = schema["paths"][route_context.path_format][method.lower()]
                    operation["security"] = security
                    responses = operation["responses"]
                    if "requestBody" in operation and "413" not in responses:
                        responses["413"] = problems.problem_responses(413)[413]
                    # A `read` token or a missing CSRF header is refused on every change; a
                    # token wherever a session is needed.
                    refusable = security == SESSION_ONLY or (
                        security == SECURITY and method != "GET"
                    )
                    if refusable and "403" not in responses:
                        responses["403"] = problems.problem_responses(403)[403]
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app


def security_of(route: APIRoute) -> list[dict[str, list[str]]]:
    """From the route's dependencies: public (none), session only, session or token, or a
    task's token."""
    calls = set(_calls(route.dependant))
    if external.task_token in calls:
        return TASK_TOKEN
    if external.file_link in calls:
        return FILE_SIGNATURE
    if session_principal in calls:
        return SESSION_ONLY
    if authenticate in calls:
        return SECURITY
    return []


def _calls(dependant: Dependant) -> Iterator[Callable[..., object] | None]:
    for dependency in dependant.dependencies:
        yield dependency.call
        yield from _calls(dependency)


def _docs(title: str, *, ui: bool) -> Callable[[Request], Awaitable[HTMLResponse]]:
    """The API documentation (Swagger UI) as FastAPI draws it, with Lekto's owl in the tab instead
    of FastAPI's icon, and its script and style from the web UI, not from a CDN. Its own
    Content-Security-Policy lets only those files and the page's one inline script run. Without
    the web UI there is no page (404); the description stays at `openapi.json`."""

    async def docs(request: Request) -> HTMLResponse:
        if not ui:
            return HTMLResponse(
                "The API documentation comes with the web UI. The API's description: "
                f"{PREFIX}/openapi.json",
                status_code=404,
                headers=_DOCS_HEADERS,
            )
        page = get_swagger_ui_html(
            openapi_url=f"{PREFIX}/openapi.json",
            title=f"{title} - Swagger UI",
            swagger_js_url=f"{SWAGGER_PATH}/swagger-ui-bundle.js",
            swagger_css_url=f"{SWAGGER_PATH}/swagger-ui.css",
            swagger_favicon_url=FAVICON_PATH,
        )
        scripts = " ".join(
            f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'"
            for script in _INLINE_SCRIPT.findall(bytes(page.body).decode())
        )
        page.headers.update(_DOCS_HEADERS)
        page.headers["Content-Security-Policy"] = (
            f"default-src 'none'; script-src 'self' {scripts}; style-src 'self'; "
            "style-src-attr 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        return page

    return docs


# The docs are among the public paths, which `NoStore` leaves alone.
_DOCS_HEADERS = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def close_event_streams(app: FastAPI) -> None:
    """End all open event streams."""
    hub: EventHub = app.state.hub
    hub.close()
