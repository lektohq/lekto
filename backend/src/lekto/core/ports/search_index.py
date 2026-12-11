"""Search index: full text and vectors in one index.

Derived data: it can always be rebuilt from the repository and the object store, and it lags
behind them a little (updates run as jobs). Every search needs a `Visibility`; the core also
checks every hit against the repository before showing it. First adapter: Meilisearch.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-ports.md`.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.search import IndexDocument, IndexState, Segment, Visibility
from lekto.core.ports.repository import DocumentFilter, DocumentOrder

MAX_LIMIT = 100
MAX_HITS = 1000
"""Hits the pages of a search reach: its `offset + limit` may not be larger."""
MAX_CHECKED = 10_000
"""Hits of the index a search checks against the database where its filter asks what the index
does not hold (`DocumentFilter.beyond_index`): a query without snippets reaches so far."""
SEARCH_PAGE = 20
"""Hits on a page of a search unless the caller asks for another number."""


def check_search(
    text: str, semantic_ratio: float, offset: int, limit: int, most: int = MAX_LIMIT
) -> None:
    """The limits of every search: a text, a semantic ratio from 0 to 1, an offset from 0 and
    a limit from 1 to `most` (`MAX_LIMIT`); ValidationError otherwise. The service checks them
    before it asks the index, `SearchQuery` again."""
    if not text.strip():
        raise ValidationError("the search text is empty")
    if not 0 <= semantic_ratio <= 1:
        raise ValidationError("semantic_ratio must be between 0 and 1")
    if offset < 0 or not 1 <= limit <= most:
        raise ValidationError(f"offset must be 0 or more and limit between 1 and {most}")


@dataclass(frozen=True, kw_only=True)
class SearchQuery:
    """`visibility` has no default: a query cannot be built without the rights filter.

    `vector`: the embedding of `text`; without it the search is plain full text. With it,
    `semantic_ratio` (0 to 1) weighs the vectors against the words (the service takes it from
    the request or the setting). `order`: sorted by it
    instead of by relevance (ties by relevance); documents without a date come last.
    `meaning_min_score`: a document found by the meaning alone, not by a word, is left out below
    it. Without `snippets` the hits carry none, and a page may hold up to `MAX_CHECKED` of them
    (the hits the service checks against the database); `among`: only these documents (a page
    of hits checked, for their snippets).

    With the meaning, a query of a single word (stop words aside) shows the documents that hold
    it first.
    """

    text: str
    visibility: Visibility
    filter: DocumentFilter = field(default_factory=DocumentFilter)
    vector: tuple[float, ...] | None = None
    semantic_ratio: float
    order: DocumentOrder | None = None
    offset: int = 0
    limit: int = SEARCH_PAGE
    meaning_min_score: float | None = None
    snippets: bool = True
    among: frozenset[DocumentId] | None = None

    def __post_init__(self) -> None:
        most = MAX_LIMIT if self.snippets else MAX_CHECKED
        check_search(self.text, self.semantic_ratio, self.offset, self.limit, most)
        if self.meaning_min_score is not None and not 0 <= self.meaning_min_score <= 1:
            raise ValidationError("meaning_min_score must be between 0 and 1")
        if self.offset + self.limit > MAX_CHECKED:
            raise ValidationError(f"offset + limit may not exceed {MAX_CHECKED}")


@dataclass(frozen=True, kw_only=True)
class SimilarQuery:
    """The documents nearest to `vector` (by their nearest section): a new document's
    neighbours. Rights and criteria as in `SearchQuery`; `exclude` is the document itself."""

    vector: tuple[float, ...]
    visibility: Visibility
    filter: DocumentFilter = field(default_factory=DocumentFilter)
    exclude: DocumentId | None = None
    limit: int

    def __post_init__(self) -> None:
        if not self.vector:
            raise ValueError("the vector is empty")
        if not 1 <= self.limit <= MAX_LIMIT:
            raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")


@dataclass(frozen=True)
class TextMatch:
    """Where a word of a query stands in the text of a document as the index holds it:
    characters `start` to `end` (exclusive)."""

    start: int
    end: int


@dataclass(frozen=True, kw_only=True)
class SearchHit:
    id: DocumentId
    version: int
    score: float | None  # 0 to 1, higher is better; None if the index gives none
    snippet: tuple[Segment, ...]  # from the text, around the first match
    worded: bool  # the words found it, not the meaning alone


@dataclass(frozen=True, kw_only=True)
class SearchResult:
    hits: list[SearchHit]  # best first
    estimated_total: int  # of the hits; not exact
    semantic: bool  # whether vectors took part
    word_total: int | None = None  # of the hits of the words alone, where the meaning took part


@dataclass(frozen=True, kw_only=True)
class IndexStats:
    """What the index says of itself: its documents, those that hold vectors and the vectors
    (one per section), whether it is writing right now, and its size on disk if it tells."""

    documents: int
    embedded: int
    vectors: int
    indexing: bool = False
    size_bytes: int | None = None


class IndexBuild(Protocol):
    """A new index being filled next to the active one, which keeps serving searches."""

    async def add(self, documents: Sequence[IndexDocument]) -> None: ...

    async def finish(self) -> None:
        """The new index replaces the active one; the old one is removed."""
        ...

    async def abort(self) -> None:
        """Drop the new index; the active one stays as it is."""
        ...


class SearchIndex(Protocol):
    """Errors: SearchUnavailableError if the index cannot be reached or does not answer in time,
    SearchIndexError if it refuses a request or a task fails. Writes return once the change is
    visible to searches."""

    async def upsert(self, documents: Sequence[IndexDocument]) -> None:
        """Add the documents or replace those with the same id."""
        ...

    async def remove(self, id: DocumentId) -> None:
        """Does nothing if the document is not in the index."""
        ...

    async def state(self, id: DocumentId) -> IndexState | None: ...

    async def section_vectors(self, id: DocumentId) -> Mapping[str, tuple[float, ...]]:
        """The vectors a document holds by the digest of their section
        (`EmbeddingStamp.sections`), read at once with those digests; empty if it holds none
        or the entry does not name its sections."""
        ...

    def states(self) -> AsyncIterator[IndexState]:
        """All documents in the index, in no particular order."""
        ...

    async def search(self, query: SearchQuery) -> SearchResult:
        """Documents that match the text and the filter and that `query.visibility` allows,
        best first, from `offset` on, at most `limit`."""
        ...

    async def matches(
        self, document: DocumentId, text: str, visibility: Visibility
    ) -> list[TextMatch]:
        """Where the words of `text` stand in the text of `document`, as a search for `text`
        matches them (with the index's splitting of words and its synonyms), in the order of
        the text; none if the document is not in the index, `visibility` hides it or nothing
        matches."""
        ...

    async def similar(self, query: SimilarQuery) -> list[SearchHit]:
        """Documents with vectors that `query.visibility` allows and the filter matches,
        nearest first, at most `limit`, without snippets. SearchIndexError if the index holds
        no vectors (it has no embedder)."""
        ...

    async def begin_rebuild(self) -> IndexBuild:
        """Start a new index, discarding the remains of an aborted rebuild."""
        ...

    async def check(self) -> None:
        """Raise SearchUnavailableError unless the index is reachable and healthy."""
        ...

    async def stats(self) -> IndexStats:
        """How many documents and vectors the index holds."""
        ...
