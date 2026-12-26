"""`/mailboxes` with OAuth: the client's secret and the tokens never come back, and the browser
comes back from the provider to the web UI.

Why it is built so: `.knowledge/architecture/lekto-reasons-mail-oauth.md`."""

from typing import Any

import pytest

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.outbound.memory import FakeMailOAuth, MemoryMailServer
from lekto.core.domain.encoding import query_parameters
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.users import Role, User
from tests.api import auth
from tests.builders import NOW, PUBLIC_URL
from tests.mails import LOGIN
from tests.unit.adapters.rest.support import Api, Session, post

MAILBOXES = f"{PREFIX}/mailboxes"
CALLBACK = f"{MAILBOXES}/oauth/callback"
FLOW = "__Host-lekto_mail_sign_in"
OWN = {
    "provider": "custom",
    "client_id": "lekto-mail",
    "client_secret": "client-secret",
    "authorize_url": "https://login.example.test/authorize",
    "token_url": "https://login.example.test/token",
    "scopes": ["mail.read", "offline_access"],
}
BODY = {
    "name": "Household",
    "host": LOGIN.host,
    "port": LOGIN.port,
    "security": "tls",
    "username": LOGIN.username,
    "oauth": OWN,
}


def _provider(api: Api) -> FakeMailOAuth:
    provider = api.container.mail_oauth
    assert isinstance(provider, FakeMailOAuth)
    return provider


async def _begin(session: Session, id: str) -> str:
    """Where the browser goes to sign in for the mailbox."""
    answer = await session.client.post(f"{MAILBOXES}/{id}/oauth/sign-in", headers=session.headers)
    assert answer.status_code == 200, answer.text
    cookie = answer.headers["set-cookie"].lower()
    assert cookie.startswith(f"{FLOW.lower()}=")
    assert all(part in cookie for part in ("httponly", "secure", "samesite=lax", "path=/;"))
    url = answer.json()["authorization_url"]
    assert isinstance(url, str)
    return url


async def _back(session: Session, **query: str) -> str:
    """Where the callback sends the browser that comes back with `query`; the cookie of the
    sign-in is gone either way."""
    answer = await session.client.get(CALLBACK, params=query)
    assert answer.status_code == 303, answer.text
    assert FLOW not in session.client.cookies
    location = answer.headers["location"]
    assert isinstance(location, str)
    return location


async def _mailbox(api: Api, admin: User, **parts: Any) -> dict[str, Any]:
    made = await post(api, "/mailboxes", BODY | parts, auth(admin))
    assert isinstance(made, dict)
    return made


async def test_a_mailbox_is_signed_in_for_with_the_browser(public_api: Api) -> None:
    api = public_api
    admin = await api.admin()
    server = api.container.mail_server
    assert isinstance(server, MemoryMailServer)
    server.add_account(LOGIN).tokens = {"access-1"}
    mailbox = await _mailbox(api, admin)
    shown = {name: value for name, value in OWN.items() if name != "client_secret"}
    assert mailbox["oauth"] == shown | {"tenant": None, "signed_in_at": None}
    assert "client-secret" not in str(mailbox)

    info = (await api.client.get(f"{MAILBOXES}/oauth", headers=auth(admin))).json()
    assert info == {"redirect_uri": f"{PUBLIC_URL}{CALLBACK}"}
    where = {key: BODY[key] for key in ("host", "port", "security", "username")}
    where["mailbox_id"] = mailbox["id"]
    early = await api.client.post(f"{MAILBOXES}/test", json=where, headers=auth(admin))
    assert early.json()["error"]["code"] == "mail_sign_in_first"

    async with api.sign_in(admin) as session:
        url = await _begin(session, mailbox["id"])
        query = query_parameters(url)
        assert query["redirect_uri"] == info["redirect_uri"]
        code = _provider(api).consent(url)
        back = await _back(session, code=code, state=query["state"])
    assert back == f"/ui/system?tab=intake&signed_in={mailbox['id']}"
    stored = await api.client.get(f"{MAILBOXES}/{mailbox['id']}", headers=auth(admin))
    assert stored.json()["oauth"]["signed_in_at"] == NOW.isoformat().replace("+00:00", "Z")
    for secret in ("client-secret", "access-1", "refresh-1"):
        assert secret not in stored.text
    tested = await api.client.post(f"{MAILBOXES}/test", json=where, headers=auth(admin))
    assert tested.json()["ok"] is True


