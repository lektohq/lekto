"""The MCP endpoint, with the SDK's own client: tokens, tools, and that the rights of the REST
API hold here too.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import base64
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx2
import pytest
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import ImageContent, Tool

from lekto.adapters.inbound.limits import MAX_SELECTED
from lekto.adapters.inbound.mcp.names import OTHER_SPACE
from lekto.adapters.inbound.mcp.server import instructions
from lekto.adapters.inbound.mcp.tools.trash import span
from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.schemas import MAX_POSITION
from lekto.core.domain.classification import FieldCheck, checks_to_json
from lekto.core.domain.document_facts import DocumentFact, FactOrigin
from lekto.core.domain.documents import DocumentChanges, RuleReview
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.identity import TokenScope
from lekto.core.domain.ids import DocumentId, RuleId, SpaceId, new_id, short_id
from lekto.core.domain.master_data import Assignment, DocumentType, TagScope
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reasons import written
from lekto.core.domain.retention import Retention, RetentionOrigin
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import SpaceRole
from lekto.core.services.objects import page_key, text_key
from lekto.core.services.pipeline import MetadataResult
from tests import builders
from tests.api import auth, bearer, serving
from tests.builders import SAMPLES, settings_of
from tests.unit.adapters.mcp.support import TEXT, call, connected, data, error, running
from tests.unit.adapters.rest.support import (
    Api,
    Scene,
    api_with,
    indexed_scene,
    post,
    unique_pdf,
    upload,
)

# --- the endpoint -------------------------------------------------------------------------------


READS = {
    "documents_search",
    "documents_list",
    "documents_get",
    "documents_text",
    "documents_page",
    "documents_log",
    "inbox_list",
    "contacts_list",
    "contacts_get",
    "document_types_list",
    "fields_list",
    "tags_list",
    "lenses_list",
    "spaces_list",
    "identifiers_find",
    "rules_list",
    "rules_get",
    "system_status",
    "expected_list",
    "trash_list",
    "proposals_list",
}
WRITES = {
    "documents_update",
    "documents_retry",
    "documents_resubmit",
    "documents_hide",
    "documents_keep",
    "documents_restore",
    "inbox_confirm",
    "inbox_mark_seen",
    "facts_decide",
    "documents_propose",
}
DELETES = {"documents_delete"}


async def tools_of(api: Api, headers: dict[str, str]) -> dict[str, Tool]:
    async with connected(api, headers) as client:
        return {tool.name: tool for tool in (await client.list_tools()).tools}


async def test_an_argument_a_tool_does_not_take_is_refused_with_what_it_may_mean(
    api: Api, scene: Scene
) -> None:
    """A name the model guesses or mistypes is refused, with the names it may mean."""
    headers = scene.headers["owner"]
    for tool in sorted(READS | WRITES | DELETES):
        refused = await call(api, headers, tool, nonsense=1)
        assert "unknown argument 'nonsense'" in error(refused), tool
    listed = await call(api, headers, "documents_list", contakt="Stadtwerke")
    assert "unknown argument 'contakt'; did you mean 'contact'?" in error(listed)
    updated = await call(api, headers, "documents_update", id="x", titel="Neu")
    assert "did you mean 'title'?" in error(updated)
    assert not (await call(api, headers, "documents_list", lane="green")).is_error


async def test_the_server_lists_its_tools_with_their_class(api: Api, scene: Scene) -> None:
    by_name = await tools_of(api, scene.headers["owner"])
    assert set(by_name) == READS | WRITES | DELETES
    read_only = {
        name: tool.annotations is not None and tool.annotations.read_only_hint
        for name, tool in by_name.items()
    }
    assert read_only == {name: name in READS for name in by_name}
    destructive = {
        name: tool.annotations is not None and tool.annotations.destructive_hint is True
        for name, tool in by_name.items()
    }
    assert destructive == {name: name in DELETES for name in by_name}
    kept = span(api.services.trash.kept)
    assert f"restored for {kept}" in (by_name["documents_delete"].description or "")
    assert all(tool.output_schema is None for tool in by_name.values())
    assert "follow" in (by_name["documents_text"].description or "")  # the warning about the text


async def test_a_read_token_sees_and_calls_no_tool_that_changes(api: Api, scene: Scene) -> None:
    """Apart from `documents_update`, which it may call to try a change (`dry_run`)."""
    headers = scene.headers["read_token"]
    assert set(await tools_of(api, headers)) == READS | {"documents_update"}
    refused = await call(api, headers, "documents_update", id=scene.green, title="X")
    assert error(refused) == "this API token may only read"
    refused = await call(api, headers, "documents_update", id=scene.green, title="X", dry_run=False)
    assert error(refused) == "this API token may only read"


async def test_a_read_token_tries_a_change_without_storing_it(api: Api, scene: Scene) -> None:
    headers = scene.headers["read_token"]
    tried = data(
        await call(api, headers, "documents_update", id=scene.green, title="Probe", dry_run=True)
    )
    assert tried["dry_run"] is True and tried["set"] == {"title": "Probe"}
    stored = data(await call(api, headers, "documents_get", id=scene.green))
    assert stored["title"] != "Probe"


def test_the_instructions_name_the_link_to_a_selection() -> None:
    """Decision 9: the documents an assistant means, in one link the web UI shows as a list."""
    said = instructions("https://lekto.example.org/ui")
    assert "https://lekto.example.org/ui/documents?ids=<id>,<id>" in said
    assert f"up to {MAX_SELECTED}" in said  # the limit `GET /documents?ids=` takes


def test_the_instructions_name_the_link_into_the_web_ui() -> None:
    assert "https://lekto.example.org/ui/documents/<id>" in instructions(
        "https://lekto.example.org/ui"
    )
    assert "by its title" in instructions(None)
    assert "{" not in instructions(None)


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
async def test_both_spellings_of_the_path_work(api: Api, scene: Scene, path: str) -> None:
    response = await api.client.post(
        f"{PREFIX}{path}",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={
            **scene.headers["owner"],
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer lekto_nonsense"},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer "},
    ],
)
async def test_without_a_valid_token_the_answer_is_401(api: Api, headers: dict[str, str]) -> None:
    response = await api.client.post(
        f"{PREFIX}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={**headers, "Accept": "application/json, text/event-stream"},
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize("actor", ["expired_token", "revoked_token", "deactivated"])
async def test_tokens_that_are_no_longer_good_are_refused(
    api: Api, scene: Scene, actor: str
) -> None:
    response = await api.client.post(
        f"{PREFIX}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={**scene.headers[actor], "Accept": "application/json, text/event-stream"},
    )
    assert response.status_code == 401


async def test_a_session_cookie_does_not_open_the_endpoint(api: Api, scene: Scene) -> None:
    async with api.sign_in(scene.owner) as session:
        response = await session.client.post(
            f"{PREFIX}/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={**session.headers, "Accept": "application/json, text/event-stream"},
        )
    assert response.status_code == 401


async def test_the_endpoint_is_absent_when_switched_off() -> None:
    async with api_with(mcp=False) as api:
        response = await api.client.post(f"{PREFIX}/mcp", json={})
    assert response.status_code == 404


async def test_the_server_works_over_a_real_connection() -> None:
    async with api_with(mcp=True) as api:  # Uvicorn runs its lifespan
        user = await api.user()
        received = await api.services.pipeline.receive(
            Actor(user.id), builders.incoming((SAMPLES / "scan.pdf").read_bytes()), filename="a.pdf"
        )
        await api.drain()
        async with (
            serving(api.app) as base,
            httpx2.AsyncClient(headers=auth(user)) as http,
            Client(streamable_http_client(f"{base}{PREFIX}/mcp", http_client=http)) as mcp,
        ):
            result = await mcp.call_tool("documents_get", {"id": str(received.id)})
    assert data(result)["id"] == short_id(received.id)


# --- reading ------------------------------------------------------------------------------------


async def test_documents_list_is_in_rest_s_order(api: Api, scene: Scene) -> None:
    """Newest first by when they came in, as REST lists them without `sort`, not by arrival."""
    owner = scene.headers["owner"]
    changed = await api.client.patch(
        f"/api/v1/documents/{scene.yellow}",
        json={"created_at": "2020-01-01T00:00:00Z"},
        headers=owner,
    )
    assert changed.status_code == 200, changed.text
    rest = await api.client.get("/api/v1/documents", headers=owner)
    by_rest = [item["id"] for item in rest.json()["items"]]
    listed = data(await call(api, owner, "documents_list"))["items"]
    assert [item["id"] for item in listed] == [short_id(UUID(id)) for id in by_rest]
    assert by_rest[-1] == scene.yellow


async def test_documents_list_lists_by_filters_and_counts_by_groups(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    admin = await api.admin()
    await api.services.master_data.create_field(Actor(admin.id), "Betrag", FieldType.AMOUNT)
    await api.services.master_data.create_field(Actor(admin.id), "Notiz", FieldType.TEXT)
    for id, dated, amount in (
        (scene.green, "2025-03-31", "80.10"),
        (scene.yellow, "2026-01-31", "79.90"),
    ):
        data(
            await call(
                api,
                owner,
                "documents_update",
                id=id,
                document_date=dated,
                fields={"betrag": {"amount": amount, "currency": "EUR"}},
            )
        )

    every = data(await call(api, owner, "documents_list", fields=["Betrag"]))
    assert {item["id"] for item in every["items"]} == shorts(
        scene.green, scene.yellow, scene.processing
    )
    green = next(item for item in every["items"] if {item["id"]} == shorts(scene.green))
    assert green["fields"] == {"Betrag": {"amount": "80.10", "currency": "EUR"}}
    yellow = data(await call(api, owner, "documents_list", lane="yellow"))
    assert {item["id"] for item in yellow["items"]} == shorts(scene.yellow)
    # Every lane of REST's filter, `processing` too (`adapters/inbound/lanes.py`).
    waiting = data(await call(api, owner, "documents_list", lane="processing"))
    assert {item["id"] for item in waiting["items"]} == shorts(scene.processing)
    paged = data(await call(api, owner, "documents_list", limit=2))
    assert len(paged["items"]) == 2 and paged["next_offset"] == 2
    last = data(await call(api, owner, "documents_list", limit=2, offset=2))
    assert len(last["items"]) == 1 and "next_offset" not in last

    by_year = data(await call(api, owner, "documents_list", group_by="year", sum="Betrag"))
    assert by_year == {
        "count": 3,
        "sum": {"EUR": "160.00"},
        "groups": [
            {"key": "2025", "count": 1, "sum": {"EUR": "80.10"}},
            {"key": "2026", "count": 1, "sum": {"EUR": "79.90"}},
            {"count": 1},
        ],
    }
    in_2026 = data(
        await call(api, owner, "documents_list", sum="Betrag", document_date_from="2026-01-01")
    )
    assert in_2026 == {"count": 1, "sum": {"EUR": "79.90"}}
    assert "holds no amount or number" in error(
        await call(api, owner, "documents_list", sum="Notiz")
    )
    assert "no field named" in error(await call(api, owner, "documents_list", sum="Summe"))
    # The stranger counts none of them.
    assert data(await call(api, scene.headers["stranger"], "documents_list", sum="Betrag")) == {
        "count": 0
    }


async def test_documents_list_adds_up_a_number_field_as_the_lens_does(
    api: Api, scene: Scene
) -> None:
    """Without groups and words, as `GET /documents/sums` adds up: exactly, over all of them."""
    owner = scene.headers["owner"]
    admin = await api.admin()
    pages = await api.services.master_data.create_field(Actor(admin.id), "Seiten", FieldType.NUMBER)
    for id, value in ((scene.green, "0.10"), (scene.yellow, "0.20")):
        data(await call(api, owner, "documents_update", id=id, fields={"seiten": value}))

    counted = data(await call(api, owner, "documents_list", sum="Seiten"))
    assert counted == {"count": 3, "sum": "0.30"}
    rest = await api.client.get(
        "/api/v1/documents/sums", params={"sum_field_id": str(pages.id)}, headers=owner
    )
    assert rest.json()["sums"] == [
        {"field_id": str(pages.id), "currency": None, "total": "0.30", "documents": 2}
    ]
    by_year = data(await call(api, owner, "documents_list", group_by="year", sum="Seiten"))
    assert by_year == {"count": 3, "sum": "0.30", "groups": [{"count": 3, "sum": "0.30"}]}


async def test_documents_update_takes_a_number_with_decimals_as_text(
    api: Api, scene: Scene
) -> None:
    """A JSON number with decimals would be rounded: the tool refuses it and names the way; as
    text it is stored exactly, a whole number as it is."""
    owner = scene.headers["owner"]
    admin = await api.admin()
    seiten = await api.services.master_data.create_field(
        Actor(admin.id), "Seiten", FieldType.NUMBER
    )
    exact = "12345678901234567.25"
    for value in (84.2, 84.0, 1e2, 1.00000000000000001):
        refused = error(
            await call(api, owner, "documents_update", id=scene.green, fields={"seiten": value})
        )
        assert 'as text, e.g. "84.20"' in refused
    data(await call(api, owner, "documents_update", id=scene.green, fields={"seiten": exact}))
    data(await call(api, owner, "documents_update", id=scene.yellow, fields={"seiten": 84}))
    rest = await api.client.get(f"/api/v1/documents/{scene.green}", headers=owner)
    assert rest.json()["fields"] == {str(seiten.id): exact}
    rest = await api.client.get(f"/api/v1/documents/{scene.yellow}", headers=owner)
    assert rest.json()["fields"] == {str(seiten.id): "84"}


async def test_documents_list_writes_a_sum_in_plain_notation(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    admin = await api.admin()
    await api.services.master_data.create_field(Actor(admin.id), "Seiten", FieldType.NUMBER)
    data(await call(api, owner, "documents_update", id=scene.green, fields={"seiten": "0.0000001"}))

    counted = data(await call(api, owner, "documents_list", sum="Seiten"))
    assert counted == {"count": 3, "sum": "0.0000001"}


async def test_documents_list_lists_and_counts_the_hits_of_words(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    listed = data(await call(api, owner, "documents_list", query="pdf", lane="green"))
    assert {item["id"] for item in listed["items"]} == shorts(scene.green)
    counted = data(await call(api, owner, "documents_list", query="pdf", group_by="month"))
    assert (counted["count"], counted["hits_only"]) == (3, True)
    reader = data(
        await call(api, scene.headers["reader"], "documents_list", query="pdf", group_by="year")
    )
    assert reader["count"] == 1


async def test_documents_list_takes_the_filters_of_a_lens(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    admin = await api.admin()
    urgent = await api.services.master_data.create_tag(Actor(admin.id), "Dringend")
    await api.services.master_data.create_tag(Actor(admin.id), "Später")
    data(await call(api, owner, "documents_update", id=scene.yellow, tags=["Dringend"]))
    data(await call(api, owner, "documents_update", id=scene.green, tags=["Später"]))
    lens = {"name": "Dringendes", "filter": {"tag_ids": [str(urgent.id)]}}
    await post(api, "/lenses", lens, owner)

    listed = data(await call(api, owner, "documents_list", lens="dringendes"))
    assert {item["id"] for item in listed["items"]} == shorts(scene.yellow)
    # A filter given replaces the lens's own.
    later = data(await call(api, owner, "documents_list", lens="Dringendes", tags=["Später"]))
    assert {item["id"] for item in later["items"]} == shorts(scene.green)
    assert "no lens named" in error(await call(api, owner, "documents_list", lens="Rot"))


async def test_documents_go_by_a_short_id_or_the_whole_one(api: Api, scene: Scene) -> None:
    """The last 8 characters of the id (`.knowledge/decisions/2026-11-01-mcp.md`, decision 8)."""
    owner = scene.headers["owner"]
    (short,) = shorts(scene.green)
    assert data(await call(api, owner, "documents_get", id=short))["id"] == short
    assert data(await call(api, owner, "documents_get", id=scene.green))["id"] == short
    assert data(await call(api, owner, "documents_text", id=short.upper()))["total_length"] > 0
    assert "is no document id" in error(await call(api, owner, "documents_get", id="1234"))
    assert "not found" in error(await call(api, owner, "documents_get", id="00000000"))
    hidden = await call(api, scene.headers["stranger"], "documents_get", id=short)
    assert "not found" in error(hidden)


async def test_documents_get_names_what_the_document_refers_to(api: Api, scene: Scene) -> None:
    master = api.services.master_data
    admin = await api.admin()
    contact = await master.create_contact(Actor(admin.id), "Stadtwerke")
    kind = await master.create_document_type(Actor(admin.id), "Rechnung")
    tag = await master.create_tag(Actor(admin.id), "Strom")
    amount = await master.create_field(Actor(admin.id), "Betrag", FieldType.AMOUNT)

    await api.services.documents.change_metadata(
        Actor(scene.owner.id),
        DocumentId(UUID(scene.green)),
        DocumentChanges(
            contact_id=contact.id,
            document_type_id=kind.id,
            tag_ids=frozenset({tag.id}),
            fields={amount.id: Money(Decimal("84.20"), "EUR")},
        ),
    )
    document = data(await call(api, scene.headers["reader"], "documents_get", id=scene.green))
    assert document["access"] == "read"
    # Master data by name only.
    assert document["contact"] == "Stadtwerke" and document["document_type"] == "Rechnung"
    assert document["tags"] == ["Strom"]
    assert document["fields"] == {"Betrag": {"amount": "84.20", "currency": "EUR"}}
    assert document["lane"] == "green" and document["status"] == "completed"
    # What is empty is left out.
    assert "topic" not in document and "relations" not in document
    assert str(contact.id) not in json.dumps(document) and str(tag.id) not in json.dumps(document)


async def test_documents_get_names_its_relations_one_may_read(api: Api, scene: Scene) -> None:
    """Read only: the reader does not read the yellow document, so not the relation."""
    green, yellow = DocumentId(UUID(scene.green)), DocumentId(UUID(scene.yellow))
    await api.services.relations.relate(Actor(scene.owner.id), green, yellow)
    wanted = {"id": scene.green, "include": ["relations"]}
    owner = data(await call(api, scene.headers["owner"], "documents_get", **wanted))
    (relation,) = owner["relations"]
    assert relation["id"] == shorts(scene.yellow).pop() and "suggested" not in relation
    assert relation["direction"] in ("refers_to", "referred_by")
    reader = data(await call(api, scene.headers["reader"], "documents_get", **wanted))
    assert "relations" not in reader
    # Only when asked for.
    plain = data(await call(api, scene.headers["owner"], "documents_get", id=scene.green))
    assert "relations" not in plain
    changed = data(
        await call(api, scene.headers["owner"], "documents_update", id=scene.green, title="Neu")
    )
    assert changed["set"] == {"title": "Neu"}  # what changed, not the whole document


async def test_documents_get_names_no_series_where_there_is_none(api: Api, scene: Scene) -> None:
    wanted = {"id": scene.green, "include": ["series"]}
    document = data(await call(api, scene.headers["owner"], "documents_get", **wanted))
    assert "series" not in document


async def test_documents_get_tells_what_is_open_and_how_it_was_read(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    wanted = ["review", "reading", "facts"]
    yellow = data(await call(api, owner, "documents_get", id=scene.yellow, include=wanted))
    (judge,) = yellow["open"]
    assert judge["node"] == "judge" and judge["reason"] == "new contact"
    green = data(await call(api, owner, "documents_get", id=scene.green, include=wanted))
    assert "open" not in green and "poorly_read" not in green


async def test_documents_page_gives_the_image_of_a_page(api: Api, scene: Scene) -> None:
    document = DocumentId(UUID(scene.green))
    await api.container.object_store.put(
        page_key(document, 1), b"RIFF\x00\x00\x00\x00WEBPVP8 ", content_type="image/webp"
    )
    async with api.container.unit_of_work() as uow:
        stored = await uow.documents.get(document)
        stored.page_count = 1
        await uow.documents.update(stored)
        await uow.commit()
    result = await call(api, scene.headers["reader"], "documents_page", id=scene.green, page=1)
    assert not result.is_error
    (image,) = result.content
    assert isinstance(image, ImageContent) and image.mime_type == "image/webp"
    assert base64.b64decode(image.data).startswith(b"RIFF")
    missing = await call(api, scene.headers["reader"], "documents_page", id=scene.green, page=2)
    assert "not found" in error(missing)


async def test_documents_log_names_the_steps_and_who_decided(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    data(await call(api, owner, "documents_update", id=scene.green, title="Neu"))
    log = data(await call(api, owner, "documents_log", id=scene.green))
    nodes = [entry["node"] for entry in log["entries"]]
    assert nodes[0] == "receive" and "judge" in nodes
    change = log["entries"][-1]
    assert (change["node"], change["by"], change["via_token"]) == ("apply_rules", "owner", "tests")
    every = data(await call(api, owner, "documents_log", id=scene.yellow, every_run=True))
    assert {entry["run"] for entry in every["entries"]} == {1, 2}
    latest = data(await call(api, owner, "documents_log", id=scene.yellow))
    assert {entry["run"] for entry in latest["entries"]} == {2}


async def three_editors(api: Api) -> tuple[Any, dict[str, Any], str]:
    """A shared space of an owner and three editors; the owner, the editors by what they will be
    (active, deactivated, deleted: not yet), and the space's id."""
    owner = await api.user()
    editors = {
        state: await api.user(name)
        for state, name in (
            ("active", "Jane Doe"),
            ("deactivated", "John Doe"),
            ("deleted", "Mustermann"),
        )
    }
    shared = await post(api, "/spaces", {"name": "Shared"}, auth(owner))
    for editor in editors.values():
        await api.services.spaces.set_member(
            Actor(owner.id), SpaceId(UUID(shared["id"])), editor.id, SpaceRole.EDIT
        )
    return owner, editors, shared["id"]


