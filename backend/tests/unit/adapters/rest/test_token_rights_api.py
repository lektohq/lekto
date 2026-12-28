"""API tokens with the rights chosen one by one (`.knowledge/plans/token-rights.md`): created
with a session, shown with their rights and the preset they match, refused where they lack the
right an operation needs; an admin's token without an admin right acts as a user."""

from typing import Any

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.auth import RIGHT_KEY
from lekto.composition.openapi import openapi_document
from lekto.core.domain.users import Role
from tests.api import auth, bearer
from tests.unit.adapters.rest.support import Api, post, sample_file, unique_pdf, upload

HOME_ASSISTANT = [
    "documents:read",
    "documents:upload",
    "webhooks:read",
    "webhooks:write",
    "system:read",
    "system:write",
    "admin:count_all",
    "manage:intake",
    "manage:private_webhooks",
]


async def _token(api: Api, role: Role, **body: Any) -> tuple[int, dict[str, Any]]:
    user = await api.user(role=role)
    async with api.sign_in(user) as session:
        answer = await session.client.post(
            f"{PREFIX}/auth/tokens", json={"name": "t", **body}, headers=session.headers
        )
    return answer.status_code, answer.json()


async def test_a_token_takes_a_preset_or_rights_one_by_one(api: Api) -> None:
    status, created = await _token(api, Role.USER, rights=["documents:read", "rules:read"])
    assert status == 201, created
    assert created["rights"] == ["documents:read", "rules:read"]
    assert created["scope"] is None
    status, created = await _token(api, Role.USER, rights=["documents:upload"])
    assert (status, created["scope"]) == (201, "upload")

    # A preset carries the admin rights for an admin, and is told as that preset.
    status, created = await _token(api, Role.ADMIN, scope="read")
    assert status == 201
    assert created["scope"] == "read"
    assert "admin:count_all" in created["rights"] and "documents:write" not in created["rights"]
    status, created = await _token(api, Role.USER, scope="read")
    assert created["scope"] == "read"
    assert not [right for right in created["rights"] if right.startswith("admin:")]


async def test_a_token_needs_rights_it_may_have(api: Api) -> None:
    refusals: list[tuple[Role, dict[str, Any], str]] = [
        (Role.USER, {"rights": ["admin:count_all"]}, "token_admin_rights"),
        (Role.ADMIN, {"rights": []}, "token_rights_empty"),
    ]
    for role, body, code in refusals:
        status, answer = await _token(api, role, **body)
        assert status == 422, answer
        assert answer["reason"]["code"] == code
    for body in ({}, {"scope": "read", "rights": ["documents:read"]}, {"rights": ["nonsense"]}):
        status, _ = await _token(api, Role.USER, **body)
        assert status == 422, body


async def test_a_token_reaches_what_its_rights_open(api: Api) -> None:
    user = await api.user()
    async with api.sign_in(user) as session:
        created = await session.client.post(
            f"{PREFIX}/auth/tokens",
            json={"name": "rules", "rights": ["rules:read", "spaces:read"]},
            headers=session.headers,
        )
    headers = bearer(created.json()["token"])
    me = (await api.client.get(f"{PREFIX}/auth/me", headers=headers)).json()
    assert me["rights"] == ["rules:read", "spaces:read"]
    assert me["token_scope"] is None
    assert (await api.client.get(f"{PREFIX}/rules", headers=headers)).status_code == 200
    assert (await api.client.get(f"{PREFIX}/spaces", headers=headers)).status_code == 200
    refused = await api.client.get(f"{PREFIX}/documents", headers=headers)
    assert refused.status_code == 403
    assert refused.json()["reason"] == {
        "code": "token_lacks_right",
        "params": {"right": "documents:read"},
    }
    written = await api.client.post(f"{PREFIX}/spaces", json={"name": "A"}, headers=headers)
    assert written.status_code == 403
    assert written.json()["reason"]["code"] == "read_only_token"  # it holds only reading rights
    session_only = await api.client.get(f"{PREFIX}/auth/tokens", headers=headers)
    assert session_only.status_code == 403

    # A session holds every right of its user.
    me = (await api.client.get(f"{PREFIX}/auth/me", headers=auth(user))).json()
    assert "documents:write" in me["rights"] and "admin:manage" not in me["rights"]


async def test_home_assistant_counts_the_household_and_reads_nothing_of_others(
    api: Api,
) -> None:
    """An admin's token as Home Assistant's: the numbers of every user, its own documents, no
    one else's, no management."""
    admin, owner = await api.admin(), await api.user()
    files = sample_file()
    uploaded = await api.client.post(f"{PREFIX}/documents", files=files, headers=auth(owner))
    assert uploaded.status_code == 202, uploaded.text
    document = uploaded.json()["id"]
    async with api.sign_in(admin) as session:
        created = await session.client.post(
            f"{PREFIX}/auth/tokens",
            json={"name": "Home Assistant", "rights": HOME_ASSISTANT},
            headers=session.headers,
        )
    assert created.status_code == 201, created.text
    headers = bearer(created.json()["token"])

    every = await api.client.get(
        f"{PREFIX}/documents/count", params={"all_users": "true"}, headers=headers
    )
    assert every.status_code == 200, every.text
    assert every.json()["total"] == 1
    summary = await api.client.get(
        f"{PREFIX}/inbox/summary", params={"all_users": "true"}, headers=headers
    )
    assert summary.status_code == 200
    assert (await api.client.get(f"{PREFIX}/mailboxes", headers=headers)).status_code == 200

    listed = await api.client.get(
        f"{PREFIX}/documents", params={"all_users": "true"}, headers=headers
    )
    assert listed.status_code == 403
    assert listed.json()["reason"]["params"] == {"right": "admin:documents_all"}
    assert (
        await api.client.get(f"{PREFIX}/documents/{document}", headers=headers)
    ).status_code == 404
    contact = await api.client.post(
        f"{PREFIX}/contacts", json={"name": "Muster Bäckerei"}, headers=headers
    )
    assert contact.status_code == 403
    users = await api.client.get(f"{PREFIX}/users", headers=headers)
    assert users.status_code == 403  # spaces:read is not among its rights


