"""A document's resubmission, retention date and state hidden over HTTP."""

from datetime import UTC, datetime, timedelta
from typing import Any

from lekto.adapters.inbound.rest import PREFIX
from tests import builders
from tests.unit.adapters.rest.support import (
    DOCUMENTS,
    Api,
    api_with,
    build_scene,
    indexed_scene,
    post,
    unique_pdf,
    upload,
)

AFTER_MIDNIGHT = datetime(2026, 10, 6, 22, 30, tzinfo=UTC)
"""00:30 on 7 October in Berlin, still the 6th in UTC."""


async def test_editors_set_a_resubmission_readers_do_not_see_it(api: Api) -> None:
    scene = await build_scene(api)
    owner, reader = scene.headers["owner"], scene.headers["reader"]
    path = f"{DOCUMENTS}/{scene.green}/resubmission"
    today = api.clock.now().date()

    state = await api.client.get(path, headers=owner)
    assert state.json() == {"resubmission": None, "rules": []}
    past = await api.client.put(path, json={"day": str(today - timedelta(days=1))}, headers=owner)
    assert (past.status_code, past.json()["reason"]["code"]) == (422, "resubmission_in_past")
    later = await api.client.post(
        f"{path}/later", json={"day": str(today + timedelta(days=7))}, headers=owner
    )
    assert (later.status_code, later.json()["reason"]["code"]) == (409, "resubmission_not_due")

    day = str(today + timedelta(days=30))
    set_ = await api.client.put(path, json={"day": day, "note": "Kündigung prüfen"}, headers=owner)
    assert set_.status_code == 200, set_.text
    assert set_.json()["resubmission"]["day"] == day
    assert set_.json()["resubmission"]["note"] == "Kündigung prüfen"
    details = await api.client.get(f"{DOCUMENTS}/{scene.green}", headers=owner)
    assert details.json()["resubmission"]["day"] == day
    seen = await api.client.get(f"{DOCUMENTS}/{scene.green}", headers=reader)
    assert seen.json()["resubmission"] is None
    assert (await api.client.get(path, headers=reader)).status_code == 403

    async def listed(user: dict[str, str], **params: str) -> set[str]:
        answer = await api.client.get(DOCUMENTS, params=params, headers=user)
        assert answer.status_code == 200, answer.text
        return {item["id"] for item in answer.json()["items"]}

    assert scene.green in await listed(owner, resubmission="true")
    assert scene.green not in await listed(reader, resubmission="true")
    removed = await api.client.delete(path, headers=owner)
    assert removed.status_code == 204
    assert (await api.client.get(path, headers=owner)).json()["resubmission"] is None


async def test_the_day_of_a_resubmission_is_the_one_in_the_zone_of_tz() -> None:
    """Just after midnight in Berlin: setting and putting off a resubmission, confirming and the
    rules that set one count the day there, not in UTC."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        scene = await build_scene(api)
        owner = scene.headers["owner"]

        async def resubmission(id: str) -> Any:
            answer = await api.client.get(f"{DOCUMENTS}/{id}/resubmission", headers=owner)
            return answer.json()["resubmission"]

        for id in (scene.green, scene.yellow):
            set_ = await api.client.put(
                f"{DOCUMENTS}/{id}/resubmission", json={"day": "2026-10-07"}, headers=owner
            )
            assert set_.status_code == 200, set_.text
        changing = await upload(api, owner, content=unique_pdf("changing"), filename="c.pdf")
        on_the_day = [{"type": "set_resubmission", "date": {"base": "run_day"}}]
        for name, trigger, condition in (
            ("On arrival", "ingest", {"field": "channel", "op": "is", "value": "api"}),
            ("On a change", "change", {"field": "document_date", "op": "present"}),
        ):
            rule = {"name": name, "triggers": [trigger], "actions": on_the_day}
            await post(api, "/rules", {**rule, "conditions": {"all": [condition]}}, owner)
        api.clock.set(AFTER_MIDNIGHT)

        path = f"{DOCUMENTS}/{scene.green}/resubmission"
        past = await api.client.put(path, json={"day": "2026-10-06"}, headers=owner)
        assert (past.status_code, past.json()["reason"]["code"]) == (422, "resubmission_in_past")
        later = await api.client.post(f"{path}/later", json={"day": "2026-10-14"}, headers=owner)
        assert later.status_code == 200, later.text  # due today
        confirmed = await api.client.post(
            f"{DOCUMENTS}/{scene.yellow}/confirm", json={"accept_suggestions": True}, headers=owner
        )
        assert confirmed.status_code == 202, confirmed.text
        await api.drain()
        assert await resubmission(scene.yellow) is None  # it was due
        arrived = await upload(api, owner, content=unique_pdf("arrived"), filename="a.pdf")
        changed = await api.client.patch(
            f"{DOCUMENTS}/{changing}", json={"document_date": "2026-09-30"}, headers=owner
        )
        assert changed.status_code == 200, changed.text
        for id in (arrived, changing):
            assert (await resubmission(id))["day"] == "2026-10-07"


async def test_a_document_kept_until_today_is_expired_on_the_day_in_the_zone_of_tz() -> None:
    """Just after midnight in Berlin, a document kept until that day is expired in the list, its
    count, the search and the stream, though UTC still has the day before."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        scene = await indexed_scene(api)
        owner = scene.headers["owner"]
        kept = await api.client.put(
            f"{DOCUMENTS}/{scene.green}/retention", json={"until": "2026-10-07"}, headers=owner
        )
        assert kept.status_code == 200, kept.text
        indexing = api.services.indexing
        assert indexing is not None
        await indexing.reconcile()  # the index learns the date (the worker's part)
        await builders.drain(indexing)
        api.clock.set(AFTER_MIDNIGHT)

        expired = {"expired": "true"}
        listed = await api.client.get(DOCUMENTS, params=expired, headers=owner)
        assert [item["id"] for item in listed.json()["items"]] == [scene.green]
        counted = await api.client.get(f"{DOCUMENTS}/count", params=expired, headers=owner)
        assert counted.json()["total"] == 1
        searched = await api.client.post(
            f"{DOCUMENTS}/search", json={"q": "pdf"}, params=expired, headers=owner
        )
        assert [item["document"]["id"] for item in searched.json()["items"]] == [scene.green]
        stream = await api.client.get(f"{DOCUMENTS}/stream", params=expired, headers=owner)
        lanes = stream.json()["lanes"]
        assert [item["id"] for lane in lanes for item in lane["documents"]] == [scene.green]


