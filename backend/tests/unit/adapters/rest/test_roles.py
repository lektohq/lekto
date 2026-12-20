"""Roles over HTTP: admins make them with a session; their members' rights follow at once.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from lekto.adapters.inbound.rest import PREFIX
from tests.api import auth
from tests.unit.adapters.rest.support import Api


async def test_admins_make_roles_with_a_session_and_members_get_their_rights(api: Api) -> None:
    admin, clerk = await api.admin("admin"), await api.user("clerk")
    body = {"name": "Master data", "rights": ["manage:contacts"], "members": [str(clerk.id)]}

    refused = await api.client.post(f"{PREFIX}/roles", json=body, headers=auth(admin))
    assert refused.status_code == 403, refused.text
    assert refused.json()["reason"]["code"] == "session_needed"

    async with api.sign_in(admin) as session:
        made = await session.client.post(f"{PREFIX}/roles", json=body, headers=session.headers)
        assert made.status_code == 201, made.text
        role = made.json()
        assert role["name"] == "Master data" and role["members"] == [str(clerk.id)]
        assert role["rights"] == ["manage:contacts"]

        taken = await session.client.post(
            f"{PREFIX}/roles", json={**body, "name": "MASTER DATA"}, headers=session.headers
        )
        assert taken.status_code == 409, taken.text
        invalid = await session.client.post(
            f"{PREFIX}/roles",
            json={"name": "More", "rights": ["admin:manage"]},
            headers=session.headers,
        )
        assert invalid.status_code == 422, invalid.text
        assert invalid.json()["reason"]["code"] == "role_right_invalid"
        twice = await session.client.post(
            f"{PREFIX}/roles",
            json={"name": "Twice", "rights": ["manage:tags", "manage:tags"]},
            headers=session.headers,
        )
        assert twice.status_code == 422, twice.text

        user = await session.client.get(f"{PREFIX}/users/{clerk.id}", headers=session.headers)
        assert user.json()["roles"] == [role["id"]]
        assert user.json()["roles_from_provider"] is False
        assert user.json()["admin_from_provider"] is False

    me = await api.client.get(f"{PREFIX}/auth/me", headers=auth(clerk))
    assert me.json()["user"]["roles"] == [role["id"]]
    listed = await api.client.get(f"{PREFIX}/roles", headers=auth(admin))
    assert [item["id"] for item in listed.json()] == [role["id"]]
    assert (await api.client.get(f"{PREFIX}/roles", headers=auth(clerk))).status_code == 403

    async with api.sign_in(admin) as session:
        changed = await session.client.patch(
            f"{PREFIX}/roles/{role['id']}", json={"members": []}, headers=session.headers
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["members"] == []
        given = await session.client.patch(
            f"{PREFIX}/users/{clerk.id}", json={"roles": [role["id"]]}, headers=session.headers
        )
        assert given.status_code == 200, given.text
        assert given.json()["roles"] == [role["id"]]
        gone = await session.client.delete(f"{PREFIX}/roles/{role['id']}", headers=session.headers)
        assert gone.status_code == 204, gone.text
        missing = await session.client.get(f"{PREFIX}/roles/{role['id']}", headers=session.headers)
        assert missing.status_code == 404

    me = await api.client.get(f"{PREFIX}/auth/me", headers=auth(clerk))
    assert me.json()["user"]["roles"] == []


async def test_a_token_changes_no_roles_of_a_user(api: Api) -> None:
    admin, clerk = await api.admin("admin"), await api.user("clerk")
    response = await api.client.patch(
        f"{PREFIX}/users/{clerk.id}", json={"roles": []}, headers=auth(admin)
    )
    # Unchanged roles change nothing, so the token may send them.
    assert response.status_code == 200, response.text
    async with api.sign_in(admin) as session:
        made = await session.client.post(
            f"{PREFIX}/roles", json={"name": "Intake"}, headers=session.headers
        )
    response = await api.client.patch(
        f"{PREFIX}/users/{clerk.id}", json={"roles": [made.json()["id"]]}, headers=auth(admin)
    )
    assert response.status_code == 403, response.text
    assert response.json()["reason"]["code"] == "session_needed_role"
