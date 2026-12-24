"""Server-sent events through a real Uvicorn server: each user receives only events of
documents they may read.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import asyncio
import itertools
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx2
import pytest

from lekto.adapters.inbound.context import STREAM_KEEP_ALIVE
from lekto.adapters.inbound.rest import PREFIX, close_event_streams
from lekto.adapters.inbound.rest.events import MAX_STREAMS, EventHub, Listener, message
from lekto.adapters.outbound.memory import FakeEmbeddings
from lekto.composition.openapi import openapi_document
from lekto.core.domain.documents import RuleReview
from lekto.core.domain.events import (
    ClassifierTrained,
    DateReached,
    DocumentUpdated,
    DomainEvent,
    IntakeFolderScanned,
    MailboxFetched,
    ProposalChanged,
    ReviewRequired,
)
from lekto.core.domain.ids import (
    DocumentId,
    IntakeFolderId,
    MailboxId,
    ProposalId,
    RuleId,
    UserId,
    new_id,
)
from lekto.core.domain.pipeline import Lane, Node
from lekto.core.domain.proposals import ProposalKind
from lekto.core.domain.reasons import written
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import User
from lekto.core.ports.embeddings import EmbeddingResult
from tests import builders
from tests.api import Stream, auth, listen, serving, until
from tests.builders import NOW, SAMPLES, UNCERTAIN, settings_of
from tests.unit.adapters.rest.support import Api, api_with

EVENTS = f"{PREFIX}/events"


def heard_by(hub: EventHub, actor: Actor) -> AbstractAsyncContextManager[Listener]:
    """What `actor` hears at `hub`, in a place of their own."""
    place = hub.place(actor.id)
    assert place is not None
    return hub.listen(actor, place)


def places_held(hub: EventHub, user: User) -> int:
    """How many places for streams `user` holds: those of the bound that are not free."""
    free = list(iter(lambda: hub.place(user.id), None))
    for place in free:
        place.free()
    return MAX_STREAMS - len(free)


async def listening(
    client: httpx2.AsyncClient, users: Sequence[User]
) -> tuple[dict[UserId, Stream], list[asyncio.Task[None]]]:
    """A stream of events for each of `users`, each open."""
    streams = {user.id: Stream() for user in users}
    tasks = [asyncio.create_task(listen(client, user, streams[user.id])) for user in users]
    for stream in streams.values():
        await asyncio.wait_for(stream.ready.wait(), timeout=5)
        assert stream.status == 200
    return streams, tasks


async def test_events_reach_only_users_who_may_read_the_document(api: Api) -> None:
    owner, reader, stranger = await api.user(), await api.user(), await api.user()
    admin = await api.admin()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)

    async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
        streams, tasks = await listening(client, (owner, reader, stranger, admin))

        files = {"file": ("scan.pdf", (SAMPLES / "scan.pdf").read_bytes(), "x/y")}
        response = await client.post(
            f"{PREFIX}/documents",
            files=files,
            data={"space_id": str(shared.id)},
            headers=auth(owner),
        )
        document = response.json()["id"]
        own = streams[owner.id]
        await until(lambda: "document.received" in own.types())
        await api.drain()  # processing runs to green
        await until(lambda: own.events and own.events[-1]["type"] == "document.lane_changed")

        assert own.types()[:2] == ["document.received", "document.node_completed"]
        assert own.events[-1]["new"] == "green"
        assert {event["document_id"] for event in own.events} == {document}
        node = own.events[1]
        assert (node["node"], node["run"], node["outcome"]) == ("receive", 1, "ok")

        shared_events = streams[reader.id].types()
        assert "document.received" not in shared_events  # not visible while processing
        assert shared_events[-1] == "document.lane_changed"  # visible once green
        assert streams[stranger.id].events == []
        # Admins read every document, in processing too.
        await until(lambda: streams[admin.id].types() == own.types())

        # A document in the trash cannot be checked as one in use: those who could read it
        # hear of it.
        deleted = await client.delete(f"{PREFIX}/documents/{document}", headers=auth(owner))
        assert deleted.status_code == 204
        await until(lambda: "document.trashed" in own.types())
        await until(lambda: "document.trashed" in streams[reader.id].types())
        await until(lambda: "document.trashed" in streams[admin.id].types())
        await asyncio.sleep(0.1)
        assert own.events[-1] == {**own.events[-1], "type": "document.trashed"}
        assert "readers" not in own.events[-1] and "readers" not in streams[reader.id].events[-1]
        assert streams[stranger.id].events == []

        close_event_streams(api.app)
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)


async def test_the_end_of_a_training_reaches_every_user(api: Api) -> None:
    user, admin = await api.user(), await api.admin()
    async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
        streams, tasks = await listening(client, (user, admin))
        async with api.container.unit_of_work() as uow:
            await uow.outbox.add([ClassifierTrained(occurred_at=NOW, number=4, examples=120)])
            await uow.commit()
        await until(
            lambda: all(stream.types() == ["classifier.trained"] for stream in streams.values())
        )
        event = streams[user.id].events[0]
        assert (event["number"], event["examples"]) == (4, 120)
        assert "document_id" not in event
        close_event_streams(api.app)
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)


async def test_the_end_of_a_fetch_or_a_scan_reaches_who_manages_the_intake(api: Api) -> None:
    user, admin = await api.user(), await api.admin()
    mailbox, folder = MailboxId(new_id()), IntakeFolderId(new_id())
    async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
        streams, tasks = await listening(client, (user, admin))
        async with api.container.unit_of_work() as uow:
            await uow.outbox.add(
                [
                    MailboxFetched(occurred_at=NOW, mailbox_id=mailbox, mails=3, later=1),
                    IntakeFolderScanned(occurred_at=NOW, folder_id=folder, files=2),
                    ClassifierTrained(occurred_at=NOW, number=5, examples=9),
                ]
            )
            await uow.commit()
        await until(lambda: streams[user.id].types() == ["classifier.trained"])
        heard = ["mailbox.fetched", "intake_folder.scanned", "classifier.trained"]
        await until(lambda: streams[admin.id].types() == heard)
        fetched, scanned, _ = streams[admin.id].events
        assert (fetched["mailbox_id"], fetched["mails"], fetched["later"]) == (str(mailbox), 3, 1)
        assert (scanned["folder_id"], scanned["files"]) == (str(folder), 2)
        close_event_streams(api.app)
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)


async def test_a_changed_proposal_reaches_who_decides_and_who_proposed_it(api: Api) -> None:
    """Who may create its kind, and its proposers, hear of it; with the kind, without who."""
    admin, kim, other = await api.admin(), await api.user("kim"), await api.user("other")
    proposal = ProposalId(new_id())
    async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
        streams, tasks = await listening(client, (admin, kim, other))
        async with api.container.unit_of_work() as uow:
            await uow.outbox.add(
                [
                    ProposalChanged(
                        occurred_at=NOW,
                        proposal_id=proposal,
                        proposal_kind=ProposalKind.CONTACT,
                        proposers=(kim.id,),
                    ),
                    ClassifierTrained(occurred_at=NOW, number=5, examples=9),
                ]
            )
            await uow.commit()
        await until(lambda: streams[other.id].types() == ["classifier.trained"])
        heard = ["proposal.changed", "classifier.trained"]
        await until(lambda: streams[admin.id].types() == heard)
        await until(lambda: streams[kim.id].types() == heard)
        event = streams[kim.id].events[0]
        assert (event["proposal_id"], event["proposal_kind"]) == (str(proposal), "contact")
        assert "proposers" not in event
        close_event_streams(api.app)
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)


async def test_a_stream_for_one_document(api: Api) -> None:
    owner, stranger = await api.user(), await api.user()
    async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
        files = {"file": ("scan.pdf", (SAMPLES / "scan.pdf").read_bytes(), "x/y")}
        first = (await client.post(f"{PREFIX}/documents", files=files, headers=auth(owner))).json()
        other = {"file": ("photo.jpg", (SAMPLES / "photo.jpg").read_bytes(), "x/y")}
        await asyncio.sleep(0.1)  # the received events of both are delivered before listening

        hidden = await client.get(
            EVENTS, params={"document_id": first["id"]}, headers=auth(stranger)
        )
        assert hidden.status_code == 404

        stream = Stream()
        task = asyncio.create_task(listen(client, owner, stream, document_id=first["id"]))
        await asyncio.wait_for(stream.ready.wait(), timeout=5)
        await client.post(f"{PREFIX}/documents", files=other, headers=auth(owner))
        await api.drain()
        await until(lambda: stream.types().count("document.lane_changed") == 1)
        assert {event["document_id"] for event in stream.events} == {first["id"]}
        close_event_streams(api.app)
        await asyncio.wait_for(task, timeout=5)


async def test_a_user_holds_a_bounded_number_of_streams(api: Api) -> None:
    user, other = await api.user(), await api.user()
    hub: EventHub = api.app.state.hub
    async with AsyncExitStack() as held:
        for _ in range(MAX_STREAMS):
            await held.enter_async_context(heard_by(hub, Actor(user.id)))
        async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
            refused = await client.get(EVENTS, headers=auth(user))
            assert refused.status_code == 429
            assert refused.json()["reason"]["code"] == "too_many_streams"
            assert refused.json()["reason"]["params"] == {"max": MAX_STREAMS}
            assert int(refused.headers["Retry-After"]) > 0
            _, (task,) = await listening(client, (other,))  # each user counts on their own
            close_event_streams(api.app)
            await asyncio.wait_for(task, timeout=5)
    assert places_held(hub, user) == 0


async def test_simultaneous_streams_keep_to_the_bound(api: Api) -> None:
    """The place is taken when the request is checked, not once the stream listens:
    forty requests at once open ten streams; a check that fails before the stream frees its
    place."""
    user = await api.user()
    hub: EventHub = api.app.state.hub
    limits = httpx2.Limits(max_connections=100)
    async with (
        serving(api.app) as url,
        httpx2.AsyncClient(base_url=url, timeout=10, limits=limits) as client,
    ):
        hidden = {"document_id": str(new_id())}
        for _ in range(MAX_STREAMS + 1):
            missing = await client.get(EVENTS, params=hidden, headers=auth(user))
            assert missing.status_code == 404
        assert places_held(hub, user) == 0
        streams = [Stream() for _ in range(4 * MAX_STREAMS)]
        tasks = [asyncio.create_task(listen(client, user, stream)) for stream in streams]
        for stream in streams:
            await asyncio.wait_for(stream.ready.wait(), timeout=10)
        statuses = [stream.status for stream in streams]
        assert (statuses.count(200), statuses.count(429)) == (MAX_STREAMS, 3 * MAX_STREAMS)
        assert places_held(hub, user) == MAX_STREAMS
        close_event_streams(api.app)
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=10)
    assert places_held(hub, user) == 0


async def test_a_stream_ends_when_its_token_is_revoked() -> None:
    async with api_with(recheck=timedelta(milliseconds=200)) as api:
        user = await api.admin()
        [token] = await api.services.auth.list_api_tokens(Actor(user.id))
        async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
            _, (task,) = await listening(client, (user,))
            await api.services.auth.revoke_api_token(Actor(user.id), token.id)
            await asyncio.wait_for(task, timeout=5)  # the server ended the stream


async def test_a_quiet_stream_pings() -> None:
    # Lekto's own keep-alive, not FastAPI's (`.knowledge/closed/events-keep-alive.md`).
    async with api_with(keep_alive=timedelta(milliseconds=100)) as api:
        user = await api.user()
        async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
            streams, (task,) = await listening(client, (user,))
            await until(lambda: streams[user.id].pings >= 2)
            assert streams[user.id].events == []
            close_event_streams(api.app)
            await asyncio.wait_for(task, timeout=5)


async def test_a_listener_pings_only_after_a_silence() -> None:
    """Events keep a listener from pinging, a silence of `keep_alive` makes it ping. Checked by
    the times the items came (the listener's clock), not by their order."""
    listener = Listener(Actor(UserId(new_id())), None)
    keep_alive = timedelta(milliseconds=100)
    event = MailboxFetched(occurred_at=NOW, mailbox_id=MailboxId(new_id()), mails=1, later=0)
    loop = asyncio.get_running_loop()
    got: list[tuple[float, object]] = []

    async def collect() -> None:
        async for item in listener.events(allowed, timedelta(seconds=30), keep_alive):
            got.append((loop.time(), item))

    async def allowed() -> bool:
        return True

    started = loop.time()
    task = asyncio.create_task(collect())
    for _ in range(8):  # an event every 25 ms, for longer than `keep_alive`
        listener.offer(event)
        await asyncio.sleep(0.025)
    await until(lambda: got and got[-1][1] is None)  # silent at last: it pings
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert [item for _, item in got if item is not None] == [event] * 8
    for (before, _), (at, item) in itertools.pairwise([(started, None), *got]):
        if item is None:
            assert at - before >= keep_alive.total_seconds(), "a ping without a silence"


def test_the_stream_names_its_keep_alive() -> None:
    assert timedelta(seconds=15) == STREAM_KEEP_ALIVE
    paths: Any = openapi_document()["paths"]
    description = paths["/api/v1/events"]["get"]["description"]
    assert "sends the comment `: ping` every 15 seconds" in description
    assert "30 seconds of silence" in description


async def test_the_meaning_of_a_query_reaches_only_its_searcher() -> None:
    """A search whose meaning was not ready in time answers by words with `meaning_pending`;
    once the meaning is ready, `search.meaning_ready` with the query reaches the searcher's
    stream, not another user's, and the same search takes the meaning into account."""

    class Gated:
        model = "fake-embeddings 1"

        def __init__(self) -> None:
            self.gate = asyncio.Event()

        async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
            await self.gate.wait()
            return await FakeEmbeddings(model=self.model).embed(texts)

    gated = Gated()
    settings = settings_of(search_embed_timeout=timedelta(milliseconds=50))
    async with api_with(adapters={"embeddings": gated}, settings=settings) as api:
        searcher, other = await api.admin(), await api.user()
        async with serving(api.app) as url, httpx2.AsyncClient(base_url=url, timeout=10) as client:
            streams, tasks = await listening(client, (searcher, other))
            query = {"q": "Weihnachtsgeld"}
            first = await client.post(
                f"{PREFIX}/documents/search", json=query, headers=auth(searcher)
            )
            assert first.status_code == 200, first.text
            body = first.json()
            assert (body["mode"], body["meaning_pending"]) == ("words", True)
            assert body["reason"]["code"] == "search_embed_timeout"
            gated.gate.set()
            await until(lambda: streams[searcher.id].types() == ["search.meaning_ready"])
            event = streams[searcher.id].events[0]
            assert event["query"] == "Weihnachtsgeld"
            assert "user_id" not in event and "document_id" not in event
            again = await client.post(
                f"{PREFIX}/documents/search", json=query, headers=auth(searcher)
            )
            assert (again.json()["mode"], again.json()["reason"]) == ("hybrid", None)
            warm = await client.post(f"{PREFIX}/documents/search/warm", headers=auth(searcher))
            assert warm.status_code == 204
            await asyncio.sleep(0.1)
            assert streams[other.id].events == []
            close_event_streams(api.app)
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)


