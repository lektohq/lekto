"""Which tools there are, what each may do, and who sees it.

Every tool has a class: a `read` tool only reads, a `write` tool changes, but nothing a person
could not undo (no moving or reprocessing; the client links to the web UI for those), a `delete`
tool lays a document in the trash, from which a person restores it until its time is up
(deleting for good is left to the web UI); the class gives the annotations, `delete` is marked
destructive, so the client may ask first or leave it out. Every tool names the rights it needs (the
right of its area, and for a tool for admins an admin right, for one of a role its right;
`.knowledge/plans/token-rights.md`):
a token sees the tools its rights open, a session every tool its user may use. The list of tools
is filtered per caller, and a call of a tool the caller does not see is refused with the reason
(`Visibility`).

A name is `<domain>_<verb>`: one of `DOMAINS`, then one of `VERBS`, separated by an underscore.

Why it is built so: `.knowledge/architecture/lekto-reasons-inbound.md`.
"""

import functools
import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, ListToolsResult, TextContent, ToolAnnotations
from starlette.requests import Request

from lekto.adapters.inbound.mcp.names import similar_names
from lekto.adapters.inbound.schemas import refuse_nul
from lekto.core.domain.errors import DomainError, SearchUnavailableError
from lekto.core.domain.rights import ADMIN_RIGHTS, READ_RIGHTS, ROLE_RIGHTS, TokenRight, holds
from lekto.core.services.auth import Principal

DOMAINS = (
    "documents",
    "document_types",
    "inbox",
    "facts",
    "contacts",
    "fields",
    "tags",
    "identifiers",
    "proposals",
    "rules",
    "expected",
    "lenses",
    "spaces",
    "system",
    "trash",
)
VERBS = (
    "search",
    "list",
    "facets",
    "get",
    "text",
    "page",
    "log",
    "dry_run",
    "update",
    "retry",
    "confirm",
    "mark_seen",
    "decide",
    "find",
    "open",
    "status",
    "delete",
    "restore",
    "resubmit",
    "hide",
    "keep",
    "propose",
)
MAX_NAME = 40
"""Characters of a name at most."""


class ToolClass(StrEnum):
    READ = "read"
    WRITE = "write"
    DELETE = "delete"


def split_name(name: str) -> tuple[str, str] | None:
    """Domain and verb of a tool name; None if it is not one of each."""
    for domain in DOMAINS:
        verb = name.removeprefix(domain + "_")
        if verb != name and verb in VERBS:
            return domain, verb
    return None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    tool_class: ToolClass
    # What the caller's token must carry; an admin right needs an admin, a right of a role a
    # user who holds it.
    needs: frozenset[TokenRight]
    # What a call with `dry_run: true` needs instead (a try only reads); none: the tool has no
    # such call.
    dry_run_needs: frozenset[TokenRight] | None = None
    idempotent: bool = False
    parameters: frozenset[str] = frozenset()  # the arguments it takes (`_parameters`)

    def __post_init__(self) -> None:
        if len(self.name) > MAX_NAME or split_name(self.name) is None:
            raise ValueError(f"tool name {self.name!r} is not <domain>_<verb>")

    @property
    def annotations(self) -> ToolAnnotations:
        if self.tool_class is ToolClass.READ:
            return ToolAnnotations(read_only_hint=True, open_world_hint=False)
        return ToolAnnotations(
            read_only_hint=False,
            destructive_hint=self.tool_class is ToolClass.DELETE,
            idempotent_hint=self.idempotent,
            open_world_hint=False,
        )

    def refusal(self, principal: Principal | None, arguments: object = None) -> str | None:
        """Why `principal` may not use the tool, called with `arguments`; None if they may."""
        if principal is None:
            return "authentication is required"
        needs = self.needs
        if (
            self.dry_run_needs is not None
            and isinstance(arguments, Mapping)
            and arguments.get("dry_run") is True
        ):
            needs = self.dry_run_needs
        for right in sorted(needs):
            if principal.may(right):
                continue
            if right.for_admins and not principal.user.is_active_admin:
                return "only admins may use this tool"
            if right.for_roles and not holds(principal.user.held, right):
                return f"this needs the right {right.value}, which a role gives"
            rights = principal.rights or frozenset()
            if (
                self.tool_class is not ToolClass.READ
                and needs is self.needs
                and rights <= READ_RIGHTS | HELD_RIGHTS
            ):
                return "this API token may only read"
            return f"this API token lacks the right {right.value}"
        return None

    def unknown(self, arguments: object) -> str | None:
        """Why `arguments` do not fit: one the tool does not take, with a name it may have
        meant; None if they fit."""
        if not isinstance(arguments, Mapping):
            return None
        for name in arguments:
            if name in self.parameters:
                continue
            alike = similar_names(str(name), sorted(self.parameters))
            hint = (
                f"did you mean {', '.join(repr(item) for item in alike)}?"
                if alike
                else f"it takes {', '.join(sorted(self.parameters)) or 'none'}"
            )
            return f"unknown argument {str(name)!r}; {hint}"
        return None


