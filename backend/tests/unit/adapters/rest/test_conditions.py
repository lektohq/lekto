"""`/documents/conditions`: the conditions of the filter by their reference, never in an address
as written; a lens keeps its own.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

from typing import Any
from uuid import uuid4

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.inbound.rest.schemas.conditions import MAX_CONDITIONS_REF
from lekto.core.domain.rules import MAX_LIST
from lekto.core.domain.users import User
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post, upload

CONDITIONS = {
    "any": [
        {"field": "channel", "op": "is", "value": "mail"},
        {"field": "mail_subject", "op": "contains", "value": "Rechnung"},
    ],
    "not": True,
}


def bare(data: Any) -> Any:
    """`data` without what it leaves at its default: nulls, `"not": false`."""
    if isinstance(data, dict):
        return {
            key: bare(value)
            for key, value in data.items()
            if value is not None and not (key == "not" and value is False)
        }
    if isinstance(data, list):
        return [bare(item) for item in data]
    return data


async def make(api: Api, user: User, conditions: Any) -> Any:
    """The answer of `POST /documents/conditions`: the conditions and their reference."""
    made = await api.client.post(
        f"{PREFIX}/documents/conditions", json={"conditions": conditions}, headers=auth(user)
    )
    assert made.status_code == 200, made.text
    return made.json()


async def test_conditions_go_by_their_reference(api: Api) -> None:
    owner, other = await api.user(), await api.user()
    await upload(api, auth(owner))
    made = await make(api, owner, CONDITIONS)
    ref = made["ref"]
    assert bare(made["conditions"]) == CONDITIONS
    assert "Rechnung" not in ref
    again = await make(api, owner, CONDITIONS)
    assert again["ref"] == ref

    opened = await api.client.get(f"{PREFIX}/documents/conditions/{ref}", headers=auth(owner))
    assert opened.status_code == 200, opened.text
    assert bare(opened.json()["conditions"]) == CONDITIONS
    for path in ("/documents", "/documents/count", "/documents/facets"):
        listed = await api.client.get(
            f"{PREFIX}{path}", params={"conditions": ref}, headers=auth(owner)
        )
        assert listed.status_code == 200, (path, listed.text)
    count = await api.client.get(
        f"{PREFIX}/documents/count", params={"conditions": ref}, headers=auth(owner)
    )
    assert count.json()["total"] == 1  # uploaded on the web, not by mail

    # Only who made it opens it.
    theirs = await api.client.get(f"{PREFIX}/documents/conditions/{ref}", headers=auth(other))
    assert theirs.status_code == 422
    assert theirs.json()["reason"]["code"] == "ref_unknown"
    listed = await api.client.get(
        f"{PREFIX}/documents", params={"conditions": ref}, headers=auth(other)
    )
    assert listed.status_code == 422


async def test_conditions_that_do_not_fit_are_refused(api: Api) -> None:
    owner = await api.user()
    for conditions, status in (
        ({"all": [{"field": "text", "op": "contains", "value": "Strom"}]}, 422),
        ({"all": [{"field": "mail_subject", "op": "matches", "value": "R*"}]}, 422),
        ({"all": [{"field": "fact", "op": "present", "fact_kind": "tax_id"}]}, 403),
        ({"all": [{"field": "lens", "op": "is", "value": str(owner.id)}]}, 404),
        ({"all": []}, 422),
    ):
        refused = await api.client.post(
            f"{PREFIX}/documents/conditions",
            json={"conditions": conditions},
            headers=auth(owner),
        )
        assert refused.status_code == status, (conditions, refused.text)


async def test_a_lens_keeps_its_conditions(api: Api) -> None:
    owner = await api.user()
    inner = await post(api, "/lenses", {"name": "Mail"}, auth(owner))
    conditions = {"all": [{"field": "lens", "op": "is_not", "value": inner["id"]}, CONDITIONS]}
    lens = await post(
        api, "/lenses", {"name": "Rest", "filter": {"conditions": conditions}}, auth(owner)
    )
    assert bare(lens["filter"]["conditions"]) == conditions
    shown = await api.client.get(f"{PREFIX}/lenses/{lens['id']}", headers=auth(owner))
    assert bare(shown.json()["filter"]["conditions"]) == conditions
    round = await api.client.patch(
        f"{PREFIX}/lenses/{inner['id']}",
        json={
            "filter": {"conditions": {"all": [{"field": "lens", "op": "is", "value": lens["id"]}]}}
        },
        headers=auth(owner),
    )
    assert round.status_code == 422
    assert round.json()["reason"]["code"] == "lens_condition_cycle"


async def test_a_lens_gives_the_reference_of_its_conditions_and_keeps_its_status(
    api: Api,
) -> None:
    owner = await api.user()
    plain = await post(api, "/lenses", {"name": "Plain"}, auth(owner))
    assert plain["filter"]["conditions_ref"] is None
    assert plain["filter"]["in_inbox"] is None
    lens = await post(
        api,
        "/lenses",
        {"name": "Open", "filter": {"conditions": CONDITIONS, "in_inbox": True}},
        auth(owner),
    )
    assert lens["filter"]["in_inbox"] is True
    ref = lens["filter"]["conditions_ref"]
    opened = await api.client.get(f"{PREFIX}/documents/conditions/{ref}", headers=auth(owner))
    assert opened.status_code == 200
    assert opened.json()["ref"] == ref
    assert bare(opened.json()["conditions"]) == bare(lens["filter"]["conditions"])
    shown = await api.client.get(f"{PREFIX}/lenses/{lens['id']}", headers=auth(owner))
    assert shown.json()["filter"]["conditions_ref"] == ref


def related(count: int) -> Any:
    """`count` conditions that a document refers to one of 100 types (`MAX_LIST`): random ids,
    which hardly compress."""
    return {
        "all": [
            {"field": "relation", "op": "in", "value": [str(uuid4()) for _ in range(MAX_LIST)]}
            for _ in range(count)
        ]
    }


async def test_conditions_whose_reference_no_address_takes_are_refused(api: Api) -> None:
    owner = await api.user()
    made = await make(api, owner, related(1))
    assert len(made["ref"]) <= MAX_CONDITIONS_REF
    opened = await api.client.get(
        f"{PREFIX}/documents/conditions/{made['ref']}", headers=auth(owner)
    )
    assert opened.status_code == 200, opened.text

    too_long = related(3)
    refused = await api.client.post(
        f"{PREFIX}/documents/conditions", json={"conditions": too_long}, headers=auth(owner)
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["reason"]["code"] == "conditions_too_long"
    lens = await api.client.post(
        f"{PREFIX}/lenses",
        json={"name": "Long", "filter": {"conditions": too_long}},
        headers=auth(owner),
    )
    assert lens.status_code == 422, lens.text
    assert lens.json()["reason"]["code"] == "conditions_too_long"
