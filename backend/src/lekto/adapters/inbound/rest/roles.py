"""`/roles`: the roles admins make, each giving rights of roles (`manage:…`) to its members."""

from uuid import UUID

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, Authenticated, SessionPrincipal, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import ADMINS_ONLY, SESSION_ONLY_NOTE
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.roles import RoleCreate, RoleOut, RolePatch
from lekto.core.domain.ids import RoleId
from lekto.core.domain.rights import TokenRight

router = APIRouter(
    route_class=area(TokenRight.SYSTEM_READ, TokenRight.SYSTEM_WRITE),
    prefix="/roles",
    tags=["roles"],
    dependencies=PROTECTED,
)

PROVIDER_NOTE = (
    " With `LEKTO_OIDC_GROUPS_CLAIM`, a user linked to the identity provider gets the roles "
    "named like their groups at every sign-in; changing their roles here: 409 "
    "(`roles_from_provider`)."
)


@router.get(
    "",
    summary="List roles",
    description=ADMINS_ONLY + " Every role with its rights and members, by name.",
    response_model=list[RoleOut],
    responses=problem_responses(401, 403),
)
async def list_roles(principal: Authenticated, context: Context) -> list[RoleOut]:
    return [RoleOut.of(view) for view in await context.services.roles.list_roles(principal.actor)]


@router.get(
    "/{id}",
    summary="A role",
    description=ADMINS_ONLY,
    response_model=RoleOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def get_role(id: UUID, principal: Authenticated, context: Context) -> RoleOut:
    return RoleOut.of(await context.services.roles.get(principal.actor, RoleId(id)))


@router.post(
    "",
    status_code=201,
    summary="Make a role",
    description=ADMINS_ONLY
    + " Its members get its rights at once. An unknown member: 404; a deleted one: 409."
    + PROVIDER_NOTE
    + SESSION_ONLY_NOTE,
    response_model=RoleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def create_role(body: RoleCreate, admin: SessionPrincipal, context: Context) -> RoleOut:
    created = await context.services.roles.create(
        admin.actor, body.name, body.rights, members=body.member_ids()
    )
    return RoleOut.of(created)


@router.patch(
    "/{id}",
    summary="Change a role",
    description=ADMINS_ONLY
    + " What is given changes; `members` are exactly the users who have it from now on. Rights "
    "follow at once, for sessions and API tokens alike." + PROVIDER_NOTE + SESSION_ONLY_NOTE,
    response_model=RoleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_role(
    id: UUID, body: RolePatch, admin: SessionPrincipal, context: Context
) -> RoleOut:
    changed = await context.services.roles.change(
        admin.actor, RoleId(id), name=body.name, rights=body.rights, members=body.member_ids()
    )
    return RoleOut.of(changed)


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete a role",
    description=ADMINS_ONLY
    + " Its members lose its rights at once; a group of that name at the identity provider "
    "gives nothing any more." + SESSION_ONLY_NOTE,
    responses=problem_responses(401, 403, 404, 422),
)
async def delete_role(id: UUID, admin: SessionPrincipal, context: Context) -> None:
    await context.services.roles.delete(admin.actor, RoleId(id))
