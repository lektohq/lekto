"""The rights matrix over HTTP: every actor against every endpoint on a document, a space, master
data or a user. Each case on a document runs on a fresh scene.

Actors: the owner (who made the shared space and edits it); a reader of it (`read`); a second
editor of it (`writer`, `edit`); a stranger; an admin (no member); the owner's `read` token; an
expired token; a revoked token; a deactivated user who was an editor; a deactivated admin. Each
acts with an API token. What needs a session is asked by the five who can sign in as well, signed
in (`signed_in`).

Documents in the shared space: green (its readers see it), yellow and in processing (its
editors and admins only). Who uploaded a document has no rights for it. Admins have every
right and see everything; lists show their reach unless they ask for all
users. Hidden documents and spaces are "not found" (404), exactly as missing ones.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`.
"""

import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID

import httpx2
import pytest

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.auth import RIGHT_KEY, SESSION
from lekto.composition.openapi import openapi_document
from lekto.core.domain.encoding import base64url
from lekto.core.domain.ids import new_id
from lekto.core.domain.rights import Actor
from tests.contracts.images import image
from tests.unit.adapters.rest.support import (
    ACTORS,
    DENIED,
    PEOPLE,
    Api,
    Scene,
    build_scene,
    file_part,
    ids_of,
    listed_ids,
    unique_pdf,
    upload,
)


@pytest.fixture
def api(vision_api: Api) -> Api:
    """With a vision language model (`conftest.vision_api`)."""
    return vision_api


@dataclass(frozen=True)
class Call:
    """A request on a document (`suffix` after its path, `{before}` in it for what `before`
    gave): `body` as JSON (or made from the scene and what `before` gave), `files` as a
    multipart form; `before` prepares the scene as its owner (a fact, a related document)."""

    method: str
    suffix: str = ""
    body: Any = None
    files: Callable[[], Any] | None = None
    before: Callable[[Scene, str], Awaitable[Any]] | None = None

    async def __call__(
        self, scene: Scene, client: httpx2.AsyncClient, headers: dict[str, str], which: str
    ) -> httpx2.Response:
        prepared = None if self.before is None else await self.before(scene, which)
        suffix = self.suffix.format(before=prepared)
        url = f"{PREFIX}/documents/{scene.document(which)}{suffix}"
        if self.files is not None:
            return await client.request(self.method, url, files=self.files(), headers=headers)
        payload = self.body(scene, prepared) if callable(self.body) else self.body
        return await client.request(self.method, url, json=payload, headers=headers)


doc = Call


async def another(scene: Scene, which: str) -> str:
    """Another document in the shared space, which the owner uploads after `which`."""
    return await upload(
        scene.api,
        scene.headers["owner"],
        content=unique_pdf("another"),
        filename="another.pdf",
        space=str(scene.shared.id),
    )


async def related(scene: Scene, which: str) -> str:
    """`another`, which the owner related with `which`."""
    other = await another(scene, which)
    response = await scene.api.client.post(
        f"{PREFIX}/documents/{scene.document(which)}/relations",
        json={"document_id": other},
        headers=scene.headers["owner"],
    )
    assert response.status_code == 200, response.text
    return other


async def with_fact(scene: Scene, which: str) -> str:
    """The reference of a customer number the owner added to `which` as a fact."""
    response = await scene.api.client.post(
        f"{PREFIX}/documents/{scene.document(which)}/facts/decisions",
        json=FACT,
        headers=scene.headers["owner"],
    )
    assert response.status_code == 200, response.text
    return scene.api.container.refs.seal(FACT["value"], context=FACT["kind"])


def ahead(scene: Scene) -> str:
    """A day a week after today, by the scene's clock."""
    return str(scene.api.clock.now().date() + timedelta(days=7))


FACT = {"action": "add", "kind": "customer_number", "value": "12345"}
PARTS = json.dumps([{"pages": [{"page": 1, "rotate": 90}], "replaces": True}])


HIDDEN = {"stranger": 404}

# Each actor who may read the green document reads it.
READ_ALL: Mapping[str, int] = MappingProxyType(
    {
        "owner": 200,
        "reader": 200,
        "writer": 200,
        "read_token": 200,
        "admin": 200,
        **HIDDEN,
        **DENIED,
    }
)


def editors(done: int, *, read_token: int = 403) -> Mapping[str, int]:
    """What only its editors and admins may do with the green document, done with `done`; the
    owner's read token may do it if it only reads (`read_token`)."""
    return MappingProxyType(
        {
            "owner": done,
            "reader": 403,
            "writer": done,
            "read_token": read_token,
            "admin": done,
            **HIDDEN,
            **DENIED,
        }
    )


