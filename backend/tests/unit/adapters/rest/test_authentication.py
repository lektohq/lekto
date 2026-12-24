"""Authentication over HTTP: no endpoint without it, sessions and their cookie, CSRF, API tokens
and their scope, the own account.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import re
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from lekto import __version__
from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.app import DOCS_PATH
from lekto.adapters.inbound.rest.auth import CSRF_HEADER, READS_KEY
from lekto.adapters.inbound.rest.version import API_VERSION
from lekto.core.domain.errors import AuthenticationError
from lekto.core.domain.identity import (
    KNOWN_DEVICE_LIFETIME,
    PASSWORD_MAX_LENGTH,
    RECOVERY_CODE_COUNT,
    TokenScope,
)
from lekto.core.domain.rights import Actor
from tests import builders
from tests.api import auth, bearer
from tests.builders import PASSWORD, SAMPLES
from tests.unit.adapters.rest.support import Api, api_with

PUBLIC = {
    ("POST", f"{PREFIX}/auth/login"),
    ("GET", f"{PREFIX}/auth/oidc"),
    ("GET", f"{PREFIX}/auth/oidc/login"),
    ("GET", f"{PREFIX}/auth/oidc/callback"),
    ("GET", f"{PREFIX}/health"),
}
BESIDE = {DOCS_PATH, f"{PREFIX}/openapi.json"}
"""The public routes beside the API's own (`add_route`, FastAPI's OpenAPI document)."""
NEW_PASSWORD = "another long passphrase"
PROBLEM = "application/problem+json"


def templates(api: Api) -> list[tuple[str, str]]:
    """Every registered API route: method and path template."""
    return [
        (method, context.path_format or "")
        for context in iter_route_contexts(api.app.routes)
        if isinstance(context.original_route, APIRoute)
        for method in sorted(context.methods or ())
    ]


def test_the_public_routes_are_exactly_these(api: Api) -> None:
    registered = set(templates(api))
    assert registered >= PUBLIC
    openapi = api.app.openapi()
    public = {
        (method.upper(), path)
        for path, item in openapi["paths"].items()
        for method, operation in item.items()
        if operation["security"] == []
    }
    assert public == PUBLIC


async def test_every_other_route_needs_authentication(api: Api) -> None:
    """New routes are protected by default: this fails for a route that is not."""
    checked = 0
    for method, template in templates(api):
        if (method, template) in PUBLIC:
            continue
        path = re.sub(r"\{[^}]+\}", str(UUID(int=1)), template)
        for headers in ({}, {"Authorization": "Bearer lekto_wrong"}, {"Authorization": "Basic x"}):
            response = await api.client.request(method, path, headers=headers, json={})
            assert response.status_code == 401, (method, path, headers, response.text)
            assert response.headers["content-type"] == PROBLEM
            assert response.headers["www-authenticate"] == "Bearer"
        api.client.cookies.set("__Host-lekto_session", "forged")
        response = await api.client.request(method, path, json={})
        api.client.cookies.clear()
        assert response.status_code == 401, (method, path)
        checked += 1
    assert checked >= 50


async def test_a_route_beside_the_api_is_known_or_needs_authentication(api: Api) -> None:
    """A route added with `add_route` below the prefix is no `APIRoute` and no part of the
    OpenAPI document: it is one of the known public ones, or it asks for authentication too."""
    beside = {
        context.path_format or ""
        for context in iter_route_contexts(api.app.routes)
        if not isinstance(context.original_route, APIRoute)
        and (context.path_format or "").startswith(PREFIX)
    }
    assert beside >= BESIDE
    for path in sorted(beside - BESIDE):
        response = await api.client.get(re.sub(r"\{[^}]+\}", str(UUID(int=1)), path))
        assert response.status_code == 401, path


# --- sessions -----------------------------------------------------------------------------------


async def test_login_sets_a_secure_cookie(api: Api) -> None:
    user = await api.user("alice")
    response = await api.client.post(
        f"{PREFIX}/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == str(user.id) and body["method"] == "password"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-lekto_session=")
    lasts = f"Max-Age={builders.SESSIONS.max_age.total_seconds():.0f}"
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", lasts):
        assert attribute.lower() in cookie.lower(), attribute
    assert "Domain" not in cookie
    token = cookie.split(";")[0].split("=", 1)[1]
    assert token not in response.text
    me = await api.client.get(f"{PREFIX}/auth/me")
    assert me.json()["authenticated_with"] == "session"
    assert me.json()["csrf_token"] == body["csrf_token"]
    assert me.json()["lekto_version"] == __version__
    assert me.json()["shortcut_url"] is None  # none configured: the web UI offers no shortcut


async def test_insecure_cookies_only_when_configured() -> None:
    async with api_with(cookie_secure=False) as api:
        await api.services.users.bootstrap_admin("alice", PASSWORD)
        client = api.client
        response = await client.post(
            f"{PREFIX}/auth/login", json={"username": "alice", "password": PASSWORD}
        )
        cookie = response.headers["set-cookie"]
        assert cookie.startswith("lekto_session=") and "secure" not in cookie.lower()
        assert (await client.get(f"{PREFIX}/auth/me")).status_code == 200


async def test_failed_logins_look_alike(api: Api) -> None:
    await api.user("alice")
    answers = [
        await api.client.post(f"{PREFIX}/auth/login", json={"username": name, "password": pw})
        for name, pw in [("alice", "wrong password!"), ("nobody", PASSWORD)]
    ]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()
    assert "set-cookie" not in answers[0].headers


async def test_login_only_as_json(api: Api) -> None:
    await api.user("alice")
    response = await api.client.post(
        f"{PREFIX}/auth/login", data={"username": "alice", "password": PASSWORD}
    )
    assert response.status_code == 415
    response = await api.client.post(
        f"{PREFIX}/auth/login",
        content=f'{{"username": "alice", "password": "{PASSWORD}"}}',
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 415


async def test_too_many_failures_answer_429(api: Api) -> None:
    await api.user("alice")
    for _ in range(6):
        await api.client.post(
            f"{PREFIX}/auth/login", json={"username": "alice", "password": "wrong password!"}
        )
    response = await api.client.post(
        f"{PREFIX}/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "1"


async def test_a_known_browser_signs_in_while_guesses_block_the_account(api: Api) -> None:
    await api.user("alice")
    login = f"{PREFIX}/auth/login"
    first = await api.client.post(login, json={"username": "alice", "password": PASSWORD})
    [cookie] = [c for c in first.headers.get_list("set-cookie") if "lekto_device" in c]
    assert cookie.startswith("__Secure-lekto_device=")
    lasts = f"Max-Age={KNOWN_DEVICE_LIFETIME.total_seconds():.0f}"
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", f"Path={login}", lasts):
        assert attribute.lower() in cookie.lower(), attribute
    device = cookie.split(";")[0].split("=", 1)[1]
    async with api.new_client() as elsewhere:
        for _ in range(6):
            await elsewhere.post(login, json={"username": "alice", "password": "wrong password!"})
        blocked = await elsewhere.post(login, json={"username": "alice", "password": PASSWORD})
        assert blocked.status_code == 429
    known = await api.client.post(login, json={"username": "alice", "password": PASSWORD})
    assert known.status_code == 200, known.text
    renewed = [c for c in known.headers.get_list("set-cookie") if "lekto_device" in c]
    assert [c.split(";")[0] for c in renewed] == [f"__Secure-lekto_device={device}"]


async def test_changes_with_a_session_need_the_csrf_token(api: Api) -> None:
    user = await api.user("alice")
    async with api.sign_in(user) as session:
        client = session.client
        url = f"{PREFIX}/spaces"
        assert (await client.get(url)).status_code == 200  # reading needs none
        missing = await client.post(url, json={"name": "A"})
        assert missing.status_code == 403
        assert CSRF_HEADER in missing.json()["detail"]
        wrong = await client.post(url, json={"name": "A"}, headers={CSRF_HEADER: "x" * 64})
        assert wrong.status_code == 403
        latin = await client.post(url, json={"name": "A"}, headers={CSRF_HEADER.encode(): b"\xe4"})
        assert latin.status_code == 403  # not a 500
        right = await client.post(url, json={"name": "A"}, headers=session.headers)
        assert right.status_code == 201
        # Another session's CSRF token does not fit.
        async with api.sign_in(user) as other:
            pass
        crossed = await client.post(url, json={"name": "B"}, headers=other.headers)
        assert crossed.status_code == 403


async def test_logout_ends_the_session(api: Api) -> None:
    async with api.sign_in(await api.user()) as session:
        client = session.client
        response = await client.post(f"{PREFIX}/auth/logout", headers=session.headers)
        assert response.status_code == 204
        assert "max-age=0" in response.headers["set-cookie"].lower()
        assert (await client.get(f"{PREFIX}/auth/me")).status_code == 401


async def test_signing_in_again_ends_the_former_session(api: Api) -> None:
    user = await api.user()
    async with api.sign_in(user) as session:
        client = session.client
        former = client.cookies["__Host-lekto_session"]
        again = await client.post(
            f"{PREFIX}/auth/login", json={"username": user.username, "password": PASSWORD}
        )
        assert again.status_code == 200
        assert client.cookies["__Host-lekto_session"] != former
        with pytest.raises(AuthenticationError):
            await api.services.auth.authenticate_session(former)
        assert (await client.get(f"{PREFIX}/auth/me")).status_code == 200


async def test_sessions_expire(api: Api) -> None:
    async with api.sign_in(await api.user()) as session:
        client = session.client
        api.clock.advance(builders.SESSIONS.idle)
        assert (await client.get(f"{PREFIX}/auth/me")).status_code == 401


async def test_second_factor_over_http(api: Api) -> None:
    user = await api.user("alice")
    async with api.sign_in(user) as session:
        client = session.client
        setup = await client.post(
            f"{PREFIX}/auth/totp", json={"password": PASSWORD}, headers=session.headers
        )
        assert setup.status_code == 201
        secret = setup.json()["secret"]
        code = api.container.totp.code(secret, api.clock.now())
        confirmed = await client.post(
            f"{PREFIX}/auth/totp/confirm", json={"code": code}, headers=session.headers
        )
        assert len(confirmed.json()["recovery_codes"]) == RECOVERY_CODE_COUNT
    login = {"username": "alice", "password": PASSWORD}
    response = await api.client.post(f"{PREFIX}/auth/login", json=login)
    assert response.status_code == 401
    assert response.json()["second_factor_required"] is True
    api.clock.advance(timedelta(seconds=30))
    code = api.container.totp.code(secret, api.clock.now())
    response = await api.client.post(f"{PREFIX}/auth/login", json={**login, "code": code})
    assert response.status_code == 200
    recovery = confirmed.json()["recovery_codes"][0]
    response = await api.client.post(
        f"{PREFIX}/auth/login", json={**login, "recovery_code": recovery}
    )
    assert response.status_code == 200
    me = (await api.client.get(f"{PREFIX}/auth/me")).json()
    assert me["totp_enabled"] is True


async def test_password_change_over_http(api: Api) -> None:
    user = await api.user("alice")
    async with api.sign_in(user) as session, api.sign_in(user) as other:
        client, other_client = session.client, other.client
        response = await client.post(
            f"{PREFIX}/auth/password",
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
            headers=session.headers,
        )
        assert response.status_code == 200
        assert "__Host-lekto_session=" in response.headers["set-cookie"]
        # The known devices are forgotten; this browser is known again by a new cookie.
        devices = [c for c in response.headers.get_list("set-cookie") if "lekto_device" in c]
        assert [c.split("=")[0] for c in devices] == ["__Secure-lekto_device"]
        new_csrf = response.json()["csrf_token"]
        assert new_csrf != session.csrf_token
        assert (await client.get(f"{PREFIX}/auth/me")).status_code == 200  # renewed
        assert (await other_client.get(f"{PREFIX}/auth/me")).status_code == 401
    assert (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).status_code == 200


async def test_the_core_bounds_a_new_password_after_nfkc(api: Api) -> None:
    """The API takes a longer password than the core (`MAX_ACCOUNT_PASSWORD`): a new one
    too long gets the core's reason with its bound, one that NFKC makes short enough is taken."""
    user = await api.user()
    async with api.sign_in(user) as session:
        url, headers = f"{PREFIX}/auth/password", session.headers
        too_long = {"current_password": PASSWORD, "new_password": "x" * (PASSWORD_MAX_LENGTH + 1)}
        refused = await session.client.post(url, json=too_long, headers=headers)
        reason = refused.json()["reason"]
        assert (refused.status_code, reason["code"]) == (422, "password_too_long")
        assert reason["params"] == {"max": PASSWORD_MAX_LENGTH}
        composed = "é" * PASSWORD_MAX_LENGTH  # twice as long, an "é" each after NFKC
        taken = await session.client.post(
            url, json={"current_password": PASSWORD, "new_password": composed}, headers=headers
        )
        assert taken.status_code == 200, taken.text


