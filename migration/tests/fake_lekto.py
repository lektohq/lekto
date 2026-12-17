"""A small stand-in for the Lekto API: the endpoints the migration uses, in memory. Every answer
goes through pylekto's model of it. The real API is exercised by the flow tests in the backend's
test suite.

Why the tests are built so: `.knowledge/architecture/lekto-reasons-migration.md`."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.parser import BytesParser
from email.policy import HTTP
from typing import Any, cast
from uuid import NAMESPACE_OID, UUID, uuid4, uuid5

import httpx2
from pylekto import API_VERSION, LEKTO_VERSION
from pylekto.models import (
    ContactOut,
    DocumentAccepted,
    DocumentChanged,
    DocumentDetails,
    DocumentPage,
    DocumentPreviewOut,
    DocumentTextOut,
    DocumentTypeOut,
    FieldOut,
    LogEntry,
    Me,
    ProfileOut,
    ReadingOut,
    SpaceOut,
    TagOut,
    UserOut,
)

TOKEN = "lekto-test-key"
PREFIX = "/api/v1"
NOW = "2026-10-21T08:00:00Z"  # when the master data the stand-in holds were created
ADMIN: dict[str, Any] = {
    "id": str(UUID(int=1)),
    "username": "root",
    "role": "admin",
    "active": True,
}
INSTANCE = str(UUID(int=99))


def personal_id(user_id: str) -> str:
    """The id of a user's personal space."""
    return str(uuid5(NAMESPACE_OID, f"personal:{user_id}"))