# For the green document in the shared space.
GREEN: dict[str, tuple[Call, Mapping[str, int]]] = {
    "read": (doc("GET"), READ_ALL),
    "original": (doc("GET", "/original"), READ_ALL),
    "archive": (doc("GET", "/archive"), READ_ALL),
    "preview": (doc("GET", "/preview"), READ_ALL),
    "text": (doc("GET", "/text"), READ_ALL),
    "structure": (doc("GET", "/structure"), READ_ALL),
    "page": (doc("GET", "/pages/1"), READ_ALL),
    "files": (doc("GET", "/files"), READ_ALL),
    "change": (
        doc("PATCH", body={"title": "Changed"}),
        {
            "owner": 200,
            "reader": 403,
            "writer": 200,
            "read_token": 403,
            "admin": 200,
            **HIDDEN,
            **DENIED,
        },
    ),
    "dry_run": (
        doc("POST", "/dry-run", {"title": "Changed"}),
        {
            "owner": 200,
            "reader": 403,
            "writer": 200,
            "read_token": 200,  # the owner's: a dry run stores nothing (`x-reads`)
            "admin": 200,
            **HIDDEN,
            **DENIED,
        },
    ),
    "move": (
        doc("POST", "/move", lambda scene, _: {"space_id": str(scene.own_space.id)}),
        {
            "owner": 204,
            "reader": 403,
            "writer": 404,  # the owner's private space is none of theirs
            "stranger": 404,
            "admin": 204,  # admins move any document into any space
            "read_token": 403,
            **DENIED,
        },
    ),
    "delete": (
        doc("DELETE"),
        {
            "owner": 204,
            "reader": 403,
            "writer": 204,
            "read_token": 403,
            "admin": 204,
            **HIDDEN,
            **DENIED,
        },
    ),
    "log": (
        doc("GET", "/log"),
        {
            "owner": 200,
            "reader": 403,
            "writer": 200,
            "read_token": 200,
            "admin": 200,
            **HIDDEN,
            **DENIED,
        },
    ),
    "exchanges": (
        doc("GET", "/exchanges/signal_llm"),
        {
            "owner": 200,
            "reader": 403,
            "writer": 200,
            "read_token": 200,
            "admin": 200,
            **HIDDEN,
            **DENIED,
        },
    ),
    # Only on a document in the trash, or held for one there: refused on the green one.
    "restore": (
        doc("POST", "/restore"),
        {
            "owner": 409,
            "reader": 403,
            "writer": 409,
            "read_token": 403,
            "admin": 409,
            **HIDDEN,
            **DENIED,
        },
    ),
    "accept": (
        doc("POST", "/accept"),
        {
            "owner": 409,
            "reader": 403,
            "writer": 409,
            "read_token": 403,
            "admin": 409,
            **HIDDEN,
            **DENIED,
        },
    ),
    "discard": (
        doc("POST", "/discard"),
        {
            "owner": 409,
            "reader": 403,
            "writer": 409,
            "read_token": 403,
            "admin": 409,
            **HIDDEN,
            **DENIED,
        },
    ),
    "retry": (
        doc("POST", "/retry"),
        {
            "owner": 409,
            "reader": 403,
            "writer": 409,
            "read_token": 403,
            "admin": 409,
            **HIDDEN,
            **DENIED,
        },
    ),
    "reprocess": (
        doc("POST", "/reprocess", {"from_node": "parse"}),
        {
            "owner": 202,
            "reader": 403,
            "writer": 202,
            "read_token": 403,
            "admin": 202,
            **HIDDEN,
            **DENIED,
        },
    ),
    "review": (
        doc("GET", "/review"),
        {
            "owner": 200,
            "reader": 403,
            "writer": 200,
            "read_token": 200,
            "admin": 200,
            **HIDDEN,
            **DENIED,
        },
    ),
    "versions": (
        doc("POST", "/versions", files=lambda: file_part("v2.pdf", unique_pdf("v2"))),
        editors(202),
    ),
    "version_original": (doc("GET", "/versions/1/original"), READ_ALL),
    "edit": (
        doc(
            "POST",
            "/edit",
            files=lambda: [("parts", (None, PARTS))],
        ),
        editors(202),
    ),
    "edit_pages": (
        doc("POST", "/edit/pages", files=lambda: file_part("more.pdf", unique_pdf("more"))),
        editors(200),
    ),
    "vision": (doc("POST", "/vision"), editors(202)),
    "reading": (doc("GET", "/reading"), editors(200, read_token=200)),
    "facts": (doc("GET", "/facts"), READ_ALL),
    "decide_fact": (doc("POST", "/facts/decisions", FACT), editors(200)),
    "place": (
        doc("GET", "/places/customer_number/{before}", before=with_fact),
        READ_ALL,
    ),
    "origin": (doc("GET", "/origin"), READ_ALL),
    "search_places": (doc("POST", "/search-places", {"q": "green"}), READ_ALL),
    "relations": (doc("GET", "/relations"), READ_ALL),
    "series": (doc("GET", "/series"), READ_ALL),
    "relate": (
        doc(
            "POST",
            "/relations",
            lambda scene, other: {"document_id": other},
            before=another,
        ),
        editors(200),
    ),
    "unrelate": (doc("DELETE", "/relations/{before}", before=related), editors(200)),
    "resubmission": (doc("GET", "/resubmission"), editors(200, read_token=200)),
    "resubmit": (doc("PUT", "/resubmission", lambda scene, _: {"day": ahead(scene)}), editors(200)),
    "remove_resubmission": (doc("DELETE", "/resubmission"), editors(204)),
    # Only with a resubmission due: refused on the green one, which has none.
    "later": (
        doc("POST", "/resubmission/later", lambda scene, _: {"day": ahead(scene)}),
        editors(409),
    ),
    "retention": (doc("GET", "/retention"), READ_ALL),
    "keep": (doc("PUT", "/retention", {"never": True}), editors(200)),
    "reset_retention": (doc("DELETE", "/retention"), editors(200)),
    "hide": (doc("PUT", "/hidden"), editors(204)),
    "unhide": (doc("DELETE", "/hidden"), editors(204)),
    "confirm": (
        doc("POST", "/confirm", {}),
        {
            "owner": 409,
            "reader": 403,
            "writer": 409,
            "read_token": 403,
            "admin": 409,
            **HIDDEN,
            **DENIED,
        },
    ),
}

