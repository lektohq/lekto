"""Template fields over REST: a field computed from its template, what may not write it, computing
it anew, what switching would change, and its template's preview.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

from typing import Any
from uuid import uuid4

from lekto.adapters.inbound.rest import PREFIX
from tests.api import auth
from tests.unit.adapters.rest.support import Api, post, unique_pdf, upload

DOUBLE = "{{ field.brutto | times: 2 }}"


async def number_field(
    api: Api, name: str, headers: dict[str, str], *, template: str | None = None
) -> dict[str, Any]:
    """A field for a number, written by hand or computed from its `template`."""
    body = {"name": name, "data_type": "number", "assignment": "manual"}
    if template is not None:
        body |= {"assignment": "template", "template": template}
    field: dict[str, Any] = await post(api, "/fields", body, headers)
    return field


async def test_a_field_computed_from_its_template(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    gross = await number_field(api, "Brutto", a)
    double = await number_field(api, "Doppelt", a, template=DOUBLE)
    assert (double["assignment"], double["template"]) == ("template", DOUBLE)
    assert gross["template"] is None
    document = await upload(api, o)

    changed = await api.client.patch(
        f"{PREFIX}/documents/{document}", json={"fields": {gross["id"]: "21"}}, headers=o
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["fields"][double["id"]] == "42.0"
    refused = await api.client.patch(
        f"{PREFIX}/documents/{document}", json={"fields": {double["id"]: "1"}}, headers=o
    )
    assert refused.status_code == 422
    assert refused.json()["reason"]["code"] == "field_is_template"

    # Read each other in a cycle, or a template without the assignment: refused.
    for bad in (
        {
            "name": "Kreis",
            "data_type": "number",
            "assignment": "template",
            "template": "{{ field.kreis }}",
        },
        {"name": "Ohne", "data_type": "number", "assignment": "manual", "template": DOUBLE},
        {"name": "Leer", "data_type": "number", "assignment": "template"},
    ):
        response = await api.client.post(f"{PREFIX}/fields", json=bad, headers=a)
        assert response.status_code == 422, (bad, response.text)

    # Switched back by hand, the template goes and the value stays.
    patched = await api.client.patch(
        f"{PREFIX}/fields/{double['id']}", json={"assignment": "manual"}, headers=a
    )
    assert (patched.json()["assignment"], patched.json()["template"]) == ("manual", None)


async def test_computing_anew_and_what_switching_would_change(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    gross = await number_field(api, "Brutto", a)
    note = await number_field(api, "Notiz", a)
    document = await upload(api, o)
    await api.client.patch(
        f"{PREFIX}/documents/{document}",
        json={"fields": {gross["id"]: "5", note["id"]: "3"}},
        headers=o,
    )

    path = f"{PREFIX}/fields/{note['id']}/switch-preview"
    preview = await api.client.post(path, json={"template": DOUBLE}, headers=a)
    assert preview.status_code == 200, preview.text
    assert preview.json() == {
        "documents": 1,
        "checked": 1,
        "changed": 1,
        "emptied": 0,
        "by_person": 1,
    }
    assert (await api.client.post(path, json={"template": DOUBLE}, headers=o)).status_code == 403
    cycle = await api.client.post(path, json={"template": "{{ field.notiz }}"}, headers=a)
    assert cycle.status_code == 422

    recompute = f"{PREFIX}/fields/{note['id']}/recompute"
    assert (await api.client.post(recompute, headers=a)).status_code == 422  # set by hand
    switched = await api.client.patch(
        f"{PREFIX}/fields/{note['id']}",
        json={"assignment": "template", "template": DOUBLE},
        headers=a,
    )
    assert switched.status_code == 200, switched.text
    queued = await api.client.post(recompute, headers=a)
    assert queued.status_code == 202, queued.text
    assert queued.json() == {"documents": 1}
    assert (await api.client.post(recompute, headers=o)).status_code == 403


async def test_the_documents_with_a_value_are_counted_for_who_may_delete_the_field(
    api: Api,
) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    note = await number_field(api, "Notiz", a)
    for name in ("one", "two"):
        document = await upload(api, o, content=unique_pdf(name))
        await api.client.patch(
            f"{PREFIX}/documents/{document}", json={"fields": {note["id"]: "3"}}, headers=o
        )
    await api.client.delete(f"{PREFIX}/documents/{document}", headers=o)
    path = f"{PREFIX}/fields/{note['id']}/documents/count"
    # The admin reads neither of them.
    counted = await api.client.get(path, headers=a)
    assert counted.status_code == 200, counted.text
    assert counted.json() == {"total": 2, "trashed": 1}
    assert (await api.client.get(path, headers=o)).status_code == 403
    missing = await api.client.get(f"{PREFIX}/fields/{uuid4()}/documents/count", headers=a)
    assert missing.status_code == 404


async def test_a_template_field_s_template_is_previewed_with_what_it_sees(api: Api) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    await post(api, "/document-types", {"name": "Rechnung"}, a)
    gross = await number_field(api, "Brutto", a)
    document = await upload(api, o)
    await api.client.patch(
        f"{PREFIX}/documents/{document}", json={"fields": {gross["id"]: "4"}}, headers=o
    )

    async def preview(template: str, **body: Any) -> dict[str, Any]:
        json = {"template": template, "purpose": "field", "document_id": document, **body}
        response = await api.client.post(f"{PREFIX}/templates/preview", json=json, headers=o)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    shown = await preview(DOUBLE, data_type="number")
    assert (shown["rendered"], shown["read"], shown["error"]) == ("8.0", "8.0", None)
    alone = await preview("{{ series.previous.field.brutto | default: 0 | plus: field.brutto }}")
    assert (alone["rendered"], alone["error"]) == ("4.0", None)
    lacking = await preview("{{ related_list.rechnung | size }}")
    assert lacking["missing"] == "related_list.rechnung"
    for unknown in ("{{ steps.konto.nummer }}", "{{ related.mahnung.title }}"):
        assert (await preview(unknown))["error_reason"]["code"] == "template_unknown_value"
    # A rule's template knows no series.
    rule = {"template": "{{ series.previous.title }}", "document_id": document}
    response = await api.client.post(f"{PREFIX}/templates/preview", json=rule, headers=o)
    assert response.json()["error_reason"]["code"] == "template_unknown_value"


async def test_what_lekto_computed_and_what_a_template_sees_of_other_documents(
    api: Api,
) -> None:
    admin, owner = await api.admin(), await api.user()
    a, o = auth(admin), auth(owner)
    invoice = await post(api, "/document-types", {"name": "Rechnung"}, a)
    assert invoice["key"] == "rechnung"
    contact = await post(api, "/contacts", {"name": "Stadtwerke"}, a)
    gross = await number_field(api, "Brutto", a)
    double = await number_field(api, "Doppelt", a, template=DOUBLE)
    first = await upload(api, o, content=unique_pdf("first"))
    second = await upload(api, o, content=unique_pdf("second"))
    for document, day, value in ((first, "2026-10-01", "3"), (second, "2026-11-01", "4")):
        changed = await api.client.patch(
            f"{PREFIX}/documents/{document}",
            json={
                "contact_id": contact["id"],
                "document_type_id": invoice["id"],
                "document_date": day,
                "fields": {gross["id"]: value},
            },
            headers=o,
        )
        assert changed.status_code == 200, changed.text
    related = await api.client.post(
        f"{PREFIX}/documents/{second}/relations", json={"document_id": first}, headers=o
    )
    assert related.status_code in (200, 201), related.text
    title = (await api.client.get(f"{PREFIX}/documents/{first}", headers=o)).json()["title"]

    # The preview of a template field's template shows the document before and the related ones.
    body = {"template": DOUBLE, "purpose": "field", "document_id": second}
    shown = (await api.client.post(f"{PREFIX}/templates/preview", json=body, headers=o)).json()
    values = shown["values"]
    assert values["series.previous.title"] == title
    assert values["series.previous.field.brutto"] == "3"
    assert values["related.rechnung.title"] == title
    assert not [path for path in values if path.startswith("related_list")]

    # What Lekto computed, the newest first, with why.
    response = await api.client.get(f"{PREFIX}/fields/{double['id']}/computed", headers=o)
    assert response.status_code == 200, response.text
    latest = response.json()["latest"]
    assert [(item["document_id"], item["value"], item["cause"]) for item in latest] == [
        (second, "8.0", "change"),
        (first, "6.0", "change"),
    ]
    assert f"field:{gross['id']}" in latest[0]["changed"]
    assert (latest[0]["source"], latest[0]["empty"]) == (None, None)
    stranger = auth(await api.user())
    hidden = await api.client.get(f"{PREFIX}/fields/{double['id']}/computed", headers=stranger)
    assert hidden.json() == {"latest": []}
