"""The MCP endpoint on the app the REST tests share (`support.endpoint_on`): the app is as
`create_app` builds one with the endpoint, it answers for the test that holds it, and the test
after finds it without the endpoint.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

from lekto.adapters.inbound.rest import MCP_PATH
from tests.api import auth
from tests.unit.adapters.mcp.support import ask_for_tools, mcp_api
from tests.unit.adapters.rest.support import api_with, routes_of


async def test_a_shared_app_with_the_endpoint_has_the_routes_of_one_built_with_it() -> None:
    async with api_with() as first:
        app = first.app
    async with mcp_api() as shared, api_with(mcp=True) as own:
        assert shared.app is app and own.app is not app
        assert routes_of(shared.app) == routes_of(own.app)


async def test_the_endpoint_answers_for_the_test_that_holds_the_app() -> None:
    async with mcp_api() as first:
        app = first.app
        stranger = await first.user()
        known = await ask_for_tools(first.client, auth(stranger))
        assert known.status_code == 200, known.text
    async with mcp_api() as second:
        assert second.app is app
        user = await second.user()
        own = await ask_for_tools(second.client, auth(user))
        assert own.status_code == 200, own.text
        unknown = await ask_for_tools(second.client, auth(stranger))
        assert unknown.status_code == 401


async def test_the_endpoint_leaves_the_shared_app_with_its_test() -> None:
    async with api_with() as before:
        app, routes = before.app, routes_of(before.app)
    async with mcp_api() as with_endpoint:
        assert with_endpoint.app is app
        assert routes_of(app) != routes
    async with api_with() as after:
        assert after.app is app
        assert routes_of(app) == routes
        gone = await after.client.post(MCP_PATH, json={})
        assert gone.status_code == 404
