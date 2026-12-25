"""The integration tests take from the composition what a factory of it builds, through the
helpers of `tests.integration.services`; none of them builds it itself."""

import ast
import inspect
from pathlib import Path
from typing import get_args, get_type_hints

import tests.integration
from lekto.composition import container
from tests.source_files import python_files

INTEGRATION = Path(tests.integration.__file__).parent
HELPERS = {
    "default_locator",
    "default_mail_renderer",
    "default_parser",
    "default_renderer",
    "folder_store",
    "new_index",
    "ocr_engine",
}


def built_by_factories() -> set[str]:
    """The classes of adapters that a factory of the composition returns, and `VisionSettings`,
    which `ocrmypdf_engine` builds on the way. Not `S3ObjectStore`: its factory takes no key
    prefix, which keeps the tests apart."""
    names = {"VisionSettings"}
    for _, factory in inspect.getmembers(container, inspect.isfunction):
        if factory.__module__ != container.__name__:
            continue
        returned = get_type_hints(factory).get("return")
        names |= {
            kind.__name__
            for kind in (returned, *get_args(returned))
            if inspect.isclass(kind) and kind.__module__.startswith("lekto.adapters.")
        }
    return names - {"S3ObjectStore"}


def calls(tree: ast.Module) -> list[tuple[str, int]]:
    """What the file calls and on which line, by the name it is defined with: a name imported
    as another one counts as itself."""
    aliases = {
        alias.asname: alias.name.rpartition(".")[2]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
        if alias.asname
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            found.append((node.func.attr, node.lineno))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            found.append((aliases.get(node.func.id, node.func.id), node.lineno))
    return found


def test_the_integration_tests_build_nothing_a_factory_of_the_composition_builds() -> None:
    by_factories = built_by_factories()
    assert {"LayoutParser", "OcrmypdfEngine", "PdfiumTextLocator"} <= by_factories
    assert len(by_factories) >= 10, f"read {sorted(by_factories)}"
    by_hand, helped = [], 0
    for path in python_files(INTEGRATION, at_least=25):
        for name, line in calls(ast.parse(path.read_text(encoding="utf-8"))):
            if name in by_factories:
                by_hand.append(f"{path.relative_to(INTEGRATION)}:{line} {name}")
            helped += name in HELPERS
    assert by_hand == []
    assert helped >= 20, f"read {helped} calls of {sorted(HELPERS)}"
