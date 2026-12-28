"""Parity of MCP with the REST API (`.knowledge/decisions/2026-11-01-mcp.md`):
every endpoint is served by a tool or left out for a reason. A new endpoint fails this test until
someone decides which."""

import json
from datetime import timedelta
from enum import StrEnum
from types import SimpleNamespace

from mcp.server.mcpserver import MCPServer

from lekto.adapters.inbound.mcp.registry import Tools, ToolSpec
from lekto.adapters.inbound.mcp.tools import add_tools
from lekto.adapters.inbound.rest import PREFIX
from tests.unit.adapters.mcp.support import listed_tools
from tests.unit.adapters.rest.support import Api, Scene
from tests.unit.test_openapi import CHECKED_IN


class Excluded(StrEnum):
    ACCOUNT = "one's own account and signing in"
    MANAGING = (
        "managing Lekto: users and roles, spaces, webhooks, lenses, mailboxes, intake folders and "
        "their rules, pipeline runs, training, index, the settings"
    )
    MASTER_DATA = "master data is only read"
    RULES = "rules are only read; made, changed and applied in the web UI"
    UPLOAD = "no uploads"
    WEB_UI = "cannot be undone or changes many at once: the client links to the web UI"
    TRASH = (
        "deleting for good, and the documents held because their file lies in the trash, are "
        "left to the web UI"
    )
    RELATIONS = "relations are set in the web UI: a document's text could relate it unnoticed"
    VLM = "sending pages to a VLM is a person's decision"
    BROWSER = "for the browser: event streams, files, page layout, references in addresses"
    INTERNALS = "raw internals of the processing: the calls of the language model"
    NOT_FOR_CLIENTS = "health checks, the versions and the callbacks of external tasks"
    KINDS = "the tools name the kinds of facts and check them, with similar ones on a typo"
    PRESETS = "setup shared as YAML: exported, previewed and imported by a person"


ACCOUNT, MANAGING, MASTER_DATA = Excluded.ACCOUNT, Excluded.MANAGING, Excluded.MASTER_DATA
RULES, WEB_UI, BROWSER = Excluded.RULES, Excluded.WEB_UI, Excluded.BROWSER

