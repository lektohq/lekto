"""`GET /documents/stream`."""

from lekto.adapters.inbound.rest import PREFIX
from tests.api import auth
from tests.builders import NOW
from tests.unit.adapters.rest.support import Api, upload


async def test_the_stream_of_the_caller_s_documents(api: Api) -> None:
    owner = await api.user()
    first = await upload(api, auth(owner))
    found = await api.client.get(f"{PREFIX}/documents/stream", headers=auth(owner))
    assert found.status_code == 200, found.text
    body = found.json()
    (lane,) = body["lanes"]
    assert (lane["kind"], [item["id"] for item in lane["documents"]]) == ("single", [first])
    assert (lane["folded"], body["truncated"]) == (False, False)
    (document,) = lane["documents"]
    assert (document["document_date"], document["day"]) == (None, str(NOW.date()))
    others = await api.client.get(f"{PREFIX}/documents/stream?all_users=true", headers=auth(owner))
    assert others.status_code == 403


async def test_the_stream_keeps_the_inbox_filter_as_the_list(api: Api) -> None:
    owner = await api.user()
    first = await upload(api, auth(owner))  # new: open in the owner's inbox
    for in_inbox, shown in (("true", [first]), ("false", [])):
        params = {"in_inbox": in_inbox}
        listed = await api.client.get(f"{PREFIX}/documents", params=params, headers=auth(owner))
        assert listed.status_code == 200, listed.text
        assert [item["id"] for item in listed.json()["items"]] == shown
        stream = await api.client.get(
            f"{PREFIX}/documents/stream", params=params, headers=auth(owner)
        )
        assert stream.status_code == 200, stream.text
        lanes = stream.json()["lanes"]
        assert [item["id"] for lane in lanes for item in lane["documents"]] == shown
