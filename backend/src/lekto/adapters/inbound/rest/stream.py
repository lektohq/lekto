"""`/documents/stream`: the documents a filter finds, in lanes
(`.knowledge/architecture/stream-view.md`)."""

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import AllDocuments, Filter, InInbox
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.stream import StreamOut
from lekto.core.domain.rights import TokenRight
from lekto.core.services.stream import LIMIT, MAX_LANES

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/documents", tags=["documents"], dependencies=PROTECTED
)


@router.get(
    "/stream",
    summary="The documents in a stream",
    description=(
        "The documents the filters of `GET /documents` find among those the caller reads "
        "(with `all_users`, an admin's, every user's), `in_inbox` too, in lanes: a series (one "
        "contact and type, and one contract or customer number, at a steady interval) with the "
        "relation target its documents refer to at its start and the document it expects next; "
        "branches (documents that refer to one of a series or to its target, with the chain of "
        "theirs); chains of documents related only among themselves; and the rest in one lane. "
        f"At most the {LIMIT} newest documents (`truncated`); beyond {MAX_LANES} lanes of "
        "series and chains the rest come folded."
    ),
    response_model=StreamOut,
    responses=problem_responses(401, 403, 422),
)
async def stream(
    user: CurrentUser,
    context: Context,
    filter: Filter,
    all_users: AllDocuments = False,
    in_inbox: InInbox = None,
) -> StreamOut:
    found = await context.services.stream.stream(
        user, filter, all_users=all_users, in_inbox=in_inbox
    )
    return StreamOut.of(found)