ENDPOINTS: dict[str, str | Excluded] = {
    # auth
    "POST /auth/login": ACCOUNT,
    "GET /auth/oidc": ACCOUNT,
    "GET /auth/oidc/login": ACCOUNT,
    "GET /auth/oidc/callback": ACCOUNT,
    "POST /auth/logout": ACCOUNT,
    "GET /auth/me": ACCOUNT,
    "GET /auth/me/profile": ACCOUNT,
    "PATCH /auth/me/profile": ACCOUNT,
    "PUT /auth/me/preferences": ACCOUNT,
    "POST /auth/password": ACCOUNT,
    "DELETE /auth/sessions": ACCOUNT,
    "POST /auth/totp": ACCOUNT,
    "POST /auth/totp/confirm": ACCOUNT,
    "POST /auth/totp/disable": ACCOUNT,
    "POST /auth/totp/recovery-codes": ACCOUNT,
    "GET /auth/tokens": ACCOUNT,
    "POST /auth/tokens": ACCOUNT,
    # notifications on one's own devices: a browser subscribes itself
    "GET /push": BROWSER,
    "GET /push/devices": ACCOUNT,
    "POST /push/devices": BROWSER,
    "DELETE /push/devices/{id}": ACCOUNT,
    "POST /push/devices/{id}/test": ACCOUNT,
    "GET /push/preferences": ACCOUNT,
    "PUT /push/preferences": ACCOUNT,
    "DELETE /auth/tokens/{id}": ACCOUNT,
    "POST /auth/oidc/link": ACCOUNT,
    "DELETE /auth/oidc/link": ACCOUNT,
    # automation, classifier, jobs, pipeline, search: the page "System"
    "GET /automation": "system_status",
    "GET /automation/signals": "system_status",
    "GET /automation/holders": MANAGING,
    "GET /automation/holders/cases": MANAGING,
    "GET /classifier": "system_status",
    "GET /classifier/models": MANAGING,
    "POST /classifier/train": MANAGING,
    "GET /jobs/summary": "system_status",
    "GET /jobs": "system_status",
    "GET /jobs/durations": "system_status",
    "POST /jobs/{id}/retry": MANAGING,
    "GET /pipeline": "system_status",
    "POST /pipeline/reparse": MANAGING,
    "POST /pipeline/relate": MANAGING,
    "POST /pipeline/render-pages": MANAGING,
    "POST /pipeline/read-facts": MANAGING,
    "GET /search/status": "system_status",
    "POST /search/reindex": MANAGING,
    "POST /search/check": MANAGING,
    # documents
    "POST /documents": Excluded.UPLOAD,
    "GET /documents": "documents_list",
    "GET /documents/order": "documents_list",
    "GET /documents/count": "documents_list",
    "GET /documents/facets": "documents_list",
    "GET /documents/sums": "documents_list",
    "POST /documents/search": "documents_search",
    "POST /documents/search/warm": BROWSER,
    "POST /documents/{id}/search-places": BROWSER,
    "GET /documents/stream": BROWSER,
    "POST /documents/bulk": WEB_UI,
    "GET /documents/bulk/{id}": WEB_UI,
    "GET /documents/{id}": "documents_get",
    "PATCH /documents/{id}": "documents_update",
    "DELETE /documents/{id}": "documents_delete",
    "GET /documents/trash": "trash_list",
    "GET /documents/trash/count": "trash_list",
    "DELETE /documents/trash/{id}": Excluded.TRASH,
    "POST /documents/{id}/restore": "documents_restore",
    "POST /documents/{id}/accept": Excluded.TRASH,
    "POST /documents/{id}/discard": Excluded.TRASH,
    "POST /documents/{id}/move": WEB_UI,
    "POST /documents/{id}/reprocess": WEB_UI,
    "POST /documents/{id}/versions": Excluded.UPLOAD,
    "POST /documents/{id}/edit": Excluded.UPLOAD,
    "POST /documents/{id}/edit/pages": Excluded.UPLOAD,
    "POST /documents/{id}/retry": "documents_retry",
    "GET /documents/{id}/resubmission": "documents_get",
    "PUT /documents/{id}/resubmission": "documents_resubmit",
    "DELETE /documents/{id}/resubmission": "documents_resubmit",
    "POST /documents/{id}/resubmission/later": "documents_resubmit",
    "GET /documents/{id}/retention": "documents_get",
    "PUT /documents/{id}/retention": "documents_keep",
    "DELETE /documents/{id}/retention": "documents_keep",
    "PUT /documents/{id}/hidden": "documents_hide",
    "DELETE /documents/{id}/hidden": "documents_hide",
    "POST /documents/{id}/vision": Excluded.VLM,
    "POST /documents/{id}/dry-run": "documents_update",
    "GET /documents/{id}/text": "documents_text",
    "GET /documents/{id}/pages/{number}": "documents_page",
    "GET /documents/{id}/log": "documents_log",
    "GET /documents/{id}/facts": "documents_get",
    "GET /documents/{id}/reading": "documents_get",
    "GET /documents/{id}/review": "documents_get",
    "GET /documents/{id}/original": BROWSER,
    "GET /documents/{id}/versions/{number}/original": BROWSER,
    "GET /documents/{id}/archive": BROWSER,
    "GET /documents/{id}/preview": BROWSER,
    "GET /documents/{id}/structure": BROWSER,
    "GET /documents/{id}/files": BROWSER,
    "GET /documents/{id}/places/{kind}/{ref}": BROWSER,
    "GET /documents/{id}/exchanges/{node}": Excluded.INTERNALS,
    "POST /documents/{id}/facts/decisions": "facts_decide",
    "POST /documents/{id}/confirm": "inbox_confirm",
    "PUT /documents/{id}/seen": "inbox_mark_seen",
    "DELETE /documents/{id}/seen": "inbox_mark_seen",
    "GET /documents/{id}/relations": "documents_get",
    "GET /documents/{id}/series": "documents_get",
    "GET /documents/{id}/origin": "documents_get",
    "POST /documents/{id}/relations": Excluded.RELATIONS,
    "DELETE /documents/{id}/relations/{other_id}": Excluded.RELATIONS,
    "GET /events": BROWSER,
    "GET /expected": "expected_list",
    # inbox
    "GET /inbox": "inbox_list",
    "GET /inbox/order": "inbox_list",
    "GET /inbox/summary": "inbox_list",
    "POST /inbox/seen": WEB_UI,
    # identifiers
    "GET /identifiers/open": "identifiers_open",
    "POST /identifiers/open/search": "identifiers_open",
    "GET /identifiers/open/summary": "identifiers_open",
    "GET /identifiers/open/{kind}/{ref}": "identifiers_open",
    "POST /identifiers/open/decisions": MASTER_DATA,
    "POST /identifiers/open/recommended": MASTER_DATA,
    "POST /documents/conditions": BROWSER,
    "GET /documents/conditions/{ref}": BROWSER,
    "POST /identifiers/refs": BROWSER,
    "GET /identifiers/refs/{kind}/{ref}": BROWSER,
    "GET /identifiers/places/{kind}/{ref}": "identifiers_find",
    "GET /fact-kinds": Excluded.KINDS,
    # proposals
    "GET /proposals": "proposals_list",
    "GET /proposals/{id}": "proposals_list",
    "POST /proposals": "documents_propose",
    "POST /proposals/{id}/reject": MASTER_DATA,
    # master data
    "GET /contacts": "contacts_list",
    "POST /contacts": MASTER_DATA,
    "GET /contacts/{id}": "contacts_get",
    "PATCH /contacts/{id}": MASTER_DATA,
    "DELETE /contacts/{id}": MASTER_DATA,
    "POST /contacts/logos/fetch": MASTER_DATA,
    "POST /contacts/{id}/identifiers": MASTER_DATA,
    "GET /contacts/{id}/logo": BROWSER,
    "PUT /contacts/{id}/logo": MASTER_DATA,
    "DELETE /contacts/{id}/logo": MASTER_DATA,
    "POST /contacts/{id}/logo/fetch": MASTER_DATA,
    "GET /document-types": "document_types_list",
    "POST /document-types": MASTER_DATA,
    "GET /document-types/{id}": "document_types_list",
    "PATCH /document-types/{id}": MASTER_DATA,
    "DELETE /document-types/{id}": MASTER_DATA,
    "PUT /document-types/{id}/fields": MASTER_DATA,
    "POST /document-types/{id}/retention-outlook": MASTER_DATA,
    "GET /tags": "tags_list",
    "POST /tags": MASTER_DATA,
    "GET /tags/{id}": "tags_list",
    "PATCH /tags/{id}": MASTER_DATA,
    "DELETE /tags/{id}": MASTER_DATA,
    "POST /tags/{id}/retention-outlook": MASTER_DATA,
    "GET /fields": "fields_list",
    "POST /fields": MASTER_DATA,
    "GET /fields/{id}": "fields_list",
    "PATCH /fields/{id}": MASTER_DATA,
    "GET /fields/{id}/values": MANAGING,
    "GET /fields/{id}/computed": MANAGING,
    "GET /fields/{id}/documents/count": MASTER_DATA,
    "DELETE /fields/{id}": MASTER_DATA,
    "POST /fields/{id}/recompute": MASTER_DATA,
    "POST /fields/{id}/switch-preview": MASTER_DATA,
    # rules
    "GET /rules": "rules_list",
    "POST /rules": RULES,
    "GET /rules/dates": RULES,
    "POST /rules/dates/sample": RULES,
    "GET /rules/{id}": "rules_get",
    "PUT /rules/{id}": RULES,
    "PATCH /rules/{id}": RULES,
    "DELETE /rules/{id}": RULES,
    "GET /rules/{id}/versions": "rules_get",
    "GET /rules/{id}/versions/{number}": "rules_get",
    "POST /rules/{id}/apply/preview": RULES,
    "GET /rules/{id}/apply/hits/{document_id}": RULES,
    "POST /rules/{id}/apply": RULES,
    "GET /rule-applications/{id}": RULES,
    "POST /templates/preview": RULES,
    # lenses, mailboxes, intake folders, spaces, users, webhooks
    "GET /lenses": "lenses_list",
    "POST /lenses": MANAGING,
    "PUT /lenses/order": MANAGING,
    "GET /lenses/{id}": "lenses_list",
    "PATCH /lenses/{id}": MANAGING,
    "DELETE /lenses/{id}": MANAGING,
    "GET /configuration": MANAGING,
    "GET /mailboxes": MANAGING,
    "POST /mailboxes": MANAGING,
    "POST /mailboxes/test": MANAGING,
    "GET /mailboxes/oauth": MANAGING,
    "GET /mailboxes/oauth/callback": MANAGING,
    "GET /mailboxes/{id}": MANAGING,
    "PATCH /mailboxes/{id}": MANAGING,
    "DELETE /mailboxes/{id}": MANAGING,
    "POST /mailboxes/{id}/fetch": MANAGING,
    "POST /mailboxes/{id}/oauth/sign-in": MANAGING,
    "GET /mailboxes/{id}/mails": MANAGING,
    "GET /mailboxes/{id}/mails/summary": MANAGING,
    "GET /mail-rules": MANAGING,
    "POST /mail-rules": MANAGING,
    "POST /mail-rules/dry-run": MANAGING,
    "GET /mail-rules/{id}": MANAGING,
    "PATCH /mail-rules/{id}": MANAGING,
    "DELETE /mail-rules/{id}": MANAGING,
    "GET /intake-folders": MANAGING,
    "POST /intake-folders": MANAGING,
    "POST /intake-folders/check": MANAGING,
    "GET /intake-folders/{id}": MANAGING,
    "PATCH /intake-folders/{id}": MANAGING,
    "DELETE /intake-folders/{id}": MANAGING,
    "POST /intake-folders/{id}/scan": MANAGING,
    "GET /intake-folders/{id}/files": MANAGING,
    "GET /intake-folders/{id}/files/summary": MANAGING,
    "GET /intake-spaces": MANAGING,
    "GET /folder-rules": MANAGING,
    "POST /folder-rules": MANAGING,
    "POST /folder-rules/dry-run": MANAGING,
    "GET /folder-rules/{id}": MANAGING,
    "PATCH /folder-rules/{id}": MANAGING,
    "DELETE /folder-rules/{id}": MANAGING,
    "GET /spaces": "spaces_list",
    "POST /spaces": MANAGING,
    "GET /spaces/{id}": "spaces_list",
    "PATCH /spaces/{id}": MANAGING,
    "DELETE /spaces/{id}": MANAGING,
    "PUT /spaces/{id}/members/{user_id}": MANAGING,
    "DELETE /spaces/{id}/members/{user_id}": MANAGING,
    "GET /users": MANAGING,
    "POST /users": MANAGING,
    "GET /users/{id}": MANAGING,
    "PATCH /users/{id}": MANAGING,
    "DELETE /users/{id}": MANAGING,
    "GET /users/{id}/profile": MANAGING,
    "PATCH /users/{id}/profile": MANAGING,
    "POST /users/{id}/password": MANAGING,
    "DELETE /users/{id}/totp": MANAGING,
    "DELETE /users/{id}/oidc": MANAGING,
    "GET /users/{id}/removal": MANAGING,
    "POST /users/{id}/restore": MANAGING,
    "GET /roles": MANAGING,
    "POST /roles": MANAGING,
    "GET /roles/{id}": MANAGING,
    "PATCH /roles/{id}": MANAGING,
    "DELETE /roles/{id}": MANAGING,
    "GET /webhooks": MANAGING,
    "POST /webhooks": MANAGING,
    "GET /webhooks/{id}": MANAGING,
    "PATCH /webhooks/{id}": MANAGING,
    "DELETE /webhooks/{id}": MANAGING,
    "POST /webhooks/{id}/secret": MANAGING,
    "DELETE /webhooks/{id}/secret": MANAGING,
    "GET /webhooks/{id}/deliveries": MANAGING,
    "GET /webhooks/{id}/deliveries/summary": MANAGING,
    "POST /webhooks/{id}/test": MANAGING,
    # presets
    "GET /presets": Excluded.PRESETS,
    "POST /presets/preview": Excluded.PRESETS,
    "POST /presets/import": Excluded.PRESETS,
    "GET /document-types/{id}/export": Excluded.PRESETS,
    "GET /tags/{id}/export": Excluded.PRESETS,
    "GET /fields/{id}/export": Excluded.PRESETS,
    "GET /rules/{id}/export": Excluded.PRESETS,
    "GET /webhooks/{id}/export": Excluded.PRESETS,
    "GET /lenses/{id}/export": Excluded.PRESETS,
    # not for clients
    "GET /health": Excluded.NOT_FOR_CLIENTS,
    "GET /version": Excluded.NOT_FOR_CLIENTS,
    "POST /external/tasks/{id}/result": Excluded.NOT_FOR_CLIENTS,
    "GET /external/tasks/{id}/files/{name}": Excluded.NOT_FOR_CLIENTS,
}
"""Every endpoint of the REST API (`web/openapi.json`): the MCP tool that does what it does, or
why no tool does it."""


