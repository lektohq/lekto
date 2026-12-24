"""`/expected`: the documents expected next by their series
(`.knowledge/architecture/series-and-expected.md`)."""

from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.automation import Zone
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import AllDocuments
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.expected import ExpectedOut, SeriesPlaceOut
from lekto.core.domain.ids import DocumentId
from lekto.core.domain.rights import TokenRight

DOCUMENTS_AREA = area(TokenRight.DOCUMENTS_READ, TokenRight.DOCUMENTS_WRITE)
router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/expected", tags=["expected"], dependencies=PROTECTED
)
series_router = APIRouter(
    route_class=DOCUMENTS_AREA, prefix="/documents", tags=["expected"], dependencies=PROTECTED
)


@router.get(
    "",
    summary="The documents expected next",
    description=(
        "The series among the documents the caller may read (with `all_users`, an admin's, "
        "every user's; others 403): documents of one contact and type, and of one contract or "
        "customer number where they show one, at least three at a steady interval. Each with "
        "its next date and where that stands today; the overdue first, then by date. Derived "
        "on each call, nothing stored; today as it is in `tz`."
    ),
    response_model=list[ExpectedOut],
    responses=problem_responses(401, 403, 422),
)
async def expected(
    user: CurrentUser, context: Context, all_users: AllDocuments = False, tz: Zone = "UTC"
) -> list[ExpectedOut]:
    found = await context.services.expected.expected(user, all_users=all_users, zone=ZoneInfo(tz))
    return [ExpectedOut.of(item) for item in found]


@series_router.get(
    "/{id}/series",
    summary="Where a document stands in its series",
    description=(
        "Needs read access. The series of the document among the documents the caller reads "
        "(as at `GET /expected`): the document before and after it, and for the newest when the "
        "next is expected; `null` for a document in no series. Derived on each call; today as "
        "it is in `tz`."
    ),
    response_model=SeriesPlaceOut | None,
    responses=problem_responses(401, 404, 422),
)
async def series(
    id: UUID, user: CurrentUser, context: Context, tz: Zone = "UTC"
) -> SeriesPlaceOut | None:
    place = await context.services.expected.place(user, DocumentId(id), zone=ZoneInfo(tz))
    return None if place is None else SeriesPlaceOut.of(place)
