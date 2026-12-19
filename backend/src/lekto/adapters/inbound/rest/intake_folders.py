"""`/intake-folders`: the folders Lekto reads files from, for admins."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from lekto.adapters.inbound.rest.auth import PROTECTED, READS, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.intake_folders import (
    FolderCheckBody,
    FolderFilePageOut,
    FolderFileSummaryOut,
    IntakeFolderCreate,
    IntakeFolderOut,
    IntakeFolderPatch,
    PathCheckOut,
)
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.folder_intake import FolderOutcome
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId
from lekto.core.domain.rights import TokenRight
from lekto.core.ports.repository import PAGE_LIMIT, PAGE_SIZE

SYSTEM_AREA = area(TokenRight.SYSTEM_READ, TokenRight.SYSTEM_WRITE)
router = APIRouter(
    route_class=SYSTEM_AREA,
    prefix="/intake-folders",
    tags=["intake folders"],
    dependencies=PROTECTED,
)

WHO = needs(TokenRight.MANAGE_INTAKE)
CHECKS = (
    "The person of the fallback must be an active user, with `everything` (422); the path an "
    "absolute one, the targets not the folder itself or one above it (422). 409: a folder has "
    "that name (regardless of case), or the folder clashes with another: one lies in the "
    "other, or a target of one in the other."
)
FILES = (
    "Where a folder is, its targets and whether Lekto deletes or moves a taken file (`path`, "
    "`after`, `move_to`, `failed_to`) only an admin sets, a new folder so too (403 "
    "`admins_only`)."
)


@router.get(
    "",
    summary="List intake folders",
    description=f"All intake folders by name, with the status of their runs. {WHO}",
    response_model=list[IntakeFolderOut],
    responses=problem_responses(401, 403),
)
async def list_intake_folders(user: CurrentUser, context: Context) -> list[IntakeFolderOut]:
    return [IntakeFolderOut.of(item) for item in await context.intake_folders.list_folders(user)]


@router.post(
    "",
    status_code=201,
    summary="Create an intake folder",
    description=f"A worker reads it from then on. {CHECKS} {FILES} {WHO}",
    response_model=IntakeFolderOut,
    responses=problem_responses(401, 403, 409, 422),
)
async def create_intake_folder(
    body: IntakeFolderCreate, user: CurrentUser, context: Context
) -> IntakeFolderOut:
    folder = await context.intake_folders.create(
        user, name=body.name, path=body.path, changes=body.settings()
    )
    return IntakeFolderOut.of(folder)


@router.post(
    "/check",
    summary="Check a folder's paths",
    description=(
        "What is at the folder's path and its targets in the container, as the form holds "
        "them: whether a folder is there, whether Lekto may read and write in it, how many "
        "files and folders lie directly in it (`move_to` only with `after: move`). A missing "
        "target Lekto makes when it first moves a file there. 422 for a path that is none; 409 "
        "if the folder would clash with another than `folder_id`. Other paths or another "
        f"`after` than those of the folder `folder_id` only for an admin (403 `admins_only`). {WHO}"
    ),
    response_model=list[PathCheckOut],
    responses=problem_responses(401, 403, 409, 422),
    openapi_extra=READS,
)
async def check_intake_folder(
    body: FolderCheckBody, user: CurrentUser, context: Context
) -> list[PathCheckOut]:
    checks = await context.intake_folders.check(
        user,
        path=body.path,
        after=body.after,
        move_to=body.move_to,
        failed_to=body.failed_to,
        folder_id=None if body.folder_id is None else IntakeFolderId(body.folder_id),
    )
    return [PathCheckOut.of(item) for item in checks]


@router.post(
    "/{id}/scan",
    status_code=202,
    summary="Read an intake folder now",
    description=(
        "Brings the folder's next run forward to now; a worker does it. A file seen for the "
        f"first time is taken at a later run, once it stands still. 422 if the folder is paused. "
        f"{WHO}"
    ),
    responses=problem_responses(401, 403, 404, 422),
)
async def scan_intake_folder(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.intake_folders.scan_now(user, IntakeFolderId(id))


@router.get(
    "/{id}/files",
    summary="The files an intake folder brought",
    description=(
        "Latest first: what became of each file, the rule that took it (afterwards, `later`), "
        "its document as far as the caller may read it and where the file went; for a file no "
        "rule took yet the rule that takes it at the next run. `outcome` and `rule_id` narrow "
        "the log; `GET /intake-folders/{id}/files/summary` counts it by outcome. "
        f"{WHO}"
    ),
    response_model=FolderFilePageOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def list_folder_files(
    id: UUID,
    user: CurrentUser,
    context: Context,
    outcome: Annotated[list[FolderOutcome] | None, Query(description="Repeat for several.")] = None,
    rule_id: Annotated[UUID | None, Query(description="Only the files this rule took.")] = None,
    offset: Annotated[int, Query(ge=0, le=MAX_POSITION)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE_LIMIT)] = PAGE_SIZE,
) -> FolderFilePageOut:
    page = await context.intake_folders.files(
        user,
        IntakeFolderId(id),
        outcomes=frozenset(outcome) if outcome else None,
        rule=None if rule_id is None else FolderRuleId(rule_id),
        offset=offset,
        limit=limit,
    )
    return FolderFilePageOut.of(page, offset)


@router.get(
    "/{id}/files/summary",
    summary="What the log of an intake folder holds",
    description=(
        "How many files by outcome (of those `rule_id` took, if given), the folder's rules, and "
        f"how many files no rule took yet each active rule takes at the next run. {WHO}"
    ),
    response_model=FolderFileSummaryOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def folder_file_summary(
    id: UUID,
    user: CurrentUser,
    context: Context,
    rule_id: Annotated[UUID | None, Query(description="Only the files this rule took.")] = None,
) -> FolderFileSummaryOut:
    summary = await context.intake_folders.file_summary(
        user, IntakeFolderId(id), rule=None if rule_id is None else FolderRuleId(rule_id)
    )
    return FolderFileSummaryOut.of(summary)


@router.get(
    "/{id}",
    summary="An intake folder",
    description=WHO,
    response_model=IntakeFolderOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def get_intake_folder(id: UUID, user: CurrentUser, context: Context) -> IntakeFolderOut:
    return IntakeFolderOut.of(await context.intake_folders.get(user, IntakeFolderId(id)))


@router.patch(
    "/{id}",
    summary="Change an intake folder",
    description=(
        f"Checks as when creating; a change counts at the next run, which comes now. {FILES} {WHO}"
    ),
    response_model=IntakeFolderOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def update_intake_folder(
    id: UUID, body: IntakeFolderPatch, user: CurrentUser, context: Context
) -> IntakeFolderOut:
    folder = await context.intake_folders.change(user, IntakeFolderId(id), body.changes())
    return IntakeFolderOut.of(folder)


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete an intake folder",
    description=(f"With its rules and log. The files in the folder stay, the documents too. {WHO}"),
    responses=problem_responses(401, 403, 404, 422),
)
async def delete_intake_folder(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.intake_folders.delete(user, IntakeFolderId(id))
