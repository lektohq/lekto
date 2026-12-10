"""The trash over HTTP: deleting lays a document there, the trash lists and counts it, a
document there is read with `trash`, restored by its editors and deleted for good by admins; an
upload of a file there comes in red and is taken in or discarded.

Why it is built so: `.knowledge/plans/trash.md`."""

from datetime import timedelta

from tests.api import auth
from tests.unit.adapters.rest.support import DOCUMENTS, Api, unique_pdf, upload

TRASH = f"{DOCUMENTS}/trash"


async def test_the_trash_lists_counts_and_restores(api: Api) -> None:
    owner, stranger = await api.user(), await api.user()
    o = auth(owner)
    ids = [await upload(api, o, content=unique_pdf(f"doc {number}")) for number in range(3)]
    await api.drain()
    for id in ids:
        api.clock.advance(timedelta(minutes=1))
        assert (await api.client.delete(f"{DOCUMENTS}/{id}", headers=o)).status_code == 204
    assert (await api.client.delete(f"{DOCUMENTS}/{ids[0]}", headers=o)).status_code == 409

    count = await api.client.get(f"{TRASH}/count", headers=o)
    assert count.json() == {"total": 3}
    assert (await api.client.get(f"{TRASH}/count", headers=auth(stranger))).json() == {"total": 0}
    first = (await api.client.get(TRASH, params={"limit": 2}, headers=o)).json()
    assert [item["id"] for item in first["items"]] == [ids[2], ids[1]]
    rest = await api.client.get(
        TRASH, params={"limit": 2, "cursor": first["next_cursor"]}, headers=o
    )
    assert [item["id"] for item in rest.json()["items"]] == [ids[0]]
    assert rest.json()["next_cursor"] is None
    refused = await api.client.get(TRASH, params={"cursor": "nope"}, headers=o)
    assert refused.status_code == 422
    assert (await api.client.get(TRASH, params={"all_users": True}, headers=o)).status_code == 403

    trash = first["items"][0]["trash"]
    assert trash["reason"] == "deleted" and trash["trashed_by"] == str(owner.id)
    assert (trash["merged_into"], trash["split_into"]) == (None, [])
    details = (await api.client.get(f"{DOCUMENTS}/{ids[2]}", headers=o)).json()
    assert details["trash"] == trash
    # Read only: a change says where it lies.
    changed = await api.client.patch(f"{DOCUMENTS}/{ids[2]}", json={"title": "x"}, headers=o)
    assert changed.status_code == 409
    assert changed.json()["reason"]["code"] == "in_trash"
    facts = await api.client.get(f"{DOCUMENTS}/{ids[2]}/facts", headers=o)
    assert facts.status_code == 200, facts.text
    assert facts.json()["editable"] is False

    restored = await api.client.post(f"{DOCUMENTS}/{ids[2]}/restore", headers=o)
    assert restored.status_code == 200, restored.text
    assert restored.json()["trash"] is None
    facts = await api.client.get(f"{DOCUMENTS}/{ids[2]}/facts", headers=o)
    assert facts.json()["editable"] is True
    again = await api.client.post(f"{DOCUMENTS}/{ids[2]}/restore", headers=o)
    assert again.status_code == 409
    assert again.json()["reason"]["code"] == "not_in_trash"
    assert (await api.client.get(f"{TRASH}/count", headers=o)).json() == {"total": 2}


async def test_only_admins_delete_for_good(api: Api) -> None:
    owner, admin = await api.user(), await api.admin()
    id = await upload(api, auth(owner))
    await api.drain()
    in_use = await api.client.delete(f"{TRASH}/{id}", headers=auth(admin))
    assert in_use.status_code == 409
    await api.client.delete(f"{DOCUMENTS}/{id}", headers=auth(owner))
    assert (await api.client.delete(f"{TRASH}/{id}", headers=auth(owner))).status_code == 403
    assert (await api.client.delete(f"{TRASH}/{id}", headers=auth(admin))).status_code == 204
    assert (await api.client.get(f"{DOCUMENTS}/{id}", headers=auth(owner))).status_code == 404
    assert (await api.client.delete(f"{TRASH}/{id}", headers=auth(admin))).status_code == 404


async def test_a_file_in_the_trash_comes_in_red_and_is_decided(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    content = unique_pdf("twice")
    old = await upload(api, o, content=content)
    await api.drain()
    await api.client.delete(f"{DOCUMENTS}/{old}", headers=o)

    held = await upload(api, o, content=content)
    details = (await api.client.get(f"{DOCUMENTS}/{held}", headers=o)).json()
    assert details["lane"] == "red"
    review = (await api.client.get(f"{DOCUMENTS}/{held}/review", headers=o)).json()
    [open_node] = review["open"]
    assert open_node["node"] == "receive"
    assert open_node["reasons"][0] == {
        **open_node["reasons"][0],
        "code": "file_in_trash",
        "params": {"id": old},
    }

    taken = await api.client.post(f"{DOCUMENTS}/{held}/accept", headers=o)
    assert taken.status_code == 202, taken.text
    assert taken.json()["lane"] is None
    await api.drain()
    assert (await api.client.post(f"{DOCUMENTS}/{held}/accept", headers=o)).status_code == 409
    # The one taken in is the file in use now: the old one waits.
    clash = await api.client.post(f"{DOCUMENTS}/{old}/restore", headers=o)
    assert clash.status_code == 409
    assert clash.json()["reason"]["code"] == "duplicate_of"


async def test_a_held_upload_is_discarded_or_replaced_by_the_old_one(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    content = unique_pdf("twice")
    old = await upload(api, o, content=content)
    await api.drain()
    await api.client.delete(f"{DOCUMENTS}/{old}", headers=o)

    held = await upload(api, o, content=content)
    assert (await api.client.post(f"{DOCUMENTS}/{held}/discard", headers=o)).status_code == 204
    assert (await api.client.get(f"{DOCUMENTS}/{held}", headers=o)).status_code == 404
    assert (await api.client.post(f"{DOCUMENTS}/{old}/discard", headers=o)).status_code == 409

    held = await upload(api, o, content=content)
    restored = await api.client.post(
        f"{DOCUMENTS}/{old}/restore", params={"replacing": held}, headers=o
    )
    assert restored.status_code == 200, restored.text
    assert (await api.client.get(f"{DOCUMENTS}/{held}", headers=o)).status_code == 404
    assert (await api.client.get(f"{DOCUMENTS}/{old}", headers=o)).json()["trash"] is None
