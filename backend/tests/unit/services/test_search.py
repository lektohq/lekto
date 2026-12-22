"""Searching: what the caller may read, checked in the index and again in the database.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakeEmbeddings, ManualClock
from lekto.core.domain.document_facts import FactCriterion
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import (
    AuthenticationError,
    EmbeddingsError,
    NotFoundError,
    PermissionDeniedError,
    SearchUnavailableError,
    ValidationError,
)
from lekto.core.domain.events import SearchMeaningReady
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentId, TagId, new_id
from lekto.core.domain.labels import grid_layout
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.ports.embeddings import EmbeddingResult, Embeddings
from lekto.core.ports.repository import DocumentFilter, Expiry
from lekto.core.ports.search_index import SearchHit, SearchQuery, SearchResult, TextMatch
from lekto.core.services import search as search_module
from lekto.core.services.fact_decisions import FactAction, FactDecision
from lekto.core.services.objects import structure_key, text_key
from lekto.core.services.search import (
    KEEP_VECTORS,
    WARM_EVERY,
    SearchMode,
    SearchPolicy,
    SearchService,
)
from tests import builders
from tests.builders import UNCERTAIN, Returns
from tests.unit.services.search_support import BrokenEmbeddings, Setup
from tests.unit.services.support import World


class Gated:
    """An embedding service that answers once its gate is open (a model being loaded)."""

    model = "fake-embeddings 1"

    def __init__(self, *, fails: bool = False) -> None:
        self.gate = asyncio.Event()
        self.calls: list[list[str]] = []
        self._fails = fails

    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        self.calls.append(list(texts))
        await self.gate.wait()
        if self._fails:
            raise EmbeddingsError("the model could not be loaded")
        return await FakeEmbeddings(model=self.model).embed(texts)


@dataclass
class Scene:
    setup: Setup
    owner: User
    reader: User
    stranger: User
    shared: Space
    shared_document: Document
    private_document: Document

    def search(
        self, policy: SearchPolicy | None = None, embeddings: Embeddings | str | None = "same"
    ) -> SearchService:
        used = self.setup.embeddings if isinstance(embeddings, str) else embeddings
        return SearchService(
            self.setup.world.uow,
            self.setup.world.clock,
            self.setup.index,
            policy or builders.SEARCH,
            embeddings=used,
            zone=self.setup.world.zone,
        )

    async def ids(
        self, user: User, text: str, filter: DocumentFilter | None = None
    ) -> set[DocumentId]:
        page = await self.search(embeddings=None).search(Actor(user.id), text, filter)
        return {item.document.id for item in page.items}


@pytest.fixture
async def scene(world: World) -> Scene:
    setup = Setup(world)
    owner, reader = await world.user("owner"), await world.user("reader")
    stranger = await world.user("stranger")
    shared = await world.spaces.create(Actor(owner.id), "Household")
    await world.spaces.set_member(Actor(owner.id), shared.id, reader.id, SpaceRole.READ)
    shared_document = await setup.document(owner, "Stromrechnung September")
    await world.documents.move(Actor(owner.id), shared_document.id, shared.id)
    private_document = await setup.document(owner, "Mietvertrag Wohnung")
    await setup.settle()
    return Scene(setup, owner, reader, stranger, shared, shared_document, private_document)


async def test_the_owner_finds_everything_in_any_lane(scene: Scene) -> None:
    assert await scene.ids(scene.owner, "Stromrechnung") == {scene.shared_document.id}
    assert await scene.ids(scene.owner, "Mietvertrag") == {scene.private_document.id}
    await scene.setup.world.pipeline().reprocess_from(
        Actor(scene.owner.id), scene.private_document.id, Node.JUDGE
    )
    await scene.setup.settle(
        pipeline_service=scene.setup.world.pipeline({Node.JUDGE: Returns(UNCERTAIN)})
    )
    assert await scene.ids(scene.owner, "Mietvertrag") == {scene.private_document.id}


async def test_hits_say_whether_they_stand_in_the_callers_inbox(scene: Scene) -> None:
    """New for its owner until they see it; never for someone it is shared with."""
    search = scene.search(embeddings=None)

    async def in_inbox(user: User) -> list[bool]:
        page = await search.search(Actor(user.id), "Stromrechnung")
        return [item.in_inbox for item in page.items]

    assert await in_inbox(scene.owner) == [True]
    assert await in_inbox(scene.reader) == [False]
    await scene.setup.world.inbox.mark_seen(Actor(scene.owner.id), scene.shared_document.id)
    assert await in_inbox(scene.owner) == [False]


async def test_others_find_green_documents_of_shared_spaces_only(scene: Scene) -> None:
    assert await scene.ids(scene.reader, "Stromrechnung") == {scene.shared_document.id}
    assert await scene.ids(scene.reader, "Mietvertrag") == set()
    assert await scene.ids(scene.stranger, "Stromrechnung") == set()
    assert await scene.ids(scene.stranger, "Mietvertrag") == set()


async def test_meaning_finds_only_what_the_caller_may_read(scene: Scene) -> None:
    """Vectors rank every document of the index; the rights hold for them too."""
    for user, expected in (
        (scene.owner, {scene.shared_document.id, scene.private_document.id}),
        (scene.reader, {scene.shared_document.id}),
        (scene.stranger, set()),
    ):
        page = await scene.search().search(Actor(user.id), "Stromrechnung", semantic_ratio=1.0)
        assert page.semantic
        assert {item.document.id for item in page.items} == expected


async def test_a_yellow_document_is_not_found_by_others(scene: Scene) -> None:
    await scene.setup.world.pipeline().reprocess_from(
        Actor(scene.owner.id), scene.shared_document.id, Node.JUDGE
    )
    await scene.setup.settle(
        pipeline_service=scene.setup.world.pipeline({Node.JUDGE: Returns(UNCERTAIN)})
    )
    assert await scene.ids(scene.reader, "Stromrechnung") == set()
    assert await scene.ids(scene.owner, "Stromrechnung") == {scene.shared_document.id}


async def test_a_withdrawn_share_hides_the_documents_at_once(scene: Scene) -> None:
    await scene.setup.world.spaces.remove_member(
        Actor(scene.owner.id), scene.shared.id, scene.reader.id
    )
    assert await scene.ids(scene.reader, "Stromrechnung") == set()


async def test_the_database_is_asked_again_when_the_index_is_behind(scene: Scene) -> None:
    world = scene.setup.world
    # Changes the index has not heard of yet: no event is delivered, no job runs.
    await world.pipeline().reprocess_from(
        Actor(scene.owner.id), scene.shared_document.id, Node.JUDGE
    )
    await world.drain(world.pipeline({Node.JUDGE: Returns(UNCERTAIN)}))
    state = await scene.setup.index.state(scene.shared_document.id)
    assert state is not None
    assert scene.setup.entry(scene.shared_document.id).lane_value == "green"  # the index is behind
    assert await scene.ids(scene.reader, "Stromrechnung") == set()

    await world.documents.move(Actor(scene.owner.id), scene.private_document.id, scene.shared.id)
    assert scene.setup.entry(scene.private_document.id).space_id != scene.shared.id
    assert await scene.ids(scene.reader, "Mietvertrag") == set()  # not in the index for reader


async def test_a_document_moved_out_of_a_shared_space_is_dropped(scene: Scene) -> None:
    world = scene.setup.world
    private = await world.spaces.create(Actor(scene.owner.id), "Private")
    await world.documents.move(Actor(scene.owner.id), scene.shared_document.id, private.id)
    assert scene.setup.entry(scene.shared_document.id).space_id == scene.shared.id  # still
    assert await scene.ids(scene.reader, "Stromrechnung") == set()


async def test_a_deleted_document_is_dropped(scene: Scene) -> None:
    await scene.setup.world.documents.delete(Actor(scene.owner.id), scene.shared_document.id)
    assert scene.shared_document.id in scene.setup.index.documents  # not removed yet
    assert await scene.ids(scene.owner, "Stromrechnung") == set()


async def test_the_filter_is_applied_to_the_database_state_too(scene: Scene) -> None:
    world = scene.setup.world
    admin = await world.user(role=Role.ADMIN)
    contact = await world.master_data.create_contact(Actor(admin.id), "Stadtwerke")
    await world.documents.change_metadata(
        Actor(scene.owner.id), scene.shared_document.id, DocumentChanges(contact_id=contact.id)
    )
    await scene.setup.settle()
    only = DocumentFilter(contacts=frozenset({contact.id}))
    assert await scene.ids(scene.owner, "Stromrechnung", only) == {scene.shared_document.id}
    # The index still says the contact.
    await world.documents.change_metadata(
        Actor(scene.owner.id), scene.shared_document.id, DocumentChanges(contact_id=None)
    )
    assert await scene.ids(scene.owner, "Stromrechnung", only) == set()


async def test_the_search_tells_hidden_and_expired_documents_apart(scene: Scene) -> None:
    actor = Actor(scene.owner.id)
    documents = scene.setup.world.documents
    await documents.hide(actor, scene.private_document.id)
    await documents.set_retention(actor, scene.shared_document.id, date(2020, 1, 1))
    await scene.setup.settle()
    hidden, shown = DocumentFilter(hidden=True), DocumentFilter(hidden=False)
    assert await scene.ids(scene.owner, "Mietvertrag", hidden) == {scene.private_document.id}
    assert await scene.ids(scene.owner, "Stromrechnung", hidden) == set()
    assert await scene.ids(scene.owner, "Mietvertrag", shown) == set()
    assert await scene.ids(scene.owner, "Stromrechnung", shown) == {scene.shared_document.id}
    today = date(2026, 1, 1)
    expired, kept = (
        DocumentFilter(expiry=Expiry(today, True)),
        DocumentFilter(expiry=Expiry(today, False)),
    )
    assert await scene.ids(scene.owner, "Stromrechnung", expired) == {scene.shared_document.id}
    assert await scene.ids(scene.owner, "Mietvertrag", expired) == set()
    assert await scene.ids(scene.owner, "Stromrechnung", kept) == set()
    assert await scene.ids(scene.owner, "Mietvertrag", kept) == {scene.private_document.id}


async def test_the_search_counts_expired_from_the_day_in_the_zone_of_tz(scene: Scene) -> None:
    """Kept until 7 October, it has expired at `LATE`, in UTC still the 6th."""
    world, document = scene.setup.world, scene.private_document
    until = date(2026, 10, 7)
    await world.documents.set_retention(Actor(scene.owner.id), document.id, until)
    await scene.setup.settle()
    expired = DocumentFilter(expired=True)
    assert await scene.ids(scene.owner, "Mietvertrag", expired) == set()
    world.clock.set(builders.LATE)
    assert await scene.ids(scene.owner, "Mietvertrag", expired) == {document.id}


async def test_a_deactivated_user_finds_nothing(scene: Scene) -> None:
    admin = await scene.setup.world.user(role=Role.ADMIN)
    await scene.setup.world.users.update(Actor(admin.id), scene.reader.id, active=False)
    with pytest.raises(AuthenticationError):
        await scene.ids(scene.reader, "Stromrechnung")


async def test_the_page_carries_access_score_and_snippet(scene: Scene) -> None:
    page = await scene.search().search(Actor(scene.reader.id), "Stromrechnung")
    (item,) = page.items
    assert item.access is SpaceRole.READ
    assert item.score is not None
    assert any(segment.match for segment in item.snippet)
    owner_page = await scene.search().search(Actor(scene.owner.id), "Stromrechnung")
    assert owner_page.items[0].access is SpaceRole.EDIT


async def test_paging_goes_through_all_hits(scene: Scene) -> None:
    for number in range(4):
        await scene.setup.document(scene.owner, f"Rechnung {number} Telefon")
    seen: list[object] = []
    offset: int | None = 0
    pages = 0
    while offset is not None:
        page = await scene.search(embeddings=None).search(
            Actor(scene.owner.id), "Rechnung", offset=offset, limit=2
        )
        seen += [item.document.id for item in page.items]
        offset = page.next_offset
        pages += 1
    assert len(seen) == len(set(seen)) == 5  # four new ones and the Stromrechnung
    assert pages == 3


async def test_what_the_index_does_not_hold_is_checked_and_counted_exactly(
    scene: Scene,
) -> None:
    world = scene.setup.world
    numbers = []
    for number in range(5):
        document = await scene.setup.document(scene.owner, f"Rechnung {number} Telefon")
        numbers.append(document.id)
    await world.documents.move(Actor(scene.owner.id), numbers[0], scene.shared.id)
    await scene.setup.settle()
    left_out = DocumentFilter(not_spaces=frozenset({scene.shared.id}))
    seen: list[DocumentId] = []
    offset: int | None = 0
    while offset is not None:
        page = await scene.search(embeddings=None).search(
            Actor(scene.owner.id), "Rechnung", left_out, offset=offset, limit=2
        )
        assert page.estimated_total == 4
        seen += [item.document.id for item in page.items]
        offset = page.next_offset
    assert set(seen) == set(numbers[1:])
    assert len(seen) == 4


async def test_the_search_asks_the_inbox_in_the_database(scene: Scene) -> None:
    """The inbox is the database's alone, not the index's: the search asks it there."""
    world = scene.setup.world
    actor = Actor(scene.owner.id)
    numbers = [
        (await scene.setup.document(scene.owner, f"Rechnung {number} Telefon")).id
        for number in range(3)
    ]
    await world.inbox.mark_seen(actor, numbers[1])  # out of the inbox
    await scene.setup.settle()
    service = scene.search(embeddings=None)
    outside = await service.search(actor, "Rechnung", in_inbox=False)
    inside = await service.search(actor, "Rechnung", in_inbox=True)
    assert [item.document.id for item in outside.items] == [numbers[1]]
    assert not outside.items[0].in_inbox
    assert {item.document.id for item in inside.items} == {
        numbers[0],
        numbers[2],
        scene.shared_document.id,
    }
    assert all(item.in_inbox for item in inside.items)


async def test_a_checked_total_counts_beyond_what_the_pages_reach(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_module, "MAX_HITS", 3)  # stands for 1,000: six for 6,000
    for number in range(6):
        await scene.setup.document(scene.owner, f"Zebrastreifen {number}")
    await scene.setup.settle()
    service = scene.search(embeddings=None)
    plain = await service.search(Actor(scene.owner.id), "Zebrastreifen")
    # Leaves out a space none of the hits lies in: the same documents, checked.
    nothing_left_out = DocumentFilter(not_spaces=frozenset({scene.shared.id}))
    checked = await service.search(Actor(scene.owner.id), "Zebrastreifen", nothing_left_out)
    assert plain.estimated_total == checked.estimated_total == 6
    assert not checked.total_at_least
    assert (len(checked.items), checked.next_offset) == (3, None)
    assert all(any(part.match for part in item.snippet) for item in checked.items)


async def test_a_checked_total_beyond_the_hits_checked_is_a_lower_bound(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_module, "MAX_CHECKED", 4)  # stands for 10,000
    for number in range(6):
        await scene.setup.document(scene.owner, f"Zebrastreifen {number}")
    await scene.setup.settle()
    service = scene.search(embeddings=None)
    actor = Actor(scene.owner.id)
    left_out = DocumentFilter(not_spaces=frozenset({scene.shared.id}))
    checked = await service.search(actor, "Zebrastreifen", left_out)
    assert (checked.estimated_total, checked.total_at_least) == (4, True)
    plain = await service.search(actor, "Zebrastreifen")
    assert (plain.estimated_total, plain.total_at_least) == (6, False)
    # An action on all hits needs them all known.
    assert len(await service.hits(actor, "Zebrastreifen", left_out)) == 4
    with pytest.raises(ValidationError) as refused:
        await service.hits(actor, "Zebrastreifen", left_out, complete=True)
    assert refused.value.reason == because(ReasonCode.BULK_SEARCH_TOO_WIDE, max=4)
    assert len(await service.hits(actor, "Zebrastreifen", complete=True)) == 6


async def test_a_checked_search_counts_the_hits_of_the_words_it_keeps(scene: Scene) -> None:
    """With the meaning, the hits beyond those of the words were found by it alone; the words'
    total counts the hits of the words the filter keeps, as the total does."""
    third = await scene.setup.document(scene.owner, "Wasserrechnung Oktober")
    found = [scene.shared_document.id, scene.private_document.id, third.id]

    class Spy:
        """The words find the shared document alone, the meaning two more."""

        async def search(self, query: SearchQuery) -> SearchResult:
            hits = [
                SearchHit(
                    id=id,
                    version=1,
                    score=None,
                    snippet=(),
                    worded=id == scene.shared_document.id,
                )
                for id in found
                if query.among is None or id in query.among
            ]
            return SearchResult(hits=hits, estimated_total=3, semantic=True, word_total=1)

    index: Any = Spy()
    service = SearchService(
        scene.setup.world.uow,
        scene.setup.world.clock,
        index,
        builders.SEARCH,
        zone=scene.setup.world.zone,
    )
    actor = Actor(scene.owner.id)
    kept = await service.search(
        actor, "Strom", DocumentFilter(not_tags=frozenset({TagId(new_id())}))
    )
    assert (kept.estimated_total, kept.word_total) == (3, 1)
    # Left out by the filter: the one hit of the words. What stays was found by the meaning.
    left_out = DocumentFilter(not_spaces=frozenset({scene.shared.id}))
    page = await service.search(actor, "Strom", left_out)
    assert {item.document.id for item in page.items} == {scene.private_document.id, third.id}
    assert (page.estimated_total, page.word_total) == (2, 0)


async def test_a_page_with_dropped_hits_still_leads_to_the_next(scene: Scene) -> None:
    world = scene.setup.world
    for number in range(3):
        await scene.setup.document(scene.owner, f"Rechnung {number}")
    first = await scene.search().search(Actor(scene.owner.id), "Rechnung", limit=1)
    await world.documents.delete(Actor(scene.owner.id), first.items[0].document.id)
    page = await scene.search().search(Actor(scene.owner.id), "Rechnung", limit=1)
    assert page.next_offset == 1  # the index still counts the deleted one
    assert page.items == [] or page.items[0].document.id != first.items[0].document.id


async def test_paging_stops_at_the_hits_an_index_can_reach(scene: Scene) -> None:
    far = await scene.search().search(Actor(scene.owner.id), "Stromrechnung", offset=1000)
    assert (far.items, far.next_offset) == ([], None)
    near = await scene.search().search(Actor(scene.owner.id), "Stromrechnung", offset=995, limit=20)
    assert near.next_offset is None


async def test_a_search_with_meaning_pages_on_whatever_the_words_estimate(scene: Scene) -> None:
    class Estimating(type(scene.setup.index)):  # type: ignore[misc]
        """An index whose estimate of the hits is the page it has just given."""

        async def search(self, query: SearchQuery) -> SearchResult:
            result = await super().search(query)
            return SearchResult(
                hits=result.hits, estimated_total=len(result.hits), semantic=result.semantic
            )

    index = Estimating()
    index.replace_all(dict(scene.setup.index.documents))
    service = SearchService(
        scene.setup.world.uow,
        scene.setup.world.clock,
        index,
        builders.SEARCH,
        embeddings=scene.setup.embeddings,
        zone=scene.setup.world.zone,
    )
    with_meaning = await service.search(
        Actor(scene.owner.id), "Rechnung", limit=1, semantic_ratio=0.5
    )
    assert (with_meaning.semantic, with_meaning.next_offset) == (True, 1)
    words = await service.search(Actor(scene.owner.id), "Rechnung", limit=1, semantic_ratio=0)
    assert (words.semantic, words.next_offset) == (False, None)


async def test_a_query_vector_of_another_length_goes_by_words(scene: Scene) -> None:
    service = scene.search(replace(builders.SEARCH, dimensions=3))  # the fake vectors have more
    page = await service.search(Actor(scene.owner.id), "Stromrechnung", semantic_ratio=0.5)
    assert page.semantic is False
    assert page.reason == because(ReasonCode.SEARCH_EMBED_DIMENSIONS, got=16, wanted=3)
    assert [item.document.id for item in page.items] == [scene.shared_document.id]


async def test_with_embeddings_the_meaning_takes_part(scene: Scene) -> None:
    embeddings = scene.setup.embeddings
    assert isinstance(embeddings, FakeEmbeddings)
    before = len(embeddings.calls)
    page = await scene.search().search(Actor(scene.owner.id), "Stromrechnung")
    assert page.semantic
    assert embeddings.calls[before:] == [["Stromrechnung"]]


async def test_the_query_gets_its_prefix(scene: Scene) -> None:
    embeddings = scene.setup.embeddings
    assert isinstance(embeddings, FakeEmbeddings)
    await scene.search(replace(builders.SEARCH, query_prefix="query: ")).search(
        Actor(scene.owner.id), "Strom"
    )
    assert embeddings.calls[-1] == ["query: Strom"]


async def test_a_ratio_of_zero_embeds_nothing(scene: Scene) -> None:
    embeddings = scene.setup.embeddings
    assert isinstance(embeddings, FakeEmbeddings)
    before = len(embeddings.calls)
    page = await scene.search().search(Actor(scene.owner.id), "Strom", semantic_ratio=0)
    assert (page.mode, page.reason) == (SearchMode.WORDS, None)  # asked for: no reason
    assert len(embeddings.calls) == before


async def test_without_embeddings_it_is_full_text(scene: Scene) -> None:
    page = await scene.search(embeddings=None).search(Actor(scene.owner.id), "Stromrechnung")
    assert (page.mode, page.reason) == (
        SearchMode.WORDS,
        because(ReasonCode.SEARCH_NO_EMBEDDINGS),
    )
    assert [item.document.id for item in page.items] == [scene.shared_document.id]


async def test_a_down_embedding_service_leaves_full_text(scene: Scene) -> None:
    page = await scene.search(embeddings=BrokenEmbeddings()).search(
        Actor(scene.owner.id), "Stromrechnung"
    )
    assert (page.semantic, page.reason) == (False, because(ReasonCode.SEARCH_EMBED_FAILED))
    assert not page.meaning_pending
    assert [item.document.id for item in page.items] == [scene.shared_document.id]


async def test_a_slow_meaning_leaves_the_words_and_comes_later(scene: Scene) -> None:
    """The meaning of the query is not ready in time (a model is being loaded): the words
    answer, the embedding goes on, and the searcher learns when it is ready; the same search
    then takes the meaning into account, without asking the service again."""
    slow = Gated()
    policy = replace(builders.SEARCH, embed_timeout=timedelta(milliseconds=20))
    service = scene.search(policy, slow)
    ready: list[SearchMeaningReady] = []
    service.listen(ready.append)
    page = await service.search(Actor(scene.owner.id), "Stromrechnung")
    assert (page.mode, page.meaning_pending) == (SearchMode.WORDS, True)
    assert page.reason == because(ReasonCode.SEARCH_EMBED_TIMEOUT, seconds=0.02)
    assert len(page.items) == 1
    slow.gate.set()
    await service.settled()
    assert [(event.user_id, event.query) for event in ready] == [(scene.owner.id, "Stromrechnung")]
    again = await service.search(Actor(scene.owner.id), "Stromrechnung")
    assert (again.mode, again.reason, again.meaning_pending) == (SearchMode.HYBRID, None, False)
    assert slow.calls == [["Stromrechnung"]]


async def test_a_meaning_that_fails_later_tells_nobody(scene: Scene) -> None:
    slow = Gated(fails=True)
    service = scene.search(replace(builders.SEARCH, embed_timeout=timedelta(milliseconds=20)), slow)
    ready: list[SearchMeaningReady] = []
    service.listen(ready.append)
    assert (await service.search(Actor(scene.owner.id), "Strom")).meaning_pending
    slow.gate.set()
    await service.settled()
    assert ready == []
    assert not (await service.search(Actor(scene.owner.id), "Strom")).semantic


async def test_the_meaning_of_a_query_is_kept_a_while(scene: Scene) -> None:
    """Paging through a search embeds the query once; after `KEEP_VECTORS` it is asked again."""
    embeddings = FakeEmbeddings()
    clock = ManualClock(builders.NOW)
    service = SearchService(
        scene.setup.world.uow,
        clock,
        scene.setup.index,
        builders.SEARCH,
        embeddings,
        zone=scene.setup.world.zone,
    )
    for offset in (0, 1):
        page = await service.search(Actor(scene.owner.id), "Rechnung", offset=offset, limit=1)
        assert page.semantic
    assert embeddings.calls == [["Rechnung"]]
    clock.advance(KEEP_VECTORS)
    await service.search(Actor(scene.owner.id), "Rechnung")
    assert embeddings.calls == [["Rechnung"], ["Rechnung"]]


async def test_warming_loads_the_model_at_most_once_a_minute(scene: Scene) -> None:
    embeddings = FakeEmbeddings()
    clock = ManualClock(builders.NOW)
    service = SearchService(
        scene.setup.world.uow,
        clock,
        scene.setup.index,
        builders.SEARCH,
        embeddings,
        zone=scene.setup.world.zone,
    )
    assert await service.warm(Actor(scene.owner.id))
    assert not await service.warm(Actor(scene.reader.id))
    await service.settled()
    clock.advance(WARM_EVERY)
    assert await service.warm(Actor(scene.owner.id))
    await service.settled()
    assert len(embeddings.calls) == 2
    assert not await scene.search(embeddings=None).warm(Actor(scene.owner.id))


async def test_an_unreachable_index_raises(scene: Scene) -> None:
    class Down:
        async def search(self, query: SearchQuery) -> SearchResult:
            raise SearchUnavailableError("connection refused")

    service = SearchService(
        scene.setup.world.uow,
        scene.setup.world.clock,
        Down(),  # type: ignore[arg-type]
        builders.SEARCH,
        zone=scene.setup.world.zone,
    )
    with pytest.raises(SearchUnavailableError) as raised:
        await service.search(Actor(scene.owner.id), "Strom")
    assert raised.value.reason == because(ReasonCode.SEARCH_INDEX_UNAVAILABLE)


async def test_the_query_is_checked(scene: Scene) -> None:
    service = scene.search()
    for options in (
        {"text": "  "},
        {"text": "x", "semantic_ratio": 1.5},
        {"text": "x", "limit": 0},
        {"text": "x", "limit": 101},
        {"text": "x", "offset": -1},
    ):
        with pytest.raises(ValidationError):
            await service.search(Actor(scene.owner.id), **options)


async def test_the_index_never_sees_a_query_without_the_callers_rights(scene: Scene) -> None:
    seen: list[SearchQuery] = []

    class Spy:
        async def search(self, query: SearchQuery) -> SearchResult:
            seen.append(query)
            return SearchResult(hits=[], estimated_total=0, semantic=False)

    service = SearchService(
        scene.setup.world.uow,
        scene.setup.world.clock,
        Spy(),  # type: ignore[arg-type]
        builders.SEARCH,
        zone=scene.setup.world.zone,
    )
    await service.search(Actor(scene.reader.id), "Strom")
    (query,) = seen
    assert query.visibility.reads == {scene.shared.id}
    assert query.visibility.edits == {(await scene.setup.world.personal_space(scene.reader)).id}


def test_policy_ratio_is_checked() -> None:
    with pytest.raises(ValueError):
        replace(builders.SEARCH, semantic_ratio=2)
    with pytest.raises(ValueError):
        replace(builders.SEARCH, meaning_min_score=1.5)


async def test_the_floor_of_the_meaning_goes_to_the_index(scene: Scene) -> None:
    seen: list[SearchQuery] = []

    class Spy:
        async def search(self, query: SearchQuery) -> SearchResult:
            seen.append(query)
            return SearchResult(hits=[], estimated_total=7, semantic=False, word_total=3)

    index: Any = Spy()
    policy = replace(builders.SEARCH, meaning_min_score=0.7)
    page = await SearchService(
        scene.setup.world.uow, scene.setup.world.clock, index, policy, zone=scene.setup.world.zone
    ).search(Actor(scene.owner.id), "x")
    assert seen[0].meaning_min_score == 0.7
    assert page.word_total == 3


async def test_admins_search_their_reach_or_everything(scene: Scene) -> None:
    """Admins see everything; by default their search is their reach, as for
    every user, and `all_users` widens it to every document. Nobody else may ask for it."""
    admin = await scene.setup.world.user("admin", role=Role.ADMIN)
    search = scene.search(embeddings=None)
    assert (await search.search(Actor(admin.id), "Stromrechnung")).items == []
    for text, document in (
        ("Stromrechnung", scene.shared_document),
        ("Mietvertrag", scene.private_document),
    ):
        everything = await search.search(Actor(admin.id), text, all_users=True)
        assert [(item.document.id, item.access) for item in everything.items] == [
            (document.id, SpaceRole.EDIT)
        ]
    for user in (scene.owner, scene.reader, scene.stranger):
        with pytest.raises(PermissionDeniedError):
            await search.search(Actor(user.id), "Stromrechnung", all_users=True)
    other = await scene.setup.world.user("other admin", role=Role.ADMIN)
    await scene.setup.world.users.update(Actor(other.id), admin.id, active=False)
    with pytest.raises(AuthenticationError):
        await search.search(Actor(admin.id), "Stromrechnung", all_users=True)


async def test_the_search_tells_whether_it_takes_the_meaning_into_account(scene: Scene) -> None:
    assert scene.search().meaning
    assert not scene.search(embeddings=None).meaning


async def test_the_search_finds_documents_by_their_facts(scene: Scene) -> None:
    """A fact filter holds on the hits as on the index; a person's facts only for admins, and
    their values are no words of the search."""
    world = scene.setup.world
    document = scene.private_document
    admin = await world.user("admin", role=Role.ADMIN)
    for kind, value in (
        (IdentifierKind.CONTRACT_NUMBER, "V-1001"),
        (IdentifierKind.TAX_ID, "86095742001"),
    ):
        await world.documents.decide_fact(
            Actor(admin.id),
            document.id,
            FactDecision(action=FactAction.ADD, kind=kind, value=value),
        )
    await scene.setup.settle()
    contract = DocumentFilter(
        facts=(FactCriterion.written(IdentifierKind.CONTRACT_NUMBER, "V-1001"),)
    )
    assert await scene.ids(scene.owner, "Mietvertrag", contract) == {document.id}
    assert await scene.ids(scene.owner, "V1001") == {document.id}
    assert await scene.ids(scene.owner, "86095742001") == set()
    with pytest.raises(PermissionDeniedError):
        await scene.ids(
            scene.reader,
            "Mietvertrag",
            DocumentFilter(facts=(FactCriterion(IdentifierKind.TAX_ID),)),
        )


async def test_the_places_of_a_hit_leave_out_leftovers_and_mark_the_best(scene: Scene) -> None:
    """The index names where the words stand; the places are those worth marking, the best the
    first in the line with the most different words."""
    text = "Weihnachten im Haus\nIhr Weihnachtsgeld und die HU\nWeihnachtsgeld"
    store = scene.setup.world.object_store
    document = scene.private_document.id
    await store.put(text_key(document), text.encode(), content_type="text/plain")
    layout = json.dumps(grid_layout(text)).encode()
    await store.put(structure_key(document), layout, content_type="application/json")

    def at(word: str, after: int = 0) -> TextMatch:
        start = text.index(word, after)
        return TextMatch(start, start + len(word))

    stem = at("Weihnacht")
    named = [
        stem,
        TextMatch(stem.end, stem.end + 2),  # "en" of "Weihnachten": a leftover of the splitting
        at("Weihnachtsgeld"),
        at("HU"),
        at("Weihnachtsgeld", text.rindex("\n")),
    ]

    class Named:
        async def matches(self, *_: object) -> list[TextMatch]:
            return named

    index: Any = Named()
    service = SearchService(
        scene.setup.world.uow,
        scene.setup.world.clock,
        index,
        builders.SEARCH,
        store=store,
        zone=scene.setup.world.zone,
    )
    places = await service.places(Actor(scene.owner.id), document, "Weihnachtsgeld HU")
    assert places.matched == 4  # the leftover is no place
    assert [occurrence.own for occurrence in places.occurrences] == [False, True, False, False]
    with pytest.raises(NotFoundError):
        await service.places(Actor(scene.stranger.id), document, "Weihnachtsgeld")
    with pytest.raises(ValidationError):
        await service.places(Actor(scene.owner.id), document, " ")
