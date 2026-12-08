"""The version of the API rises with every change of the API
(`.knowledge/closed/api-version-fas.md`): the fingerprint beside it is the OpenAPI document
without its texts and examples."""

import re
from copy import deepcopy
from typing import Any

from lekto.adapters.inbound.rest.version import API_VERSION, FINGERPRINT
from lekto.composition.openapi import openapi_document
from tests.api_shape import fingerprint


def test_the_version_is_major_dot_minor() -> None:
    assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)", API_VERSION)
    assert API_VERSION != "0.0"


def test_the_version_rises_with_the_api() -> None:
    document = openapi_document()
    assert document["info"]["version"] == API_VERSION  # type: ignore[index]
    current = fingerprint(document)
    assert current == FINGERPRINT, (
        "The API changed: raise API_VERSION in adapters/inbound/rest/version.py unless it was "
        "raised since the last release (once per release; during the beta MINOR; after it "
        "MAJOR for a change that breaks a client, with the label breaking-change, MINOR for "
        f'one that only adds), and set FINGERPRINT = "{current}". It was raised if '
        "web/openapi.json at the last release's tag names another info.version "
        "(test_api_history compares). When you raise it, keep the released API "
        f"{API_VERSION} first: web/api-history/README.md."
    )


def test_texts_and_examples_leave_the_shape() -> None:
    document: dict[str, Any] = {
        "info": {"version": "0.1"},
        "paths": {"/x": {"get": {"summary": "A", "description": "B", "responses": {}}}},
        "components": {
            "schemas": {
                "X": {
                    "title": "X",
                    "properties": {"title": {"type": "string", "description": "C"}},
                }
            }
        },
    }
    reworded = deepcopy(document)
    reworded["info"]["version"] = "0.2"
    reworded["paths"]["/x"]["get"].update(summary="D", description="E")
    reworded["components"]["schemas"]["X"]["properties"]["title"]["examples"] = ["F"]
    assert fingerprint(reworded) == fingerprint(document)
    retyped = deepcopy(document)
    retyped["components"]["schemas"]["X"]["properties"]["title"]["type"] = "integer"
    assert fingerprint(retyped) != fingerprint(document)