async def retire(api: Api, editors: dict[str, Any]) -> None:
    """Deactivate the one editor and delete the other, as an admin."""
    admin = Actor((await api.admin()).id)
    await api.services.users.update(admin, editors["deactivated"].id, active=False)
    await api.services.users.delete_user(admin, editors["deleted"].id)


async def test_documents_log_names_a_deleted_person_as_such(api: Api) -> None:
    owner, editors, shared = await three_editors(api)
    id = await upload(api, auth(owner), space=shared)
    for editor in editors.values():
        data(await call(api, auth(editor), "documents_update", id=id, title=editor.username))
    await retire(api, editors)
    log = data(await call(api, auth(owner), "documents_log", id=id))
    decided = {entry["by"] for entry in log["entries"] if entry.get("model") == "rules:change"}
    assert decided == {"Jane Doe", "John Doe", "Mustermann (deleted)"}


async def test_inbox_list_names_a_deleted_person_who_decided_as_such(api: Api) -> None:
    owner, editors, shared = await three_editors(api)
    pipeline = api.services.pipeline
    judge = pipeline.replace_executor(Node.JUDGE, builders.Returns(builders.UNCERTAIN))
    ids = {
        state: await upload(api, auth(owner), content=unique_pdf(state), space=shared)
        for state in editors
    }
    pipeline.replace_executor(Node.JUDGE, judge)
    for state, editor in editors.items():
        data(await call(api, auth(editor), "inbox_confirm", id=ids[state], changes={"title": "x"}))
    await api.drain()
    await retire(api, editors)
    done = data(await call(api, auth(owner), "inbox_list", tab="done"))
    by = {
        state: item["done"]["by"]
        for state, id in ids.items()
        for item in done["items"]
        if item["id"] in shorts(id)
    }
    assert by == {
        "active": "Jane Doe",
        "deactivated": "John Doe",
        "deleted": "Mustermann (deleted)",
    }


