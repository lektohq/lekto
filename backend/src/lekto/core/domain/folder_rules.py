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
reason `FOLDER_RULE_UNREADABLE` and without its conditions, as a mail rule
(`mail_rules`).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from lekto.core.domain import intake
from lekto.core.domain.changes import UNSET, Unset, apply_changes
from lekto.core.domain.condition_tree import Group, check_limits, group_from_json, group_to_json
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_intake import FileType, FolderDecision, FolderFacts
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, SpaceId, UserId, new_id
from lekto.core.domain.intake import rule_order as rule_order
from lekto.core.domain.json_value import JsonObject, JsonValue, require_object
from lekto.core.domain.permissions import can_file_into
from lekto.core.domain.reasons import Reason, ReasonCode
from lekto.core.domain.rules import DEFAULT_PRIORITY, check_priority
from lekto.core.domain.spaces import Space
from lekto.core.domain.text_match import PATH_OPERATORS, check_pattern, text_holds
from lekto.core.domain.users import User
from lekto.core.domain.validation import require_name, require_utc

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


def condition_to_json(condition: FolderCondition) -> JsonObject:
    return {"field": condition.field.value, "op": condition.op.value, "value": condition.value}


def condition_from_json(data: JsonValue, where: str = "condition") -> FolderCondition:
    object_ = require_object(data, where)
    unknown = sorted(set(object_) - {"field", "op", "value"})
    if unknown:
        raise ValidationError(f"{where}: unknown key '{unknown[0]}'")
    field, op, value = (object_.get(key) for key in ("field", "op", "value"))
    if field not in set(FolderField):
        raise ValidationError(f"{where}.field: no field '{field}'")
    if op not in set(FolderOperator):
        raise ValidationError(f"{where}.op: no operator '{op}'")
    if not isinstance(value, str):
        raise ValidationError(f"{where}.value: expected a text")
    try:
        return FolderCondition(FolderField(str(field)), FolderOperator(str(op)), value)
    except ValidationError as error:
        raise ValidationError(f"{where}: {error}") from None


def conditions_to_json(conditions: FolderConditions | None) -> JsonObject | None:
    """The tree in the JSON form of every rule's; None: every file."""
    return None if conditions is None else group_to_json(conditions, condition_to_json)


def conditions_from_json(data: JsonValue) -> FolderConditions | None:
    return None if data is None else group_from_json(data, condition_from_json)


@dataclass(frozen=True, kw_only=True)
class FolderRuleChanges:
    """A change of a folder rule; parts left UNSET stay as they are."""

    name: str | Unset = UNSET
    priority: int | Unset = UNSET
    conditions: FolderConditions | Unset | None = UNSET
    user_id: UserId | Unset = UNSET
    space_id: SpaceId | Unset | None = UNSET
    enabled: bool | Unset = UNSET


@dataclass(kw_only=True)
class FolderRule:
    id: FolderRuleId
    folder_id: IntakeFolderId
    name: str
    priority: int
    conditions: FolderConditions | None  # none: every file
    user_id: UserId  # whom it takes the file for
    space_id: SpaceId | None  # where to; none: the person's personal space
    enabled: bool
    disabled_reason: Reason | None
    created_at: datetime
    updated_at: datetime
    version: int = 0

    @classmethod
    def create(
        cls,
        *,
        folder_id: IntakeFolderId,
        user_id: UserId,
        changes: FolderRuleChanges,
        now: datetime,
    ) -> FolderRule:
        require_utc(now, "now")
        rule = cls(
            id=FolderRuleId(new_id()),
            folder_id=folder_id,
            name="",
            priority=DEFAULT_PRIORITY,
            conditions=None,
            user_id=user_id,
            space_id=None,
            enabled=True,
            disabled_reason=None,
            created_at=now,
            updated_at=now,
        )
        rule.change(changes, now=now)
        return rule

    @property
    def unreadable(self) -> bool:
        """Read without its conditions (`FOLDER_RULE_UNREADABLE`)."""
        reason = self.disabled_reason
        return reason is not None and reason.code is ReasonCode.FOLDER_RULE_UNREADABLE

    def change(self, changes: FolderRuleChanges, *, now: datetime) -> None:
        """Apply `changes`; ValidationError if the result is not a valid rule (nothing changes
        then). Switching it on clears the reason it was paused for. A rule read without its
        conditions takes a change only with them anew; that ends the pause, and the rule stays
        off until switched on."""
        require_utc(now, "now")
        unreadable = self.unreadable
        if unreadable and changes.conditions is UNSET:
            raise ValidationError(
                "the stored rule cannot be read; save it anew with its conditions"
            )
        apply_changes(self, changes, self._check)
        if self.enabled or unreadable:
            self.disabled_reason = None
        self.updated_at = now

    def pause(self, reason: Reason, *, now: datetime) -> None:
        """Switched off by Lekto, with the reason."""
        self.enabled = False
        self.disabled_reason = reason
        self.updated_at = now

    def matches(self, facts: FolderFacts) -> bool:
        if self.conditions is None:
            return True
        return self.conditions.holds(lambda condition: condition.holds(facts))

    def decision(self) -> FolderDecision:
        return FolderDecision(
            user_id=self.user_id, space_id=self.space_id, rule=self.name, rule_id=self.id
        )

    def _check(self) -> None:
        self.name = require_name(self.name, "rule name")
        check_priority(self.priority)
        if self.conditions is not None:
            check_limits([self.conditions])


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
    if person is None or not person.active:
        return ReasonCode.FOLDER_RULE_PERSON_GONE
    if rule.space_id is not None and (space is None or not can_file_into(person, space)):
        return ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE
    return None
