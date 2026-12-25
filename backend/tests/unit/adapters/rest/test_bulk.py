"""Changing many documents at once over the API."""

from datetime import timedelta
from typing import Any
from uuid import UUID

from lekto.core.domain.ids import DocumentId
from lekto.core.domain.pipeline import Lane
from tests import builders
from tests.api import auth
from tests.unit.adapters.rest.support import DOCUMENTS, Api, post, unique_pdf, upload

BULK = f"{DOCUMENTS}/bulk"


async def test_tags_are_added_to_the_documents_of_a_filter_and_the_progress_followed(
    api: Api,
) -> None:
    admin, owner, other = await api.admin(), await api.user(), await api.user()
    o = auth(owner)
    tax = await post(api, "/tags", {"name": "Steuer"}, auth(admin))
    mine = [await upload(api, o, content=unique_pdf(str(n))) for n in range(2)]
    await upload(api, auth(other), content=unique_pdf("other"))

    response = await api.client.post(
        BULK, json={"action": {"kind": "change_tags", "add_tag_ids": [tax["id"]]}}, headers=o
    )
    assert response.status_code == 202, response.text
    assert (response.json()["status"], response.json()["total"]) == ("queued", 2)
    await builders.drain(api.services.bulk)

    progress = await api.client.get(response.headers["location"], headers=o)
    assert progress.status_code == 200, progress.text
    body = progress.json()
    assert (body["kind"], body["status"], body["done"], body["changed"]) == (
        "change_tags",
        "done",
        2,
        2,
    )
    for id in mine:
        document = (await api.client.get(f"{DOCUMENTS}/{id}", headers=o)).json()
        assert document["tag_ids"] == [tax["id"]]
    hidden = await api.client.get(response.headers["location"], headers=auth(other))
    assert hidden.status_code == 404


async def test_documents_by_id_skip_what_the_caller_cannot_change(api: Api) -> None:
    owner, other = await api.user(), await api.user()
    o = auth(owner)
    mine = await upload(api, o, content=unique_pdf("mine"))
    theirs = await upload(api, auth(other), content=unique_pdf("theirs"))

    response = await api.client.post(
        BULK,
        json={"document_ids": [mine, theirs], "action": {"kind": "delete"}},
        headers=o,
    )
    assert response.status_code == 202, response.text
    await builders.drain(api.services.bulk)

    body = (await api.client.get(response.headers["location"], headers=o)).json()
    assert body["changed"] == 1
    assert [(item["document_id"], item["reason"]["code"]) for item in body["skipped"]] == [
        (theirs, "skip_not_available")
    ]
    trashed = await api.client.get(f"{DOCUMENTS}/{mine}", headers=o)
    assert trashed.json()["trash"]["reason"] == "deleted"