HELD_RIGHTS = ADMIN_RIGHTS | ROLE_RIGHTS
"""What a user holds beyond the areas; a token with only these and read rights only reads."""


def _needs(right: TokenRight, admin: TokenRight | None = None) -> frozenset[TokenRight]:
    return frozenset({right} if admin is None else {right, admin})


type Tool = Callable[..., Awaitable[Any]]


class Tools:
    """Adds tools to the server with their class, and puts them into `specs` (which
    `Visibility` reads)."""

    def __init__(self, server: MCPServer, specs: dict[str, ToolSpec]) -> None:
        self._server = server
        self._specs = specs

    def read(
        self, name: str, description: str, *, needs: TokenRight, admin: TokenRight | None = None
    ) -> Callable[[Tool], Tool]:
        """A tool that reads, for a caller with `needs` (and `admin`, an admin right or one of a
        role)."""
        spec = ToolSpec(name, ToolClass.READ, _needs(needs, admin))
        return self._add(spec, description)

    def write(
        self,
        name: str,
        description: str,
        *,
        needs: TokenRight,
        idempotent: bool,
        admin: TokenRight | None = None,
        dry_run_needs: TokenRight | None = None,
    ) -> Callable[[Tool], Tool]:
        """A tool that changes, for a caller with `needs` (and `admin`, an admin right or one of
        a role); with `dry_run_needs`, a call with `dry_run: true` needs that right instead."""
        spec = ToolSpec(
            name,
            ToolClass.WRITE,
            _needs(needs, admin),
            None if dry_run_needs is None else _needs(dry_run_needs),
            idempotent,
        )
        return self._add(spec, description)

    def delete(self, name: str, description: str, *, needs: TokenRight) -> Callable[[Tool], Tool]:
        """A tool that lays a document in the trash, for a caller with `needs`. Once there, a
        second call changes nothing more: idempotent."""
        spec = ToolSpec(name, ToolClass.DELETE, frozenset({needs}), idempotent=True)
        return self._add(spec, description)

    def _add(self, spec: ToolSpec, description: str) -> Callable[[Tool], Tool]:
        def add(tool: Tool) -> Tool:
            self._server.tool(
                name=spec.name,
                description=description,
                annotations=spec.annotations,
                # What a tool returns is its text (`output.compact`), without an output schema.
                structured_output=False,
            )(_guarded(tool))
            self._specs[spec.name] = replace(spec, parameters=_parameters(tool))
            return tool

        return add


def _parameters(tool: Tool) -> frozenset[str]:
    """The arguments `tool` takes: its parameters but the context the SDK passes in."""
    return frozenset(
        name
        for name, parameter in inspect.signature(tool).parameters.items()
        if parameter.annotation is not Context and name != "ctx"
    )


