"""What breaks a client between two OpenAPI documents of Lekto (`web/api-history`,
`.knowledge/decisions/2026-12-03-client-compatibility.md`): the guard does not forbid a break,
it names it. Each break is a key (`"field removed: Document.title"`) that
`web/api-history/breaks.json` must list for the API version that brings it.

A break, for a client that speaks the older API:

- an operation, a parameter, a media type of a request body or a component it used is gone;
- a field is gone, or the type of a field, a parameter, a request body or a component changed
  (texts, examples, defaults, enumerations and bounds aside);
- what it sends needs more: a new required parameter, a field of a request that became required,
  a value of an enumeration in a request that is gone (wherever it stands: in a list, a union, a
  nested field);
- what it reads gives less: a field of a response that is no longer always there, a header of
  a response that is gone or changed its type;
- an operation answers its success or a redirect (2xx, 3xx) in another shape, or no longer with
  that status.

A webhook turns this round: its consumer reads what Lekto sends (the headers and the body) as a
client reads a response, and Lekto reads what it answers as a server reads a request. A break,
for a consumer of the older API:

- a webhook, a header or a media type of the body it read is gone, or its type changed;
- what it reads gives less: a header, the body or a field of it no longer always there;
- what it answers needs more: a status or a media type Lekto no longer takes, a field of the
  answer that became required, a value of an enumeration in it that is gone.

Additions are no breaks: new operations, webhooks, parameters, headers, media types, fields,
values. Bounds (lengths, numbers) are not compared.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`.
"""

from collections.abc import Iterator
from typing import Any

from tests.api_shape import TEXTS, shape

