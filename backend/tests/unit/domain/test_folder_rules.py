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
    first_match,
    path_patterns,
    paths_of,
    unfit,
)
from lekto.core.domain.ids import IntakeFolderId, SpaceId, new_id
from lekto.core.domain.reasons import ReasonCode, because
from tests.builders import HOUR, NOW, path_results, space, user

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
    return Group(mode="all", items=conditions)


def _with(facts: FolderFacts, *rules: FolderRule) -> FolderFacts:
    """`facts` with the results of the rules' patterns, as a run computes them beforehand."""
    return replace(facts, matches=path_results(path_patterns(rules), paths_of(facts)))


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
        (FolderField.FILENAME, FolderOperator.IS, "  ", "1 to 500"),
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
    with pytest.raises(ValidationError, match="no field"):
        conditions_from_json({"all": [{"field": "sender", "op": "is", "value": "x"}]})


def test_the_first_active_rule_that_matches_decides_by_priority_then_name() -> None:
    post = _when(FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post"))
    low = _rule("A alles", priority=10)
    high = _rule("Post", priority=50, conditions=post)
    same = _rule("B Post", priority=50, conditions=post)
    off = _rule("Aus", priority=90, enabled=False)
    assert first_match([low, same, high, off], _with(FILE, same, high)) is same
    archived = replace(FILE, subfolder="archiv")
    assert first_match([low, high], _with(archived, high)) is low
    assert first_match([off], FILE) is None


def test_a_rule_decides_for_its_person_and_space() -> None:
    rule = _rule(space_id=SpaceId(new_id()))
    decision = rule.decision()
    assert (decision.user_id, decision.space_id) == (rule.user_id, rule.space_id)
    assert (decision.rule, decision.rule_id) == ("Rechnungen", rule.id)


def test_switching_a_paused_rule_on_clears_its_reason() -> None:
    rule = _rule()
    rule.pause(because(ReasonCode.FOLDER_RULE_PERSON_GONE), now=NOW + HOUR)
    assert not rule.enabled
    rule.change(FolderRuleChanges(enabled=True), now=NOW + 2 * HOUR)
    assert (rule.enabled, rule.disabled_reason) == (True, None)


def test_an_unreadable_rule_takes_a_change_only_with_its_conditions() -> None:
    rule = _rule()
    rule.pause(because(ReasonCode.FOLDER_RULE_UNREADABLE, detail="x"), now=NOW)
    with pytest.raises(ValidationError, match="cannot be read"):
        rule.change(FolderRuleChanges(name="Neu"), now=NOW + HOUR)
    rule.change(FolderRuleChanges(conditions=None), now=NOW + HOUR)
    assert (rule.enabled, rule.disabled_reason) == (False, None)


def test_a_rule_cannot_take_a_file_without_its_person_or_space() -> None:
    person = user()
    rule = _rule(space_id=SpaceId(new_id()))
    assert unfit(rule, None, None) is ReasonCode.FOLDER_RULE_PERSON_GONE
    person.active = False
    assert unfit(rule, person, None) is ReasonCode.FOLDER_RULE_PERSON_GONE
    person.active = True
    assert unfit(rule, person, None) is ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE
    assert unfit(replace(rule, space_id=None), person, None) is None
    own, other = space(person), space(user())
    assert unfit(replace(rule, space_id=own.id), person, own) is None
    assert unfit(replace(rule, space_id=other.id), person, other) is (
        ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE
    )