@dataclass
class FakeLekto:
    users: dict[str, dict[str, Any]] = field(default_factory=lambda: {ADMIN["id"]: dict(ADMIN)})
    contacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    document_types: dict[str, dict[str, Any]] = field(default_factory=dict)
    tags: dict[str, dict[str, Any]] = field(default_factory=dict)
    fields: dict[str, dict[str, Any]] = field(default_factory=dict)
    spaces: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {personal_id(ADMIN["id"]): _personal(ADMIN["id"])}
    )
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)  # user id -> e-mail
    scope: str = "read_write"
    role: str = "admin"
    api_version: str | None = API_VERSION  # None: a Lekto before 0.16, which names none
    lekto_version: str = LEKTO_VERSION  # the release, which a test sets with another API
    ticks: int = 1  # polls until a document's pipeline is through
    lanes: dict[str, str] = field(default_factory=dict)  # file name -> lane (default green)
    errors: dict[str, tuple[int, int]] = field(default_factory=dict)  # file name -> (status, times)
    log: list[tuple[str, str]] = field(default_factory=list)
    texts: dict[str, str] = field(default_factory=dict)  # file name -> the archive's text
    advice: dict[str, str] = field(default_factory=dict)  # file name -> reading advice
    aligned: list[tuple[str, dict[str, Any]]] = field(default_factory=list)  # PATCH confirm=false
    uploads: list[dict[str, str]] = field(default_factory=list)
    after_upload: Callable[[int], None] | None = None
    refuse: dict[str, int] = field(default_factory=dict)  # "POST /users" -> status
    lose_answer: set[str] = field(default_factory=set)  # names created, but the answer is lost
    _polls: dict[str, int] = field(default_factory=dict)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def writes(self) -> list[tuple[str, str]]:
        return [entry for entry in self.log if entry[0] != "GET"]

    def add_user(self, username: str, **values: Any) -> str:
        """A user Lekto has already, with their personal space; their id."""
        id = str(uuid4())
        self.users[id] = {"id": id, "username": username, "role": "user", "active": True}
        self.users[id].update(values)
        self.spaces[personal_id(id)] = _personal(id)
        return id

    def delete_user(self, id: str, move_to: str | None = None) -> None:
        """Delete a user as Lekto does: inactive, `deleted_at` set, out of every space, their
        personal space gone with its documents moved to `move_to` (default: the admin's
        personal space), a shared space they alone edited edited by the admin, their profile
        (the e-mail address) gone; the display name stays on the user."""
        user = self.users[id]
        if user.get("deleted_at"):
            raise AssertionError(f"{user['username']} is deleted already")
        user["active"] = False
        user["deleted_at"] = "2026-12-11T09:00:00Z"
        personal = self.spaces.pop(personal_id(id), None)
        if personal is not None:
            for document in self.documents.values():
                if document["space_id"] == personal["id"]:
                    document["space_id"] = move_to or personal_id(ADMIN["id"])
        for space in self.spaces.values():
            members = [m for m in space["members"] if m["user_id"] != id]
            if len(members) == len(space["members"]):
                continue
            if not any(m["role"] == "edit" for m in members):
                members = [
                    *(m for m in members if m["user_id"] != ADMIN["id"]),
                    {"user_id": ADMIN["id"], "role": "edit"},
                ]
            space["members"] = members
        self.profiles.pop(id, None)

    def restore_user(self, id: str) -> None:
        """Bring a deleted user back as Lekto does: inactive, with a new, empty personal space."""
        user = self.users[id]
        user.pop("deleted_at")
        self.spaces[personal_id(id)] = _personal(id)

    # --- routing -----------------------------------------------------------------------------

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.log.append((request.method, request.url.path))
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return _problem(401, "authentication is required")
        path = request.url.path.removeprefix(PREFIX)
        method = request.method
        if path == "/auth/me":
            return self._me()
        if method != "GET" and self.scope != "read_write":
            return _problem(403, "this API token may only read")
        body = (
            json.loads(request.content)
            if request.content and "json" in request.headers.get("content-type", "")
            else {}
        )
        simple = {
            "/users": self.users,
            "/contacts": self.contacts,
            "/document-types": self.document_types,
            "/tags": self.tags,
            "/fields": self.fields,
            "/spaces": self.spaces,
        }
        if path in simple:
            store = simple[path]
            if path == "/tags" and method == "GET" and "scope" in request.url.params:
                scope = request.url.params["scope"]
                store = {k: v for k, v in store.items() if v.get("scope", "document") == scope}
            if path == "/spaces" and method == "GET" and "all_users" not in request.url.params:
                # Like the API: without `all_users` an admin lists their own spaces only.
                store = {
                    k: v
                    for k, v in store.items()
                    if any(m["user_id"] == ADMIN["id"] for m in v.get("members", []))
                }
            return self._collection(path, store, method, body)
        if found := re.fullmatch(r"/(contacts|document-types|tags)/([^/]+)", path):
            store = {
                "contacts": self.contacts,
                "document-types": self.document_types,
                "tags": self.tags,
            }[found[1]]
            if method == "PATCH" and found[2] in store:
                for key in ("group_ids", "parent_id", "name"):
                    if key in body:
                        store[found[2]][key] = body[key]
                return self._answer(200, f"/{found[1]}", store[found[2]])
        if found := re.fullmatch(r"/users/([^/]+)/profile", path):
            return self._profile(found[1], method, body)
        if found := re.fullmatch(r"/users/([^/]+)/(password|removal)", path):
            return self._account(found[1], found[2])
        if method == "DELETE" and (found := re.fullmatch(r"/users/([^/]+)", path)):
            return self._account(found[1], "delete")
        if found := re.fullmatch(r"/(users|fields)/([^/]+)", path):
            store = self.users if found[1] == "users" else self.fields
            if method == "PATCH" and found[2] in store:
                if store[found[2]].get("deleted_at"):
                    return _problem(409, f"'{store[found[2]]['username']}' is deleted")
                if "active" in body:
                    store[found[2]]["active"] = body["active"]
                if "choices" in body:
                    store[found[2]]["choices"] = body["choices"]
                return self._answer(200, f"/{found[1]}", store[found[2]])
        if found := re.fullmatch(r"/spaces/([^/]+)/members/([^/]+)", path):
            space = self.spaces[found[1]]
            if found[2] == space["personal_of"] and body.get("role") != "edit":
                return _problem(422, "the user of a personal space edits it")
            if found[2] not in self.users or not self.users[found[2]]["active"]:
                return _problem(404, "user not found")
            space["members"] = [m for m in space["members"] if m["user_id"] != found[2]]
            space["members"].append({"user_id": found[2], "role": body["role"]})
            return self._answer(200, "/spaces", space)
        if path == "/documents" and method == "POST":
            return self._upload(request)
        if path == "/documents" and method == "GET":
            # Like the API: the hidden documents only when asked (`hidden`: `true` or `any`).
            wanted = request.url.params.get("hidden", "false")
            items = [
                self._listed(d)
                for d in self.documents.values()
                if wanted == "any" or (d.get("hidden") is not None) == (wanted == "true")
            ]
            return _valid(200, DocumentPage, {"items": items, "next_cursor": None})
        if found := re.fullmatch(r"/documents/([^/]+)(/[a-z-]+)?", path):
            document = self.documents.get(found[1])
            if document is None:
                return _problem(404, "document not found")
            return self._document(document, method, found[2] or "", request, body)
        return _problem(404, f"unknown {method} {path}")

    def _me(self) -> httpx2.Response:
        me = Me.model_validate(
            {
                "user": self._user({**ADMIN, "role": self.role}),
                "authenticated_with": "token",
                "csrf_token": None,
                "session_expires_at": None,
                "token_scope": self.scope,
                "rights": [],
                "has_password": False,
                "totp_enabled": False,
                "linked_accounts": [],
                "lekto_version": self.lekto_version,
                "api_version": self.api_version or API_VERSION,
                "instance_id": INSTANCE,
                "shortcut_url": None,
                "preferences": {"character_keys": True},
            }
        ).model_dump(mode="json")
        if self.api_version is None:
            del me["api_version"]
        return httpx2.Response(200, json=me)

    def _account(self, user: str, what: str) -> httpx2.Response:
        """Setting a password, what stops deleting a user (none here) and deleting them: a
        deleted user is a conflict, as in Lekto."""
        if user not in self.users:
            return _problem(404, "user not found")
        if self.users[user].get("deleted_at"):
            return _problem(409, f"'{self.users[user]['username']}' is deleted")
        if what == "removal":
            return httpx2.Response(200, json={"blocking_spaces": []})
        if what == "delete":
            self.delete_user(user)
        return httpx2.Response(204)

    def _profile(self, user: str, method: str, body: dict[str, Any]) -> httpx2.Response:
        """A user's profile: display name (on the user) and e-mail; a name another user has
        (display name or username) is a conflict, an address without a domain is invalid, as
        in Lekto."""
        if user not in self.users:
            return _problem(404, "user not found")
        if method == "PATCH" and self.users[user].get("deleted_at"):
            return _problem(409, f"'{self.users[user]['username']}' is deleted")
        profile = self.profiles.setdefault(user, {"email": None})
        if method == "PATCH":
            wanted = body.get("display_name")
            if wanted and any(
                wanted.lower()
                in (str(other.get("display_name") or "").lower(), str(other["username"]).lower())
                for id, other in self.users.items()
                if id != user
            ):
                return _problem(409, f"'{wanted}' is the name of another user")
            email = body.get("email")
            if email and not re.fullmatch(
                r"[a-z0-9._%+-]+@(?:[a-z0-9-]+\.)+[a-z]{2,63}", str(email).lower()
            ):
                return _problem(422, "not an e-mail address")
            if "display_name" in body:
                self.users[user]["display_name"] = wanted
            if "email" in body:
                profile["email"] = body["email"]
        return _valid(
            200,
            ProfileOut,
            {
                "user_id": user,
                "display_name": self.users[user].get("display_name"),
                "aliases": [],
                "birth_date": None,
                "email": profile["email"],
                "identifiers": [],
                "numbers": [],
            },
        )

    def _collection(
        self, path: str, store: dict[str, dict[str, Any]], method: str, body: dict[str, Any]
    ) -> httpx2.Response:
        if method == "GET":
            return httpx2.Response(200, json=[self._out(path, item) for item in store.values()])
        if method != "POST":
            return _problem(405, "method not allowed")
        if f"POST {path}" in self.refuse:
            return _problem(self.refuse[f"POST {path}"], "refused")
        name = str(body.get("username") or body.get("name"))
        scope = body.get("scope", "document")  # tags: names are unique per scope
        if any(
            (item.get("username") or item["name"]).casefold() == name.casefold()
            and (path != "/tags" or item.get("scope", "document") == scope)
            and (path != "/spaces" or item.get("personal_of") is None)
            for item in store.values()
        ):
            return _problem(409, f"{name} exists")
        id = str(uuid4())
        if path == "/users":
            item = {"id": id, "username": name, "role": "user", "active": True}
            self.spaces[personal_id(id)] = _personal(id)
        elif path == "/spaces":
            members = body.get("members") or [{"user_id": ADMIN["id"], "role": "edit"}]
            for member in members:
                user = self.users.get(member["user_id"])
                if user is None or not user["active"]:
                    return _problem(404, "user not found")
            if not any(member["role"] == "edit" for member in members):
                return _problem(422, "a space keeps one editor")
            item = {"id": id, "name": name, "personal_of": None, "members": list(members)}
        elif path == "/fields":
            item = {
                "id": id,
                "name": name,
                "data_type": body["data_type"],
                "choices": body.get("choices", []),
                "document_type_ids": None,
            }
        elif path == "/tags":
            item = {
                "id": id,
                "name": name,
                "scope": body.get("scope", "document"),
                "parent_id": body.get("parent_id"),
            }
        else:  # contacts, document types
            item = {"id": id, "name": name, "group_ids": []}
        store[id] = item
        if name in self.lose_answer:
            self.lose_answer.discard(name)
            return _problem(503, "lost")
        return self._answer(201, path, item)

    # --- answers -----------------------------------------------------------------------------

    def _answer(self, status: int, path: str, item: dict[str, Any]) -> httpx2.Response:
        return httpx2.Response(status, json=self._out(path, item))

    def _out(self, path: str, item: dict[str, Any]) -> dict[str, Any]:
        """An object of the stand-in as the API answers it: what it holds, the rest as Lekto
        fills it in."""
        made = {"created_at": NOW}
        if path == "/users":
            return self._user(item)
        if path == "/contacts":
            empty: dict[str, Any] = dict.fromkeys(("logo", "logo_failure"))
            for key in ("aliases", "identifiers", "group_ids", "topic_ids"):
                empty[key] = []
            return _fit(ContactOut, made | empty | {"version": 1} | item)
        if path == "/document-types":
            nothing = dict.fromkeys(("description", "title_pattern", "icon", "retention"))
            kind = {"key": _key(item["name"]), "group_ids": [], "relation_target": False}
            return _fit(DocumentTypeOut, made | nothing | kind | item)
        if path == "/tags":
            shown = {"assignment": "manual", "shown": True, "icon": None, "color": None}
            open_ = {"closed_at": None, "closed": False, "retention": None}
            tag = {"scope": "document", "parent_id": None, "path": [item["name"]]} | item
            return _fit(TagOut, made | shown | open_ | tag)
        if path == "/fields":
            defaults: dict[str, Any] = {
                "key": _key(item["name"]),
                "document_type_ids": None,
                "choices": [],
                "required": False,
                "required_document_type_ids": [],
                "description": None,
                "assignment": "manual",
                "position": 0,
            }
            return _fit(FieldOut, made | defaults | item)
        if path == "/spaces":
            members = [
                {
                    "user_id": member["user_id"],
                    "role": member["role"],
                    "username": self.users[member["user_id"]]["username"],
                    "display_name": self.users[member["user_id"]].get("display_name"),
                    "active": self.users[member["user_id"]].get("active", True),
                }
                for member in item.get("members", [])
            ]
            space = made | {"description": None, "role": "edit", "version": 1} | item
            return _fit(SpaceOut, space | {"members": members})
        raise AssertionError(path)

    def _user(self, user: dict[str, Any]) -> dict[str, Any]:
        personal = None if user.get("deleted_at") else personal_id(user["id"])
        defaults = {"display_name": None, "personal_space_id": personal}
        return _fit(UserOut, {"created_at": NOW} | defaults | user)

    # --- documents ---------------------------------------------------------------------------

    def _upload(self, request: httpx2.Request) -> httpx2.Response:
        message = BytesParser(policy=HTTP).parsebytes(
            b"Content-Type: "
            + request.headers["content-type"].encode()
            + b"\r\n\r\n"
            + request.content
        )
        fields: dict[str, str] = {}
        content = b""
        filename = ""
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name == "file":
                filename = part.get_filename() or ""
                content = cast("bytes", part.get_payload(decode=True))
            else:
                fields[str(name)] = cast("bytes", part.get_payload(decode=True)).decode()
        self.uploads.append({**fields, "filename": filename})
        status, times = self.errors.get(filename, (0, 0))
        if times > 0:
            self.errors[filename] = (status, times - 1)
            return _problem(status, f"injected failure {status}")
        uploader = fields.get("uploaded_by", ADMIN["id"])
        if uploader not in self.users or not self.users[uploader]["active"]:
            return _problem(404, "user not found")
        space = fields.get("space_id", personal_id(uploader))
        sha256 = hashlib.sha256(content).hexdigest()
        # Every file exists once per installation; the migration's admin reads every document.
        for existing in self.documents.values():
            if existing["sha256"] == sha256:
                response = _problem(409, "Lekto has this file already")
                body = json.loads(response.content)
                body["existing_document_id"] = existing["id"]
                return httpx2.Response(409, json=body)
        if not content.startswith(b"%PDF") and not content.startswith(b"\xff\xd8"):
            return _problem(415, "unsupported file type")
        metadata = json.loads(fields.get("metadata", "{}"))
        id = str(uuid4())
        received = datetime.now(UTC).isoformat()
        self.documents[id] = {
            "id": id,
            "title": metadata.get("title", filename),
            "original_filename": filename,
            "media_type": "application/pdf",
            "channel": fields.get("channel", "api"),
            "sha256": sha256,
            "uploaded_by": uploader,
            "space_id": space,
            "contact_id": metadata.get("contact_id"),
            "document_type_id": metadata.get("document_type_id"),
            "topic_id": None,
            "tag_ids": sorted(metadata.get("tag_ids", [])),
            "document_date": metadata.get("document_date"),
            "fields": metadata.get("fields", {}),
            "_metadata": fields.get("metadata", "{}"),
            "created_at": metadata.get("created_at") or received,
            "lane": None,
            "processing": {"status": "processing", "run": 1, "nodes": _nodes({"receive": "ok"})},
            "_lane": "yellow" if metadata.get("review") else self.lanes.get(filename, "green"),
            "_log": [
                {
                    "node": "receive",
                    "outcome": "ok",
                    "reason": None,
                    "output": {"imported": metadata} if metadata else {},
                    "started_at": received,
                }
            ],
            "_text": self.texts.get(filename, f"{metadata.get('title', filename)} text " * 50),
        }
        if self.after_upload is not None:
            self.after_upload(len(self.uploads))
        return _valid(202, DocumentAccepted, {"id": id, "status_url": f"{PREFIX}/documents/{id}"})

    def _document(
        self,
        document: dict[str, Any],
        method: str,
        sub: str,
        request: httpx2.Request,
        body: dict[str, Any],
    ) -> httpx2.Response:
        if sub == "/log" and method == "GET":
            return httpx2.Response(200, json=[_entry(e) for e in document["_log"]])
        if sub == "/text" and method == "GET":
            text = document["_text"]
            return _valid(
                200,
                DocumentTextOut,
                {"text": text, "offset": 0, "total_length": len(text), "next_offset": None},
            )
        if sub == "/reading" and method == "GET":
            advice = self.advice.get(document["original_filename"])
            return _valid(
                200, ReadingOut, {"vision": False, "asked": False, "pages": [], "advice": advice}
            )
        if sub == "/move" and method == "POST":
            document["space_id"] = body["space_id"]
            return httpx2.Response(204)
        if sub in ("", "/dry-run") and method in ("PATCH", "POST"):
            if request.url.params.get("confirm") != "false" or self.role != "admin":
                return _problem(403, "only admins align documents")
            if document["channel"] != "migration":
                return _problem(422, "only a document of the channel 'migration'")
            after = self._public(document) | {k: v for k, v in body.items() if k != "fields"}
            if body.get("topic_id") is not None and after.get("contact_id") is None:
                return _problem(422, "a topic is one of the contact's: give the document a contact")
            fields = dict(document["fields"])
            for key, value in (body.get("fields") or {}).items():
                if value is None:
                    fields.pop(key, None)
                else:
                    fields[key] = value
            after["fields"] = fields
            if "tag_ids" in body:
                after["tag_ids"] = sorted(body["tag_ids"])
            if sub == "/dry-run":
                preview: dict[str, Any] = {
                    "document": _details(after),
                    "changed": [],
                    "rules": [],
                    "visibility": None,
                }
                return _valid(200, DocumentPreviewOut, preview)
            self.aligned.append((document["id"], body))
            document.update(after)
            return _valid(200, DocumentChanged, {**_details(after), "rules": []})
        if sub == "" and method == "GET":
            return httpx2.Response(200, json=_details(self._poll(document)))
        return _problem(404, f"unknown {method} {sub}")

    def _public(self, document: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in document.items() if not key.startswith("_")}

    def _listed(self, document: dict[str, Any]) -> dict[str, Any]:
        return {**_details(self._public(document)), "in_inbox": False}

    def _poll(self, document: dict[str, Any]) -> dict[str, Any]:
        id = document["id"]
        self._polls[id] = self._polls.get(id, 0) + 1
        if self.ticks >= 0 and self._polls[id] > self.ticks:
            lane = document["_lane"]
            document["lane"] = lane
            if lane == "green":
                document["processing"] = {
                    "status": "completed",
                    "run": 1,
                    "nodes": _nodes(dict.fromkeys(NODES, "ok")),
                }
            elif lane == "yellow":
                outcomes = dict.fromkeys(NODES[:-1], "ok") | {"judge": "uncertain"}
                document["processing"] = {"status": "review", "run": 1, "nodes": _nodes(outcomes)}
                reasons = [r["reason"] for r in json.loads(document["_metadata"]).get("review", [])]
                document["_log"].append(
                    {"node": "judge", "outcome": "uncertain", "reason": "; ".join(reasons)}
                )
            else:
                document["processing"] = {
                    "status": "failed",
                    "run": 1,
                    "nodes": _nodes(
                        {"receive": "ok", "ocr": "ok", "pages": "ok", "parse": "failed"}
                    ),
                }
                document["_log"].append(
                    {"node": "parse", "outcome": "failed", "reason": "no text recognised"}
                )
        return self._public(document)


