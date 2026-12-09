"""`/intake-folders` and `/folder-rules`: admins set up the folders Lekto reads files from and
the rules that decide what a file brings in; a document shows the file it came from."""

from datetime import timedelta
from pathlib import PurePosixPath
from typing import Any

from lekto.adapters.inbound.rest import PREFIX
from lekto.adapters.outbound.memory import MemoryFolderFiles, fake_pdf
from lekto.core.domain.folder_intake import STABLE_AFTER
from tests.api import auth
from tests.builders import drain
from tests.unit.adapters.rest.support import Api, post

INBOX = PurePosixPath("/inbox")
BODY = {"name": "Scanner", "path": str(INBOX)}


def _files(api: Api) -> MemoryFolderFiles:
    files = api.container.folder_files
    assert isinstance(files, MemoryFolderFiles)
    return files


def _drop(api: Api, path: str) -> None:
    _files(api).write(
        INBOX / path, fake_pdf(1, path), modified_at=api.clock.now() - timedelta(hours=1)
    )


async def _read(api: Api) -> None:
    """Two runs `STABLE_AFTER` apart: the files seen at the first are taken at the second."""
    await drain(api.services.folder_intake)
    api.clock.advance(STABLE_AFTER)
    await drain(api.services.folder_intake)


async def _check(api: Api, admin: Any, body: dict[str, Any]) -> Any:
    answer = await api.client.post(f"{PREFIX}/intake-folders/check", json=body, headers=auth(admin))
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_a_folder_is_checked_created_changed_and_deleted(api: Api) -> None:
    admin = await api.admin()
    _files(api).make_folder(INBOX / "kunden")
    _drop(api, "scan.pdf")
    checked = await _check(api, admin, {"path": "/inbox/", "after": "move"})
    assert checked == [
        {
            "role": "folder",
            "path": "/inbox",
            "exists": True,
            "readable": True,
            "writable": True,
            "files": 1,
            "folders": 1,
        },
        {
            "role": "move_to",
            "path": "/inbox/done",
            "exists": False,
            "readable": False,
            "writable": False,
            "files": 0,
            "folders": 0,
        },
        {
            "role": "failed_to",
            "path": "/inbox/failed",
            "exists": False,
            "readable": False,
            "writable": False,
            "files": 0,
            "folders": 0,
        },
    ]
    created = await post(api, "/intake-folders", BODY, auth(admin))
    assert (created["path"], created["recursive"], created["interval_minutes"]) == (
        "/inbox",
        True,
        1,
    )
    assert (created["fallback"], created["after"], created["move_to"], created["failed_to"]) == (
        "nothing",
        "delete",
        "done",
        "failed",
    )
    assert created["status"] == {
        "last_attempt_at": None,
        "last_success_at": None,
        "error": None,
        "files": 0,
        "documents": 0,
        "file_failed_at": None,
        "file_failed": None,
    }
    url = f"{PREFIX}/intake-folders/{created['id']}"
    changed = await api.client.patch(
        url,
        json={"after": "move", "move_to": "/archive/scans", "interval_minutes": 15},
        headers=auth(admin),
    )
    assert changed.status_code == 200, changed.text
    assert (changed.json()["move_to"], changed.json()["interval_minutes"]) == (
        "/archive/scans",
        15,
    )
    wrong = await api.client.patch(url, json={"fallback": "everything"}, headers=auth(admin))
    assert wrong.status_code == 422  # for whom?
    above = await api.client.patch(url, json={"failed_to": "/"}, headers=auth(admin))
    assert above.status_code == 422

    clash = await api.client.post(
        f"{PREFIX}/intake-folders", json={"name": "Archiv", "path": "/archive"}, headers=auth(admin)
    )
    assert clash.status_code == 409  # the first moves its files there
    assert clash.json()["reason"]["code"] == "folder_overlaps"
    again = await api.client.post(
        f"{PREFIX}/intake-folders", json={"name": "SCANNER", "path": "/other"}, headers=auth(admin)
    )
    assert again.status_code == 409
    itself = await _check(api, admin, {"path": "/inbox", "folder_id": created["id"]})
    assert [item["role"] for item in itself] == ["folder", "failed_to"]

    listed = (await api.client.get(f"{PREFIX}/intake-folders", headers=auth(admin))).json()
    assert [item["name"] for item in listed] == ["Scanner"]
    assert (await api.client.delete(url, headers=auth(admin))).status_code == 204
    assert (await api.client.get(url, headers=auth(admin))).status_code == 404


async def test_only_admins(api: Api) -> None:
    user = await api.user()
    for method, path, body in (
        ("GET", "/intake-folders", None),
        ("POST", "/intake-folders", BODY),
        ("POST", "/intake-folders/check", {"path": "/inbox"}),
        ("GET", "/folder-rules", None),
    ):
        answer = await api.client.request(method, f"{PREFIX}{path}", json=body, headers=auth(user))
        assert answer.status_code == 403, path


