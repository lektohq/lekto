"""The search index on Meilisearch, over its REST API with httpx2 (no SDK).

- Documents are written with `PUT /documents` (an update that sets every field it names; the
  vectors are only named when the document brings new ones). Meilisearch processes writes as
  tasks; every write here waits for its task: a change is searchable when the call returns, and
  a failed task raises `SearchIndexError`.
- Settings (searchable, filterable and sortable attributes, languages, the stop words and
  synonyms of `adapters/outbound/languages/`, the embedder) are applied by the adapter itself,
  on first use and only when they differ from what the index has.
- Vectors are computed by Lekto and handed over (embedder `userProvided`, named `default`); a
  document may have several, one per section. A document without vectors opts out with `null`.
- The rights filter is part of every search and built from `Visibility`. Values in filters are
  ids and lane names only; the text of the user goes into `q`.
- A rebuild fills `<index>-rebuild` and replaces the active index with `swap-indexes`; a
  search never sees a half-built index.
- `stats` reads `GET /indexes/<index>/stats`: documents, those with vectors
  (`numberOfEmbeddedDocuments`), the vectors and the size; versions that lack a number count 0.
- `states` takes entries Lekto did not write as it writes (someone wrote into its index): one
  with a document id but without a usable state is stale (`UNREADABLE_VERSION`): the next
  reconciliation writes it anew or removes it; one without a document id is left out and
  counted in the log (`.knowledge/closed/m13-hardening.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-services.md`.
"""

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from datetime import UTC, date, datetime, time
from time import monotonic
from typing import Any
from uuid import UUID

import httpx2

from lekto.adapters.outbound.http_client import excerpt
from lekto.adapters.outbound.languages import stop_words, synonyms, words
from lekto.core.domain.errors import SearchIndexError, SearchUnavailableError
from lekto.core.domain.ids import DocumentId, FieldId
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.search import (
    FIRST_LAYOUT,
    LAYOUT,
    EmbeddingStamp,
    IndexDocument,
    IndexState,
    Segment,
    Visibility,
    lane_value,
    vectors_by_section,
)
from lekto.core.domain.sorting import sort_key
from lekto.core.ports.repository import DocumentFilter, SortKey
from lekto.core.ports.search_index import (
    MAX_CHECKED,
    IndexBuild,
    IndexStats,
    SearchHit,
    SearchIndex,
    SearchQuery,
    SearchResult,
    SimilarQuery,
    TextMatch,
)

log = logging.getLogger(__name__)

EMBEDDER = "default"
HIGHLIGHT_START = "\ue000"  # private-use characters, removed from every indexed text
HIGHLIGHT_END = "\ue001"
CROP_WORDS = 30
FETCH_PAGE = 1000
UNREADABLE_VERSION = 0
"""The version of an entry with a document id but without a usable state: never a document's
(they start at 1)."""

SEARCHABLE = [
    "title",
    "contact",
    "document_type",
    "tags",
    "topics",
    "contact_groups",
    "document_type_groups",
    "fields",
    "fact_values",
    "filename",
    "text",
]
FILTERABLE = [
    "space_id",
    "lane",
    "contact_id",
    "document_type_id",
    "tag_ids",
    "topic_ids",
    "contact_group_ids",
    "document_type_group_ids",
    "confirmed",
    "field_ids",
    "field_dates",  # filterable down to `field_dates.<key>.start` and `.end` (`_date_key`)
    "facts",
    "document_date",
    "hidden",
    "retain_until",
    "id",  # the matches of a single document
]
SORTABLE = ["document_date", "created_at", "title_key"]
# Sorting comes first: without `sort` in a query it does nothing, with it the hits are in its
# order and relevance only breaks ties.
RANKING_RULES = ["sort", "words", "typo", "proximity", "attribute", "exactness"]
# Which words a query may do without when no document has them all: the most frequent first. A
# query that finds nothing so (by its total, not its page) is asked again with Meilisearch's
# default, which drops the last words first and keeps the first.
MATCHING_STRATEGY = "frequency"
MATCHING_FALLBACK = "last"
HYBRID_DEPTH = 200  # candidates of a search with the meaning, for the order of its pages
MATCHED_WORDS = 10  # words of a query asked alone for where they stand in a document
# The point of an ordinal before a word, dropped from a query; dates and amounts ("31.12.2025",
# "1.297,42") keep theirs.
_ORDINAL_POINT = re.compile(r"(?<=\d)\.(?=\s)")
SORTED_BY = {
    SortKey.ARRIVAL: "created_at",
    SortKey.CREATED: "created_at",
    SortKey.DOCUMENT_DATE: "document_date",
    SortKey.TITLE: "title_key",
}
STATE_FIELDS = [
    "id",
    "version",
    "embedding_model",
    "embedding_digest",
    "embedding_sections",
    "layout",
]
READY_FOR = 30.0  # seconds an index counts as set up before its settings are looked at again
_UNORDERED = {"filterableAttributes", "sortableAttributes", "stopWords"}


