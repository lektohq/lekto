"""`/lenses`: a user's saved looks at the documents over the API.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from uuid import uuid4

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.lenses import MAX_FILTER_VALUES
from lekto.core.domain.master_data import Contact
from tests import builders
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post


async def test_a_lens_is_created_changed_ordered_and_deleted(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    due = await post(
        api, "/fields", {"name": "Due", "data_type": "date", "document_type_ids": None}, auth(admin)
    )
    tag = await post(api, "/tags", {"name": "to pay"}, auth(admin))
    body = {
        "name": "To pay",
        "filter": {"tag_ids": [tag["id"]], "document_period": "last_12_months"},
        "sort": "field",
        "sort_field_id": due["id"],
        "grouping": "due",
        "due_field_id": due["id"],
        "card_field_ids": [due["id"]],
    }
    body["filter"] |= {"not_tag_ids": [tag["id"]], "without": ["contact", "contact"]}
    created = await post(api, "/lenses", body, auth(user))
    assert created["filter"]["not_tag_ids"] == [tag["id"]]
    assert created["filter"]["without"] == ["contact"]
    assert created["filter"]["not_space_ids"] == []
    assert created["position"] == 0 and created["layout"] == "grid"
    assert created["filter"]["tag_ids"] == [tag["id"]]
    assert created["filter"]["document_period"] == "last_12_months"
    assert created["filter"]["contact_ids"] == [] and created["query"] is None
    url = f"{PREFIX}/lenses/{created['id']}"

    # `null` clears, left out stays.
    changed = await api.client.patch(
        url,
        json={"name": "Bills", "sort": None, "sort_field_id": None, "query": "power"},
        headers=auth(user),
    )
    assert changed.status_code == 200, changed.text
    shown = changed.json()
    assert (shown["name"], shown["sort"], shown["query"]) == ("Bills", None, "power")
    assert shown["due_field_id"] == due["id"] and shown["grouping"] == "due"

    other = await post(api, "/lenses", {"name": "Tax"}, auth(user))
    ordered = await api.client.put(
        f"{PREFIX}/lenses/order", json={"ids": [other["id"], created["id"]]}, headers=auth(user)
    )
    assert ordered.status_code == 200, ordered.text
    assert [lens["name"] for lens in ordered.json()] == ["Tax", "Bills"]
    listed = (await api.client.get(f"{PREFIX}/lenses", headers=auth(user))).json()
    assert [lens["position"] for lens in listed] == [0, 1]

    assert (await api.client.delete(url, headers=auth(user))).status_code == 204
    assert (await api.client.get(url, headers=auth(user))).status_code == 404


async def test_a_lens_keeps_the_states_hidden_expired_and_resubmitted(api: Api) -> None:
    user = auth(await api.user())
    plain = await post(api, "/lenses", {"name": "Plain"}, user)
    states = ("hidden", "expired", "resubmission")
    assert [plain["filter"][name] for name in states] == ["false", None, None]
    for hidden, expired, resubmitted in (
        ("any", True, False),
        ("true", False, True),
        ("false", None, None),
    ):
        filter = {"hidden": hidden, "expired": expired, "resubmission": resubmitted}
        created = await post(
            api, "/lenses", {"name": f"Of {hidden} {expired}", "filter": filter}, user
        )
        assert [created["filter"][name] for name in states] == [hidden, expired, resubmitted]
        shown = await api.client.get(f"{PREFIX}/lenses/{created['id']}", headers=user)
        assert [shown.json()["filter"][name] for name in states] == [hidden, expired, resubmitted]
    changed = await api.client.patch(
        f"{PREFIX}/lenses/{created['id']}",
        json={"filter": {"hidden": "any", "expired": True}},
        headers=user,
    )
    assert [changed.json()["filter"][name] for name in states] == ["any", True, None]


async def test_a_lens_is_its_owners_alone(api: Api) -> None:
    admin, owner, other = await api.admin(), await api.user(), await api.user()
    lens = await post(api, "/lenses", {"name": "Mine"}, auth(owner))
    url = f"{PREFIX}/lenses/{lens['id']}"
    for stranger in (other, admin):
        assert (await api.client.get(url, headers=auth(stranger))).status_code == 404
        patched = await api.client.patch(url, json={"name": "x"}, headers=auth(stranger))
        assert patched.status_code == 404
        assert (await api.client.delete(url, headers=auth(stranger))).status_code == 404
        listed = await api.client.get(f"{PREFIX}/lenses", headers=auth(stranger))
        assert listed.json() == []
    assert (await api.client.get(f"{PREFIX}/lenses")).status_code == 401


async def test_lenses_that_do_not_fit_are_refused(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    note = await post(
        api,
        "/fields",
        {"name": "Note", "data_type": "text", "document_type_ids": None},
        auth(admin),
    )
    await post(api, "/lenses", {"name": "Taken"}, auth(user))
    for body, status in (
        ({"name": "taken"}, 409),
        ({"name": ""}, 422),
        ({"name": "x", "grouping": "due"}, 422),
        ({"name": "x", "sort": "relevance"}, 422),
        ({"name": "x", "sort": "field", "sort_field_id": note["id"]}, 422),
        ({"name": "x", "due_field_id": note["id"]}, 422),
        ({"name": "x", "card_field_ids": [note["id"]] * 4}, 422),
        (
            {
                "name": "x",
                "filter": {"document_period": "this_year", "document_date_from": "2026-01-01"},
            },
            422,
        ),
        ({"name": "x", "colour": "red"}, 422),
    ):
        response = await api.client.post(f"{PREFIX}/lenses", json=body, headers=auth(user))
        assert response.status_code == status, (body, response.text)
    order = await api.client.put(f"{PREFIX}/lenses/order", json={"ids": []}, headers=auth(user))
    assert order.status_code == 422
    # A null for what a lens always has is refused, not taken as "unchanged".
    taken = await api.client.get(f"{PREFIX}/lenses", headers=auth(user))
    lens = taken.json()[0]["id"]
    for name in ("name", "filter", "grouping", "layout", "card_field_ids"):
        changed = await api.client.patch(
            f"{PREFIX}/lenses/{lens}", json={name: None}, headers=auth(user)
        )
        assert changed.status_code == 422, (name, changed.text)
        assert f"{name}: must not be null" in changed.json()["detail"]


async def test_a_lens_keeps_the_dates_of_a_field(api: Api) -> None:
    """`field_from` and `field_to` with a date field are kept and read back, on creating and
    changing; with a text field they are refused."""
    admin, user = await api.admin(), await api.user()
    due = await post(
        api, "/fields", {"name": "Due", "data_type": "date", "document_type_ids": None}, auth(admin)
    )
    note = await post(
        api,
        "/fields",
        {"name": "Note", "data_type": "text", "document_type_ids": None},
        auth(admin),
    )
    dated = {"field_id": due["id"], "field_from": "2026-01-01", "field_to": "2026-03-31"}
    created = await post(api, "/lenses", {"name": "Due soon", "filter": dated}, auth(user))
    assert {key: created["filter"][key] for key in dated} == dated
    url = f"{PREFIX}/lenses/{created['id']}"
    read = (await api.client.get(url, headers=auth(user))).json()
    assert {key: read["filter"][key] for key in dated} == dated
    later = {**dated, "field_from": "2026-04-01", "field_to": None}
    changed = await api.client.patch(url, json={"filter": later}, headers=auth(user))
    assert changed.status_code == 200, changed.text
    assert {key: changed.json()["filter"][key] for key in dated} == later

    text = {**dated, "field_id": note["id"]}
    refused = await api.client.post(
        f"{PREFIX}/lenses", json={"name": "Notes", "filter": text}, headers=auth(user)
    )
    assert (refused.status_code, refused.json()["reason"]["code"]) == (
        422,
        "field_filter_not_dated",
    )


async def test_a_lens_takes_only_a_value_its_owner_finds_elsewhere(api: Api) -> None:
    """As `GET /identifiers/refs`, a lens refuses a reference whose value the caller finds
    nowhere, as a reference that names nothing, and gives it back to whoever finds it (here: a
    contact's number entered by hand). A value the lens has already stays when its filter
    changes."""
    admin, jane, john = await api.admin(), await api.user(), await api.user()
    value = "12345"
    ref = api.container.refs.seal(value, context="customer_number")
    facts = {"facts": [{"kind": "customer_number", "ref": ref}]}
    body = {"name": "Muster", "filter": facts}
    refused = await api.client.post(f"{PREFIX}/lenses", json=body, headers=auth(jane))
    assert (refused.status_code, refused.json()["reason"]["code"]) == (422, "ref_unknown")
    assert value not in refused.text
    plain = await post(api, "/lenses", {"name": "Plain"}, auth(jane))
    changed = await api.client.patch(
        f"{PREFIX}/lenses/{plain['id']}", json={"filter": facts}, headers=auth(jane)
    )
    assert (changed.status_code, changed.json()["reason"]["code"]) == (422, "ref_unknown")
    assert (await post(api, "/lenses", body, auth(admin)))["filter"]["facts"][0]["value"] == value

    number = Identifier(IdentifierKind.CUSTOMER_NUMBER, value)
    contact = Contact.create(name="Muster Werke", now=builders.NOW, identifiers=[number])
    async with api.container.unit_of_work() as uow:
        await uow.contacts.add(contact)
        await uow.commit()
    saved = await post(api, "/lenses", body, auth(john))
    assert saved["filter"]["facts"] == [{"kind": "customer_number", "value": value, "ref": ref}]
    async with api.container.unit_of_work() as uow:
        await uow.contacts.remove(contact.id)
        await uow.commit()
    kept = await api.client.patch(
        f"{PREFIX}/lenses/{saved['id']}",
        json={"filter": {**facts, "document_period": "this_year"}},
        headers=auth(john),
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["filter"]["facts"][0]["value"] == value


async def test_a_lens_holds_no_more_values_than_the_list_takes(api: Api) -> None:
    """What a lens holds, the documents list opens: one more value of a kind is refused."""
    user = await api.user()
    most = [str(uuid4()) for _ in range(MAX_FILTER_VALUES)]
    saved = await post(
        api, "/lenses", {"name": "Many", "filter": {"contact_ids": most}}, auth(user)
    )
    assert saved["filter"]["contact_ids"] == most
    listed = await api.client.get(
        f"{PREFIX}/documents", params=[("contact_id", id) for id in most], headers=auth(user)
    )
    assert listed.status_code == 200, listed.text
    more = {"name": "More", "filter": {"contact_ids": [*most, str(uuid4())]}}
    refused = await api.client.post(f"{PREFIX}/lenses", json=more, headers=auth(user))
    assert refused.status_code == 422