# The routes whose rights other tests check, here or in another file, and which.
ELSEWHERE = {
    ("PUT", "/documents/{id}/seen"): "test_seen_is_marked_by_whoever_reads_the_document",
    ("DELETE", "/documents/{id}/seen"): "test_seen_is_marked_by_whoever_reads_the_document",
    ("PUT", "/contacts/{id}/logo"): "test_a_contacts_logo_is_read_by_all_and_changed_by_admins",
    ("GET", "/contacts/{id}/logo"): "test_a_contacts_logo_is_read_by_all_and_changed_by_admins",
    ("DELETE", "/contacts/{id}/logo"): "test_a_contacts_logo_is_read_by_all_and_changed_by_admins",
}

MATRIX_PREFIXES = (
    "/documents/{id}",
    "/spaces",
    "/contacts",
    "/document-types",
    "/tags",
    "/fields",
    "/users",
    "/roles",
)
"""The paths the matrix holds: each with what lies below it."""


def test_every_route_of_the_matrix_is_in_it(api: Api) -> None:
    """A route below one of `MATRIX_PREFIXES` whose rights no case checks fails; every prefix
    has routes; every test `ELSEWHERE` names is a test of this module."""
    for name in ELSEWHERE.values():
        assert name.startswith("test_") and callable(globals().get(name)), name
    tried = [
        (call.method, f"/documents/{{id}}{call.suffix.format(before='x')}")
        for call, _ in GREEN.values()
    ]
    tried += [(at.method, at.path) for at, _ in BEYOND.values()]
    tried += list(ELSEWHERE)
    checked: dict[str, int] = dict.fromkeys(MATRIX_PREFIXES, 0)
    missing = []
    for full, operations in api.app.openapi()["paths"].items():
        path = full.removeprefix(PREFIX)
        prefix = next((p for p in MATRIX_PREFIXES if path == p or path.startswith(f"{p}/")), None)
        if prefix is None:
            continue
        pattern = re.compile(re.sub(r"\\{[a-z_]+\\}", "[^/]+", re.escape(path)))
        for method in operations:
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            checked[prefix] += 1
            if not any(m == method.upper() and pattern.fullmatch(t) for m, t in tried):
                missing.append(f"{method.upper()} {path}")
    assert missing == []
    assert all(checked.values()), checked
    assert sum(checked.values()) > 90, checked


CASES = [
    pytest.param(name, actor, expected.get(actor), id=f"{name}-{actor}")
    for name, (_, expected) in GREEN.items()
    for actor in ACTORS
]


@pytest.mark.parametrize(("operation", "actor", "expected"), CASES)
async def test_green_document(api: Api, operation: str, actor: str, expected: int) -> None:
    scene = await build_scene(api)
    call, _ = GREEN[operation]
    response = await call(scene, api.client, scene.headers[actor], "green")
    assert response.status_code == expected, response.text
    if actor in HIDDEN:
        assert response.json()["detail"] == f"document {scene.green} not found"


HIDDEN_FROM_READERS = [
    "read",
    "original",
    "archive",
    "preview",
    "text",
    "structure",
    "page",
    "files",
    "change",
    "dry_run",
    "delete",
    "log",
    "exchanges",
    "review",
]


@pytest.mark.parametrize("which", ["yellow", "processing"])
@pytest.mark.parametrize("operation", HIDDEN_FROM_READERS)
async def test_yellow_and_processing_documents_are_the_editors_and_admins(
    api: Api, which: str, operation: str
) -> None:
    scene = await build_scene(api)
    call, _ = GREEN[operation]
    for actor in ("reader", "stranger"):
        response = await call(scene, api.client, scene.headers[actor], which)
        assert response.status_code == 404, (actor, response.text)
        assert response.json()["detail"] == f"document {scene.document(which)} not found"
    for actor in ("owner", "writer", "admin"):
        response = await call(scene, api.client, scene.headers[actor], which)
        if which == "processing" and operation in {"archive", "preview", "page"}:
            assert response.status_code == 404  # not made yet
        elif which == "processing" and operation in {"text", "structure"}:
            assert response.status_code == 409  # not parsed yet
        else:
            assert response.status_code in {200, 204}, (actor, response.text)
        if operation == "delete":
            break  # gone for the admin as well


