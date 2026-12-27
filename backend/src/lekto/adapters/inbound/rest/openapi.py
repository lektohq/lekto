"""The OpenAPI document of the API: FastAPI's, with what its routes cannot say. Models read by a
route itself, the stream of events, facts of the core that clients read from the document (`x-…`),
and what every operation answers besides its own."""

from collections.abc import Callable, Collection, Mapping
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import BaseModel

from lekto import __version__
from lekto.adapters.inbound.rest import external, outgoing, problems
from lekto.adapters.inbound.rest.auth import (
    FILE_SIGNATURE,
    RIGHT_KEY,
    SECURITY,
    SECURITY_SCHEMES,
    SESSION,
    SESSION_ONLY,
    TASK_TOKEN,
    authenticate,
    dependency_calls,
)
from lekto.adapters.inbound.rest.paths import MCP_PATH, PREFIX
from lekto.adapters.inbound.rest.schemas.account import OidcFailure
from lekto.adapters.inbound.rest.schemas.documents import ImportedMetadataIn
from lekto.adapters.inbound.rest.schemas.events import EventMessage
from lekto.adapters.inbound.rest.schemas.external import TaskAnswer
from lekto.adapters.inbound.rest.schemas.mailboxes import MailSignInFailure
from lekto.core.domain.bulk import MAX_DOCUMENTS
from lekto.core.domain.classification import CheckField
from lekto.core.domain.condition_tree import MAX_DEPTH
from lekto.core.domain.fields import SORTABLE_TYPES
from lekto.core.domain.folder_rules import OPERATORS as FOLDER_OPERATORS
from lekto.core.domain.identifiers import catalog as identifier_kinds
from lekto.core.domain.lenses import DUE_SOON
from lekto.core.domain.mail_rules import OPERATORS as MAIL_OPERATORS
from lekto.core.domain.mail_traits import MAX_KEYWORD, MAX_MAIL_TEXT
from lekto.core.domain.names import LEGAL_FORMS
from lekto.core.domain.reasons import Action, Thing
from lekto.core.domain.reasons import catalog as reasons_catalog
from lekto.core.domain.rights import ADMIN_RIGHTS, ROLE_RIGHTS, TokenRight
from lekto.core.domain.rules import MAX_PATTERN
from lekto.core.domain.text_match import MAX_STARS


def _named(rights: frozenset[TokenRight]) -> str:
    """The names of `rights`, in the order of the core."""
    return ", ".join(f"`{right.value}`" for right in TokenRight if right in rights)


DESCRIPTION = f"""\
Lekto is a headless document management system; this API is the only way in.

Errors are problem details (RFC 9457, `application/problem+json`).

Authentication: a session cookie from `POST /auth/login` (web UI; changing requests also send
the header `X-CSRF-Token`) or a personal API token as `Authorization: Bearer lekto_…`. Every
endpoint needs one of them (401 without), except health, the sign-in endpoints (`POST
/auth/login` and, below `/auth/oidc`, information, start and callback) and the answer to a task
(`/external/tasks/{{id}}/result`, with the task's own token).

An API token carries rights: the read and write right of each area (`documents`,
`master_data`, `rules`, `spaces`, `webhooks`, `lenses`, `push`, `system`), `documents:upload`,
`documents:count` (the numbers alone).

Beyond the areas, a role gives its users rights, and an admin holds them all:
{_named(ROLE_RIGHTS)}. What only an admin may is split into rights for an admin's token:
{_named(ADMIN_RIGHTS)}. A token takes only those its user holds when it is created, and they
count only while the user still holds them (403 `right_missing`, `admins_only`). They work
together with the right of the area: changing a contact takes `manage:contacts` and
`master_data:write`.

Each operation names the right of its area as `x-right` (`any`: every token; `session`: no
token), and in its description the right of a role or of an admin it needs beside it; without
them a token gets 403 (`token_lacks_right`). The presets `read`, `read_write` and `upload` give
a token the rights it had as a scope (`POST /auth/tokens`).

A session is needed, and a token gets 403, for the own account (profile, password, sessions,
TOTP, API tokens, provider links) and, for admins, for creating a user with a password or the
role admin, resetting a user's sign-in, deleting and restoring a user, and making, changing and
deleting a role. Documents and spaces the caller may
not see are "not found" (404), the same as ones that do not exist.

The same services are available to AI clients over MCP (Streamable HTTP, stateless) at
`{MCP_PATH}`, with the same API tokens as bearer; it is not part of this OpenAPI document.
Tools are named `<area>_<verb>` (such as `documents_search` or `inbox_confirm`); each needs the
right of its area, a tool for admins also an admin right, one for a role the right the role
gives. `tools/list` names the tools the
caller may use.
"""


EVENT_ITEM = {
    "type": "object",
    "required": ["event", "id", "data"],
    "properties": {
        "event": {"type": "string", "description": "The event type, as in `data.type`."},
        "id": {"type": "string", "description": "The event id, as in `data.id`."},
        "data": {
            "type": "string",
            "contentMediaType": "application/json",
            "contentSchema": {"$ref": "#/components/schemas/EventMessage"},
        },
    },
}

MODELS: tuple[type[BaseModel], ...] = (
    EventMessage,
    TaskAnswer,  # read by the route itself (an invalid answer uses the token up)
    ImportedMetadataIn,  # the JSON of `metadata` of `POST /documents` (its `contentSchema`)
    problems.Problem,
)
"""Models no route takes or answers as such."""

