"""`/presets` and the exports: setup shared as YAML over the API.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import re

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.outbound.memory.presets import FakePresetSource
from lekto.core.domain.identity import TokenScope
from lekto.core.domain.presets import PresetFile
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post

UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


async def test_a_type_exported_imports_as_another_with_its_group_and_fields(api: Api) -> None:
    admin = await api.admin()
    money = await post(api, "/tags", {"name": "Money", "scope": "document_type"}, auth(admin))
    invoice = await post(
        api, "/document-types", {"name": "Invoice", "group_ids": [money["id"]]}, auth(admin)
    )
    await post(
        api,
        "/fields",
        {"name": "Due", "data_type": "date", "document_type_ids": [invoice["id"]]},
        auth(admin),
    )
    exported = await api.client.get(
        f"{PREFIX}/document-types/{invoice['id']}/export", headers=auth(admin)
    )
    assert exported.status_code == 200, exported.text
    text = exported.json()["yaml"]
    assert not UUID_TEXT.search(text)
    assert "Money" in text and "Due" in text

    same = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": text}, headers=auth(admin)
    )
    assert same.status_code == 200, same.text
    assert {(thing["name"], thing["status"]) for thing in same.json()["things"]} == {
        ("Money", "same"),
        ("Invoice", "same"),
        ("Due", "same"),
    }

    # Due here is of Invoice only: it differs, and stays so unless overwritten (joined).
    bill = {"yaml": text.replace("Invoice", "Bill")}
    preview = await api.client.post(f"{PREFIX}/presets/preview", json=bill, headers=auth(admin))
    (due,) = [thing for thing in preview.json()["things"] if thing["name"] == "Due"]
    assert (due["status"], due["differences"]) == ("different", ["document_types"])
    overwrite = {"kind": "field", "name": "Due", "target": "existing", "overwrite": True}
    imported = await api.client.post(
        f"{PREFIX}/presets/import", json={**bill, "decisions": [overwrite]}, headers=auth(admin)
    )
    assert imported.status_code == 200, imported.text
    actions = {(item["name"], item["action"]) for item in imported.json()["things"]}
    assert actions == {("Money", "kept"), ("Bill", "created"), ("Due", "changed")}
    types = (await api.client.get(f"{PREFIX}/document-types", headers=auth(admin))).json()
    (made,) = [item for item in types if item["name"] == "Bill"]
    assert made["group_ids"] == [money["id"]]
    (field,) = (await api.client.get(f"{PREFIX}/fields", headers=auth(admin))).json()
    assert set(field["document_type_ids"]) == {invoice["id"], made["id"]}


async def test_a_rule_waits_for_its_contact_to_be_assigned(api: Api) -> None:
    admin = await api.admin()
    preset = """
rules:
  - name: Tax notice
    conditions:
      all:
        - field: contact
          op: is
          value: Tax office
    actions:
      - type: add_tags
        tags: [Taxes]
tags:
  - name: Taxes
