"""What the REST tests share: the app and its client, requests, uploads and the scene of the
permission matrix (its actors and documents: `test_permission_matrix`). The MCP tests use them too.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`.
"""

import copy
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
from fastapi import FastAPI

from lekto.adapters.inbound.context import STREAM_KEEP_ALIVE, STREAM_RECHECK, ApiContext
from lekto.adapters.inbound.mcp import McpEndpoint
from lekto.adapters.inbound.rest import MCP_PATH, PREFIX, create_app
from lekto.adapters.inbound.rest.auth import CSRF_HEADER
from lekto.adapters.inbound.rest.events import EventHub
from lekto.adapters.inbound.services import Services
from lekto.adapters.outbound.memory import ManualClock
from lekto.composition.api import api_context
from lekto.composition.container import (
    Container,
    build_memory_container,
    build_services,
)
from lekto.composition.settings import Settings
from lekto.core.domain.classification import Candidate, CandidateSource, FieldCheck, checks_to_json
from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.identity import TokenScope
from lekto.core.domain.ids import DocumentId, new_id
from lekto.core.domain.labels import LabelCheck, LabelOutcome
from lekto.core.domain.master_data import Contact
from lekto.core.domain.pipeline import SIGNALS, Node, NodeResult, Outcome
from lekto.core.domain.reasons import written
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.services.imports import ImportedFieldsNode, ImportedJudgeNode, ImportedSignal
from lekto.core.services.objects import archive_key, preview_key
from lekto.core.services.pipeline import MetadataResult
from tests import builders
from tests.api import auth, bearer, issue_token
from tests.budget import aside
from tests.builders import PASSWORD, SAMPLES, UNCERTAIN, PlaceholderNode, Returns

MAX_UPLOAD = 1024 * 1024


def app_context(
    container: Container,
    services: Services,
    *,
    max_upload: int = MAX_UPLOAD,
    poll: timedelta = timedelta(milliseconds=20),
    cookie_secure: bool = True,
    recheck: timedelta = STREAM_RECHECK,
    keep_alive: timedelta = STREAM_KEEP_ALIVE,
    ui_directory: Path | None = None,
    shortcut_url: str | None = None,
    health_checks: Mapping[str, Callable[[], Awaitable[None]]] | None = None,
) -> ApiContext:
    """The context of the app as `composition.api` builds it from the shipped settings, with
    what a test changes."""
    context = replace(
        api_context(container, builders.DEFAULT_SETTINGS, services),
        max_upload_size=max_upload,
        events_poll_interval=poll,
        cookie_secure=cookie_secure,
        stream_recheck_interval=recheck,
        stream_keep_alive=keep_alive,
        ui_directory=ui_directory,
        shortcut_url=shortcut_url,
    )
    if health_checks is not None:
        context = replace(context, health_checks=dict(health_checks))
    return context


def _own_app(context: ApiContext, *, mcp: bool = False) -> FastAPI:
    """A new app on `context`, with the MCP endpoint if `mcp`."""
    mounts = [McpEndpoint(context, path=MCP_PATH)] if mcp else []
    return create_app(context, mounts)


TAKEN_FOR_GOOD = ("max_request_size", "ui_directory")
"""What `create_app` takes from its context when it builds the app; all else it reads from the
context of the request. Apps on contexts equal in these are shared."""

_SHARED: dict[tuple[Any, ...], list[FastAPI]] = {}
"""The shared apps no test holds, by `TAKEN_FOR_GOOD`."""


@asynccontextmanager
async def _no_lifespan(app: FastAPI) -> AsyncIterator[None]:
    raise AssertionError(
        "a shared app runs no lifespan (its dispatch of events): take one with `own=True`"
    )
    yield


def _shared(app: FastAPI) -> FastAPI:
    """Make a new app one to share: it runs no lifespan, and builds its OpenAPI document once,
    of which each caller of `openapi()` gets a copy."""
    app.router.lifespan_context = _no_lifespan
    document = app.openapi

    def copied() -> dict[str, Any]:
        if app.openapi_schema is None:
            with aside():
                document()
        return copy.deepcopy(document())

    app.openapi = copied  # type: ignore[method-assign]
    return app


