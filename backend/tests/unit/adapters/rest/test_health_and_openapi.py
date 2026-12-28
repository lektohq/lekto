"""Health endpoint and the OpenAPI contract.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import base64
import hashlib
import importlib
import json
import pkgutil
import re
from collections.abc import Awaitable, Callable, Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx2
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import BaseModel, TypeAdapter

import lekto.adapters.inbound
from lekto.adapters.inbound.mcp.tools.documents import ChangesIn
from lekto.adapters.inbound.problems import PROBLEM_JSON
from lekto.adapters.inbound.rest import (
    HEALTH_PATH,
    MAIL_CALLBACK_PATH,
    OIDC_CALLBACK_PATH,
    PREFIX,
    schemas,
)
from lekto.adapters.inbound.rest.app import DOCS_PATH, FAVICON_PATH, SWAGGER_PATH
from lekto.adapters.inbound.schemas import FieldValueIn, RequestBody
from tests.api_breaks import uses
from tests.builders import PASSWORD, SECRET_KEY
from tests.unit.adapters.rest.support import Api, api_with


async def test_health_is_ok_without_authentication(api: Api) -> None:
    response = await api.client.get(f"{PREFIX}/health")
    assert response.status_code == 200
    checks = {"database": "ok", "object_store": "ok", "search": "ok"}
    assert response.json() == {"status": "ok", "checks": checks}


async def docs(ui_directory: Path | None) -> httpx2.Response:
    async with api_with(ui_directory=ui_directory) as api:
        return await api.client.get(DOCS_PATH)


async def test_the_api_documentation_comes_with_the_web_ui_not_a_cdn(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    response = await docs(tmp_path)
    assert response.status_code == 200
    page = response.text
    assert f'href="{FAVICON_PATH}"' in page
    assert f"url: '{PREFIX}/openapi.json'" in page
    assert "oauth2RedirectUrl" not in page
    assert f'src="{SWAGGER_PATH}/swagger-ui-bundle.js"' in page
    assert f'href="{SWAGGER_PATH}/swagger-ui.css"' in page
    assert "cdn." not in page
    # Only the page's own inline script runs, by its hash.
    (script,) = re.findall(r"<script>(.*?)</script>", page, re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = response.headers["content-security-policy"]
    assert f"script-src 'self' 'sha256-{digest}';" in policy
    assert "default-src 'none'" in policy
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_without_the_web_ui_there_is_no_api_documentation() -> None:
    response = await docs(None)
    assert response.status_code == 404
    assert f"{PREFIX}/openapi.json" in response.text
    assert "<script" not in response.text


def test_the_description_names_the_scopes_and_the_tools_of_today(api: Api) -> None:
    description = api.app.openapi()["info"]["description"]
    for scope in ("`read`", "`upload`", "`read_write`"):
        assert scope in description
    for tool in ("`documents_search`", "`inbox_confirm`"):
        assert tool in description
    for gone in ("get_document", "get_text", "update_metadata", "list_tags"):
        assert gone not in description


def test_the_paths_known_outside_the_routes_are_routes(api: Api) -> None:
    """The access log filters and the redirect URIs of the providers name these paths."""
    known = {HEALTH_PATH, OIDC_CALLBACK_PATH, MAIL_CALLBACK_PATH}
    assert known <= set(api.app.openapi()["paths"])


async def test_a_failing_check_makes_the_api_unavailable() -> None:
    async def ok() -> None:
        pass

    async def broken() -> None:
        raise OSError("connection refused")

    async with api_with(health_checks={"database": broken, "object_store": ok}) as api:
        response = await api.client.get(f"{PREFIX}/health")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "failed", "object_store": "ok"},
    }


async def test_a_failing_search_only_degrades_the_api() -> None:
    async def ok() -> None:
        pass

    async def broken() -> None:
        raise OSError("connection refused")

    async def health(checks: dict[str, Callable[[], Awaitable[None]]]) -> httpx2.Response:
        async with api_with(health_checks=checks) as api:
            return await api.client.get(f"{PREFIX}/health")

    degraded = await health({"database": ok, "search": broken})
    assert degraded.status_code == 200
    assert degraded.json() == {
        "status": "degraded",
        "checks": {"database": "ok", "search": "failed"},
    }
    down = await health({"database": broken, "search": broken})
    assert (down.status_code, down.json()["status"]) == (503, "unavailable")


async def openapi(api: Api) -> dict[str, Any]:
    response = await api.client.get(f"{PREFIX}/openapi.json")
    assert response.status_code == 200
    schema: dict[str, Any] = response.json()
    return schema


def _request_bodies(document: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """The schema of every request body by operation and media type, also of one that names a
    body in `components/requestBodies`."""
    bodies = document.get("components", {}).get("requestBodies", {})
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            body = operation.get("requestBody") if isinstance(operation, dict) else None
            if body is None:
                continue
            if "$ref" in body:
                body = bodies[body["$ref"].rsplit("/", 1)[-1]]
            for media, content in body.get("content", {}).items():
                if "schema" in content:
                    yield f"{method.upper()} {path} {media}", content["schema"]


def _walk(
    node: dict[str, Any], where: str, components: dict[str, Any], seen: frozenset[str] = frozenset()
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every schema in `node` with where it stands: through references, unions, the items of a
    list, fields, the values of a map and the JSON of a form field (`contentSchema`)."""
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        if name not in seen:
            yield from _walk(components[name], name, components, seen | {name})
        return
    yield where, node
    for key in ("anyOf", "oneOf", "allOf"):
        for item in node.get(key, []):
            yield from _walk(item, where, components, seen)
    if isinstance(node.get("items"), dict):
        yield from _walk(node["items"], f"{where}[]", components, seen)
    for name, item in node.get("properties", {}).items():
        yield from _walk(item, f"{where}.{name}", components, seen)
    if isinstance(node.get("additionalProperties"), dict):
        yield from _walk(node["additionalProperties"], f"{where}{{}}", components, seen)
    if isinstance(node.get("contentSchema"), dict):
        yield from _walk(node["contentSchema"], f"{where}(json)", components, seen)


