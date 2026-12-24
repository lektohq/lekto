"""Guards of the tools as a whole (`.knowledge/decisions/2026-11-01-mcp.md`): their names, the
budget of their definitions, and their documentation.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from mcp_types import CallToolResult

from lekto.adapters.inbound.mcp.registry import DOMAINS, VERBS, Visibility, split_name
from lekto.adapters.inbound.mcp.server import build_server
from tests.unit.adapters.mcp.support import call, error, listed_tools
from tests.unit.adapters.rest.support import Api, Scene

BUDGET = 20_000
"""Characters of all tool definitions as a client receives them (about 5,000 tokens). Write
descriptions short and put what all tools share into the instructions before raising it."""

PAGE = Path(__file__).parents[5] / "docs" / "connect" / "mcp.md"
_SECTION = re.compile(r"^## Tools\n(.*?)(?=^## )", re.MULTILINE | re.DOTALL)
_ROW = re.compile(r"^\| `([a-z_]+)` \| ((?:read|write|delete)(?:, admins)?) \| ", re.MULTILINE)


async def test_the_definitions_stay_within_their_budget(api: Api, scene: Scene) -> None:
    tools = await listed_tools(api, scene.headers["admin"])
    size = len(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))
    assert size <= BUDGET, f"the tool definitions take {size} characters, the budget is {BUDGET}"
    for tool in tools:
        assert "outputSchema" not in tool, tool["name"]
        assert "title" not in tool["inputSchema"], tool["name"]


async def test_every_tool_of_the_server_has_its_spec() -> None:
    """The tools added to the server are exactly those `Visibility` knows: each passed its
    name and its rights through `ToolSpec`, and none is added past `Tools`."""
    services = SimpleNamespace(trash=SimpleNamespace(kept=timedelta(days=30)))
    context = SimpleNamespace(ui_url=None, text_max=1000, services=services)
    server = build_server(context)  # type: ignore[arg-type]
    (visibility,) = [part for part in server.middleware if isinstance(part, Visibility)]
    added = {tool.name for tool in await server.list_tools()}
    assert len(added) > 20, sorted(added)
    assert added == set(visibility._specs)
    named = [parts for name in added if (parts := split_name(name)) is not None]
    assert {domain for domain, _ in named} == set(DOMAINS)
    assert {verb for _, verb in named} == set(VERBS)


async def test_a_call_of_a_tool_without_its_spec_is_unknown(api: Api, scene: Scene) -> None:
    """`Visibility` answers a tool it has no spec of as the server answers a name it lacks,
    without calling it."""
    answered = error(await call(api, scene.headers["admin"], "documents_frobnicate"))
    assert answered == "Unknown tool: documents_frobnicate"

    async def run(_: object) -> CallToolResult:
        raise AssertionError("the tool ran")

    ctx: Any = SimpleNamespace(
        method="tools/call", params={"name": "raw_tool", "arguments": {}}, request=None
    )
    result = await Visibility({})(ctx, run)
    assert isinstance(result, CallToolResult)
    assert error(result) == "Unknown tool: raw_tool"


async def test_every_tool_is_documented_with_its_class(api: Api, scene: Scene) -> None:
    """docs/connect/mcp.md, section Tools: one row per tool with its class, read, write or
    delete, and ", admins" for one only admins see."""
    tools = await listed_tools(api, scene.headers["admin"])
    for_all = {tool["name"] for tool in await listed_tools(api, scene.headers["owner"])}
    expected = {
        tool["name"]: _class(tool["annotations"]) + ("" if tool["name"] in for_all else ", admins")
        for tool in tools
    }
    section = _SECTION.search(PAGE.read_text(encoding="utf-8"))
    assert section is not None, f"{PAGE} has no section Tools"
    documented = dict(_ROW.findall(section.group(1)))
    assert documented == expected


def _class(annotations: dict[str, bool]) -> str:
    if annotations.get("readOnlyHint"):
        return "read"
    return "delete" if annotations.get("destructiveHint") else "write"