# --- API tokens ---------------------------------------------------------------------------------


async def test_tokens_over_http(api: Api) -> None:
    user = await api.user()
    async with api.sign_in(user) as session:
        client = session.client
        created = await client.post(
            f"{PREFIX}/auth/tokens",
            json={"name": "scanner", "scope": "read"},
            headers=session.headers,
        )
        assert created.status_code == 201
        token = created.json()["token"]
        assert token.startswith("lekto_")
        listed = (await client.get(f"{PREFIX}/auth/tokens")).json()
        assert [t["name"] for t in listed] == ["tests", "scanner"]
        assert token not in str(listed)

        read = bearer(token)
        me = (await api.client.get(f"{PREFIX}/auth/me", headers=read)).json()
        assert me["authenticated_with"] == "token" and me["token_scope"] == "read"
        assert me["csrf_token"] is None
        assert (await api.client.get(f"{PREFIX}/spaces", headers=read)).status_code == 200
        denied = await api.client.post(f"{PREFIX}/spaces", json={"name": "A"}, headers=read)
        assert denied.status_code == 403

        id = created.json()["id"]
        revoked = await client.delete(f"{PREFIX}/auth/tokens/{id}", headers=session.headers)
        assert revoked.status_code == 204
        assert (await api.client.get(f"{PREFIX}/auth/me", headers=read)).status_code == 401


