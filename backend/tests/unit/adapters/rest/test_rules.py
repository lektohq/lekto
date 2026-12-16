"""`/rules`: managing rules over the API."""

import json
from datetime import UTC, datetime, time
from typing import Any
from uuid import UUID, uuid4

from lekto.adapters.inbound.rest import PREFIX
from lekto.core.domain.documents import Channel
from lekto.core.domain.ids import DocumentId, RuleId
from lekto.core.domain.labels import grid_layout
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import (
    Condition,
    ConditionField,
    Group,
    Operator,
    Rule,
    RuleDefinition,
    RuleScope,
    RuleVersion,
    SetTitle,
    StepCondition,
)
from lekto.core.services.objects import structure_key, text_key
from tests import builders
from tests.api import auth
from tests.builders import SAMPLES
from tests.unit.adapters.rest.support import Api, api_with, post, upload

OTHER = (SAMPLES / "screenshot.png").read_bytes()


async def test_a_rule_is_created_changed_disabled_and_deleted(api: Api) -> None:
    admin, owner, other = await api.admin(), await api.user(), await api.user()
    tag = await post(api, "/tags", {"name": "tax"}, auth(admin))
    body = {
        "name": "Tax",
        "conditions": {
            "all": [
                {"field": "text", "op": "contains", "value": "Steuer"},
                {"any": [{"field": "channel", "op": "is", "value": "web"}], "not": True},
            ]
        },
        "actions": [{"type": "add_tags", "tag_ids": [tag["id"]]}],
    }
    rule = await post(api, "/rules", body, auth(owner))
    assert rule["scope"] == "space" and rule["version"] == 1 and rule["enabled"]
    spaces = (await api.client.get(f"{PREFIX}/spaces", headers=auth(owner))).json()
    assert rule["space_id"] == next(item["id"] for item in spaces if item["personal_of"])
    assert rule["conditions"]["all"][1]["not"] is True
    url = f"{PREFIX}/rules/{rule['id']}"

    assert (await api.client.get(url, headers=auth(other))).status_code == 404
    assert (await api.client.get(url, headers=auth(admin))).status_code == 200
    changed = await api.client.put(url, json={**body, "priority": 5}, headers=auth(owner))
    assert changed.status_code == 200, changed.text
    assert changed.json()["version"] == 2
    disabled = await api.client.patch(url, json={"enabled": False}, headers=auth(owner))
    assert disabled.json()["enabled"] is False
    versions = await api.client.get(f"{url}/versions", headers=auth(owner))
    assert [item["priority"] for item in versions.json()] == [100, 5]

    assert (await api.client.delete(url, headers=auth(owner))).status_code == 204
    assert (await api.client.get(url, headers=auth(owner))).status_code == 404
    assert (await api.client.get(f"{url}/versions/1", headers=auth(owner))).status_code == 200
    listed = await api.client.get(f"{PREFIX}/rules", headers=auth(owner))
    assert listed.json() == []


async def test_a_version_whose_conditions_an_update_dropped_reads_without_any(api: Api) -> None:
    """`conditions` is null; applying the version is 422 with its reason."""
    admin = await api.admin()
    now = api.clock.now()
    id = RuleId(uuid4())
    dropped = RuleDefinition(name="Tax", conditions=None, actions=(SetTitle("Tax"),))
    version = RuleVersion(
        rule_id=id, number=1, definition=dropped, created_at=now, created_by=admin.id
    )
    async with api.container.unit_of_work() as uow:
        await uow.rules.add(
            Rule(
                id=id,
                scope=RuleScope.GLOBAL,
                space_id=None,
                current=version,
                created_at=now,
                updated_at=now,
            )
        )
        await uow.commit()
    url = f"{PREFIX}/rules/{id}"

    listed = (await api.client.get(f"{url}/versions", headers=auth(admin))).json()
    assert [item["conditions"] for item in listed] == [None]
    read = await api.client.get(f"{url}/versions/1", headers=auth(admin))
    assert read.status_code == 200 and read.json()["conditions"] is None
    applied = await api.client.post(
        f"{url}/apply", json={"version": 1, "document_ids": [str(uuid4())]}, headers=auth(admin)
    )
    assert applied.status_code == 422, applied.text
    assert applied.json()["reason"]["code"] == "rule_conditions_dropped"


async def test_a_condition_step_an_update_emptied_reads_without_conditions(api: Api) -> None:
    """The step's `conditions` are null, in the rule as in its version; neither switching the
    rule on nor applying the version is allowed (422 with its reason), nor sending the step so."""
    admin = await api.admin()
    now = api.clock.now()
    id = RuleId(uuid4())
    api_channel = Condition(field=ConditionField.CHANNEL, op=Operator.IS, value=Channel.API.value)
    dropped = RuleDefinition(
        name="Tax",
        conditions=Group(mode="all", items=(api_channel,)),
        actions=(StepCondition(None), SetTitle("Tax")),
    )
    version = RuleVersion(
        rule_id=id, number=1, definition=dropped, created_at=now, created_by=admin.id
    )
    async with api.container.unit_of_work() as uow:
        rule = Rule(
            id=id,
            scope=RuleScope.GLOBAL,
            space_id=None,
            current=version,
            created_at=now,
            updated_at=now,
        )
        rule.disable(now)
        await uow.rules.add(rule)
        await uow.commit()
    url = f"{PREFIX}/rules/{id}"
    step = {"type": "condition", "conditions": None}

    read = await api.client.get(url, headers=auth(admin))
    assert read.status_code == 200, read.text
    assert read.json()["actions"][0] == step
    listed = (await api.client.get(f"{url}/versions", headers=auth(admin))).json()
    assert [item["actions"][0] for item in listed] == [step]
    for refused in (
        await api.client.patch(url, json={"enabled": True}, headers=auth(admin)),
        await api.client.post(
            f"{url}/apply", json={"version": 1, "document_ids": [str(uuid4())]}, headers=auth(admin)
        ),
    ):
        assert refused.status_code == 422, refused.text
        assert refused.json()["reason"]["code"] == "rule_conditions_dropped"
    sent = {**read.json(), "enabled": False}
    changed = await api.client.put(
        url,
        json={key: sent[key] for key in ("name", "priority", "triggers", "conditions", "actions")},
        headers=auth(admin),
    )
    assert changed.status_code == 422, changed.text


