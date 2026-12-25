"""Every contract suite in `tests/contracts` runs against the in-memory adapter of its port and
against at least one real adapter, and the SQL adapter runs its suites on SQLite and Postgres
alike (backend/README.md, rules for the code). The test reads the test modules instead of
importing them: a class that names a suite, directly or through a class of the same module, among
its bases runs it.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

from tests.sql_suite import SQL_SUITES

TESTS = Path(__file__).parents[1]
CONTRACTS = TESTS / "contracts"
MEMORY = TESTS / "unit" / "adapters" / "memory"
ADAPTER_TESTS = (TESTS / "unit" / "adapters", TESTS / "integration" / "adapters")
SQLITE = TESTS / "unit" / "adapters" / "sql" / "test_sqlite.py"
POSTGRES = TESTS / "integration" / "adapters" / "sql" / "test_postgres.py"

# The ports without an in-memory adapter, whose real adapters serve the memory container too, and
# what only an adapter with an endpoint holds.
WITHOUT_MEMORY_ADAPTER = {
    "PatternMatcherContract",
    "RemoteEmbeddingsContract",
    "TemplateRendererContract",
    "YamlTextContract",
}


def _classes(path: Path) -> Iterator[ast.ClassDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    yield from (node for node in tree.body if isinstance(node, ast.ClassDef))


def _name(base: ast.expr) -> str | None:
    if isinstance(base, ast.Name):
        return base.id
    return base.attr if isinstance(base, ast.Attribute) else None


def contracts() -> set[str]:
    return {
        cls.name
        for path in CONTRACTS.glob("*.py")
        for cls in _classes(path)
        if cls.name.endswith("Contract")
    }


@cache
def _parents() -> dict[str, frozenset[str]]:
    """The suites each suite of `tests/contracts` extends, directly. Read once."""
    return {
        cls.name: frozenset(name for base in cls.bases if (name := _name(base)) is not None)
        for path in CONTRACTS.glob("*.py")
        for cls in _classes(path)
        if cls.name.endswith("Contract")
    }


def _with_parents(names: set[str]) -> set[str]:
    """`names` and every suite they extend, however far."""
    found = set(names)
    pending = list(names)
    while pending:
        for parent in _parents().get(pending.pop(), frozenset()) - found:
            found.add(parent)
            pending.append(parent)
    return found


def suites_run_by(path: Path, suites: set[str]) -> set[str]:
    """The suites the classes of the module at `path` inherit, a suite that extends another one
    running that one too."""
    inherited: dict[str, set[str]] = {}
    for cls in _classes(path):  # a base is defined before the classes that use it
        names = {name for base in cls.bases if (name := _name(base)) is not None}
        inherited[cls.name] = (_with_parents(names) & suites).union(
            *(inherited.get(name, set()) for name in names)
        )
    return set().union(*inherited.values())


def heirs(suites: set[str]) -> tuple[set[str], set[str]]:
    """The suites with an in-memory heir, and those with a heir for a real adapter."""
    memory: set[str] = set()
    real: set[str] = set()
    for root in ADAPTER_TESTS:
        for path in root.rglob("*.py"):
            run = suites_run_by(path, suites)
            (memory if path.is_relative_to(MEMORY) else real).update(run)
    return memory, real


def test_the_suites_are_found() -> None:
    suites = contracts()
    assert {"UnitOfWorkContract", "ObjectStoreContract", "SearchIndexContract"} <= suites
    assert suites >= WITHOUT_MEMORY_ADAPTER


def test_every_suite_runs_against_the_memory_adapter() -> None:
    suites = contracts()
    memory, _ = heirs(suites)
    assert sorted(suites - WITHOUT_MEMORY_ADAPTER - memory) == []


def test_the_exceptions_have_no_memory_adapter() -> None:
    memory, _ = heirs(contracts())
    assert sorted(WITHOUT_MEMORY_ADAPTER & memory) == []


def test_every_suite_runs_against_a_real_adapter() -> None:
    suites = contracts()
    _, real = heirs(suites)
    assert sorted(suites - real) == []


@pytest.mark.parametrize("module", [SQLITE, POSTGRES], ids=lambda path: path.stem)
def test_the_sql_adapter_runs_its_suites_on_sqlite_and_postgres(module: Path) -> None:
    """Each suite of the SQL adapter runs on SQLite and on Postgres."""
    every = contracts() | {"SqlAdapterSuite", "MigrationSuite"}
    assert sorted(suites_run_by(module, every)) == sorted(SQL_SUITES)