async def test_documents_update_tries_a_change_without_storing_it(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    tried = data(
        await call(api, owner, "documents_update", id=scene.green, title="Probe", dry_run=True)
    )
    assert tried["dry_run"] is True and tried["set"] == {"title": "Probe"}
    stored = data(await call(api, owner, "documents_get", id=scene.green))
    assert stored["title"] != "Probe"


async def test_documents_list_refuses_an_offset_beyond_what_the_database_holds(
    api: Api, scene: Scene
) -> None:
    """Not "Error executing tool" from the database."""
    owner = scene.headers["owner"]
    refused = await call(api, owner, "documents_list", offset=MAX_POSITION + 1)
    assert refused.is_error
    assert not (await call(api, owner, "documents_list", offset=MAX_POSITION)).is_error


async def test_a_nul_in_a_tool_s_argument_is_refused(api: Api, scene: Scene) -> None:
    """As in a REST body."""
    owner = scene.headers["owner"]
    refused = await call(api, owner, "documents_update", id=scene.green, title="a\x00b")
    assert "title holds a NUL character" in error(refused)


async def test_documents_update_refuses_a_moment_beyond_the_calendar(
    api: Api, scene: Scene
) -> None:
    """Not "Error executing tool"."""
    owner = scene.headers["owner"]
    refused = await call(
        api, owner, "documents_update", id=scene.green, created_at="9999-12-31T23:59:59-14:00"
    )
    assert "beyond the calendar" in error(refused)


async def test_documents_update_names_a_space_a_rule_moves_it_to(api: Api, scene: Scene) -> None:
    """What changed is what REST reports (`changed_fields`): a rule's move
    to another space the caller reads too, by its name; the rule's report names the spaces and
    the tag, without ids (decision 7)."""
    owner = scene.headers["owner"]
    household = await post(api, "/spaces", {"name": "Household"}, owner)
    strom = await api.services.master_data.create_tag(Actor((await api.admin()).id), "Strom")
    await post(
        api,
        "/rules",
        {
            "name": "ACME",
            "conditions": {"all": [{"field": "contact", "op": "is", "value": scene.contact}]},
            "actions": [
                {"type": "set_space", "space_id": household["id"]},
                {"type": "add_tags", "tag_ids": [str(strom.id)]},
            ],
        },
        owner,
    )
    id = await upload(api, owner)
    tried = data(await call(api, owner, "documents_update", id=id, contact="ACME", dry_run=True))
    assert tried["set"] == {"contact": "ACME", "space": "Household", "tags": ["Strom"]}
    (rule,) = tried["rules"]
    assert set(rule) == {"name", "scope", "applied"}
    assert sorted(rule["applied"], key=lambda effect: effect["field"]) == [
        {"field": "space", "old": "owner", "new": "Household"},
        {"field": "tags", "new": "Strom"},
    ]


async def test_a_suggested_space_is_named_as_the_caller_reads_it(api: Api) -> None:
    """In the review of `documents_get` and in `inbox_list`: a space of the caller's by its name,
    another person's personal space by that person's name, one the caller does not read as
    such."""
    owner, other = await api.user(), await api.user("Jane Doe")
    household = await post(api, "/spaces", {"name": "Household"}, auth(owner))
    handed = (await api.services.users.personal_spaces(Actor(owner.id)))[other.id]
    for target, named in (
        (household["id"], "Household"),
        (str(handed), "Jane Doe"),
        (str(new_id()), OTHER_SPACE),
    ):
        check = FieldCheck(
            field="space",
            outcome=Outcome.UNCERTAIN,
            confidence=0.5,
            reasons=(written("two spaces fit"),),
            suggestion=target,
        )
        api.services.pipeline.replace_executor(
            Node.JUDGE,
            builders.Returns(
                NodeResult(
                    outcome=Outcome.UNCERTAIN,
                    reasons=(written("space"),),
                    output={"fields": checks_to_json([check])},
                )
            ),
        )
        id = await upload(api, auth(owner), content=unique_pdf(named))
        got = data(await call(api, auth(owner), "documents_get", id=id, include=["review"]))
        assert got["open"][0]["fields"][0]["suggestion"] == named
        listed = data(await call(api, auth(owner), "inbox_list", tab="review"))
        (item,) = [item for item in listed["items"] if {item["id"]} == shorts(id)]
        assert item["open"][0]["fields"][0]["suggestion"] == named


async def test_inbox_list_tells_what_waits_and_why(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    inbox = data(await call(api, owner, "inbox_list"))
    assert inbox["counts"]["review"] == 1 and inbox["counts"]["processing"] == 1
    tabs = {item["id"]: item["tab"] for item in inbox["items"]}
    assert tabs[shorts(scene.yellow).pop()] == "review"
    (yellow,) = [item for item in inbox["items"] if item["tab"] == "review"]
    assert yellow["open"][0]["reason"] == "new contact"
    review = data(await call(api, owner, "inbox_list", tab="review"))
    assert [item["id"] for item in review["items"]] == [shorts(scene.yellow).pop()]
    first = data(await call(api, owner, "inbox_list", limit=1))
    following = data(await call(api, owner, "inbox_list", limit=1, after=first["next_after"]))
    assert following["items"][0]["id"] != first["items"][0]["id"]


async def test_the_inbox_lists_a_review_of_rules_and_confirming_ends_it(
    api: Api, scene: Scene
) -> None:
    owner = scene.headers["owner"]
    switched_off = await post(
        api,
        "/rules",
        {
            "name": "Look again",
            "space_id": str(scene.shared.id),
            "enabled": False,
            "triggers": ["date"],
            "date": {"base": "resubmission"},
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "hide"}],
        },
        owner,
    )
    async with api.container.unit_of_work() as uow:
        document = await uow.documents.get(DocumentId(UUID(scene.green)))
        audit = RuleReview(written("check").by_rule("Audit"), RuleId(new_id()), 1, builders.NOW)
        again = RuleReview(
            written("pay").by_rule("Look again"), RuleId(UUID(switched_off["id"])), 1, builders.NOW
        )
        document.ask_review([audit, again], builders.NOW)
        await uow.documents.update(document)
        await uow.commit()

    listed = data(await call(api, owner, "inbox_list", tab="review"))
    (item,) = [item for item in listed["items"] if {item["id"]} == shorts(scene.green)]
    assert item["reviews"] == [
        {"reason": "rule 'Audit': check"},
        {"reason": "rule 'Look again': pay", "by_resubmission": True},
    ]
    changed = await call(api, owner, "inbox_confirm", id=scene.green, changes={"title": "x"})
    assert "as the document is" in error(changed)
    data(await call(api, owner, "inbox_confirm", id=scene.green))
    done = data(await call(api, owner, "inbox_list", tab="done"))
    (item,) = [item for item in done["items"] if {item["id"]} == shorts(scene.green)]
    assert item["done"]["how"] == "confirmed"