def _bind(app: FastAPI, context: ApiContext) -> None:
    """Point a shared app at `context`, as `create_app` does with a new one."""
    hub = EventHub(context.services.documents)
    hub.attach(context.event_bus)
    if context.services.search is not None:
        context.services.search.listen(hub.deliver)
    app.state.context = context
    app.state.hub = hub


def routes_of(app: FastAPI) -> list[tuple[Any, ...]]:
    """The routes of `app` in their order, each by its kind, its path and its methods."""
    return [
        (type(route).__name__, getattr(route, "path", None), getattr(route, "methods", None))
        for route in app.routes
    ]


@contextmanager
def lent_app(context: ApiContext, *, own: bool = False, mcp: bool = False) -> Iterator[FastAPI]:
    """An app on `context` for one test: a shared one (`_shared`), which tests hold one after
    the other, pointed at the context of each. `own` builds one, as does `mcp`, with the MCP
    endpoint among its mounts. An app whose routes a test changed is not shared again."""
    if own or mcp:
        yield _own_app(context, mcp=mcp)
        return
    free = _SHARED.setdefault(tuple(getattr(context, name) for name in TAKEN_FOR_GOOD), [])
    if free:
        app = free.pop()
        _bind(app, context)
    else:
        with aside():
            app = _shared(_own_app(context))
    routes = list(app.router.routes)
    try:
        yield app
    finally:
        app.state.hub.close()
        if len(app.router.routes) == len(routes) and all(
            now is before for now, before in zip(app.router.routes, routes, strict=True)
        ):
            free.append(app)


@dataclass
class Session:
    """A signed-in browser: its client holds the cookie; `headers` carry the CSRF token."""

    client: httpx2.AsyncClient
    csrf_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {CSRF_HEADER: self.csrf_token}


@dataclass
class Api:
    container: Container
    services: Services
    app: FastAPI
    client: httpx2.AsyncClient
    clock: ManualClock

    async def user(self, name: str | None = None, role: Role = Role.USER) -> User:
        """A user with default space, password `PASSWORD` and an API token (`auth`)."""
        container = self.container
        user = await builders.seed_account(
            container.unit_of_work, container.password_hasher, name, role=role
        )
        await issue_token(self.services.auth, user)
        return user

    async def admin(self, name: str | None = None) -> User:
        return await self.user(name, Role.ADMIN)

    async def shared_space(
        self,
        owner: User,
        *,
        readers: Sequence[User] = (),
        editors: Sequence[User] = (),
        name: str = "Shared",
    ) -> Space:
        """A space of `owner` that `readers` may read and `editors` change."""
        spaces, actor = self.services.spaces, Actor(owner.id)
        space = await spaces.create(actor, name)
        for members, role in ((readers, SpaceRole.READ), (editors, SpaceRole.EDIT)):
            for member in members:
                await spaces.set_member(actor, space.id, member.id, role)
        return space

    async def token(
        self, user: User, *rights: str, scope: TokenScope | None = None
    ) -> dict[str, str]:
        """Headers with another API token of `user`: with these `rights`, or a `scope`."""
        allowed = scope or frozenset(map(TokenRight, rights))
        _, token = await self.services.auth.create_api_token(Actor(user.id), "narrow", allowed)
        return bearer(token)

    def new_client(self, *, raise_app_exceptions: bool = True) -> httpx2.AsyncClient:
        """Another client of the app; `raise_app_exceptions=False` answers what the server
        would (500) instead of raising."""
        transport = httpx2.ASGITransport(app=self.app, raise_app_exceptions=raise_app_exceptions)
        return httpx2.AsyncClient(transport=transport, base_url="https://lekto")

    @asynccontextmanager
    async def sign_in(self, user: User, password: str = PASSWORD) -> AsyncIterator[Session]:
        """A new client (browser) signed in as `user`."""
        async with self.new_client() as client:
            response = await client.post(
                f"{PREFIX}/auth/login", json={"username": user.username, "password": password}
            )
            assert response.status_code == 200, response.text
            yield Session(client, response.json()["csrf_token"])

    async def drain(self) -> None:
        await builders.drain(self.services.pipeline)