def endpoints() -> set[str]:
    paths = json.loads(CHECKED_IN.read_text(encoding="utf-8"))["paths"]
    return {
        f"{method.upper()} {path.removeprefix(PREFIX)}"
        for path, operations in paths.items()
        for method in operations
        if method in {"get", "post", "put", "patch", "delete"}
    }


def test_every_endpoint_is_decided() -> None:
    known, decided = endpoints(), set(ENDPOINTS)
    assert decided == known, (
        f"not decided: {sorted(known - decided)}; gone: {sorted(decided - known)}"
    )


async def test_the_tools_named_are_those_of_the_server(api: Api, scene: Scene) -> None:
    tools = {tool["name"] for tool in await listed_tools(api, scene.headers["admin"])}
    served = {
        target
        for target in ENDPOINTS.values()
        if isinstance(target, str) and not isinstance(target, Excluded)
    }
    assert served <= tools, f"no such tool: {sorted(served - tools)}"
    assert tools <= served, f"a tool without an endpoint: {sorted(tools - served)}"


COUNT_ONLY = "no tool only for numbers: the tool lists, and a list needs `documents:read`"
COUNTS = {
    "GET /documents/count": COUNT_ONLY,
    "GET /inbox/summary": COUNT_ONLY,
    "GET /documents/trash/count": COUNT_ONLY,
}
"""The routes that need `documents:count`, the right to count only, and the tool beside them,
which needs `documents:read`."""

