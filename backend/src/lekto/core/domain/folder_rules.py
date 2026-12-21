"""Folder rules: what an intake folder's files bring in (`.knowledge/plans/intake-folder.md`).

A folder rule belongs to one folder. Its conditions look at the file (the subfolder it lies in,
its name, its kind), in the tree every rule has (`condition_tree`); none means every file. The
subfolder and the name compare as texts, or `matches` a pattern (`text_match`), whose result
comes with the facts (`path_patterns`). Of a folder's active rules the first that matches
decides (`intake.first_match`); a file no rule takes goes by the folder's fallback. A rule
takes the file for one person, into a space they edit (else their personal one). A rule whose
person or space is deleted (or the person deactivated) is paused with that reason at once
(`services.rules.references`); one out of reach otherwise when a file would need it.

A stored rule is read as a valid one; one that cannot be read any more comes paused with the
reason `FOLDER_RULE_UNREADABLE` and without its conditions, as a mail rule: what both share
stands once in `intake.IntakeRule`, with one reader of their conditions in JSON
(`intake.condition_from_json`).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from lekto.core.domain import intake
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_intake import FileType, FolderDecision, FolderFacts
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, UserId, new_id
from lekto.core.domain.intake import rule_order as rule_order
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.spaces import Space
from lekto.core.domain.text_match import PATH_OPERATORS, check_pattern, text_holds
from lekto.core.domain.users import User

MAX_TEXT = 500
"""The longest text a condition on a subfolder or a file name compares."""


class FolderField(StrEnum):
    SUBFOLDER = "subfolder"  # the folder below the intake folder the file lies in
    FILENAME = "filename"
    FILE_TYPE = "file_type"  # pdf, image or mail (`folder_intake.FileType`)


class FolderOperator(StrEnum):
    CONTAINS = "contains"
    IS = "is"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    MATCHES = "matches"


OPERATORS: dict[FolderField, frozenset[FolderOperator]] = {
    FolderField.SUBFOLDER: frozenset(FolderOperator(op) for op in PATH_OPERATORS),
    FolderField.FILENAME: frozenset(FolderOperator(op) for op in PATH_OPERATORS),
    FolderField.FILE_TYPE: frozenset({FolderOperator.IS}),
}


@dataclass(frozen=True)
class FolderCondition:
    field: FolderField
    op: FolderOperator
    value: str

    def __post_init__(self) -> None:
        if self.op not in OPERATORS[self.field]:
            raise ValidationError(f"operator '{self.op}' does not apply to {self.field}")
        value = self.value.strip()
        if self.field is FolderField.FILE_TYPE:
            if value not in {item.value for item in FileType}:
                raise ValidationError("file_type: pdf, image or mail")
        elif not value or len(value) > MAX_TEXT:
            raise ValidationError(f"{self.field}: a value of 1 to {MAX_TEXT} characters")
        elif self.op is FolderOperator.MATCHES:
            check_pattern(value, label=self.field.value)
        object.__setattr__(self, "value", value)

    def holds(self, facts: FolderFacts) -> bool:
        match self.field:
            case FolderField.FILE_TYPE:
                return facts.file_type is not None and facts.file_type.value == self.value
            case FolderField.SUBFOLDER:
                text = facts.subfolder
            case FolderField.FILENAME:
                text = facts.filename
        if not text:
            return False  # directly in the folder: no subfolder to compare
        if self.op is FolderOperator.MATCHES:
            return facts.matches.get((self.field.value, self.value), False)
        return text_holds(self.op.value, text, self.value)


type FolderConditions = Group[FolderCondition]


condition_to_json = intake.condition_to_json
conditions_to_json = intake.conditions_to_json


def condition_from_json(data: JsonValue, where: str = "condition") -> FolderCondition:
    return intake.condition_from_json(
        data,
        where,
        fields=FolderField,
        operators=FolderOperator,
        build=lambda field, op, value: FolderCondition(field, op, value or ""),
    )


def conditions_from_json(data: JsonValue) -> FolderConditions | None:
    return intake.conditions_from_json(data, condition_from_json)


@dataclass(frozen=True, kw_only=True)
class FolderRuleChanges(intake.IntakeRuleChanges[FolderCondition, UserId]):
    """A change of a folder rule; parts left UNSET stay as they are."""


@dataclass(kw_only=True)
class FolderRule(intake.IntakeRule[FolderCondition, FolderFacts, UserId]):
    UNREADABLE = ReasonCode.FOLDER_RULE_UNREADABLE
    PERSON_GONE = ReasonCode.FOLDER_RULE_PERSON_GONE
    SPACE_UNREACHABLE = ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE

    id: FolderRuleId
    folder_id: IntakeFolderId

    @classmethod
    def create(
        cls,
        *,
        folder_id: IntakeFolderId,
        user_id: UserId,
        changes: FolderRuleChanges,
        now: datetime,
    ) -> FolderRule:
        return cls._create(
            changes, now=now, id=FolderRuleId(new_id()), folder_id=folder_id, user_id=user_id
        )

    def decision(self) -> FolderDecision:
        return FolderDecision(
            user_id=self.user_id, space_id=self.space_id, rule=self.name, rule_id=self.id
        )


def first_match(rules: list[FolderRule], facts: FolderFacts) -> FolderRule | None:
    """The first active rule that matches, in `rule_order`; `facts` with the results of their
    patterns (`path_patterns`)."""
    return intake.first_match(rules, lambda rule: rule.matches(facts))


def path_patterns(rules: Iterable[FolderRule]) -> set[tuple[str, str]]:
    """The patterns of the rules' conditions (`FolderFacts.matches`): field and pattern."""
    return {
        (condition.field.value, condition.value)
        for rule in rules
        if rule.conditions is not None
        for condition in rule.conditions.conditions()
        if condition.op is FolderOperator.MATCHES
    }


def paths_of(facts: FolderFacts) -> dict[str, str]:
    """What a pattern runs against in a file, by field."""
    return {
        FolderField.SUBFOLDER.value: facts.subfolder,
        FolderField.FILENAME.value: facts.filename,
    }


def unfit(rule: FolderRule, person: User | None, space: Space | None) -> ReasonCode | None:
    """Why the rule cannot take a file: the person it takes files for is gone or inactive, its
    space is gone or not one the person files into; None if it can. Saving a rule refuses it,
    reading pauses it: one check for both."""
    return rule.unfit_for(person, space)