async def test_a_rule_is_created_and_changed_switched_off(api: Api) -> None:
    """The editor saves a rule switched off in one request."""
    owner = await api.user()
    body = {
        "name": "Scan",
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "web"}]},
        "actions": [{"type": "set_title", "template": "Scan"}],
    }
    rule = await post(api, "/rules", {**body, "enabled": False}, auth(owner))
    assert rule["enabled"] is False
    url = f"{PREFIX}/rules/{rule['id']}"
    await api.client.patch(url, json={"enabled": True}, headers=auth(owner))
    changed = await api.client.put(url, json={**body, "enabled": False}, headers=auth(owner))
    assert changed.status_code == 200, changed.text
    assert (changed.json()["enabled"], changed.json()["version"]) == (False, 2)


async def test_a_rule_moves_into_another_space_with_a_change(api: Api) -> None:
    """The space of a rule is changed with its content; the versions name
    where it belonged."""
    owner = await api.user()
    household = await post(api, "/spaces", {"name": "Household"}, auth(owner))
    body = {
        "name": "Scan",
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_title", "template": "Scan"}],
    }
    rule = await post(api, "/rules", body, auth(owner))
    url = f"{PREFIX}/rules/{rule['id']}"
    lone = await api.client.put(
        url, json={**body, "space_id": household["id"]}, headers=auth(owner)
    )
    assert lone.status_code == 422  # a space needs the scope
    moved = await api.client.put(
        url, json={**body, "scope": "space", "space_id": household["id"]}, headers=auth(owner)
    )
    assert moved.status_code == 200, moved.text
    assert (moved.json()["space_id"], moved.json()["version"]) == (household["id"], 2)
    refused = await api.client.put(url, json={**body, "scope": "global"}, headers=auth(owner))
    assert refused.status_code == 403
    versions = (await api.client.get(f"{url}/versions", headers=auth(owner))).json()
    assert [(item["scope"], item["space_id"]) for item in versions] == [
        ("space", rule["space_id"]),
        ("space", household["id"]),
    ]


async def test_global_rules_are_for_admins_and_may_do_everything(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    contact = await post(api, "/contacts", {"name": "ACME"}, auth(admin))
    body = {
        "scope": "global",
        "name": "ACME",
        "conditions": {"all": [{"field": "contact", "op": "is", "value": contact["id"]}]},
        "actions": [{"type": "set_contact", "contact_id": contact["id"]}],
    }
    response = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(user))
    assert response.status_code == 403
    space = (await api.client.get(f"{PREFIX}/spaces", headers=auth(admin))).json()[0]
    response = await api.client.post(
        f"{PREFIX}/rules", json={**body, "space_id": space["id"]}, headers=auth(admin)
    )
    assert response.status_code == 422  # a global rule belongs to no space
    rule = await post(api, "/rules", body, auth(admin))
    assert (rule["scope"], rule["space_id"]) == ("global", None)
    listed = await api.client.get(f"{PREFIX}/rules", headers=auth(user))
    assert [item["id"] for item in listed.json()] == [rule["id"]]


async def test_a_rule_does_not_file_into_a_space_its_owner_only_reads(api: Api) -> None:
    owner, reader = await api.user(), await api.user()
    space = await post(api, "/spaces", {"name": "Household"}, auth(owner))
    await api.client.put(
        f"{PREFIX}/spaces/{space['id']}/members/{reader.id}",
        json={"role": "read"},
        headers=auth(owner),
    )
    body = {
        "name": "File",
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_space", "space_id": space["id"]}],
    }
    response = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(reader))
    assert response.status_code == 403
    assert response.json()["space_id"] == space["id"]


async def test_a_template_that_does_not_fit_is_refused(api: Api) -> None:
    user = await api.user()
    body = {
        "name": "Title",
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_title", "template": "{{ sender }}"}],
    }
    response = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(user))
    assert response.status_code == 422, response.text
    assert "actions[0]: unknown value sender" in response.text
    reason = response.json()["reason"]
    assert reason["code"] == "template_unknown_value_at"
    assert (reason["params"]["at"], reason["params"]["value"]) == ("actions[0]", "sender")
    assert "contact" in reason["params"]["known"]
    assert "field" not in reason["params"]["known"]  # a field goes by its key, as the text says
    body["actions"] = [{"type": "set_title", "template": "{{ contact"}]
    response = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(user))
    assert response.status_code == 422, response.text
    assert "invalid template" in response.text