"""
    preview = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": preset}, headers=auth(admin)
    )
    assert preview.status_code == 200, preview.text
    shown = preview.json()
    (reference,) = shown["references"]
    assert (reference["kind"], reference["placeholder"], reference["target"]) == (
        "contact",
        True,
        None,
    )
    (rule,) = [thing for thing in shown["things"] if thing["kind"] == "rule"]
    assert rule["refused"]["code"] == "preset_unassigned"

    office = await post(api, "/contacts", {"name": "Finanzamt"}, auth(admin))
    decisions = [
        {"kind": "contact", "name": "Tax office", "target": "map", "id": office["id"]},
        {"kind": "rule", "name": "Tax notice", "target": "create", "enabled": False},
    ]
    imported = await api.client.post(
        f"{PREFIX}/presets/import",
        json={"yaml": preset, "decisions": decisions},
        headers=auth(admin),
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["refused"] == []
    rules = (await api.client.get(f"{PREFIX}/rules", headers=auth(admin))).json()
    (made,) = [item for item in rules if item["name"] == "Tax notice"]
    assert made["enabled"] is False
    assert made["conditions"]["all"][0]["value"] == office["id"]


async def test_a_token_makes_only_what_its_rights_allow(api: Api) -> None:
    admin = await api.admin()
    reader = await api.token(admin, scope=TokenScope.READ)
    preset = {"yaml": "tags:\n  - name: Money\nlenses:\n  - name: Open\n"}
    preview = await api.client.post(f"{PREFIX}/presets/preview", json=preset, headers=reader)
    assert preview.status_code == 200, preview.text
    imported = await api.client.post(f"{PREFIX}/presets/import", json=preset, headers=reader)
    assert imported.status_code == 200, imported.text
    assert imported.json()["things"] == []
    assert {
        (thing["name"], thing["refused"]["code"], thing["refused"]["params"]["right"])
        for thing in imported.json()["refused"]
    } == {
        ("Money", "token_lacks_right", "master_data:write"),
        ("Open", "token_lacks_right", "lenses:write"),
    }
    uploader = await api.token(admin, scope=TokenScope.UPLOAD)
    tag = await post(api, "/tags", {"name": "Taxes"}, auth(admin))
    export = f"{PREFIX}/tags/{tag['id']}/export"
    assert (await api.client.get(export, headers=reader)).status_code == 200
    assert (await api.client.get(export, headers=uploader)).status_code == 403


async def test_a_webhook_of_a_template_needs_its_url_and_gives_its_secret_once(api: Api) -> None:
    user = await api.user()
    preset = (
        "webhooks:\n  - name: Notify\n    event_types: [document.received]\n    headers: [X-Key]\n"
    )
    without = await api.client.post(
        f"{PREFIX}/presets/import", json={"yaml": preset}, headers=auth(user)
    )
    assert without.status_code == 200, without.text
    (refused,) = without.json()["refused"]
    assert refused["refused"]["code"] == "preset_webhook_url_missing"
    decision = {
        "kind": "webhook",
        "name": "Notify",
        "target": "create",
        "url": "https://hooks.example.org/lekto",
        "headers": {"X-Key": "placeholder-value"},
    }
    made = await api.client.post(
        f"{PREFIX}/presets/import",
        json={"yaml": preset, "decisions": [decision]},
        headers=auth(user),
    )
    assert made.status_code == 200, made.text
    (secret,) = made.json()["secrets"]
    assert secret["name"] == "Notify" and secret["secret"]
    (webhook,) = (await api.client.get(f"{PREFIX}/webhooks", headers=auth(user))).json()
    exported = await api.client.get(f"{PREFIX}/webhooks/{webhook['id']}/export", headers=auth(user))
    text = exported.json()["yaml"]
    assert "hooks.example.org" not in text and "placeholder-value" not in text
    assert secret["secret"] not in text and "X-Key" in text


async def test_a_preset_is_pasted_or_read_from_the_catalog(api: Api) -> None:
    admin = await api.admin()
    source = api.container.preset_source
    assert isinstance(source, FakePresetSource)
    source.files_given = [
        PresetFile(
            "document-types/en/invoice.yaml",
            "document_types:\n  - name: Invoice\n    description: A bill\n",
        )
    ]
    catalog = await api.client.get(f"{PREFIX}/presets", headers=auth(admin))
    assert catalog.status_code == 200, catalog.text
    (entry,) = catalog.json()
    assert (entry["path"], entry["language"], entry["kind"], entry["name"]) == (
        "document-types/en/invoice.yaml",
        "en",
        "document_type",
        "Invoice",
    )
    preview = await api.client.post(
        f"{PREFIX}/presets/preview", json={"paths": [entry["path"]]}, headers=auth(admin)
    )
    assert preview.status_code == 200, preview.text
    (thing,) = preview.json()["things"]
    assert (thing["file"], thing["status"]) == ("document-types/en/invoice.yaml", "new")

    for body in ({}, {"yaml": "tags: []", "paths": [entry["path"]]}):
        both = await api.client.post(f"{PREFIX}/presets/preview", json=body, headers=auth(admin))
        assert both.status_code == 422, both.text
    unreadable = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": "tags:\n  - [\n"}, headers=auth(admin)
    )
    assert unreadable.status_code == 422, unreadable.text
    assert "preset_yaml_unreadable" in unreadable.text
    missing = await api.client.post(
        f"{PREFIX}/presets/preview", json={"paths": ["tags/en/none.yaml"]}, headers=auth(admin)
    )
    assert missing.status_code == 422, missing.text
    assert "preset_not_found" in missing.text


async def test_the_catalog_unreachable_is_503(api: Api) -> None:
    user = await api.user()
    source = api.container.preset_source
    assert isinstance(source, FakePresetSource)
    source.error = "connection refused"
    answer = await api.client.get(f"{PREFIX}/presets", headers=auth(user))
    assert answer.status_code == 503, answer.text
    assert "preset_source_unreachable" in answer.text


def _type_with_period(name: str) -> str:
    return f"""\
