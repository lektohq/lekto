"""Shared by the tests of the indexing and the search service: a world with a search index that
the event bus and the jobs keep up to date."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from lekto.adapters.outbound.memory import (
    BagOfWordsEmbeddings,
    FakeEmbeddings,
    MemoryEventBus,
    MemorySearchIndex,
)
from lekto.core.domain.documents import Document
from lekto.core.domain.errors import EmbeddingsError
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.jobs import Job
from lekto.core.domain.rights import Actor
from lekto.core.domain.search import EmbeddingStamp, IndexDocument
from lekto.core.domain.users import User
from lekto.core.ports.embeddings import EmbeddingResult
from lekto.core.ports.search_index import IndexBuild
from lekto.core.services.classification.signals import NeighboursSignal
from lekto.core.services.indexing import INDEX_JOB, SUBSCRIBER, IndexingPolicy, IndexingService
from lekto.core.services.master_data import MasterDataService
from lekto.core.services.pipeline import PipelineService
from tests import builders
from tests.builders import incoming
from tests.unit.services.support import World


class BrokenEmbeddings:
    """An embedding service that is down until `up` is set."""

    model = "fake-embeddings 1"

    def __init__(self) -> None:
        self.up = False
        self.working = FakeEmbeddings(model=self.model)

    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        if not self.up:
            raise EmbeddingsError("connection refused")
        return await self.working.embed(texts)


class RacingIndex(MemorySearchIndex):
    """Runs `before_write` once, just before the first write: another job is at work now."""

    def __init__(self) -> None:
        super().__init__()
        self.before_write: Callable[[], Awaitable[object]] | None = None

    async def upsert(self, documents: Sequence[IndexDocument]) -> None:
        hook, self.before_write = self.before_write, None
        if hook is not None:
            await hook()
        await super().upsert(documents)


class _HookedBuild:
    def __init__(self, build: IndexBuild, hook: Callable[[], Awaitable[object]] | None) -> None:
        self._build, self._hook = build, hook

    async def add(self, documents: Sequence[IndexDocument]) -> None:
        await self._build.add(documents)
        hook, self._hook = self._hook, None
        if hook is not None:
            await hook()

    async def finish(self) -> None:
        await self._build.finish()

    async def abort(self) -> None:
        await self._build.abort()


class HookedIndex(MemorySearchIndex):
    """Runs `after_first_batch` once the first batch of a rebuild is written."""

    after_first_batch: Callable[[], Awaitable[object]] | None = None

    async def begin_rebuild(self) -> IndexBuild:
        return _HookedBuild(await super().begin_rebuild(), self.after_first_batch)


@dataclass
class Setup:
    world: World
    index: MemorySearchIndex = field(default_factory=MemorySearchIndex)
    embeddings: FakeEmbeddings | BrokenEmbeddings | None = field(default_factory=FakeEmbeddings)
    policy: IndexingPolicy = builders.INDEXING

    def __post_init__(self) -> None:
        self.bus = MemoryEventBus(
            self.world.database, clock=self.world.clock, retry=builders.EVENT_RETRY
        )
        self.bus.subscribe(SUBSCRIBER, self.indexing.on_event)

    @property
    def indexing(self) -> IndexingService:
        return IndexingService(
            self.world.uow,
            self.world.clock,
            self.world.object_store,
            self.index,
            self.policy,
            embeddings=self.embeddings,
        )

    @property
    def master_data(self) -> MasterDataService:
        return MasterDataService(
            self.world.uow, self.world.clock, builders.TEMPLATES, index_renames=True
        )

    async def settle(
        self, *, pipeline: bool = True, pipeline_service: PipelineService | None = None
    ) -> None:
        """Deliver events and run jobs until nothing is left to do."""
        indexing = self.indexing
        while True:
            moved = await self.bus.dispatch()
            if pipeline:
                moved += await self.world.drain(pipeline_service)
            moved += await builders.drain(indexing)
            if not moved:
                return

    async def document(self, owner: User, text: str = "Stromrechnung September") -> Document:
        """A document that went through the pipeline (green), with `text` as its parsed text."""
        received = await self.world.pipeline().receive(
            Actor(owner.id), incoming(b"%PDF-1.7 " + text.encode()), filename="strom.pdf"
        )
        await self.world.put_text(received, text)
        await self.settle()
        return await self.world.documents.get(Actor(owner.id), received.id)

    def entry(self, id: DocumentId) -> IndexDocument:
        return self.index.documents[id]


class Meanings:
    """Documents indexed by the words of their texts, and the signal that looks for the
    neighbours of one among them."""

    DIMENSIONS = 256

    def __init__(self, world: World) -> None:
        self.world = world
        self.embeddings = BagOfWordsEmbeddings(dimensions=self.DIMENSIONS)
        self.index = MemorySearchIndex(dimensions=self.DIMENSIONS)

    async def add(self, document: Document, text: str) -> None:
        """Index `document` as it is, confirmed or not."""
        (vector,) = (await self.embeddings.embed([text])).vectors
        entry = builders.index_document(
            id=document.id,
            space_id=document.space_id,
            lane=document.lane,
            title=document.title,
            contact_id=document.contact_id,
            confirmed=document.confirmed_at is not None,
            vectors=(tuple(vector),),
            embedding=EmbeddingStamp(self.embeddings.model, "x"),
        )
        await self.index.upsert([entry])

    def signal(self, **policy: Any) -> NeighboursSignal:
        return NeighboursSignal(
            self.world.uow,
            self.world.object_store,
            self.index,
            self.embeddings,
            replace(builders.NEIGHBOURS, **{"dimensions": self.DIMENSIONS, **policy}),
        )


async def run_due(indexing: IndexingService) -> int:
    return await builders.drain(indexing)


def index_jobs(world: World) -> list[Job]:
    return [job for job in world.database.jobs.values() if job.kind == INDEX_JOB]