def _guarded(tool: Tool) -> Tool:
    """Turn the core's errors into the tool's error text; refuse a NUL in a text of the
    arguments, as a REST body does (`refuse_nul`)."""

    @functools.wraps(tool)
    async def run(*args: Any, **kwargs: Any) -> Any:
        try:
            refuse_nul(kwargs)
        except ValueError as error:
            raise ToolError(str(error)) from None
        try:
            return await tool(*args, **kwargs)
        except SearchUnavailableError:
            raise ToolError("search is not available") from None
        except DomainError as error:
            raise ToolError(str(error)) from None

    return run


def principal_of(ctx: Context) -> Principal:
    """The caller, put there by the bearer check in front of the server."""
    principal = _principal(ctx.request_context.request)
    if principal is None:
        raise ToolError("authentication is required")
    return principal


def _principal(request: object) -> Principal | None:
    principal = getattr(getattr(request, "state", None), "principal", None)
    if not isinstance(request, Request) or not isinstance(principal, Principal):
        return None
    return principal


class Visibility:
    """Middleware: lists the tools the caller may use, and refuses a call of any other, one
    without a spec as an unknown tool. The list is slimmer than the schemas pydantic writes
    (`_slim`); the SDK checks arguments against the schemas as they were registered."""

    def __init__(self, specs: Mapping[str, ToolSpec]) -> None:
        self._specs = specs

    async def __call__(
        self, ctx: ServerRequestContext[Any, Any], call_next: CallNext
    ) -> HandlerResult:
        principal = _principal(ctx.request)
        if ctx.method == "tools/call":
            params = ctx.params or {}
            name = str(params.get("name"))
            spec = self._specs.get(name)
            if spec is None:
                # In the words the server answers a name it lacks.
                refusal: str | None = f"Unknown tool: {name}"
            else:
                arguments = params.get("arguments")
                refusal = spec.refusal(principal, arguments)
                if refusal is None:
                    refusal = spec.unknown(arguments)
            if refusal is not None:
                text = TextContent(type="text", text=refusal)
                return CallToolResult(content=[text], is_error=True)
            return await call_next(ctx)
        result = await call_next(ctx)
        if ctx.method != "tools/list":
            return result
        # The chain hands the list on as the dictionary that goes out (its cache scope is
        # `private`: per caller); the model only in case that changes.
        if isinstance(result, ListToolsResult):
            result = result.model_dump(mode="json", by_alias=True, exclude_none=True)
        if isinstance(result, dict) and isinstance(result.get("tools"), list):
            listed: list[dict[str, Any]] = result["tools"]
            tools = [_slim(tool) for tool in listed if self._sees(tool.get("name"), principal)]
            return {**result, "tools": tools}
        return result

    def _sees(self, name: object, principal: Principal | None) -> bool:
        spec = self._specs.get(name) if isinstance(name, str) else None
        if spec is None:
            return False
        # A tool whose try only reads is listed for a caller who may try it.
        return spec.refusal(principal) is None or spec.refusal(principal, {"dry_run": True}) is None


_NULL = {"type": "null"}


def _slim(value: Any) -> Any:
    """`value` without the titles (the key `title` where it is text, a schema's, not a parameter
    named so: in `properties` that is a schema), the docstrings of enums, and null beside the
    type of a parameter whose default is null (the server takes null all the same). A parameter
    where null means something (`documents_update` removes a value) has no default and keeps
    it."""
    if isinstance(value, list):
        return [_slim(item) for item in value]
    if not isinstance(value, dict):
        return value
    slim = {
        key: _slim(item)
        for key, item in value.items()
        if not (key == "title" and isinstance(item, str))
    }
    definitions = slim.get("$defs")
    if isinstance(definitions, dict):
        # Enums without their docstring.
        slim["$defs"] = {
            name: {key: item for key, item in definition.items() if key != "description"}
            if isinstance(definition, dict) and "enum" in definition
            else definition
            for name, definition in definitions.items()
        }
    choices = slim.get("anyOf")
    if "default" in slim and slim["default"] is None and isinstance(choices, list):
        others = [choice for choice in choices if choice != _NULL]
        if len(others) == 1 < len(choices):
            rest = {key: item for key, item in slim.items() if key not in ("anyOf", "default")}
            return {**rest, **others[0]}
    return slim
