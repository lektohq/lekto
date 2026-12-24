"""`/folder-rules`: what the intake folders' files bring in, for admins."""

from uuid import UUID

from fastapi import APIRouter

from lekto.adapters.inbound.rest.auth import PROTECTED, READS, CurrentUser, area
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.params import needs
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.folder_rules import (
    DryRunFileOut,
    FolderRuleCreate,
    FolderRuleDryRun,
    FolderRuleOut,
    FolderRulePatch,
)
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, UserId
from lekto.core.domain.rights import TokenRight
from lekto.core.services.folder_rules import DRY_RUN_FILES

SYSTEM_AREA = area(TokenRight.SYSTEM_READ, TokenRight.SYSTEM_WRITE)
router = APIRouter(
    route_class=SYSTEM_AREA, prefix="/folder-rules", tags=["folder rules"], dependencies=PROTECTED
)

WHO = needs(TokenRight.MANAGE_INTAKE)
HOW = (
    "Of a folder's active rules the first that matches a file decides, by priority (higher "
    "first, as with document rules), the same priority by name; a file no rule takes goes by "
    "the folder's fallback."
)
CHECKS = "The person must be active, the space one they file into (422)."


@router.get(
    "",
    summary="List folder rules",
    description=f"Every folder rule, by folder, priority and name. {HOW} {WHO}",
    response_model=list[FolderRuleOut],
    responses=problem_responses(401, 403),
)
async def list_folder_rules(user: CurrentUser, context: Context) -> list[FolderRuleOut]:
    return [FolderRuleOut.of(rule) for rule in await context.services.folder_rules.list_rules(user)]


@router.post(
    "",
    status_code=201,
    summary="Create a folder rule",
    description=(
        f"{HOW} {CHECKS} A new active rule brings its folder's next run forward to now, which "
        f"gives it the files waiting for a rule. {WHO}"
    ),
    response_model=FolderRuleOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def create_folder_rule(
    body: FolderRuleCreate, user: CurrentUser, context: Context
) -> FolderRuleOut:
    rule = await context.services.folder_rules.create(
        user, IntakeFolderId(body.folder_id), UserId(body.user_id), body.changes(body.name)
    )
    return FolderRuleOut.of(rule)


@router.post(
    "/dry-run",
    summary="Dry run of a folder rule",
    description=(
        f"What a rule (saved or not; with `rule_id` in place of the stored one) would do with the "
        f"folder's latest {DRY_RUN_FILES} files and every file still waiting for a rule "
        "(`waiting`), as Lekto recorded them, the latest first: whether its conditions hold and "
        "who would decide each, this rule, another before it, or the folder's fallback. A "
        f"waiting file goes to its rule at the next run. Reads only. {WHO}"
    ),
    response_model=list[DryRunFileOut],
    responses=problem_responses(401, 403, 404, 422),
    openapi_extra=READS,
)
async def dry_run_folder_rule(
    body: FolderRuleDryRun, user: CurrentUser, context: Context
) -> list[DryRunFileOut]:
    found = await context.services.folder_rules.dry_run(
        user,
        IntakeFolderId(body.folder_id),
        UserId(body.user_id),
        body.changes(body.name),
        rule=None if body.rule_id is None else FolderRuleId(body.rule_id),
    )
    return [DryRunFileOut.of(item) for item in found]


@router.get(
    "/{id}",
    summary="A folder rule",
    description=WHO,
    response_model=FolderRuleOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def get_folder_rule(id: UUID, user: CurrentUser, context: Context) -> FolderRuleOut:
    return FolderRuleOut.of(await context.services.folder_rules.get(user, FolderRuleId(id)))


@router.patch(
    "/{id}",
    summary="Change a folder rule",
    description=(
        "Checks as when creating. Switching a rule on brings its folder's next run forward to "
        f"now, which gives it the files waiting for a rule. {WHO}"
    ),
    response_model=FolderRuleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def update_folder_rule(
    id: UUID, body: FolderRulePatch, user: CurrentUser, context: Context
) -> FolderRuleOut:
    rule = await context.services.folder_rules.change(
        user, FolderRuleId(id), body.changes(body.name)
    )
    return FolderRuleOut.of(rule)


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete a folder rule",
    description=WHO,
    responses=problem_responses(401, 403, 404, 422),
)
async def delete_folder_rule(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.folder_rules.delete(user, FolderRuleId(id))
