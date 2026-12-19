"""Start the API: build the container and services, serve with Uvicorn until SIGTERM or SIGINT.

Why it is built so: `.knowledge/architecture/lekto-reasons-composition.md`.
"""

import asyncio
import contextlib
import logging
import signal
import socket
import types
from collections.abc import Iterator
from uuid import UUID

import uvicorn
from fastapi import FastAPI

from lekto.adapters.inbound.mcp import McpEndpoint
from lekto.adapters.inbound.rest import (
    MCP_PATH,
    ApiContext,
    HealthCheck,
    close_event_streams,
    create_app,
)
from lekto.adapters.inbound.rest.ui import UI_PREFIX
from lekto.composition.bootstrap import ensure_first_admin
from lekto.composition.container import (
    Container,
    Services,
    build_container,
    build_services,
    public_base,
)
from lekto.composition.settings import Settings
from lekto.core.domain.ids import UserId

log = logging.getLogger(__name__)

_SIGNALS = (signal.SIGTERM, signal.SIGINT)

# Seconds Uvicorn waits for open requests when stopping; event streams end at once.
SHUTDOWN_TIMEOUT = 10


def health_checks(container: Container) -> dict[str, HealthCheck]:
    """Reachability of the database, the object store and, if configured, the search index (the
    API works without it)."""

    async def database() -> None:
        async with container.unit_of_work() as uow:
            await uow.users.find(UserId(UUID(int=0)))

    checks: dict[str, HealthCheck] = {
        "database": database,
        "object_store": container.object_store.check,
    }
    if container.search_index is not None:
        checks["search"] = container.search_index.check
    return checks


def build_app(
    container: Container, settings: Settings, services: Services | None = None
) -> FastAPI:
    """The API with, if enabled, the MCP endpoint below its prefix."""
    services = services or build_services(container, settings)
    context = api_context(container, settings, services)
    mounts = [McpEndpoint(context, path=MCP_PATH)] if settings.mcp_enabled else []
    return create_app(context, mounts)


def api_context(container: Container, settings: Settings, services: Services) -> ApiContext:
    """What the REST and MCP adapters work with: the services, the container's event bus and
    health checks, and the tuning of the API from `settings`."""
    return ApiContext(
        auth=services.auth,
        users=services.users,
        roles=services.roles,
        proposals=services.proposals,
        profiles=services.profiles,
        spaces=services.spaces,
        master_data=services.master_data,
        open_identifiers=services.open_identifiers,
        logos=services.logos,
        oidc=services.oidc,
        search=services.search,
        indexing=services.indexing,
        classifier=services.classifier,
        cookie_secure=settings.session_cookie_secure,
        shortcut_url=settings.ui_shortcut_url,
        pipeline=services.pipeline,
        editing=services.editing,
        documents=services.documents,
        inbox=services.inbox,
        rules=services.rules,
        rule_applications=services.rule_applications,
        dates=services.dates,
        bulk=services.bulk,
        trash=services.trash,
        webhooks=services.webhooks,
        webhook_delivery=services.webhook_delivery,
        tasks=services.tasks,
        lenses=services.lenses,
        push=services.push,
        mailboxes=services.mailboxes,
        mail_intake=services.mail_intake,
        mail_rules=services.mail_rules,
        intake_folders=services.intake_folders,
        folder_intake=services.folder_intake,
        folder_rules=services.folder_rules,
        relations=services.relations,
        expected=services.expected,
        stream=services.stream,
        jobs=services.jobs,
        updates=services.updates,
        presets=services.presets,
        configuration=services.configuration,
        automation=services.automation,
        template_fields=services.template_fields,
        retention=services.retention,
        event_bus=container.event_bus,
        wakeup=container.wakeup,
        refs=container.refs,
        health_checks=health_checks(container),
        optional_checks=frozenset({"search"}),
        max_upload_size=int(settings.api_max_upload_size),
        max_request_size=int(settings.api_max_request_size),
        events_poll_interval=settings.event_poll_interval,
        text_max=services.documents.text_max,
        ui_url=(None if (public := public_base(settings)) is None else public + UI_PREFIX),
        ui_directory=settings.ui_dir,
    )


class _Server(uvicorn.Server):
    """Uvicorn with two changes on SIGTERM and SIGINT:

    - The event streams end at once.
    - The signal is handled in the event loop and not raised again after shutdown (Uvicorn's
      default): the caller then closes the database engine and exits normally.

    Once it listens, it logs `api started` with the port it bound (with `LEKTO_API_PORT=0`, the
    one the operating system picked).
    """

    def __init__(self, config: uvicorn.Config, app: FastAPI) -> None:
        super().__init__(config)
        self._app = app

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        if self.started:
            port = self.servers[0].sockets[0].getsockname()[1]
            log.info("api started", extra={"host": self.config.host, "port": port})

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        loop = asyncio.get_running_loop()
        for signum in _SIGNALS:
            loop.add_signal_handler(signum, self.handle_exit, signum, None)
        try:
            yield
        finally:
            for signum in _SIGNALS:
                loop.remove_signal_handler(signum)

    def handle_exit(self, sig: int, frame: types.FrameType | None) -> None:
        close_event_streams(self._app)
        super().handle_exit(sig, frame)


async def run_api(settings: Settings) -> None:
    """Serve the API until SIGTERM or SIGINT, then close the database engine and the object
    store."""
    container = build_container(settings)
    try:
        services = build_services(container, settings)
        await ensure_first_admin(services.users, settings)
        app = build_app(container, settings, services)
        config = uvicorn.Config(
            app,
            host=settings.api_host,
            port=settings.api_port,
            log_config=None,  # logging is configured by the composition root
            timeout_graceful_shutdown=SHUTDOWN_TIMEOUT,
            # The client address (failed sign-ins per source) comes from X-Forwarded-For only
            # behind the configured proxies.
            proxy_headers=settings.api_forwarded_allow_ips is not None,
            forwarded_allow_ips=settings.api_forwarded_allow_ips,
        )
        await _Server(config, app).serve()
    finally:
        await container.aclose()