def _in_bodies(
    document: dict[str, Any], wrong: Callable[[dict[str, Any]], bool]
) -> tuple[int, set[str]]:
    """How many request bodies there are, and where a schema in one is `wrong`."""
    components = document["components"]["schemas"]
    bodies, found = 0, set()
    for where, body in _request_bodies(document):
        bodies += 1
        found |= {at for at, node in _walk(body, where, components) if wrong(node)}
    return bodies, found


def _unbounded(node: dict[str, Any]) -> bool:
    return node.get("type") == "array" and "maxItems" not in node


def _lenient(node: dict[str, Any]) -> bool:
    return bool(node.get("properties")) and node.get("additionalProperties") is not False


async def test_every_list_in_a_request_body_has_a_limit(api: Api) -> None:
    """Every list in a request body has `maxItems`, also in the JSON of a form field."""
    bodies, unbounded = _in_bodies(await openapi(api), _unbounded)
    assert bodies > 80
    assert not unbounded


async def test_every_object_in_a_request_body_refuses_unknown_keys(api: Api) -> None:
    """`extra="forbid"`: a mistyped key is refused (422), not dropped, also in a form, in an
    object within a body or in the JSON of a form field."""
    bodies, lenient = _in_bodies(await openapi(api), _lenient)
    assert bodies > 80
    assert not lenient


async def test_the_guards_of_the_bodies_look_behind_references_and_into_form_fields(
    api: Api,
) -> None:
    """A list without a limit and an object that takes any key, in a body named in
    `components/requestBodies`, in the JSON of a form field, under `anyOf`, `oneOf` and `allOf`,
    as the value of a map, as the item of a list and as a field, are found."""
    document = deepcopy(await openapi(api))
    bodies: dict[str, Any] = {}
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            if "requestBody" in operation:
                name = f"{method}{path}".replace("/", "_")
                bodies[name] = operation.pop("requestBody")
                operation["requestBody"] = {"$ref": f"#/components/requestBodies/{name}"}
    document["components"]["requestBodies"] = bodies
    loose = {"type": "array", "items": {"type": "object", "properties": {"x": {}}}}
    bodies[f"post{PREFIX}/documents/bulk".replace("/", "_")]["content"]["application/json"][
        "schema"
    ] = loose
    form = bodies[f"post{PREFIX}/documents/{{id}}/edit".replace("/", "_")]["content"][
        "multipart/form-data"
    ]
    form["schema"]["properties"]["parts"]["contentSchema"]["items"] = loose
    bulk = f"POST {PREFIX}/documents/bulk application/json"
    parts = f"POST {PREFIX}/documents/{{id}}/edit multipart/form-data.parts(json)[]"
    for wrong, expected in ((_unbounded, {bulk, parts}), (_lenient, {f"{bulk}[]", f"{parts}[]"})):
        walked, found = _in_bodies(document, wrong)
        assert walked > 80
        assert expected <= found, (wrong.__name__, sorted(found))
    planted_in = {
        "anyOf": ({"anyOf": [loose]}, ""),
        "oneOf": ({"oneOf": [loose]}, ""),
        "allOf": ({"allOf": [loose]}, ""),
        "additionalProperties": ({"type": "object", "additionalProperties": loose}, "{}"),
        "items": ({"type": "array", "maxItems": 2, "items": loose}, "[]"),
        "properties": (
            {"type": "object", "additionalProperties": False, "properties": {"x": loose}},
            ".x",
        ),
    }
    for branch, (wrapped, inside) in planted_in.items():
        planted = deepcopy(document)
        content = {"application/json": {"schema": wrapped}}
        planted["paths"][f"/planted/{branch}"] = {"post": {"requestBody": {"content": content}}}
        at = f"POST /planted/{branch} application/json"
        for wrong, expected in ((_unbounded, {at + inside}), (_lenient, {at + inside + "[]"})):
            _, found = _in_bodies(planted, wrong)
            assert {where for where in found if where.startswith(at)} == expected, branch


async def test_one_response_model_per_shape(api: Api) -> None:
    """Two answers of the same fields share one model; what a copy would describe goes to the
    field that uses it."""
    components = (await openapi(api))["components"]["schemas"]
    loose = {"description", "title", "examples", "default"}
    shapes: dict[str, list[str]] = {}
    for name, schema in components.items():
        if name.endswith("Out") and schema.get("properties"):
            fields = {
                key: {k: v for k, v in value.items() if k not in loose}
                for key, value in schema["properties"].items()
            }
            shape = json.dumps([fields, sorted(schema.get("required", []))], sort_keys=True)
            shapes.setdefault(shape, []).append(name)
    assert [names for names in shapes.values() if len(names) > 1] == []


def _models() -> dict[str, list[type[BaseModel]]]:
    found: dict[str, list[type[BaseModel]]] = {}
    for info in pkgutil.walk_packages(lekto.adapters.inbound.__path__, "lekto.adapters.inbound."):
        module = importlib.import_module(info.name)
        for item in vars(module).values():
            if (
                isinstance(item, type)
                and issubclass(item, BaseModel)
                and item.__module__ == info.name
            ):
                found.setdefault(item.__name__, []).append(item)
    return found


async def test_every_json_body_of_the_api_is_a_request_body(api: Api) -> None:
    """Every JSON body of a route is a `RequestBody`, with its checks."""
    models = _models()
    document = await openapi(api)
    names: set[str] = set()

    def collect(schema: dict[str, Any]) -> None:
        # A union (a component of `anyOf`/`oneOf` refs) counts by its members.
        for ref in [schema, *schema.get("anyOf", []), *schema.get("oneOf", [])]:
            if "$ref" in ref:
                name = ref["$ref"].rsplit("/", 1)[-1]
                member = document["components"]["schemas"][name]
                if "oneOf" in member or "anyOf" in member:
                    collect(member)
                else:
                    names.add(name)

    for where, body in _request_bodies(document):
        if where.endswith(" application/json"):
            collect(body)
    assert names
    assert {"TaskAnswerOk", "TaskAnswerError"} <= names
    lenient = {name for name in names if not all(issubclass(m, RequestBody) for m in models[name])}
    assert not lenient


def _objects_below(schema: Any, schemas: dict[str, Any], seen: set[str]) -> None:
    """Adds the names of the objects in a schema to `seen`: those it names by `$ref` and those
    written out in it (by their title), however deep."""
    if isinstance(schema, dict):
        if "$ref" in schema:
            name = schema["$ref"].rsplit("/", 1)[-1]
            if name not in seen:
                seen.add(name)
                _objects_below(schemas[name], schemas, seen)
        elif schema.get("type") == "object" and "properties" in schema:
            seen.add(schema["title"])
        for value in schema.values():
            _objects_below(value, schemas, seen)
    elif isinstance(schema, list):
        for item in schema:
            _objects_below(item, schemas, seen)


async def test_every_json_field_of_a_form_is_a_request_body(api: Api) -> None:
    """The JSON in a form field (its `contentSchema`) and every model below it is a
    `RequestBody` too: no NUL, no unknown key."""
    models = _models()
    document = await openapi(api)
    schemas = document["components"]["schemas"]
    found: set[str] = set()
    for where, form_schema in _request_bodies(document):
        if not where.endswith(" multipart/form-data"):
            continue
        if "$ref" in form_schema:
            form_schema = schemas[form_schema["$ref"].rsplit("/", 1)[-1]]
        for prop in form_schema.get("properties", {}).values():
            _objects_below(prop.get("contentSchema", {}), schemas, found)
    assert {"ImportedMetadataIn", "ImportedReviewIn", "EditPartIn", "PagePickIn"} <= found
    named = {name for name in found if name in models}
    lenient = {name for name in named if not all(issubclass(m, RequestBody) for m in models[name])}
    assert not lenient


SPARSE = {("GET", f"{PREFIX}/users"), ("GET", f"{PREFIX}/users/{{id}}")}
"""The operations whose answer leaves out what is null, as a problem does. The tests of the web UI
hold their fake API to the same (`SPARSE` in `web/src/lib/testing/answers.ts`)."""

MAY_LACK = {
    "EventMessage": {"document_id"},  # some events are about no document
    "Problem": {"type"},  # always sent, but RFC 9457 has a client take its absence as the default
}


async def test_an_answer_requires_every_field_it_always_has(api: Api) -> None:
    """A field with a default is one of them (`ResponseBody`); one that may be null is not where
    an answer leaves that out."""
    document = {**await openapi(api), "webhooks": {}}
    schemas = document["components"]["schemas"]
    asked, answered = uses(document)
    users = {
        path: {method.lower(): document["paths"][path][method.lower()]} for method, path in SPARSE
    }
    _, sparse = uses({**document, "paths": users})
    assert {"Problem", "ReasonOut", "UserOut", "AccountOut"} <= sparse
    alone = {name for name in answered - asked if "properties" in schemas[name]}
    assert len(alone) > 200
    wrong = {}
    for name in alone:
        fields = schemas[name]["properties"]
        may_lack = MAY_LACK.get(name, set()) | {
            key
            for key, field in fields.items()
            if name in sparse and {"type": "null"} in field.get("anyOf", [])
        }
        if differs := (fields.keys() - set(schemas[name].get("required", []))) ^ may_lack:
            wrong[name] = differs
    assert not wrong, "a model of answers alone is a ResponseBody, unless one leaves out a field"


async def test_requests_and_answers_name_a_model_alike(api: Api) -> None:
    """FastAPI describes a model twice (`…-Input`, `…-Output`) that says more of an answer than of
    a request, as a `ResponseBody` in a request does, and a generated client has two types for it.
    The groups of conditions come so, as they refer to themselves."""
    schemas = (await openapi(api))["components"]["schemas"]
    twice = {name.split("_")[0] for name in schemas if name.endswith(("-Input", "-Output"))}
    assert twice == {"AllGroup", "AnyGroup", "GroupItems"}


async def test_errors_are_documented_as_problems_with_examples(api: Api) -> None:
    schema = await openapi(api)
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            assert operation.get("summary"), (path, method)
            for status, response in operation["responses"].items():
                if not status.startswith(("4", "5")) or path.endswith("/health"):
                    continue
                content = response["content"]
                assert list(content) == [PROBLEM_JSON], (path, method, status)
                assert content[PROBLEM_JSON]["schema"] == {"$ref": "#/components/schemas/Problem"}
                assert content[PROBLEM_JSON]["example"]["status"] == int(status)
    upload = schema["paths"][f"{PREFIX}/documents"]["post"]
    statuses = {"202", "400", "401", "403", "404", "409", "413", "415", "422", "500"}
    assert set(upload["responses"]) == statuses
    problem = schema["components"]["schemas"]["Problem"]["properties"]
    assert {"type", "title", "status", "detail", "existing_document_id"} <= set(problem)
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    assert "HTTPValidationError" not in str(schema["paths"])


async def test_the_upload_body_is_multipart(api: Api) -> None:
    body = (await openapi(api))["paths"][f"{PREFIX}/documents"]["post"]["requestBody"]
    form = body["content"]["multipart/form-data"]["schema"]
    assert form["required"] == ["file"]
    assert form["properties"]["file"] == {
        "type": "string",
        "format": "binary",
        "description": "PDF, JPEG, PNG, TIFF or a mail (`.eml`); recognised by content.",
    }
    assert form["properties"]["space_id"]["format"] == "uuid"


async def test_schemas_of_status_log_and_events(api: Api) -> None:
    schema = await openapi(api)
    schemas = schema["components"]["schemas"]
    assert {"DocumentDetails", "DocumentAccepted", "LogEntry", "EventMessage", "Health"} <= set(
        schemas
    )
    reprocess = schemas["ReprocessRequest"]["properties"]["from_node"]
    node = schemas[reprocess["$ref"].rsplit("/", 1)[1]]
    assert "receive" not in node["enum"]
    resume = schemas["ConfirmRequest"]["properties"]["resume_at"]
    resume_at = schemas[resume["$ref"].rsplit("/", 1)[1]]
    assert resume_at["enum"] == ["fields", "apply_rules"]
    events = schema["paths"][f"{PREFIX}/events"]["get"]["responses"]["200"]["content"]
    stream = events["text/event-stream"]
    assert stream["schema"]["type"] == "string"
    data = stream["itemSchema"]["properties"]["data"]
    assert data["contentSchema"] == {"$ref": "#/components/schemas/EventMessage"}
    assert "$ref" not in stream["itemSchema"]
    # The metadata a migrated document comes with: JSON in a form field, its model by name.
    upload = schema["paths"][f"{PREFIX}/documents"]["post"]["requestBody"]["content"]
    metadata = upload["multipart/form-data"]["schema"]["properties"]["metadata"]
    assert metadata["contentMediaType"] == "application/json"
    assert metadata["contentSchema"] == {"$ref": "#/components/schemas/ImportedMetadataIn"}
    imported = schemas["ImportedMetadataIn"]["properties"]
    assert imported["review"]["items"] == {"$ref": "#/components/schemas/ImportedReviewIn"}
    assert "ImportedReviewIn" in schemas


async def test_every_operation_declares_its_security(api: Api) -> None:
    schema = await openapi(api)
    schemes = schema["components"]["securitySchemes"]
    assert schemes["session"]["type"] == "apiKey" and schemes["session"]["in"] == "cookie"
    assert schemes["token"] == {
        "type": "http",
        "scheme": "bearer",
        "description": schemes["token"]["description"],
    }
    allowed: list[list[dict[str, list[str]]]] = [
        [],
        [{"session": []}],
        [{"session": []}, {"token": []}],
        [{"taskToken": []}],  # answering a task
        [{"fileSignature": []}],  # a file of a model call's document
    ]
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            security = operation["security"]
            assert security in allowed, (path, method)
            responses = operation["responses"]
            if security:
                assert "401" in responses, (path, method)
            if security == [{"session": []}]:
                assert "403" in responses, (path, method)
            assert "500" in responses or path.endswith("/health"), (path, method)
            assert operation.get("summary"), (path, method)


async def test_bodies_and_answers_are_described(api: Api) -> None:
    schema = await openapi(api)
    components = schema["components"]["schemas"]
    for name in ("LoginRequest", "SessionOut", "Me", "TokenCreated", "DocumentDetails"):
        assert name in components, name
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            for status, response in operation["responses"].items():
                assert response.get("description"), (path, method, status)
    login = schema["paths"][f"{PREFIX}/auth/login"]["post"]
    assert set(login["responses"]) >= {"200", "401", "413", "415", "422", "429", "500"}
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            if "requestBody" in operation:
                assert "413" in operation["responses"], (path, method)
    assert login["requestBody"]["content"]["application/json"]


def test_only_the_users_are_answered_without_what_is_null(api: Api) -> None:
    """Every other answer has all its fields."""
    sparse = {
        (method, context.path_format)
        for context in iter_route_contexts(api.app.routes)
        if isinstance(route := context.original_route, APIRoute)
        and (
            route.response_model_exclude_none
            or route.response_model_exclude_unset
            or route.response_model_exclude_defaults
            or route.response_model_exclude
            or route.response_model_include
        )
        for method in sorted(context.methods or ())
    }
    assert sparse == SPARSE


async def test_refusals_are_described(api: Api) -> None:
    """Every protected change may be refused (a `read` token, no CSRF header): 403. A task's
    token answers its task only."""
    schema = await openapi(api)
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            if operation["security"] not in ([], [{"taskToken": []}]) and method != "get":
                assert "403" in operation["responses"], (path, method)
    me = schema["paths"][f"{PREFIX}/auth/tokens"]["get"]
    assert "403" in me["responses"]  # session only


async def test_request_bodies_have_examples(api: Api) -> None:
    schema = await openapi(api)
    components = schema["components"]["schemas"]
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            content = operation.get("requestBody", {}).get("content", {})
            if "application/json" in content:
                body = content["application/json"]["schema"]
                # An optional body (deleting a user) is any of the model or nothing.
                ref = body.get("$ref") or next(
                    item["$ref"] for item in body.get("anyOf", []) if "$ref" in item
                )
                name = ref.rsplit("/", 1)[-1]
                assert components[name].get("examples"), (path, method, name)


def test_examples_are_valid_bodies() -> None:
    modules = [
        importlib.import_module(f"{schemas.__name__}.{name}")
        for _, name, _ in pkgutil.iter_modules(schemas.__path__)
    ]
    models = {
        model
        for module in modules
        for model in vars(module).values()
        if isinstance(model, type) and issubclass(model, BaseModel) and model is not BaseModel
    }
    for model in models:
        extra = model.model_config.get("json_schema_extra")
        examples = extra.get("examples", []) if isinstance(extra, dict) else []
        assert isinstance(examples, list), model
        for example in examples:
            model.model_validate(example)


async def test_no_secrets_in_the_contract(api: Api) -> None:
    """Examples are placeholders; nothing of the test configuration leaks into the document."""
    text = json.dumps(await openapi(api))
    for secret in (PASSWORD, SECRET_KEY):
        assert secret not in text
    assert not re.search(r"lekto_[A-Za-z0-9_-]{20,}", text)
    assert "BEGIN" not in text and "PRIVATE" not in text
    assert (
        "password"
        not in json.dumps(
            [
                example
                for item in json.loads(text)["paths"].values()
                for operation in item.values()
                for response in operation["responses"].values()
                for content in response.get("content", {}).values()
                for example in [content.get("example")]
                if example
            ]
        ).lower()
    )


async def test_a_field_value_has_one_form_in_every_request(api: Api) -> None:
    """A change, an upload's metadata, a bulk action and the tool `documents_update` take a
    field value in the same form: any JSON, described once."""
    schemas = (await openapi(api))["components"]["schemas"]
    expected = TypeAdapter(FieldValueIn).json_schema()["description"]

    def value_of(fields: dict[str, Any]) -> dict[str, Any]:
        members = fields.get("anyOf", [fields])
        member = next(member for member in members if "additionalProperties" in member)
        form: dict[str, Any] = member["additionalProperties"]
        return form

    forms = [
        value_of(schemas["DocumentPatch"]["properties"]["fields"]),
        value_of(schemas["ImportedMetadataIn"]["properties"]["fields"]),
        schemas["BulkActionIn"]["properties"]["value"]["anyOf"][0],
        value_of(ChangesIn.model_json_schema()["properties"]["fields"]),
    ]
    assert [form["description"] for form in forms] == [expected] * 4
    assert "anyOf" not in schemas["BulkActionIn"]["properties"]["value"]["anyOf"][0]


async def test_a_reason_of_a_rule_or_webhook_has_one_form_in_every_answer(api: Api) -> None:
    """Why Lekto switched a rule or a webhook off, why a chain of rules stopped and why a
    document was skipped: a reason with its code, without an English text beside it."""
    schemas = (await openapi(api))["components"]["schemas"]
    reason = {"$ref": "#/components/schemas/ReasonOut"}
    disabled = {
        name: schema["properties"]["disabled_reason"]
        for name, schema in schemas.items()
        if "disabled_reason" in schema.get("properties", {})
    }
    assert {"RuleOut", "WebhookOut", "MailRuleOut", "FolderRuleOut"} <= set(disabled)
    for name, form in disabled.items():
        assert form["anyOf"] == [reason, {"type": "null"}], name
    assert schemas["ArrivalStepOut"]["properties"]["problem"]["anyOf"] == [
        reason,
        {"type": "null"},
    ]
    assert schemas["SkippedOut"]["properties"]["reason"]["$ref"] == reason["$ref"]
    gone = {"disabled_reasons", "problem_reason"}
    assert [
        name for name, schema in schemas.items() if gone & set(schema.get("properties", {}))
    ] == []
