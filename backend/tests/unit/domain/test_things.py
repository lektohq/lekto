"""The nouns a reason names are the ones `Thing` lists (`x-things` for the clients).

A client words a reason's `thing` in its language from that list. The code is read for the
nouns: what a `NotFoundError` is of, what a repository keeps, what a name is the name of, and
the families that come from other enumerations.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`.
"""

import ast
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import lekto
from lekto.core.domain.mail import MailAction
from lekto.core.domain.master_data import TagScope
from lekto.core.domain.reasons import PARAMETERS, ReasonCode, Thing, because
from lekto.core.services.documents import DocumentFile
from tests.source_files import python_files

SOURCES = Path(lekto.__file__).parent
THINGS = {thing.value for thing in Thing}
# Functions whose text argument says what a name is the name of (`NAME_EMPTY`, `NAME_TOO_LONG`).
NAMING = {"require_name"}
# Not a noun: the program a process could not start.
NO_NOUN_FILES = {"adapters/outbound/system/process.py"}


def _text(node: ast.expr) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _name_of(call: ast.Call) -> str:
    return getattr(call.func, "id", getattr(call.func, "attr", ""))


def _thing_parameters() -> dict[str, set[str]]:
    """The parameters of the kind `thing`, by the name of the reason's code."""
    return {
        code.name: {name for name, kind in kinds.items() if kind == "thing"}
        for code, kinds in PARAMETERS.items()
        if "thing" in kinds.values()
    }


REASON_THINGS = _thing_parameters()


# Each reads from a node of the code the expressions that may write a noun.


def _not_found(node: ast.AST) -> Iterable[ast.expr]:
    if isinstance(node, ast.Call) and _name_of(node).endswith("NotFoundError"):
        yield from node.args[:1]


def _reason(node: ast.AST) -> Iterable[ast.expr]:
    if isinstance(node, ast.Call) and _name_of(node) in ("because", "_because") and node.args:
        code = ast.unparse(node.args[0]).removeprefix("ReasonCode.").strip("'\"")
        yield from (
            keyword.value for keyword in node.keywords if keyword.arg in REASON_THINGS.get(code, ())
        )


def _naming(node: ast.AST) -> Iterable[ast.expr]:
    """What a name is the name of, as the caller says it, or else the function itself."""
    if isinstance(node, ast.Call) and _name_of(node) in NAMING:
        yield from [*node.args[1:], *(keyword.value for keyword in node.keywords)]
    elif isinstance(node, ast.FunctionDef) and node.name in NAMING:
        yield from node.args.defaults


def _table(node: ast.AST) -> Iterable[ast.expr]:
    """A table of the memory adapter is named as its repository's `kind`."""
    if isinstance(node, ast.Call) and _name_of(node) == "Table":
        yield from node.args[:1]


def _kind(node: ast.AST) -> Iterable[ast.expr]:
    """What a repository keeps, as its `NotFoundError` says it."""
    if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if getattr(target, "id", "") == "kind":
            yield node.value


@dataclass(frozen=True)
class Way:
    """A way the code writes a noun, below `place`, with some of those it finds: without them the
    reading no longer finds what it is meant to find."""

    read: Callable[[ast.AST], Iterable[ast.expr]]
    finds: frozenset[str]
    place: str = ""

    def reads(self, file: str) -> bool:
        return file.startswith(self.place)


WAYS = [
    Way(_not_found, frozenset({"document"})),
    Way(_reason, frozenset({"webhook"})),
    Way(_naming, frozenset({"space name", "name"})),
    Way(_table, frozenset({"mailbox"}), place="adapters/outbound/memory/"),
    Way(_kind, frozenset({"mail rule"})),
]


def _nouns_in_code() -> list[dict[str, str]]:
    """Every noun written as a text in the code, with a place it stands at, for each way."""
    found: list[dict[str, str]] = [{} for _ in WAYS]
    for path in python_files(SOURCES, at_least=400):
        place = path.relative_to(SOURCES).as_posix()
        if place in NO_NOUN_FILES:
            continue
        ways = [(way, nouns) for way, nouns in zip(WAYS, found, strict=True) if way.reads(place)]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            for way, nouns in ways:
                for expression in way.read(node):
                    noun = _text(expression)
                    if noun is not None:
                        nouns.setdefault(noun, f"{place}:{expression.lineno}")
    return found


def test_the_code_names_no_thing_the_list_lacks() -> None:
    for way, nouns in zip(WAYS, _nouns_in_code(), strict=True):
        assert way.finds <= set(nouns), way
        assert {noun: place for noun, place in nouns.items() if noun not in THINGS} == {}


def test_the_families_of_other_enumerations_are_listed() -> None:
    assert {file.value for file in DocumentFile} <= THINGS
    assert {scope.label for scope in TagScope} <= THINGS
    assert {f"mail_step:{action.value}" for action in MailAction} <= THINGS


def test_a_reason_reads_a_thing_as_it_is_written() -> None:
    reason = because(ReasonCode.NOT_FOUND, kind=Thing.MAIL_RULE.value, id="12345")
    assert reason.text == "mail rule 12345 not found"