async def test_the_inbox_is_the_editors_and_all_of_them_for_admins(api: Api) -> None:
    """The documents in processing, yellow and new (green by itself, the green one) in the
    spaces a user edits; reading a space never brings one in; admins have every user's with
    `all_users`."""
    scene = await build_scene(api)
    open = [scene.yellow, scene.processing, scene.green]  # by group: yellow, processing, new
    for actor, expected in [("owner", open), ("read_token", open), ("writer", open)] + [
        (actor, []) for actor in ("reader", "stranger", "admin")
    ]:
        response = await api.client.get(f"{PREFIX}/inbox", headers=scene.headers[actor])
        assert response.status_code == 200, response.text
        assert ids_of(response) == expected, actor
        order = await api.client.get(f"{PREFIX}/inbox/order", headers=scene.headers[actor])
        assert [place["id"] for place in order.json()["places"]] == expected, actor
        summary = await api.client.get(f"{PREFIX}/inbox/summary", headers=scene.headers[actor])
        assert summary.json()["open"] == len(expected), actor
    every = await api.client.get(
        f"{PREFIX}/inbox", params={"all_users": True}, headers=scene.headers["admin"]
    )
    assert ids_of(every) == open
    for path, method in INBOX_LISTS:
        for actor in ("owner", "reader", "stranger", "read_token"):
            response = await api.client.request(
                method, path, params={"all_users": True}, headers=scene.headers[actor]
            )
            assert response.status_code == 403, (path, actor)
        for actor in DENIED:
            response = await api.client.request(method, path, headers=scene.headers[actor])
            assert response.status_code == 401, (path, actor)
    confirm = doc("POST", "/confirm", {})
    for actor in ("reader", "stranger"):
        response = await confirm(scene, api.client, scene.headers[actor], "yellow")
        assert response.status_code == 404, actor
    denied = await confirm(scene, api.client, scene.headers["read_token"], "yellow")
    assert denied.status_code == 403
    by_editor = await confirm(scene, api.client, scene.headers["writer"], "yellow")
    assert by_editor.status_code == 202, by_editor.text


# Every operation that takes `all_users`, with a request it can be sent as (a body or query
# parameters it needs besides): admins only, whatever the actor's rights otherwise.
ALL_USERS: Mapping[tuple[str, str], Mapping[str, Any]] = MappingProxyType(
    {
        ("GET", "/contacts"): {},
        ("GET", "/document-types"): {},
        ("GET", "/tags"): {},
        ("GET", "/fields"): {},
        ("GET", "/spaces"): {},
        ("GET", "/rules"): {},
        ("GET", "/documents"): {},
        ("GET", "/documents/order"): {},
        ("GET", "/documents/count"): {},
        ("GET", "/documents/facets"): {},
        ("GET", "/documents/sums"): {"params": {"sum_field_id": str(UUID(int=1))}},
        ("GET", "/documents/stream"): {},
        ("GET", "/documents/trash"): {},
        ("GET", "/documents/trash/count"): {},
        ("POST", "/documents/search"): {"json": {"q": "invoice"}},
        ("POST", "/documents/bulk"): {
            "json": {"action": {"kind": "reprocess", "from_node": "ocr"}}
        },
        ("GET", "/inbox"): {},
        ("GET", "/inbox/order"): {},
        ("GET", "/inbox/summary"): {},
        ("POST", "/inbox/seen"): {},
        ("GET", "/expected"): {},
    }
)


def test_every_operation_with_all_users_is_in_the_list() -> None:
    paths: dict[str, dict[str, Any]] = openapi_document()["paths"]  # type: ignore[assignment]
    found = {
        (method.upper(), path.removeprefix(PREFIX))
        for path, item in paths.items()
        for method, operation in item.items()
        if any(
            parameter.get("name") == "all_users" for parameter in operation.get("parameters", [])
        )
    }
    assert found == set(ALL_USERS)


@pytest.mark.parametrize(("method", "path"), sorted(ALL_USERS))
async def test_all_users_is_for_admins(api: Api, method: str, path: str) -> None:
    scene = await build_scene(api)
    request = {**ALL_USERS[method, path]}
    request["params"] = {**request.get("params", {}), "all_users": True}
    for actor in ("owner", "reader", "stranger", "read_token"):
        response = await api.client.request(
            method, f"{PREFIX}{path}", headers=scene.headers[actor], **request
        )
        assert response.status_code == 403, (actor, response.text)
    for actor in DENIED:
        response = await api.client.request(
            method, f"{PREFIX}{path}", headers=scene.headers[actor], **request
        )
        assert response.status_code == 401, actor


INBOX_LISTS = [
    (f"{PREFIX}/inbox", "GET"),
    (f"{PREFIX}/inbox/order", "GET"),
    (f"{PREFIX}/inbox/summary", "GET"),
    (f"{PREFIX}/inbox/seen", "POST"),
]

# Seen and new again: whoever reads the document (it counts for an inbox it can stand in).
SEEN = {
    "owner": 204,
    "reader": 204,
    "writer": 204,
    "read_token": 403,
    "admin": 204,
    **HIDDEN,
    **DENIED,
}


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
@pytest.mark.parametrize("which", ["green", "yellow", "processing"])
async def test_seen_is_marked_by_whoever_reads_the_document(
    api: Api, method: str, which: str
) -> None:
    scene = await build_scene(api)
    call = doc(method, "/seen")
    hidden = which != "green"
    for actor in ACTORS:
        expected = SEEN[actor]
        if hidden and actor == "reader":
            expected = 404
        response = await call(scene, api.client, scene.headers[actor], which)
        assert response.status_code == expected, (actor, response.text)


async def test_hidden_and_missing_documents_look_alike(api: Api) -> None:
    scene = await build_scene(api)
    missing = "01999d5e-8a7f-7c1e-b6a3-2f4d5e6f7a8b"
    for which, id in (("hidden", scene.yellow), ("missing", missing)):
        response = await api.client.get(f"{PREFIX}/documents/{id}", headers=scene.headers["reader"])
        assert response.status_code == 404, which
        assert response.json() == {
            "type": "about:blank",
            "title": "Not Found",
            "status": 404,
            "detail": f"document {id} not found",
            "reason": {"code": "not_found", "params": {"kind": "document", "id": id}},
        }


