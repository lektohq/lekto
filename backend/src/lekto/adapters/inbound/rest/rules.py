"""`/rules`: rules that tag, file and check documents; their versions
(`.knowledge/architecture/lekto-reasons-rest.md`)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request, Response

from lekto.adapters.inbound.rest.auth import PROTECTED, READS, CurrentUser, Via, area, right
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.cursors import decode_cursor, encode_cursor
from lekto.adapters.inbound.rest.params import AllRules
from lekto.adapters.inbound.rest.presets import EXPORT, export
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.presets import PresetExportOut
from lekto.adapters.inbound.rest.schemas.rules import (
    ApplyOutcomeOut,
    ApplyPreviewItemOut,
    ApplyPreviewOut,
    ApplyPreviewRequest,
    ApplyRequest,
    RuleApplicationOut,
    RuleChange,
    RuleCreate,
    RuleDateSampleIn,
    RuleDateSampleOut,
    RuleDatesOut,
    RuleOut,
    RulePatch,
    RuleVersionOut,
    TemplatePreviewIn,
    TemplatePreviewOut,
    TextHitOut,
    TextHitsOut,
)
from lekto.adapters.inbound.schemas import (
    MAX_POSITION,
    ReasonOut,
    RuleEffectOut,
    RuleNoteOut,
    field_json,
)
from lekto.core.domain.ids import (
    DocumentId,
    DocumentTypeId,
    FieldId,
    RuleApplicationId,
    RuleId,
    SpaceId,
)
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.rules import RuleScope
from lekto.core.domain.rules_json import date_trigger_from_json, definition_from_json
from lekto.core.services.rules.date_sample import HORIZON_YEARS
from lekto.core.services.rules.management import MAX_SPACE_RULES

RULES_AREA = area(TokenRight.RULES_READ, TokenRight.RULES_WRITE)
router = APIRouter(route_class=RULES_AREA, prefix="/rules", tags=["rules"], dependencies=PROTECTED)
templates = APIRouter(
    route_class=RULES_AREA, prefix="/templates", tags=["rules"], dependencies=PROTECTED
)

WHO_CHANGES = (
    "A space rule: the editors of its space and admins (its references are checked for the "
    "caller, who saves it). A global rule: admins."
)
WHO_READS = (
    "Global rules: everyone; space rules: the editors of their space and admins. The rules of "
    "other spaces are not found (404)."
)
ROOM = (
    f" A space holds at most {MAX_SPACE_RULES} rules: one more is refused (409, "
    "`rules_limit`); global rules have no bound."
)
CHECKS = (
    " The content is checked: operators fit the field and the field's data type, patterns "
    "compile (422, the message names the place, such as `conditions.all[1].any[0]` or "
    "`actions[2]`); contacts, types, tags, fields and spaces exist (404); a rule files only "
    "into spaces the caller may file into (403), or hands documents over into another user's "
    "personal space."
)


@router.get(
    "",
    summary="List rules",
    description=(
        "The global rules and the rules of the spaces the caller edits (with `space_id`, only "
        "that space's), in the order they are applied (priority, then global before space "
        "rules, then older first). Deleted rules are not listed."
    ),
    response_model=list[RuleOut],
    responses=problem_responses(401, 403, 422),
)
async def list_rules(
    user: CurrentUser,
    context: Context,
    scope: RuleScope | None = None,
    space_id: UUID | None = None,
    include_disabled: bool = True,
    all_users: AllRules = False,
) -> list[RuleOut]:
    rules = await context.services.rules.list_rules(
        user,
        scope=scope,
        space=None if space_id is None else SpaceId(space_id),
        include_disabled=include_disabled,
        all_users=all_users,
    )
    return [RuleOut.of(rule) for rule in rules]


@router.post(
    "",
    status_code=201,
    summary="Create a rule",
    description=(
        "Global rules: admins only (403). A space rule needs edit rights on its space (403; "
        "404 for a space the caller is no member of)." + ROOM + CHECKS
    ),
    response_model=RuleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def create_rule(body: RuleCreate, user: CurrentUser, context: Context) -> RuleOut:
    definition = definition_from_json(body.to_json())
    space = None if body.space_id is None else SpaceId(body.space_id)
    return RuleOut.of(
        await context.services.rules.create(
            user, body.scope, definition, space=space, enabled=body.enabled
        )
    )


@router.get(
    "/dates",
    summary="When the rules by date run",
    description=(
        "The time of day and the time zone of the daily run of the rules with the trigger "
        "`date`, as the API reads them; the worker reads the same settings. Everyone who reads "
        "rules."
    ),
    response_model=RuleDatesOut,
    responses=problem_responses(401, 403),
)
async def rule_dates(user: CurrentUser, context: Context) -> RuleDatesOut:
    at, zone = context.services.dates.time_of_day()
    return RuleDatesOut(time=at.strftime("%H:%M"), time_zone=zone)


@router.post(
    "/dates/sample",
    summary="The document a trigger date reaches next",
    description=(
        "For the editor of a rule with the trigger `date`, saved or not: the document whose "
        "date reaches the trigger's day next, today included (in the time zone of `TZ`), as "
        "the daily run counts it; if no document's day comes, the one whose day passed last "
        "(`passed`); `null` if no document has the date. Only documents within the caller's "
        "reach (every one in the spaces they edit, the green ones in those they read; by the "
        "date `resubmission` only those in the spaces they edit, as readers see no "
        "resubmission): of `space_id`, a space the caller is a member of (404 otherwise), or "
        f"of every space for a global rule. Looks up to {HORIZON_YEARS} years ahead and back. "
        "A field that does not exist is 404, one that holds no date 422. Nothing is stored."
    ),
    response_model=RuleDateSampleOut | None,
    responses=problem_responses(401, 403, 404, 422),
    openapi_extra=right(TokenRight.DOCUMENTS_READ),
)
async def rule_date_sample(
    body: RuleDateSampleIn, user: CurrentUser, context: Context
) -> RuleDateSampleOut | None:
    sample = await context.services.rules.date_sample(
        user,
        date_trigger_from_json(body.date.model_dump(mode="json")),
        space=None if body.space_id is None else SpaceId(body.space_id),
    )
    if sample is None:
        return None
    return RuleDateSampleOut(
        document_id=sample.document.id,
        title=sample.document.title,
        day=sample.base,
        reached=sample.reached,
        passed=sample.passed,
    )


@router.get(
    "/{id}",
    summary="A rule",
    description=WHO_READS,
    response_model=RuleOut,
    responses=problem_responses(401, 404, 422),
)
async def get_rule(id: UUID, user: CurrentUser, context: Context) -> RuleOut:
    return RuleOut.of(await context.services.rules.get(user, RuleId(id)))


@router.put(
    "/{id}",
    summary="Change a rule",
    description=(
        "Makes a new version; earlier ones stay readable. With `scope` the rule moves into "
        "another space or between a space and global: the caller changes it where it is and "
        "edits where it goes (global: admins); the version names the space. "
        + WHO_CHANGES
        + ROOM
        + CHECKS
    ),
    response_model=RuleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def change_rule(id: UUID, body: RuleChange, user: CurrentUser, context: Context) -> RuleOut:
    definition = definition_from_json(body.to_json())
    space = None if body.space_id is None else SpaceId(body.space_id)
    return RuleOut.of(
        await context.services.rules.change(
            user, RuleId(id), definition, scope=body.scope, space=space, enabled=body.enabled
        )
    )


@router.patch(
    "/{id}",
    summary="Enable or disable a rule",
    description=(
        WHO_CHANGES + " Makes no version. Enabling checks the references again: a rule "
        "disabled because something it uses was deleted stays disabled until it is changed, as "
        "does one whose current version lost every condition of its head or of a condition step "
        "with an update (422, `rule_conditions_dropped`)."
    ),
    response_model=RuleOut,
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def patch_rule(id: UUID, body: RulePatch, user: CurrentUser, context: Context) -> RuleOut:
    return RuleOut.of(await context.services.rules.set_enabled(user, RuleId(id), body.enabled))


@router.delete(
    "/{id}",
    status_code=204,
    summary="Delete a rule",
    description=(
        WHO_CHANGES + " The rule never runs again and is no longer listed; its versions stay "
        "readable."
    ),
    responses=problem_responses(401, 403, 404, 409, 422),
)
async def delete_rule(id: UUID, user: CurrentUser, context: Context) -> None:
    await context.services.rules.delete(user, RuleId(id))


@router.get(
    "/{id}/versions",
    summary="Versions of a rule",
    description="Oldest first; also of a deleted rule. " + WHO_READS,
    response_model=list[RuleVersionOut],
    responses=problem_responses(401, 404, 422),
)
async def list_rule_versions(id: UUID, user: CurrentUser, context: Context) -> list[RuleVersionOut]:
    return [
        RuleVersionOut.of(item) for item in await context.services.rules.versions(user, RuleId(id))
    ]


@router.get(
    "/{id}/versions/{number}",
    summary="A version of a rule",
    description=WHO_READS,
    response_model=RuleVersionOut,
    responses=problem_responses(401, 404, 422),
)
async def get_rule_version(
    id: UUID,
    number: Annotated[int, Path(ge=1, le=MAX_POSITION)],
    user: CurrentUser,
    context: Context,
) -> RuleVersionOut:
    return RuleVersionOut.of(await context.services.rules.version(user, RuleId(id), number))


WHO_APPLIES = (
    "A space rule: the editors of its space and admins, on the documents in its space. A "
    "global rule: anyone, on the documents they may edit (admins: every document). Documents "
    "in processing are left out."
)


@router.post(
    "/{id}/apply/preview",
    summary="Preview applying a rule to existing documents",
    description=(
        "The documents the rule's current version would change, newest first, with what would "
        "change and the conflicts (a field that has another value). Each shows the chain as "
        "applying runs it: the rules of the spaces the rule files it into, and of the spaces "
        "those file it into (each at most once), and where it ends up; with conflicts also when "
        "they are accepted. Only documents the rule's conditions on contact, type, their groups, "
        "topic, tags and fields do not rule out are looked at. Nothing is stored. " + WHO_APPLIES
    ),
    response_model=ApplyPreviewOut,
    responses=problem_responses(401, 403, 404, 422),
    openapi_extra=READS,
)
async def preview_apply(
    id: UUID, body: ApplyPreviewRequest, user: CurrentUser, context: Context
) -> ApplyPreviewOut:
    preview = await context.services.rule_applications.preview(
        user, RuleId(id), before=decode_cursor(body.cursor), limit=body.limit
    )
    return ApplyPreviewOut(
        rule_id=preview.rule.id,
        version=preview.rule.current.number,
        items=[
            ApplyPreviewItemOut(
                document_id=item.document.id,
                title=item.document.title,
                contact_id=item.document.contact_id,
                document_type_id=item.document.document_type_id,
                document_date=item.document.document_date,
                created_at=item.document.created_at,
                page_count=item.document.page_count,
                changes=[RuleEffectOut.of(effect) for effect in item.effects],
                conflicts=[RuleNoteOut.of(note) for note in item.conflicts],
                notes=[RuleNoteOut.of(note) for note in item.notes],
                outcome=ApplyOutcomeOut.of(item.outcome),
                accepted=None if item.accepted is None else ApplyOutcomeOut.of(item.accepted),
                sends=[send.webhook_id for send in item.sends],
                sends_refused=[ReasonOut.of(reason) for reason in item.refused],
                reached=item.reached,
            )
            for item in preview.items
        ],
        next_cursor=None if preview.next_cursor is None else encode_cursor(preview.next_cursor),
        looked_at=preview.looked_at,
        total=preview.total,
        max_documents=context.services.rule_applications.max_documents,
    )


@router.get(
    "/{id}/apply/hits/{document_id}",
    summary="Where a rule's text conditions hit a document",
    description=(
        "For each text condition of the rule's current version (`contains`, `matches`) the "
        "places the document's pages show a hit, as the rules read the text: a text as whole "
        "words, a pattern on the text with whitespace collapsed (with the time limit of the "
        "rules: 422 when it runs out). Empty without text conditions, or for a document without "
        "text or the words of its pages. Needs read access to the document. " + WHO_APPLIES
    ),
    response_model=TextHitsOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def apply_hits(
    id: UUID, document_id: UUID, user: CurrentUser, context: Context
) -> TextHitsOut:
    hits = await context.services.rule_applications.hits(user, RuleId(id), DocumentId(document_id))
    return TextHitsOut(hits=[TextHitOut.of(hit) for hit in hits])


@router.post(
    "/{id}/apply",
    status_code=202,
    summary="Apply a rule to existing documents",
    description=(
        "Applies the given version to the selected documents in the background; follow it at "
        "`GET /rule-applications/{id}`. Rights are checked again for every document. Conflicts "
        "are applied only for documents in `accept_conflicts`; forced reviews do not act. A "
        "version that lost every condition of its head or of a condition step with an update is "
        "422 (`rule_conditions_dropped`). " + WHO_APPLIES
    ),
    response_model=RuleApplicationOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def apply_rule(
    id: UUID,
    body: ApplyRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    via: Via,
    context: Context,
) -> RuleApplicationOut:
    application = await context.services.rule_applications.start(
        user,
        RuleId(id),
        version=body.version,
        documents=[DocumentId(item) for item in body.document_ids],
        accept_conflicts=[DocumentId(item) for item in body.accept_conflicts],
        via=via,
    )
    response.headers["Location"] = str(request.url_for("get_application", id=application.id).path)
    return RuleApplicationOut.of(application)


applications = APIRouter(
    route_class=RULES_AREA, prefix="/rule-applications", tags=["rules"], dependencies=PROTECTED
)


@applications.get(
    "/{id}",
    summary="Progress of a rule application",
    description="For the user who started it and admins.",
    response_model=RuleApplicationOut,
    responses=problem_responses(401, 404, 422),
)
async def get_application(id: UUID, user: CurrentUser, context: Context) -> RuleApplicationOut:
    return RuleApplicationOut.of(
        await context.services.rule_applications.get(user, RuleApplicationId(id))
    )


@templates.post(
    "/preview",
    summary="Check a template and render it with a document",
    description=(
        "For the editors of rules, title patterns and template fields: whether a template is "
        "valid and which "
        "values it uses, and, with a document the caller may read, what it gives for it as "
        "the document is now (or which missing value stops it). Nothing is stored. A "
        "template the caller may not save is shown as such (`error`), not refused. What only "
        "the document's editors see, its resubmission (`resubmission`, `resubmission_note`, "
        "`trigger` of the date `resubmission`), is missing for a caller who only reads it; a "
        "template field never sees it."
    ),
    response_model=TemplatePreviewOut,
    responses=problem_responses(401, 404, 422),
    openapi_extra=READS,
)
async def preview_template(
    body: TemplatePreviewIn, user: CurrentUser, context: Context
) -> TemplatePreviewOut:
    preview = await context.services.rules.preview_template(
        user,
        body.template,
        document=None if body.document_id is None else DocumentId(body.document_id),
        document_type=(
            None if body.document_type_id is None else DocumentTypeId(body.document_type_id)
        ),
        webhook=body.purpose == "webhook",
        field=None if body.field_id is None else FieldId(body.field_id),
        template_field=body.purpose == "field",
        data_type=body.data_type,
        date=(
            None
            if body.date is None or body.purpose != "rule"
            else date_trigger_from_json(body.date.model_dump(mode="json"))
        ),
    )
    return TemplatePreviewOut(
        used=list(preview.used),
        rendered=preview.rendered,
        missing=preview.missing,
        error=preview.error,
        error_reason=(None if preview.error_reason is None else ReasonOut.of(preview.error_reason)),
        values=None if preview.values is None else dict(preview.values),
        read=None if preview.read is None else field_json(preview.read),
        unreadable=preview.unreadable,
        undated=preview.undated,
    )


@router.get(
    "/{id}/export",
    summary="Export a rule as a preset",
    description=EXPORT,
    response_model=PresetExportOut,
    responses=problem_responses(401, 403, 404, 422),
)
async def export_rule(id: UUID, user: CurrentUser, context: Context) -> PresetExportOut:
    return await export(context, user, PresetKind.RULE, id)