document_types:
  - name: {name}
    title_pattern: "{{{{ field.period.start | date: '%Y/%m' }}}}"
fields:
  - name: Period
    data_type: period
    document_types: [{name}]
    required_document_types: [{name}]
"""


async def test_types_that_share_a_field_import_together_with_their_title_patterns(
    api: Api,
) -> None:
    admin = await api.admin()
    source = api.container.preset_source
    assert isinstance(source, FakePresetSource)
    names = ["Statement", "Pay slip", "Utility bill", "Timesheet"]
    source.files_given = [
        PresetFile(
            f"document-types/en/{name.lower().replace(' ', '-')}.yaml", _type_with_period(name)
        )
        for name in names
    ]
    body = {"paths": [file.path for file in source.files_given]}
    preview = await api.client.post(f"{PREFIX}/presets/preview", json=body, headers=auth(admin))
    assert preview.status_code == 200, preview.text
    assert preview.json()["notes"] == []
    (period,) = [thing for thing in preview.json()["things"] if thing["name"] == "Period"]
    assert sorted(period["settings"]["document_types"]) == sorted(names)
    assert all(not thing["skipped"] for thing in preview.json()["things"])

    imported = await api.client.post(f"{PREFIX}/presets/import", json=body, headers=auth(admin))
    assert imported.status_code == 200, imported.text
    types = (await api.client.get(f"{PREFIX}/document-types", headers=auth(admin))).json()
    assert {item["name"]: item["title_pattern"] is not None for item in types} == dict.fromkeys(
        names, True
    )
    (field,) = (await api.client.get(f"{PREFIX}/fields", headers=auth(admin))).json()
    assert set(field["document_type_ids"]) == {item["id"] for item in types}
    assert set(field["required_document_type_ids"]) == {item["id"] for item in types}


async def test_a_value_saving_would_refuse_is_left_out_and_the_import_goes_on(api: Api) -> None:
    admin = await api.admin()
    long_name = "x" * 201
    preset = f"""\
document_types:
  - name: Invoice
    description: "{"x" * 301}"
    icon: Kein Symbol
    relation_target: true
  - name: {long_name}
tags:
  - name: Rose
    color: rose
"""
    preview = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": preset}, headers=auth(admin)
    )
    assert preview.status_code == 200, preview.text
    things = {thing["name"]: thing for thing in preview.json()["things"]}
    assert [item["setting"] for item in things["Invoice"]["skipped"]] == ["description", "icon"]
    assert [item["setting"] for item in things["Rose"]["skipped"]] == ["color"]
    assert things[long_name]["refused"]["code"] == "preset_unreadable"

    imported = await api.client.post(
        f"{PREFIX}/presets/import", json={"yaml": preset}, headers=auth(admin)
    )
    assert imported.status_code == 200, imported.text
    assert {(item["name"], item["action"]) for item in imported.json()["things"]} == {
        ("Invoice", "created"),
        ("Rose", "created"),
    }
    (invoice,) = (await api.client.get(f"{PREFIX}/document-types", headers=auth(admin))).json()
    assert (invoice["description"], invoice["icon"], invoice["relation_target"]) == (
        None,
        None,
        True,
    )


async def test_a_title_pattern_with_a_field_not_of_its_type_is_left_out(api: Api) -> None:
    admin = await api.admin()
    preset = """\
document_types:
  - name: Invoice
    title_pattern: "{{ field.due }}"
  - name: Receipt
fields:
  - name: Due
    data_type: date
    document_types: [Receipt]
