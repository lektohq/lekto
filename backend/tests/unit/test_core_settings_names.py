"""The core names no setting in what it says
(`.knowledge/process/review-error-classes.md`): the composition knows the `LEKTO_` variables, the
core only what it is given. A message, a reason's text or an assertion that names one is found
here; a docstring may name the variable that sets what it describes. The composition writes no
variable out either: it takes the name of a setting from its field (`named`, `variable_of`)."""

import ast
import re

from tests.source_files import COMPOSITION, CORE, CORE_FILES, python_files


def settings_named(source: str) -> list[int]:
    """The lines of the strings in `source` that name a `LEKTO_` variable, docstrings aside (a
    string standing as a statement of its own: a module's, class's, function's or attribute's)."""
    tree = ast.parse(source)
    documentation = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.search(r"LEKTO_(?:[A-Z]|$)", node.value)
        and id(node) not in documentation
    ]


def test_the_core_names_no_setting_in_its_messages() -> None:
    found = [
        f"{path.relative_to(CORE)}:{line}"
        for path in python_files(CORE, at_least=CORE_FILES)
        for line in settings_named(path.read_text(encoding="utf-8"))
    ]
    assert found == []


def test_the_composition_writes_no_variable_out() -> None:
    """`settings.py` alone does, where it holds the names that were renamed or removed, and
    `env_file.py` holds the prefix."""
    found = [
        f"{path.name}:{line}"
        for path in python_files(COMPOSITION, at_least=15)
        if path.name not in ("settings.py", "env_file.py")
        for line in settings_named(path.read_text(encoding="utf-8"))
    ]
    assert found == []


def test_a_message_naming_a_setting_is_found_and_a_docstring_is_not() -> None:
    source = '''
"""Module (`LEKTO_A`)."""
LIMIT = 1
"""Attribute (`LEKTO_B`)."""


def check(url: str | None) -> None:
    """Function (`LEKTO_C`)."""
    assert url, "needs LEKTO_PUBLIC_URL"
    raise ValueError(f"set LEKTO_{LIMIT}")
'''
    assert settings_named(source) == [9, 10]