SCHEMAS = "#/components/schemas/"
_ASIDE = TEXTS | {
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
    found |= set(_webhooks(old, new))
    found |= set(_schemas(old, new))
    return sorted(found)


# --- operations ---------------------------------------------------------------------------------


def _ops(document: dict[str, Any], section: str = "paths") -> dict[str, dict[str, Any]]:
    """The operations of the `paths` (or the `webhooks`) by method and path (or name)."""
    return {
        f"{method.upper()} {path}": operation
        for path, item in document.get(section, {}).items()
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
        yield from _parameters("parameter", name, operation, now, sent=True)
        yield from _body("body", name, operation, now, sent=True)
        answers = _success(now)
        for status, (body, headers) in _success(operation).items():
            answer = answers.get(status)
            if answer is None or answer[0] != body:
                yield f"response changed: {name} {status}"
                continue
            for header, outline in headers.items():
                if header not in answer[1]:
                    yield f"response header removed: {name} {status} {header}"
                elif answer[1][header] != outline:
                    yield f"response header changed: {name} {status} {header}"


def _parameters(
    kind: str, name: str, old: dict[str, Any], new: dict[str, Any], *, sent: bool
) -> Iterator[str]:
    """The breaks of the parameters of the operation or webhook `name`: what a client sends
    (`sent`) or a consumer reads."""
    was, now = _params(name, old), _params(name, new)
    for key, item in was.items():
        if key not in now:
            yield f"{kind} removed: {key}"
            continue
        yield from _compare(
            kind, key, item.get("schema", {}), now[key].get("schema", {}), sent=sent, read=not sent
        )
    required = {key for key, item in was.items() if item.get("required") and key in now}
    required_now = {key for key, item in now.items() if item.get("required")}
    yield from _demands(kind, required, required_now, sent=sent)


def _params(name: str, operation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The parameters of the operation or webhook `name` by how a break names them."""
    return {
        f"{name} {item.get('in')}:{item.get('name')}": item
        for item in operation.get("parameters", [])
    }


def _body(
    kind: str, name: str, old: dict[str, Any], new: dict[str, Any], *, sent: bool
) -> Iterator[str]:
    """The breaks of the body of the operation or webhook `name`, as `_parameters`."""
    was, now = old.get("requestBody", {}), new.get("requestBody", {})
    required, required_now = ({name} if body.get("required") else set() for body in (was, now))
    yield from _demands(kind, required, required_now, sent=sent)
    yield from _media(kind, name, was, now, sent=sent)


def _media(
    kind: str, name: str, old: dict[str, Any], new: dict[str, Any], *, sent: bool
) -> Iterator[str]:
    """The breaks of a body or an answer by its media types."""
    now = _content(new)
    for media, schema in _content(old).items():
        where = f"{name} {media}"
        if media not in now:
            yield f"{kind} removed: {where}"
            continue
        yield from _compare(kind, where, schema, now[media], sent=sent, read=not sent)


def _demands(kind: str, required: set[str], required_now: set[str], *, sent: bool) -> Iterator[str]:
    """What is sent needs more (`required`), what is read gives less (`optional`)."""
    if sent:
        yield from (f"{kind} required: {name}" for name in required_now - required)
    else:
        yield from (f"{kind} optional: {name}" for name in required - required_now)


def _content(message: dict[str, Any]) -> dict[str, Any]:
    """The schema of a request body or an answer by media type."""
    return {media: body.get("schema", {}) for media, body in message.get("content", {}).items()}


def _success(operation: dict[str, Any]) -> dict[str, tuple[Any, dict[str, Any]]]:
    """The shape of each successful answer and redirect (2xx, 3xx) by status: its media types
    with the outline of their schemas (a component by its name), and its headers by name with
    their outlines."""
    return {
        status: (
            {
                media: _outline(body.get("schema", {}))
                for media, body in answer.get("content", {}).items()
            },
            {header: _outline(item) for header, item in answer.get("headers", {}).items()},
        )
        for status, answer in operation.get("responses", {}).items()
        if str(status)[:1] in ("2", "3")
    }


# --- webhooks -----------------------------------------------------------------------------------


def _webhooks(old: dict[str, Any], new: dict[str, Any]) -> Iterator[str]:
    """The breaks of the webhooks: what Lekto sends (headers, body) compared as a response, what
    their consumers answer as a request body."""
    before, after = _ops(old, "webhooks"), _ops(new, "webhooks")
    for name, hook in before.items():
        now = after.get(name)
        if now is None:
            yield f"webhook removed: {name}"
            continue
        yield from _parameters("webhook parameter", name, hook, now, sent=False)
        yield from _body("webhook body", name, hook, now, sent=False)
        answers = now.get("responses", {})
        for status, answer in hook.get("responses", {}).items():
            if status not in answers:
                yield f"webhook answer removed: {name} {status}"
                continue
            yield from _media(
                "webhook answer", f"{name} {status}", answer, answers[status], sent=True
            )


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
        yield from _compare("schema", name, schema, now, sent=name in sent, read=name in read)


def _compare(kind: str, name: str, old: Any, new: Any, *, sent: bool, read: bool) -> Iterator[str]:
    """The breaks from `old` to `new`, the schemas of a component, a parameter or a request body
    (`kind`) called `name`: its own type (an object's apart from its fields), its fields, and
    what a client sends (`sent`: values of enumerations, required fields) or reads (`read`:
    fields no longer always there)."""
    if _outline(_bare(old)) != _outline(_bare(new)):
        yield f"{kind} changed: {name}"
    if sent:
        yield from (f"value removed: {name}{lost}" for lost in _lost_values(old, new))
    fields, fields_now = old.get("properties", {}), new.get("properties", {})
    for field, item in fields.items():
        if field not in fields_now:
            yield f"field removed: {name}.{field}"
        elif _outline(item) != _outline(fields_now[field]):
            yield f"field changed: {name}.{field}"
    required = {f"{name}.{field}" for field in old.get("required", [])}
    required_now = {f"{name}.{field}" for field in new.get("required", [])}
    if sent:
        yield from _demands("field", required, required_now, sent=True)
    if read:
        gone = {f"{name}.{field}" for field in fields.keys() - fields_now.keys()}
        yield from _demands("field", required - gone, required_now, sent=False)


def _bare(schema: dict[str, Any]) -> dict[str, Any]:
    """`schema` without its fields: what is left of an object, all of anything else (a list, an
    enumeration, a union, a reference)."""
    return {key: item for key, item in schema.items() if key not in ("properties", "required")}


def _uses(document: dict[str, Any]) -> tuple[set[str], set[str]]:
    """The components a client sends (in requests, reached through references) and those it
    reads (responses, and what Lekto sends to webhooks)."""
    schemas = document.get("components", {}).get("schemas", {})
    sent: set[str] = set()
    read: set[str] = set()
    for operation in _ops(document).values():
        sent |= _refs(operation.get("requestBody", {})) | _refs(operation.get("parameters", []))
        read |= _refs(operation.get("responses", {}))
    for operation in _ops(document, "webhooks").values():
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


def _outline(value: Any) -> Any:
    """`value` as far as its type goes: without texts, examples, defaults, enumerations and
    bounds."""
    return shape(value, _ASIDE)


def _lost_values(old: Any, new: Any) -> list[str]:
    """The values of the enumerations in `old` that `new` no longer has at the same place, as
    `place=value`: the place is the path of fields to the enumeration (`.kind`, empty for `old`
    itself). A place where `new` has no enumeration lost nothing."""
    kept: dict[str, set[str]] = {}
    for place, value in _enums(new):
        kept.setdefault(place, set()).add(value)
    return sorted(
        f"{place}={value}"
        for place, value in set(_enums(old))
        if place in kept and value not in kept[place]
    )


def _enums(value: Any, place: str = "") -> Iterator[tuple[str, str]]:
    """The values of the enumerations in a schema with their places: also in lists, unions and
    nested fields, not behind a reference."""
    if isinstance(value, list):
        for item in value:
            yield from _enums(item, place)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "enum":
                yield from ((place, str(each)) for each in item)
            elif key == "properties":
                for field, schema in item.items():
                    yield from _enums(schema, f"{place}.{field}")
            elif key not in _ASIDE:
                yield from _enums(item, place)
