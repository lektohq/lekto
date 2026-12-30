"""The app the REST tests share (`support.lent_app`): each test finds it pointed at its own
context, and what `create_app` takes from a context is what the sharing knows of.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

import ast
import copy
import inspect
from pathlib import Path
from typing import Any

import pytest
from starlette.routing import BaseRoute

from lekto.adapters.inbound.rest import PREFIX, create_app
from lekto.adapters.inbound.rest.events import EventHub
from lekto.core.domain.events import ClassifierTrained
from lekto.core.domain.rights import Actor
from tests.api import auth
from tests.builders import NOW
from tests.unit.adapters.rest.support import TAKEN_FOR_GOOD, Api, api_with, sample_file

BOUND = {"services.documents", "services.search", "event_bus"}
"""What `create_app` hands the event hub, and `support._bind` again for each test."""
LIFESPAN = "lifespan"  # the function in `create_app` that a shared app does not run


def _routes(routes: list[BaseRoute]) -> list[tuple[Any, ...]]:
    return [
        (type(route).__name__, getattr(route, "path", None), getattr(route, "methods", None))
        for route in routes
    ]


async def test_a_shared_app_is_pointed_at_the_test_that_holds_it() -> None:
    async with api_with() as first:
        app = first.app
        stranger = await first.admin()
    async with api_with() as second:
        assert second.app is app
        assert app.state.context.services is second.services
        admin = await second.admin()
        users = await second.client.get(f"{PREFIX}/users", headers=auth(admin))
        assert [user["id"] for user in users.json()] == [str(admin.id)]
        unknown = await second.client.get(f"{PREFIX}/users", headers=auth(stranger))
        assert unknown.status_code == 401


async def test_a_shared_app_hears_the_events_of_the_test_that_holds_it() -> None:
    async with api_with() as first:
        app = first.app
    async with api_with() as second:
        assert second.app is app
        user = await second.user()
        hub: EventHub = app.state.hub
        place = hub.place(user.id)
        assert place is not None
        async with hub.listen(Actor(user.id), place) as listener:
            async with second.container.unit_of_work() as uow:
                await uow.outbox.add([ClassifierTrained(occurred_at=NOW, number=4, examples=1)])
                await uow.commit()
            await second.container.event_bus.dispatch()
            assert isinstance(listener.queue.get_nowait(), ClassifierTrained)


async def test_a_shared_app_has_the_routes_and_the_state_of_one_of_its_own() -> None:
    async with api_with() as first:
        app = first.app
    async with api_with() as shared, api_with(own=True) as own:
        assert shared.app is app and own.app is not app
        assert _routes(shared.app.routes) == _routes(own.app.routes)
        assert set(vars(shared.app.state)["_state"]) == set(vars(own.app.state)["_state"])
        assert set(vars(own.app.state)["_state"]) == {"context", "hub"}


async def test_an_app_whose_routes_a_test_changed_is_not_shared_again() -> None:
    async def nothing() -> None:
        return None

    async with api_with() as first:
        app = first.app
        app.add_api_route(f"{PREFIX}/nothing", nothing)
    async with api_with() as second:
        assert second.app is not app
        missing = await second.client.get(f"{PREFIX}/nothing")
        assert missing.status_code == 404


async def test_a_shared_app_hands_each_test_the_document_as_it_was_built() -> None:
    async with api_with() as first:
        app = first.app
        document = app.openapi()
        built = copy.deepcopy(document)
        document["paths"].clear()
    async with api_with() as second:
        assert second.app is app
        assert second.app.openapi() == built
        served = await second.client.get(f"{PREFIX}/openapi.json")
        assert served.json() == built


async def test_two_tests_at_once_hold_two_apps() -> None:
    async with api_with() as first, api_with() as second:
        assert first.app is not second.app
        assert first.app.state.context.services is first.services


async def test_a_shared_app_runs_no_lifespan(api: Api) -> None:
    with pytest.raises(AssertionError, match="own=True"):
        async with api.app.router.lifespan_context(api.app):
            pass


async def test_what_create_app_takes_for_good_gets_another_app(tmp_path: Path) -> None:
    async with api_with() as usual:
        app = usual.app
    async with api_with(ui_directory=tmp_path) as with_ui:
        assert with_ui.app is not app
    async with api_with() as again:
        assert again.app is app


async def test_what_a_request_reads_from_the_context_is_the_test_s() -> None:
    async with api_with() as usual:
        app = usual.app
    async with api_with(max_upload=10) as small:
        assert small.app is app
        user = await small.user()
        response = await small.client.post(
            f"{PREFIX}/documents", files=sample_file(), headers=auth(user)
        )
        assert response.status_code == 413


def test_create_app_takes_from_its_context_what_the_shared_app_knows_of() -> None:
    """Outside its lifespan, `create_app` reads of its context only what a shared app is built
    by (`TAKEN_FOR_GOOD`) and what it is pointed at again (`BOUND`): anything else would stay
    the first test's."""
    (function,) = ast.parse(inspect.getsource(create_app)).body
    assert isinstance(function, ast.FunctionDef)
    (lifespan,) = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == LIFESPAN
    ]
    later = {id(node) for node in ast.walk(lifespan)}
    read = set()
    for node in ast.walk(function):
        if id(node) in later or not isinstance(node, ast.Attribute):
            continue
        names = _chain(node)
        if names[:1] == ["context"]:
            read.add(".".join(names[1:3] if names[1] == "services" else names[1:2]))
    read.discard("services")  # the start of a longer chain
    assert read == BOUND | set(TAKEN_FOR_GOOD)
    in_lifespan = {
        ".".join(_chain(node)[1:2])
        for node in ast.walk(lifespan)
        if isinstance(node, ast.Attribute) and _chain(node)[:1] == ["context"]
    }
    assert in_lifespan == {"event_bus", "wakeup", "events_poll_interval"}


def _chain(node: ast.expr) -> list[str]:
    """The names of an attribute chain (`context.services.search` -> its three names); empty
    if it starts at something else than a name."""
    names: list[str] = []
    while isinstance(node, ast.Attribute):
        names.insert(0, node.attr)
        node = node.value
    return [node.id, *names] if isinstance(node, ast.Name) else []
