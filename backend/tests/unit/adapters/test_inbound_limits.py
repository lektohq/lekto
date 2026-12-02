"""The limits of the inbound adapters are named (review 0.3.0, G-05,
`.knowledge/process/review-error-classes.md`): a bound of the REST API or the MCP server is the
core's constant where the core has one, else a constant of the adapter with a docstring. A number
written beside a constant drifted from it once and came back; a name is looked up, a number is
not."""

import ast
from pathlib import Path

INBOUND = Path(__file__).resolve().parents[3] / "src" / "lekto" / "adapters" / "inbound"
BOUNDS = frozenset(
    {"max_length", "min_length", "le", "ge", "lt", "gt", "multiple_of", "max_digits"}
)
PLAIN = frozenset({0, 1})
"""Numbers that say what they mean: not negative, at least one, a ratio up to one."""


def written_bounds(source: str) -> list[str]:
    """The bounds in `source` given as a number other than 0 and 1, as `line:name=number`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.keyword) or node.arg not in BOUNDS:
            continue
        value = node.value
        if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
            value = value.operand
        if (
            isinstance(value, ast.Constant)
            and isinstance(value.value, int | float)
            and not isinstance(value.value, bool)
            and value.value not in PLAIN
        ):
            found.append(f"{value.lineno}:{node.arg}={value.value}")
    return found


def test_every_bound_of_the_inbound_adapters_is_named() -> None:
    found = [
        f"{path.relative_to(INBOUND)}:{bound}"
        for path in sorted(INBOUND.rglob("*.py"))
        for bound in written_bounds(path.read_text(encoding="utf-8"))
    ]
    assert found == []


def test_a_number_as_a_bound_is_found_and_a_name_is_not() -> None:
    source = """
LIMIT = 200
a = Field(max_length=200)
b = Query(ge=0, le=1)
c = Field(min_length=1, max_length=LIMIT)
d = Query(ge=-5, lt=2.5)
"""
    assert written_bounds(source) == ["3:max_length=200", "6:ge=5", "6:lt=2.5"]
