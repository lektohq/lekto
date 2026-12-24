"""What only a document's editors see, its resubmission (`domain.resubmission`), reaches who
only reads the document on no way. `WAYS` names each way with the test that asks it as a reader
and as an editor. `PLACES` and `NO_READER` name each place in the code that decides what a
reader of a document hears of it or sees in a template (who hears an event,
`DocumentEvent.for_editors`; whose values a template sees, `editor`): its ways, or why no reader
comes there. A new place fails here until it stands in the table, its way with a test.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import ast
import importlib
from pathlib import Path

import lekto

WAYS = {
    "the event stream, document.updated": (
        "tests.unit.adapters.rest.test_events",
        "test_a_changed_resubmission_reaches_its_editors_only",
    ),
    "the event stream, document.date_reached": (
        "tests.unit.adapters.rest.test_events",
        "test_the_day_of_a_resubmission_reaches_its_editors_only",
    ),
    "webhooks, document.updated and document.date_reached": (
        "tests.unit.services.test_webhook_delivery",
        "test_a_resubmission_is_told_only_to_its_editors",
    ),
    "a webhook's full body": (
        "tests.unit.services.test_webhook_delivery",
        "test_a_full_body_carries_no_resubmission",
    ),
    "a webhook's template body": (
        "tests.unit.services.test_webhook_delivery",
        "test_a_template_body_shows_the_resubmission_only_to_an_editor",
    ),
    "the template preview": (
        "tests.unit.adapters.rest.test_document_states",
        "test_the_template_preview_shows_a_resubmission_to_its_editors_only",
    ),
    "the date sample": (
        "tests.unit.adapters.rest.test_document_states",
        "test_the_date_sample_shows_a_resubmission_to_its_editors_only",
    ),
    "template fields": (
        "tests.unit.services.test_template_fields",
        "test_a_template_field_keeps_the_resubmission_from_readers",
    ),
    "the document and the filter over REST": (
        "tests.unit.adapters.rest.test_document_states",
        "test_editors_set_a_resubmission_readers_do_not_see_it",
    ),
    "every route that shows a document's values or days": (
        "tests.unit.adapters.rest.test_document_states",
        "test_a_reader_learns_neither_day_nor_note_of_a_resubmission_on_any_route",
    ),
    "the document over MCP": (
        "tests.unit.adapters.mcp.test_mcp",
        "test_a_document_is_resubmitted_hidden_and_kept_through_the_tools",
    ),
}
"""Each way to a reader, with the test (module, function) that asks it."""

PLACES: dict[tuple[str, str], tuple[str, ...]] = {
    ("lekto.adapters.inbound.rest.events", "_to_readers"): (
        "the event stream, document.updated",
        "the event stream, document.date_reached",
    ),
    ("lekto.core.services.webhooks.delivery", "on_event"): (
        "webhooks, document.updated and document.date_reached",
    ),
    ("lekto.core.services.webhooks.delivery", "_owners_who_may_read"): (
        "webhooks, document.updated and document.date_reached",
    ),
    ("lekto.core.services.webhooks.delivery", "_body"): ("a webhook's template body",),
    ("lekto.core.services.rules.management", "preview_template"): ("the template preview",),
    ("lekto.core.services._template_fields", "shown"): ("template fields",),
    ("lekto.core.services._template_fields", "computed_for"): ("template fields",),
}
"""Each place (module, function) that decides what a reader hears or sees, with its ways."""

NO_READER = {
    ("lekto.core.domain.rule_planner", "_values"): "a rule acts for the editors of its space",
    ("lekto.core.services._templates", "document_values"): "hands its caller's `editor` on",
    ("lekto.core.services._templates", "webhook_values"): "hands its caller's `editor` on",
    ("lekto.core.services.rules.steps", "_ask"): (
        "a rule asks while the document is processed, where only its editors reach it"
    ),
}
"""Places that build a template's values where no reader of the document comes, and why."""

_BUILDING = frozenset({"template_values", "document_values", "webhook_values"})


def _deciding(node: ast.AST, function: str | None, found: set[str]) -> None:
    """Into `found`, each function below `node` (the innermost one, `function` the one it stands
    in) that asks `for_editors` of an event or builds a template's values."""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        function = node.name
    elif function is not None and isinstance(node, ast.Attribute) and node.attr == "for_editors":
        found.add(function)
    elif function is not None and isinstance(node, ast.Call):
        called = node.func
        name = called.id if isinstance(called, ast.Name) else getattr(called, "attr", None)
        if name in _BUILDING:
            found.add(function)
    for child in ast.iter_child_nodes(node):
        _deciding(child, function, found)


def _places() -> set[tuple[str, str]]:
    """Each function of `lekto` that asks `for_editors` of an event or builds a template's
    values (and so says for whom), by module and name."""
    root = Path(lekto.__file__).parent
    places: set[tuple[str, str]] = set()
    for path in sorted(root.rglob("*.py")):
        module = ".".join(("lekto", *path.relative_to(root).with_suffix("").parts))
        found: set[str] = set()
        _deciding(ast.parse(path.read_text(encoding="utf-8")), None, found)
        places |= {(module, function) for function in found}
    return places


def test_every_way_names_a_test_that_asks_it_as_a_reader() -> None:
    missing = [
        f"{way}: {module}.{name}"
        for way, (module, name) in WAYS.items()
        if not callable(getattr(importlib.import_module(module), name, None))
    ]
    assert missing == []


def test_every_place_that_decides_what_readers_see_stands_in_the_table() -> None:
    """A new place that hands an event on or builds a template's values for a document names
    its way to a reader (with a test there), or why no reader comes there."""
    assert _places() == set(PLACES) | set(NO_READER)
    assert not set(PLACES) & set(NO_READER)
    unknown = sorted({way for ways in PLACES.values() for way in ways} - set(WAYS))
    assert unknown == []
