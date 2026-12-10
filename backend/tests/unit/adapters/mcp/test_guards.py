"""Guards of the tools as a whole (`.knowledge/decisions/2026-11-01-mcp.md`): their names, the
budget of their definitions, and their documentation.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import json
import re
from pathlib import Path

from lekto.adapters.inbound.mcp.registry import MAX_NAME, split_name
from tests.unit.adapters.mcp.support import listed_tools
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


async def test_every_name_is_a_domain_and_a_verb(api: Api, scene: Scene) -> None:
    for tool in await listed_tools(api, scene.headers["admin"]):
        assert split_name(tool["name"]) is not None, tool["name"]
        assert len(tool["name"]) <= MAX_NAME, tool["name"]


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
