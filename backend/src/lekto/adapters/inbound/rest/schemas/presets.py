"""Presets: what a preview and an import take and give, the catalog, an export."""

from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lekto.adapters.inbound.limits import listed
from lekto.adapters.inbound.rest.schemas.common import Secret
from lekto.adapters.inbound.schemas import ReasonOut, RequestBody, ResponseBody, maybe
from lekto.core.domain.preset_settings import Skipped
from lekto.core.domain.presets import (
    MAX_PRESET_BYTES,
    MAX_THINGS,
    PLACEHOLDERS,
    Need,
    Note,
    PresetKind,
)
from lekto.core.domain.validation import MAX_NAME, MAX_URL_LENGTH
from lekto.core.domain.webhooks import MAX_HEADER_NAME, MAX_HEADER_VALUE, MAX_HEADERS
from lekto.core.services.presets import (
    CatalogEntry,
    Decision,
    ImportAction,
    Imported,
    ImportResult,
    PlannedReference,
    PlannedThing,
    PresetPlan,
    PresetStatus,
    PresetTarget,
    Source,
)

MAX_PATHS = 100
"""Catalog files one preview or import reads at most."""


HeaderName = Annotated[str, Field(min_length=1, max_length=MAX_HEADER_NAME)]
HeaderValue = Annotated[str, Field(min_length=1, max_length=MAX_HEADER_VALUE)]


class PresetDecisionIn(BaseModel):
    """The target of a thing of the preset or of one it names, by kind and name."""

    model_config = ConfigDict(extra="forbid")

    kind: PresetKind
    name: str = Field(min_length=1, max_length=MAX_NAME)
    target: PresetTarget = Field(
        description="`existing`: the one here of the same name; `create`: a new one (never a "
        "placeholder); `map`: the one here of the same kind with `id`; `skip`: none, and what "
        "needs it is not taken."
    )
    id: UUID | None = Field(default=None, description="With `map`.")
    overwrite: bool = Field(
        default=False,
        description="With `existing`: the one here gets the preset's settings that differ (sets "
        "of names joined); without it, it stays as it is.",
    )
    settings: dict[str, Any] | None = Field(
        default=None,
        description="With `create` or an overwrite: the settings instead of the preset's, as a "
        "preset writes them (names, not ids).",
    )
    enabled: bool = Field(default=True, description="A rule: switched on, or saved off.")
    url: str | None = Field(
        default=None,
        max_length=MAX_URL_LENGTH,
        description="A webhook made of its template: its URL.",
    )
    headers: dict[HeaderName, HeaderValue] = Field(
        default_factory=dict,
        max_length=MAX_HEADERS,
        description="A webhook made of its template: the values of its headers, by name.",
    )

    def domain(self) -> Decision:
        return Decision(
            kind=self.kind,
            name=self.name,
            target=self.target,
            id=self.id,
            overwrite=self.overwrite,
            settings=self.settings,
            enabled=self.enabled,
            url=self.url,
            headers=dict(self.headers),
        )


