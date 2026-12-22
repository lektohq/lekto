"""The core takes the day of a moment with `local_day`, in the zone of `TZ` or of the caller;
nothing in it works the day out itself."""

import ast

from tests.source_files import CORE, CORE_FILES, python_files

BY_UTC = {"domain/relations.py": "age", "services/mail_intake.py": "_search"}
"""The functions that count in UTC: which of two related documents is the older, as the
database compares them, and from which day a mailbox is searched, as a mail server dates."""


def test_the_core_takes_a_day_with_local_day() -> None:
    """Neither `now.astimezone(zone).date()` nor `clock.now().date()` nor
    `document.created_at.date()`: `.date()` is called in `local_day` and once in each function of
    `BY_UTC` alone."""
    by_hand, by_utc, called = [], [], 0
    for path in python_files(CORE, at_least=CORE_FILES):
        name = path.relative_to(CORE).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        own, utc = (
            {
                id(node)
                for function in ast.walk(tree)
                if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
                and function.name == wanted
                for node in ast.walk(function)
            }
            for wanted in ("local_day", BY_UTC.get(name))
        )
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or id(node) in own:
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "local_day":
                called += 1
            if isinstance(node.func, ast.Attribute) and node.func.attr == "date":
                if id(node) in utc:
                    by_utc.append(name)
                else:
                    by_hand.append(f"{name}:{node.lineno}")
    assert by_hand == []
    assert sorted(by_utc) == sorted(BY_UTC)
    assert called >= 32, f"read {called} calls of local_day"