async def test_a_bulk_request_is_checked(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    mine = await upload(api, o)

    async def refused(params: dict[str, str | bool], body: object, status: int = 422) -> None:
        response = await api.client.post(BULK, params=params, json=body, headers=o)
        assert response.status_code == status, response.text

    await refused({}, {"action": {"kind": "change_tags"}})  # which tags?
    same = {"kind": "change_tags", "add_tag_ids": [mine], "remove_tag_ids": [mine]}
    await refused({}, {"action": same})
    await refused({}, {"action": {"kind": "move"}})  # where to?
    await refused({}, {"action": {"kind": "move", "space_id": mine, "add_tag_ids": [mine]}})
    await refused({}, {"action": {"kind": "change_tags", "add_tag_ids": [mine]}}, 404)  # no tag
    await refused({}, {"action": {"kind": "reprocess", "from_node": "receive"}})
    await refused({}, {"q": "Rechnung", "document_ids": [mine], "action": {"kind": "confirm"}})
    await refused({}, {"document_ids": [], "action": {"kind": "confirm"}})
    await refused({"all_users": True}, {"action": {"kind": "confirm"}}, 403)
    await refused({"inbox_tab": "done"}, {"action": {"kind": "confirm"}})  # not open
    await refused({"inbox_tab": "review", "in_inbox": True}, {"action": {"kind": "confirm"}})
    await refused({"inbox_tab": "review"}, {"document_ids": [mine], "action": {"kind": "confirm"}})


async def test_an_action_on_a_tab_of_the_inbox(api: Api) -> None:
    """What the tab lists, hidden documents only with `hidden=any`, as in every list."""
    owner = await api.user()
    o = auth(owner)
    ids = [await upload(api, o, content=unique_pdf(name)) for name in ("a", "b", "c")]
    async with api.container.unit_of_work() as uow:
        for id, lane in zip(ids, (Lane.YELLOW, Lane.YELLOW, Lane.RED), strict=True):
            document = await uow.documents.get(DocumentId(UUID(id)))
            document.lane = lane
            await uow.documents.update(document)
        await uow.commit()
    hidden = await api.client.put(f"{DOCUMENTS}/{ids[1]}/hidden", headers=o)
    assert hidden.is_success, hidden.text
    listed = (await api.client.get("/api/v1/inbox", params={"tab": "review"}, headers=o)).json()
    assert {item["document"]["id"] for item in listed["items"]} == set(ids[:2])

    for params, total in (({}, 1), ({"hidden": "any"}, 2)):
        response = await api.client.post(
            BULK,
            params={"inbox_tab": "review"} | params,
            json={"action": {"kind": "reprocess", "from_node": "judge"}},
            headers=o,
        )
        assert response.status_code == 202, response.text
        assert response.json()["total"] == total


async def test_an_action_on_a_selection_by_link(api: Api) -> None:
    """The ids of a link (`?ids=`, short or whole) choose the documents, as in the list."""
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    tax = await post(api, "/tags", {"name": "Steuer"}, auth(admin))
    chosen, other = [await upload(api, o, content=unique_pdf(name)) for name in ("a", "b")]

    response = await api.client.post(
        BULK,
        params={"ids": [UUID(chosen).hex[-8:]]},
        json={"action": {"kind": "change_tags", "add_tag_ids": [tax["id"]]}},
        headers=o,
    )
    assert response.status_code == 202, response.text
    assert response.json()["total"] == 1
    await builders.drain(api.services.bulk)
    tagged = (await api.client.get(f"{DOCUMENTS}/{chosen}", headers=o)).json()
    untouched = (await api.client.get(f"{DOCUMENTS}/{other}", headers=o)).json()
    assert tagged["tag_ids"] == [tax["id"]] and untouched["tag_ids"] == []


async def test_a_field_is_set_and_removed_on_the_documents(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    paid = await post(api, "/fields", {"name": "Paid", "data_type": "boolean"}, auth(admin))
    total = await post(api, "/fields", {"name": "Total", "data_type": "amount"}, auth(admin))
    mine = [await upload(api, o, content=unique_pdf(str(n))) for n in range(2)]

    async def bulk(action: dict[str, object], status: int = 202) -> None:
        response = await api.client.post(
            BULK, json={"document_ids": mine, "action": action}, headers=o
        )
        assert response.status_code == status, response.text
        await builders.drain(api.services.bulk)

    amount = {"amount": "12.50", "currency": "EUR"}
    await bulk({"kind": "set_field", "field_id": paid["id"], "value": False})
    await bulk({"kind": "set_field", "field_id": total["id"], "value": amount})
    for id in mine:
        document = (await api.client.get(f"{DOCUMENTS}/{id}", headers=o)).json()
        assert document["fields"] == {paid["id"]: False, total["id"]: amount}
    await bulk({"kind": "set_field", "field_id": paid["id"]})
    document = (await api.client.get(f"{DOCUMENTS}/{mine[0]}", headers=o)).json()
    assert document["fields"] == {total["id"]: amount}
    await bulk({"kind": "set_field", "field_id": total["id"], "value": "twelve"}, 422)
    unit = {"amount": "7", "currency": "PCS"}  # not a currency
    await bulk({"kind": "set_field", "field_id": total["id"], "value": unit}, 422)
    await bulk({"kind": "set_field"}, 422)  # which field?


async def test_a_field_value_in_bulk_is_read_as_a_patch_reads_it(api: Api) -> None:
    """A whole JSON number sets a number field and an amount, in a patch and in bulk; a number
    with decimals is text."""
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    count = await post(api, "/fields", {"name": "Count", "data_type": "number"}, auth(admin))
    total = await post(api, "/fields", {"name": "Total", "data_type": "amount"}, auth(admin))
    patched, bulked = [await upload(api, o, content=unique_pdf(n)) for n in ("patch", "bulk")]
    values = {count["id"]: 42, total["id"]: {"amount": "84.2", "currency": "EUR"}}

    response = await api.client.patch(f"{DOCUMENTS}/{patched}", json={"fields": values}, headers=o)
    assert response.status_code == 200, response.text
    for field_id, value in values.items():
        response = await api.client.post(
            BULK,
            json={
                "document_ids": [bulked],
                "action": {"kind": "set_field", "field_id": field_id, "value": value},
            },
            headers=o,
        )
        assert response.status_code == 202, response.text
        await builders.drain(api.services.bulk)
    by_patch = (await api.client.get(f"{DOCUMENTS}/{patched}", headers=o)).json()["fields"]
    by_bulk = (await api.client.get(f"{DOCUMENTS}/{bulked}", headers=o)).json()["fields"]
    assert by_bulk == by_patch
    assert by_bulk[count["id"]] == "42"
    assert by_bulk[total["id"]] == {"amount": "84.2", "currency": "EUR"}


async def test_a_long_json_number_is_refused_in_bulk_and_as_text_kept_exactly(api: Api) -> None:
    """A JSON number with decimals would be rounded: bulk refuses it (422), the same number as
    text is stored exactly."""
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    count = await post(api, "/fields", {"name": "Count", "data_type": "number"}, auth(admin))
    total = await post(api, "/fields", {"name": "Total", "data_type": "amount"}, auth(admin))
    document = await upload(api, o, content=unique_pdf("bulk-float"))
    exact = "12345678901234567.25"

    async def bulk(field_id: str, value: str) -> Any:
        body = (
            f'{{"document_ids": ["{document}"], "action": {{"kind": "set_field", '
            f'"field_id": "{field_id}", "value": {value}}}}}'
        )
        return await api.client.post(
            BULK, content=body, headers={**o, "content-type": "application/json"}
        )

    for number in (exact, "84.2", "84.0", "1e2"):
        for field_id, value in (
            (count["id"], number),
            (total["id"], f'{{"amount": {number}, "currency": "EUR"}}'),
        ):
            response = await bulk(field_id, value)
            assert response.status_code == 422, (number, response.text)
            assert 'as text, e.g. "84.20"' in response.json()["detail"]
    for field_id, value in (
        (count["id"], f'"{exact}"'),
        (total["id"], f'{{"amount": "{exact}", "currency": "EUR"}}'),
    ):
        response = await bulk(field_id, value)
        assert response.status_code == 202, response.text
        await builders.drain(api.services.bulk)
    stored = (await api.client.get(f"{DOCUMENTS}/{document}", headers=o)).json()["fields"]
    assert stored == {count["id"]: exact, total["id"]: {"amount": exact, "currency": "EUR"}}


async def test_documents_are_resubmitted_with_a_note_and_hidden_in_bulk(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    id = await upload(api, o, content=unique_pdf("bulk"))
    day = str(api.clock.now().date() + timedelta(days=5))

    async def bulk(action: dict[str, object]) -> None:
        response = await api.client.post(
            BULK, json={"document_ids": [id], "action": action}, headers=o
        )
        assert response.status_code == 202, response.text
        await builders.drain(api.services.bulk)

    path = f"{DOCUMENTS}/{id}"
    await bulk({"kind": "resubmit", "day": day, "note": "Call back"})
    state = (await api.client.get(f"{path}/resubmission", headers=o)).json()["resubmission"]
    assert (state["day"], state["note"]) == (day, "Call back")
    await bulk({"kind": "resubmit", "day": day})
    state = (await api.client.get(f"{path}/resubmission", headers=o)).json()["resubmission"]
    assert state["note"] == ""
    await bulk({"kind": "hide"})
    assert (await api.client.get(path, headers=o)).json()["hidden"] is not None
    await bulk({"kind": "unhide"})
    assert (await api.client.get(path, headers=o)).json()["hidden"] is None