class _Readers:
    """Stands in for the documents service: who may read which document."""

    def __init__(self, readers: dict[DocumentId, set[UserId]]) -> None:
        self._readers = readers

    async def filter_readers(
        self, id: DocumentId, candidates: set[Actor], *, editing: bool = False
    ) -> set[Actor]:
        readers = self._readers.get(id, set())
        return {candidate for candidate in candidates if candidate.id in readers}

    async def who_may(self, candidates: set[Actor], right: TokenRight) -> set[Actor]:
        return set()


async def test_a_relation_reaches_only_who_reads_both_documents() -> None:
    """The friend reads the invoice, not the reminder that refers to it: the invoice's
    `document.updated` with `relations` reaches only the owner, without the other end."""
    owner, friend = UserId(new_id()), UserId(new_id())
    invoice, reminder = DocumentId(new_id()), DocumentId(new_id())
    hub = EventHub(_Readers({invoice: {owner, friend}, reminder: {owner}}))  # type: ignore[arg-type]
    event = DocumentUpdated(
        document_id=invoice, occurred_at=NOW, fields=("relations",), related=reminder
    )
    async with heard_by(hub, Actor(owner)) as mine, heard_by(hub, Actor(friend)) as theirs:
        await hub.handle(event)
        assert (mine.queue.qsize(), theirs.queue.qsize()) == (1, 0)
    assert "related" not in message(event)


