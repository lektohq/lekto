"""`GET /events`: server-sent events for the caller's documents (and for admins, the end of a
training).

Why it is built so: `.knowledge/architecture/lekto-reasons-rest.md`.
"""

from collections.abc import AsyncIterable, AsyncIterator
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from lekto.adapters.inbound.context import STREAM_KEEP_ALIVE, STREAM_RECHECK
from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area, still_authenticated
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.events import MAX_STREAMS, EventHub, Place, message
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.core.domain.errors import TooManyAttemptsError
from lekto.core.domain.events import DocumentEvent
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import TokenRight

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(route_class=DOCUMENTS_AREA, tags=["events"], dependencies=PROTECTED)

# The first line of a stream (an SSE comment, which EventSource clients ignore): from here on,
# the stream receives the events.
READY = "ready"
# The comment a stream sends after `STREAM_KEEP_ALIVE` without an event.
PING = "ping"
# When a user who holds `MAX_STREAMS` open may try again (`Retry-After`).
STREAMS_RETRY_AFTER = timedelta(seconds=30)


def _seconds(span: timedelta) -> int:
    return int(span.total_seconds())


def _hub(request: Request) -> EventHub:
    hub: EventHub = request.app.state.hub
    return hub


async def _room(user: CurrentUser, hub: Annotated[EventHub, Depends(_hub)]) -> AsyncIterator[Place]:
    """The stream's place, taken before the stream starts (on the event loop, counted and taken
    at once): 429 while the caller holds `MAX_STREAMS`. The stream frees it when it ends;
    the end of the request (after the response, a dependency with `yield`) when a check before
    the stream failed."""
    place = hub.place(user.id)
    if place is None:
        raise TooManyAttemptsError(
            STREAMS_RETRY_AFTER, because(ReasonCode.TOO_MANY_STREAMS, max=MAX_STREAMS)
        )
    try:
        yield place
    finally:
        place.free()


async def _visible_document(
    user: CurrentUser,
    context: Context,
    document_id: Annotated[UUID | None, Query(description="Only events of this document.")] = None,
) -> DocumentId | None:
    """Checked before the stream starts: 404 if the caller may not see the document."""
    if document_id is None:
        return None
    await context.services.documents.get(user, DocumentId(document_id))
    return DocumentId(document_id)


EVENT_NOTES = {
    "document.received": "",
    "document.node_started": "",
    "document.node_deferred": "",
    "document.node_delegated": " (a step waits for an answer from outside)",
    "document.node_completed": "",
    "document.lane_changed": "",
    "document.filed": "",
    "document.review_required": "",
    "document.date_reached": " with its `date` and `day`",
    "document.confirmed": "",
    "document.moved": " (it lies in another space)",
    "document.updated": "",
    "document.deleted": " (deleted for good)",
    "document.trashed": " (it went to the trash)",
    "document.restored": " (it came back out of the trash)",
    "document.hidden": "",
    "document.unhidden": "",
}
"""What the description of the stream says of each type of document event."""
DOCUMENT_EVENTS = ", ".join(
    f"`{event.type}`{EVENT_NOTES.get(event.type, '')}" for event in DocumentEvent.__subclasses__()
)


@router.get(
    "/events",
    summary="Progress of documents (server-sent events)",
    description=(
        f"A stream of document events ({DOCUMENT_EVENTS}), "
        "only for documents the caller may read at that moment (`document.deleted` and "
        "`document.trashed`: could read when it was deleted or went to the trash); other "
        "users' documents are visible once green. "
        "`document.review_required` and `document.confirmed` of a green document a rule put "
        "up for review, `document.date_reached` of the date `resubmission` and "
        "`document.updated` of a changed resubmission reach only who may edit it. "
        "A session, and a token with `system:read`, also gets `classifier.trained` (a new "
        "model, with its `number` and `examples`), unless the stream follows one document; who "
        "holds `manage:intake` gets "
        "`mailbox.fetched` (with the `mailbox_id`) when a fetch of a mailbox ended, "
        "`intake_folder.scanned` (with the `folder_id`) when a run of an intake folder ended; "
        "who may create a kind of master data, and who proposed the name, get "
        "`proposal.changed` (with the `proposal_id` and the `proposal_kind`) when a name was "
        "proposed, or its proposal rejected or created (`GET /proposals`). "
        "A searcher gets "
        "`search.meaning_ready` (with the `query`) when the meaning of a query that had to go "
        "by words alone is ready (`meaning_pending` of the search), unless the stream follows "
        "one document. "
        "Each event has the event type as `event`, the event id as `id`, and JSON as `data` "
        "(see `EventMessage`). Events are thin: fetch the document for its state. There is "
        "no replay; after reconnecting, fetch the current state. The stream starts with the "
        f"comment `: {READY}` once it is registered: every event after that reaches it, and an "
        "event from shortly before may still follow, as events reach the streams a moment "
        "after they happened. Without "
        f"events it sends the comment `: {PING}` every {_seconds(STREAM_KEEP_ALIVE)} seconds: a "
        f"client may take {_seconds(2 * STREAM_KEEP_ALIVE)} seconds of silence as a broken "
        "connection. It checks every "
        f"{_seconds(STREAM_RECHECK)} seconds that its session or token is still valid and ends "
        f"otherwise. A user holds at most {MAX_STREAMS} streams open, over all their sessions "
        "and tokens; one more is refused (429 `too_many_streams`, with `Retry-After`)."
    ),
    response_class=EventSourceResponse,
    responses={
        200: {
            "description": "Event stream",
            "content": {
                "text/event-stream": {
                    "example": (
                        "event: document.node_completed\n"
                        "id: 01999d5f-1b2c-7d3e-8f40-5a6b7c8d9e0f\n"
                        'data: {"type": "document.node_completed", '
                        '"id": "01999d5f-1b2c-7d3e-8f40-5a6b7c8d9e0f", '
                        '"occurred_at": "2026-10-07T08:00:00Z", '
                        '"document_id": "01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b", '
                        '"node": "ocr", "run": 1, "outcome": "ok"}\n\n'
                    ),
                }
            },
        },
        **problem_responses(401, 404, 422, 429),
    },
)
async def events(
    request: Request,
    user: CurrentUser,
    context: Context,
    hub: Annotated[EventHub, Depends(_hub)],
    place: Annotated[Place, Depends(_room)],
    document: Annotated[DocumentId | None, Depends(_visible_document)],
) -> AsyncIterable[ServerSentEvent]:
    async def still_allowed() -> bool:
        return await still_authenticated(request, context, user.id)

    async with hub.listen(user, document, place) as listener:
        yield ServerSentEvent(comment=READY)
        async for event in listener.events(
            still_allowed, context.stream_recheck_interval, context.stream_keep_alive
        ):
            if event is None:
                yield ServerSentEvent(comment=PING)
            else:
                yield ServerSentEvent(event=event.type, id=str(event.id), data=message(event))
