"""The path fields of a file, alike in folder rules and document rules: the same operators, the
same values, the same limits, and one priority.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from collections.abc import Callable

import pytest

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRule,
    FolderRuleChanges,
)
from lekto.core.domain.ids import IntakeFolderId, UserId, new_id
from lekto.core.domain.rules import (
    MAX_PRIORITY,
    Condition,
    ConditionField,
    ForceReview,
    Operator,
    RuleDefinition,
)
from lekto.core.domain.text_match import MAX_PATH_TEXT
from tests.builders import NOW

PATHS = {
    FolderField.SUBFOLDER: ConditionField.FOLDER_SUBFOLDER,
    FolderField.FILENAME: ConditionField.FOLDER_FILENAME,
}


def _takes(build: Callable[[], object]) -> bool:
    try:
        build()
    except ValidationError:
        return False
    return True


@pytest.mark.parametrize("field", list(PATHS))
@pytest.mark.parametrize("op", [op.value for op in Operator])
def test_both_kinds_of_rule_take_the_same_conditions_on_a_path(field: FolderField, op: str) -> None:
    value = None if op in ("present", "missing") else "post"
    document = _takes(lambda: Condition(field=PATHS[field], op=Operator(op), value=value))
    known = op in {item.value for item in FolderOperator}
    folder = known and _takes(lambda: FolderCondition(field, FolderOperator(op), value or "post"))
    assert folder == document


@pytest.mark.parametrize("field", list(PATHS))
@pytest.mark.parametrize("op", [op.value for op in FolderOperator])
@pytest.mark.parametrize(("length", "taken"), [(MAX_PATH_TEXT, True), (MAX_PATH_TEXT + 1, False)])
def test_both_kinds_of_rule_hold_a_path_text_to_one_limit(
    field: FolderField, op: str, length: int, taken: bool
) -> None:
    value = "x" * length
    assert _takes(lambda: FolderCondition(field, FolderOperator(op), value)) is taken
    assert _takes(lambda: Condition(field=PATHS[field], op=Operator(op), value=value)) is taken


@pytest.mark.parametrize("priority", [True, 1.5, -1, MAX_PRIORITY + 1])
def test_both_kinds_of_rule_refuse_the_same_priorities(priority: object) -> None:
    always = Condition(field=ConditionField.CHANNEL, op=Operator.IN, value=["web"])
    with pytest.raises(ValidationError, match="priority must be a whole number"):
        RuleDefinition(
            name="R",
            conditions=Group(mode="all", items=(always,)),
            actions=(ForceReview("x"),),
            priority=priority,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError, match="priority must be a whole number"):
        FolderRule.create(
            folder_id=IntakeFolderId(new_id()),
            user_id=UserId(new_id()),
            changes=FolderRuleChanges(name="R", priority=priority),  # type: ignore[arg-type]
            now=NOW,
        )
