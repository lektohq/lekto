"""Search: `POST /documents/search` (words and meaning in one call) and `POST /search/reindex`."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from lekto.adapters.inbound.rest.auth import PROTECTED, READS, CurrentUser, area, right
from lekto.adapters.inbound.rest.context import Context, Indexing, Search
from lekto.adapters.inbound.rest.documents import DocumentSort, order_of
from lekto.adapters.inbound.rest.params import AllDocuments, Filter, InInbox, needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.documents import ListedDocument
from lekto.adapters.inbound.rest.schemas.search import (
    IndexCheckOut,
    SearchIn,
    SearchPlacesOut,
    SearchResultItem,
    SearchResultPage,
    SearchStatusOut,
    SnippetSegment,
)
from lekto.adapters.inbound.schemas import ReasonOut
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.search_index import MAX_HITS, MAX_LIMIT, SEARCH_PAGE

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(route_class=DOCUMENTS_AREA, tags=["search"], dependencies=PROTECTED)


@router.post(
    "/documents/search",
    openapi_extra=READS,
    summary="Search documents",
    description=(
        "Full text and, if the installation has embeddings, meaning in one call. Finds the "
        "documents within the caller's reach, the same ones as `GET /documents` lists, with the "
        "same filters (they combine; `tag_id`, `contact_group_id`, `document_type_group_id`, "
        "`topic_id` and `lane` may repeat, a topic takes the topics below it); admins search every "
        "document with `all_users` (others: 403). Each hit is checked "
        "against the permissions once more before it is returned. The index follows the "
        "documents a moment later, so a new document may take a few seconds to turn up. "
        f"Pages are by `offset`; at most {MAX_HITS} hits can be reached. `sort`: by relevance (the "
        "default), or by a key as in `GET /documents`, relevance breaking ties. The words go "
        "in the body; the filters and the rest stay query parameters."
    ),
    response_model=SearchResultPage,
    responses=problem_responses(401, 403, 422, 503),
)
async def search_documents(
    body: SearchIn,
    user: CurrentUser,
    search: Search,
    context: Context,
    filter: Filter,
    sort: Annotated[
        DocumentSort | Literal["relevance"],
        Query(description="`relevance` or a key."),
    ] = "relevance",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = SEARCH_PAGE,
    offset: Annotated[int, Query(ge=0, le=MAX_HITS)] = 0,
    semantic_ratio: Annotated[
        float | None,
        Query(
            ge=0,
            le=1,
            description="Weight of the meaning against the words: 0 words only, 1 meaning "
            "only. Default: the installation's setting.",
        ),
    ] = None,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> SearchResultPage:
    page = await search.search(
        user,
        body.q,
        filter,
        offset=offset,
        limit=limit,
        semantic_ratio=semantic_ratio,
        order=None if sort == "relevance" else order_of(sort),
        all_users=all_users,
        in_inbox=in_inbox,
    )
    by_resubmission = await context.documents.rules_by_resubmission(
        item.document for item in page.items
    )
    return SearchResultPage(
        items=[
            SearchResultItem(
                document=ListedDocument.listed(
                    item.document, item.access, item.in_inbox, by_resubmission=by_resubmission
                ),
                score=item.score,
                snippet=[SnippetSegment(text=s.text, match=s.match) for s in item.snippet],
            )
            for item in page.items
        ],
        estimated_total=page.estimated_total,
        word_total=page.word_total,
        next_offset=page.next_offset,
        semantic=page.semantic,
        mode=page.mode,
        reason=None if page.reason is None else ReasonOut.of(page.reason),
        meaning_pending=page.meaning_pending,
        total_at_least=page.total_at_least,
    )


@router.post(
    "/documents/{id}/search-places",
    openapi_extra=READS,
    summary="Where the words of a search stand in a document",
    description=(
        "For a hit of `POST /documents/search`: where the words of `q` stand in the document's "
        "text, as the search matches them (the parts of compounds, the synonyms), and where its "
        "pages show them, the best place marked. Short leftovers of the splitting of words are "
        "left out unless a word that short was asked for. Needs read access. The words go in "
        "the body, as in the search."
    ),
    response_model=SearchPlacesOut,
    responses=problem_responses(401, 404, 422, 503),
)
async def search_places(
    id: UUID, body: SearchIn, user: CurrentUser, search: Search
) -> SearchPlacesOut:
    return SearchPlacesOut.of(await search.places(user, DocumentId(id), body.q))


@router.post(
    "/documents/search/warm",
    openapi_extra=right(TokenRight.DOCUMENTS_READ),
    status_code=204,
    summary="Get the search ready",
    description=(
        "Has the model of the embeddings loaded before a search needs it, e.g. as soon as a "
        "person starts typing: one embedding in the background, at most once a minute. "
        "Answers at once."
    ),
    responses=problem_responses(401, 503),
)
async def warm_search(user: CurrentUser, search: Search) -> None:
    await search.warm(user)


@router.post(
    "/search/reindex",
    openapi_extra=right(TokenRight.SYSTEM_WRITE),
    status_code=202,
    summary="Rebuild the search index",
    description=(
        needs(TokenRight.MANAGE_SYSTEM)
        + " Builds a new index from the database and the stored files next to the "
        "active one and swaps it in when it is complete; the search keeps working meanwhile. "
        "Runs in the background and may take long; a rebuild that is queued or running is not "
        "queued twice."
    ),
    response_class=Response,
    responses={202: {"description": "Queued."}, **problem_responses(401, 403, 503)},
)
async def reindex(user: CurrentUser, indexing: Indexing) -> Response:
    await indexing.request_rebuild(user)
    return Response(status_code=202)


@router.get(
    "/search/status",
    openapi_extra=right(TokenRight.SYSTEM_READ),
    summary="The state of the search index",
    description=(
        "How many documents the database and the index hold, how many have vectors, the index "
        "jobs running and waiting with an estimate of when they are through, how long index "
        "jobs ran with and without embedding, and the embedding model. Every user. 503 "
        "without a search index or when it cannot be reached."
    ),
    response_model=SearchStatusOut,
    responses=problem_responses(401, 503),
)
async def search_status(user: CurrentUser, indexing: Indexing) -> SearchStatusOut:
    return SearchStatusOut.of(await indexing.status(user))


@router.post(
    "/search/check",
    summary="Check the search index",
    description=(
        needs(TokenRight.MANAGE_SYSTEM)
        + " Compares every document in the database with the index and counts "
        "what is current, missing, stale and left over; nothing is queued or removed (the "
        "next reconciliation does that). Reads the whole index: seconds for some thousand "
        "documents."
    ),
    response_model=IndexCheckOut,
    responses=problem_responses(401, 403, 503),
    openapi_extra={**READS, **right(TokenRight.SYSTEM_READ)},
)
async def check_index(user: CurrentUser, indexing: Indexing) -> IndexCheckOut:
    return IndexCheckOut.of(await indexing.check(user))