async def test_inbox_confirm_decides_and_names_the_token(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    wrong = await call(api, owner, "inbox_confirm", id=scene.yellow, changes={"colour": "red"})
    assert "changes: colour" in error(wrong)
    confirmed = data(
        await call(api, owner, "inbox_confirm", id=scene.yellow, changes={"title": "Geprüft"})
    )
    assert confirmed["set"] == {"title": "Geprüft"}
    await api.drain()
    done = data(await call(api, owner, "inbox_list", tab="done"))
    (item,) = [item for item in done["items"] if {item["id"]} == shorts(scene.yellow)]
    assert item["done"]["how"] == "confirmed"
    assert (item["done"]["by"], item["done"]["via_token"]) == ("owner", "tests")


async def test_inbox_confirm_with_another_type_reads_its_fields(api: Api) -> None:
    owner = await api.user()
    old, new = (DocumentType.create(name=name, now=builders.NOW) for name in ("Contract", "Bill"))
    number = FieldDefinition.create(
        name="Contract number",
        data_type=FieldType.TEXT,
        document_type_ids=[old.id],
        now=builders.NOW,
    )
    async with api.container.unit_of_work() as uow:
        for kind in (old, new):
            await uow.document_types.add(kind)
        await uow.fields.add(number)
        await uow.commit()
    check = FieldCheck(
        field="document_type",
        outcome=Outcome.UNCERTAIN,
        confidence=0.5,
        reasons=(written("one signal only"),),
        suggestion=str(new.id),
    )
    judged = NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written("document_type"),),
        output={"fields": checks_to_json([check])},
    )
    api.services.pipeline.replace_executor(
        Node.JUDGE,
        builders.Returns(MetadataResult(judged, DocumentChanges(document_type_id=old.id))),
    )
    fields = builders.Returns(NodeResult(outcome=Outcome.OK))
    api.services.pipeline.replace_executor(Node.FIELDS, fields)
    id = await upload(api, auth(owner), content=unique_pdf("retyped"))
    assert fields.calls == 1
    changes = {"document_type": "Bill", "fields": {"Contract number": "V-1"}}
    data(await call(api, auth(owner), "inbox_confirm", id=id, changes=changes))
    await api.drain()
    assert fields.calls == 2
    got = (await api.client.get(f"/api/v1/documents/{id}", headers=auth(owner))).json()
    assert (got["lane"], got["document_type_id"], got["fields"]) == ("green", str(new.id), {})


async def test_inbox_confirm_leaves_where_a_document_belongs_to_the_person(api: Api) -> None:
    owner = await api.user()
    check = FieldCheck(
        field="space",
        outcome=Outcome.UNCERTAIN,
        confidence=0.5,
        reasons=(written("two spaces fit"),),
        suggestion=str(new_id()),
    )
    api.services.pipeline.replace_executor(
        Node.JUDGE,
        builders.Returns(
            NodeResult(
                outcome=Outcome.UNCERTAIN,
                reasons=(written("space"),),
                output={"fields": checks_to_json([check])},
            )
        ),
    )
    id = await upload(api, auth(owner), content=unique_pdf("where"))
    refused = await call(api, auth(owner), "inbox_confirm", id=id, accept_suggestions=True)
    assert "the person decides it in the web UI" in error(refused)


async def test_inbox_mark_seen_and_new_again(api: Api) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner), content=unique_pdf("seen"))
    data(await call(api, auth(owner), "inbox_mark_seen", id=id))
    done = data(await call(api, auth(owner), "inbox_list", tab="done"))
    assert done["items"][0]["done"]["via_token"] == "tests"
    data(await call(api, auth(owner), "inbox_mark_seen", id=id, seen=False))
    new = data(await call(api, auth(owner), "inbox_list", tab="new"))
    assert [item["id"] for item in new["items"]] == [shorts(id).pop()]


async def test_documents_retry_repeats_what_failed(api: Api) -> None:
    owner = await api.user()
    pipeline = api.services.pipeline
    judge = pipeline.replace_executor(Node.JUDGE, builders.Returns(builders.FAILED))
    id = await upload(api, auth(owner), content=unique_pdf("red"))
    pipeline.replace_executor(Node.JUDGE, judge)
    retried = data(await call(api, auth(owner), "documents_retry", id=id))
    assert retried == {"id": shorts(id).pop(), "status": "processing"}
    await api.drain()
    again = data(await call(api, auth(owner), "documents_get", id=id))
    assert again["lane"] == "green"


async def test_a_document_is_resubmitted_hidden_and_kept_through_the_tools(api: Api) -> None:
    owner, reader = await api.user(), await api.user()
    o, r = auth(owner), auth(reader)
    space = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), space.id, reader.id, SpaceRole.READ)
    id = await upload(api, o, content=unique_pdf("states"), space=str(space.id))
    short = shorts(id).pop()
    today = api.clock.now().date()
    past = await call(api, o, "documents_resubmit", id=id, day=str(today - timedelta(days=1)))
    assert "resubmission_in_past" in error(past) or "before today" in error(past)
    day = str(today + timedelta(days=7))
    seen = data(await call(api, r, "documents_get", id=id))  # what a reader is told of it
    api.clock.advance(timedelta(hours=1))
    set_ = data(await call(api, o, "documents_resubmit", id=id, day=day, note="Frist"))
    assert set_ == {"id": short, "resubmission": {"day": day, "note": "Frist"}}
    assert data(await call(api, o, "documents_get", id=id))["resubmission"]["day"] == day
    assert data(await call(api, r, "documents_get", id=id)) == seen
    cleared = data(await call(api, o, "documents_resubmit", id=id, day=None))
    assert cleared == {"id": short}
    assert data(await call(api, r, "documents_get", id=id)) == seen

    kept = data(await call(api, o, "documents_keep", id=id, until="never"))
    assert kept["retention"] == {"until": "never", "origin": "manual"}
    reset = data(await call(api, o, "documents_keep", id=id, until=None))
    assert reset == {"id": short}

    assert data(await call(api, o, "documents_hide", id=id)) == {"id": short, "hidden": True}
    listed = data(await call(api, o, "documents_list"))
    assert short not in {item["id"] for item in listed.get("items", [])}
    hidden = data(await call(api, o, "documents_list", hidden="true"))
    assert [item["id"] for item in hidden["items"]] == [short]
    assert hidden["items"][0]["hidden"] is True
    shown = data(await call(api, o, "documents_hide", id=id, hidden=False))
    assert shown == {"id": short}
    refused = await call(api, r, "documents_hide", id=id)
    assert refused.is_error