async def test_a_token_hears_what_its_rights_open(api: Api) -> None:
    """A stream through a token hears of another user's documents only with
    `admin:documents_all`, of a fetched mailbox only with `manage:intake`, of a training only
    with `system:read` (`.knowledge/plans/token-rights.md`)."""
    admin, owner = await api.admin(), await api.user()
    hub = EventHub(api.services.documents)
    files = {"file": ("scan.pdf", (SAMPLES / "scan.pdf").read_bytes(), "application/pdf")}
    uploaded = await api.client.post(f"{PREFIX}/documents", files=files, headers=auth(owner))
    document = DocumentId(UUID(uploaded.json()["id"]))
    reading = frozenset({TokenRight.DOCUMENTS_READ})
    every = reading | {TokenRight.ADMIN_DOCUMENTS_ALL, TokenRight.MANAGE_INTAKE}
    every |= {TokenRight.SYSTEM_READ}
    async with (
        heard_by(hub, Actor(admin.id, reading)) as narrow,
        heard_by(hub, Actor(admin.id, every)) as wide,
    ):
        await hub.handle(DocumentUpdated(document_id=document, occurred_at=NOW, fields=("title",)))
        await hub.handle(MailboxFetched(occurred_at=NOW, mailbox_id=MailboxId(new_id()), mails=1))
        await hub.handle(ClassifierTrained(occurred_at=NOW, number=1, examples=2))
        assert (narrow.queue.qsize(), wide.queue.qsize()) == (0, 3)


