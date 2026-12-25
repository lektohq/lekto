"""`/intake-spaces`: where the rules of the intake can file, for who manages it."""

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, SYSTEM_AREA, CurrentUser
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.spaces import IntakeSpaceOut
from lekto.core.domain.rights import TokenRight

router = APIRouter(
    route_class=SYSTEM_AREA,
    prefix="/intake-spaces",
    tags=["intake spaces"],
    dependencies=PROTECTED,
)


@router.get(
    "",
    summary="List spaces for intake rules",
    description=(
        "Every space, also those the caller is no member of, for the mail and folder rules, which "
        "file for anyone: its name and who edits it, no more; in the order of `GET /spaces`. "
        f"{needs(TokenRight.MANAGE_INTAKE)}"
    ),
    response_model=list[IntakeSpaceOut],
    responses=problem_responses(401, 403),
)
async def list_intake_spaces(user: CurrentUser, context: Context) -> list[IntakeSpaceOut]:
    return [
        IntakeSpaceOut.of(space) for space in await context.services.spaces.list_for_intake(user)
    ]