async def test_a_bearer_header_wins_over_a_cookie(api: Api) -> None:
    alice, bob = await api.user("alice"), await api.user("bob")
    async with api.sign_in(alice) as session:
        client = session.client
        me = await client.get(f"{PREFIX}/auth/me", headers=auth(bob))
        assert me.json()["user"]["username"] == "bob"
        broken = await client.get(f"{PREFIX}/auth/me", headers=bearer("lekto_wrong"))
        assert broken.status_code == 401


async def test_expired_tokens_are_refused(api: Api) -> None:
    user = await api.user()
    _, token = await api.services.auth.create_api_token(
        Actor(user.id), "short", TokenScope.READ, expires_at=api.clock.now() + timedelta(hours=1)
    )
    assert (await api.client.get(f"{PREFIX}/auth/me", headers=bearer(token))).status_code == 200
    api.clock.advance(timedelta(hours=1))
    assert (await api.client.get(f"{PREFIX}/auth/me", headers=bearer(token))).status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/auth/logout", None),
        ("POST", "/auth/password", {"current_password": PASSWORD, "new_password": NEW_PASSWORD}),
        ("DELETE", "/auth/sessions", None),
        ("POST", "/auth/totp", {"password": PASSWORD}),
        ("POST", "/auth/totp/confirm", {"code": "123456"}),
        ("POST", "/auth/totp/disable", {"code": "123456"}),
        ("POST", "/auth/totp/recovery-codes", {"code": "123456"}),
        ("GET", "/auth/tokens", None),
        ("POST", "/auth/tokens", {"name": "x", "scope": "read_write"}),
        ("DELETE", f"/auth/tokens/{UUID(int=1)}", None),
        ("POST", "/auth/oidc/link", None),
        ("DELETE", "/auth/oidc/link", None),
        # admin endpoints that change sign-in data
        ("POST", "/users", {"username": "new", "password": NEW_PASSWORD}),
        ("POST", f"/users/{UUID(int=1)}/password", {"password": NEW_PASSWORD}),
        ("DELETE", f"/users/{UUID(int=1)}/totp", None),
        ("DELETE", f"/users/{UUID(int=1)}/oidc", None),
        ("DELETE", f"/users/{UUID(int=1)}", None),  # takes the sign-in data away
        ("POST", f"/users/{UUID(int=1)}/restore", None),  # brings the account back
        ("PUT", "/auth/me/preferences", {"character_keys": False}),
    ],
)
async def test_tokens_cannot_manage_the_sign_in(
    api: Api, method: str, path: str, body: object
) -> None:
    user = await api.admin()
    response = await api.client.request(method, PREFIX + path, json=body, headers=auth(user))
    assert response.status_code == 403, response.text
    assert "session" in response.json()["detail"]


