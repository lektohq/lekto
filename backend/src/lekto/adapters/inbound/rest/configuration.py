"""`/configuration`: the settings of the API and the worker, for admins
(`.knowledge/decisions/2026-12-07-settings-page.md`)."""

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.configuration import ConfigurationOut
from lekto.core.domain.rights import TokenRight

SYSTEM_AREA = area(TokenRight.SYSTEM_READ, TokenRight.SYSTEM_WRITE)
router = APIRouter(
    route_class=SYSTEM_AREA, prefix="/configuration", tags=["system"], dependencies=PROTECTED
)


@router.get(
    "",
    summary="The settings of the API and the worker",
    description=(
        "Every setting as the API that answers reads it, beside the worker's as it kept it at "
        "its start: the value as text (a secret only whether it is set, and its file), where it "
        "came from (environment, configuration file or default), the default, section and "
        "role. `differs` marks where the worker's is not the API's. Read only: the settings "
        "come from the environment and the configuration file. " + needs(TokenRight.MANAGE_SYSTEM)
    ),
    response_model=ConfigurationOut,
    responses=problem_responses(401, 403),
)
async def configuration(user: CurrentUser, context: Context) -> ConfigurationOut:
    return ConfigurationOut.of(await context.services.configuration.overview(user))
