"""The contracts of import-linter (`pyproject.toml`): the core contract names the libraries of the
backend, no forbidden module contains a source, and the helper contract knows every module of the
services."""

import ast
import pkgutil
import re
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path
from typing import Any

from lekto.core import services
from tests.repository import BACKEND

PYPROJECT = BACKEND / "pyproject.toml"

ALLOWED_IN_CORE: dict[str, str] = {}
"""Runtime dependencies (by distribution name) the core may import, each with its reason."""


def normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def contracts() -> list[dict[str, Any]]:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    found: list[dict[str, Any]] = project["tool"]["importlinter"]["contracts"]
    return found


def forbidden_in_core() -> set[str]:
    return {
        module
        for contract in contracts()
        if contract["name"].startswith("Core is plain Python")
        for module in contract["forbidden_modules"]
    }


def test_the_core_contract_names_only_what_is_installed() -> None:
    installed = packages_distributions()
    assert [module for module in forbidden_in_core() if module not in installed] == []


def test_the_core_contract_names_each_module_of_each_runtime_dependency() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    forbidden = forbidden_in_core()
    modules: dict[str, set[str]] = {}
    for module, distributions in packages_distributions().items():
        for distribution in distributions:
            modules.setdefault(normalised(distribution), set()).add(module)
    missing = []
    for requirement in project["project"]["dependencies"]:
        name = normalised(re.split(r"[\[<>=!~ ]", requirement, maxsplit=1)[0])
        if name not in ALLOWED_IN_CORE:
            public = {module for module in modules[name] if not module.startswith("_")}
            missing += [f"{module} ({name})" for module in sorted(public - forbidden)]
    assert not missing, f"not in forbidden_modules of the core contract: {missing}"
    assert all(normalised(name) in modules for name in ALLOWED_IN_CORE)


SHARED_PARTS: dict[str, str] = {
    "_aside": "runs the jobs beside processing with the use case each belongs to",
    "_executors": "says what a node runs and gives back, the tasks it hands to someone among it",
    "_first_runs": "keeps the facts of processing with the field checks of the inbox",
    "_intake": "brings a document in with the space choice of the rules and the tasks it settles",
    "_listing": "says who asks for which documents, the filter of the inbox among it",
    "_moves": "moves a document with what the inbox, relating and the rules do on a move",
    "_parts": "puts the files of parts together as the pipeline takes them in",
    "_template_fields": "computes template fields with the series numbers of expected documents",
    "_trash": "puts a document in the trash and settles its tasks",
}
"""Helpers of `lekto.core.services` that import use cases, so no source of the helper contract,
each with what it shares. One that imports none any more becomes a source."""


def covers(expression: str, module: str) -> bool:
    """Whether the module expression names the module or a package it lies in."""
    pattern = r"\.".join(
        r"[^.]+(\.[^.]+)*" if part == "**" else "[^.]+" if part == "*" else re.escape(part)
        for part in expression.split(".")
    )
    return re.fullmatch(rf"{pattern}(\..+)?", module) is not None


def test_no_forbidden_module_of_a_contract_contains_one_of_its_sources() -> None:
    forbidden = [contract for contract in contracts() if contract["type"] == "forbidden"]
    pairs = [
        (contract["name"], expression, source)
        for contract in forbidden
        for expression in contract["forbidden_modules"]
        for source in contract["source_modules"]
        if covers(expression, source)
    ]
    assert len(forbidden) >= 3
    assert not pairs, f"a forbidden module contains a source, so the contract cannot fail: {pairs}"


def service_modules() -> tuple[set[str], set[str]]:
    """The helpers and the use cases among the modules of `lekto.core.services`, by their name."""
    names = {module.name for module in pkgutil.iter_modules(services.__path__)}
    helpers = {name for name in names if name.startswith("_") or name == "objects"}
    assert len(names) > 50
    return helpers, names - helpers


def imported_services(name: str) -> set[str]:
    """The modules of `lekto.core.services` that its module `name` imports, anywhere in it."""
    prefix = f"{services.__name__}."
    tree = ast.parse((Path(services.__path__[0]) / f"{name}.py").read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{name} imports relatively"
            modules = [f"{node.module}.{alias.name}" for alias in node.names]
        else:
            continue
        found |= {m.removeprefix(prefix).split(".")[0] for m in modules if m.startswith(prefix)}
    return found


def test_every_module_of_the_services_is_a_helper_a_use_case_or_a_shared_part() -> None:
    (contract,) = [c for c in contracts() if c["name"] == "Service helpers do not import use cases"]
    helpers, use_cases = service_modules()
    sources = {
        module.removeprefix(f"{services.__name__}.") for module in contract["source_modules"]
    }
    forbidden = {
        module.removeprefix(f"{services.__name__}.") for module in contract["forbidden_modules"]
    }
    assert sources | SHARED_PARTS.keys() == helpers, (
        "a helper is neither a source nor a shared part"
    )
    assert not sources & SHARED_PARTS.keys()
    assert forbidden == use_cases, "the use cases of the contract are not the other modules"


def test_every_shared_part_imports_a_use_case() -> None:
    _, use_cases = service_modules()
    assert imported_services("_moves") >= {"_access", "inbox", "relating", "rules"}
    stale = [name for name in SHARED_PARTS if not imported_services(name) & use_cases]
    assert not stale, f"imports no use case any more, so a source of the helper contract: {stale}"
