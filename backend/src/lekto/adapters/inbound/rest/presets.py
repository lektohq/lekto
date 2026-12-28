"""`/presets`: setup shared as YAML; the catalog of `lektohq/lekto-presets`, a preview and an
import. The export of each thing stands at the thing (`…/{id}/export`)."""

from uuid import UUID

from fastapi import APIRouter

from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.rest.auth import ANY, PROTECTED, READS, CurrentUser, right
from lekto.adapters.inbound.rest.context import Context
from lekto.adapters.inbound.rest.problems import problem_responses
from lekto.adapters.inbound.rest.schemas.presets import (
    PresetCatalogEntryOut,
    PresetExportOut,
    PresetImportOut,
    PresetIn,
    PresetPreviewOut,
)
from lekto.core.domain.presets import (
    MAX_PRESET_BYTES,
    MAX_THINGS,
    PLACEHOLDERS,
    PresetKind,
    Section,
)
from lekto.core.services.presets import CATALOG_FOR

router = APIRouter(prefix="/presets", tags=["presets"], dependencies=PROTECTED)

RIGHTS = (
    "Rights as for making each thing by hand: master data admins and whose role lets them create "
    "or maintain the kind, global rules admins, a space rule the space's editors, lenses and "
    "webhooks their owner; an API token needs the right to write each kind it makes or changes. "
    "What the caller may not make is refused with why, not the whole preset."
)
FORMAT = (
    f"A preset holds the sections {listed(Section)}, each a list of things with the keys of "
    "this API and names instead of ids. "
    f"What stands by name as a placeholder ({listed(PLACEHOLDERS)}; a folder is an intake "
    "folder) is assigned to one here, never created; a field a template writes (`field.<key>`) "
    "is named too. Every thing may carry a `description`; of tags, rules, lenses and webhooks, "
    "which keep none, the catalog shows it and an import leaves it. An unknown section or setting "
    "and a value that does not fit are left out with why (`preset_*` codes), the rest is read. "
    f"At most {MAX_PRESET_BYTES} bytes and {MAX_THINGS} things (422)."
)


@router.get(
    "",
    summary="The catalog",
    description=(
        "The presets of the public repository `lektohq/lekto-presets`, read from GitHub (the "
        f"archive of `main`, held for {int(CATALOG_FOR.total_seconds() // 60)} minutes). "
        "503 while `LEKTO_PRESETS_ENABLED` is off (`preset_source_off`) or GitHub cannot be "
        "reached (`preset_source_unreachable`). A file that cannot be read is left out."
    ),
    response_model=list[PresetCatalogEntryOut],
    responses=problem_responses(401, 503),
    openapi_extra=right(ANY),
)
async def catalog(user: CurrentUser, context: Context) -> list[PresetCatalogEntryOut]:
    return [
        PresetCatalogEntryOut.of(entry) for entry in await context.services.presets.catalog(user)
    ]


@router.post(
    "/preview",
    summary="Preview an import",
    description=(
        "What importing the preset with `decisions` would do, tried out and undone: each thing "
        "with its target (by default the one here of the same name, else a new one), how it "
        "compares with the one here (`same`, `different` and the settings that differ), the "
        "settings not taken and why it is not taken (`refused`); what the things name that the "
        "preset does not hold (`references`, assigned to the one here of the same name by "
        f"default). {FORMAT} {RIGHTS}"
    ),
    response_model=PresetPreviewOut,
    responses=problem_responses(401, 422, 503),
    openapi_extra={**right(ANY), **READS},
)
async def preview(body: PresetIn, user: CurrentUser, context: Context) -> PresetPreviewOut:
    plan = await context.services.presets.preview(user, body.source(), body.domain_decisions())
    return PresetPreviewOut.of(plan)


@router.post(
    "/import",
    summary="Import a preset",
    description=(
        "Carries out the preview with the same `decisions` in one transaction: the things "
        "refused are left out, the others made or, asked to, overwritten as by "
        "hand (an overwritten period counts the dates anew). Nothing is overwritten without "
        "`overwrite`. Rules come switched on unless `enabled` is false. A webhook is made of "
        "its template with the `url` and header values given; its secret is in the answer, "
        f"this once. {RIGHTS}"
    ),
    response_model=PresetImportOut,
    responses=problem_responses(401, 403, 404, 409, 422, 503),
    openapi_extra=right(ANY),
)
async def import_preset(body: PresetIn, user: CurrentUser, context: Context) -> PresetImportOut:
    result = await context.services.presets.import_(user, body.source(), body.domain_decisions())
    return PresetImportOut.of(result)


EXPORT = (
    "The thing as a preset in YAML, with what it names that a preset holds (a type's groups, "
    "a rule's tags, fields and webhook templates, a lens's lenses); placeholders "
    f"({listed(PLACEHOLDERS)}; a folder is an intake folder) by name. Never an id, a URL or a "
    "secret. Who may change the thing exports it."
)


async def export(
    context: Context, user: CurrentUser, kind: PresetKind, id: UUID, *, fields: bool = True
) -> PresetExportOut:
    """The export of a thing, for the routes of its kind."""
    return PresetExportOut(
        yaml=await context.services.presets.export(user, kind, id, fields=fields)
    )
