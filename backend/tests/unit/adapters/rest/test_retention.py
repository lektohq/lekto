"""The retention periods of types and tags over HTTP."""

from datetime import UTC, datetime, timedelta
from typing import Any

from lekto.adapters.inbound.rest import PREFIX
from tests import builders
from tests.api import auth, bearer
from tests.unit.adapters.rest.support import (
    DOCUMENTS,
    Api,
    api_with,
    post,
    unique_pdf,
    upload,
)

TEN_YEARS: dict[str, Any] = {
    "base": "document_date",
    "field_id": None,
    "bound": None,
    "shift": {"count": 10, "unit": "years"},
    "end_of": "year",
}


async def test_an_admin_keeps_documents_of_a_type_or_tag_for_a_period(api: Api) -> None:
    admin, user = auth(await api.admin()), auth(await api.user())
    created = await api.client.post(
        f"{PREFIX}/document-types",
        json={"name": "Rechnung", "retention": TEN_YEARS},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    kind = created.json()
    assert kind["retention"] == TEN_YEARS
    path = f"{PREFIX}/document-types/{kind['id']}"
    never = await api.client.patch(path, json={"retention": {"never": True}}, headers=admin)
    assert never.json()["retention"] == {"never": True}
    kept = await api.client.patch(path, json={"name": "Invoice"}, headers=admin)
    assert kept.json()["retention"] == {"never": True}
    removed = await api.client.patch(path, json={"retention": None}, headers=admin)
    assert removed.json()["retention"] is None
    refused = await api.client.patch(path, json={"retention": TEN_YEARS}, headers=user)
    assert refused.status_code == 403
    outlook = await api.client.post(
        f"{path}/retention-outlook", json={"retention": TEN_YEARS}, headers=admin
    )
    assert outlook.json() == {"documents": 0, "expired": 0}

    tag = await api.client.post(
        f"{PREFIX}/tags", json={"name": "Steuer", "retention": TEN_YEARS}, headers=admin
    )
    assert tag.json()["retention"] == TEN_YEARS
    tag_path = f"{PREFIX}/tags/{tag.json()['id']}"
    changed = await api.client.patch(tag_path, json={"retention": None}, headers=admin)
    assert changed.json()["retention"] is None
    tag_outlook = await api.client.post(
        f"{tag_path}/retention-outlook", json={"retention": None}, headers=admin
    )
    assert tag_outlook.json() == {"documents": 0, "expired": 0}


async def test_a_tag_keeps_its_period_when_another_field_changes(api: Api) -> None:
    admin = auth(await api.admin())
    tag = await post(api, "/tags", {"name": "Steuer", "retention": TEN_YEARS}, admin)
    path = f"{PREFIX}/tags/{tag['id']}"
    renamed = await api.client.patch(path, json={"name": "Tax"}, headers=admin)
    assert (renamed.json()["name"], renamed.json()["retention"]) == ("Tax", TEN_YEARS)
    assert (await api.client.get(path, headers=admin)).json()["retention"] == TEN_YEARS
    removed = await api.client.patch(path, json={"retention": None}, headers=admin)
    assert removed.json()["retention"] is None


async def test_the_outlook_counts_the_documents_of_a_type_or_tag_and_those_it_expires(
    api: Api,
) -> None:
    admin, owner = auth(await api.admin()), auth(await api.user())
    kind = await post(api, "/document-types", {"name": "Rechnung"}, admin)
    tag = await post(api, "/tags", {"name": "Steuer"}, admin)
    today = api.clock.now().date()
    for name, day in (("old", today - timedelta(days=400)), ("new", today)):
        id = await upload(api, owner, content=unique_pdf(name))
        changes = {
            "document_type_id": kind["id"],
            "tag_ids": [tag["id"]],
            "document_date": str(day),
        }
        changed = await api.client.patch(f"{DOCUMENTS}/{id}", json=changes, headers=owner)
        assert changed.status_code == 200, changed.text
    a_day = {"base": "document_date", "shift": {"count": 1, "unit": "days"}}
    for path in (f"document-types/{kind['id']}", f"tags/{tag['id']}"):
        outlook = await api.client.post(
            f"{PREFIX}/{path}/retention-outlook", json={"retention": a_day}, headers=admin
        )
        assert outlook.json() == {"documents": 2, "expired": 1}, path
        never = await api.client.post(
            f"{PREFIX}/{path}/retention-outlook", json={"retention": {"never": True}}, headers=admin
        )
        assert never.json() == {"documents": 2, "expired": 0}, path


async def test_the_outlook_counts_the_day_in_the_zone_of_tz() -> None:
    """Just after midnight in Berlin, a document kept until that day is expired there, though
    UTC still has the day before."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        admin, owner = auth(await api.admin()), auth(await api.user())
        kind = await post(api, "/document-types", {"name": "Rechnung"}, admin)
        id = await upload(api, owner)
        changes = {"document_type_id": kind["id"], "document_date": "2026-10-06"}
        changed = await api.client.patch(f"{DOCUMENTS}/{id}", json=changes, headers=owner)
        assert changed.status_code == 200, changed.text
        api.clock.set(datetime(2026, 10, 6, 22, 30, tzinfo=UTC))  # 00:30 on 7 October there
        a_day = {"base": "document_date", "shift": {"count": 1, "unit": "days"}}
        outlook = await api.client.post(
            f"{PREFIX}/document-types/{kind['id']}/retention-outlook",
            json={"retention": a_day},
            headers=admin,
        )
        assert outlook.json() == {"documents": 1, "expired": 1}


async def test_the_outlook_takes_an_admins_token_that_counts_every_user(api: Api) -> None:
    """The outlook counts every user's documents of the type: through a token it needs
    `admin:count_all` as every other number of all users does, and `admin:manage` as every
    change of master data does."""
    admin, owner = await api.admin(), await api.user()
    kind = await post(api, "/document-types", {"name": "Rechnung"}, auth(admin))
    document = await upload(api, auth(owner), content=unique_pdf("outlook"))
    typed = await api.client.patch(
        f"{DOCUMENTS}/{document}", json={"document_type_id": kind["id"]}, headers=auth(owner)
    )
    assert typed.status_code == 200, typed.text

    async def token(*rights: str) -> dict[str, str]:
        async with api.sign_in(admin) as session:
            created = await session.client.post(
                f"{PREFIX}/auth/tokens",
                json={"name": "master data", "rights": ["master_data:write", *rights]},
                headers=session.headers,
            )
        assert created.status_code == 201, created.text
        return bearer(created.json()["token"])

    async def outlook(headers: dict[str, str]) -> Any:
        return await api.client.post(
            f"{PREFIX}/document-types/{kind['id']}/retention-outlook",
            json={"retention": TEN_YEARS},
            headers=headers,
        )

    for rights, lacking in (
        (("admin:manage",), "admin:count_all"),
        (("admin:count_all",), "admin:manage"),
    ):
        refused = await outlook(await token(*rights))
        assert refused.status_code == 403, (rights, refused.text)
        assert refused.json()["reason"]["params"] == {"right": lacking}
    counted = await outlook(await token("admin:manage", "admin:count_all"))
    assert counted.status_code == 200, counted.text
    assert counted.json() == {"documents": 1, "expired": 0}


async def test_a_period_that_counts_from_no_date_of_the_document_is_refused(api: Api) -> None:
    admin = auth(await api.admin())
    for retention in (
        {"base": "run_day"},
        {"base": "retention"},
        {"never": False},
        {"never": True, "base": "document_date"},
    ):
        response = await api.client.post(
            f"{PREFIX}/document-types",
            json={"name": "Rechnung", "retention": retention},
            headers=admin,
        )
        assert response.status_code == 422, (retention, response.text)
    topic = await api.client.post(
        f"{PREFIX}/tags",
        json={"name": "Gesundheit", "scope": "topic", "retention": TEN_YEARS},
        headers=admin,
    )
    assert topic.status_code == 422


async def test_rules_count_from_both_dates_and_hide_resubmit_or_trash(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    id = await upload(api, o)
    yesterday = api.clock.now().date() - timedelta(days=1)
    kept = await api.client.put(
        f"{PREFIX}/documents/{id}/retention", json={"until": str(yesterday)}, headers=o
    )
    assert kept.status_code == 200, kept.text
    channel = {"all": [{"field": "channel", "op": "is", "value": "api"}]}
    expired = await api.client.post(
        f"{PREFIX}/rules",
        json={
            "name": "Expired",
            "triggers": ["date"],
            "date": {"base": "retention"},
            "conditions": channel,
            "actions": [{"type": "hide"}],
        },
        headers=o,
    )
    assert expired.status_code == 201, expired.text
    assert expired.json()["actions"] == [{"type": "hide"}]
    preview = await api.client.post(
        f"{PREFIX}/rules/{expired.json()['id']}/apply/preview", json={}, headers=o
    )
    assert [item["reached"] for item in preview.json()["items"]] == [str(yesterday)]

    later = {
        "type": "set_resubmission",
        "date": {"base": "run_day", "shift": {"count": 14, "unit": "days"}},
        "note": "Nachfassen bei {{ contact }}",
    }
    resubmitting = await api.client.post(
        f"{PREFIX}/rules",
        json={
            "name": "Follow up",
            "triggers": ["change"],
            "conditions": channel,
            "actions": [later],
        },
        headers=o,
    )
    assert resubmitting.status_code == 201, resubmitting.text
    (action,) = resubmitting.json()["actions"]
    assert (action["type"], action["date"]["base"], action["note"]) == (
        "set_resubmission",
        "run_day",
        later["note"],
    )
    for refused in (
        {"triggers": ["change"], "actions": [{"type": "trash"}, {"type": "hide"}]},
        {"triggers": ["date"], "date": {"base": "run_day"}, "actions": [{"type": "hide"}]},
    ):
        answer = await api.client.post(
            f"{PREFIX}/rules",
            json={"name": "Refused", "conditions": channel, **refused},
            headers=o,
        )
        assert answer.status_code == 422, (refused, answer.text)