# --- lists, filters, pages ----------------------------------------------------------------------


async def listed(scene: Scene, actor: str, **params: Any) -> set[str]:
    return set(await listed_ids(scene.api, scene.headers[actor], **params))


async def test_lists_show_only_readable_documents(api: Api) -> None:
    scene = await build_scene(api)
    everything = {scene.green, scene.yellow, scene.processing}
    assert await listed(scene, "owner") == everything
    assert await listed(scene, "read_token") == everything
    assert await listed(scene, "writer") == everything  # editors see every lane
    assert await listed(scene, "reader") == {scene.green}
    assert await listed(scene, "reader", lane="yellow") == set()
    assert await listed(scene, "reader", lane="processing") == set()
    assert await listed(scene, "reader", space_id=str(scene.shared.id)) == {scene.green}
    for actor in ("stranger", "admin"):
        assert await listed(scene, actor) == set()
        assert await listed(scene, actor, space_id=str(scene.shared.id)) == set()
        assert await listed(scene, actor, contact_id=scene.contact) == set()
    # Admins see every document when they ask for all users; nobody else may ask.
    assert await listed(scene, "admin", all_users=True) == everything
    assert await listed(scene, "admin", all_users=True, lane="yellow") == {scene.yellow}
    for actor in ("owner", "reader", "stranger", "read_token"):
        response = await api.client.get(
            f"{PREFIX}/documents", params={"all_users": True}, headers=scene.headers[actor]
        )
        assert response.status_code == 403, actor
    assert await listed(scene, "owner", lane=["yellow", "processing"]) == {
        scene.yellow,
        scene.processing,
    }
    for actor in ("expired_token", "revoked_token", "deactivated", "deactivated_admin"):
        response = await api.client.get(f"{PREFIX}/documents", headers=scene.headers[actor])
        assert response.status_code == 401


async def test_a_cursor_does_not_reveal_hidden_documents(api: Api) -> None:
    """Paging after a hidden document's id answers as after an id that does not exist, for
    every sort: nothing about the hidden one shows. By arrival, the id alone places the
    page, and only readable documents follow."""
    scene = await build_scene(api)
    reader = scene.headers["reader"]
    hidden, unknown = (base64url(UUID(id).bytes) for id in (scene.yellow, str(new_id())))
    for sort in ("-created_at", "created_at", "title", "-document_date"):
        answers = []
        for cursor in (hidden, unknown):
            response = await api.client.get(
                f"{PREFIX}/documents", params={"cursor": cursor, "sort": sort}, headers=reader
            )
            answers.append((response.status_code, response.json()["detail"]))
        assert answers[0] == answers[1], sort
        assert answers[0][0] == 422, sort
    owner = await api.client.get(
        f"{PREFIX}/documents", params={"cursor": hidden}, headers=scene.headers["owner"]
    )
    assert owner.status_code == 200


# --- event streams ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("actor", "which", "expected"),
    [
        ("reader", "yellow", 404),
        ("reader", "processing", 404),
        ("stranger", "green", 404),
        ("expired_token", "green", 401),
        ("deactivated", "green", 401),
        ("deactivated_admin", "green", 401),
    ],
)
async def test_event_streams_of_one_document(
    api: Api, actor: str, which: str, expected: int
) -> None:
    scene = await build_scene(api)
    response = await api.client.get(
        f"{PREFIX}/events",
        params={"document_id": scene.document(which)},
        headers=scene.headers[actor],
    )
    assert response.status_code == expected


# --- spaces, master data and users -------------------------------------------------------------


@dataclass(frozen=True)
class At:
    """A request on a path below the prefix, not on a document: `{id}` in `path` is what
    `target` makes or names before each call, `{user}` a user made before each call; a `body`
    with a `name` gets a name of its own for each call."""

    method: str
    path: str
    body: Any = None
    target: Callable[[Scene], Awaitable[str]] | None = None

    async def __call__(
        self, scene: Scene, client: httpx2.AsyncClient, headers: dict[str, str]
    ) -> httpx2.Response:
        id = None if self.target is None else await self.target(scene)
        user = str((await scene.api.user()).id) if "{user}" in self.path else None
        url = f"{PREFIX}{self.path.format(id=id, user=user)}"
        return await client.request(self.method, url, json=named(self.body), headers=headers)


def named(body: Any) -> Any:
    """`body` with a name no other call gives."""
    if isinstance(body, dict) and "name" in body:
        return {**body, "name": f"{body['name']} {new_id().hex[:12]}"}
    return body