class MeilisearchIndex(SearchIndex):
    def __init__(
        self,
        *,
        url: str,
        api_key: str | None = None,
        index: str,
        dimensions: int | None = None,
        locales: Sequence[str],
        timeout: float,
        task_timeout: float,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """`dimensions`: the length of the vectors; without it the index has no embedder and
        takes no vectors. `timeout` per request, `task_timeout` for a task of the index, in
        seconds; the composition takes them and `index` and `locales` from the settings.
        `transport` replaces the network in tests."""
        self._index = index
        self._build_index = f"{index}-rebuild"
        self._dimensions = dimensions
        self._locales = list(locales)
        self._stop_words = frozenset(stop_words(self._locales))
        self._task_timeout = task_timeout
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx2.AsyncClient(
            base_url=url, headers=headers, timeout=timeout, transport=transport
        )
        self._ready_until = 0.0  # monotonic time until which the index counts as set up
        self._lock = asyncio.Lock()

    @property
    def task_timeout(self) -> float:
        """Seconds a task of the index may take."""
        return self._task_timeout

    async def aclose(self) -> None:
        await self._client.aclose()

    # --- port -----------------------------------------------------------------------------------

    async def upsert(self, documents: Sequence[IndexDocument]) -> None:
        if documents:
            await self._ensure_ready()
            await self._write(self._index, documents)

    async def remove(self, id: DocumentId) -> None:
        await self._ensure_ready()
        task = await self._request("DELETE", f"/indexes/{self._index}/documents/{id}")
        await self._wait(task)

    async def state(self, id: DocumentId) -> IndexState | None:
        await self._ensure_ready()
        response = await self._send(
            "GET",
            f"/indexes/{self._index}/documents/{id}",
            params={"fields": ",".join(STATE_FIELDS)},
        )
        if response.status_code == 404:
            return None
        return _state_of(_json(_checked(response)))

    async def section_vectors(self, id: DocumentId) -> Mapping[str, tuple[float, ...]]:
        # The digests and the vectors in one read. Meilisearch gives the vectors back in the
        # order they were written (the contract test of the port holds it to that).
        await self._ensure_ready()
        response = await self._send(
            "GET",
            f"/indexes/{self._index}/documents/{id}",
            params={"fields": ",".join([*STATE_FIELDS, "_vectors"]), "retrieveVectors": "true"},
        )
        if response.status_code == 404:
            return {}
        item = _json(_checked(response))
        return vectors_by_section(_state_of(item).embedding, _vectors_of(item))

    async def states(self) -> AsyncIterator[IndexState]:
        await self._ensure_ready()
        offset, foreign = 0, 0
        while True:
            page = await self._request(
                "POST",
                f"/indexes/{self._index}/documents/fetch",
                json={"fields": STATE_FIELDS, "limit": FETCH_PAGE, "offset": offset},
            )
            results = page.get("results", [])
            for item in results:
                try:
                    state = _state_of(item)
                except SearchIndexError:
                    foreign += 1
                    continue
                yield state
            offset += len(results)
            if len(results) < FETCH_PAGE or offset >= int(page.get("total", offset)):
                break
        if foreign:
            log.warning(
                "entries of the search index without a document id are left out",
                extra={"entries": foreign},
            )

    async def search(self, query: SearchQuery) -> SearchResult:
        await self._ensure_ready()
        if query.filter.lanes is not None and not query.filter.lanes:
            return SearchResult(hits=[], estimated_total=0, semantic=False)
        if not self._decides(query.text):
            semantic = query.vector is not None and query.semantic_ratio > 0
            return SearchResult(hits=[], estimated_total=0, semantic=semantic)
        body: dict[str, Any] = {
            "q": _ORDINAL_POINT.sub("", query.text),
            "matchingStrategy": MATCHING_STRATEGY,
            "offset": query.offset,
            "limit": query.limit,
            "attributesToRetrieve": ["id", "version"],
            "showRankingScore": True,
        }
        if query.snippets:
            body |= {
                "attributesToHighlight": ["text"],
                "attributesToCrop": ["text"],
                "cropLength": CROP_WORDS,
                "highlightPreTag": HIGHLIGHT_START,
                "highlightPostTag": HIGHLIGHT_END,
            }
        expression = filter_expression(query.visibility, query.filter)
        if query.among is not None:
            listed = ", ".join(_quote(item) for item in sorted(query.among, key=str))
            among = f"id IN [{listed}]"
            expression = among if expression is None else f"({expression}) AND {among}"
        if expression is not None:
            body["filter"] = expression
        if query.order is not None:
            direction = "asc" if query.order.ascending else "desc"
            body["sort"] = [f"{SORTED_BY[query.order.key]}:{direction}"]
        semantic = query.vector is not None and query.semantic_ratio > 0
        if semantic:
            if self._dimensions is None:
                raise SearchIndexError("the index has no embedder, so it takes no vectors")
            return await self._hybrid(query, body)
        data = await self._search(body)
        try:
            hits = [_hit_of(item, worded=True) for item in data["hits"]]
            total = _total(data)
        except KeyError, TypeError, ValueError:
            raise SearchIndexError("Meilisearch sent an unusable search result") from None
        return SearchResult(
            hits=hits, estimated_total=max(total, query.offset + len(hits)), semantic=False
        )

    async def _hybrid(self, query: SearchQuery, body: Mapping[str, Any]) -> SearchResult:
        """Words and meaning: Meilisearch's hybrid order, with the words asked alone beside it,
        for how many they find and which documents they find. A query of a single word shows
        those first, and a document found by the meaning alone below `meaning_min_score` is left
        out. The candidates are the first `HYBRID_DEPTH` (or as many as the page reaches) of
        both; every page of a search is cut from their order."""
        depth = min(MAX_CHECKED, max(HYBRID_DEPTH, query.offset + query.limit))
        words_body = {**body, "offset": 0, "limit": depth}
        hybrid_body = {
            **words_body,
            "vector": list(query.vector or ()),
            "hybrid": {"embedder": EMBEDDER, "semanticRatio": query.semantic_ratio},
        }
        words, mixed = await self._search(words_body), await self._ask(hybrid_body)
        try:
            worded = {str(item["id"]): item for item in words["hits"]}
            items = list(mixed["hits"])
            word_total, total = _total(words), _total(mixed)
            if query.order is None and self._single_word(query.text):
                shown = {str(item["id"]) for item in items}
                items = (
                    [item for item in items if str(item["id"]) in worded]
                    + [item for key, item in worded.items() if key not in shown]
                    + [item for item in items if str(item["id"]) not in worded]
                )
            if query.meaning_min_score is not None:
                floor = query.meaning_min_score
                items = [
                    item
                    for item in items
                    if str(item["id"]) in worded or float(item.get("_rankingScore", 0)) >= floor
                ]
            hits = [
                _hit_of(item, worded=str(item["id"]) in worded)
                for item in items[query.offset : query.offset + query.limit]
            ]
            cut = query.meaning_min_score is not None and len(items) < len(mixed["hits"])
            estimated = _estimate(
                items, worded, word_total, total, exhausted=len(mixed["hits"]) < depth, cut=cut
            )
        except KeyError, TypeError, ValueError:
            raise SearchIndexError("Meilisearch sent an unusable search result") from None
        return SearchResult(
            hits=hits,
            estimated_total=max(estimated, query.offset + len(hits)),
            semantic=True,
            word_total=word_total,
        )

    def _single_word(self, text: str) -> bool:
        return len(set(words(text, self._stop_words))) == 1

    async def matches(
        self, document: DocumentId, text: str, visibility: Visibility
    ) -> list[TextMatch]:
        await self._ensure_ready()
        if not self._decides(text):
            return []
        rights = filter_expression(visibility, DocumentFilter())
        base: dict[str, Any] = {
            "matchingStrategy": MATCHING_STRATEGY,
            "filter": f"id = {_quote(document)}" + ("" if rights is None else f" AND {rights}"),
            "limit": 1,
            "attributesToRetrieve": ["text"],
            "attributesToSearchOn": ["text"],
            "showMatchesPosition": True,
        }
        # The whole query (its synonyms of more than one word), then each word alone; each with
        # a space after its last word, which then matches whole words only.
        query = _ORDINAL_POINT.sub("", text)
        words = list(dict.fromkeys(query.split()))[:MATCHED_WORDS]
        indexed = ""
        found: set[tuple[int, int]] = set()
        for asked in [query, *words] if len(words) > 1 else [query]:
            data = await self._search({**base, "q": f"{asked} "})
            try:
                item = next(iter(data["hits"]), None)
                if item is None:
                    continue
                indexed = str(item.get("text") or "")
                positions = (item.get("_matchesPosition") or {}).get("text") or []
                found.update((int(at["start"]), int(at["length"])) for at in positions)
            except KeyError, TypeError, ValueError:
                raise SearchIndexError("Meilisearch sent unusable matches") from None
        spans = sorted(found)
        return _characters(indexed, spans)

    async def _search(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """The answer to a search; one that finds nothing by `MATCHING_STRATEGY` asked again
        by `MATCHING_FALLBACK`."""
        data = await self._ask(body)
        if data.get("estimatedTotalHits", data.get("totalHits")) == 0 and body["q"].strip():
            data = await self._ask({**body, "matchingStrategy": MATCHING_FALLBACK})
        return data

    async def _ask(self, body: Mapping[str, Any]) -> dict[str, Any]:
        response = await self._send("POST", f"/indexes/{self._index}/search", json=body)
        if response.status_code == 400 and _code(response) == "invalid_search_filter":
            # The index was lost and created again by a write, without its settings: set it up
            # and ask once more.
            self._ready_until = 0.0
            await self._ensure_ready()
            response = await self._send("POST", f"/indexes/{self._index}/search", json=body)
        if response.status_code == 404 and _code(response) == "index_not_found":
            self._ready_until = 0.0
        return _json(_checked(response))

    def _decides(self, text: str) -> bool:
        """Whether a word of `text` is left after the stop words ("und", "wie ich" leave none)."""
        return bool(words(text, self._stop_words))

    async def similar(self, query: SimilarQuery) -> list[SearchHit]:
        await self._ensure_ready()
        if self._dimensions is None:
            raise SearchIndexError("the index has no embedder, so it takes no vectors")
        if query.filter.lanes is not None and not query.filter.lanes:
            return []
        body: dict[str, Any] = {
            "q": "",
            "vector": list(query.vector),
            "hybrid": {"embedder": EMBEDDER, "semanticRatio": 1.0},
            "limit": query.limit,
            "attributesToRetrieve": ["id", "version"],
            "showRankingScore": True,
        }
        expression = filter_expression(query.visibility, query.filter)
        if query.exclude is not None:  # the document itself, by its filterable `id`
            itself = f"id != {_quote(query.exclude)}"
            expression = itself if expression is None else f"({expression}) AND {itself}"
        if expression is not None:
            body["filter"] = expression
        data = await self._request("POST", f"/indexes/{self._index}/search", json=body)
        try:
            hits = [_hit_of(item, worded=False) for item in data["hits"]]
        except KeyError, TypeError, ValueError:
            raise SearchIndexError("Meilisearch sent an unusable search result") from None
        return hits

    async def begin_rebuild(self) -> IndexBuild:
        await self._ensure_ready()
        await self._delete_index(self._build_index)
        await self._prepare(self._build_index)
        return _MeilisearchBuild(self)

    async def drop(self) -> None:
        """Delete the index and the remains of a rebuild; for throwaway indexes."""
        try:
            await self._delete_index(self._index)
        finally:
            try:
                await self._delete_index(self._build_index)
            finally:
                self._ready_until = 0.0

    async def check(self) -> None:
        response = await self._send("GET", "/health")
        if response.status_code != 200 or _json(response).get("status") != "available":
            raise SearchUnavailableError("Meilisearch is not available")
        await self._request("GET", "/version")  # also proves that the key is accepted

    async def stats(self) -> IndexStats:
        await self._ensure_ready()
        data = await self._request("GET", f"/indexes/{self._index}/stats")
        size = data.get("indexSize", data.get("databaseSize"))
        return IndexStats(
            documents=int(data.get("numberOfDocuments", 0)),
            embedded=int(data.get("numberOfEmbeddedDocuments", 0)),
            vectors=int(data.get("numberOfEmbeddings", 0)),
            indexing=bool(data.get("isIndexing", False)),
            size_bytes=None if size is None else int(size),
        )

    # --- rebuild (used by _MeilisearchBuild) ----------------------------------------------------

    async def _write(self, index: str, documents: Sequence[IndexDocument]) -> None:
        if self._dimensions is not None:
            for document in documents:
                for vector in document.vectors or ():
                    if len(vector) != self._dimensions:
                        raise SearchIndexError(
                            f"document {document.id}: vector of length {len(vector)}, "
                            f"the index needs {self._dimensions}"
                        )
        body = [self._payload(document) for document in documents]
        # An update: fields that are left out stay as they are (the vectors of `vectors=None`).
        task = await self._request(
            "PUT", f"/indexes/{index}/documents", json=body, params={"primaryKey": "id"}
        )
        await self._wait(task)

    async def _swap_in_build(self) -> None:
        task = await self._request(
            "POST", "/swap-indexes", json=[{"indexes": [self._index, self._build_index]}]
        )
        await self._wait(task)
        await self._delete_index(self._build_index)  # now holds the old documents

    async def _delete_index(self, index: str) -> None:
        """Delete the index; Meilisearch accepts that for a missing one and fails the task."""
        try:
            task = await self._request("DELETE", f"/indexes/{index}")
            await self._wait(task)
        except _TaskFailedError as failure:
            if failure.code != "index_not_found":
                raise

    # --- preparation ----------------------------------------------------------------------------

    async def _ensure_ready(self) -> None:
        """Create the index and apply the settings if needed. Checked again every `READY_FOR`
        seconds and after an answer "index not found": a Meilisearch that lost its data (a new
        volume) is set up again."""
        if monotonic() < self._ready_until:
            return
        async with self._lock:
            if monotonic() >= self._ready_until:
                await self._prepare(self._index)
                self._ready_until = monotonic() + READY_FOR

    async def _prepare(self, index: str) -> None:
        """Create the index if it is missing and bring its settings to the wanted ones."""
        try:
            await self._apply_settings(index)
        except _TaskFailedError as failure:
            if failure.code != "vector_embedding_error" or self._dimensions is None:
                raise
            response = await self._send("GET", f"/indexes/{index}/settings")
            if response.status_code != 200 or _json(response).get("embedders"):
                raise  # an embedder is there: another model or length, an admin rebuilds
            # A write created the index again after a loss, without an embedder, and its
            # documents lack the vectors the embedder wants: delete it and set it up anew; the
            # reconciliation fills it.
            log.warning("search index recreated, it was set up without an embedder")
            await self._delete_index(index)
            await self._apply_settings(index)

    async def _apply_settings(self, index: str) -> None:
        response = await self._send("GET", f"/indexes/{index}/settings")
        if response.status_code == 404:
            created = await self._request(
                "POST", "/indexes", json={"uid": index, "primaryKey": "id"}
            )
            await self._wait(created)
            current: Mapping[str, Any] = {}
        else:
            current = _json(_checked(response))
        wanted = self._settings()
        changed = {
            key: value
            for key, value in wanted.items()
            if _normalised(key, current.get(key)) != _normalised(key, value)
        }
        if changed:
            log.info(
                "applying search index settings", extra={"index": index, "keys": list(changed)}
            )
            task = await self._request("PATCH", f"/indexes/{index}/settings", json=changed)
            await self._wait(task)

    def _settings(self) -> dict[str, Any]:
        settings: dict[str, Any] = {
            "searchableAttributes": SEARCHABLE,
            "filterableAttributes": FILTERABLE,
            "sortableAttributes": SORTABLE,
            "rankingRules": RANKING_RULES,
            "localizedAttributes": [{"locales": self._locales, "attributePatterns": ["*"]}],
            "stopWords": stop_words(self._locales),
            "synonyms": synonyms(self._locales),
            # `SearchQuery` promises that `offset + limit` up to `MAX_CHECKED` is reachable.
            "pagination": {"maxTotalHits": MAX_CHECKED},
        }
        if self._dimensions is not None:
            settings["embedders"] = {
                EMBEDDER: {"source": "userProvided", "dimensions": self._dimensions}
            }
        return settings

    def _payload(self, document: IndexDocument) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": str(document.id),
            "version": document.version,
            "space_id": str(document.space_id),
            "lane": document.lane_value,
            "title": document.title,
            "title_key": sort_key(document.title),
            "filename": document.filename,
            "text": _unmarked(document.text),
            "contact_id": _text(document.contact_id),
            "contact": document.contact,
            "document_type_id": _text(document.document_type_id),
            "document_type": document.document_type,
            "tag_ids": [str(tag) for tag in document.tag_ids],
            "tags": list(document.tags),
            "contact_group_ids": [str(tag) for tag in document.contact_group_ids],
            "contact_groups": list(document.contact_groups),
            "document_type_group_ids": [str(tag) for tag in document.document_type_group_ids],
            "document_type_groups": list(document.document_type_groups),
            "topic_ids": [str(tag) for tag in document.topic_ids],
            "topics": list(document.topics),
            "fields": list(document.fields),
            "field_ids": [str(field) for field in document.field_ids],
            "field_dates": {
                _date_key(field): {"start": _day(value.start), "end": _day(value.end)}
                for field, value in document.field_dates
            },
            "facts": list(document.facts),
            "fact_values": list(document.fact_values),
            "document_date": None
            if document.document_date is None
            else _day(document.document_date),
            "created_at": int(document.created_at.timestamp()),
            "confirmed": document.confirmed,
            "hidden": document.hidden,
            "retain_until": None if document.retain_until is None else _day(document.retain_until),
            "layout": LAYOUT,
        }
        if document.vectors is not None:
            payload["embedding_model"] = _stamp(document, "model")
            payload["embedding_digest"] = _stamp(document, "digest")
            payload["embedding_sections"] = (
                [] if document.embedding is None else list(document.embedding.sections)
            )
            if self._dimensions is not None:
                vectors = [list(vector) for vector in document.vectors]
                payload["_vectors"] = {EMBEDDER: vectors or None}
        return payload

    # --- HTTP -----------------------------------------------------------------------------------

    async def _send(self, method: str, path: str, **arguments: Any) -> httpx2.Response:
        try:
            response = await self._client.request(method, path, **arguments)
        except httpx2.TimeoutException:
            raise SearchUnavailableError("Meilisearch did not answer in time") from None
        except httpx2.HTTPError as failure:
            raise SearchUnavailableError(
                f"cannot reach Meilisearch: {type(failure).__name__}"
            ) from None
        if response.status_code >= 500:
            raise SearchUnavailableError(f"Meilisearch: HTTP {response.status_code}")
        return response

    async def _request(self, method: str, path: str, **arguments: Any) -> dict[str, Any]:
        response = await self._send(method, path, **arguments)
        if response.status_code == 404 and _code(response) == "index_not_found":
            self._ready_until = 0.0
        return _json(_checked(response))

    async def _wait(self, task: Mapping[str, Any]) -> None:
        """Wait for the task that a write answered with; raise if it failed."""
        try:
            uid = int(task["taskUid"])
        except KeyError, TypeError, ValueError:
            raise SearchIndexError("Meilisearch sent no task") from None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._task_timeout
        pause = 0.02
        while True:
            data = await self._request("GET", f"/tasks/{uid}")
            status = data.get("status")
            if status == "succeeded":
                return
            if status in ("failed", "canceled"):
                error = data.get("error") or {}
                code, message = error.get("code", status), error.get("message", "")
                raise _TaskFailedError(uid, status, code, excerpt(message))
            if loop.time() >= deadline:
                raise SearchUnavailableError(
                    f"task {uid} did not finish within {self._task_timeout:g} seconds"
                )
            await asyncio.sleep(pause)
            pause = min(pause * 2, 0.5)


class _TaskFailedError(SearchIndexError):
    def __init__(self, uid: int, status: str, code: str, message: str) -> None:
        super().__init__(f"task {uid} {status}: {code}: {message}")
        self.code = code


class _MeilisearchBuild(IndexBuild):
    def __init__(self, index: MeilisearchIndex) -> None:
        self._index = index

    async def add(self, documents: Sequence[IndexDocument]) -> None:
        if documents:
            await self._index._write(self._index._build_index, documents)

    async def finish(self) -> None:
        await self._index._swap_in_build()

    async def abort(self) -> None:
        await self._index._delete_index(self._index._build_index)


def _day(day: date) -> int:
    """A day as Meilisearch holds it: the seconds of its midnight in UTC."""
    return int(datetime.combine(day, time(), UTC).timestamp())


def _date_key(field: FieldId) -> str:
    """The key of a field's value under `field_dates`: its id as hex behind a letter."""
    return f"f{field.hex}"


def filter_expression(visibility: Visibility, criteria: DocumentFilter) -> str | None:
    """The Meilisearch filter for the rights of the user and the criteria of a query; None if
    nothing is filtered (an admin's search over everything without criteria). Only ids and lane
    names go in, both quoted. A document indexed before `confirmed`, `hidden` and `retain_until`
    existed counts as not confirmed, not hidden and without a retention date."""
    parts = [] if visibility.everything else [_visibility_filter(visibility)]
    for attribute, chosen in (
        ("contact_id", criteria.contacts),
        ("document_type_id", criteria.document_types),
        ("space_id", criteria.spaces),
    ):
        if chosen is not None:
            listed = ", ".join(_quote(item) for item in sorted(chosen, key=str))
            parts.append(f"{attribute} IN [{listed}]")
    if criteria.topics is not None:
        listed = ", ".join(_quote(topic) for topic in sorted(criteria.topics, key=str))
        parts.append(f"topic_ids IN [{listed}]")
    for attribute, sets in (
        ("tag_ids", criteria.tags),
        ("contact_group_ids", criteria.contact_groups),
        ("document_type_group_ids", criteria.document_type_groups),
    ):
        for tags in sets:
            listed = ", ".join(_quote(tag) for tag in sorted(tags, key=str))
            parts.append(f"{attribute} IN [{listed}]")
    if criteria.document_dates is not None:
        start, end = criteria.document_dates.start, criteria.document_dates.end
        parts.append(f"document_date {_day(start)} TO {_day(end)}")
    if criteria.lanes:
        lanes = sorted(lane_value(lane) for lane in criteria.lanes)
        parts.append(f"lane IN [{', '.join(_quote(lane) for lane in lanes)}]")
    if criteria.confirmed is not None:
        parts.append("confirmed = true" if criteria.confirmed else "NOT confirmed = true")
    if criteria.hidden is not None:
        parts.append("hidden = true" if criteria.hidden else "NOT hidden = true")
    if criteria.expiry is not None:
        expired = f"retain_until <= {_day(criteria.expiry.day)}"
        parts.append(expired if criteria.expiry.expired else f"NOT {expired}")
    if criteria.field is not None:
        parts.append(f"field_ids = {_quote(criteria.field)}")
        if criteria.field_values is not None:
            # Shares a day with the period: starts before its end, ends after its start.
            key = f"field_dates.{_date_key(criteria.field)}"
            parts.append(f"{key}.start <= {_day(criteria.field_values.end)}")
            parts.append(f"{key}.end >= {_day(criteria.field_values.start)}")
    for criterion in criteria.facts:
        parts.append(f"facts = {_quote(criterion.token)}")
    return " AND ".join(parts) or None


def _visibility_filter(visibility: Visibility) -> str:
    parts: list[str] = []
    if visibility.edits:
        parts.append(f"space_id IN [{_spaces(visibility.edits)}]")
    if visibility.reads:
        green = _quote(lane_value(Lane.GREEN))
        parts.append(f"(lane = {green} AND space_id IN [{_spaces(visibility.reads)}])")
    if not parts:  # no space at all: a space no document lies in
        parts.append(f"space_id = {_quote(UUID(int=0))}")
    return f"({' OR '.join(parts)})"


def _spaces(spaces: Collection[UUID]) -> str:
    return ", ".join(_quote(space) for space in sorted(spaces, key=str))


def _normalised(key: str, setting: Any) -> Any:
    """A setting in a form to compare with Meilisearch's: the sets of filterable and sortable
    attributes, the stop words and the synonyms sorted and composed (NFC)."""
    if key in _UNORDERED and isinstance(setting, list):
        return sorted(unicodedata.normalize("NFC", str(item)) for item in setting)
    if key == "synonyms" and isinstance(setting, dict):
        return {
            unicodedata.normalize("NFC", str(word)): sorted(
                unicodedata.normalize("NFC", str(other)) for other in others
            )
            for word, others in setting.items()
        }
    return setting


def _estimate(
    items: Sequence[Mapping[str, Any]],
    worded: Mapping[str, Any],
    word_total: int,
    total: int,
    *,
    exhausted: bool,
    cut: bool,
) -> int:
    """How many hits the hybrid search has: all of `items` where the candidates ran out
    (`exhausted`); where the floor of the meaning `cut` some, `items` and the words' hits
    beyond them (`worded` holds the first page of the words, `word_total` counts them all), not
    the meaning's documents beyond the candidates; else what Meilisearch estimates."""
    if exhausted:
        return len(items)
    if cut:
        here = {str(item["id"]) for item in items}
        beyond = sum(1 for key in worded if key not in here) + max(0, word_total - len(worded))
        return len(items) + beyond
    return max(total, len(items))


def _total(data: Mapping[str, Any]) -> int:
    return int(data.get("estimatedTotalHits", data.get("totalHits", 0)))


def _quote(value: object) -> str:
    return json.dumps(str(value))


def _characters(text: str, spans: Sequence[tuple[int, int]]) -> list[TextMatch]:
    """Meilisearch's positions (`start`, `length`, sorted) count the bytes of UTF-8: as
    characters of `text`. It names the parts of a compound one by one ("Miet", "vertrag"):
    parts that touch are one match. Spans outside the text are left out."""
    encoded = text.encode("utf-8")
    joined: list[list[int]] = []
    for start, length in spans:
        if start < 0 or length <= 0 or start + length > len(encoded):
            continue
        if joined and start <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], start + length)
        else:
            joined.append([start, start + length])
    matches = []
    at = characters = 0  # counted on from the last match, not from the start each time
    for start, end in joined:
        characters += len(encoded[at:start].decode("utf-8", "ignore"))
        begin = characters
        characters += len(encoded[start:end].decode("utf-8", "ignore"))
        matches.append(TextMatch(begin, characters))
        at = end
    return matches