async def test_deleting_a_contact_disables_the_rules_that_use_it(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    contact = await post(api, "/contacts", {"name": "ACME"}, auth(admin))
    body = {
        "name": "ACME",
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_contact", "contact_id": contact["id"]}],
    }
    rule = await post(api, "/rules", body, auth(owner))
    response = await api.client.delete(f"{PREFIX}/contacts/{contact['id']}", headers=auth(admin))
    assert response.status_code == 204
    current = (await api.client.get(f"{PREFIX}/rules/{rule['id']}", headers=auth(owner))).json()
    assert current["enabled"] is False
    assert current["disabled_reason"] == "contact 'ACME' was deleted"
    assert current["disabled_reasons"] == [
        {
            "code": "rule_disabled_deleted",
            "params": {"kind": "contact", "name": "ACME"},
            "subject": None,
            "rule": None,
            "field": None,
        }
    ]
    response = await api.client.patch(
        f"{PREFIX}/rules/{rule['id']}", json={"enabled": True}, headers=auth(owner)
    )
    assert response.status_code == 404


async def test_rules_act_on_arrival_and_conflicts_wait_in_the_inbox(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    tax = await post(api, "/tags", {"name": "tax"}, a)
    space = await post(api, "/spaces", {"name": "Household"}, o)
    other = await post(api, "/spaces", {"name": "Office"}, o)
    api_channel = {"all": [{"field": "channel", "op": "is", "value": "api"}]}
    await post(
        api,
        "/rules",
        {
            "name": "Tag",
            "conditions": api_channel,
            "actions": [
                {"type": "add_tags", "tag_ids": [tax["id"]]},
                {"type": "set_title", "template": "Scan {{ filename }}"},
                {"type": "set_space", "space_id": space["id"]},
            ],
        },
        o,
    )
    id = await upload(api, o)
    document = (await api.client.get(f"{PREFIX}/documents/{id}", headers=o)).json()
    assert document["lane"] == "green", document
    assert document["tag_ids"] == [tax["id"]]
    assert document["title"] == "Scan Bill 2026"
    assert document["space_id"] == space["id"]
    assert document["channel"] == "api"

    await post(
        api,
        "/rules",
        {
            "name": "Office",
            "conditions": api_channel,
            "actions": [{"type": "set_space", "space_id": other["id"]}],
        },
        o,
    )
    id = await upload(api, o, content=OTHER, filename="Other.png")
    document = (await api.client.get(f"{PREFIX}/documents/{id}", headers=o)).json()
    assert document["lane"] == "yellow", document
    review = (await api.client.get(f"{PREFIX}/documents/{id}/review", headers=o)).json()
    fields = [field["field"] for node in review["open"] for field in node["fields"]]
    assert fields == ["space"]
    response = await api.client.post(
        f"{PREFIX}/documents/{id}/confirm", json={"space_id": other["id"]}, headers=o
    )
    assert response.status_code == 202, response.text
    await api.drain()
    document = (await api.client.get(f"{PREFIX}/documents/{id}", headers=o)).json()
    assert document["lane"] == "green", document
    assert document["space_id"] == other["id"]


async def test_a_change_sets_off_the_rules_that_become_true(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    telekom = await post(api, "/contacts", {"name": "Telekom"}, a)
    vodafone = await post(api, "/contacts", {"name": "Vodafone"}, a)
    space = await post(api, "/spaces", {"name": "Household"}, o)
    await post(  # a global rule: it acts in every space
        api,
        "/rules",
        {
            "scope": "global",
            "name": "Telekom to household",
            "triggers": ["change"],
            "conditions": {"all": [{"field": "contact", "op": "is", "value": telekom["id"]}]},
            "actions": [{"type": "set_space", "space_id": space["id"]}],
        },
        a,
    )
    id = await upload(api, o)
    url = f"{PREFIX}/documents/{id}"
    response = await api.client.patch(url, json={"contact_id": vodafone["id"]}, headers=o)
    assert response.json()["rules"] == []
    response = await api.client.patch(url, json={"contact_id": telekom["id"]}, headers=o)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["space_id"] == space["id"]
    assert changed["lane"] == "green"
    assert [effect["field"] for effect in changed["rules"][0]["applied"]] == ["space"]
    # Not again: the rule held before this change.
    response = await api.client.patch(url, json={"title": "Bill"}, headers=o)
    assert response.json()["rules"] == []


async def test_a_rule_is_applied_to_existing_documents(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    tax = await post(api, "/tags", {"name": "tax"}, a)
    first, second = await upload(api, o), await upload(api, o, content=OTHER, filename="Other.png")
    await api.client.patch(f"{PREFIX}/documents/{first}", json={"title": "Mine"}, headers=o)
    rule = await post(
        api,
        "/rules",
        {
            "name": "Tax",
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [
                {"type": "add_tags", "tag_ids": [tax["id"]]},
                {"type": "set_title", "template": "Tax {{ filename }}"},
            ],
        },
        o,
    )
    response = await api.client.post(
        f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=o
    )
    assert response.status_code == 200, response.text
    preview = response.json()
    assert {item["document_id"] for item in preview["items"]} == {first, second}
    items = {item["document_id"]: item for item in preview["items"]}
    assert [change["field"] for change in items[first]["changes"]] == ["tags"]
    assert [conflict["field"] for conflict in items[first]["conflicts"]] == ["title"]
    assert [change["field"] for change in items[second]["changes"]] == ["tags", "title"]
    # What the dry run shows of each document beside the change.
    assert {key: items[first][key] for key in ("contact_id", "document_type_id")} == {
        "contact_id": None,
        "document_type_id": None,
    }
    assert items[first]["page_count"] == 1 and items[first]["created_at"]
    assert items[first]["reached"] is None  # no rule by date
    assert preview["total"] == 2
    # How many documents one application takes: a client selects no more.
    assert preview["max_documents"] == api.services.rule_applications.max_documents > 0

    response = await api.client.post(
        f"{PREFIX}/rules/{rule['id']}/apply",
        json={"version": 1, "document_ids": [first, second], "accept_conflicts": [first]},
        headers=o,
    )
    assert response.status_code == 202, response.text
    await builders.drain(api.services.rule_applications)
    progress = await api.client.get(response.headers["location"], headers=o)
    assert progress.json()["status"] == "done", progress.text
    assert progress.json()["applied"] == 2
    one = (await api.client.get(f"{PREFIX}/documents/{first}", headers=o)).json()
    two = (await api.client.get(f"{PREFIX}/documents/{second}", headers=o)).json()
    assert one["title"] == "Tax Bill 2026" and one["tag_ids"] == [tax["id"]]
    assert two["title"] == "Tax Other" and two["tag_ids"] == [tax["id"]]


async def test_the_preview_hides_the_rules_of_a_space_the_caller_does_not_edit(api: Api) -> None:
    """A rule hands documents over into another user's personal space; that space's rules file
    them on into a space the caller does not see. Whoever does not edit a space does not learn
    that its rules exist: the caller's preview ends where they hand it over."""
    admin, owner, other = await api.admin(), await api.user("jane"), await api.user("john")
    o, j = auth(owner), auth(other)
    tag = await post(api, "/tags", {"name": "Muster"}, auth(admin))
    users = (await api.client.get(f"{PREFIX}/users", headers=j)).json()
    janes = next(user["personal_space_id"] for user in users if user["username"] == "jane")
    hidden = await post(api, "/spaces", {"name": "Privat"}, o)
    channel = {"all": [{"field": "channel", "op": "is", "value": "api"}]}
    await post(
        api,
        "/rules",
        {
            "name": "Weiter",
            "conditions": channel,
            "actions": [
                {"type": "add_tags", "tag_ids": [tag["id"]]},
                {"type": "set_space", "space_id": hidden["id"]},
            ],
        },
        o,
    )
    await upload(api, j)
    rule = await post(
        api,
        "/rules",
        {
            "name": "Übergabe",
            "enabled": False,
            "conditions": channel,
            "actions": [{"type": "set_space", "space_id": janes}],
        },
        j,
    )

    seen = await api.client.post(f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=j)
    full = await api.client.post(
        f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=auth(admin)
    )

    assert seen.status_code == 200, seen.text
    (item,) = seen.json()["items"]
    assert item["outcome"]["space_id"] == janes
    assert item["outcome"]["chain"] == [
        {
            "space_id": janes,
            "rules": [],
            "moved_to": None,
            "looped_to": None,
            "problem": None,
            "problem_reason": None,
        }
    ]
    (item,) = full.json()["items"]
    assert item["outcome"]["space_id"] == hidden["id"]
    assert [report["name"] for report in item["outcome"]["chain"][0]["rules"]] == ["Weiter"]


async def test_the_preview_shows_the_chain_of_the_spaces_a_rule_files_into(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    tax = await post(api, "/tags", {"name": "Haushaltskosten"}, a)
    document = await upload(api, o)
    home = (await api.client.get(f"{PREFIX}/documents/{document}", headers=o)).json()["space_id"]
    household = await post(api, "/spaces", {"name": "Haushalt"}, o)
    channel = {"all": [{"field": "channel", "op": "is", "value": "api"}]}
    tagging = await post(
        api,
        "/rules",
        {
            "name": "Rechnungen",
            "scope": "space",
            "space_id": household["id"],
            "conditions": channel,
            "actions": [{"type": "add_tags", "tag_ids": [tax["id"]]}],
        },
        o,
    )
    rule = await post(
        api,
        "/rules",
        {
            "name": "Versorger",
            "conditions": channel,
            "actions": [{"type": "set_space", "space_id": household["id"]}],
        },
        o,
    )

    response = await api.client.post(
        f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=o
    )

    assert response.status_code == 200, response.text
    (item,) = response.json()["items"]
    assert item["accepted"] is None
    assert item["outcome"]["space_id"] == household["id"]
    (step,) = item["outcome"]["chain"]
    assert (step["space_id"], step["moved_to"], step["looped_to"], step["problem"]) == (
        household["id"],
        None,
        None,
        None,
    )
    (report,) = step["rules"]
    assert (report["rule_id"], report["name"]) == (tagging["id"], "Rechnungen")
    assert [(change["field"], change["new"]) for change in report["applied"]] == [
        ("tags", tax["id"])
    ]
    stored = (await api.client.get(f"{PREFIX}/documents/{document}", headers=o)).json()
    assert (stored["space_id"], stored["tag_ids"]) == (home, [])  # nothing stored


async def test_the_preview_pages_with_the_cursor_of_the_document_list(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    first, second = await upload(api, o), await upload(api, o, content=OTHER, filename="Other.png")
    rule = await post(
        api,
        "/rules",
        {
            "name": "Title",
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "set_title", "template": "Tax {{ filename }}"}],
        },
        o,
    )
    url = f"{PREFIX}/rules/{rule['id']}/apply/preview"
    seen: list[str] = []
    cursor = None
    while True:
        page = (await api.client.post(url, json={"cursor": cursor, "limit": 1}, headers=o)).json()
        seen += [item["document_id"] for item in page["items"]]
        if (cursor := page["next_cursor"]) is None:
            break
        assert cursor not in (first, second)  # not the id as it is
    assert sorted(seen) == sorted([first, second])
    for bad in ("!!", first):
        response = await api.client.post(url, json={"cursor": bad}, headers=o)
        assert response.status_code == 422
        problem = response.json()
        assert problem["reason"]["code"] == "cursor_invalid"
        assert [(e["field"], e["reason"]["code"]) for e in problem["errors"]] == [
            ("cursor", "cursor_invalid")
        ]


async def test_a_dry_run_shows_what_a_change_would_do(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    telekom = await post(api, "/contacts", {"name": "Telekom"}, auth(admin))
    space = await post(api, "/spaces", {"name": "Household"}, auth(owner))
    await post(
        api,
        "/rules",
        {
            "name": "Telekom",
            "conditions": {"all": [{"field": "contact", "op": "is", "value": telekom["id"]}]},
            "actions": [{"type": "set_space", "space_id": space["id"]}],
        },
        auth(owner),
    )
    id = await upload(api, auth(owner))
    response = await api.client.post(
        f"{PREFIX}/documents/{id}/dry-run",
        json={"contact_id": telekom["id"]},
        headers=auth(owner),
    )
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["changed"] == ["contact", "space"]
    assert preview["visibility"]["space_id"] == space["id"]
    assert preview["visibility"]["members"] == [{"user_id": str(owner.id), "role": "edit"}]
    stored = (await api.client.get(f"{PREFIX}/documents/{id}", headers=auth(owner))).json()
    assert stored["contact_id"] is None


async def test_an_editor_whose_change_files_the_document_away_learns_nothing_more(
    api: Api,
) -> None:
    admin, owner, editor = await api.admin(), await api.user(), await api.user()
    o = auth(owner)
    acme = await post(api, "/contacts", {"name": "ACME"}, auth(admin))
    shared = await post(api, "/spaces", {"name": "Shared"}, o)
    private = await post(api, "/spaces", {"name": "Private"}, o)
    response = await api.client.put(
        f"{PREFIX}/spaces/{shared['id']}/members/{editor.id}",
        json={"role": "edit"},
        headers=o,
    )
    assert response.status_code < 300, response.text
    # The first rule (of the owner's personal space) files arrivals into the shared space;
    # the second, a rule of the shared space, files a document of ACME into the private one.
    for name, triggers, condition, space, of in (
        ("Shared", ["ingest"], {"field": "channel", "op": "is", "value": "api"}, shared, None),
        (
            "Private",
            ["change"],
            {"field": "contact", "op": "is", "value": acme["id"]},
            private,
            shared,
        ),
    ):
        await post(
            api,
            "/rules",
            {
                "name": name,
                "triggers": triggers,
                "conditions": {"all": [condition]},
                "actions": [{"type": "set_space", "space_id": space["id"]}],
                **({} if of is None else {"space_id": of["id"]}),
            },
            o,
        )
    id = await upload(api, o)
    url = f"{PREFIX}/documents/{id}"
    assert (await api.client.get(url, headers=o)).json()["space_id"] == shared["id"]

    response = await api.client.patch(url, json={"contact_id": acme["id"]}, headers=auth(editor))

    assert response.status_code == 200, response.text
    assert response.json() == {"id": id, "access": None}
    assert (await api.client.get(url, headers=auth(editor))).status_code == 404
    assert (await api.client.get(url, headers=o)).json()["space_id"] == private["id"]


async def test_a_template_is_previewed_with_a_document(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    a, u = auth(admin), auth(user)
    kind = await post(api, "/document-types", {"name": "Lohn"}, a)
    await post(
        api,
        "/fields",
        {"name": "LA_Brutto", "data_type": "amount", "document_type_ids": [kind["id"]]},
        a,
    )
    id = await upload(api, u)

    async def preview(body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await api.client.post(f"{PREFIX}/templates/preview", json=body, headers=headers)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    title = {"template": "Scan {{ filename }}", "document_id": id}
    shown = await preview(title, u)
    assert {key: shown[key] for key in ("used", "rendered", "missing", "error")} == {
        "used": ["filename"],
        "rendered": "Scan Bill 2026",
        "missing": None,
        "error": None,
    }
    # The document's values as a template writes them, for the editor's list.
    assert (shown["values"]["filename"], shown["values"]["tags"]) == ("Bill 2026", "")
    assert "contact" not in shown["values"]
    invalid = await preview({"template": "{{ filename", "document_id": id}, u)
    assert invalid["error"] and invalid["values"]["filename"] == "Bill 2026"
    # Without a type every field counts; the document has no value for this one.
    gross = {"template": "{{ field.la_brutto }}", "document_id": id}
    assert (await preview(gross, u))["missing"] == "field.la_brutto"
    unknown = {"template": "{{ field.netto }}", "document_type_id": kind["id"]}
    assert (await preview(unknown, u))["error"] == "unknown value field.netto"
    # Lekto's own message has a code a client translates; the engine's (above) is text.
    assert (await preview(unknown, u))["error_reason"] == {
        "code": "template_unknown_value",
        "params": {"value": "field.netto"},
        "subject": None,
        "field": None,
        "rule": None,
    }
    assert invalid["error_reason"] is None
    assert (await preview(unknown, u))["values"] is None  # without a document
    # Single braces are text like any other.
    plain = await preview({"template": "{document_date}", "document_id": id}, u)
    assert (plain["rendered"], plain["error"]) == ("{document_date}", None)
    # Someone else's document is not found.
    response = await api.client.post(f"{PREFIX}/templates/preview", json=title, headers=a)
    assert response.status_code == 200  # an admin reads every document
    other = await api.user()
    response = await api.client.post(f"{PREFIX}/templates/preview", json=title, headers=auth(other))
    assert response.status_code == 404


async def test_a_field_s_template_is_previewed_as_the_field_reads_it(api: Api) -> None:
    admin, user = await api.admin(), await api.user()
    a, u = auth(admin), auth(user)
    amount = await post(api, "/fields", {"name": "Betrag", "data_type": "amount"}, a)
    due = await post(api, "/fields", {"name": "Fällig", "data_type": "date"}, a)
    id = await upload(api, u)

    async def preview(template: str, field: dict[str, Any], **body: Any) -> dict[str, Any]:
        json = {"template": template, "field_id": field["id"], **body}
        response = await api.client.post(f"{PREFIX}/templates/preview", json=json, headers=u)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    # A template that uses no value is read without a document.
    constant = await preview("12,50 €", amount)
    assert (constant["rendered"], constant["read"], constant["unreadable"]) == (
        "12,50 €",
        {"amount": "12.50", "currency": "EUR"},
        False,
    )
    unreadable = await preview("{{ filename }}", due, document_id=id)
    assert (unreadable["rendered"], unreadable["read"], unreadable["unreadable"]) == (
        "Bill 2026",
        None,
        True,
    )
    added = await preview("{{ added }}", due, document_id=id)
    assert added["read"] == added["rendered"] and not added["unreadable"]
    # Using a value, without a document there is nothing to read.
    assert (await preview("{{ added }}", due))["read"] is None
    response = await api.client.post(
        f"{PREFIX}/templates/preview",
        json={"template": "x", "field_id": str(uuid4())},
        headers=u,
    )
    assert response.status_code == 404


async def test_a_webhook_template_is_previewed_as_json(api: Api) -> None:
    user = await api.user()
    u = auth(user)
    id = await upload(api, u)

    async def preview(template: str) -> dict[str, Any]:
        body = {"template": template, "document_id": id, "purpose": "webhook"}
        response = await api.client.post(f"{PREFIX}/templates/preview", json=body, headers=u)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    shown = await preview(
        '{\n  "file": {{ filename | json }},\n  "id": {{ document_id | json }},\n'
        '  "event": {{ event.type | json }}\n}'
    )
    assert shown["error"] is None and shown["missing"] is None
    # As it is, whitespace kept: what the receiver gets.
    assert shown["rendered"] == (
        f'{{\n  "file": "Bill 2026",\n  "id": "{id}",\n  "event": "webhook.test"\n}}'
    )
    not_json = await preview('{"file": {{ filename }}}')
    assert not_json["error"].startswith("the template does not make JSON")
    long = {"template": "x" * 501, "document_id": id}
    response = await api.client.post(f"{PREFIX}/templates/preview", json=long, headers=u)
    assert response.json()["error"] == "the template has more than 500 characters"


async def test_the_preview_shows_where_text_conditions_hit(api: Api) -> None:
    owner = await api.user()
    o = auth(owner)
    document = await upload(api, o)
    text = "Stadtwerke Süd\nIhre Stromrechnung Nr. 4711\nNr. 0815"
    await api.container.object_store.put(
        text_key(DocumentId(UUID(document))), text.encode(), content_type="text/plain"
    )
    await api.container.object_store.put(
        structure_key(DocumentId(UUID(document))),
        json.dumps(grid_layout(text)).encode(),
        content_type="application/json",
    )
    rule = await post(
        api,
        "/rules",
        {
            "name": "Strom",
            "conditions": {
                "all": [
                    {"field": "text", "op": "contains", "value": "stadtwerke süd"},
                    {"field": "text", "op": "matches", "value": r"Nr\. \d{4}"},
                ]
            },
            "actions": [{"type": "set_title", "template": "Strom"}],
        },
        o,
    )
    url = f"{PREFIX}/rules/{rule['id']}/apply/hits/{document}"
    found = await api.client.get(url, headers=o)
    assert found.status_code == 200, found.text
    contains, matches = found.json()["hits"]
    assert contains["value"] == "stadtwerke süd"
    assert [len(item["locations"]) for item in contains["occurrences"]] == [1]
    assert len(matches["occurrences"]) == 2
    # Who does not read the document learns nothing of it, also with a rule of their own.
    stranger = auth(await api.user())
    theirs = await post(
        api,
        "/rules",
        {
            "name": "Fremd",
            "conditions": {"all": [{"field": "text", "op": "contains", "value": "strom"}]},
            "actions": [{"type": "set_title", "template": "Strom"}],
        },
        stranger,
    )
    hidden = f"{PREFIX}/rules/{theirs['id']}/apply/hits/{document}"
    assert (await api.client.get(hidden, headers=stranger)).status_code == 404


async def test_a_rule_by_date_names_its_date_and_holds_its_field(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    notice = await post(
        api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
    )
    trigger = {"base": "field", "field_id": notice["id"], "shift": {"count": -14, "unit": "days"}}
    body = {
        "name": "Notice",
        "triggers": ["date"],
        "date": trigger,
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_title", "template": "Cancel by {{ trigger.day }}"}],
    }
    rule = await post(api, "/rules", body, auth(owner))
    assert rule["triggers"] == ["date"]
    assert rule["date"] == {**trigger, "bound": None, "end_of": None}
    assert rule["dates_since"] is not None
    url = f"{PREFIX}/rules/{rule['id']}"
    [version] = (await api.client.get(f"{url}/versions", headers=auth(owner))).json()
    assert version["date"] == rule["date"]

    without = await api.client.post(
        f"{PREFIX}/rules", json={**body, "date": None}, headers=auth(owner)
    )
    assert without.status_code == 422, without.text
    assert "date is given exactly with the trigger 'date'" in without.text
    asks = {
        **body,
        "actions": [{"type": "ask_webhook", "name": "a", "webhook_id": str(uuid4())}],
    }
    refused = await api.client.post(f"{PREFIX}/rules", json=asks, headers=auth(owner))
    assert refused.status_code == 422 and "on arrival only" in refused.text
    plain = {**body, "triggers": ["change"], "date": None}
    plain = await post(
        api, "/rules", {**plain, "actions": [{"type": "set_title", "template": "x"}]}, auth(owner)
    )
    assert plain["date"] is None and plain["dates_since"] is None

    gone = await api.client.delete(f"{PREFIX}/fields/{notice['id']}", headers=auth(admin))
    assert gone.status_code == 409
    assert gone.json()["reason"]["code"] == "field_used_by_rules"


async def test_a_field_a_resubmission_counts_from_is_not_deleted(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    notice = await post(
        api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
    )
    rule = await post(
        api,
        "/rules",
        {
            "name": "Nachfassen",
            "triggers": ["change"],
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [
                {
                    "type": "set_resubmission",
                    "date": {
                        "base": "field",
                        "field_id": notice["id"],
                        "shift": {"count": -14, "unit": "days"},
                    },
                }
            ],
        },
        auth(owner),
    )
    url = f"{PREFIX}/fields/{notice['id']}"
    gone = await api.client.delete(url, headers=auth(admin))
    assert gone.status_code == 409
    assert gone.json()["reason"]["code"] == "field_used_by_rules"
    assert gone.json()["reason"]["params"]["rules"] == ["Nachfassen"]

    await api.client.delete(f"{PREFIX}/rules/{rule['id']}", headers=auth(owner))
    assert (await api.client.delete(url, headers=auth(admin))).status_code == 204


async def test_the_preview_shows_the_day_a_rule_by_date_reaches_in_each_document(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    notice = await post(
        api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
    )
    dated = await upload(api, o)
    await upload(api, o, content=OTHER, filename="Other.png")
    changed = await api.client.patch(
        f"{PREFIX}/documents/{dated}", json={"fields": {notice["id"]: "2027-01-20"}}, headers=o
    )
    assert changed.status_code == 200, changed.text
    rule = await post(
        api,
        "/rules",
        {
            "name": "Notice",
            "triggers": ["date"],
            "date": {
                "base": "field",
                "field_id": notice["id"],
                "shift": {"count": -14, "unit": "days"},
            },
            "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
            "actions": [{"type": "set_title", "template": "Cancel by {{ trigger.day }}"}],
        },
        o,
    )

    api.clock.set(datetime(2027, 1, 10, 12, 0, tzinfo=UTC))  # after the day it reaches

    response = await api.client.post(
        f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=o
    )

    assert response.status_code == 200, response.text
    reached = {item["document_id"]: item["reached"] for item in response.json()["items"]}
    assert reached == {dated: "2027-01-06"}  # the document without the date is left out


async def test_the_preview_counts_the_day_a_document_came_in_in_the_zone_of_tz() -> None:
    """A document that came in just before midnight UTC came in the next day in Berlin."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        api.clock.set(datetime(2026, 12, 14, 23, 10, tzinfo=UTC))
        owner = await api.user()
        o = auth(owner)
        id = await upload(api, o)
        rule = await post(
            api,
            "/rules",
            {
                "name": "Added",
                "triggers": ["date"],
                "date": {"base": "added"},
                "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
                "actions": [{"type": "set_title", "template": "Came in {{ trigger.day }}"}],
            },
            o,
        )
        response = await api.client.post(
            f"{PREFIX}/rules/{rule['id']}/apply/preview", json={}, headers=o
        )
        assert response.status_code == 200, response.text
        (item,) = response.json()["items"]
        assert item["document_id"] == id
        assert item["reached"] == "2026-12-15"


async def test_a_rule_notifies_the_members_of_its_space_by_name(api: Api) -> None:
    owner, member, stranger = await api.user(), await api.user(), await api.user()
    space = await post(api, "/spaces", {"name": "Household"}, auth(owner))
    await api.client.put(
        f"{PREFIX}/spaces/{space['id']}/members/{member.id}",
        json={"role": "read"},
        headers=auth(owner),
    )
    notify = {
        "type": "notify",
        "recipients": "users",
        "user_ids": sorted([str(owner.id), str(member.id)]),
        "title": "Bill from {{ contact | default: 'someone' }}",
        "text": "Pay it",
    }
    body = {
        "name": "Tell",
        "space_id": space["id"],
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [notify, {"type": "notify", "title": "New"}],
    }
    rule = await post(api, "/rules", body, auth(owner))
    assert rule["actions"] == [
        notify,
        {"type": "notify", "recipients": "editors", "user_ids": [], "title": "New", "text": ""},
    ]

    body["actions"] = [{**notify, "user_ids": [str(stranger.id)]}]
    refused = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(owner))
    assert refused.status_code == 422, refused.text
    assert refused.json()["reason"]["code"] == "rule_notifies_non_member"
    body["actions"] = [{**notify, "recipients": "editors"}]
    mixed = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(owner))
    assert mixed.status_code == 422 and "exactly with the recipients 'users'" in mixed.text
    body["actions"] = [{**notify, "user_ids": [str(uuid4()) for _ in range(21)]}]
    many = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(owner))
    assert many.status_code == 422, many.text


async def test_a_deleted_user_is_no_recipient_of_a_rule(api: Api) -> None:
    admin, gone = await api.admin(), await api.user()
    await api.services.users.delete_user(Actor(admin.id), gone.id)
    body = {
        "name": "Tell",
        "scope": "global",
        "triggers": ["change"],
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [
            {"type": "notify", "recipients": "users", "user_ids": [str(gone.id)], "title": "t"}
        ],
    }

    answer = await api.client.post(f"{PREFIX}/rules", json=body, headers=auth(admin))

    assert answer.status_code == 404, answer.text


async def test_everyone_who_reads_rules_sees_when_the_rules_by_date_run(api: Api) -> None:
    user = await api.user()

    answer = await api.client.get(f"{PREFIX}/rules/dates", headers=auth(user))

    assert answer.status_code == 200
    assert answer.json() == {"time": "07:00", "time_zone": "UTC"}
    settings = builders.settings_of(rule_date_time=time(6, 30))
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as other:
        reader = await other.user()
        shown = await other.client.get(f"{PREFIX}/rules/dates", headers=auth(reader))
    assert shown.json() == {"time": "06:30", "time_zone": "Europe/Berlin"}


async def test_the_editor_learns_the_document_a_trigger_date_reaches_next() -> None:
    """Counted in the zone of `TZ`, only in the caller's reach; `null` without one."""
    settings = builders.settings_of()
    settings._time_zone = "Europe/Berlin"
    async with api_with(settings=settings) as api:
        api.clock.set(datetime(2026, 12, 13, 23, 30, tzinfo=UTC))  # 00:30 on 14 December there
        admin, owner, other = await api.admin(), await api.user(), await api.user()
        o = auth(owner)
        notice = await post(
            api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
        )
        note = await post(api, "/fields", {"name": "Note", "data_type": "text"}, auth(admin))
        came = await upload(api, o)
        soon = await upload(api, o, content=OTHER, filename="Soon.png")
        later = await upload(
            api, o, content=(SAMPLES / "photo.jpg").read_bytes(), filename="Later.jpg"
        )
        for id, day in ((soon, "2026-12-20"), (later, "2027-01-10")):
            changed = await api.client.patch(
                f"{PREFIX}/documents/{id}", json={"fields": {notice["id"]: day}}, headers=o
            )
            assert changed.status_code == 200, changed.text
        api.clock.set(datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
        url = f"{PREFIX}/rules/dates/sample"
        shift = {"count": -14, "unit": "days"}
        before = {"base": "field", "field_id": notice["id"], "shift": shift}

        answer = await api.client.post(url, json={"date": before}, headers=o)

        assert answer.status_code == 200, answer.text
        title = (await api.client.get(f"{PREFIX}/documents/{later}", headers=o)).json()["title"]
        # "Soon" reached 6 December; "Later" reaches 27 December.
        assert answer.json() == {
            "document_id": later,
            "title": title,
            "day": "2027-01-10",
            "reached": "2026-12-27",
            "passed": False,
        }
        week = {"date": {"base": "added", "shift": {"count": 7, "unit": "days"}}}
        added = (await api.client.post(url, json=week, headers=o)).json()
        assert (added["document_id"], added["day"], added["reached"]) == (
            came,
            "2026-12-14",
            "2026-12-21",
        )
        passed = {"date": {**before, "shift": {"count": -60, "unit": "days"}}}
        assert (await api.client.post(url, json=passed, headers=o)).json()["passed"] is True
        theirs = await api.client.post(url, json={"date": before}, headers=auth(other))
        assert (theirs.status_code, theirs.json()) == (200, None)
        spaces = (await api.client.get(f"{PREFIX}/spaces", headers=o)).json()
        mine = next(item["id"] for item in spaces if item["personal_of"])
        foreign = {"date": before, "space_id": mine}
        assert (await api.client.post(url, json=foreign, headers=auth(other))).status_code == 404
        text = {"date": {"base": "field", "field_id": note["id"]}}
        assert (await api.client.post(url, json=text, headers=o)).status_code == 422


async def test_the_preview_names_the_base_of_a_rule_by_date_in_the_language_of_the_settings() -> (
    None
):
    body = {"template": "{{ trigger.date }}", "date": {"base": "document_date"}}
    for locale, named in (("de", "Dokumentdatum"), ("en_US", "Document date")):
        async with api_with(settings=builders.settings_of(locale_code=locale)) as api:
            owner = await api.user()
            o = auth(owner)
            id = await upload(api, o)
            changed = await api.client.patch(
                f"{PREFIX}/documents/{id}", json={"document_date": "2027-01-20"}, headers=o
            )
            assert changed.status_code == 200, changed.text

            answer = await api.client.post(
                f"{PREFIX}/templates/preview", json={**body, "document_id": id}, headers=o
            )

            assert answer.status_code == 200, answer.text
            assert answer.json()["rendered"] == named


async def test_the_template_of_a_rule_by_date_is_previewed_with_the_day_it_reaches(
    api: Api,
) -> None:
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    notice = await post(
        api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
    )
    dated = await upload(api, o)
    undated = await upload(api, o, content=OTHER, filename="Other.png")
    changed = await api.client.patch(
        f"{PREFIX}/documents/{dated}", json={"fields": {notice["id"]: "2027-01-20"}}, headers=o
    )
    assert changed.status_code == 200, changed.text
    trigger = {"base": "field", "field_id": notice["id"], "shift": {"count": -14, "unit": "days"}}
    body = {"template": "Cancel by {{ trigger.day | date: '%d.%m.%Y' }}", "date": trigger}

    async def preview(id: str, **extra: Any) -> dict[str, Any]:
        answer = await api.client.post(
            f"{PREFIX}/templates/preview", json={**body, "document_id": id, **extra}, headers=o
        )
        assert answer.status_code == 200, answer.text
        shown: dict[str, Any] = answer.json()
        return shown

    shown = await preview(dated)
    assert (shown["rendered"], shown["missing"], shown["undated"]) == (
        "Cancel by 20.01.2027",
        None,
        False,
    )
    assert shown["values"]["trigger.reached"] == "2027-01-06"
    lacking = await preview(undated)
    assert (lacking["missing"], lacking["undated"]) == ("trigger", True)
    deeper = await preview(dated, template="{{ trigger.day.year }}")
    assert (deeper["missing"], deeper["undated"]) == ("trigger.day.year", False)
    without = await preview(dated, date=None)
    assert (without["error"], without["missing"], without["undated"]) == (
        "unknown value trigger.day",
        None,
        False,
    )
    assert without["error_reason"]["code"] == "template_unknown_value"


async def test_the_preview_takes_no_trigger_where_saving_a_rule_without_date_refuses_it(
    api: Api,
) -> None:
    owner = await api.user()
    o = auth(owner)
    document = await upload(api, o)
    template = "Due {{ trigger.day }}"
    rule = {
        "name": "Due",
        "triggers": ["change"],
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_title", "template": template}],
    }

    saved = await api.client.post(f"{PREFIX}/rules", json=rule, headers=o)
    shown = await api.client.post(
        f"{PREFIX}/templates/preview",
        json={"template": template, "document_id": document},
        headers=o,
    )

    assert saved.status_code == 422, saved.text
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["error"] == "unknown value trigger.day", body
    assert (body["missing"], body["undated"]) == (None, False), body


async def test_the_preview_takes_no_unknown_part_of_trigger_that_saving_refuses(
    api: Api,
) -> None:
    admin, owner = await api.admin(), await api.user()
    o = auth(owner)
    notice = await post(
        api, "/fields", {"name": "Cancellable by", "data_type": "date"}, auth(admin)
    )
    dated = await upload(api, o)
    undated = await upload(api, o, content=OTHER, filename="Other.png")
    changed = await api.client.patch(
        f"{PREFIX}/documents/{dated}", json={"fields": {notice["id"]: "2027-01-20"}}, headers=o
    )
    assert changed.status_code == 200, changed.text
    trigger = {"base": "field", "field_id": notice["id"], "shift": {"count": -14, "unit": "days"}}
    template = "Cancel by {{ trigger.dya }}"
    rule = {
        "name": "Notice",
        "triggers": ["date"],
        "date": trigger,
        "conditions": {"all": [{"field": "channel", "op": "is", "value": "api"}]},
        "actions": [{"type": "set_title", "template": template}],
    }

    saved = await api.client.post(f"{PREFIX}/rules", json=rule, headers=o)

    assert saved.status_code == 422, saved.text
    for id in (dated, undated):
        shown = await api.client.post(
            f"{PREFIX}/templates/preview",
            json={"template": template, "document_id": id, "date": trigger},
            headers=o,
        )
        assert shown.status_code == 200, shown.text
        body = shown.json()
        assert body["error"] == "unknown value trigger.dya", body
        assert (body["missing"], body["undated"]) == (None, False), body
