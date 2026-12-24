"""The version of Lekto and whether a newer one is out
(`.knowledge/closed/update-notifier-fas.md`)."""

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, SYSTEM_AREA, CurrentUser
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.releases import ReleaseOut, VersionOut
from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.adapters.inbound.schemas import maybe

router = APIRouter(
    route_class=SYSTEM_AREA, prefix="/version", tags=["system"], dependencies=PROTECTED
)


@router.get(
    "",
    summary="The version and whether a newer one is out",
    description=(
        "The running versions of Lekto and of this API, and what the last look at Lekto's "
        "releases found (the worker asks GitHub every hour unless "
        "`LEKTO_UPDATE_CHECK_ENABLED` is off)."
    ),
    response_model=VersionOut,
    responses=problem_responses(401, 403),
)
async def version(user: CurrentUser, context: Context) -> VersionOut:
    status = await context.services.updates.status(user)
    return VersionOut(
        lekto_version=status.running,
        api_version=API_VERSION,
        update_check=status.checking,
        checked_at=status.checked_at,
        latest=maybe(ReleaseOut.of, status.latest),
        update_available=status.update_available,
    )