async def test_the_review_of_a_green_document_reaches_its_editors_only(api: Api) -> None:
    """A reader keeps a green document under a rule's review, but its `document.review_required`
    and `document.confirmed` reach only who may edit it; its other events reach the reader as
    before. Of a yellow document a reader hears nothing: a reader reads green documents only."""
    owner, reader, admin = await api.user(), await api.user(), await api.admin()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    green = builders.processed(owner, shared)
    yellow = builders.processed(owner, shared, {Node.JUDGE: UNCERTAIN})
    async with api.container.unit_of_work() as uow:
        await uow.documents.add(green)
        await uow.documents.add(yellow)
        await uow.commit()
    review = RuleReview(written("check").by_rule("Audit"), RuleId(new_id()), 1, NOW)
    green.ask_review([review], NOW)
    green.confirm_review(NOW)
    events = [
        *green.pull_events(),
        DocumentUpdated(document_id=green.id, occurred_at=NOW, fields=("title",)),
        ReviewRequired(document_id=yellow.id, occurred_at=NOW, lane=Lane.YELLOW),
    ]
    hub = EventHub(api.services.documents)
    async with (
        heard_by(hub, Actor(owner.id)) as editing,
        heard_by(hub, Actor(reader.id)) as reading,
        heard_by(hub, Actor(admin.id)) as administering,
    ):
        for event in events:
            await hub.handle(event)

        def heard(listener: Listener) -> list[str]:
            items = [listener.queue.get_nowait() for _ in range(listener.queue.qsize())]
            return [item.type for item in items if isinstance(item, DomainEvent)]

        everything = [
            "document.review_required",
            "document.confirmed",
            "document.updated",
            "document.review_required",
        ]
        assert heard(editing) == heard(administering) == everything
        assert heard(reading) == ["document.updated"]
    assert "review" not in message(events[1])