@asynccontextmanager
async def api_with(
    *,
    adapters: Mapping[str, Any] | None = None,
    settings: Settings | None = None,
    replaced: Mapping[str, Any] | None = None,
    own: bool = False,
    mcp: bool = False,
    **changed: Any,
) -> AsyncIterator[Api]:
    """The API as the fixture `api` builds it, with what a test changes: the container's
    `adapters`, the `settings` of the container and the services, services `replaced`, and what
    `app_context` takes. Its client speaks HTTPS, plain HTTP with insecure cookies. The app is
    a shared one (`lent_app`); a test that runs its lifespan (serves it) asks for its `own`."""
    clock = ManualClock(builders.NOW)
    container = replace(build_memory_container(clock, settings), **(adapters or {}))
    services = replace(build_services(container, settings), **(replaced or {}))
    builders.skip_classification(services.pipeline)
    context = app_context(container, services, **changed)
    base_url = "https://lekto" if context.cookie_secure else "http://lekto"
    with lent_app(context, own=own, mcp=mcp) as app:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url=base_url) as client:
            yield Api(container, services, app, client, clock)


OWN_PROFILE = "/auth/me/profile"


async def change_profile(
    api: Api, user: User, body: object, path: str = OWN_PROFILE
) -> httpx2.Response:
    """Change a profile signed in as `user` (a profile needs a session)."""
    async with api.sign_in(user) as session:
        return await session.client.patch(f"{PREFIX}{path}", json=body, headers=session.headers)


async def read_profile(api: Api, user: User, path: str = OWN_PROFILE) -> httpx2.Response:
    """Read a profile signed in as `user`."""
    async with api.sign_in(user) as session:
        return await session.client.get(f"{PREFIX}{path}")


def imported_nodes(api: Api) -> None:
    """The signals, the judge and the fields node of a migration as the container builds them,
    around nodes that do nothing."""
    uow = api.container.unit_of_work
    pipeline = api.services.pipeline
    for signal in SIGNALS:
        pipeline.replace_executor(signal, ImportedSignal(uow, PlaceholderNode()))
    pipeline.replace_executor(Node.JUDGE, ImportedJudgeNode(uow, PlaceholderNode()))
    pipeline.replace_executor(Node.FIELDS, ImportedFieldsNode(uow, PlaceholderNode()))


DOCUMENTS = f"{PREFIX}/documents"
FILENAME = "Bill 2026.pdf"  # the name `upload` gives a file

type Files = dict[str, tuple[str, bytes, str]]


