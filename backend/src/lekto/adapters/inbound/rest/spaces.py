"""`/spaces`: the spaces the caller is a member of (with `all_users`, every space for admins),
and their members."""

from uuid import UUID

from fastapi import APIRouter, Response

from lekto.adapters.inbound.rest.auth import PROTECTED, Authenticated, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import AllSpaces
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.spaces import MemberIn, SpaceCreate, SpaceOut, SpacePatch
from lekto.core.domain.changes import UNSET
from lekto.core.domain.ids import SpaceId, UserId
from lekto.core.domain.permissions import space_role
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.spaces import Space
from lekto.core.services.auth import Principal

SPACES_AREA = area(TokenRight.SPACES_READ, TokenRight.SPACES_WRITE)
router = APIRouter(
    route_class=SPACES_AREA, prefix="/spaces", tags=["spaces"], dependencies=PROTECTED
)

EDITORS = "Editors of the space and admins."


@router.get(
    "",
    summary="List spaces",
    description=(
        "The spaces the caller is a member of, admins too, their personal space among them "
        "(`personal_of`); with `all_users` every space (admins only). An admin's rights reach "
        "every space either way. By how they read: a personal space by its person's name, "
        "case and accents aside."
    ),
    response_model=list[SpaceOut],
    responses=problem_responses(401, 403, 422),
)
async def list_spaces(
    principal: Authenticated, context: Context, all_users: AllSpaces = False
) -> list[SpaceOut]:
    spaces = await context.services.spaces.list_spaces(principal.actor, all_users)
    people = await context.services.spaces.members(principal.actor, spaces)
    return [SpaceOut.of(space, principal.user, people) for space in spaces]


@router.post(
    "",
    status_code=201,
    summary="Create a space",
    description=(
        "Names of the spaces that are nobody's personal one are unique regardless of case "
        "(409). The caller edits the space; `members` adds active users (an unknown or "
        "deactivated user: 404). An admin may give the members alone, one of whom edits (422 "
        "otherwise)."
    ),
    response_model=SpaceOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def create_space(body: SpaceCreate, principal: Authenticated, context: Context) -> SpaceOut:
    members = (
        None
        if body.members is None
        else {UserId(member.user_id): member.role for member in body.members}
    )
    space = await context.services.spaces.create(
        principal.actor, body.name, members=members, description=body.description
    )
    return await _out(space, principal, context)


@router.get(
    "/{id}",
    summary="A space",
    response_model=SpaceOut,
    responses=problem_responses(401, 404, 422),
)
async def get_space(id: UUID, principal: Authenticated, context: Context) -> SpaceOut:
    return await _out(
        await context.services.spaces.get(principal.actor, SpaceId(id)), principal, context
    )


@router.patch(
    "/{id}",
    summary="Rename or describe a space",
    description=EDITORS
    + " A personal space keeps its name (422); its description its user writes. The "
    "description tells the language model what belongs in the space.",
    response_model=SpaceOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_space(
    id: UUID, body: SpacePatch, principal: Authenticated, context: Context
) -> SpaceOut:
    space = await context.services.spaces.change(
        principal.actor,
        SpaceId(id),
        name=body.name,
        description=body.description if "description" in body.model_fields_set else UNSET,
    )
    return await _out(space, principal, context)


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete a space",
    description=EDITORS
    + " Not a personal space, and only while it is empty (409). Its rules go with it; other "
    "rules that file into it are switched off.",
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def delete_space(id: UUID, principal: Authenticated, context: Context) -> None:
    await context.services.spaces.delete(principal.actor, SpaceId(id))


@router.put(
    "/{id}/members/{user_id}",
    summary="Add a member or change their role",
    description=(
        EDITORS + " The members of a personal space are chosen by its user and admins. The "
        "user of a personal space always edits it, and a space keeps one editor (422); an "
        "unknown or deactivated user is not found (404). Readers see the green documents, "
        "editors every document."
    ),
    response_model=SpaceOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def set_member(
    id: UUID, user_id: UUID, body: MemberIn, principal: Authenticated, context: Context
) -> SpaceOut:
    space = await context.services.spaces.set_member(
        principal.actor, SpaceId(id), UserId(user_id), body.role
    )
    return await _out(space, principal, context)


@router.delete(
    "/{id}/members/{user_id}",
    summary="Remove a member",
    description=(
        EDITORS + " As adding one; and every member leaves a space themselves with their own "
        "id, a reader too (204: the caller no longer sees the space). The user of a personal "
        "space stays, and a space keeps one editor (422)."
    ),
    response_model=SpaceOut,
    responses={
        204: {"description": "The caller left the space."},
        **problem_responses(401, 403, 404, 422),
    },
)
async def remove_member(
    id: UUID, user_id: UUID, principal: Authenticated, context: Context
) -> SpaceOut | Response:
    space = await context.services.spaces.remove_member(
        principal.actor, SpaceId(id), UserId(user_id)
    )
    if space_role(principal.user, space) is None:
        return Response(status_code=204)
    return await _out(space, principal, context)


async def _out(space: Space, principal: Principal, context: Context) -> SpaceOut:
    return SpaceOut.of(
        space, principal.user, await context.services.spaces.members(principal.actor, [space])
    )
