"""The texts that name a set or a number of the core, as the OpenAPI document and the tools of
the MCP server give them: each holds every value."""

from collections.abc import Callable, Iterable
from typing import Any

from lekto.composition.openapi import openapi_document
from lekto.core.domain.identifiers import CONTACT_KINDS, NAMING_KINDS, PERSON_KINDS
from lekto.core.services.automation import DEFAULT_CHANNELS

type Read = Callable[[dict[str, Any]], str]


def _field(schema: str, name: str) -> Read:
    return lambda api: api["components"]["schemas"][schema]["properties"][name]["description"]


def _operation(method: str, path: str) -> Read:
    return lambda api: api["paths"][f"/api/v1{path}"][method]["description"]


def _ticked(values: Iterable[str]) -> list[str]:
    return [f"`{value}`" for value in values]


# Where the text stands, and what it has to hold.
DESCRIBED: list[tuple[str, Read, list[str]]] = [
    ("PersonIdentifierIn.kind", _field("PersonIdentifierIn", "kind"), _ticked(PERSON_KINDS)),
    (
        "ContactNumberIn.kind",
        _field("ContactNumberIn", "kind"),
        _ticked(NAMING_KINDS & CONTACT_KINDS),
    ),
    ("GET /automation", _operation("get", "/automation"), _ticked(DEFAULT_CHANNELS)),
]


def test_every_description_holds_the_set_it_names() -> None:
    api: Any = openapi_document()
    missing: dict[str, list[str]] = {}
    read = 0
    for name, text_of, values in DESCRIBED:
        assert values, f"nothing to look for in {name}"
        text = text_of(api)
        read += len(values)
        if absent := sorted(value for value in values if value not in text):
            missing[name] = absent
    assert not missing
    assert read >= 13