async def test_every_count_of_all_users_takes_the_counting_right(api: Api) -> None:
    """Each number of every user's documents (an operation for `documents:count` with
    `all_users`) answers an admin's token with `admin:count_all`, without
    `admin:documents_all`."""
    paths: dict[str, dict[str, Any]] = openapi_document()["paths"]  # type: ignore[assignment]
    counts = [
        path
        for path, item in paths.items()
        if (operation := item.get("get")) is not None
        and operation.get(RIGHT_KEY) == "documents:count"
        and any(each["name"] == "all_users" for each in operation.get("parameters", []))
    ]
    assert f"{PREFIX}/documents/count" in counts
    assert len(counts) >= 3
    counter = await api.token(await api.admin(), "documents:count", "admin:count_all")
    for path in counts:
        answer = await api.client.get(path, params={"all_users": "true"}, headers=counter)
        assert answer.status_code == 200, (path, answer.text)


async def test_the_documents_of_a_field_take_the_right_to_maintain_the_fields(api: Api) -> None:
    """Beside the right to count: a token that maintains the fields hears the numbers without
    `admin:count_all`, one that only counts does not."""
    admin = await api.admin()
    field = await post(api, "/fields", {"name": "Note", "data_type": "text"}, auth(admin))
    path = f"{PREFIX}/fields/{field['id']}/documents/count"
    maintaining = await api.token(admin, "documents:count", "manage:fields")
    counted = await api.client.get(path, headers=maintaining)
    assert counted.json() == {"total": 0, "trashed": 0}
    for rights, lacking in (
        (("documents:count", "admin:count_all"), "manage:fields"),
        (("master_data:read", "manage:fields"), "documents:count"),
    ):
        refused = await api.client.get(path, headers=await api.token(admin, *rights))
        assert refused.status_code == 403, rights
        assert refused.json()["reason"]["params"] == {"right": lacking}


async def test_counting_every_user_names_no_document(api: Api) -> None:
    """Which documents every user has, and in whose inbox one stands, needs
    `admin:documents_all`, not `admin:count_all`."""
    admin, owner = await api.admin(), await api.user()
    document = await upload(api, auth(owner), content=unique_pdf("the order of every user"))
    every = {"all_users": "true"}
    counter = await api.token(admin, "documents:read", "admin:count_all")
    reader = await api.token(admin, "documents:read", "admin:documents_all")
    for path in ("/documents/order", "/inbox/order"):
        refused = await api.client.get(f"{PREFIX}{path}", params=every, headers=counter)
        assert refused.status_code == 403, path
        assert refused.json()["reason"]["params"] == {"right": "admin:documents_all"}
        told = await api.client.get(f"{PREFIX}{path}", params=every, headers=reader)
        assert document in told.text, path


async def test_a_counting_token_reads_no_value_of_a_document(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    total = await post(api, "/fields", {"name": "Salary", "data_type": "amount"}, auth(admin))
    document = await upload(api, auth(owner), content=unique_pdf("counting"))
    response = await api.client.patch(
        f"{PREFIX}/documents/{document}",
        json={"fields": {total["id"]: {"amount": "4321.09", "currency": "EUR"}}},
        headers=auth(owner),
    )
    assert response.status_code == 200, response.text
    counter = await api.token(owner, "documents:count")
    # The numbers of the reach only: not a document, which there are, its facets, nor the value
    # of one.
    for path in (f"/documents/{document}", "/documents/order", "/inbox/order", "/documents/facets"):
        assert (await api.client.get(f"{PREFIX}{path}", headers=counter)).status_code == 403
    summed = await api.client.get(
        f"{PREFIX}/documents/sums",
        params={"sum_field_id": total["id"], "ids": document},
        headers=counter,
    )
    assert summed.status_code == 403, summed.text


async def test_counting_every_user_reads_no_value_of_a_document(api: Api) -> None:
    """An admin's token that counts every user's documents (`admin:count_all`) adds up no value
    of another user's document with `all_users`; that needs `admin:documents_all`, as the list
    does."""
    admin, owner = await api.admin(), await api.user()
    total = await post(api, "/fields", {"name": "Salary", "data_type": "amount"}, auth(admin))
    document = await upload(api, auth(owner), content=unique_pdf("counting every user"))
    response = await api.client.patch(
        f"{PREFIX}/documents/{document}",
        json={"fields": {total["id"]: {"amount": "4321.09", "currency": "EUR"}}},
        headers=auth(owner),
    )
    assert response.status_code == 200, response.text

    every = {"ids": document, "all_users": "true"}
    counter = await api.token(admin, "documents:read", "admin:count_all")
    counted = await api.client.get(f"{PREFIX}/documents/count", params=every, headers=counter)
    assert counted.json()["total"] == 1
    summed = await api.client.get(
        f"{PREFIX}/documents/sums", params={**every, "sum_field_id": total["id"]}, headers=counter
    )
    assert summed.status_code == 403, summed.text
    assert summed.json()["reason"]["params"] == {"right": "admin:documents_all"}

    reader = await api.token(admin, "documents:read", "admin:documents_all")
    summed = await api.client.get(
        f"{PREFIX}/documents/sums", params={**every, "sum_field_id": total["id"]}, headers=reader
    )
    assert summed.status_code == 200, summed.text
    assert summed.json()["sums"][0]["total"] == "4321.09"
