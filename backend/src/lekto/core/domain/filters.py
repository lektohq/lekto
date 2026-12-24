"""What a filter of documents takes beyond the values it names: the kinds a document may lack
(`Without`) and a tree of conditions (`FilterCondition`). The repository's `DocumentFilter` and
a lens's `LensFilter` both hold them.

The conditions are those of the rules (`rules.Condition`) on what no row of the filter has: a
field, a fact, the documents it refers to, the channel, the mail and the intake folder it came
with; no regular expression (`matches`), not the text. A filter also takes a lens: its documents
(`is`) or the others (`is_not`), the lens being one of the caller's own. A lens's conditions may
name lenses again, `MAX_LENS_DEPTH` deep; together at most `MAX_CONDITIONS` conditions, as a
rule.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from lekto.core.domain.condition_tree import Group, check_limits, condition_places
from lekto.core.domain.condition_tree import group_from_json as tree_from_json
from lekto.core.domain.condition_tree import group_to_json as tree_to_json
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition
from lekto.core.domain.ids import FieldId, LensId
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    at_place,
    require_known,
    require_object,
    require_uuid,
)
from lekto.core.domain.rules import (
    Condition,
    ConditionField,
    Operator,
    check_field_condition,
)
from lekto.core.domain.rules_json import condition_from_json as rule_condition_from_json
from lekto.core.domain.rules_json import condition_to_json as rule_condition_to_json


class Without(StrEnum):
    """A kind a filter also takes documents without (`DocumentFilter.without`)."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    TAGS = "tags"


class FilterField(StrEnum):
    """What a filter's condition looks at: a rule's condition field (`FILTER_FIELDS`) or a lens
    (`LensCondition`)."""

    RESUBMISSION = "resubmission"
    RETENTION = "retention"
    FIELD = "field"
    FACT = "fact"
    RELATION = "relation"
    CHANNEL = "channel"
    MAIL_MAILBOX = "mail_mailbox"
    MAIL_SENDER = "mail_sender"
    MAIL_RECIPIENT = "mail_recipient"
    MAIL_TO = "mail_to"
    MAIL_CC = "mail_cc"
    MAIL_SUBJECT = "mail_subject"
    MAIL_IMPORTANCE = "mail_importance"
    MAIL_KEYWORD = "mail_keyword"
    MAIL_FLAG = "mail_flag"
    FOLDER = "folder"
    FOLDER_SUBFOLDER = "folder_subfolder"
    FOLDER_FILENAME = "folder_filename"
    LENS = "lens"


class FilterOp(StrEnum):
    """The operators of a filter's conditions: a rule's, but `matches`; `is_not` of a lens."""

    IS = "is"
    IN = "in"
    CONTAINS = "contains"
    GT = "gt"
    LT = "lt"
    OVERLAPS = "overlaps"
    PRESENT = "present"
    MISSING = "missing"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    IS_NOT = "is_not"


LENS = FilterField.LENS.value
"""The field of a condition on a lens (`LensCondition`)."""
FILTER_FIELDS = frozenset(ConditionField(item.value) for item in FilterField if item.value != LENS)
"""The fields of a rule's condition a filter takes; the others are its rows, or the text."""
MAX_LENS_DEPTH = 3
"""Lenses within lenses at most: a filter names a lens, whose conditions name a lens, …"""

type LensOp = Literal["is", "is_not"]


@dataclass(frozen=True, kw_only=True)
class LensCondition:
    """The documents of the lens `lens_id` (`is`), or the others (`is_not`)."""

    lens_id: LensId
    inside: bool = True

    @property
    def op(self) -> LensOp:
        return "is" if self.inside else "is_not"


type FilterCondition = Condition | LensCondition


def check_condition(condition: FilterCondition) -> None:
    """ValidationError for a rule's condition a filter does not take (`FILTER_FIELDS`, no
    `matches`)."""
    if isinstance(condition, LensCondition):
        return
    if condition.field not in FILTER_FIELDS:
        raise ValidationError(f"a filter takes no condition on {condition.field}")
    if condition.op is Operator.MATCHES:
        raise ValidationError("a filter takes no pattern ('matches')")


def check_tree(group: Group[FilterCondition]) -> None:
    """The tree nested at most `MAX_DEPTH` deep with at most `MAX_CONDITIONS` conditions, each
    one a filter takes. ValidationError otherwise; the lenses it names count later
    (`count_conditions`)."""
    check_limits([group])
    for place, condition in condition_places(group):
        with at_place(place):
            check_condition(condition)


def lens_ids(group: Group[FilterCondition]) -> list[LensId]:
    """The lenses the tree names, once each, in order."""
    found = (item.lens_id for item in group.conditions() if isinstance(item, LensCondition))
    return list(dict.fromkeys(found))


def field_ids(group: Group[FilterCondition]) -> list[FieldId]:
    """The fields the tree's field conditions look at, once each, in order."""
    found = (
        item.field_id
        for item in group.conditions()
        if isinstance(item, Condition) and item.field_id is not None
    )
    return list(dict.fromkeys(found))


def check_fields(
    group: Group[FilterCondition], definitions: Mapping[FieldId, FieldDefinition]
) -> None:
    """The field conditions fit their field's type: its operators (`FIELD_TYPE_OPERATORS`) and
    values, an amount in a known currency. ValidationError otherwise, naming the place; a
    missing field is one too."""
    for place, condition in condition_places(group):
        if not isinstance(condition, Condition) or condition.field_id is None:
            continue
        with at_place(place):
            check_field_condition(condition, definitions)


# --- JSON -------------------------------------------------------------------------------------


def conditions_to_json(group: Group[FilterCondition]) -> JsonObject:
    return tree_to_json(group, condition_to_json)


def condition_to_json(condition: FilterCondition) -> JsonObject:
    if isinstance(condition, LensCondition):
        return {"field": LENS, "op": condition.op, "value": str(condition.lens_id)}
    return rule_condition_to_json(condition)


def conditions_from_json(data: JsonValue, where: str = "conditions") -> Group[FilterCondition]:
    """The tree of `data`, checked as `check_tree` checks it. ValidationError, naming the place,
    otherwise."""
    group = tree_from_json(data, condition_from_json, where)
    check_tree(group)
    return group


def condition_from_json(data: JsonValue, where: str = "condition") -> FilterCondition:
    object_ = require_object(data, where)
    if object_.get("field") != LENS:
        condition = rule_condition_from_json(data, where)
        with at_place(where):
            check_condition(condition)
        return condition
    require_known(object_, {"field", "op", "value"}, where)
    op = object_.get("op")
    if op not in ("is", "is_not"):
        raise ValidationError(f"{where}.op: a lens is 'is' or 'is_not', not {op!r}")
    lens = LensId(require_uuid(object_.get("value"), f"{where}.value"))
    return LensCondition(lens_id=lens, inside=op == "is")
