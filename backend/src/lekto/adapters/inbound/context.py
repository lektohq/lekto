"""What the inbound adapters over HTTP (REST API, MCP server) need from the rest of the
application, handed over by the composition root."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from lekto.adapters.inbound.services import Services
from lekto.core.domain.errors import (
    ClassifierUnavailableError,
    NotFoundError,
    SearchUnavailableError,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.event_bus import EventBus
from lekto.core.ports.identity import RefCipher
from lekto.core.ports.wakeup import Wakeup
from lekto.core.services.classifier import ClassifierService
from lekto.core.services.indexing import IndexingService
from lekto.core.services.oidc import OidcService
from lekto.core.services.search import SearchService

type HealthCheck = Callable[[], Awaitable[None]]


STREAM_RECHECK = timedelta(seconds=5)
"""How often an event stream checks that its session or token is still valid: a revoked one reads
no more events after this long."""

STREAM_KEEP_ALIVE = timedelta(seconds=15)
"""How long an event stream stays silent at most: then it sends the comment `: ping`
(`.knowledge/closed/events-keep-alive.md`)."""


@dataclass(frozen=True, kw_only=True)
class ApiContext:
    """What the REST and MCP adapters work with (`composition.api.api_context`); the tuning
    comes from the settings, which hold its defaults."""

    services: Services
    event_bus: EventBus
    wakeup: Wakeup
    # Opaque references to values (an IBAN, an invoice number) in addresses.
    refs: RefCipher
    health_checks: Mapping[str, HealthCheck]
    max_upload_size: int
    max_request_size: int  # every other request body
    # Checks of parts the API works without (the search): a failure is `degraded`, not `503`.
    optional_checks: frozenset[str] = frozenset()
    events_poll_interval: timedelta
    # Characters of a document's text one answer holds at most (REST `/text`, MCP
    # `documents_text`).
    text_max: int
    """The most characters of a document's text one piece holds (`DocumentService.text_max`),
    for the descriptions that name it."""
    # Where browsers reach the web UI (`LEKTO_PUBLIC_URL` and `/ui`), for links MCP clients give
    # the user; None without `LEKTO_PUBLIC_URL`.
    ui_url: str | None = None
    # The currency of an amount that names none (`LEKTO_LOCALE_CURRENCY`).
    currency: str
    # The iCloud link of the shortcut for iPhone, iPad and Mac; None: the web UI offers none.
    shortcut_url: str | None = None
    # `False` only for development over plain HTTP: cookies without `Secure`.
    cookie_secure: bool
    # How often an event stream checks that its session or token is still valid.
    stream_recheck_interval: timedelta = STREAM_RECHECK
    # After this long without an event, an event stream sends `: ping` (`STREAM_KEEP_ALIVE`).
    stream_keep_alive: timedelta = STREAM_KEEP_ALIVE
    # The built web UI, served below `/ui`; None: the API only.
    ui_directory: Path | None = None

    # The services the API works without, for an endpoint or tool that needs them: REST answers
    # the errors with 503 (search, classifier) or 404 (identity provider), MCP with its text.

    def require_search(self) -> SearchService:
        if self.services.search is None:
            raise SearchUnavailableError(because(ReasonCode.SEARCH_NOT_CONFIGURED))
        return self.services.search

    def require_indexing(self) -> IndexingService:
        if self.services.indexing is None:
            raise SearchUnavailableError(because(ReasonCode.SEARCH_NOT_CONFIGURED))
        return self.services.indexing

    def require_classifier(self) -> ClassifierService:
        if self.services.classifier is None:
            raise ClassifierUnavailableError(because(ReasonCode.CLASSIFIER_NOT_CONFIGURED))
        return self.services.classifier

    def require_oidc(self) -> OidcService:
        if self.services.oidc is None:
            raise NotFoundError("identity provider", "oidc")
        return self.services.oidc
