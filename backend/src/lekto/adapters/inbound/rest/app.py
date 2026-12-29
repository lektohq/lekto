"""The FastAPI application. All routes of the API live below `/api/v1`; the web UI, if there is
one, below `/ui` (`.knowledge/architecture/lekto-reasons-rest.md`)."""

import asyncio
import base64
import contextlib
import hashlib
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from typing import Protocol

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute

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
    intake_spaces,
    jobs,
    lenses,
    mail_rules,
    mail_sign_in,
    mailboxes,
    master_data,
    openapi,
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
from lekto.adapters.inbound.rest.context import ApiContext
from lekto.adapters.inbound.rest.events import EventHub
from lekto.adapters.inbound.rest.headers import NO_FRAMES, NO_REFERRER
from lekto.adapters.inbound.rest.middleware import Compress, LimitRequestBody, NoStore
from lekto.adapters.inbound.rest.paths import HEALTH_PATH, LOGIN_PATH, PREFIX
from lekto.adapters.inbound.rest.ui import SHARE_PATH, UI_PREFIX, ui_routes
from lekto.adapters.inbound.rest.upload import form_routes
from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.adapters.inbound.waiting import dispatch_events
from lekto.core.domain.links import TASK_RESULT
from lekto.core.ports.wakeup import Channel

__all__ = ["PREFIX", "create_app"]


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
        description=openapi.DESCRIPTION,
        lifespan=lifespan,
        openapi_url=f"{PREFIX}/openapi.json",
        docs_url=None,  # below, with Lekto's favicon
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,  # no OAuth flow to try out
    )
    app.state.context = context
    app.state.hub = hub
    problems.install(app)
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
        mail_sign_in.public,  # `/mailboxes/oauth` before mailboxes' `/mailboxes/{id}`
        mail_sign_in.router,
        mailboxes.router,
        mail_rules.router,
        intake_folders.router,
        folder_rules.router,
        intake_spaces.router,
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
    app.add_middleware(
        LimitRequestBody,
        limit=context.max_request_size,
        # The forms with files and the answers to tasks have limits of their own; nothing reads
        # what a phone shares.
        exempt={*form_routes(app.routes), ("POST", PREFIX + TASK_RESULT), ("POST", SHARE_PATH)},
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
    app.add_route(
        DOCS_PATH, _docs(app.title, ui=context.ui_directory is not None), include_in_schema=False
    )
    outgoing.describe(app)
    for mount in mounts:
        app.router.routes.extend(mount.routes)
    # After the API: its paths never reach the UI.
    if context.ui_directory is not None:
        app.router.routes.extend(ui_routes(context.ui_directory))

    openapi.extend(app)
    return app


def _docs(title: str, *, ui: bool) -> Callable[[Request], Awaitable[HTMLResponse]]:
    """The API documentation (Swagger UI) as FastAPI draws it, with Lekto's owl in the tab instead
    of FastAPI's icon, and its script and style from the web UI, not from a CDN. Its own
    Content-Security-Policy lets only those files and the page's one inline script run. Without
    the web UI there is no page (404); the description stays at `openapi.json`. As a public path
    it gets no `no-referrer` from `NoStore`."""

    async def docs(request: Request) -> HTMLResponse:
        if not ui:
            return HTMLResponse(
                "The API documentation comes with the web UI. The API's description: "
                f"{PREFIX}/openapi.json",
                status_code=404,
                headers=NO_REFERRER,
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
        page.headers.update(NO_REFERRER)
        page.headers["Content-Security-Policy"] = (
            f"default-src 'none'; script-src 'self' {scripts}; style-src 'self'; "
            "style-src-attr 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
            f"base-uri 'none'; form-action 'none'; {NO_FRAMES}"
        )
        return page

    return docs


def close_event_streams(app: FastAPI) -> None:
    """End all open event streams."""
    hub: EventHub = app.state.hub
    hub.close()
