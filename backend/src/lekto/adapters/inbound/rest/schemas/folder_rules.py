"""Folder rules: what an intake folder's files bring in."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.rest.schemas import groups
from lekto.adapters.inbound.schemas import ReasonOut, RequestBody
from lekto.core.domain.changes import UNSET
from lekto.core.domain.condition_tree import MAX_CONDITIONS, MAX_DEPTH
from lekto.core.domain.folder_intake import FileType, FolderOutcome
from lekto.core.domain.folder_rules import (
    FolderConditions,
    FolderField,
    FolderOperator,
    FolderRule,
    FolderRuleChanges,
    conditions_from_json,
    conditions_to_json,
)
from lekto.core.domain.ids import SpaceId, UserId
from lekto.core.domain.intake import Decider
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.rules import MAX_PRIORITY, MIN_PRIORITY
from lekto.core.domain.text_match import MAX_PATH_TEXT, MAX_STARS
from lekto.core.domain.validation import MAX_NAME
from lekto.core.services.folder_rules import DryRunFile

CONDITIONS_HELP = (
    "A tree as a document rule's: a group of `all` or `any`, `not` turns it around; its items "
    f"are conditions or groups again, nested at most {MAX_DEPTH} deep, at most {MAX_CONDITIONS} "
    "conditions. "
    "Fields: `subfolder` (the folder below the intake folder the file lies in; a file directly "
    "in it has none) and `filename` with `contains`, `is`, `starts_with`, `ends_with` "
    "(regardless of case) and `matches` (a pattern as in `.gitignore`: `*` within one level, "
    f"at most {MAX_STARS} in one, `**` any number of levels, `?` one character; `post/**` is "
    "`post` and all below it; one that runs out of time matches not); "
    "`file_type` with `is` (`pdf`, `image`, `mail`, by the file's content). Null: every file."
)


class FolderConditionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: FolderField
    op: FolderOperator
    value: str = Field(min_length=1, max_length=MAX_PATH_TEXT)


# The tree of conditions, the groups of every kind of rule with this kind's condition.
FolderAllGroup = groups.AllGroup[FolderConditionBody]
FolderAnyGroup = groups.AnyGroup[FolderConditionBody]
groups.resolve(FolderAllGroup, FolderAnyGroup, condition=FolderConditionBody)


type FolderGroup = FolderAllGroup | FolderAnyGroup


def _tree(group: FolderGroup) -> FolderConditions:
    data: JsonValue = group.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    tree = conditions_from_json(data)
    assert tree is not None
    return tree


def _group_out(conditions: FolderConditions | None) -> FolderGroup | None:
    data = conditions_to_json(conditions)
    if data is None:
        return None
    if "any" in data:
        return FolderAnyGroup.model_validate(data)
    return FolderAllGroup.model_validate(data)


class _Rule(RequestBody):
    priority: int | None = Field(
        default=None, ge=MIN_PRIORITY, le=MAX_PRIORITY, description="Higher first."
    )
    conditions: FolderAllGroup | FolderAnyGroup | None = Field(
        default=None, description=CONDITIONS_HELP
    )
    space_id: UUID | None = Field(
        default=None, description="A space the person files into; null: their personal one."
    )
    enabled: bool | None = None

    def changes(self, name: str | None, user_id: UUID | None = None) -> FolderRuleChanges:
        given = self.model_fields_set
        return FolderRuleChanges(
            name=UNSET if name is None else name,
            user_id=UNSET if user_id is None else UserId(user_id),
            priority=UNSET if self.priority is None else self.priority,
            conditions=(
                UNSET
                if "conditions" not in given
                else None
                if self.conditions is None
                else _tree(self.conditions)
            ),
            space_id=(
                (None if self.space_id is None else SpaceId(self.space_id))
                if "space_id" in given
                else UNSET
            ),
            enabled=UNSET if self.enabled is None else self.enabled,
        )


class FolderRuleCreate(_Rule):
    """A new rule of a folder; what is left out gets the default (priority 100, no conditions:
    every file, the person's personal space, active)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "folder_id": "01a1a7fc-702c-736e-a661-ff59645bdc60",
                    "name": "Letters of the household",
                    "conditions": {
                        "all": [{"field": "subfolder", "op": "matches", "value": "**/post"}]
                    },
                    "user_id": "01a1a7fc-7013-741e-ae72-58401e634e5d",
                }
            ]
        },
    )

    folder_id: UUID
    name: str = Field(min_length=1, max_length=MAX_NAME)
    user_id: UUID = Field(description="Whom it takes the file for.")


class FolderRulePatch(_Rule):
    """What changes; what is left out stays. `conditions` and `space_id` given as null clear it
    (no conditions: every file). Switching it on clears why it was paused."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"enabled": False}]})

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME)
    user_id: UUID | None = Field(default=None, description="Whom it takes the file for.")


class FolderRuleDryRun(FolderRuleCreate):
    """A rule as the editor holds it, saved or not; `rule_id`: the stored one it stands for."""

    rule_id: UUID | None = Field(
        default=None, description="The rule being edited: the dry run puts this one in its place."
    )


class DryRunFileOut(BaseModel):
    """A file read lately, and what would become of it with the rule."""

    id: UUID = Field(description="The record of the file.")
    path: str = Field(description="Relative to the folder.")
    subfolder: str
    filename: str
    file_type: FileType | None
    read_at: datetime
    outcome: FolderOutcome = Field(description="What became of it when it came.")
    matches: bool = Field(description="Whether the rule's conditions hold.")
    decider: Decider = Field(
        description=(
            "Who would decide it now: `rule` (this one), `other` (another rule before it: "
            "`rule`, `rule_id`), `fallback` (the folder takes everything), `nothing` (no rule, "
            "the folder takes nothing)."
        )
    )
    rule: str | None = Field(description="The name of the rule before it; null otherwise.")
    rule_id: UUID | None = Field(description="The rule before it; null otherwise.")
    waiting: bool = Field(
        description=(
            "No rule took it yet: the next run gives it to the rule or fallback that decides it "
            "now, as long as it lies in the folder."
        )
    )

    @classmethod
    def of(cls, item: DryRunFile) -> DryRunFileOut:
        record = item.record
        return cls(
            id=record.id,
            path=record.path,
            subfolder=record.subfolder,
            filename=record.filename,
            file_type=record.file_type,
            read_at=record.read_at,
            outcome=record.outcome,
            matches=item.matches,
            decider=item.decider,
            rule=item.rule,
            rule_id=item.rule_id,
            waiting=item.waiting,
        )


class FolderRuleOut(BaseModel):
    id: UUID
    folder_id: UUID
    name: str
    priority: int
    conditions: FolderAllGroup | FolderAnyGroup | None = Field(description=CONDITIONS_HELP)
    user_id: UUID
    space_id: UUID | None
    enabled: bool
    disabled_reason: ReasonOut | None = Field(description="Why Lekto paused it; null otherwise.")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, rule: FolderRule) -> FolderRuleOut:
        return cls(
            id=rule.id,
            folder_id=rule.folder_id,
            name=rule.name,
            priority=rule.priority,
            conditions=_group_out(rule.conditions),
            user_id=rule.user_id,
            space_id=rule.space_id,
            enabled=rule.enabled,
            disabled_reason=(
                None if rule.disabled_reason is None else ReasonOut.of(rule.disabled_reason)
            ),
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )
