"""What breaks a client between two OpenAPI documents of Lekto (`web/api-history`,
`.knowledge/decisions/2026-12-03-client-compatibility.md`): the guard does not forbid a break, it
names it, so that pylekto gets a variant for it. Each break is a key (`"field removed: Document.
title"`) that `web/api-history/breaks.json` must list for the API version that brings it.

A break, for a client that speaks the older API:

- an operation, a parameter or a component it used is gone;
- a field is gone, or its type changed (texts, examples, defaults, enumerations and bounds aside);
- what it sends needs more: a new required parameter, a field of a request that became required,
  a value of an enumeration in a request that is gone;
- what it reads gives less: a field of a response that is no longer always there;
- an operation answers its success in another shape.

Additions are no breaks: new operations, parameters, fields, values. Bounds (lengths, numbers)
are not compared. What Lekto sends to a webhook counts as a response (its consumer reads it).
"""

from collections.abc import Iterator
from typing import Any

SCHEMAS = "#/components/schemas/"
_TEXTS = frozenset({"description", "summary", "example", "examples", "title"})
_ASIDE = _TEXTS | {
    "enum",
    "default",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "pattern",
}
_METHODS = ("get", "put", "post", "delete", "patch")


def breaks(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """The breaks from `old` to `new`, sorted."""
    found: set[str] = set()
    found |= set(_operations(old, new))
    found |= set(_schemas(old, new))
    return sorted(found)


# --- operations ---------------------------------------------------------------------------------


def _ops(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        f"{method.upper()} {path}": operation
        for path, item in document.get("paths", {}).items()
        for method, operation in item.items()
        if method in _METHODS
    }


def _operations(old: dict[str, Any], new: dict[str, Any]) -> Iterator[str]:
    before, after = _ops(old), _ops(new)
    for name, operation in before.items():
        now = after.get(name)
        if now is None:
            yield f"operation removed: {name}"
            continue
        was = {_param(item): item for item in operation.get("parameters", [])}
        is_ = {_param(item): item for item in now.get("parameters", [])}
        for key in was.keys() - is_.keys():
            yield f"parameter removed: {name} {key}"
        for key, item in is_.items():
            if item.get("required") and not was.get(key, {}).get("required"):
                yield f"parameter required: {name} {key}"
        if _body_required(now) and not _body_required(operation):
            yield f"body required: {name}"
        answers = _success(now)
        for status, shape in _success(operation).items():
            if answers.get(status) != shape:
                yield f"response changed: {name} {status}"


def _param(item: dict[str, Any]) -> str:
    return f"{item.get('in')}:{item.get('name')}"


def _body_required(operation: dict[str, Any]) -> bool:
    return bool(operation.get("requestBody", {}).get("required"))


def _success(operation: dict[str, Any]) -> dict[str, Any]:
    """The shape of each successful answer (2xx) by status: its media types and the outline of
    their schemas (a component by its name)."""
    return {
        status: {
            media: _outline(body.get("schema", {}))
            for media, body in answer.get("content", {}).items()
        }
        for status, answer in operation.get("responses", {}).items()
        if str(status).startswith("2")
    }


# --- components ---------------------------------------------------------------------------------


def _schemas(old: dict[str, Any], new: dict[str, Any]) -> Iterator[str]:
    before = old.get("components", {}).get("schemas", {})
    after = new.get("components", {}).get("schemas", {})
    sent, read = _uses(old)
    for name, schema in before.items():
        now = after.get(name)
        if now is None:
            yield f"schema removed: {name}"
            continue
        if name in sent:
            yield from (f"value removed: {name}={value}" for value in _lost_values(schema, now))
        fields, fields_now = schema.get("properties", {}), now.get("properties", {})
        required, required_now = set(schema.get("required", [])), set(now.get("required", []))
        for field, item in fields.items():
            if field not in fields_now:
                yield f"field removed: {name}.{field}"
                continue
            if _outline(item) != _outline(fields_now[field]):
                yield f"field changed: {name}.{field}"
            if name in sent:
                for value in _lost_values(item, fields_now[field]):
                    yield f"value removed: {name}.{field}={value}"
            if name in read and field in required and field not in required_now:
                yield f"field optional: {name}.{field}"
        if name in sent:
            for field in required_now - required:
                yield f"field required: {name}.{field}"


def _uses(document: dict[str, Any]) -> tuple[set[str], set[str]]:
    """The components a client sends (in requests, reached through references) and those it
    reads (responses, and what Lekto sends to webhooks)."""
    schemas = document.get("components", {}).get("schemas", {})
    sent: set[str] = set()
    read: set[str] = set()
    for operation in _ops(document).values():
        sent |= _refs(operation.get("requestBody", {})) | _refs(operation.get("parameters", []))
        read |= _refs(operation.get("responses", {}))
    for item in document.get("webhooks", {}).values():
        for method, operation in item.items():
            if method in _METHODS:
                read |= _refs(operation.get("requestBody", {}))
                sent |= _refs(operation.get("responses", {}))
    return _closure(sent, schemas), _closure(read, schemas)


def _refs(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = set()
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str) and item.startswith(SCHEMAS):
                found.add(item.removeprefix(SCHEMAS))
            else:
                found |= _refs(item)
        return found
    if isinstance(value, list):
        return set().union(*(_refs(item) for item in value)) if value else set()
    return set()


def _closure(names: set[str], schemas: dict[str, Any]) -> set[str]:
    found, todo = set(), list(names)
    while todo:
        name = todo.pop()
        if name in found:
            continue
        found.add(name)
        todo += _refs(schemas.get(name, {})) - found
    return found


def _outline(value: Any, *, names: bool = False) -> Any:
    """`value` as far as its type goes: without texts, examples, defaults, enumerations and
    bounds; the keys of `properties` are names of fields, kept all."""
    if isinstance(value, dict):
        return {
            key: _outline(item, names=key == "properties" and not names)
            for key, item in value.items()
            if names or key not in _ASIDE
        }
    if isinstance(value, list):
        return [_outline(item) for item in value]
    return value


def _lost_values(old: Any, new: Any) -> list[str]:
    """The values of an enumeration in `old` that `new` no longer has (none without one)."""
    if not isinstance(old, dict) or not isinstance(new, dict) or "enum" not in old:
        return []
    kept = set(map(str, new.get("enum", [])))
    return sorted(str(value) for value in old["enum"] if str(value) not in kept)