async def test_deactivated_accounts_are_refused(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    async with api.sign_in(user) as session:
        response = await api.client.patch(
            f"{PREFIX}/users/{user.id}", json={"active": False}, headers=auth(admin)
        )
        assert response.status_code == 200
        assert (await session.client.get(f"{PREFIX}/auth/me")).status_code == 401
    assert (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).status_code == 401


# --- an admin's API token and the admin's own account -------------------------------------------


async def test_an_admin_token_cannot_reset_the_admins_own_password(api: Api) -> None:
    """Managing the own sign-in needs a session (`/auth/*`): an admin's `read_write` token
    neither resets the admin's own password nor turns TOTP off."""
    admin = await api.admin("root")
    headers = auth(admin)  # a `read_write` API token
    reset = await api.client.post(
        f"{PREFIX}/users/{admin.id}/password", json={"password": NEW_PASSWORD}, headers=headers
    )
    assert reset.status_code == 403, reset.text
    totp_off = await api.client.delete(f"{PREFIX}/users/{admin.id}/totp", headers=headers)
    assert totp_off.status_code == 403, totp_off.text


async def test_an_admin_token_promotes_nobody_and_keeps_the_admins_active(api: Api) -> None:
    """A token neither promotes another account to admin nor deactivates an admin; a session
    does."""
    admin, other, second = await api.admin("root"), await api.user("bob"), await api.admin("eve")
    promoted = await api.client.patch(
        f"{PREFIX}/users/{other.id}", json={"role": "admin"}, headers=auth(admin)
    )
    assert promoted.status_code == 403, promoted.text
    assert "session" in promoted.json()["detail"]
    locked = await api.client.patch(
        f"{PREFIX}/users/{second.id}", json={"active": False}, headers=auth(admin)
    )
    assert locked.status_code == 403, locked.text
    # A migration deactivates users with a token; that still works.
    off = await api.client.patch(
        f"{PREFIX}/users/{other.id}", json={"active": False}, headers=auth(admin)
    )
    assert off.status_code == 200 and off.json()["active"] is False
    on = await api.client.patch(
        f"{PREFIX}/users/{other.id}", json={"active": True, "role": "user"}, headers=auth(admin)
    )
    assert on.status_code == 200 and on.json()["role"] == "user"
    async with api.sign_in(admin) as session:
        response = await session.client.patch(
            f"{PREFIX}/users/{other.id}", json={"role": "admin"}, headers=session.headers
        )
        assert response.status_code == 200, response.text


async def test_an_admin_token_does_not_lead_to_a_session(api: Api) -> None:
    """The chain token -> password reset -> session breaks at the reset."""
    admin = await api.admin("root")
    await api.client.post(
        f"{PREFIX}/users/{admin.id}/password", json={"password": NEW_PASSWORD}, headers=auth(admin)
    )
    response = await api.client.post(
        f"{PREFIX}/auth/login", json={"username": "root", "password": NEW_PASSWORD}
    )
    assert response.status_code == 401, "the token's holder signed in with a session"


async def test_auth_answers_are_not_stored(api: Api) -> None:
    """Caches keep no answer below /auth nor any other answer of the API, errors included, and
    browsers sniff no type. Health and the API description are public."""
    user = await api.user("alice")
    answers = [
        await api.client.post(
            f"{PREFIX}/auth/login", json={"username": "alice", "password": PASSWORD}
        ),
        await api.client.get(f"{PREFIX}/auth/me"),
        await api.client.post(
            f"{PREFIX}/auth/login", json={"username": "alice", "password": "wrong password!"}
        ),
        await api.client.get(f"{PREFIX}/auth/oidc/login"),  # 404 without a provider
        await api.client.get(f"{PREFIX}/auth/tokens", headers=auth(user)),  # 403
    ]
    answers += [
        await api.client.get(f"{PREFIX}/spaces", headers=auth(user)),
        await api.client.post(f"{PREFIX}/documents/search", json={"q": "x"}, headers=auth(user)),
        await api.client.get(f"{PREFIX}/users/{UUID(int=7)}", headers=auth(user)),  # 404
    ]
    for answer in answers:
        assert answer.headers["cache-control"] == "no-store", answer.request.url
        assert answer.headers["x-content-type-options"] == "nosniff", answer.request.url
        assert answer.headers["referrer-policy"] == "no-referrer", answer.request.url
    for path in ("/health", "/openapi.json"):
        public = await api.client.get(PREFIX + path)
        assert public.status_code == 200
        assert "cache-control" not in public.headers, path
        # Not personal, but not sniffed either.
        assert public.headers["x-content-type-options"] == "nosniff", path


async def test_token_expiry_may_have_any_offset(api: Api) -> None:
    async with api.sign_in(await api.user()) as session:
        response = await session.client.post(
            f"{PREFIX}/auth/tokens",
            json={"name": "cli", "scope": "read", "expires_at": "2030-01-01T02:00:00+02:00"},
            headers=session.headers,
        )
    assert response.status_code == 201, response.text
    assert response.json()["expires_at"] == "2030-01-01T00:00:00Z"


async def test_an_upload_token_uploads_and_does_nothing_else(api: Api) -> None:
    """The scope `upload` (a shortcut on a phone): `POST /documents`, nothing else, not even
    reading what it uploaded."""
    user = await api.user()
    _, token = await api.services.auth.create_api_token(
        Actor(user.id), "shortcut", TokenScope.UPLOAD
    )
    headers = bearer(token)
    files = {"file": ("scan.pdf", (SAMPLES / "scan.pdf").read_bytes(), "application/pdf")}
    uploaded = await api.client.post(f"{PREFIX}/documents", files=files, headers=headers)
    assert uploaded.status_code == 202, uploaded.text
    document = uploaded.json()["id"]
    again = await api.client.post(f"{PREFIX}/documents", files=files, headers=headers)
    assert again.status_code == 409
    assert again.json()["existing_document_id"] == document
    for method, path, body in [
        ("GET", "/documents", None),
        ("GET", f"/documents/{document}", None),
        ("GET", "/auth/me", None),
        ("POST", "/spaces", {"name": "A"}),
        ("POST", "/documents/search", {"q": "x"}),
    ]:
        refused = await api.client.request(method, PREFIX + path, json=body, headers=headers)
        assert refused.status_code == 403, (method, path)
        assert refused.json()["reason"]["code"] == "upload_only_token"


async def test_a_read_token_does_not_upload(api: Api) -> None:
    user = await api.user()
    _, token = await api.services.auth.create_api_token(Actor(user.id), "reader", TokenScope.READ)
    files = {"file": ("scan.pdf", (SAMPLES / "scan.pdf").read_bytes(), "application/pdf")}
    refused = await api.client.post(f"{PREFIX}/documents", files=files, headers=bearer(token))
    assert refused.status_code == 403
    assert refused.json()["reason"]["code"] == "read_only_token"


async def test_me_names_the_shortcut_the_server_offers() -> None:
    link = "https://www.icloud.com/shortcuts/8d752558e38f4f64bf9c61faa4694a75"
    async with api_with(shortcut_url=link) as api:
        user = await api.user()
        me = (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).json()
    assert me["shortcut_url"] == link


# Every POST that only reads (`.knowledge/architecture/no-plain-data-in-urls.md`): it stores
# nothing, so a `read` token may call it. A new one that only reads belongs here.
READING_POSTS = {
    "/documents/search",
    "/documents/conditions",
    "/documents/{id}/search-places",
    "/documents/{id}/dry-run",
    "/identifiers/open/search",
    "/identifiers/refs",
    "/rules/{id}/apply/preview",
    "/presets/preview",
    "/templates/preview",
    "/mail-rules/dry-run",
    "/intake-folders/check",
    "/folder-rules/dry-run",
    "/search/check",
}


def test_the_posts_that_only_read_are_marked(api: Api) -> None:
    """`x-reads` marks exactly the `POST` operations of `READING_POSTS`, no other method."""
    operations = api.app.openapi()["paths"]
    marked = {
        (method.upper(), path.removeprefix(PREFIX))
        for path, methods in operations.items()
        for method, operation in methods.items()
        if isinstance(operation, dict) and operation.get(READS_KEY)
    }
    assert marked == {("POST", path) for path in READING_POSTS}


@pytest.mark.parametrize("path", sorted(READING_POSTS))
async def test_a_read_token_may_call_a_post_that_only_reads(api: Api, path: str) -> None:
    admin = await api.admin()
    _, token = await api.services.auth.create_api_token(Actor(admin.id), "reader", TokenScope.READ)
    url = PREFIX + path.replace("{id}", "00000000-0000-0000-0000-000000000001")
    answer = await api.client.post(url, json={}, headers=bearer(token))
    if answer.status_code == 403:
        assert answer.json()["reason"]["code"] != "read_only_token", path


async def test_me_names_the_instance_alike_for_everyone(api: Api) -> None:
    """One id of the instance, the same for every caller and every time
    (`.knowledge/closed/instance-id-fas.md`)."""
    first, second = await api.user(), await api.user()
    ids = {
        (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).json()["instance_id"]
        for user in (first, second, first)
    }
    assert len(ids) == 1
    assert UUID(ids.pop()).version == 4


async def test_me_names_the_version_of_the_api(api: Api) -> None:
    user = await api.user()
    me = (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).json()
    assert me["api_version"] == API_VERSION
    assert me["lekto_version"] == __version__


async def test_the_own_preferences_hold_for_the_user_alone(api: Api) -> None:
    erika, bob = await api.user("erika"), await api.user("bob")
    me = (await api.client.get(f"{PREFIX}/auth/me", headers=auth(erika))).json()
    assert me["preferences"] == {"character_keys": True}
    async with api.sign_in(erika) as session:
        changed = await session.client.put(
            f"{PREFIX}/auth/me/preferences",
            json={"character_keys": False},
            headers=session.headers,
        )
        assert changed.status_code == 200, changed.text
        assert changed.json() == {"character_keys": False}
        again = await session.client.get(f"{PREFIX}/auth/me")
        assert again.json()["preferences"] == {"character_keys": False}
        restored = await session.client.put(
            f"{PREFIX}/auth/me/preferences", json={"character_keys": True}, headers=session.headers
        )
        assert restored.json() == {"character_keys": True}
        read = await session.client.get(f"{PREFIX}/auth/me")
        assert read.json()["preferences"] == {"character_keys": True}
        await session.client.put(
            f"{PREFIX}/auth/me/preferences", json={"character_keys": False}, headers=session.headers
        )
        refused = await session.client.put(
            f"{PREFIX}/auth/me/preferences", json={}, headers=session.headers
        )
        assert refused.status_code == 422
    others = (await api.client.get(f"{PREFIX}/auth/me", headers=auth(bob))).json()
    assert others["preferences"] == {"character_keys": True}


async def test_version_tells_the_versions_and_the_last_look(api: Api) -> None:
    user = await api.user()
    answer = await api.client.get(f"{PREFIX}/version", headers=auth(user))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["lekto_version"], body["api_version"]) == (__version__, API_VERSION)
    assert body["update_check"] is False  # a development state, and no feed in memory
    assert (body["latest"], body["update_available"], body["checked_at"]) == (None, False, None)
