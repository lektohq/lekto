"""Server-sent events: progress of the documents a user may see, the end of a training of the
classifier, and for a searcher that the meaning of their query is ready
(`search.meaning_ready`, from the search of this process, not the event bus: `deliver`).

`EventHub` subscribes to the event bus (subscriber `api.sse`, dispatched by the API process
with `waiting.dispatch_events`) and hands each document event to the open streams of the users
who may read the document at that moment (one only for its editors, `DocumentEvent.for_editors`:
who may edit it), and `classifier.trained` to every stream that does not
follow one document (a token's only with `system:read`); `mailbox.fetched` and
`intake_folder.scanned` to those streams of the users who hold `manage:intake` (an admin, or a
role gives it; a token's only with the right); `proposal.changed` to those of who may create the
proposal's kind and of its proposers. Events are pushed only to connected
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
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from fastapi.encoders import jsonable_encoder

from lekto.core.domain.events import (
    ClassifierTrained,
    DocumentDeleted,
    DocumentEvent,
    DocumentTrashed,
    DocumentUpdated,
    DomainEvent,
    IntakeFolderScanned,
    MailboxFetched,
    ProposalChanged,
    SearchMeaningReady,
)
from lekto.core.domain.ids import DocumentId, UserId
from lekto.core.domain.proposals import PROPOSAL_KIND, proposal_right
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
        if isinstance(event, ClassifierTrained):
            self._to_all(event, TokenRight.SYSTEM_READ)
            return
        if isinstance(event, MailboxFetched):
            await self._to_holders(event, TokenRight.MANAGE_INTAKE)
            return
        if isinstance(event, IntakeFolderScanned):
            await self._to_holders(event, TokenRight.MANAGE_INTAKE)
            return
        if isinstance(event, ProposalChanged):
            await self._to_holders(
                event, proposal_right({PROPOSAL_KIND: event.proposal_kind}), also=event.proposers
            )
            return
        if not isinstance(event, DocumentEvent):
            return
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

    async def _to_holders(
        self, event: DomainEvent, right: TokenRight, *, also: Collection[UserId] = ()
    ) -> None:
        """To the streams of those who hold `right` now, a right of a role or an admin right,
        and of the users `also`, that do not follow one document."""
        listeners = [listener for listener in self._listeners if listener.document is None]
        if not listeners:
            return
        holders = await self._documents.who_may({listener.actor for listener in listeners}, right)
        for listener in listeners:
            if listener.actor in holders or listener.user in also:
                listener.offer(event)

    def _to_all(self, event: DomainEvent, right: TokenRight) -> None:
        """To the streams that do not follow one document, of those with `right`."""
        for listener in list(self._listeners):
            if listener.document is None and listener.actor.may(right):
                listener.offer(event)

    def open_streams(self, user: UserId) -> int:
        """How many streams `user` holds open, or is about to (the places they hold)."""
        return self._places[user]

    def place(self, user: UserId) -> Place | None:
        """One more of `user`'s places, None while they hold `MAX_STREAMS`. Counted and taken in
        one step, with no await between, on the event loop: simultaneous requests cannot take
        more than the bound between counting and listening."""
        if self._places[user] >= MAX_STREAMS:
            return None
        return self._take(user)

    def _take(self, user: UserId) -> Place:
        self._places[user] += 1
        return Place(user, self._free)

    def _free(self, user: UserId) -> None:
        self._places[user] -= 1
        if self._places[user] <= 0:
            del self._places[user]

    @asynccontextmanager
    async def listen(
        self, actor: Actor, document: DocumentId | None = None, place: Place | None = None
    ) -> AsyncIterator[Listener]:
        """A listener for `actor` until the block ends, in a place the caller took (`place`);
        without one it takes a place of its own, beyond the bound. The place is freed with
        it."""
        held = place or self._take(actor.id)
        listener = Listener(actor, document)
        if self._closed:
            listener.offer(_CLOSED)
        self._listeners.add(listener)
        try:
            yield listener
        finally:
            self._listeners.discard(listener)
            held.free()

    def close(self) -> None:
        """End all streams, e.g. when the server shuts down."""
        self._closed = True
        for listener in list(self._listeners):
            listener._close_now()


def message(event: DomainEvent) -> dict[str, Any]:
    """The JSON payload of an event."""
    fields = {
        field.name: getattr(event, field.name)
        for field in dataclasses.fields(event)
        if field.name not in ("readers", "user_id", "related", "review", "proposers")
    }
    payload: dict[str, Any] = jsonable_encoder({"type": event.type, **fields})
    return payload