def _stamp(document: IndexDocument, part: str) -> str | None:
    return None if document.embedding is None else str(getattr(document.embedding, part))


def _unmarked(text: str) -> str:
    """The text without the characters that mark matches in a snippet."""
    return text.replace(HIGHLIGHT_START, "").replace(HIGHLIGHT_END, "")


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _checked(response: httpx2.Response) -> httpx2.Response:
    if response.status_code >= 400:
        raise SearchIndexError(f"Meilisearch: HTTP {response.status_code}: {_message(response)}")
    return response


def _json(response: httpx2.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        raise SearchIndexError("Meilisearch sent no JSON") from None
    if not isinstance(data, dict):
        raise SearchIndexError("Meilisearch sent no JSON object")
    return data


def _code(response: httpx2.Response) -> str | None:
    try:
        return str(response.json()["code"])
    except ValueError, KeyError, TypeError:
        return None


def _message(response: httpx2.Response) -> str:
    try:
        data = response.json()
        text = f"{data['code']}: {data['message']}"
    except ValueError, KeyError, TypeError:
        text = response.text
    return excerpt(text) or response.reason_phrase


def _state_of(item: Mapping[str, Any]) -> IndexState:
    """The state of an entry; stale (`UNREADABLE_VERSION`) if only its id is usable;
    SearchIndexError without a document id."""
    try:
        id = DocumentId(_uuid(item["id"]))
    except KeyError, TypeError, ValueError:
        raise SearchIndexError("Meilisearch sent a document without a document id") from None
    try:
        model, digest = item.get("embedding_model"), item.get("embedding_digest")
        return IndexState(
            id=id,
            version=int(item["version"]),
            embedding=(
                EmbeddingStamp(
                    str(model),
                    str(digest),
                    tuple(str(section) for section in item.get("embedding_sections") or ()),
                )
                if model and digest
                else None
            ),
            layout=int(item.get("layout") or FIRST_LAYOUT),
        )
    except KeyError, TypeError, ValueError:
        return IndexState(id=id, version=UNREADABLE_VERSION, embedding=None, layout=FIRST_LAYOUT)


def _vectors_of(item: Mapping[str, Any]) -> tuple[tuple[float, ...], ...]:
    try:
        embeddings = (item.get("_vectors") or {}).get(EMBEDDER) or {}
        return tuple(tuple(float(x) for x in vector) for vector in embeddings.get("embeddings", ()))
    except AttributeError, TypeError, ValueError:
        raise SearchIndexError("Meilisearch sent unusable vectors") from None


def _hit_of(item: Mapping[str, Any], *, worded: bool) -> SearchHit:
    formatted = item.get("_formatted") or {}
    score = item.get("_rankingScore")
    return SearchHit(
        id=DocumentId(_uuid(item["id"])),
        version=int(item["version"]),
        score=float(score) if isinstance(score, int | float) else None,
        snippet=segments(str(formatted.get("text") or "")),
        worded=worded,
    )


def segments(marked: str) -> tuple[Segment, ...]:
    """Split text marked with the highlight characters into segments."""
    result: list[Segment] = []
    position = 0
    while position < len(marked):
        start = marked.find(HIGHLIGHT_START, position)
        if start == -1:
            result.append(Segment(marked[position:]))
            break
        if start > position:
            result.append(Segment(marked[position:start]))
        end = marked.find(HIGHLIGHT_END, start + 1)
        end = len(marked) if end == -1 else end
        if end > start + 1:
            result.append(Segment(marked[start + 1 : end], match=True))
        position = end + 1
    return tuple(result)


def _uuid(value: object) -> UUID:
    return UUID(str(value))
