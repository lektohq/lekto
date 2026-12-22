"""The core takes the day of a moment with `local_day`, in the zone of `TZ` or of the caller;
nothing in it works the day out itself."""

import ast

from tests.source_files import CORE, CORE_FILES, python_files

ARRIVED = {"created_at", "came"}
"""The moments whose UTC day the core takes: when a document or a mailbox was made
(`x.created_at.date()`, `came.date()`)."""


def test_the_core_takes_a_day_with_local_day() -> None:
    """Neither `now.astimezone(zone).date()` nor `clock.now().date()`: `.date()` is called in
    `local_day` and on the moments of `ARRIVED` alone."""
    by_hand, called = [], 0
    for path in python_files(CORE, at_least=CORE_FILES):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        own = {
            id(node)
            for function in ast.walk(tree)
            if isinstance(function, ast.FunctionDef) and function.name == "local_day"
            for node in ast.walk(function)
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or id(node) in own:
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "local_day":
                called += 1
            if isinstance(node.func, ast.Attribute) and node.func.attr == "date":
                moment = node.func.value
                name = getattr(moment, "attr", None) or getattr(moment, "id", None)
                if name not in ARRIVED:
                    by_hand.append(f"{path.relative_to(CORE)}:{node.lineno}")
    assert by_hand == []
    assert called >= 17, f"read {called} calls of local_day"
