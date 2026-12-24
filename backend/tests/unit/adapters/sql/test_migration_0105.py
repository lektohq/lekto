"""The downgrade of revision 0105 takes the new conditions out of a lens: it finds more, never
less (that the revision does so with the stored lenses: `tests/sql_suite.py`)."""

from lekto.adapters.outbound.sql.migrations.versions.v0105_resubmission_retention import (
    _without_new_conditions,
)

TAGS = {"field": "tags", "op": "is", "value": ["invoice"]}
NEW = {"field": "resubmission", "op": "present"}


def test_a_negated_group_with_a_new_condition_goes_whole() -> None:
    """Without the condition it would find the opposite: not (new and tags) is not tags."""
    tree = {"all": [{"all": [NEW, TAGS], "not": True}]}
    assert _without_new_conditions(tree) is None


def test_a_negated_group_without_one_stays_negated() -> None:
    tree = {"all": [{"all": [TAGS], "not": True}, NEW]}
    assert _without_new_conditions(tree) == {"all": [{"all": [TAGS], "not": True}]}


def test_a_group_inside_a_negated_group_takes_it_whole_too() -> None:
    tree = {"all": [{"all": [{"any": [TAGS, NEW]}], "not": True}, TAGS]}
    assert _without_new_conditions(tree) == {"all": [TAGS]}


def test_an_any_group_with_a_new_condition_goes_whole() -> None:
    """Dropping one alternative would narrow it."""
    tree = {"all": [{"any": [TAGS, NEW]}, TAGS]}
    assert _without_new_conditions(tree) == {"all": [TAGS]}


def test_an_any_group_with_a_group_that_goes_goes_whole() -> None:
    tree = {"all": [{"any": [TAGS, {"all": [NEW]}]}, TAGS]}
    assert _without_new_conditions(tree) == {"all": [TAGS]}


def test_an_all_group_loses_only_the_new_condition() -> None:
    assert _without_new_conditions({"all": [NEW, TAGS]}) == {"all": [TAGS]}
    assert _without_new_conditions({"all": [NEW]}) is None


def test_a_group_without_a_new_condition_stays_as_it_is() -> None:
    tree = {"all": [{"any": [TAGS, {"all": [TAGS]}]}, TAGS]}
    assert _without_new_conditions(tree) == tree