NODES = (
    "receive",
    "ocr",
    "pages",
    "parse",
    "signal_llm",
    "signal_classifier",
    "signal_neighbours",
    "signal_facts",
    "judge",
    "fields",
    "apply_rules",
    "file",
)


def _nodes(outcomes: dict[str, str]) -> list[dict[str, Any]]:
    """`processing.nodes` as the API answers it: done nodes with their outcome, the rest
    waiting."""
    return [
        {
            "node": node,
            "status": "done" if node in outcomes else "waiting",
            "outcome": outcomes.get(node),
            "started_at": None,
            "finished_at": None,
        }
        for node in NODES
    ]


def _details(document: dict[str, Any]) -> dict[str, Any]:
    """A document as `GET /documents/{id}` answers it."""
    values: dict[str, Any] = {
        "access": "edit",
        "first_lane": document.get("lane"),
        "page_count": 1,
        "confirmed_at": None,
        "updated_at": NOW,
    }
    processing = {"vision": False} | document["processing"]
    return _fit(DocumentDetails, values | document | {"processing": processing})


def _entry(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry of a document's log as the API answers it."""
    values: dict[str, Any] = {
        "run": 1,
        "confidence": None,
        "model_version": None,
        "input": {},
        "output": {},
        "pipeline_version": "1",
        "started_at": NOW,
        "duration_ms": 0.0,
    }
    return _fit(LogEntry, values | entry)


def _personal(user_id: str) -> dict[str, Any]:
    return {
        "id": personal_id(user_id),
        "name": "Personal",
        "personal_of": user_id,
        "members": [{"user_id": user_id, "role": "edit"}],
    }


def _key(name: str) -> str:
    """The key of a field or a document type, made from its name (Lekto also folds umlauts)."""
    return re.sub(r"\W+", "_", name.lower())


def _fit(model: Any, values: dict[str, Any]) -> dict[str, Any]:
    """`values` as JSON of the pylekto model of the answer; one that does not fit fails the
    test here, not in the client."""
    return cast("dict[str, Any]", model.model_validate(values).model_dump(mode="json"))


def _valid(status: int, model: Any, values: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(status, json=_fit(model, values))


def _problem(status: int, detail: str) -> httpx2.Response:
    return httpx2.Response(
        status,
        json={"title": "error", "status": status, "detail": detail},
        headers={"content-type": "application/problem+json"},
    )
