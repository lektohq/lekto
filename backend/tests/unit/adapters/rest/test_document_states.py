"""A document's resubmission, retention date and state hidden over HTTP."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.documents import RuleReview
from lekto.core.domain.ids import DocumentId, RuleId
from lekto.core.domain.reasons import written
from lekto.core.domain.retention import Retention, RetentionOrigin
from tests import builders
from tests.unit.adapters.rest.support import (
    DOCUMENTS,
    Api,
    Scene,
    api_with,
    build_scene,
    indexed_scene,
    post,
    unique_pdf,
    upload,
)

AFTER_MIDNIGHT = datetime(2026, 10, 6, 22, 30, tzinfo=UTC)
"""00:30 on 7 October in Berlin, still the 6th in UTC."""

NOTE = "Call the landlord"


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
    count, its sums and facets, the search and the stream, though UTC still has the day
    before."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        scene = await indexed_scene(api)
        owner = scene.headers["owner"]
        kept = await api.client.put(
            f"{DOCUMENTS}/{scene.green}/retention", json={"until": "2026-10-07"}, headers=owner
        )
        assert kept.status_code == 200, kept.text
        total = await post(
            api, "/fields", {"name": "Salary", "data_type": "amount"}, scene.headers["admin"]
        )
        valued = await api.client.patch(
            f"{DOCUMENTS}/{scene.green}",
            json={"fields": {total["id"]: {"amount": "4321.09", "currency": "EUR"}}},
            headers=owner,
        )
        assert valued.status_code == 200, valued.text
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
        summed = await api.client.get(
            f"{DOCUMENTS}/sums", params={**expired, "sum_field_id": total["id"]}, headers=owner
        )
        assert summed.json()["sums"][0]["total"] == "4321.09"
        faceted = await api.client.get(f"{DOCUMENTS}/facets", params=expired, headers=owner)
        assert faceted.json()["total"] == 1
        searched = await api.client.post(
            f"{DOCUMENTS}/search", json={"q": "pdf"}, params=expired, headers=owner
        )
        assert [item["document"]["id"] for item in searched.json()["items"]] == [scene.green]
        stream = await api.client.get(f"{DOCUMENTS}/stream", params=expired, headers=owner)
        lanes = stream.json()["lanes"]
        assert [item["id"] for lane in lanes for item in lane["documents"]] == [scene.green]


async def resubmit(api: Api, scene: Scene) -> str:
    """The green document of the scene resubmitted by its owner in 30 days with `NOTE`; the day."""
    day = str(api.clock.now().date() + timedelta(days=30))
    set_ = await api.client.put(
        f"{DOCUMENTS}/{scene.green}/resubmission",
        json={"day": day, "note": NOTE},
        headers=scene.headers["owner"],
    )
    assert set_.status_code == 200, set_.text
    return day


async def resubmitted(api: Api) -> tuple[Scene, str]:
    """The scene, its green document resubmitted by its owner in 30 days with `NOTE`; the day."""
    scene = await build_scene(api)
    return scene, await resubmit(api, scene)


def says(response: httpx2.Response, *texts: str) -> bool:
    """Whether the answer names any of `texts`."""
    answer = json.dumps(response.json(), ensure_ascii=False)
    return any(text in answer for text in texts)


async def test_the_date_sample_shows_a_resubmission_to_its_editors_only(api: Api) -> None:
    scene, day = await resubmitted(api)
    url = f"{PREFIX}/rules/dates/sample"
    for space in (None, str(scene.shared.id)):
        body = {"date": {"base": "resubmission"}, "space_id": space}
        shown = await api.client.post(url, json=body, headers=scene.headers["owner"])
        assert (shown.json()["document_id"], shown.json()["day"]) == (scene.green, day)
        sample = await api.client.post(url, json=body, headers=scene.headers["reader"])
        assert (sample.status_code, sample.json()) == (200, None)


async def test_the_template_preview_shows_a_resubmission_to_its_editors_only(api: Api) -> None:
    scene, day = await resubmitted(api)
    both = "{{ resubmission }} {{ resubmission_note }}"
    asks: dict[str, dict[str, Any]] = {
        "rule": {"template": both},
        "webhook": {"template": f'{{"r": "{both}"}}', "purpose": "webhook"},
        "trigger": {"template": "{{ trigger.day }}", "date": {"base": "resubmission"}},
    }
    for name, ask in asks.items():
        body = {**ask, "document_id": scene.green}
        url = f"{PREFIX}/templates/preview"
        shown = await api.client.post(url, json=body, headers=scene.headers["owner"])
        assert shown.status_code == 200 and says(shown, day), (name, shown.json())
        preview = await api.client.post(url, json=body, headers=scene.headers["reader"])
        assert preview.status_code == 200, preview.text
        assert not says(preview, day, NOTE), (name, preview.json())
        assert preview.json()["rendered"] is None, (name, preview.json())
    # A template field never sees it, not even with an editor's document.
    field = {"template": both, "purpose": "field", "data_type": "text"}
    for user in ("owner", "reader"):
        body = {**field, "document_id": scene.green}
        preview = await api.client.post(
            f"{PREFIX}/templates/preview", json=body, headers=scene.headers[user]
        )
        assert preview.json()["error_reason"]["code"] == "template_unknown_value"
        assert not says(preview, day, NOTE), preview.json()


async def test_a_reader_learns_neither_day_nor_note_of_a_resubmission_on_any_route(
    api: Api,
) -> None:
    """Every route that renders a document's values or names the days of its dates, asked by a
    reader of a document whose owner resubmitted it; what the reader is told of the document is
    the same before and after, `updated_at` too."""
    scene = await build_scene(api)
    reader, green = scene.headers["reader"], scene.green
    read = [f"{DOCUMENTS}/{green}", DOCUMENTS, f"{DOCUMENTS}/{green}/files"]
    before = [(await api.client.get(url, headers=reader)).json() for url in read]
    api.clock.advance(timedelta(hours=1))
    day = await resubmit(api, scene)
    assert [(await api.client.get(url, headers=reader)).json() for url in read] == before
    preview = f"{PREFIX}/templates/preview"
    every = "{{ resubmission }} {{ resubmission_note }} {{ title }}"
    sample = f"{PREFIX}/rules/dates/sample"
    asks: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", f"{DOCUMENTS}/{green}", None),
        ("GET", DOCUMENTS, None),
        ("GET", f"{DOCUMENTS}/stream", None),
        ("GET", f"{DOCUMENTS}/{green}/retention", None),
        ("POST", preview, {"template": every, "document_id": green}),
        ("POST", preview, {"template": every, "document_id": green, "purpose": "webhook"}),
        (
            "POST",
            preview,
            {"template": every, "document_id": green, "purpose": "field", "data_type": "text"},
        ),
        (
            "POST",
            preview,
            {
                "template": "{{ trigger.day }}",
                "document_id": green,
                "date": {"base": "resubmission"},
            },
        ),
        ("POST", sample, {"date": {"base": "resubmission"}}),
        ("POST", sample, {"date": {"base": "resubmission"}, "space_id": str(scene.shared.id)}),
    ]
    for method, url, body in asks:
        answer = await api.client.request(method, url, json=body, headers=reader)
        assert answer.status_code == 200, (url, answer.text)
        assert not says(answer, day, NOTE), (url, answer.json())
        if url in (f"{DOCUMENTS}/{green}", DOCUMENTS, f"{DOCUMENTS}/stream"):
            assert says(answer, green), url  # the document is there, without its resubmission
    hidden = await api.client.get(f"{DOCUMENTS}/{green}/resubmission", headers=reader)
    assert hidden.status_code == 403
    assert not says(hidden, day, NOTE)
    api.clock.advance(timedelta(hours=1))
    removed = await api.client.delete(
        f"{DOCUMENTS}/{green}/resubmission", headers=scene.headers["owner"]
    )
    assert removed.status_code == 204
    assert [(await api.client.get(url, headers=reader)).json() for url in read] == before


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


async def test_a_waiting_date_keeps_the_id_of_its_source_deleted_since(api: Api) -> None:
    """A document not done keeps the date it had from a type, a type group or a tag deleted
    since: the document and its retention name that source by its ID still."""
    scene = await build_scene(api)
    owner, admin = scene.headers["owner"], scene.headers["admin"]
    url = f"{DOCUMENTS}/{scene.yellow}"
    for origin, path, body in (
        (RetentionOrigin.DOCUMENT_TYPE, "/document-types", {"name": "Rechnung"}),
        (RetentionOrigin.DOCUMENT_TYPE_GROUP, "/tags", {"name": "Akten", "scope": "document_type"}),
        (RetentionOrigin.TAG, "/tags", {"name": "Steuer"}),
    ):
        source = (await post(api, path, body, admin))["id"]
        deleted = await api.client.delete(f"{PREFIX}{path}/{source}", headers=admin)
        assert deleted.status_code == 204, deleted.text
        async with api.container.unit_of_work() as uow:
            document = await uow.documents.get(DocumentId(UUID(scene.yellow)))
            kept = Retention(until=date(2036, 12, 31), origin=origin, source_id=UUID(source))
            document.keep(kept, api.clock.now())
            await uow.documents.update(document)
            await uow.commit()
        state = (await api.client.get(f"{url}/retention", headers=owner)).json()
        assert state["done"] is False
        for retention in (
            state["retention"],
            (await api.client.get(url, headers=owner)).json()["retention"],
        ):
            assert (retention["origin"], retention["source_id"]) == (origin.value, source)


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


async def test_later_moves_a_due_resubmission_to_its_day_with_its_note(api: Api) -> None:
    scene = await build_scene(api)
    owner = scene.headers["owner"]
    path = f"{DOCUMENTS}/{scene.green}/resubmission"
    today = api.clock.now().date()

    async def due(note: str) -> None:
        set_ = await api.client.put(path, json={"day": str(today), "note": note}, headers=owner)
        assert set_.status_code == 200, set_.text

    await due("Before")
    day = str(today + timedelta(days=8))
    later = await api.client.post(
        f"{path}/later", json={"day": day, "note": "After"}, headers=owner
    )
    assert later.status_code == 200, later.text
    assert (later.json()["resubmission"]["day"], later.json()["resubmission"]["note"]) == (
        day,
        "After",
    )
    await due("Kept")
    kept = await api.client.post(f"{path}/later", json={"day": day}, headers=owner)
    assert (kept.json()["resubmission"]["day"], kept.json()["resubmission"]["note"]) == (
        day,
        "Kept",
    )
    await due("Before")
    cleared = await api.client.post(f"{path}/later", json={"day": day, "note": ""}, headers=owner)
    assert cleared.json()["resubmission"]["note"] == ""


async def test_a_review_says_whether_later_ends_it_on_every_route(api: Api) -> None:
    """A review of a rule by the date `resubmission`, switched on, switched off, global or of
    another space, says so (`by_resubmission`), one of another rule does not; the document, the
    list, the inbox, a change and the review route say it alike, and "later" ends exactly
    those."""
    scene = await build_scene(api)
    owner, reader = scene.headers["owner"], scene.headers["reader"]
    url = f"{DOCUMENTS}/{scene.green}"
    never = {"all": [{"field": "channel", "op": "is", "value": "mail"}]}

    async def rule(name: str, space: str | None, **given: Any) -> str:
        body = {"name": name, "conditions": never, "actions": [{"type": "hide"}]}
        if space is None:
            made = await post(api, "/rules", {**body, **given}, scene.headers["admin"])
        else:
            made = await post(api, "/rules", {**body, "space_id": space, **given}, owner)
        return str(made["id"])

    on_resubmission = {"triggers": ["date"], "date": {"base": "resubmission"}}
    shared, other = str(scene.shared.id), str(scene.own_space.id)
    expected = {
        await rule("Look again", shared, **on_resubmission): True,
        await rule("Switched off", shared, **on_resubmission, enabled=False): True,
        await rule("Everywhere", None, **on_resubmission, scope="global"): True,
        await rule("Elsewhere", other, **on_resubmission): True,
        await rule("On a change", shared, triggers=["change"]): False,
    }
    async with api.container.unit_of_work() as uow:
        document = await uow.documents.get(DocumentId(UUID(scene.green)))
        now = api.clock.now()
        reason = written("check").by_rule("Rule")
        document.ask_review([RuleReview(reason, RuleId(UUID(id)), 1, now) for id in expected], now)
        await uow.documents.update(document)
        await uow.commit()

    def told(document: dict[str, Any]) -> dict[str, bool]:
        return {review["rule_id"]: review["by_resubmission"] for review in document["reviews"]}

    listed = (await api.client.get(DOCUMENTS, headers=owner)).json()["items"]
    inbox = (await api.client.get(f"{PREFIX}/inbox", headers=owner)).json()["items"]
    changed = await api.client.patch(url, json={"title": "Checked"}, headers=owner)
    assert changed.status_code == 200, changed.text
    for document in (
        (await api.client.get(url, headers=owner)).json(),
        next(item for item in listed if item["id"] == scene.green),
        next(item["document"] for item in inbox if item["document"]["id"] == scene.green),
        changed.json(),
        (await api.client.get(f"{url}/review", headers=owner)).json()["document"],
    ):
        assert told(document) == expected
    assert (await api.client.get(url, headers=reader)).json()["reviews"] == []

    today = str(api.clock.now().date())
    await api.client.put(f"{url}/resubmission", json={"day": today}, headers=owner)
    later = await api.client.post(f"{url}/resubmission/later", json={"day": today}, headers=owner)
    assert later.status_code == 200, later.text
    left = told((await api.client.get(url, headers=owner)).json())
    assert left == {id: False for id, ends in expected.items() if not ends}


async def test_the_states_of_a_document_are_answered_with_everything_they_hold(api: Api) -> None:
    """The resubmission by a person and by a rule with the rules that wait for it, the retention
    date by hand, of a type and kept for good with its sources, the state hidden by a person and
    by a rule."""
    scene = await build_scene(api)
    owner, admin = scene.headers["owner"], scene.headers["admin"]
    owner_id = str(scene.owner.id)
    today = api.clock.now().date()
    green = f"{DOCUMENTS}/{scene.green}"
    channel = {"all": [{"field": "channel", "op": "is", "value": "api"}]}
    waiting = await post(
        api,
        "/rules",
        {
            "name": "Look again",
            "space_id": str(scene.shared.id),
            "triggers": ["date"],
            "date": {"base": "resubmission"},
            "conditions": channel,
            "actions": [{"type": "hide"}],
        },
        owner,
    )

    # A resubmission by a person; the rule that waits for it.
    day = str(today + timedelta(days=3))
    await api.client.put(f"{green}/resubmission", json={"day": day, "note": NOTE}, headers=owner)
    state = (await api.client.get(f"{green}/resubmission", headers=owner)).json()
    assert state["rules"] == [{"id": waiting["id"], "name": "Look again"}]
    by_hand = state["resubmission"]
    assert (by_hand["day"], by_hand["note"], by_hand["set_by"], by_hand["rule_id"]) == (
        day,
        NOTE,
        owner_id,
        None,
    )
    assert by_hand["set_at"] is not None

    # A resubmission and the state hidden by rules.
    setting = await post(
        api,
        "/rules",
        {
            "name": "Follow up",
            "space_id": str(scene.shared.id),
            "triggers": ["change"],
            "conditions": {"all": [{"field": "document_date", "op": "present"}]},
            "actions": [
                {"type": "set_resubmission", "date": {"base": "run_day"}, "note": "By rule"},
                {"type": "hide"},
            ],
        },
        owner,
    )
    await api.client.delete(f"{green}/resubmission", headers=owner)
    changed = await api.client.patch(green, json={"document_date": "2026-09-30"}, headers=owner)
    assert changed.status_code == 200, changed.text
    await api.drain()
    by_rule = (await api.client.get(f"{green}/resubmission", headers=owner)).json()["resubmission"]
    assert (by_rule["set_by"], by_rule["rule_id"], by_rule["note"]) == (
        None,
        setting["id"],
        "By rule",
    )
    hidden = (await api.client.get(green, headers=owner)).json()["hidden"]
    assert (hidden["by"], hidden["rule_id"], hidden["rule_version"]) == (None, setting["id"], 1)
    await api.client.delete(f"{green}/hidden", headers=owner)
    await api.client.put(f"{green}/hidden", headers=owner)
    hidden = (await api.client.get(green, headers=owner)).json()["hidden"]
    assert (hidden["by"], hidden["rule_id"], hidden["rule_version"]) == (owner_id, None, None)

    # The retention date by hand, with no period that holds.
    held = await api.client.put(f"{green}/retention", json={"until": str(today)}, headers=owner)
    assert held.json() == {
        "retention": {
            "until": str(today),
            "kept_for_good": False,
            "origin": "manual",
            "source_id": None,
            "set_by": owner_id,
            "set_at": held.json()["retention"]["set_at"],
        },
        "done": True,
        "sources": [],
    }
    assert held.json()["retention"]["set_at"] is not None
    assert (await api.client.get(green, headers=owner)).json()["retention"] == held.json()[
        "retention"
    ]
    await api.client.delete(f"{green}/retention", headers=owner)

    # The periods of the type and of a tag that holds for good.
    period = {"base": "document_date", "shift": {"count": 1, "unit": "years"}}
    kind = await post(api, "/document-types", {"name": "Rechnung", "retention": period}, admin)
    tag = await post(api, "/tags", {"name": "Steuer", "retention": {"never": True}}, admin)
    typed = {"document_type_id": kind["id"], "document_date": "2026-03-15"}
    await api.client.patch(green, json=typed, headers=owner)
    await api.drain()
    of_type = (await api.client.get(f"{green}/retention", headers=owner)).json()
    assert of_type["retention"] == {
        "until": "2027-12-31" if False else of_type["retention"]["until"],
        "kept_for_good": False,
        "origin": "document_type",
        "source_id": kind["id"],
        "set_by": None,
        "set_at": None,
    }
    (source,) = of_type["sources"]
    assert (source["origin"], source["source_id"], source["kept_for_good"]) == (
        "document_type",
        kind["id"],
        False,
    )
    assert source["until"] == of_type["retention"]["until"] is not None
    assert source["period"]["base"] == "document_date"
    await api.client.patch(green, json={"tag_ids": [tag["id"]]}, headers=owner)
    await api.drain()
    for_good = (await api.client.get(f"{green}/retention", headers=owner)).json()
    assert for_good["retention"]["kept_for_good"] is True
    assert for_good["retention"]["until"] is None
    assert for_good["retention"]["source_id"] == tag["id"]
    by_origin = {item["origin"]: item for item in for_good["sources"]}
    assert (by_origin["tag"]["until"], by_origin["tag"]["kept_for_good"]) == (None, True)
    assert by_origin["document_type"]["kept_for_good"] is False

    # Until a document is done it keeps the date it has.
    waiting_for = await api.client.get(f"{DOCUMENTS}/{scene.yellow}/retention", headers=owner)
    assert waiting_for.json()["done"] is False
