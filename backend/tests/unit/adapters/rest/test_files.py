"""A document's files over HTTP: size, SHA-256 and what they say about themselves.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import hashlib
import tempfile
from pathlib import Path

import pytest

from tests.api import auth
from tests.builders import SAMPLES
from tests.unit.adapters.rest.support import DOCUMENTS, FILENAME, Api, file_part, upload


async def test_the_original_and_the_archive_with_their_metadata(api: Api) -> None:
    owner = await api.user()
    url = f"{DOCUMENTS}/{await upload(api, auth(owner))}"

    response = await api.client.get(f"{url}/files", headers=auth(owner))
    assert response.status_code == 200, response.text
    files = response.json()
    sample = (SAMPLES / "scan.pdf").read_bytes()
    assert (files["original_filename"], files["media_type"]) == (FILENAME, "application/pdf")
    assert files["original"]["size"] == len(sample)
    assert files["original"]["sha256"] == hashlib.sha256(sample).hexdigest()
    assert files["original"]["metadata"]["format"] == "PDF"
    assert files["original"]["metadata"]["entries"] == [
        {"source": "info", "key": "Producer", "value": "fake-metadata 1"}
    ]
    archive = files["archive"]
    assert archive["size"] > 0
    assert len(archive["sha256"]) == 64
    assert files["added"] and files["modified"]


async def test_no_archive_before_the_text_is_recognised(api: Api) -> None:
    owner = await api.user()
    url = f"{DOCUMENTS}/{await upload(api, auth(owner), drain=False)}"
    files = (await api.client.get(f"{url}/files", headers=auth(owner))).json()
    assert files["archive"] is None
    assert files["original"]["metadata"]["pages"] == 1


async def test_files_need_read_access(api: Api) -> None:
    owner, other = await api.user(), await api.user()
    url = f"{DOCUMENTS}/{await upload(api, auth(owner))}"
    response = await api.client.get(f"{url}/files", headers=auth(other))
    assert response.status_code == 404


async def test_the_versions_of_the_original_and_the_file_of_one(api: Api) -> None:
    owner, other = await api.user(), await api.user()
    url = f"{DOCUMENTS}/{await upload(api, auth(owner))}"
    files = (await api.client.get(f"{url}/files", headers=auth(owner))).json()
    [version] = files["versions"]
    assert version["number"] == 1 and version["current"] is True
    assert (version["original_filename"], version["kind"]) == (FILENAME, "received")
    assert version["created_by"] == str(owner.id)
    response = await api.client.get(f"{url}/versions/1/original", headers=auth(owner))
    assert response.status_code == 200, response.text
    assert response.content == (SAMPLES / "scan.pdf").read_bytes()
    assert response.headers["content-disposition"].startswith("attachment")
    missing = await api.client.get(f"{url}/versions/2/original", headers=auth(owner))
    assert missing.status_code == 404
    assert missing.json()["reason"]["code"] == "version_not_found"
    hidden = await api.client.get(f"{url}/versions/1/original", headers=auth(other))
    assert hidden.status_code == 404


async def test_a_new_version_replaces_the_file_and_runs_anew(api: Api) -> None:
    owner, other = await api.user(), await api.user()
    url = f"{DOCUMENTS}/{await upload(api, auth(owner))}"
    pdf = b"%PDF-1.7 the better scan"
    response = await api.client.post(
        f"{url}/versions", files=file_part("better.pdf", pdf), headers=auth(owner)
    )
    assert response.status_code == 202, response.text
    assert response.json()["original_filename"] == "better.pdf"
    await api.drain()
    files = (await api.client.get(f"{url}/files", headers=auth(owner))).json()
    assert [(item["number"], item["kind"], item["current"]) for item in files["versions"]] == [
        (1, "received", False),
        (2, "replaced", True),
    ]
    again = await api.client.post(
        f"{url}/versions",
        files=file_part("again.pdf", (SAMPLES / "scan.pdf").read_bytes()),
        headers=auth(owner),
    )
    assert again.status_code == 409
    assert again.json()["reason"]["code"] == "duplicate_of_version"
    mail = b"From: a@example.org\r\nSubject: Hi\r\n\r\nHello\r\n"
    refused = await api.client.post(
        f"{url}/versions", files=file_part("m.eml", mail), headers=auth(owner)
    )
    assert refused.status_code == 415
    hidden = await api.client.post(
        f"{url}/versions", files=file_part("x.pdf", b"%PDF-1.7 x"), headers=auth(other)
    )
    assert hidden.status_code == 404


async def test_a_download_leaves_no_copy_whatever_its_range(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every download goes through a temporary copy; a broken or unsatisfiable `Range` (400,
    416) leaves it not on the disk."""
    owner = await api.user()
    id = await upload(api, auth(owner))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    statuses = []
    for value in ("bytes=999999999-", "bytes=abc", "bytes=0-9", None):
        headers = {**auth(owner), **({"range": value} if value else {})}
        response = await api.client.get(f"{DOCUMENTS}/{id}/original", headers=headers)
        statuses.append(response.status_code)
    assert statuses == [416, 400, 206, 200]
    assert list(tmp_path.glob("lekto-download-*")) == []
