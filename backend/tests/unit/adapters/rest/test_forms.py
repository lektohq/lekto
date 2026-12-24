"""Every multipart form of the API takes the fields its schema names and refuses any other, a text
or a file, as a JSON body does."""

import json
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from lekto.adapters.inbound.problems import MAX_INPUT_ERRORS
from lekto.adapters.inbound.rest.master_data import LOGO_PATH
from lekto.adapters.outbound.memory import fake_pdf
from tests import builders
from tests.api import auth
from tests.contracts.images import image
from tests.unit.adapters.rest.support import (
    DOCUMENTS,
    Api,
    api_with,
    file_part,
    post,
    unique_pdf,
    upload,
)

type Headers = dict[str, str]
type Parts = list[tuple[str, Any]]

ADDED = json.dumps(
    [{"pages": [{"page": 1}], "replaces": True}, {"pages": [{"source": 1, "page": 1}]}]
)
TURNED = json.dumps([{"pages": [{"page": 1, "rotate": 90}], "replaces": True}])


async def _document(api: Api, headers: Headers) -> str:
    return await upload(api, headers)


async def _contact(api: Api, headers: Headers) -> str:
    return str((await post(api, "/contacts", {"name": "ACME"}, headers))["id"])


async def _nothing(api: Api, headers: Headers) -> str:
    return ""


FORMS: dict[str, tuple[Callable[[Api, Headers], Awaitable[str]], Parts, int]] = {
    f"POST {DOCUMENTS}": (_nothing, list(file_part("a.pdf", unique_pdf("a")).items()), 202),
    f"POST {DOCUMENTS}/{{id}}/versions": (
        _document,
        list(file_part("b.pdf", unique_pdf("b")).items()),
        202,
    ),
    f"POST {DOCUMENTS}/{{id}}/edit": (_document, [("parts", (None, TURNED))], 202),
    f"POST {DOCUMENTS}/{{id}}/edit/pages": (
        _document,
        list(file_part("c.pdf", unique_pdf("c")).items()),
        200,
    ),
    f"PUT {LOGO_PATH}": (_contact, list(file_part("logo", image((64, 64))).items()), 200),
}
"""Each form of the API: what its path names, a form it takes, and the answer to it."""


def named_fields(api: Api) -> dict[str, dict[str, Any]]:
    """The fields the OpenAPI document names for each form with their schemas, by operation."""
    found = {}
    for path, methods in api.app.openapi()["paths"].items():
        for method, operation in methods.items():
            content = operation.get("requestBody", {}).get("content", {})
            if form := content.get("multipart/form-data"):
                found[f"{method.upper()} {path}"] = form["schema"]["properties"]
    return found


def text_fields(api: Api) -> dict[str, list[str]]:
    """Those of them that are text."""
    return {
        operation: [
            name
            for name, schema in properties.items()
            if "binary" not in (schema.get("format"), schema.get("items", {}).get("format"))
        ]
        for operation, properties in named_fields(api).items()
    }


async def send(api: Api, operation: str, id: str, parts: Parts, headers: Headers) -> Any:
    method, path = operation.split(" ")
    return await api.client.request(method, path.format(id=id), files=parts, headers=headers)


def codes(response: Any) -> dict[str, str]:
    """The reason of each wrong part of a request by the field."""
    return {item["field"]: item["reason"]["code"] for item in response.json()["errors"]}


def test_every_form_is_tried_here(api: Api) -> None:
    assert set(FORMS) == set(text_fields(api))


@pytest.mark.parametrize("operation", FORMS)
async def test_a_form_has_a_limit_of_its_own(operation: str) -> None:
    """The bound on request bodies (`LEKTO_API_MAX_REQUEST_SIZE`) is not a form's: a larger file
    is taken, or refused by the limit of the upload."""
    limit = int(builders.DEFAULT_SETTINGS.api_max_request_size)
    big = ("big.pdf", fake_pdf(1, "x" * 2 * limit), "application/octet-stream")
    async with api_with(max_upload=4 * limit) as api:
        headers = auth(await api.admin())
        seed, form, taken = FORMS[operation]
        id = await seed(api, headers)
        parts = [(name, part if name == "parts" else big) for name, part in form]
        if operation.endswith("/edit"):
            parts = [("parts", (None, ADDED)), ("files", big)]
        answer = await send(api, operation, id, parts, headers)
    if operation == f"PUT {LOGO_PATH}":
        assert answer.json()["reason"]["code"] == "upload_too_large"
    else:
        assert answer.status_code == taken, answer.text