"""
    preview = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": preset}, headers=auth(admin)
    )
    assert preview.status_code == 200, preview.text
    (invoice,) = [thing for thing in preview.json()["things"] if thing["name"] == "Invoice"]
    (skipped,) = invoice["skipped"]
    assert skipped["setting"] == "title_pattern"
    assert "field.due" in skipped["reason"]["params"]["detail"]
    imported = await api.client.post(
        f"{PREFIX}/presets/import", json={"yaml": preset}, headers=auth(admin)
    )
    assert imported.status_code == 200, imported.text
    types = (await api.client.get(f"{PREFIX}/document-types", headers=auth(admin))).json()
    assert {item["name"]: item["title_pattern"] for item in types} == {
        "Invoice": None,
        "Receipt": None,
    }


async def test_a_title_pattern_with_a_field_here_counts_its_types_after_the_import(
    api: Api,
) -> None:
    admin = await api.admin()
    receipt = await post(api, "/document-types", {"name": "Receipt"}, auth(admin))
    await post(
        api,
        "/fields",
        {"name": "Due", "data_type": "date", "document_type_ids": [receipt["id"]]},
        auth(admin),
    )
    preset = """\
document_types:
  - name: Invoice
    title_pattern: "{{ field.due }}"
fields:
  - name: Due
    data_type: date
    document_types: [Invoice]
"""
    # Due here is of Receipt only: kept as it is, the pattern names no field of Invoice.
    kept = await api.client.post(
        f"{PREFIX}/presets/preview", json={"yaml": preset}, headers=auth(admin)
    )
    (invoice,) = [thing for thing in kept.json()["things"] if thing["name"] == "Invoice"]
    assert [item["setting"] for item in invoice["skipped"]] == ["title_pattern"]

    # Overwritten, Due is of both: the pattern is taken and saved after the field.
    overwrite = {"kind": "field", "name": "Due", "target": "existing", "overwrite": True}
    body = {"yaml": preset, "decisions": [overwrite]}
    preview = await api.client.post(f"{PREFIX}/presets/preview", json=body, headers=auth(admin))
    (invoice,) = [thing for thing in preview.json()["things"] if thing["name"] == "Invoice"]
    assert invoice["skipped"] == []
    imported = await api.client.post(f"{PREFIX}/presets/import", json=body, headers=auth(admin))
    assert imported.status_code == 200, imported.text
    types = (await api.client.get(f"{PREFIX}/document-types", headers=auth(admin))).json()
    (made,) = [item for item in types if item["name"] == "Invoice"]
    assert made["title_pattern"] == "{{ field.due }}"


async def test_a_thing_that_cannot_be_saved_says_why_in_the_preview_and_the_rest_is_imported(
    api: Api,
) -> None:
    admin = await api.admin()
    preset = {
        "yaml": "document_types:\n  - name: Contract\n"
        "fields:\n"
        "  - {name: State, data_type: choice, document_types: [Contract]}\n"
        "  - {name: Until, data_type: date, document_types: [Contract]}\n"
    }
    refused = {
        "code": "preset_refused",
        "params": {
            "line": 4,
            "kind": "field",
            "name": "State",
            "problem": {"code": "choice_needs_choices", "params": {}},
        },
    }
    preview = await api.client.post(f"{PREFIX}/presets/preview", json=preset, headers=auth(admin))
    assert preview.status_code == 200, preview.text
    reasons = {thing["name"]: thing["refused"] for thing in preview.json()["things"]}
    assert (reasons["Contract"], reasons["Until"]) == (None, None)
    assert {key: reasons["State"][key] for key in refused} == refused
    assert (await api.client.get(f"{PREFIX}/fields", headers=auth(admin))).json() == []

    imported = await api.client.post(f"{PREFIX}/presets/import", json=preset, headers=auth(admin))
    assert imported.status_code == 200, imported.text
    assert [(thing["name"], thing["refused"]["code"]) for thing in imported.json()["refused"]] == [
        ("State", "preset_refused")
    ]
    fields = (await api.client.get(f"{PREFIX}/fields", headers=auth(admin))).json()
    assert [field["name"] for field in fields] == ["Until"]