async def test_a_retention_date_by_hand_holds_until_it_is_reset(api: Api) -> None:
    scene = await build_scene(api)
    owner, reader = scene.headers["owner"], scene.headers["reader"]
    path = f"{DOCUMENTS}/{scene.green}/retention"
    assert (await api.client.get(path, headers=reader)).json() == {
        "retention": None,
        "done": True,
        "sources": [],
    }
    today = str(api.clock.now().date())
    set_ = await api.client.put(path, json={"until": today}, headers=owner)
    retention: dict[str, Any] = set_.json()["retention"]
    assert (retention["until"], retention["origin"], retention["kept_for_good"]) == (
        today,
        "manual",
        False,
    )
    expired = await api.client.get(DOCUMENTS, params={"expired": "true"}, headers=owner)
    assert [item["id"] for item in expired.json()["items"]] == [scene.green]
    never = await api.client.put(path, json={"never": True}, headers=owner)
    assert never.json()["retention"]["kept_for_good"] is True
    assert never.json()["retention"]["until"] is None
    both = await api.client.put(path, json={"never": True, "until": today}, headers=owner)
    assert both.status_code == 422
    refused = await api.client.put(path, json={"until": today}, headers=reader)
    assert refused.status_code == 403
    reset = await api.client.delete(path, headers=owner)
    assert reset.json()["retention"] is None


async def test_a_hidden_document_is_found_only_when_asked_for(api: Api) -> None:
    scene = await build_scene(api)
    owner, reader = scene.headers["owner"], scene.headers["reader"]
    path = f"{DOCUMENTS}/{scene.green}/hidden"
    assert (await api.client.put(path, headers=reader)).status_code == 403
    assert (await api.client.put(path, headers=owner)).status_code == 204

    async def listed(**params: str) -> set[str]:
        answer = await api.client.get(DOCUMENTS, params=params, headers=owner)
        return {item["id"] for item in answer.json()["items"]}

    assert scene.green not in await listed()
    assert await listed(hidden="true") == {scene.green}
    assert scene.green in await listed(hidden="any")
    count = await api.client.get(f"{DOCUMENTS}/count", headers=owner)
    every = await api.client.get(f"{DOCUMENTS}/count", params={"hidden": "any"}, headers=owner)
    assert count.json()["total"] == every.json()["total"] - 1
    details = await api.client.get(f"{DOCUMENTS}/{scene.green}", headers=reader)
    assert details.json()["hidden"]["since"] is not None
    assert (await api.client.delete(path, headers=owner)).status_code == 204
    assert scene.green in await listed()

    assert (await api.client.delete(f"{DOCUMENTS}/{scene.green}", headers=owner)).status_code == 204
    trashed = await api.client.put(path, headers=owner)
    assert (trashed.status_code, trashed.json()["reason"]["code"]) == (409, "in_trash")
    assert PREFIX in DOCUMENTS
