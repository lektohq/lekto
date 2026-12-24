"""The limits of the inbound adapters are named
(`.knowledge/process/review-error-classes.md`): a bound of the REST API or the MCP server is the
core's constant where the core has one, else a constant of the adapter with a docstring.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import ast
import operator
from collections.abc import Callable, Iterator
from pathlib import Path

import lekto.adapters.inbound
from tests.source_files import python_files

INBOUND = Path(lekto.adapters.inbound.__file__).parent
INBOUND_FILES = 50
"""Fewer Python files than this under `INBOUND`, and the guard reads the wrong folder."""
BOUNDS = frozenset(
    {"max_length", "min_length", "le", "ge", "lt", "gt", "multiple_of", "max_digits"}
)
"""Arguments that bound a value by name (pydantic, FastAPI, annotated-types' `Interval`)."""
LIMITS = frozenset({"limits"})
"""Arguments and constants whose dict maps each of some things to its bound
(`read_uploads(limits=…)`, `UploadFields.LIMITS`)."""
POSITIONAL = frozenset({"MaxLen", "MinLen", "Len", "Gt", "Ge", "Lt", "Le", "MultipleOf"})
"""The bounds of annotated-types that take their numbers by position (`MaxLen(64)`)."""
PLAIN = frozenset({0, 1})
"""Numbers that say what they mean: not negative, at least one, a ratio up to one."""
_ARITHMETIC: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Pow: operator.pow,
}


def written_bounds(source: str) -> list[str]:
    """The bounds in `source` given as a number other than 0 and 1, as `line:name=number`: as an
    argument by name (also in `**{…}`), as a value of a `limits` dict (an argument or a
    constant), by position to a bound of annotated-types."""
    found = []
    for node in ast.walk(ast.parse(source)):
        for name, value in _bounds(node):
            number = _number(value)
            if number is not None and number not in PLAIN:
                found.append((value.lineno, value.col_offset, f"{value.lineno}:{name}={number}"))
    return [bound for *_, bound in sorted(found)]


def _bounds(node: ast.AST) -> Iterator[tuple[str, ast.expr]]:
    """The bounds `node` gives, each with a name for it."""
    if isinstance(node, ast.keyword):
        yield from _argument(node.arg, node.value)
    elif isinstance(node, ast.Call) and _name(node.func) in POSITIONAL:
        yield from ((_name(node.func), argument) for argument in node.args)
    elif isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if _name(target).lower() in LIMITS:
                yield from _argument(_name(target).lower(), node.value)


def _argument(name: str | None, value: ast.expr) -> Iterator[tuple[str, ast.expr]]:
    """The bounds an argument `name=value` gives: itself, each value of a `limits` dict, each
    argument of a `**{…}`."""
    if name in BOUNDS:
        yield name, value
    elif name in LIMITS and isinstance(value, ast.Dict):
        for key, item in zip(value.keys, value.values, strict=True):
            if key is not None:
                yield f"{name}[{ast.unparse(key)}]", item
    elif name is None and isinstance(value, ast.Dict):
        for key, item in zip(value.keys, value.values, strict=True):
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                yield from _argument(key.value, item)


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _number(value: ast.expr) -> float | None:
    """`value` if it is a number written out, with its sign, also worked out of numbers alone
    (`-1`, `64 * 1024`); None where a name stands in it."""
    if isinstance(value, ast.Constant):
        number = value.value
        return number if isinstance(number, int | float) and not isinstance(number, bool) else None
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub | ast.UAdd):
        operand = _number(value.operand)
        if operand is None:
            return None
        return -operand if isinstance(value.op, ast.USub) else operand
    if isinstance(value, ast.BinOp) and type(value.op) in _ARITHMETIC:
        left, right = _number(value.left), _number(value.right)
        if left is None or right is None:
            return None
        return _ARITHMETIC[type(value.op)](left, right)
    return None


def test_every_bound_of_the_inbound_adapters_is_named() -> None:
    found = [
        f"{path.relative_to(INBOUND)}:{bound}"
        for path in python_files(INBOUND, at_least=INBOUND_FILES)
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
e = Query(ge=-1, le=-LIMIT)
f = Field(**{"max_length": 64, "title": "Name", "min_length": LIMIT})
g = read_uploads(request, limits={"parts": LIMIT, "target": 100, **OTHER})
h = Middleware(limits={("POST", PATH): 4 * 1024})
i = Annotated[str, MaxLen(64), MinLen(1), annotated_types.Gt(LIMIT), Len(1, 8)]
j = Annotated[int, Interval(gt=-1, le=10), MultipleOf(5)]
LIMITS: ClassVar[Mapping[str, int]] = {"metadata": 50}
limits = {"metadata": LIMIT}
k = fetch(timeout=30, limit=10)
"""
    assert written_bounds(source) == [
        "3:max_length=200",
        "6:ge=-5",
        "6:lt=2.5",
        "7:ge=-1",
        "8:max_length=64",
        "9:limits['target']=100",
        "10:limits[('POST', PATH)]=4096",
        "11:MaxLen=64",
        "11:Len=8",
        "12:gt=-1",
        "12:le=10",
        "12:MultipleOf=5",
        "13:limits['metadata']=50",
    ]