class PresetIn(RequestBody):
    """A preset: pasted (`yaml`) or files of the catalog (`paths`); one of the two."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "yaml": "document_types:\n  - name: Invoice\n    icon: receipt\n",
                    "decisions": [{"kind": "document_type", "name": "Invoice", "target": "create"}],
                },
                {
                    "paths": ["rules/en/tax-notice.yaml"],
                    "decisions": [
                        {
                            "kind": "contact",
                            "name": "Tax office",
                            "target": "map",
                            "id": "01999d5e-3333-7c1e-b6a3-2f4d5e6f7a8b",
                        }
                    ],
                },
            ]
        }
    )

    yaml: str | None = Field(
        default=None,
        max_length=MAX_PRESET_BYTES,
        description=f"At most {MAX_PRESET_BYTES} bytes and {MAX_THINGS} things.",
    )
    paths: list[str] = Field(
        default_factory=list,
        max_length=MAX_PATHS,
        description="Paths of the catalog (`GET /presets`), read together.",
    )
    decisions: list[PresetDecisionIn] = Field(
        default_factory=list,
        max_length=2 * MAX_THINGS,
        description="Targets other than the preview's; the others as the preview has them.",
    )

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.yaml is None) == (not self.paths):
            raise ValueError("give yaml or paths, one of the two")
        return self

    def source(self) -> Source:
        return Source(yaml=self.yaml, paths=tuple(self.paths))

    def domain_decisions(self) -> list[Decision]:
        return [decision.domain() for decision in self.decisions]


class PresetNeedOut(ResponseBody):
    kind: PresetKind
    name: str

    @classmethod
    def of(cls, need: Need) -> PresetNeedOut:
        return cls(kind=need.kind, name=need.name)


class PresetSkippedOut(ResponseBody):
    """A setting not taken, and why."""

    setting: str
    reason: ReasonOut

    @classmethod
    def of(cls, skipped: Skipped) -> PresetSkippedOut:
        return cls(setting=skipped.setting, reason=ReasonOut.of(skipped.reason))


class PresetNoteOut(ResponseBody):
    """What a preset holds that is not taken (an unknown section, an entry without a name, a
    thing twice), and the catalog file it is in."""

    reason: ReasonOut
    file: str | None

    @classmethod
    def of(cls, note: Note) -> PresetNoteOut:
        return cls(reason=ReasonOut.of(note.reason), file=note.file)


class PresetThingOut(ResponseBody):
    """A thing of the preset as an import would take it."""

    kind: PresetKind
    name: str
    line: int = Field(description="Where it starts in its file (0: not in the preset).")
    file: str | None = Field(description="The catalog file it is in; null when pasted.")
    target: PresetTarget
    status: PresetStatus = Field(
        description="`new`: none here of its name; `same` or `different` from the one here."
    )
    existing_id: UUID | None = Field(description="The one here of its name.")
    differences: list[str] = Field(description="The settings that differ from the one here's.")
    settings: dict[str, Any] = Field(
        description="Its settings as taken, as an export writes them: for the editor."
    )
    here: dict[str, Any] | None = Field(
        description="The settings of the one here, as an export writes them, beside "
        "`settings`; null unless it is the target (`existing`) and the thing is taken."
    )
    skipped: list[PresetSkippedOut] = Field(description="Settings not taken, each with why.")
    needs: list[PresetNeedOut] = Field(description="What it names.")
    refused: ReasonOut | None = Field(
        description="Why it is not taken: unreadable, not allowed, not to be saved as it is "
        "(`preset_refused`), or it needs what is not assigned (`preset_unassigned`); null: it is."
    )
    overwrite: bool
    in_preset: bool = Field(description="In the preset, or made by a decision `create`.")

    @classmethod
    def of(cls, thing: PlannedThing) -> PresetThingOut:
        return cls(
            kind=thing.kind,
            name=thing.name,
            line=thing.line,
            file=thing.file,
            target=thing.target,
            status=thing.status,
            existing_id=thing.existing,
            differences=list(thing.differences),
            settings=thing.settings,
            here=thing.here,
            skipped=[PresetSkippedOut.of(item) for item in thing.skipped],
            needs=[PresetNeedOut.of(need) for need in thing.needs],
            refused=maybe(ReasonOut.of, thing.refused),
            overwrite=thing.overwrite,
            in_preset=thing.from_preset,
        )


class PresetReferenceOut(ResponseBody):
    """What things name that the preset does not hold."""

    kind: PresetKind
    name: str
    placeholder: bool = Field(
        description=f"One of {listed(PLACEHOLDERS)} (a folder is an intake folder): only ever "
        "assigned."
    )
    existing_id: UUID | None = Field(description="The one here of its name.")
    target: PresetTarget | None = Field(
        description="null: not assigned; what needs it is not taken."
    )
    id: UUID | None = Field(description="The one here it stands for.")

    @classmethod
    def of(cls, reference: PlannedReference) -> PresetReferenceOut:
        return cls(
            kind=reference.kind,
            name=reference.name,
            placeholder=reference.placeholder,
            existing_id=reference.existing,
            target=reference.target,
            id=reference.id,
        )


class PresetPreviewOut(ResponseBody):
    things: list[PresetThingOut]
    references: list[PresetReferenceOut]
    notes: list[PresetNoteOut]

    @classmethod
    def of(cls, plan: PresetPlan) -> PresetPreviewOut:
        return cls(
            things=[PresetThingOut.of(thing) for thing in plan.things],
            references=[PresetReferenceOut.of(reference) for reference in plan.references],
            notes=[PresetNoteOut.of(note) for note in plan.notes],
        )


class PresetImportedOut(ResponseBody):
    kind: PresetKind
    name: str
    id: UUID
    action: ImportAction = Field(
        description="What the import did with it: `created` it, `changed` the one here, or `kept` "
        "the one here of its name or took the one it was `mapped` to, both as they are."
    )

    @classmethod
    def of(cls, imported: Imported) -> PresetImportedOut:
        return cls(kind=imported.kind, name=imported.name, id=imported.id, action=imported.action)


class PresetWebhookSecretOut(ResponseBody):
    name: str
    secret: Secret = Field(description="Shown this once, as when a webhook is created.")


class PresetImportOut(ResponseBody):
    things: list[PresetImportedOut]
    refused: list[PresetThingOut] = Field(description="The things not taken, each with why.")
    secrets: list[PresetWebhookSecretOut] = Field(description="Of each signed webhook it made.")

    @classmethod
    def of(cls, result: ImportResult) -> PresetImportOut:
        return cls(
            things=[PresetImportedOut.of(item) for item in result.things],
            refused=[PresetThingOut.of(thing) for thing in result.refused],
            secrets=[
                PresetWebhookSecretOut(name=name, secret=secret)
                for name, secret in result.secrets.items()
            ],
        )


class PresetCatalogEntryOut(ResponseBody):
    """A preset of `lektohq/lekto-presets`."""

    path: str = Field(examples=["document-types/de/rechnung.yaml"])
    language: str | None = Field(description="From the path: `de`, `en`.")
    kind: PresetKind
    name: str
    description: str | None = Field(description="The `description` of the thing it is about.")
    things: list[PresetNeedOut] = Field(description="What it holds, the thing it is about first.")
    placeholders: list[PresetNeedOut] = Field(description="What an import assigns.")
    exists: bool = Field(description="Whether a thing of its kind and name is here.")

    @classmethod
    def of(cls, entry: CatalogEntry) -> PresetCatalogEntryOut:
        return cls(
            path=entry.path,
            language=entry.language,
            kind=entry.kind,
            name=entry.name,
            description=entry.description,
            things=[PresetNeedOut.of(need) for need in entry.things],
            placeholders=[PresetNeedOut.of(need) for need in entry.placeholders],
            exists=entry.exists,
        )


class PresetExportOut(ResponseBody):
    yaml: str = Field(description="The preset: never an id, a URL or a secret.")
