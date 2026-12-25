"""`POST /documents/{id}/edit`: parts of the document's pages and of added files; the part that
replaces it is its next version, the others new documents, the document gone without one.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lekto.adapters.inbound.rest.schemas.editing import MAX_PICKS, PARTS, PARTS_LIMIT
from lekto.adapters.outbound.memory import fake_pdf
from lekto.adapters.outbound.pdfium import PdfiumPageRenderer
from lekto.adapters.outbound.pikepdf import PikepdfPageComposer
from lekto.core.domain.editing import MAX_PREVIEW_PAGES
from tests import builders
from tests.api import auth
from tests.pdfs import missing_page
from tests.unit.adapters.rest.support import DOCUMENTS, Api, api_with, file_part, upload


def form(parts: Any, *files: tuple[str, bytes], **fields: str) -> dict[str, Any]:
    """The multipart request: `parts` as JSON (text as it is), `files` as file parts, and other
    `fields` (`documents`, `target`, `originals`) as they are."""
    text = parts if isinstance(parts, str) else json.dumps(parts)
    return {
        "files": [
            ("parts", (None, text)),
            *((name, (None, value)) for name, value in fields.items()),
            *(("files", (name, content, "application/octet-stream")) for name, content in files),
        ],
    }


async def test_a_part_replaces_the_document_another_becomes_one(api: Api) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner))
    url = f"{DOCUMENTS}/{id}"
    parts = [
        {"pages": [{"page": 1}], "replaces": True},
        {"pages": [{"source": 1, "page": 1, "rotate": 90}]},
    ]
    response = await api.client.post(
        f"{url}/edit",
        **form(parts, ("forgotten.pdf", fake_pdf(1, "forgotten"))),
        headers=auth(owner),
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["deleted"] is False
    edited, new = body["documents"]
    assert edited["id"] == id and new["id"] != id
    assert new["original_filename"] == "Bill 2026 (2).pdf"
    await api.drain()
    files = (await api.client.get(f"{url}/files", headers=auth(owner))).json()
    assert [(item["kind"], item["detail"].get("added")) for item in files["versions"]] == [
        ("received", None),
        ("edited", ["forgotten.pdf"]),
    ]
    split = (await api.client.get(f"{DOCUMENTS}/{new['id']}/files", headers=auth(owner))).json()
    [first] = split["versions"]
    assert (first["kind"], first["detail"]["document"]) == ("split", id)
    assert first["origin"] == {"id": id, "title": edited["title"]}
    assert files["versions"][0]["origin"] is None


async def test_a_split_names_its_origin_by_its_title_now_if_readable(api: Api) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner))
    parts = [{"pages": [{"page": 1}], "replaces": True}, {"pages": [{"source": 1, "page": 1}]}]
    response = await api.client.post(
        f"{DOCUMENTS}/{id}/edit",
        **form(parts, ("more.pdf", fake_pdf(1, "more"))),
        headers=auth(owner),
    )
    new = response.json()["documents"][1]["id"]
    await api.drain()
    renamed = await api.client.patch(
        f"{DOCUMENTS}/{id}", json={"title": "Zeugenladung"}, headers=auth(owner)
    )
    assert renamed.status_code == 200, renamed.text
    files = (await api.client.get(f"{DOCUMENTS}/{new}/files", headers=auth(owner))).json()
    [first] = files["versions"]
    assert first["origin"] == {"id": id, "title": "Zeugenladung"}
    assert first["detail"]["title"] != "Zeugenladung"
    deleted = await api.client.delete(f"{DOCUMENTS}/{id}", headers=auth(owner))
    assert deleted.status_code == 204, deleted.text
    files = (await api.client.get(f"{DOCUMENTS}/{new}/files", headers=auth(owner))).json()
    assert files["versions"][0]["origin"] == {"id": id, "title": "Zeugenladung"}  # in the trash
    admin = await api.admin()
    purged = await api.client.delete(f"{DOCUMENTS}/trash/{id}", headers=auth(admin))
    assert purged.status_code == 204, purged.text
    files = (await api.client.get(f"{DOCUMENTS}/{new}/files", headers=auth(owner))).json()
    assert files["versions"][0]["origin"] is None


async def test_without_a_part_that_replaces_it_the_document_is_in_the_trash(api: Api) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner))
    parts = [{"pages": [{"page": 1}]}, {"pages": [{"source": 1, "page": 1}]}]
    response = await api.client.post(
        f"{DOCUMENTS}/{id}/edit",
        **form(parts, ("more.pdf", fake_pdf(1, "more"))),
        headers=auth(owner),
    )
    assert response.status_code == 202, response.text
    assert response.json()["deleted"] is True
    parts_made = [item["id"] for item in response.json()["documents"]]
    assert len(parts_made) == 2
    trashed = (await api.client.get(f"{DOCUMENTS}/{id}", headers=auth(owner))).json()["trash"]
    assert trashed["reason"] == "split"
    assert [part["id"] for part in trashed["split_into"]] == parts_made


async def test_documents_are_merged_into_the_target(api: Api) -> None:
    owner = await api.user()
    stack = await upload(api, auth(owner))
    scan = await upload(api, auth(owner), content=fake_pdf(2, "scan"), filename="scan_0412.pdf")
    url = f"{DOCUMENTS}/{stack}/edit"
    merge = [{"pages": [{"page": 1}, {"source": 1, "page": 1}], "replaces": True}]
    for fields in ({"documents": "[1]"}, {"documents": json.dumps([scan]), "target": "nope"}):
        refused = await api.client.post(url, **form(merge, **fields), headers=auth(owner))
        assert refused.status_code == 422, refused.text
    alone = [{"pages": [{"page": 1}]}, {"pages": [{"source": 1, "page": 1}]}]
    response = await api.client.post(
        url, **form(alone, documents=json.dumps([scan])), headers=auth(owner)
    )
    assert response.status_code == 422  # a merge needs a part that continues the target
    response = await api.client.post(
        url, **form(merge, documents=json.dumps([scan]), target=scan), headers=auth(owner)
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["deleted"], body["merged"]) == (False, [stack])
    [target] = body["documents"]
    assert target["id"] == scan
    trashed = (await api.client.get(f"{DOCUMENTS}/{stack}", headers=auth(owner))).json()["trash"]
    assert (trashed["reason"], trashed["merged_into"]["id"]) == ("merged", scan)
    await api.drain()
    files = (await api.client.get(f"{DOCUMENTS}/{scan}/files", headers=auth(owner))).json()
    kinds = [(item["number"], item["kind"]) for item in files["versions"]]
    assert kinds == [(1, "received"), (2, "received"), (3, "merged")]
    assert files["versions"][1]["detail"]["moved"]["document"] == stack


async def test_parts_chosen_from_an_earlier_file_are_refused(api: Api) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner), content=fake_pdf(2, "read"))
    url = f"{DOCUMENTS}/{id}"
    read = (await api.client.get(url, headers=auth(owner))).json()
    version = await api.client.post(
        f"{url}/versions",
        files=file_part("again.pdf", fake_pdf(2, "scanned again")),
        headers=auth(owner),
    )
    assert version.status_code == 202, version.text
    await api.drain()
    parts = [{"pages": [{"page": 2}], "replaces": True}]
    refused = await api.client.post(
        f"{url}/edit",
        **form(parts, originals=json.dumps({id: read["sha256"]})),
        headers=auth(owner),
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["reason"]["code"] == "pages_changed_meanwhile"
    for wrong in ("[]", json.dumps({id: "abc"}), json.dumps({"nope": read["sha256"]})):
        response = await api.client.post(
            f"{url}/edit", **form(parts, originals=wrong), headers=auth(owner)
        )
        assert response.status_code == 422, response.text
        assert response.json()["errors"][0]["field"].startswith("originals"), response.text
    now = (await api.client.get(url, headers=auth(owner))).json()["sha256"]
    taken = await api.client.post(
        f"{url}/edit", **form(parts, originals=json.dumps({id: now})), headers=auth(owner)
    )
    assert taken.status_code == 202, taken.text


async def test_parts_that_do_not_fit_are_refused(api: Api) -> None:
    owner, stranger = await api.user(), await api.user()
    busy = await upload(api, auth(owner), drain=False)
    url = f"{DOCUMENTS}/{busy}/edit"
    turned = [{"pages": [{"page": 1, "rotate": 90}], "replaces": True}]
    processed = await api.client.post(url, **form(turned), headers=auth(owner))
    assert processed.status_code == 409
    assert processed.json()["reason"]["code"] == "being_processed"
    await api.drain()
    cases: list[tuple[Any, int]] = [
        ("not json", 422),
        ([{"pages": [{"page": 1, "rotate": 45}]}], 422),
        ([{"pages": []}], 422),
        ([{"pages": [{"page": 1}], "replaces": True}], 422),  # nothing changed
        ([{"pages": [{"page": 1}]}, {"pages": [{"page": 1}]}], 422),  # a page twice
        ([{"pages": [{"page": 2}]}], 422),  # a page it does not have
    ]
    for parts, status in cases:
        response = await api.client.post(url, **form(parts), headers=auth(owner))
        assert response.status_code == status, (parts, response.text)
    missing = await api.client.post(
        url, files=[("files", ("a.pdf", b"%PDF", "x"))], headers=auth(owner)
    )
    assert missing.status_code == 422
    [error] = missing.json()["errors"]
    assert (error["field"], error["reason"]["code"]) == ("parts", "input_missing")
    mail = b"From: a@example.org\r\nSubject: Hi\r\n\r\nHello\r\n"
    added = [{"pages": [{"page": 1}, {"source": 1, "page": 1}], "replaces": True}]
    refused = await api.client.post(url, **form(added, ("m.eml", mail)), headers=auth(owner))
    assert refused.status_code == 415
    hidden = await api.client.post(url, **form(turned), headers=auth(stranger))
    assert hidden.status_code == 404


def test_the_bounds_of_the_parts_refuse_nothing_their_bytes_let_through() -> None:
    """More parts, or more pages in a part, than `MAX_PICKS` take more than `PARTS_LIMIT`
    bytes even as short as they can be written; the bounds themselves hold."""
    page = {"page": 1}
    smallest = json.dumps([{"pages": [page]}] * (MAX_PICKS + 1), separators=(",", ":"))
    assert len(smallest.encode()) > PARTS_LIMIT
    longest = json.dumps([{"pages": [page] * (MAX_PICKS + 1)}], separators=(",", ":"))
    assert len(longest.encode()) > PARTS_LIMIT
    with pytest.raises(ValidationError):
        PARTS.validate_json(smallest)
    with pytest.raises(ValidationError):
        PARTS.validate_json(longest)
    PARTS.validate_json(json.dumps([{"pages": [page] * MAX_PICKS}] * 2))


@pytest.mark.parametrize("field", ["parts", "documents"])
async def test_a_field_of_json_may_have_more_bytes_than_a_short_one(api: Api, field: str) -> None:
    owner = await api.user()
    id = await upload(api, auth(owner))
    fields = {"parts": '[{"pages":[{"page":1,"rotate":90}],"replaces":true}]', "documents": "[]"}
    url = f"{DOCUMENTS}/{id}/edit"
    for size, status in ((PARTS_LIMIT + 1, 400), (PARTS_LIMIT, 202)):
        sent = form(**{**fields, field: fields[field].ljust(size)})
        response = await api.client.post(url, **sent, headers=auth(owner))
        assert response.status_code == status, response.text


async def test_the_pages_of_a_file_to_add_are_shown_not_stored(api: Api) -> None:
    owner, stranger = await api.user(), await api.user()
    id = await upload(api, auth(owner))
    url = f"{DOCUMENTS}/{id}/edit/pages"
    before = api.container.object_store.keys()  # type: ignore[attr-defined]
    response = await api.client.post(
        url, files=file_part("more.pdf", fake_pdf(1, "more")), headers=auth(owner)
    )
    assert response.status_code == 200, response.text
    [page] = response.json()["pages"]
    assert page.startswith("data:image/webp;base64,")
    assert api.container.object_store.keys() == before  # type: ignore[attr-defined]
    mail = b"From: a@example.org\r\nSubject: Hi\r\n\r\nHello\r\n"
    refused = await api.client.post(url, files=file_part("m.eml", mail), headers=auth(owner))
    assert refused.status_code == 415
    hidden = await api.client.post(
        url, files=file_part("more.pdf", fake_pdf(1, "more")), headers=auth(stranger)
    )
    assert hidden.status_code == 404


async def test_the_pages_of_a_longer_file_are_not_shown(api: Api) -> None:
    """Up to `MAX_PREVIEW_PAGES`: a file of more pages is refused."""
    owner = await api.user()
    id = await upload(api, auth(owner))
    url = f"{DOCUMENTS}/{id}/edit/pages"
    longest = fake_pdf(MAX_PREVIEW_PAGES, "longest")
    shown = await api.client.post(url, files=file_part("a.pdf", longest), headers=auth(owner))
    assert shown.status_code == 200, shown.text
    longer = fake_pdf(MAX_PREVIEW_PAGES + 1, "longer")
    refused = await api.client.post(url, files=file_part("b.pdf", longer), headers=auth(owner))
    assert refused.status_code == 422
    reason = refused.json()["reason"]
    assert (reason["code"], reason["params"]) == (
        "preview_too_many_pages",
        {"pages": MAX_PREVIEW_PAGES + 1, "max": MAX_PREVIEW_PAGES},
    )


async def test_a_file_whose_pages_cannot_be_read_is_refused_saying_why(tmp_path: Path) -> None:
    """With the adapters that read files: their error (as the worker's nodes have it) is the
    request's, 422 with its reason, not 500."""
    adapters = {"composer": PikepdfPageComposer(), "pages": PdfiumPageRenderer()}
    async with api_with(adapters=adapters) as api:
        client = api.client
        owner = await api.user()
        text = (builders.SAMPLES / "text.pdf").read_bytes()
        id = await upload(api, auth(owner), content=text)
        damaged = (builders.SAMPLES / "damaged.pdf").read_bytes()
        missing = missing_page(tmp_path / "missing.pdf").read_bytes()  # PDFium fails page 2
        url = f"{DOCUMENTS}/{id}/edit"
        parts = [{"pages": [{"page": 1}, {"source": 1, "page": 1}], "replaces": True}]
        answers = [
            await client.post(
                f"{url}/pages", files=file_part("d.pdf", damaged), headers=auth(owner)
            ),
            await client.post(
                f"{url}/pages", files=file_part("m.pdf", missing), headers=auth(owner)
            ),
            await client.post(url, **form(parts, ("d.pdf", damaged)), headers=auth(owner)),
        ]
        for answer in answers:
            assert answer.status_code == 422, answer.text
            assert answer.json()["reason"]["code"].startswith("pdf_unreadable")
        assert "page 2: Failed to load page" in answers[1].json()["detail"]
