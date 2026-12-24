"""Server-sent events: progress of the documents a user may see, the end of a training of the
classifier, and for a searcher that the meaning of their query is ready
(`search.meaning_ready`, from the search of this process, not the event bus: `deliver`).

`EventHub` subscribes to the event bus (subscriber `api.sse`, dispatched by the API process
with `waiting.dispatch_events`) and hands each document event to the open streams of the users
who may read the document at that moment (one only for its editors, `DocumentEvent.for_editors`:
who may edit it), and each event about no document (`SystemEvent`) to the streams that do not
follow one, of those who hold its right (a token's only with the right). Events are pushed only
to connected
clients; there is no replay: a client that reconnects fetches the current state. One API
instance is assumed.

Admins get the events of every document. `document.deleted` and `document.trashed` go to the
users who had the document within their reach when it was deleted or put in the trash (the event
carries their ids) and to the active admins. The ids are not sent on.

Why it is built so: `.knowledge/architecture/lekto-reasons-rest.md`.
"""

import asyncio
import dataclasses
import logging
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from fastapi.encoders import jsonable_encoder

from lekto.core.domain.events import (
    DocumentDeleted,
    DocumentEvent,
    DocumentTrashed,
    DocumentUpdated,
    DomainEvent,
    SearchMeaningReady,
    SystemEvent,
)
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.event_bus import EventBus
from lekto.core.services.documents import DocumentService

log = logging.getLogger(__name__)

SUBSCRIBER = "api.sse"
QUEUE_SIZE = 100
MAX_STREAMS = 10
"""Open streams of one user, over all their sessions and tokens
(`.knowledge/closed/m13-hardening.md`)."""

_CLOSED = object()


@dataclasses.dataclass(eq=False)
class Listener:
    actor: Actor  # who listens, with the rights of their token
    document: DocumentId | None
    queue: asyncio.Queue[object] = dataclasses.field(
        default_factory=lambda: asyncio.Queue(QUEUE_SIZE)
    )

    @property
    def user(self) -> UserId:
        return self.actor.id

    async def events(
        self,
        still_allowed: Callable[[], Awaitable[bool]],
        every: timedelta,
        keep_alive: timedelta,
    ) -> AsyncIterator[DomainEvent | None]:
        """The events for this listener until the hub closes or the client falls behind,
        and None after `keep_alive` without one: the stream pings then.

        The stream asks `still_allowed` at least every `every` (also while no event comes) and
        ends once it answers False, e.g. when the session was revoked."""
        loop = asyncio.get_running_loop()
        checked = sent = loop.time()
        recheck, silence = every.total_seconds(), keep_alive.total_seconds()
        while True:
            try:
                wait = max(0.0, min(checked + recheck, sent + silence) - loop.time())
                item = await asyncio.wait_for(self.queue.get(), timeout=wait)
            except TimeoutError:
                item = None
            if loop.time() - checked >= recheck:
                if not await still_allowed():
                    return
                checked = loop.time()
            if item is None:
                if loop.time() - sent >= silence:
                    yield None
                    sent = loop.time()
                continue
            if item is _CLOSED:
                return
            assert isinstance(item, DomainEvent)
            yield item
            sent = loop.time()

    def offer(self, item: object) -> None:
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            # Too slow: end the stream, the client reconnects and fetches the state.
            log.warning("event stream fell behind, closing it", extra={"user": str(self.user)})
            self._close_now()

    def _close_now(self) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(_CLOSED)


@dataclasses.dataclass(eq=False)
class Place:
    """One of the places of a user's streams (`EventHub.place`), held from before the stream
    starts until it ends; freeing it twice frees it once."""

    user: UserId
    _free: Callable[[UserId], None]
    _held: bool = True

    def free(self) -> None:
        if self._held:
            self._held = False
            self._free(self.user)


class EventHub:
    def __init__(self, documents: DocumentService) -> None:
        self._documents = documents
        self._listeners: set[Listener] = set()
        self._places: Counter[UserId] = Counter()
        self._closed = False

    def attach(self, bus: EventBus) -> None:
        bus.subscribe(SUBSCRIBER, self.handle)

    async def handle(self, event: DomainEvent) -> None:
        if isinstance(event, SystemEvent):
            await self._to_holders(event)
        elif isinstance(event, DocumentEvent):
            await self._to_readers(event)

    async def _to_readers(self, event: DocumentEvent) -> None:
        """To the streams of those who may read the event's document."""
        listeners = [
            listener
            for listener in self._listeners
            if listener.document in (None, event.document_id)
        ]
        if not listeners:
            return
        actors = {listener.actor for listener in listeners}
        if isinstance(event, DocumentDeleted | DocumentTrashed):
            readers = {actor for actor in actors if actor.id in event.readers}
            readers |= await self._documents.who_may(actors, TokenRight.ADMIN_DOCUMENTS_ALL)
        else:
            readers = await self._documents.filter_readers(
                event.document_id, actors, editing=event.for_editors
            )
            if isinstance(event, DocumentUpdated) and event.related is not None:
                # A relation: only who reads its other document too.
                readers &= await self._documents.filter_readers(event.related, actors)
        for listener in listeners:
            if listener.actor in readers:
                listener.offer(event)

    def deliver(self, event: SearchMeaningReady) -> None:
        """Hand the event to the streams of its user that do not follow one document."""
        for listener in list(self._listeners):
            if listener.user == event.user_id and listener.document is None:
                listener.offer(event)

    async def _to_holders(self, event: SystemEvent) -> None:
        """To the streams that do not follow one document, of those who hold the event's right
        now and of the users it names."""
        listeners = [listener for listener in self._listeners if listener.document is None]
        if not listeners:
            return
        holders = await self._documents.who_may(
            {listener.actor for listener in listeners}, event.right
        )
        for listener in listeners:
            if listener.actor in holders or listener.user in event.named:
                listener.offer(event)

    def place(self, user: UserId) -> Place | None:
        """One more of `user`'s places, None while they hold `MAX_STREAMS`. Counted and taken in
        one step, with no await between, on the event loop: simultaneous requests cannot take
        more than the bound between counting and listening."""
        if self._places[user] >= MAX_STREAMS:
            return None
        self._places[user] += 1
        return Place(user, self._free)

    def _free(self, user: UserId) -> None:
        self._places[user] -= 1
        if self._places[user] <= 0:
            del self._places[user]

    @asynccontextmanager
    async def listen(
        self, actor: Actor, place: Place, document: DocumentId | None = None
    ) -> AsyncIterator[Listener]:
        """A listener for `actor` until the block ends, in the `place` the caller took, which is
        freed with it."""
        listener = Listener(actor, document)
        if self._closed:
            listener.offer(_CLOSED)
        self._listeners.add(listener)
        try:
            yield listener
        finally:
            self._listeners.discard(listener)
            place.free()

    def close(self) -> None:
        """End all streams, e.g. when the server shuts down."""
        self._closed = True
        for listener in list(self._listeners):
            listener._close_now()


def message(event: DomainEvent) -> dict[str, Any]:
    """The JSON payload of an event."""
    payload: dict[str, Any] = jsonable_encoder({"type": event.type, **event.told()})
    return payload