async def test_a_changed_resubmission_reaches_its_editors_only(api: Api) -> None:
    """Setting a resubmission, putting it off ("later") and clearing it by confirming send
    `document.updated` with `resubmission`: it reaches who may edit the document, not who only
    reads it, and the other changes reach both."""
    owner, reader, admin = await api.user(), await api.user(), await api.admin()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    green = builders.processed(owner, shared)
    async with api.container.unit_of_work() as uow:
        await uow.documents.add(green)
        await uow.commit()
    today, week = NOW.date(), NOW.date() + timedelta(days=7)

    def resubmission(day: date) -> Resubmission:
        return Resubmission(day=day, note="Call the landlord", at=NOW, by=owner.id)

    green.resubmit(resubmission(today), NOW)
    green.later(resubmission(week), set(), today, NOW)
    green.clear_due_resubmission(week, NOW)
    events = [
        *green.pull_events(),
        DocumentUpdated(document_id=green.id, occurred_at=NOW, fields=("title",)),
    ]
    hub = EventHub(api.services.documents)
    async with (
        heard_by(hub, Actor(owner.id)) as editing,
        heard_by(hub, Actor(reader.id)) as reading,
        heard_by(hub, Actor(admin.id)) as administering,
    ):
        for event in events:
            await hub.handle(event)

        def heard(listener: Listener) -> list[object]:
            items = [listener.queue.get_nowait() for _ in range(listener.queue.qsize())]
            return [message(item)["fields"] for item in items if isinstance(item, DomainEvent)]

        changed = [["resubmission"]] * 3 + [["title"]]
        assert heard(editing) == heard(administering) == changed
        assert heard(reading) == [["title"]]


async def test_the_day_of_a_resubmission_reaches_its_editors_only(api: Api) -> None:
    """`document.date_reached` of the resubmission reaches who may edit the document; of the
    retention date, its reader too."""
    owner, reader, admin = await api.user(), await api.user(), await api.admin()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    green = builders.processed(owner, shared)
    async with api.container.unit_of_work() as uow:
        await uow.documents.add(green)
        await uow.commit()
    events = [
        DateReached(document_id=green.id, occurred_at=NOW, date=name, day=NOW.date())
        for name in ("resubmission", "retention")
    ]
    hub = EventHub(api.services.documents)
    async with (
        heard_by(hub, Actor(owner.id)) as editing,
        heard_by(hub, Actor(reader.id)) as reading,
        heard_by(hub, Actor(admin.id)) as administering,
    ):
        for event in events:
            await hub.handle(event)

        def heard(listener: Listener) -> list[object]:
            items = [listener.queue.get_nowait() for _ in range(listener.queue.qsize())]
            return [message(item)["date"] for item in items if isinstance(item, DomainEvent)]

        assert heard(editing) == heard(administering) == ["resubmission", "retention"]
        assert heard(reading) == ["retention"]