UNUSED = ("HTTPValidationError", "ValidationError")
"""FastAPI's schemas for validation errors, which are problems here."""


def _operators(taken: Mapping[Any, Collection[Any]]) -> dict[str, list[str]]:
    return {field.value: sorted(op.value for op in ops) for field, ops in taken.items()}


EXTENSIONS: dict[str, Callable[[], object]] = {
    # The reasons' codes with their parameters and how each is written (`ReasonOut`).
    "x-reasons": reasons_catalog,
    # The actions a reason of the kind `action` names, for clients to word.
    "x-actions": lambda: sorted(action.value for action in Action),
    # The nouns a reason of the kind `thing` names, for clients to word.
    "x-things": lambda: sorted(thing.value for thing in Thing),
    # The `error` a failed sign-in at the identity provider puts in the address of the web UI.
    "x-oidc-errors": lambda: sorted(OidcFailure),
    # Likewise for a sign-in at the provider of a mailbox.
    "x-mail-sign-in-errors": lambda: sorted(MailSignInFailure),
    # The names of a document's fields in checks and rule reports; `field:<id>` besides.
    "x-check-fields": lambda: sorted(CheckField),
    # The kinds of identifiers and whose they are (clients offer them by these).
    "x-identifier-kinds": identifier_kinds,
    # The legal forms a name is compared without (clients leave them out of initials).
    "x-legal-forms": lambda: sorted(LEGAL_FORMS),
    # The data types of the fields a list sorts by (clients offer a sort by these).
    "x-sortable-field-types": lambda: sorted(kind.value for kind in SORTABLE_TYPES),
    # The operators each field of a mail or a file takes in a condition.
    "x-mail-operators": lambda: _operators(MAIL_OPERATORS),
    "x-folder-operators": lambda: _operators(FOLDER_OPERATORS),
    # The limits no field of a schema can say, by name (clients check their forms by them).
    "x-limits": lambda: {
        "pattern_stars": MAX_STARS,  # `*` in one level of a pattern of paths
        "regex_length": MAX_PATTERN,  # characters of a condition's regular expression
        "condition_depth": MAX_DEPTH,  # groups of conditions in one another
        "mail_text_length": MAX_MAIL_TEXT,  # characters a mail's text is compared with
        "keyword_length": MAX_KEYWORD,  # characters of a mail's keyword
        "bulk_documents": MAX_DOCUMENTS,  # documents of one action on many
        "due_soon_days": DUE_SOON.days,  # before its deadline a document is due soon
    },
}
"""What the core knows and clients read from the document instead of keeping it themselves."""


def extend(app: FastAPI) -> None:
    """Complete the OpenAPI document of `app`."""
    original = app.openapi

    def document() -> dict[str, Any]:
        schema = original()
        # The version of the API is `info.version`; Lekto's release stands beside it.
        schema["info"]["x-lekto-version"] = __version__
        outgoing.delivered(schema)
        _add_models(schema.setdefault("components", {}).setdefault("schemas", {}))
        _describe_stream(schema)
        schema["components"]["securitySchemes"] = SECURITY_SCHEMES
        schema.update((name, value()) for name, value in EXTENSIONS.items())
        _complete_operations(app, schema)
        return schema

    app.openapi = document  # type: ignore[method-assign]


def _add_models(components: dict[str, Any]) -> None:
    for model in MODELS:
        described = model.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, definition in described.pop("$defs", {}).items():
            components.setdefault(name, definition)
        components.setdefault(model.__name__, described)
    for unused in UNUSED:
        components.pop(unused, None)


def _describe_stream(schema: dict[str, Any]) -> None:
    """The stream of events: a string for OpenAPI 3.1 tools, `itemSchema` (OpenAPI 3.2) per
    event, whose `data` is the JSON of an EventMessage."""
    content = schema["paths"][f"{PREFIX}/events"]["get"]["responses"]["200"]["content"]
    content["text/event-stream"] = {
        "schema": {"type": "string", "description": "Server-sent events"},
        "itemSchema": EVENT_ITEM,
        "example": content["text/event-stream"]["example"],
    }


def _complete_operations(app: FastAPI, schema: dict[str, Any]) -> None:
    """Of every operation: who may call it, and the refusals that come before its route."""
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        security = security_of(route)
        for method in context.methods or ():
            operation = schema["paths"][context.path_format][method.lower()]
            operation["security"] = security
            responses = operation["responses"]
            if "requestBody" in operation and "413" not in responses:
                responses["413"] = problems.problem_responses(413)[413]
            # A `read` token or a missing CSRF header is refused on every change; a token
            # wherever a session is needed.
            refusable = security == SESSION_ONLY or (security == SECURITY and method != "GET")
            if refusable and "403" not in responses:
                responses["403"] = problems.problem_responses(403)[403]


def security_of(route: APIRoute) -> list[dict[str, list[str]]]:
    """Public (none), session only, session or token, or a task's token: a session by the
    route's mark (`auth.MarkedRoute`), the rest by its dependencies."""
    if (route.openapi_extra or {}).get(RIGHT_KEY) == SESSION:
        return SESSION_ONLY
    calls = set(dependency_calls(route.dependant))
    if external.task_token in calls:
        return TASK_TOKEN
    if external.file_link in calls:
        return FILE_SIGNATURE
    return SECURITY if authenticate in calls else []