async def test_documents_get_names_the_type_group_a_retention_date_comes_from(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    period = {"base": "document_date", "shift": {"count": 10, "unit": "years"}, "end_of": "year"}
    group = await post(
        api,
        "/tags",
        {"name": "Tax records", "scope": "document_type", "retention": period},
        auth(admin),
    )
    kind = await post(
        api, "/document-types", {"name": "Invoice", "group_ids": [group["id"]]}, auth(admin)
    )
    id = await upload(api, auth(owner), content=unique_pdf("group"))
    typed = await api.client.patch(
        f"{PREFIX}/documents/{id}",
        json={"document_type_id": kind["id"], "document_date": "2026-03-15"},
        headers=auth(owner),
    )
    assert typed.status_code == 200, typed.text
    await api.drain()
    rest = await api.client.get(f"{PREFIX}/documents/{id}/retention", headers=auth(owner))
    assert rest.json()["retention"]["origin"] == "document_type_group", rest.text

    got = data(await call(api, auth(owner), "documents_get", id=id))
    assert got["retention"] == {
        "until": "2036-12-31",
        "origin": "document_type_group",
        "source": "Tax records",
    }


async def test_documents_get_names_no_source_of_a_waiting_date_deleted_since(
    api: Api, scene: Scene
) -> None:
    """A document not done keeps the date it had from a type, a type group or a tag deleted
    since: that source has no name, neither its ID."""
    admin = auth(await api.admin())
    for origin, path, body in (
        (RetentionOrigin.DOCUMENT_TYPE, "/document-types", {"name": "Rechnung"}),
        (RetentionOrigin.DOCUMENT_TYPE_GROUP, "/tags", {"name": "Akten", "scope": "document_type"}),
        (RetentionOrigin.TAG, "/tags", {"name": "Steuer"}),
    ):
        source = (await post(api, path, body, admin))["id"]
        deleted = await api.client.delete(f"{PREFIX}{path}/{source}", headers=admin)
        assert deleted.status_code == 204, deleted.text
        async with api.container.unit_of_work() as uow:
            document = await uow.documents.get(DocumentId(UUID(scene.yellow)))
            kept = Retention(until=date(2036, 12, 31), origin=origin, source_id=UUID(source))
            document.keep(kept, api.clock.now())
            await uow.documents.update(document)
            await uow.commit()
        got = data(await call(api, scene.headers["owner"], "documents_get", id=scene.yellow))
        assert got["retention"] == {"until": "2036-12-31", "origin": origin.value}


async def test_resubmit_later_moves_a_due_resubmission_and_names_the_rules_that_wait(
    api: Api, scene: Scene
) -> None:
    owner = scene.headers["owner"]
    short = shorts(scene.green).pop()
    await post(
        api,
        "/rules",
        {
            "name": "Look again",
            "space_id": str(scene.shared.id),
            "triggers": ["date"],
            "date": {"base": "resubmission"},
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "hide"}],
        },
        owner,
    )
    today = api.clock.now().date()
    due = data(
        await call(api, owner, "documents_resubmit", id=scene.green, day=str(today), note="Before")
    )
    assert due == {
        "id": short,
        "resubmission": {"day": str(today), "note": "Before", "rules": ["Look again"]},
    }
    day = str(today + timedelta(days=8))
    later = data(
        await call(
            api, owner, "documents_resubmit", id=scene.green, day=day, note="After", later=True
        )
    )
    assert later["resubmission"] == {"day": day, "note": "After", "rules": ["Look again"]}
    data(await call(api, owner, "documents_resubmit", id=scene.green, day=str(today), note="Kept"))
    kept = data(await call(api, owner, "documents_resubmit", id=scene.green, day=day, later=True))
    assert kept["resubmission"]["note"] == "Kept"
    not_due = await call(
        api,
        owner,
        "documents_resubmit",
        id=scene.green,
        day=str(today + timedelta(days=9)),
        later=True,
    )
    assert not_due.is_error


async def test_the_tools_keep_until_a_day_and_filter_by_the_states(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    green, yellow = shorts(scene.green).pop(), shorts(scene.yellow).pop()
    today = api.clock.now().date()

    async def listed(**arguments: Any) -> set[str]:
        page = data(await call(api, owner, "documents_list", **arguments))
        return {item["id"] for item in page.get("items", [])}

    kept = data(await call(api, owner, "documents_keep", id=scene.yellow, until=str(today)))
    assert kept["retention"] == {"until": str(today), "origin": "manual"}
    assert yellow in await listed(expired=True)
    assert yellow not in await listed(expired=False)
    assert green in await listed(expired=False)
    data(
        await call(
            api,
            owner,
            "documents_resubmit",
            id=scene.green,
            day=str(today + timedelta(days=3)),
        )
    )
    assert await listed(resubmission=True) == {green}
    assert green not in await listed(resubmission=False)
    assert yellow in await listed(resubmission=False)

    data(await call(api, owner, "documents_hide", id=scene.green))
    assert api.services.indexing is not None
    await api.services.indexing.reconcile()
    await builders.drain(api.services.indexing)
    assert green not in await listed()
    assert await listed(hidden="true") == {green}
    assert green in await listed(hidden="any")
    details = data(await call(api, owner, "documents_get", id=scene.green))
    assert details["hidden_since"] is not None
    assert yellow in await found(api, owner)
    assert green not in await found(api, owner)
    assert await found(api, owner, hidden="true") == {green}
    page = data(await call(api, owner, "documents_search", query="pdf", hidden="true"))
    assert [item["hidden"] for item in page["items"]] == [True]
    shown = data(await call(api, owner, "documents_search", query="pdf", hidden="any"))
    assert {item["id"]: item.get("hidden") for item in shown["items"]}[green] is True


async def test_a_document_kept_until_today_is_counted_expired_in_the_zone_of_tz() -> None:
    """Just after midnight in Berlin, a document kept until that day is expired for a grouped
    count, though UTC still has the day before."""
    settings = settings_of(api_max_text=100)
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings, mcp=True) as api, running(api.app):
        scene = await indexed_scene(api)
        owner = scene.headers["owner"]
        data(await call(api, owner, "documents_keep", id=scene.green, until="2026-10-07"))
        api.clock.set(datetime(2026, 10, 6, 22, 30, tzinfo=UTC))  # 00:30 on 7 October there
        expired = data(await call(api, owner, "documents_list", group_by="year", expired=True))
        assert expired["count"] == 1
        assert (
            data(await call(api, owner, "documents_list", group_by="year", expired=False))["count"]
            == 2
        )


async def test_documents_delete_lays_it_in_the_trash_and_restore_takes_it_out(api: Api) -> None:
    owner, reader = await api.user(), await api.user()
    o = auth(owner)
    space = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), space.id, reader.id, SpaceRole.READ)
    ids = [
        await upload(api, o, content=unique_pdf(f"trash {number}"), space=str(space.id))
        for number in range(3)
    ]
    await api.drain()
    kept = api.services.trash.kept
    for id in ids:
        api.clock.advance(timedelta(minutes=1))
        deleted = data(await call(api, o, "documents_delete", id=short_id(UUID(id))))
        assert deleted["id"] == short_id(UUID(id))
        at = datetime.fromisoformat(deleted["trashed_at"])
        assert datetime.fromisoformat(deleted["purge_at"]) == at + kept
    assert "trash" in error(await call(api, o, "documents_delete", id=ids[0]))
    refused = await call(api, auth(reader), "documents_delete", id=ids[0])
    assert refused.is_error

    first = data(await call(api, o, "trash_list", limit=2))
    assert [item["id"] for item in first["items"]] == [short_id(UUID(id)) for id in ids[:0:-1]]
    assert first["next_offset"] == 2
    item = first["items"][0]
    assert item["reason"] == "deleted" and "into" not in item
    rest = data(await call(api, o, "trash_list", limit=2, offset=2))
    assert [item["id"] for item in rest["items"]] == [short_id(UUID(ids[0]))]
    assert "next_offset" not in rest
    assert len(data(await call(api, auth(reader), "trash_list"))["items"]) == 3
    assert "items" not in data(await call(api, auth(await api.user()), "trash_list"))

    # Read by its short id; to change it, restore it first.
    short = short_id(UUID(ids[2]))
    assert data(await call(api, o, "documents_get", id=short))["trashed_at"] == item["trashed_at"]
    assert "trash" in error(await call(api, o, "documents_update", id=short, title="Neu"))
    assert (await call(api, auth(reader), "documents_restore", id=short)).is_error
    restored = data(await call(api, o, "documents_restore", id=short))
    assert "trash" in error(await call(api, o, "documents_restore", id=short))
    back = data(await call(api, o, "documents_get", id=short))
    assert "trashed_at" not in back
    assert restored == {"id": short, "title": back["title"], "lane": back["lane"]}


async def test_a_read_token_sees_the_trash_but_neither_deletes_nor_restores(
    api: Api, scene: Scene
) -> None:
    headers = scene.headers["read_token"]
    assert not (await call(api, headers, "trash_list")).is_error
    for tool in ["documents_delete", "documents_restore"]:
        refused = await call(api, headers, tool, id=scene.green)
        assert error(refused) == "this API token may only read", tool


async def test_the_trash_names_what_a_document_went_into_to_its_readers_only(api: Api) -> None:
    owner, colleague = await api.user(), await api.user()
    shared = await api.services.spaces.create(Actor(owner.id), "Shared")
    await api.services.spaces.set_member(Actor(owner.id), shared.id, colleague.id, SpaceRole.EDIT)
    # The target lies in the owner's personal space, the merged one in a space of two.
    stack = await upload(api, auth(owner))
    scan = await upload(api, auth(owner), content=unique_pdf("scan"), space=str(shared.id))
    merge = [{"pages": [{"page": 1}, {"source": 1, "page": 1}], "replaces": True}]
    merged = await api.client.post(
        f"{PREFIX}/documents/{stack}/edit",
        files=[("parts", (None, json.dumps(merge))), ("documents", (None, json.dumps([scan])))],
        headers=auth(owner),
    )
    assert merged.status_code == 202, merged.text
    await api.drain()
    title = (await api.services.documents.get(Actor(owner.id), DocumentId(UUID(stack)))).title

    [mine] = data(await call(api, auth(owner), "trash_list"))["items"]
    assert mine["into"] == [{"id": short_id(UUID(stack)), "title": title}]
    [theirs] = data(await call(api, auth(colleague), "trash_list"))["items"]
    assert theirs["id"] == short_id(UUID(scan))
    assert theirs["reason"] == "merged" and "into" not in theirs
    # Restoring it takes editing the target, which the colleague may not even read.
    refused = error(await call(api, auth(colleague), "documents_restore", id=theirs["id"]))
    assert "merged into a document you cannot see" in refused and title not in refused
    restored = data(await call(api, auth(owner), "documents_restore", id=theirs["id"]))
    assert restored["id"] == short_id(UUID(scan))