async def test_the_browser_comes_back_with_why_it_failed(public_api: Api) -> None:
    api = public_api
    admin = await api.admin()
    id = (await _mailbox(api, admin))["id"]
    provider = _provider(api)
    unreachable = because(ReasonCode.MAIL_OAUTH_UNREACHABLE, provider="login.example.test")

    async with api.sign_in(admin) as session:

        async def failure(*, lasting: bool = True, **query: str) -> str:
            url = await _begin(session, id)
            code = provider.consent(url, lasting=lasting)
            back = await _back(
                session, **(query or {"code": code, "state": query_parameters(url)["state"]})
            )
            start, _, error = back.partition("&error=")
            assert start == "/ui/system?tab=intake"
            return error

        assert await failure(error="access_denied") == "denied"
        assert await failure(state="only") == "denied"
        assert await failure(code="x", state="other") == "failed"
        assert await failure(code="x", state="ä") == "failed"
        assert await failure(lasting=False) == "not_lasting"
        provider.secret = "another"
        assert await failure() == "client"
        provider.failing = unreachable
        assert await failure() == "provider"
        provider.failing, provider.secret = None, "client-secret"
        # Without the browser's cookie, and signed out: no session, no access.
        url = await _begin(session, id)
        query = {"code": provider.consent(url), "state": query_parameters(url)["state"]}
        async with api.sign_in(admin) as other:
            assert (await _back(other, **query)).endswith("&error=failed")
        session.client.cookies.delete("__Host-lekto_session")
        assert (await _back(session, **query)).endswith("&error=failed")
    stored = await api.client.get(f"{MAILBOXES}/{id}", headers=auth(admin))
    assert stored.json()["oauth"]["signed_in_at"] is None


async def test_the_codes_of_the_way_back_stand_in_the_specification(api: Api) -> None:
    codes = api.app.openapi()["x-mail-sign-in-errors"]
    assert codes == ["client", "denied", "failed", "not_lasting", "provider"]


async def test_an_api_token_signs_in_for_no_mailbox(public_api: Api) -> None:
    """The way back needs the browser."""
    admin = await public_api.admin()
    id = (await _mailbox(public_api, admin))["id"]
    answer = await public_api.client.post(f"{MAILBOXES}/{id}/oauth/sign-in", headers=auth(admin))
    assert answer.status_code == 403


async def test_without_a_public_url_there_is_no_way_back(api: Api) -> None:
    admin = await api.admin()
    id = (await _mailbox(api, admin))["id"]
    info = await api.client.get(f"{MAILBOXES}/oauth", headers=auth(admin))
    assert info.json() == {"redirect_uri": None}
    async with api.sign_in(admin) as session:
        refused = await session.client.post(
            f"{MAILBOXES}/{id}/oauth/sign-in", headers=session.headers
        )
    assert refused.status_code == 422
    assert refused.json()["reason"]["code"] == "mail_oauth_no_public_url"


async def test_only_who_manages_the_intake_reads_where_the_browser_comes_back(api: Api) -> None:
    user = await api.user("jane", Role.USER)
    assert (await api.client.get(f"{MAILBOXES}/oauth", headers=auth(user))).status_code == 403
    assert (await api.client.get(f"{MAILBOXES}/oauth")).status_code == 401


async def test_a_known_provider_needs_no_server(api: Api) -> None:
    admin = await api.admin()
    body = {
        "name": "Büro",
        "username": "office@example.test",
        "oauth": {
            "provider": "microsoft",
            "client_id": "lekto",
            "client_secret": "client-secret",
            "tenant": "example.test",
        },
    }
    made = await post(api, "/mailboxes", body, auth(admin))
    assert (made["host"], made["port"], made["security"]) == ("outlook.office365.com", 993, "tls")
    assert made["oauth"]["tenant"] == "example.test"
    url = f"{MAILBOXES}/{made['id']}"

    kept = {"provider": "microsoft", "client_id": "lekto"}
    changed = await api.client.patch(url, json={"oauth": kept}, headers=auth(admin))
    assert changed.status_code == 200, changed.text
    assert changed.json()["oauth"]["tenant"] == "common"
    again = await api.client.patch(
        url, json={"oauth": {"provider": "google", "client_id": "lekto"}}, headers=auth(admin)
    )
    assert (again.status_code, again.json()["reason"]["code"]) == (422, "mail_oauth_secret_again")
    password = {"password": "app-password", "host": "imap.example.test"}
    back = await api.client.patch(url, json=password, headers=auth(admin))
    assert (back.json()["oauth"], back.json()["host"]) == (None, "imap.example.test")


@pytest.mark.parametrize(
    "parts",
    [
        {"password": "app-password"},
        {"oauth": None},
        {"host": None},
        {"security": "none"},
        {"oauth": {**OWN, "client_secret": None}},
        {"oauth": {**OWN, "client_secret": " "}},
        {"oauth": {**OWN, "token_url": "http://login.example.test/token"}},
        {"oauth": {**OWN, "scopes": ["a b"]}},
        {"oauth": {**OWN, "provider": "yahoo"}},
    ],
    ids=str,
)
async def test_what_does_not_go_together_is_refused(api: Api, parts: dict[str, Any]) -> None:
    admin = await api.admin()
    answer = await api.client.post(MAILBOXES, json=BODY | parts, headers=auth(admin))
    assert answer.status_code == 422, answer.text
    assert "client-secret" not in answer.text