async def post(api: Api, path: str, body: Any, headers: dict[str, str]) -> Any:
    """Create a resource below the API prefix: expect 201, return the body."""
    response = await api.client.post(f"{PREFIX}{path}", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def file_part(filename: str, content: bytes) -> Files:
    """The file part of an upload; its content type is not read, the content decides."""
    return {"file": (filename, content, "application/octet-stream")}


def sample_file(name: str = "scan.pdf") -> Files:
    """A sample of the processing contracts as the file part of an upload, under its name."""
    return file_part(name, (SAMPLES / name).read_bytes())


def unique_pdf(name: str) -> bytes:
    """The sample scan with a comment, so that every upload is a file of its own."""
    return (SAMPLES / "scan.pdf").read_bytes().rstrip() + f"\n%{name}\n%%EOF\n".encode()


async def upload(
    api: Api,
    headers: dict[str, str],
    *,
    content: bytes | None = None,
    filename: str = FILENAME,
    space: str | None = None,
    drain: bool = True,
) -> str:
    """Upload `content` (default: the sample scan) and let the pipeline run unless `drain` is
    false; the new document's id."""
    if content is None:
        content = (SAMPLES / "scan.pdf").read_bytes()
    data = {} if space is None else {"space_id": space}
    response = await api.client.post(
        DOCUMENTS, files=file_part(filename, content), data=data, headers=headers
    )
    assert response.status_code == 202, response.text
    if drain:
        await api.drain()
    return str(response.json()["id"])


def open_contact_and_date(contact: Contact) -> NodeResult:
    """What a judge leaves open: whether the document is of `contact`, and its date."""
    checks = [
        FieldCheck(
            field="contact",
            outcome=Outcome.UNCERTAIN,
            confidence=0.8,
            reasons=(written("'Stadtwerk' is similar to the contact 'Stadtwerke'"),),
            proposed="Stadtwerk",
            suggestion=str(contact.id),
            candidates=(
                Candidate(
                    value=str(contact.id),
                    label="Stadtwerke",
                    sources=(
                        CandidateSource(signal="signal_llm", score=0.8, quote="Stadtwerk"),
                        CandidateSource(
                            signal="signal_neighbours",
                            names=True,
                            score=2 / 3,
                            votes=2,
                            of=3,
                            documents=(str(new_id()),) * 2,
                        ),
                        CandidateSource(
                            signal="signal_facts", identifiers=("iban",), named_in_text=True
                        ),
                    ),
                ),
            ),
        ),
        FieldCheck(
            field="document_date",
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=(written("the date does not appear in the text"),),
            proposed="2026-03-31",
            label=LabelCheck("Datum", LabelOutcome.APART),
        ),
    ]
    return NodeResult(
        outcome=Outcome.UNCERTAIN,
        reasons=(written("contact, document_date"),),
        model_version="fake-llm 1",
        input={"truncated": False},
        output={"fields": checks_to_json(checks)},
    )


async def yellow(
    api: Api, owner: User, changes: DocumentChanges | None = None
) -> tuple[str, Contact]:
    """A yellow document of `owner` whose contact and date are open, and the contact suggested
    for it; `changes` are what its judge has set."""
    contact = builders.contact("Stadtwerke")
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    judged = MetadataResult(open_contact_and_date(contact), changes or DocumentChanges())
    api.services.pipeline.replace_executor(Node.JUDGE, Returns(judged))
    return await upload(api, auth(owner)), contact


ACTORS = ["owner", "reader", "writer", "stranger", "admin", "read_token"]
"""The actors of a scene whose credentials hold (`Scene.headers`)."""
DENIED = {"expired_token": 401, "revoked_token": 401, "deactivated": 401, "deactivated_admin": 401}
"""The callers of a scene whose credentials do not hold, each with the status they get."""
PEOPLE = ["owner", "reader", "writer", "stranger", "admin"]
"""The actors who can sign in. Each acts with their API token; `Scene.session` signs one in."""


async def upload_many(api: Api, headers: dict[str, str], count: int) -> list[str]:
    """That many documents, processed together: `0.pdf` and so on, the first the oldest."""
    ids = [
        await upload(
            api,
            headers,
            content=unique_pdf(str(number)),
            filename=f"{number}.pdf",
            drain=False,
        )
        for number in range(count)
    ]
    await api.drain()
    return ids


def ids_of(response: httpx2.Response) -> list[str]:
    """The ids of the documents on a page of a list or of the search, in its order."""
    assert response.status_code == 200, response.text
    return [item.get("document", item)["id"] for item in response.json()["items"]]


async def listed_ids(api: Api, headers: dict[str, str], **params: Any) -> list[str]:
    """The ids of the documents in the list, read to its end, one on a page; its order alone
    (`GET /documents/order`) names the same."""
    found: list[str] = []
    cursor = None
    while True:
        query = {**params, "limit": 1, **({"cursor": cursor} if cursor else {})}
        page = await api.client.get(DOCUMENTS, params=query, headers=headers)
        found += ids_of(page)
        cursor = page.json()["next_cursor"]
        if cursor is None:
            break
    order = await api.client.get(f"{DOCUMENTS}/order", params=params, headers=headers)
    assert order.json() == {"ids": found, "total": len(found)}
    return found


@dataclass
class Scene:
    api: Api
    headers: dict[str, dict[str, str]]
    people: dict[str, User]
    owner: User
    shared: Space
    own_space: Space  # another space of the owner, target for moving
    green: str
    yellow: str
    processing: str
    contact: str

    def document(self, which: str) -> str:
        return str(getattr(self, which))

    async def session(self, person: str) -> dict[str, str]:
        """What a browser signed in as `person` (one of `PEOPLE`) sends with a request: the
        cookie of a new session and its CSRF token."""
        async with self.api.sign_in(self.people[person]) as session:
            cookie = "; ".join(f"{one.name}={one.value}" for one in session.client.cookies.jar)
            return {"Cookie": cookie, **session.headers}


async def build_scene(api: Api) -> Scene:
    owner, reader, writer = await api.user("owner"), await api.user("reader"), await api.user()
    stranger, admin = await api.user("stranger"), await api.admin("admin")
    gone = await api.user("deactivated")
    retired = await api.admin("retired")
    shared = await api.shared_space(owner, readers=[reader], editors=[writer, gone])
    own_space = await api.shared_space(owner, name="Private")

    async def put(name: str, *, drain: bool = True) -> str:
        return await upload(
            api,
            auth(owner),
            content=unique_pdf(name),
            filename=f"{name}.pdf",
            space=str(shared.id),
            drain=drain,
        )

    green = await put("green")
    yellow = await put("yellow")
    await api.services.pipeline.reprocess_from(
        Actor(owner.id), DocumentId(UUID(yellow)), Node.JUDGE
    )
    pipeline = api.services.pipeline
    # yellow: the classification is uncertain
    judge = pipeline.replace_executor(Node.JUDGE, Returns(UNCERTAIN))
    await api.drain()
    pipeline.replace_executor(Node.JUDGE, judge)
    processing = await put("new", drain=False)
    for id in (green, yellow):
        document = DocumentId(UUID(id))
        await api.container.object_store.put(archive_key(document), b"%PDF", content_type="x")
        await api.container.object_store.put(preview_key(document), b"RIFF", content_type="x")
    contact = await api.services.master_data.create_contact(Actor(admin.id), "ACME")

    _, expired = await api.services.auth.create_api_token(
        Actor(owner.id),
        "e",
        TokenScope.READ_WRITE,
        expires_at=api.clock.now() + timedelta(seconds=1),
    )
    revoked_token, revoked = await api.services.auth.create_api_token(
        Actor(owner.id), "x", TokenScope.READ_WRITE
    )
    await api.services.auth.revoke_api_token(Actor(owner.id), revoked_token.id)
    api.clock.advance(timedelta(seconds=1))
    await api.services.users.update(Actor(admin.id), gone.id, active=False)
    await api.services.users.update(Actor(admin.id), retired.id, active=False)
    headers = {
        "owner": auth(owner),
        "reader": auth(reader),
        "writer": auth(writer),
        "stranger": auth(stranger),
        "admin": auth(admin),
        "read_token": await api.token(owner, scope=TokenScope.READ),
        "expired_token": bearer(expired),
        "revoked_token": bearer(revoked),
        "deactivated": auth(gone),
        "deactivated_admin": auth(retired),
    }
    people = dict(zip(PEOPLE, (owner, reader, writer, stranger, admin), strict=True))
    return Scene(
        api, headers, people, owner, shared, own_space, green, yellow, processing, str(contact.id)
    )


async def reindex(api: Api) -> None:
    """Bring the search index up to date, as the worker does."""
    indexing = api.services.indexing
    assert indexing is not None
    await indexing.reconcile()
    await builders.drain(indexing)


async def indexed_scene(api: Api) -> Scene:
    """The scene with its documents in the search index."""
    scene = await build_scene(api)
    await reindex(api)
    return scene