@pytest.mark.parametrize(
    ("kept", "said"),
    [
        (timedelta(days=30), "30 days"),
        (timedelta(days=1), "1 day"),
        (timedelta(hours=2), "2 hours"),
    ],
)
def test_the_trash_s_time_is_said_in_days_or_hours(kept: timedelta, said: str) -> None:
    assert span(kept) == said


async def test_facts_decide_adds_and_rejects_a_fact(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    added = data(
        await call(
            api,
            owner,
            "facts_decide",
            id=scene.green,
            action="add",
            kind="invoice_number",
            value="R-1001",
        )
    )
    (fact,) = [fact for fact in added["facts"] if fact["kind"] == "invoice_number"]
    assert (fact["value"], fact["state"]) == ("R-1001", "added")
    unknown = await call(
        api, owner, "facts_decide", id=scene.green, action="add", kind="invoice", value="1"
    )
    assert "no kind of fact named 'invoice'" in error(unknown)
    assert "invoice_number" in error(unknown)
    reader = await call(
        api,
        scene.headers["reader"],
        "facts_decide",
        id=scene.green,
        action="reject",
        kind="invoice_number",
        value="R-1001",
    )
    assert "only editors and admins decide the facts" in error(reader)


async def test_facts_show_an_identifier_and_its_decision(api: Api, scene: Scene) -> None:
    """As the web UI shows them: a rejected identifier is no longer shown as found."""
    await api.container.object_store.put(
        text_key(DocumentId(UUID(scene.green))),
        f"{TEXT}Kundennummer 12345678\n".encode(),
        content_type="text/markdown",
    )
    owner = scene.headers["owner"]
    found = data(await call(api, owner, "documents_get", id=scene.green, include=["facts"]))
    (fact,) = [fact for fact in found["facts"] if fact["kind"] == "customer_number"]
    assert (fact["value"], fact.get("state")) == ("12345678", None)
    # The facts signal keeps it; then the owner rejects it.
    number = DocumentFact(
        kind=IdentifierKind.CUSTOMER_NUMBER,
        value="12345678",
        origins=frozenset({FactOrigin.PATTERN}),
    )
    async with api.container.unit_of_work() as uow:
        await uow.document_facts.replace_found(DocumentId(UUID(scene.green)), [number])
        await uow.commit()
    rejected = data(
        await call(
            api,
            owner,
            "facts_decide",
            id=scene.green,
            action="reject",
            kind="customer_number",
            value="12345678",
        )
    )
    (fact,) = [fact for fact in rejected["facts"] if fact["kind"] == "customer_number"]
    assert fact["state"] == "rejected"


async def test_master_data_are_read_by_name(api: Api, scene: Scene) -> None:
    owner, admin = scene.headers["owner"], await api.admin()
    master = api.services.master_data
    invoice = await master.create_document_type(Actor(admin.id), "Rechnung")
    await master.create_field(
        Actor(admin.id), "Betrag", FieldType.AMOUNT, document_type_ids=[invoice.id]
    )
    await master.create_field(Actor(admin.id), "Notiz", FieldType.TEXT)
    data(await call(api, owner, "documents_update", id=scene.green, contact="ACME"))
    data(await call(api, owner, "documents_update", id=scene.green, document_type="Rechnung"))

    contacts = data(await call(api, owner, "contacts_list"))["contacts"]
    assert {"name": "ACME", "documents": 1} in contacts
    assert data(await call(api, owner, "contacts_list", query="acm"))["contacts"] == [
        {"name": "ACME", "documents": 1}
    ]
    assert data(await call(api, owner, "contacts_get", name="acme")) == {
        "name": "ACME",
        "documents": 1,
    }
    assert "no contact named" in error(await call(api, owner, "contacts_get", name="Acne"))
    (rechnung,) = data(await call(api, owner, "document_types_list"))["document_types"]
    assert rechnung == {"name": "Rechnung", "fields": ["Betrag", "Notiz"], "documents": 1}
    fields = data(await call(api, owner, "fields_list"))["fields"]
    assert fields == [
        {"name": "Betrag", "type": "amount", "document_types": ["Rechnung"]},
        {"name": "Notiz", "type": "text"},
    ]
    # The stranger reads the master data, but counts none of the owner's documents.
    theirs = data(await call(api, scene.headers["stranger"], "contacts_get", name="ACME"))
    assert theirs == {"name": "ACME", "documents": 0}


async def test_master_data_count_without_the_facets(
    api: Api, scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A count per contact or type is one grouped count, not every facet of every document."""

    async def no_facets(*args: object, **kwargs: object) -> None:
        raise AssertionError("facets asked for")

    monkeypatch.setattr(api.services.documents, "facets", no_facets)
    owner, admin = scene.headers["owner"], await api.admin()
    await api.services.master_data.create_document_type(Actor(admin.id), "Rechnung")
    data(await call(api, owner, "documents_update", id=scene.green, contact="ACME"))
    assert {"name": "ACME", "documents": 1} in data(await call(api, owner, "contacts_list"))[
        "contacts"
    ]
    assert data(await call(api, owner, "contacts_get", name="ACME"))["documents"] == 1
    assert data(await call(api, owner, "document_types_list"))["document_types"] == [
        {"name": "Rechnung", "documents": 0}
    ]


async def test_a_template_field_shows_as_computed_and_is_not_set(api: Api, scene: Scene) -> None:
    owner, admin = scene.headers["owner"], Actor((await api.admin()).id)
    master = api.services.master_data
    await master.create_field(admin, "Brutto", FieldType.NUMBER, assignment=Assignment.MANUAL)
    template = "{{ field.brutto | times: 2 }}"
    await master.create_field(
        admin, "Doppelt", FieldType.NUMBER, assignment=Assignment.TEMPLATE, template=template
    )
    fields = data(await call(api, owner, "fields_list"))["fields"]
    assert fields == [
        {"name": "Brutto", "type": "number"},
        {"name": "Doppelt", "type": "number", "computed": template},
    ]
    changed = data(
        await call(api, owner, "documents_update", id=scene.green, fields={"Brutto": "3"})
    )
    assert changed["set"] == {"Brutto": "3", "Doppelt": "6.0"}
    refused = await call(api, owner, "documents_update", id=scene.green, fields={"Doppelt": "1"})
    assert "'Doppelt' is computed from its template" in error(refused)


async def test_spaces_and_lenses_are_read_by_name(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    spaces = data(await call(api, owner, "spaces_list"))["spaces"]
    shared = next(space for space in spaces if space["name"] == "Shared")
    assert shared["role"] == "edit"
    assert {"name": "reader", "role": "read"} in shared["members"]
    personal = [space for space in spaces if space.get("personal")]
    assert [space["name"] for space in personal] == ["owner"]
    document = data(await call(api, owner, "documents_get", id=scene.green))
    assert document["space"] == "Shared" and "space_id" not in document

    await post(api, "/lenses", {"name": "Neues", "query": "Rechnung"}, owner)
    lenses = data(await call(api, owner, "lenses_list"))["lenses"]
    assert lenses == [{"name": "Neues", "query": "Rechnung"}]

    # Every filter `documents_list lens=` applies, by name.
    lens = {"space_ids": [str(scene.shared.id)], "facts": [{"kind": "iban"}]}
    await post(api, "/lenses", {"name": "Geteilt", "filter": lens}, owner)
    (shown,) = [
        lens
        for lens in data(await call(api, owner, "lenses_list"))["lenses"]
        if lens["name"] == "Geteilt"
    ]
    assert shown["spaces"] == ["Shared"]
    assert shown["facts"] == [{"kind": "iban"}]


async def test_identifiers_find_says_where_a_number_stands(api: Api, scene: Scene) -> None:
    owner = scene.headers["owner"]
    data(
        await call(
            api,
            owner,
            "facts_decide",
            id=scene.green,
            action="add",
            kind="invoice_number",
            value="R-1001",
        )
    )
    found = data(await call(api, owner, "identifiers_find", kind="invoice_number", value="R-1001"))
    (place,) = found["documents"]
    assert {place["id"]} == shorts(scene.green)
    nothing = data(
        await call(
            api,
            scene.headers["stranger"],
            "identifiers_find",
            kind="invoice_number",
            value="R-1001",
        )
    )
    assert "documents" not in nothing
    assert "no kind of identifier" in error(
        await call(api, owner, "identifiers_find", kind="invoce", value="1")
    )


async def test_identifiers_open_is_for_admins(api: Api, scene: Scene) -> None:
    listed = data(await call(api, scene.headers["admin"], "identifiers_open"))
    assert listed == {"total": 0}  # the scene shows no number no contact holds
    refused = await call(api, scene.headers["owner"], "identifiers_open")
    assert "only admins" in error(refused)


async def test_rules_are_read_with_names(api: Api, scene: Scene) -> None:
    owner, admin = scene.headers["owner"], await api.admin()
    tax = await api.services.master_data.create_tag(Actor(admin.id), "Steuer")
    await post(
        api,
        "/rules",
        {
            "name": "Steuer",
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "add_tags", "tag_ids": [str(tax.id)]}],
        },
        owner,
    )
    (rule,) = data(await call(api, owner, "rules_list"))["rules"]
    assert (rule["name"], rule["enabled"]) == ("Steuer", True)
    detail = data(await call(api, owner, "rules_get", name="steuer"))
    assert detail["version"] == 1
    assert detail["definition"]["actions"][0]["tag_ids"] == ["Steuer"]
    assert "no rule named 'Stuer'; similar: Steuer" in error(
        await call(api, owner, "rules_get", name="Stuer")
    )


async def test_two_rules_of_one_name_are_told_apart_by_their_space(api: Api, scene: Scene) -> None:
    """Rule names are not unique, also not in a space."""
    owner = scene.headers["owner"]
    for space in (None, scene.shared.id):
        body = {
            "name": "Ablage",
            "scope": "space",
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "force_review", "reason": f"in {space}"}],
        }
        await post(
            api, "/rules", body if space is None else {**body, "space_id": str(space)}, owner
        )
    places = {rule["space"] for rule in data(await call(api, owner, "rules_list"))["rules"]}
    assert "Shared" in places and len(places) == 2
    (personal,) = places - {"Shared"}
    both = error(await call(api, owner, "rules_get", name="ablage"))
    assert "2 rules are named 'ablage'" in both and "'Shared'" in both and "give space" in both
    shared = data(await call(api, owner, "rules_get", name="Ablage", space="shared"))
    mine = data(await call(api, owner, "rules_get", name="Ablage", space=personal))
    assert (shared["space"], mine["space"]) == ("Shared", personal)
    assert "it is in" in error(await call(api, owner, "rules_get", name="Ablage", space="global"))


async def test_system_status_names_what_is_running(api: Api, scene: Scene) -> None:
    status = data(await call(api, scene.headers["owner"], "system_status"))
    jobs = {item["kind"]: item for item in status["jobs"]}
    assert jobs["pipeline.node"]["due"] >= 1  # the scene's documents wait in the pipeline


async def test_a_document_one_may_not_read_is_just_not_found(api: Api, scene: Scene) -> None:
    unknown = str(new_id())
    missing = error(await call(api, scene.headers["stranger"], "documents_get", id=unknown))
    for actor, which in [
        ("stranger", scene.green),
        ("reader", scene.yellow),
        ("reader", scene.processing),
    ]:
        message = error(await call(api, scene.headers[actor], "documents_get", id=which))
        assert message.replace(which, "X") == missing.replace(unknown, "X"), (actor, which)
    owner_sees = data(await call(api, scene.headers["owner"], "documents_get", id=scene.yellow))
    assert owner_sees["lane"] == "yellow"
    # Admins read every document.
    admin_sees = data(await call(api, scene.headers["admin"], "documents_get", id=scene.yellow))
    assert admin_sees["lane"] == "yellow"


async def test_documents_text_reads_in_pieces_and_only_for_readers(api: Api, scene: Scene) -> None:
    first = data(await call(api, scene.headers["reader"], "documents_text", id=scene.green))
    assert first["text"] == TEXT[:100]  # the server's limit: LEKTO_API_MAX_TEXT
    assert (first["offset"], first["total_length"], first["next_offset"]) == (0, len(TEXT), 100)
    asked_more = data(
        await call(api, scene.headers["reader"], "documents_text", id=scene.green, limit=5000)
    )
    assert asked_more["text"] == TEXT[:100]
    second = data(
        await call(
            api, scene.headers["reader"], "documents_text", id=scene.green, offset=100, limit=10
        )
    )
    assert second["text"] == TEXT[100:110] and second["next_offset"] == 110
    end = data(
        await call(
            api, scene.headers["reader"], "documents_text", id=scene.green, offset=len(TEXT) - 3
        )
    )
    assert end["text"] == TEXT[-3:] and "next_offset" not in end
    for actor, which in [("stranger", scene.green), ("reader", scene.yellow)]:
        assert "not found" in error(
            await call(api, scene.headers[actor], "documents_text", id=which)
        )
    bad = await call(api, scene.headers["reader"], "documents_text", id=scene.green, offset=-1)
    assert bad.is_error


async def test_a_document_without_text_says_so(api: Api, scene: Scene) -> None:
    await api.container.object_store.delete(text_key(DocumentId(UUID(scene.green))))
    result = await call(api, scene.headers["owner"], "documents_text", id=scene.green)
    assert "no text yet" in error(result)


async def test_tags_list_gives_each_tag_as_its_path_by_scope(api: Api, scene: Scene) -> None:
    admin = await api.admin()
    master = api.services.master_data
    zeta = await master.create_tag(Actor(admin.id), "Zeta")
    await master.create_tag(Actor(admin.id), "alpha")
    await master.create_tag(Actor(admin.id), "Child", parent_id=zeta.id)
    await master.create_tag(Actor(admin.id), "Insurer", scope=TagScope.CONTACT)
    tags = data(await call(api, scene.headers["read_token"], "tags_list"))
    assert tags == {"document": ["alpha", "Zeta", "Zeta / Child"], "contact": ["Insurer"]}
    groups = data(await call(api, scene.headers["read_token"], "tags_list", scope="contact"))
    assert groups == {"contact": ["Insurer"]}
    # A closed tag and the tags below it stand apart, not to be set again.
    await master.change_tag(Actor(admin.id), zeta.id, closed=True)
    tags = data(await call(api, scene.headers["read_token"], "tags_list", scope="document"))
    assert tags == {"document": ["alpha"], "closed": ["Zeta", "Zeta / Child"]}


# --- search -------------------------------------------------------------------------------------


def shorts(*ids: str) -> set[str]:
    """The short ids MCP names the documents `ids` by."""
    return {short_id(UUID(id)) for id in ids}


async def found(api: Api, headers: dict[str, str], **arguments: Any) -> set[str]:
    ids: set[str] = set()
    offset: int | None = 0
    while offset is not None:
        page = data(
            await call(
                api, headers, "documents_search", query="pdf", limit=1, offset=offset, **arguments
            )
        )
        ids |= {item["id"] for item in page.get("items", [])}
        offset = page.get("next_offset")
    return ids


async def test_search_finds_what_the_caller_may_read(api: Api, scene: Scene) -> None:
    everything = shorts(scene.green, scene.yellow, scene.processing)
    assert await found(api, scene.headers["owner"]) == everything
    assert await found(api, scene.headers["read_token"]) == everything
    assert await found(api, scene.headers["reader"]) == shorts(scene.green)
    assert await found(api, scene.headers["stranger"]) == set()
    page = data(await call(api, scene.headers["reader"], "documents_search", query="pdf"))
    item = page["items"][0]
    assert {item["id"]} == shorts(scene.green) and item["access"] == "read"
    assert set(item) >= {"title", "snippet", "lane"}
    assert isinstance(item["snippet"], str)
    assert "semantic" in page  # false says something, unlike null or empty
    nothing = data(await call(api, scene.headers["stranger"], "documents_search", query="pdf"))
    assert "items" not in nothing and "next_offset" not in nothing


async def test_search_filters_by_name(api: Api, scene: Scene) -> None:
    admin = await api.admin()
    master = api.services.master_data
    energy = await master.create_tag(Actor(admin.id), "Energie")
    tag = await master.create_tag(Actor(admin.id), "Strom", parent_id=energy.id)
    await master.create_tag(Actor(admin.id), "Gruppe", scope=TagScope.CONTACT)

    await api.services.documents.change_metadata(
        Actor(scene.owner.id),
        DocumentId(UUID(scene.green)),
        DocumentChanges(tag_ids=frozenset({tag.id})),
    )
    indexing = api.services.indexing
    assert indexing is not None
    await indexing.reconcile()
    await builders.drain(indexing)
    assert await found(api, scene.headers["owner"], tags=["strom"]) == shorts(scene.green)
    # A tag finds the documents with a tag below it.
    assert await found(api, scene.headers["owner"], tags=["Energie"]) == shorts(scene.green)
    unknown = await call(
        api, scene.headers["owner"], "documents_search", query="pdf", tags=["Nope"]
    )
    assert "no tag named 'Nope'" in error(unknown)
    # Groups are no document tags.
    group = await call(
        api, scene.headers["owner"], "documents_search", query="pdf", tags=["Gruppe"]
    )
    assert "no tag named 'Gruppe'" in error(group)
    unknown = await call(
        api, scene.headers["owner"], "documents_search", query="pdf", contact="Nope"
    )
    assert "no contact named 'Nope'" in error(unknown)


async def test_search_filters_by_topics(api: Api, scene: Scene) -> None:
    """Several topics: the documents with one of them, each with the topics below it."""
    admin = await api.admin()
    master = api.services.master_data
    work = await master.create_tag(Actor(admin.id), "Arbeit", scope=TagScope.TOPIC)
    insurance = await master.create_tag(Actor(admin.id), "Versicherung", scope=TagScope.TOPIC)
    health = await master.create_tag(
        Actor(admin.id), "Krankenversicherung", scope=TagScope.TOPIC, parent_id=insurance.id
    )
    nord = await master.create_contact(Actor(admin.id), "Nord", topic_ids=[work.id, health.id])
    for which, topic in ((scene.green, work), (scene.yellow, health)):
        await api.services.documents.change_metadata(
            Actor(scene.owner.id),
            DocumentId(UUID(which)),
            DocumentChanges(contact_id=nord.id, topic_id=topic.id),
        )
    indexing = api.services.indexing
    assert indexing is not None
    await indexing.reconcile()
    await builders.drain(indexing)
    owner = scene.headers["owner"]
    assert await found(api, owner, topics=["arbeit"]) == shorts(scene.green)
    assert await found(api, owner, topics=["Versicherung"]) == shorts(scene.yellow)
    assert await found(api, owner, topics=["Arbeit", "Krankenversicherung"]) == shorts(
        scene.green, scene.yellow
    )
    page = data(await call(api, owner, "documents_search", query="pdf", topics=["Arbeit"]))
    assert page["items"][0]["topic"] == "Arbeit"
    assert "no topic named 'Nope'" in error(
        await call(api, owner, "documents_search", query="pdf", topics=["Nope"])
    )


async def test_search_without_an_index_says_so() -> None:
    async with api_with(replaced={"search": None}, mcp=True) as api, running(api.app):
        user = await api.user()
        result = await call(api, auth(user), "documents_search", query="anything")
    assert "search is not available" in error(result)


# --- changing -----------------------------------------------------------------------------------


async def test_documents_update_changes_what_is_given(api: Api, scene: Scene) -> None:
    admin = await api.admin()
    master = api.services.master_data
    await master.create_contact(Actor(admin.id), "Stadtwerke")
    await master.create_tag(Actor(admin.id), "Strom")
    await master.create_tag(Actor(admin.id), "Wohnung")
    await master.create_field(Actor(admin.id), "Zählerstand", FieldType.NUMBER)
    result = data(
        await call(
            api,
            scene.headers["writer"],
            "documents_update",
            id=scene.green,
            title="Strom März",
            contact="stadtwerke",
            tags=["Strom", "wohnung"],
            document_date="2026-03-31",
            fields={"zählerstand": "1234.5"},
        )
    )
    assert result["access"] == "edit"
    assert result["set"] == {
        "title": "Strom März",
        "contact": "Stadtwerke",
        "tags": ["Strom", "Wohnung"],
        "document_date": "2026-03-31",
        "Zählerstand": "1234.5",
    }
    assert "removed" not in result

    # What is left out stays; tags are replaced as a whole; null removes.
    again = data(
        await call(
            api,
            scene.headers["owner"],
            "documents_update",
            id=scene.green,
            tags=["Strom"],
            contact=None,
            document_date=None,
            fields={"Zählerstand": None},
        )
    )
    assert again["set"] == {"tags": ["Strom"]}
    assert again["removed"] == ["contact", "document_date", "Zählerstand"]
    kept = data(await call(api, scene.headers["owner"], "documents_get", id=scene.green))
    assert kept["title"] == "Strom März" and "contact" not in kept
    # The same change as over REST.
    rest = (
        await api.client.get(f"{PREFIX}/documents/{scene.green}", headers=auth(scene.owner))
    ).json()
    assert rest["title"] == "Strom März" and rest["contact_id"] is None


async def test_a_change_carries_the_token(api: Api, scene: Scene) -> None:
    """The verdicts name the token the change came through
    (`.knowledge/decisions/2026-11-01-mcp.md`, decision 11), as over REST."""
    changed = await call(
        api, scene.headers["owner"], "documents_update", id=scene.green, document_date="2026-03-31"
    )
    data(changed)
    async with api.container.unit_of_work() as uow:
        verdicts = await uow.processing_facts.verdicts(DocumentId(UUID(scene.green)))
    assert verdicts
    assert {None if verdict.via is None else verdict.via.name for verdict in verdicts} == {"tests"}


async def test_the_topic_is_read_and_set_by_its_name(api: Api, scene: Scene) -> None:
    admin = await api.admin()
    master = api.services.master_data
    work = await master.create_tag(Actor(admin.id), "Arbeit", scope=TagScope.TOPIC)
    other = await master.create_tag(Actor(admin.id), "Girokonto", scope=TagScope.TOPIC)
    await master.create_contact(Actor(admin.id), "Nord", topic_ids=[work.id])
    writer = scene.headers["writer"]
    result = data(
        await call(api, writer, "documents_update", id=scene.green, contact="nord", topic="arbeit")
    )
    assert result["set"] == {"contact": "Nord", "topic": "Arbeit"}
    document = data(await call(api, scene.headers["reader"], "documents_get", id=scene.green))
    assert document["topic"] == "Arbeit"
    # Only one the contact enables; a tag is no topic; null removes it.
    assert "does not enable" in error(
        await call(api, writer, "documents_update", id=scene.green, topic=other.name)
    )
    assert "no topic named" in error(
        await call(api, writer, "documents_update", id=scene.green, topic="Strom")
    )
    cleared = data(await call(api, writer, "documents_update", id=scene.green, topic=None))
    assert cleared["removed"] == ["topic"]
    topics = data(await call(api, writer, "tags_list", scope="topic"))
    assert topics == {"topic": ["Arbeit", "Girokonto"]}


async def test_documents_update_needs_a_read_write_token_and_write_access(
    api: Api, scene: Scene
) -> None:
    refused = await call(
        api, scene.headers["read_token"], "documents_update", id=scene.green, title="X"
    )
    assert "may only read" in error(refused)
    no_write = await call(
        api, scene.headers["reader"], "documents_update", id=scene.green, title="X"
    )
    assert "only editors and admins change this document" in error(no_write)
    hidden = await call(
        api, scene.headers["stranger"], "documents_update", id=scene.green, title="X"
    )
    assert "not found" in error(hidden)
    unchanged = (
        await api.client.get(f"{PREFIX}/documents/{scene.green}", headers=auth(scene.owner))
    ).json()
    assert unchanged["title"] != "X"


async def test_documents_update_refuses_unknown_names_and_bad_values(
    api: Api, scene: Scene
) -> None:
    admin = await api.admin()
    await api.services.master_data.create_field(Actor(admin.id), "Betrag", FieldType.AMOUNT)
    owner = scene.headers["owner"]
    cases: list[tuple[dict[str, Any], str]] = [
        ({"contact": "Nobody"}, "no contact named 'Nobody'"),
        ({"document_type": "Nothing"}, "no document type named 'Nothing'"),
        ({"tags": ["Missing"]}, "no tag named 'Missing'"),
        ({"fields": {"Unknown": 1}}, "no field named 'Unknown'"),
        ({"fields": {"Betrag": "lots"}}, "does not accept"),
        ({"title": ""}, ""),
    ]
    for arguments, message in cases:
        result = await call(api, owner, "documents_update", id=scene.green, **arguments)
        assert message in error(result), arguments


async def test_documents_update_returns_the_document_and_the_rules_report(
    api: Api, scene: Scene
) -> None:
    result = data(
        await call(api, scene.headers["owner"], "documents_update", id=scene.green, title="Z")
    )
    assert result["id"] == shorts(scene.green).pop() and result["set"] == {"title": "Z"}
    assert result.get("rules", []) == []


async def test_an_editor_whose_change_files_the_document_away_learns_nothing_more(
    api: Api,
) -> None:
    admin, owner, editor = await api.admin(), await api.user(), await api.user()
    o = auth(owner)
    acme = await post(api, "/contacts", {"name": "ACME"}, auth(admin))
    shared = await post(api, "/spaces", {"name": "Shared"}, o)
    private = await post(api, "/spaces", {"name": "Private"}, o)
    response = await api.client.put(
        f"{PREFIX}/spaces/{shared['id']}/members/{editor.id}",
        json={"role": "edit"},
        headers=o,
    )
    assert response.status_code < 300, response.text
    # A rule of the owner's personal space files arrivals into the shared space; a rule of the
    # shared space files a document of ACME into the private one.
    for name, triggers, condition, space, of in (
        ("Shared", ["ingest"], {"field": "channel", "op": "is", "value": "api"}, shared, None),
        (
            "Private",
            ["change"],
            {"field": "contact", "op": "is", "value": acme["id"]},
            private,
            shared,
        ),
    ):
        await post(
            api,
            "/rules",
            {
                "name": name,
                "triggers": triggers,
                "conditions": {"all": [condition]},
                "actions": [{"type": "set_space", "space_id": space["id"]}],
                **({} if of is None else {"space_id": of["id"]}),
            },
            o,
        )
    id = await upload(api, o)

    result = await call(api, auth(editor), "documents_update", id=id, contact="ACME")

    assert data(result) == {"id": shorts(id).pop(), "filed_away": True}
    assert "not found" in error(await call(api, auth(editor), "documents_get", id=id))
    owners = data(await call(api, o, "documents_update", id=id, title="Seen by the owner"))
    assert owners["set"] == {"title": "Seen by the owner"}
    assert "rules" not in owners  # no change that triggers it


async def test_expected_list_names_the_series_one_may_read(api: Api, scene: Scene) -> None:
    """Read only: the scene's documents make no series."""
    found = data(await call(api, scene.headers["owner"], "expected_list"))
    assert found == {}


async def test_an_upload_token_gets_no_tool(api: Api, scene: Scene) -> None:
    """A token of the scope `upload` sends shared files from a phone; MCP is closed to it."""
    _, token = await api.services.auth.create_api_token(
        Actor(scene.owner.id), "shortcut", TokenScope.UPLOAD
    )
    response = await api.client.post(
        f"{PREFIX}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "this API token may only upload documents"
    assert response.json()["reason"]["code"] == "upload_only_token"


async def test_proposals_list_names_a_title_only_with_documents_read(api: Api) -> None:
    admin = await api.admin("admin")
    document = await upload(api, auth(admin))
    body = {"kind": "contact", "name": "Example Utilities", "document_id": document}
    made = await api.client.post(f"{PREFIX}/proposals", json=body, headers=auth(admin))
    assert made.status_code == 201, made.text
    decider = {TokenRight.MASTER_DATA_READ, TokenRight.MANAGE_CONTACTS_CREATE}
    _, token = await api.services.auth.create_api_token(Actor(admin.id), "md", frozenset(decider))
    (listed,) = data(await call(api, bearer(token), "proposals_list"))["proposals"]
    assert "documents" not in listed and listed["other_documents"] == 1
    _, reading = await api.services.auth.create_api_token(
        Actor(admin.id), "read", frozenset({*decider, TokenRight.DOCUMENTS_READ})
    )
    (titled,) = data(await call(api, bearer(reading), "proposals_list"))["proposals"]
    assert [item["title"] for item in titled["documents"]] == ["Bill 2026"]