async def test_the_files_of_a_folder_its_rules_and_the_origin_of_a_document(api: Api) -> None:
    """A file no rule takes waits; a rule switched on takes it at the next run, which comes at
    once. The log names the rule, the document shows the file it came from."""
    admin, user = await api.admin(), await api.user()
    folder = await post(api, "/intake-folders", BODY, auth(admin))
    _drop(api, "kunden/post/brief.pdf")
    _drop(api, "scan.pdf")
    await _read(api)
    url = f"{PREFIX}/intake-folders/{folder['id']}/files"
    page = (await api.client.get(url, headers=auth(admin))).json()
    assert (page["total"], page["next_offset"]) == (2, None)
    assert {item["path"]: item["outcome"] for item in page["items"]} == {
        "kunden/post/brief.pdf": "no_rule",
        "scan.pdf": "no_rule",
    }
    assert all(item["waiting"] and item["next_rule"] is None for item in page["items"])

    body = {
        "folder_id": folder["id"],
        "name": "Post",
        "conditions": {"all": [{"field": "subfolder", "op": "matches", "value": "**/post"}]},
        "user_id": str(admin.id),
        "enabled": False,
    }
    rule = await post(api, "/folder-rules", body, auth(admin))
    assert rule["conditions"] == {
        "all": [{"field": "subfolder", "op": "matches", "value": "**/post"}],
        "not": False,
    }
    dry = await api.client.post(
        f"{PREFIX}/folder-rules/dry-run",
        json={**body, "rule_id": rule["id"]},
        headers=auth(admin),
    )
    assert dry.status_code == 200, dry.text
    assert {item["filename"]: (item["matches"], item["decider"]) for item in dry.json()} == {
        "brief.pdf": (True, "rule"),
        "scan.pdf": (False, "nothing"),
    }
    api.clock.advance(timedelta(minutes=5))
    switched = await api.client.patch(
        f"{PREFIX}/folder-rules/{rule['id']}", json={"enabled": True}, headers=auth(admin)
    )
    assert switched.status_code == 200, switched.text
    summary = (await api.client.get(f"{url}/summary", headers=auth(admin))).json()
    assert summary["counts"] == {"no_rule": 2}
    assert [(item["rule"]["name"], item["files"]) for item in summary["waiting"]] == [("Post", 1)]
    assert [item["name"] for item in summary["rules"]] == ["Post"]

    await drain(api.services.folder_intake)  # switching it on brought the run forward
    taken = (await api.client.get(url, params={"outcome": "taken"}, headers=auth(admin))).json()
    (item,) = taken["items"]
    assert (item["filename"], item["rule"], item["rule_id"], item["after"]) == (
        "brief.pdf",
        "Post",
        rule["id"],
        "deleted",
    )
    assert item["later"] and item["document"] is not None and not item["document_hidden"]
    by_rule = await api.client.get(url, params={"rule_id": rule["id"]}, headers=auth(admin))
    assert by_rule.json()["total"] == 1

    document_id = item["document"]["id"]
    origin = await api.client.get(f"{PREFIX}/documents/{document_id}/origin", headers=auth(admin))
    assert origin.status_code == 200, origin.text
    assert origin.json()["mail"] is None
    assert origin.json()["folder"] == {
        "folder": "Scanner",
        "rule": "Post",
        "path": "kunden/post/brief.pdf",
        "subfolder": "kunden/post",
        "filename": "brief.pdf",
        "read_at": origin.json()["folder"]["read_at"],
    }
    hidden = await api.client.get(f"{PREFIX}/documents/{document_id}/origin", headers=auth(user))
    assert hidden.status_code == 404

    scan = f"{PREFIX}/intake-folders/{folder['id']}/scan"
    assert (await api.client.post(scan, headers=auth(user))).status_code == 403
    assert (await api.client.post(scan, headers=auth(admin))).status_code == 202
    await api.client.patch(
        f"{PREFIX}/intake-folders/{folder['id']}", json={"enabled": False}, headers=auth(admin)
    )
    assert (await api.client.post(scan, headers=auth(admin))).status_code == 422
    rule_url = f"{PREFIX}/folder-rules/{rule['id']}"
    assert (await api.client.delete(rule_url, headers=auth(admin))).status_code == 204


async def test_a_folder_rule_is_checked(api: Api) -> None:
    admin = await api.admin()
    folder = await post(api, "/intake-folders", BODY, auth(admin))
    body = {"folder_id": folder["id"], "name": "Alles", "user_id": str(admin.id)}
    wrong: list[dict[str, Any]] = [
        {"conditions": {"all": [{"field": "subfolder", "op": "matches", "value": "../x"}]}},
        {"conditions": {"all": [{"field": "file_type", "op": "contains", "value": "pdf"}]}},
        {"conditions": {"all": [{"field": "file_type", "op": "is", "value": "word"}]}},
        {"user_id": "01a1a7fc-7013-741e-ae72-58401e634e5d"},
    ]
    for extra in wrong:
        answer = await api.client.post(
            f"{PREFIX}/folder-rules", json={**body, **extra}, headers=auth(admin)
        )
        assert answer.status_code == 422, extra
    created = await post(api, "/folder-rules", body, auth(admin))
    assert (created["conditions"], created["space_id"], created["priority"]) == (None, None, 100)
    listed = (await api.client.get(f"{PREFIX}/folder-rules", headers=auth(admin))).json()
    assert [item["name"] for item in listed] == ["Alles"]