TEXT, FILE = (None, "x"), ("x.pdf", b"x", "application/pdf")
"""A field of a form as a text, and as a file."""


@pytest.mark.parametrize("sent", [TEXT, FILE], ids=["text", "file"])
@pytest.mark.parametrize("operation", FORMS)
async def test_a_form_refuses_a_field_it_does_not_know(
    api: Api, operation: str, sent: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mistyped field, and one only another form has, are named (422), as in a JSON body, be
    it a text or a file, and no file stays; without them the form is taken."""
    headers = auth(await api.admin())
    seed, form, taken = FORMS[operation]
    id = await seed(api, headers)
    named = named_fields(api)
    unknown = {"spaceid", "file2", *(name for names in named.values() for name in names)}
    unknown -= set(named[operation])
    strange = [(name, sent) for name in sorted(unknown)]
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    refused = await send(api, operation, id, [*strange[1:], *form, strange[0]], headers)
    assert refused.status_code == 422, refused.text
    assert list(tmp_path.iterdir()) == []
    assert codes(refused) == dict.fromkeys(unknown, "input_unknown")
    accepted = await send(api, operation, id, form, headers)
    assert accepted.status_code == taken, accepted.text


@pytest.mark.parametrize("operation", [f"POST {DOCUMENTS}", f"POST {DOCUMENTS}/{{id}}/edit"])
async def test_a_text_field_sent_as_a_file_is_named(api: Api, operation: str) -> None:
    """As `curl -F metadata=@metadata.json` does; also beside the same field as a text, before
    or after it."""
    headers = auth(await api.admin())
    seed, form, _ = FORMS[operation]
    id = await seed(api, headers)
    named = text_fields(api)
    names = named[operation]
    assert {operation for operation, fields in named.items() if fields} == {
        f"POST {DOCUMENTS}",
        f"POST {DOCUMENTS}/{{id}}/edit",
    }
    files, texts = [(name, FILE) for name in names], [(name, (None, "")) for name in names]
    others = [part for part in form if part[0] not in names]
    for parts in (files, [*files, *texts], [*texts, *files]):
        refused = await send(api, operation, id, [*others, *parts], headers)
        assert refused.status_code == 422, refused.text
        assert codes(refused) == dict.fromkeys(names, "input_not_text")
        assert "not a file" in refused.json()["errors"][0]["message"]


async def test_a_form_of_very_many_unknown_fields_is_not_read_to_its_end(api: Api) -> None:
    """As many are named as an answer names; a field missing so far (`parts`) is not."""
    headers = auth(await api.admin())
    boundary, read = "lekto-test-boundary", 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal read
        for number in range(10_000):
            read += 1
            name = f'name="f{number}"' + ('; filename="x.pdf"' if number % 2 else "")
            yield (f"--{boundary}\r\nContent-Disposition: form-data; {name}\r\n\r\nx\r\n").encode()
        yield f"--{boundary}--\r\n".encode()

    id = await _document(api, headers)
    refused = await api.client.post(
        f"{DOCUMENTS}/{id}/edit",
        content=body(),
        headers={**headers, "content-type": f"multipart/form-data; boundary={boundary}"},
    )
    assert refused.status_code == 422, refused.text
    assert codes(refused) == {f"f{number}": "input_unknown" for number in range(MAX_INPUT_ERRORS)}
    assert read == MAX_INPUT_ERRORS


@pytest.mark.parametrize("operation", FORMS)
async def test_a_form_knows_each_field_its_schema_names(api: Api, operation: str) -> None:
    """The schema and the route have the same text fields: with nonsense in all of them, none is
    unknown."""
    headers = auth(await api.admin())
    seed, form, taken = FORMS[operation]
    id = await seed(api, headers)
    named = text_fields(api)[operation]
    files = [part for part in form if part[0] not in named]
    nonsense = [(name, (None, "nonsense")) for name in named]
    response = await send(api, operation, id, [*nonsense, *files], headers)
    if named:
        assert response.status_code == 422, response.text
        assert codes(response).keys() <= set(named)
        assert "input_unknown" not in codes(response).values()
    else:
        assert response.status_code == taken, response.text