TRIES = {"POST /documents/{id}/dry-run"}
"""The routes that try a change: the tool needs for a `dry_run` call what the route needs."""


def specs() -> dict[str, ToolSpec]:
    found: dict[str, ToolSpec] = {}
    services = SimpleNamespace(trash=SimpleNamespace(kept=timedelta(days=30)))
    context = SimpleNamespace(text_max=1000, services=services)
    add_tools(Tools(MCPServer("parity"), found), context)  # type: ignore[arg-type]
    return found


def test_a_tool_needs_the_right_of_the_route_it_serves() -> None:
    tools = specs()
    paths = json.loads(CHECKED_IN.read_text(encoding="utf-8"))["paths"]
    differ: dict[str, tuple[object, tuple[str, ...]]] = {}
    for path, operations in paths.items():
        for method, operation in operations.items():
            key = f"{method.upper()} {path.removeprefix(PREFIX)}"
            tool = ENDPOINTS.get(key)
            if not isinstance(tool, str) or isinstance(tool, Excluded):
                continue
            spec = tools[tool]
            needs = spec.dry_run_needs if key in TRIES else spec.needs
            assert needs is not None, key
            rights = tuple(sorted(right.value for right in needs))
            if operation.get("x-right") not in rights:
                differ[key] = (operation.get("x-right"), rights)
    assert differ == {key: ("documents:count", ("documents:read",)) for key in COUNTS}
    assert all(COUNTS.values())
