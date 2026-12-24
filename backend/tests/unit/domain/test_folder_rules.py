"""Folder rules: their conditions on a file, their order, and when they cannot take a file."""

from dataclasses import replace

import pytest

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_intake import FileType, FolderFacts
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRule,
    FolderRuleChanges,
    conditions_from_json,
    conditions_to_json,
    path_patterns,
)
from lekto.core.domain.ids import IntakeFolderId, new_id
from lekto.core.domain.intake import first_match
from lekto.core.domain.text_match import MAX_PATH_TEXT
from tests.builders import NOW, path_results, user
from tests.conditions import all_

FOLDER = IntakeFolderId(new_id())
FILE = FolderFacts(
    subfolder="kunden/meier/post", filename="Rechnung_12.pdf", file_type=FileType.PDF
)


def _rule(name: str = "Rechnungen", **parts: object) -> FolderRule:
    return FolderRule.create(
        folder_id=FOLDER,
        user_id=user().id,
        changes=FolderRuleChanges(name=name, **parts),  # type: ignore[arg-type]
        now=NOW,
    )


def _when(*conditions: FolderCondition) -> Group[FolderCondition]:
    return all_(*conditions)


def _with(facts: FolderFacts, *rules: FolderRule) -> FolderFacts:
    """`facts` with the results of the rules' patterns, as a run computes them beforehand."""
    return replace(facts, matches=path_results(path_patterns(rules), facts.paths))


@pytest.mark.parametrize(
    ("field", "op", "value", "holds"),
    [
        (FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post", True),
        (FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/archiv", False),
        (FolderField.SUBFOLDER, FolderOperator.STARTS_WITH, "Kunden/", True),
        (FolderField.FILENAME, FolderOperator.CONTAINS, "rechnung", True),
        (FolderField.FILENAME, FolderOperator.MATCHES, "rechnung_*.pdf", True),
        (FolderField.FILENAME, FolderOperator.IS, "rechnung_12.PDF", True),
        (FolderField.FILE_TYPE, FolderOperator.IS, "pdf", True),
        (FolderField.FILE_TYPE, FolderOperator.IS, "image", False),
    ],
)
def test_a_condition_looks_at_the_file(
    field: FolderField, op: FolderOperator, value: str, holds: bool
) -> None:
    condition = FolderCondition(field, op, value)
    assert condition.holds(_with(FILE, _rule(conditions=_when(condition)))) is holds


def test_a_pattern_holds_as_computed_beforehand() -> None:
    """A run computes a pattern's result through the pattern matcher, with its time limit; one
    out of time is missing and does not match."""
    condition = FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post")
    rule = _rule(conditions=_when(condition))
    assert path_patterns([rule, _rule("Alles")]) == {("subfolder", "**/post")}
    assert not condition.holds(FILE)
    assert condition.holds(replace(FILE, matches={("subfolder", "**/post"): True}))
    assert not condition.holds(replace(FILE, matches={("subfolder", "**/post"): False}))


def test_a_file_directly_in_the_folder_has_no_subfolder_to_compare() -> None:
    top = replace(FILE, subfolder="")
    for op in FolderOperator:
        value = "**" if op is FolderOperator.MATCHES else "post"
        condition = FolderCondition(FolderField.SUBFOLDER, op, value)
        assert not condition.holds(_with(top, _rule(conditions=_when(condition))))


@pytest.mark.parametrize(
    ("field", "op", "value", "message"),
    [
        (FolderField.FILE_TYPE, FolderOperator.CONTAINS, "pdf", "does not apply"),
        (FolderField.FILE_TYPE, FolderOperator.IS, "word", "pdf, image or mail"),
        (FolderField.FILENAME, FolderOperator.IS, "  ", f"1 to {MAX_PATH_TEXT}"),
        (FolderField.SUBFOLDER, FolderOperator.MATCHES, "../post", "no . or .."),
    ],
)
def test_a_condition_checks_its_value(
    field: FolderField, op: FolderOperator, value: str, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        FolderCondition(field, op, value)


def test_conditions_round_trip_as_json() -> None:
    tree = _when(
        FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post"),
        FolderCondition(FolderField.FILE_TYPE, FolderOperator.IS, "pdf"),
    )
    assert conditions_from_json(conditions_to_json(tree)) == tree


def test_the_first_rule_that_matches_decides_on_the_results_of_the_patterns() -> None:
    post = _when(FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post"))
    low = _rule("A alles", priority=10)
    high = _rule("Post", priority=50, conditions=post)
    assert first_match([low, high], _with(FILE, high), FolderRule.matches) is high
    archived = replace(FILE, subfolder="archiv")
    assert first_match([low, high], _with(archived, high), FolderRule.matches) is low