def made(kind: str, body: Mapping[str, Any]) -> Callable[[Scene], Awaitable[str]]:
    """An item of `kind` (`/contacts`, …) the admin makes with `body`."""

    async def make(scene: Scene) -> str:
        response = await scene.api.client.post(
            f"{PREFIX}/{kind}", json=named(body), headers=scene.headers["admin"]
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    return make


async def shared(scene: Scene) -> str:
    return str(scene.shared.id)


async def owners_account(scene: Scene) -> str:
    """The account of `owner`: the actor `owner` acts on their own account, every other on a
    foreign one."""
    return str(scene.owner.id)


async def a_role(scene: Scene) -> str:
    """A role the admin makes."""
    roles = scene.api.services.roles
    made = await roles.create(Actor(scene.people["admin"].id), f"Role {new_id().hex[:12]}", [])
    return str(made.role.id)


EVERYONE: Mapping[str, int] = MappingProxyType(
    {
        "owner": 200,
        "reader": 200,
        "writer": 200,
        "stranger": 200,
        "admin": 200,
        "read_token": 200,
        **DENIED,
    }
)
NOT_ADMIN = {"owner": 403, "reader": 403, "writer": 403, "stranger": 403, "read_token": 403}


def admins(done: int) -> Mapping[str, int]:
    """What admins alone may do, done with `done`."""
    return MappingProxyType({**NOT_ADMIN, "admin": done, **DENIED})


def signed_in(person: str) -> str:
    """The actor who is `person` in a session, not with their token."""
    return f"{person}, signed in"


SIGNED_IN = [signed_in(person) for person in PEOPLE]


def admins_signed_in(done: int) -> Mapping[str, int]:
    """What admins alone may do, and only in a session: refused to every token, an admin's
    too, and to everyone else who is signed in; done with `done` by the admin who is."""
    sessions = dict.fromkeys(SIGNED_IN, 403)
    return MappingProxyType({**admins(403), **sessions, signed_in("admin"): done})


def space_editors(done: int) -> Mapping[str, int]:
    """What the editors of the shared space and admins may do with it, done with `done`."""
    return MappingProxyType(
        {
            "owner": done,
            "reader": 403,
            "writer": done,
            "stranger": 404,
            "admin": done,
            "read_token": 403,
            **DENIED,
        }
    )


MASTER_DATA = {
    "contacts": {"name": "X"},
    "document-types": {"name": "X"},
    "tags": {"name": "X"},
    "fields": {"name": "X", "data_type": "text"},
}
MAILBOX = {
    "name": "X",
    "username": "office@example.test",
    "oauth": {"provider": "google", "client_id": "lekto", "client_secret": "secret"},
}
PERIOD = {"retention": {"base": "document_date", "shift": {"count": 1, "unit": "years"}}}
TEMPLATE_FIELD = {
    "name": "X",
    "data_type": "text",
    "assignment": "template",
    "template": "{{ title }}",
}

# Master data is read by everyone and changed by admins; its export is for who may change it.
BEYOND: dict[str, tuple[At, Mapping[str, int]]] = {
    **{
        name: row
        for kind, body in MASTER_DATA.items()
        for name, row in {
            f"{kind}_list": (At("GET", f"/{kind}"), EVERYONE),
            f"{kind}_create": (At("POST", f"/{kind}", body), admins(201)),
            f"{kind}_read": (At("GET", f"/{kind}/{{id}}", target=made(kind, body)), EVERYONE),
            f"{kind}_rename": (
                At("PATCH", f"/{kind}/{{id}}", {"name": "Y"}, made(kind, body)),
                admins(200),
            ),
            f"{kind}_delete": (
                At("DELETE", f"/{kind}/{{id}}", target=made(kind, body)),
                admins(204),
            ),
        }.items()
    },
    "contact_identifiers": (
        At(
            "POST",
            "/contacts/{id}/identifiers",
            {"kind": "customer_number", "value": "1234-5678"},
            made("contacts", MASTER_DATA["contacts"]),
        ),
        admins(200),
    ),
    # 503: past the rights, this instance fetches no logos.
    "contact_logo_fetch": (
        At("POST", "/contacts/{id}/logo/fetch", target=made("contacts", MASTER_DATA["contacts"])),
        admins(503),
    ),
    "contact_logos_fetch": (At("POST", "/contacts/logos/fetch"), admins(503)),
    "document_type_fields": (
        At(
            "PUT",
            "/document-types/{id}/fields",
            {"fields": []},
            made("document-types", MASTER_DATA["document-types"]),
        ),
        admins(200),
    ),
    "document_type_outlook": (
        At(
            "POST",
            "/document-types/{id}/retention-outlook",
            PERIOD,
            made("document-types", MASTER_DATA["document-types"]),
        ),
        admins(200),
    ),
    "document_type_export": (
        At(
            "GET",
            "/document-types/{id}/export",
            target=made("document-types", MASTER_DATA["document-types"]),
        ),
        admins(200),
    ),
    "tag_outlook": (
        At("POST", "/tags/{id}/retention-outlook", PERIOD, made("tags", MASTER_DATA["tags"])),
        admins(200),
    ),
    "tag_export": (
        At("GET", "/tags/{id}/export", target=made("tags", MASTER_DATA["tags"])),
        admins(200),
    ),
    # A field's values and computed values on the documents within the caller's reach.
    "field_values": (
        At("GET", "/fields/{id}/values", target=made("fields", MASTER_DATA["fields"])),
        EVERYONE,
    ),
    "field_computed": (
        At("GET", "/fields/{id}/computed", target=made("fields", TEMPLATE_FIELD)),
        EVERYONE,
    ),
    "field_documents_count": (
        At("GET", "/fields/{id}/documents/count", target=made("fields", TEMPLATE_FIELD)),
        admins(200),
    ),
    "field_recompute": (
        At("POST", "/fields/{id}/recompute", target=made("fields", TEMPLATE_FIELD)),
        admins(202),
    ),
    "field_switch_preview": (
        At(
            "POST",
            "/fields/{id}/switch-preview",
            {"template": "{{ title }}"},
            made("fields", MASTER_DATA["fields"]),
        ),
        admins(200),
    ),
    "field_export": (
        At("GET", "/fields/{id}/export", target=made("fields", MASTER_DATA["fields"])),
        admins(200),
    ),
    # Every user lists spaces and makes one; the shared space is its editors' and admins'.
    "spaces_list": (At("GET", "/spaces"), EVERYONE),
    "space_create": (
        At("POST", "/spaces", {"name": "New"}),
        {**{actor: 201 for actor in EVERYONE if actor not in DENIED}, "read_token": 403, **DENIED},
    ),
    "space_read": (
        At("GET", "/spaces/{id}", target=shared),
        {**EVERYONE, "stranger": 404},
    ),
    "space_rename": (At("PATCH", "/spaces/{id}", {"name": "Renamed"}, shared), space_editors(200)),
    # Only an empty space goes: refused for the shared one.
    "space_delete": (At("DELETE", "/spaces/{id}", target=shared), space_editors(409)),
    "space_member": (
        At("PUT", "/spaces/{id}/members/{user}", {"role": "read"}, shared),
        space_editors(200),
    ),
    "space_member_remove": (
        At("DELETE", "/spaces/{id}/members/{user}", target=shared),
        space_editors(200),
    ),
    # Everyone reads every user's name and state; admins manage users.
    "users_list": (At("GET", "/users"), EVERYONE),
    "user_create": (At("POST", "/users", {"username": "new"}), admins(201)),
    "user_read": (At("GET", "/users/{id}", target=owners_account), EVERYONE),
    "user_change": (At("PATCH", "/users/{id}", {}, owners_account), admins(200)),
    # A token changes no role and none of the following. Deleting stops at the owner's spaces
    # and restoring at an account that is not deleted, both after the rights (409).
    "user_role": (
        At("PATCH", "/users/{id}", {"role": "admin"}, owners_account),
        admins_signed_in(200),
    ),
    "user_delete": (At("DELETE", "/users/{id}", target=owners_account), admins_signed_in(409)),
    "user_password": (
        At("POST", "/users/{id}/password", {"password": "a long new password"}, owners_account),
        admins_signed_in(204),
    ),
    "user_totp": (At("DELETE", "/users/{id}/totp", target=owners_account), admins_signed_in(204)),
    "user_oidc": (At("DELETE", "/users/{id}/oidc", target=owners_account), admins_signed_in(200)),
    "user_restore": (
        At("POST", "/users/{id}/restore", target=owners_account),
        admins_signed_in(409),
    ),
    "user_profile": (At("GET", "/users/{id}/profile", target=owners_account), admins(200)),
    "user_profile_change": (
        At("PATCH", "/users/{id}/profile", {"display_name": "Jane"}, owners_account),
        admins(200),
    ),
    "user_removal": (At("GET", "/users/{id}/removal", target=owners_account), admins(200)),
    # Admins read the roles; they make, change and delete them signed in.
    "roles_list": (At("GET", "/roles"), admins(200)),
    "role_read": (At("GET", "/roles/{id}", target=a_role), admins(200)),
    "role_create": (At("POST", "/roles", {"name": "Role"}), admins_signed_in(201)),
    "role_change": (At("PATCH", "/roles/{id}", {"name": "Role"}, a_role), admins_signed_in(200)),
    "role_delete": (At("DELETE", "/roles/{id}", target=a_role), admins_signed_in(204)),
    "mailbox_sign_in": (
        At("POST", "/mailboxes/{id}/oauth/sign-in", target=made("mailboxes", MAILBOX)),
        admins_signed_in(200),
    ),
}
"""For the spaces, the master data, the users, the roles and signing in for a mailbox, each with
what every actor gets."""

SIGNED_IN_BY_THE_BODY = {
    "user_role": "the service refuses a token by what the body asks (a role), so the "
    "operation, which a token may call to deactivate a user, is not marked",
}
"""The rows asked in a session whose operation the API does not mark as needing one, each with
why."""

SESSIONS_ELSEWHERE = {
    "/auth": "the caller's own sign-in, open to everyone who is signed in: "
    "`test_authentication.py`, `test_resources.py`, `test_oidc.py`",
}
"""The paths outside the matrix that hold operations needing a session, each with where they
are tested."""


@pytest.mark.parametrize("operation", BEYOND)
async def test_beyond_documents(public_api: Api, operation: str) -> None:
    scene = await build_scene(public_api)
    client = public_api.client
    at, expected = BEYOND[operation]
    answered = {}
    for actor in ACTORS:
        answered[actor] = (await at(scene, client, scene.headers[actor])).status_code
    if expected.keys() - set(ACTORS):
        # After the tokens, the admin last: what an admin does signed in changes the target.
        for person in PEOPLE:
            headers = await scene.session(person)
            answered[signed_in(person)] = (await at(scene, client, headers)).status_code
    assert answered == expected


def test_what_needs_a_session_is_asked_in_a_session(api: Api) -> None:
    """Every operation the API marks as needing a session lies below `SESSIONS_ELSEWHERE` or
    has a row in `BEYOND`, and every row on it asks each person signed in too: a row asked
    with tokens alone says only that no token may. No other row asks signed in, but those of
    `SIGNED_IN_BY_THE_BODY`."""
    marked: set[str] = set()
    elsewhere: dict[str, int] = dict.fromkeys(SESSIONS_ELSEWHERE, 0)
    unasked = []
    for full, operations in api.app.openapi()["paths"].items():
        path = full.removeprefix(PREFIX)
        pattern = re.compile(re.sub(r"\\{[a-z_]+\\}", "[^/]+", re.escape(path)))
        for method, operation in operations.items():
            if not isinstance(operation, dict) or operation.get(RIGHT_KEY) != SESSION:
                continue
            outside = next((p for p in elsewhere if path.startswith(f"{p}/")), None)
            if outside is not None:
                elsewhere[outside] += 1
                continue
            rows = {
                name
                for name, (at, _) in BEYOND.items()
                if at.method == method.upper() and pattern.fullmatch(at.path)
            }
            if not rows:
                unasked.append(f"{method.upper()} {path}")
            marked |= rows
    assert unasked == []
    assert len(marked) >= 8, sorted(marked)
    assert all(count >= 10 for count in elsewhere.values()), elsewhere
    asked_signed_in = {
        name for name, (_, expected) in BEYOND.items() if expected.keys() - set(ACTORS)
    }
    assert asked_signed_in == marked | SIGNED_IN_BY_THE_BODY.keys()
    assert all(
        expected.keys() == {*ACTORS, *SIGNED_IN}
        for name, (_, expected) in BEYOND.items()
        if name in asked_signed_in
    )
    assert all(SIGNED_IN_BY_THE_BODY.values()) and all(SESSIONS_ELSEWHERE.values())


async def test_spaces(api: Api) -> None:
    scene = await build_scene(api)
    url = f"{PREFIX}/spaces/{scene.shared.id}"
    owner_view = await api.client.get(url, headers=scene.headers["owner"])
    assert owner_view.status_code == 200
    assert {m["role"] for m in owner_view.json()["members"]} == {"read", "edit"}
    reader_view = (await api.client.get(url, headers=scene.headers["reader"])).json()
    assert reader_view["role"] == "read" and len(reader_view["members"]) == 4
    listed = (await api.client.get(f"{PREFIX}/spaces", headers=scene.headers["stranger"])).json()
    assert str(scene.shared.id) not in str(listed)
    # Admins see and manage every space.
    admin_view = (await api.client.get(url, headers=scene.headers["admin"])).json()
    assert admin_view["role"] == "edit"
    own = (await api.client.get(f"{PREFIX}/spaces", headers=scene.headers["admin"])).json()
    assert str(scene.shared.id) not in {d["id"] for d in own}  # the list follows the reach
    every = (
        await api.client.get(
            f"{PREFIX}/spaces", params={"all_users": True}, headers=scene.headers["admin"]
        )
    ).json()
    assert {str(scene.shared.id), str(scene.own_space.id)} <= {d["id"] for d in every}
    by_admin = await api.client.patch(url, json={"name": "Again"}, headers=scene.headers["admin"])
    assert by_admin.status_code == 200 and by_admin.json()["name"] == "Again"


async def test_a_contacts_logo_is_read_by_all_and_changed_by_admins(api: Api) -> None:
    scene = await build_scene(api)
    url = f"{PREFIX}/contacts/{scene.contact}/logo"
    files = file_part("logo.png", image((64, 64)))
    for actor, status in {**NOT_ADMIN, **DENIED}.items():
        response = await api.client.put(url, files=files, headers=scene.headers[actor])
        assert response.status_code == status, actor
    uploaded = await api.client.put(url, files=files, headers=scene.headers["admin"])
    assert uploaded.status_code == 200
    for actor in ("owner", "reader", "stranger", "admin", "read_token"):
        assert (await api.client.get(url, headers=scene.headers[actor])).status_code == 200
    for actor in DENIED:
        assert (await api.client.get(url, headers=scene.headers[actor])).status_code == 401
    for actor, status in {**NOT_ADMIN, **DENIED}.items():
        response = await api.client.delete(url, headers=scene.headers[actor])
        assert response.status_code == status, actor
        response = await api.client.post(f"{url}/fetch", headers=scene.headers[actor])
        assert response.status_code == status, actor
    assert (await api.client.delete(url, headers=scene.headers["admin"])).status_code == 204


async def test_users_are_managed_by_admins(api: Api) -> None:
    scene = await build_scene(api)
    owner_list = (await api.client.get(f"{PREFIX}/users", headers=scene.headers["owner"])).json()
    # Everyone reads every user's name and state, deactivated ones too.
    assert all(
        set(user) == {"id", "username", "personal_space_id", "active"} for user in owner_list
    )
    assert {user["username"]: user["active"] for user in owner_list}["deactivated"] is False
    admin_list = (await api.client.get(f"{PREFIX}/users", headers=scene.headers["admin"])).json()
    assert {"role", "active"} <= set(admin_list[0])
    assert "deactivated" in {user["username"] for user in admin_list}
    target = f"{PREFIX}/users/{scene.owner.id}"
    account = (await api.client.get(target, headers=scene.headers["admin"])).json()
    assert account["has_password"] is True and account["totp_enabled"] is False
    summary = (await api.client.get(target, headers=scene.headers["reader"])).json()
    assert set(summary) == {"id", "username", "personal_space_id", "active"}
