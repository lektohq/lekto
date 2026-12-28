"""Edge cases: inactive uploaders, the executing admin among the members, spaces that cannot be
made, lost answers, big values, documents moved in Lekto."""

import asyncio
import json
from typing import Any

import pytest

from lekto_migration.config import public
from lekto_migration.fake_paperless import pdf
from tests.conftest import PDF, Setup
from tests.fake_lekto import ADMIN, personal_id


def add_document(setup: Setup, id: int, owner: int | None, **changes: Any) -> None:
    template = setup.archive.documents[2]
    setup.archive.documents.append(
        {
            **template,
            "id": id,
            "title": f"Extra {id}",
            "owner": owner,
            "original_file_name": f"extra-{id}.pdf",
            **changes,
        }
    )
    setup.archive.files[id] = pdf(id, PDF)


def titled(setup: Setup, title: str) -> dict[str, Any]:
    return next(d for d in setup.lekto.documents.values() if d["title"] == title)


def row(setup: Setup, command: str, id: int) -> dict[str, Any]:
    documents: list[dict[str, Any]] = setup.report(command)["documents"]
    return next(d for d in documents if d["id"] == id)


async def test_documents_of_an_inactive_user_are_taken_over_and_the_user_deactivated(
    setup: Setup,
) -> None:
    # "gone" (id 4) is inactive in Paperless and owns a document that erika may read.
    add_document(
        setup,
        30,
        4,
        permissions={"view": {"users": [2], "groups": []}, "change": {"users": [], "groups": []}},
    )
    assert await setup.migrate() == 0
    document = titled(setup, "Extra 30")
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    assert document["uploaded_by"] == gone["id"] and gone["active"] is False
    members = setup.lekto.spaces[document["space_id"]]["members"]
    assert {"user_id": gone["id"], "role": "edit"} in members
    # A second run wakes nobody up and writes nothing.
    writes = len(setup.lekto.writes())
    assert await setup.run("run") == 0
    assert len(setup.lekto.writes()) == writes
    assert await setup.run("check") == 0


async def test_a_run_that_failed_for_an_inactive_uploader_wakes_the_user_for_the_retry(
    setup: Setup,
) -> None:
    add_document(setup, 30, 4)
    setup.lekto.errors["extra-30.pdf"] = (422, 99)
    assert await setup.migrate() == 1
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    assert gone["active"] is False
    setup.lekto.errors.clear()
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["uploaded_by"] == gone["id"]
    assert gone["active"] is False


async def test_a_stopped_run_puts_the_users_it_woke_to_sleep_again(setup: Setup) -> None:
    """Inactive in Lekto as in Paperless, not active until the next whole run."""
    assert await setup.migrate() == 0
    for id in (30, 31):
        add_document(setup, id, 4)
    stop = asyncio.Event()
    setup.lekto.after_upload = lambda count: stop.set()
    assert await setup.run("run", stop=stop, concurrency=1) == 130
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    assert gone["active"] is False
    setup.lekto.after_upload = None
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 31")["uploaded_by"] == gone["id"] and gone["active"] is False


async def test_a_run_leaves_a_user_it_made_whom_an_admin_deleted_since(setup: Setup) -> None:
    assert await setup.migrate() == 0
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    setup.lekto.delete_user(gone["id"])
    add_document(setup, 30, 4)
    # Lekto refuses to wake the user: the run goes on, and their document fails.
    assert await setup.run("run") == 1
    assert gone["active"] is False
    assert any("cannot activate gone" in message for message in setup.messages)
    assert not any(d["title"] == "Extra 30" for d in setup.lekto.documents.values())


async def test_a_member_lekto_refuses_to_activate_holds_up_no_document_of_another(
    setup: Setup,
) -> None:
    assert await setup.migrate() == 0
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    johndoe = next(u for u in setup.lekto.users.values() if u["username"] == "johndoe")
    setup.lekto.delete_user(gone["id"])
    # johndoe's new document, which gone (made by the migration, deleted since) may change.
    add_document(
        setup,
        30,
        1,
        permissions={"view": {"users": [], "groups": []}, "change": {"users": [4], "groups": []}},
    )
    # Inactive like a user the migration deactivated: check plans gone as a member.
    assert await setup.run("check") == 0
    assert "gone: edit" in row(setup, "check", 30)["becomes"]["members"]
    # prepare learns it: gone is no member, and the plan goes on without them.
    assert await setup.run("prepare") == 0
    assert any("cannot activate gone to make them a member" in m for m in setup.messages)
    gone_action = next(
        a for a in setup.report("prepare")["actions"] if a["kind"] == "user" and a["name"] == "gone"
    )
    assert any("Lekto refuses to activate them" in note for note in gone_action["notes"])
    names = [s["name"] for s in setup.lekto.spaces.values()]
    assert "Geteilt: gone (bearbeiten), johndoe (bearbeiten)" not in names
    assert gone["active"] is False and gone["deleted_at"]
    setup.messages.clear()
    assert await setup.run("check") == 0
    assert row(setup, "check", 30)["becomes"]["space"] == "personal"
    assert await setup.run("run") == 0
    assert not any("cannot activate" in m for m in setup.messages)
    document = titled(setup, "Extra 30")
    assert document["uploaded_by"] == johndoe["id"]
    assert document["space_id"] == personal_id(johndoe["id"])


def assert_planned_into_the_personal_space(
    line: dict[str, Any], shared: str, owner: dict[str, Any]
) -> None:
    """`check` shows a migrated document the plan moves: its space now, and the one planned."""
    assert line["status"] == "differs"
    assert [(d["what"], d["action"]) for d in line["differences"]] == [("space", "update")]
    assert line["differences"][0]["lekto"] == shared
    assert line["differences"][0]["plan"] == personal_id(owner["id"])
    assert any("not an active user in Lekto: not a member" in note for note in line["notes"])


SHARED_WITH_GONE = {"view": {"users": [], "groups": []}, "change": {"users": [4], "groups": []}}
SHARED_WITH_BOB = {"view": {"users": [], "groups": []}, "change": {"users": [3], "groups": []}}


async def test_a_migrated_document_moves_out_of_the_space_of_a_member_deleted_since(
    setup: Setup,
) -> None:
    add_document(setup, 30, 1, permissions=SHARED_WITH_GONE)
    assert await setup.migrate() == 0
    johndoe = next(u for u in setup.lekto.users.values() if u["username"] == "johndoe")
    shared = titled(setup, "Extra 30")["space_id"]
    assert setup.lekto.spaces[shared]["name"] == "Geteilt: gone (bearbeiten), johndoe (bearbeiten)"
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    setup.lekto.delete_user(gone["id"])
    add_document(setup, 31, 1, permissions=SHARED_WITH_GONE)  # a run has to wake gone for it
    assert await setup.run("prepare") == 0
    # The run learns that Lekto refuses to wake gone; the migrated document stays for now.
    assert await setup.run("run") == 0
    assert any("gone: Lekto refuses to activate them" in m for m in setup.messages)
    assert titled(setup, "Extra 30")["space_id"] == shared
    # From now on the plan goes without gone: check shows the move, the next run does it.
    assert await setup.run("check") == 0
    assert_planned_into_the_personal_space(row(setup, "check", 30), shared, johndoe)
    assert titled(setup, "Extra 30")["space_id"] == shared  # check changes nothing
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["space_id"] == personal_id(johndoe["id"])
    assert shared in setup.lekto.spaces  # the old space stays, without a document
    assert not any(d["space_id"] == shared for d in setup.lekto.documents.values())


async def test_a_migrated_document_moves_out_of_the_space_of_a_member_deactivated_in_lekto(
    setup: Setup,
) -> None:
    bob = setup.lekto.add_user("bob")  # in Lekto before the migration: not the migration's own
    add_document(setup, 30, 1, permissions=SHARED_WITH_BOB)
    assert await setup.migrate() == 0
    johndoe = next(u for u in setup.lekto.users.values() if u["username"] == "johndoe")
    shared = titled(setup, "Extra 30")["space_id"]
    assert setup.lekto.spaces[shared]["name"] == "Geteilt: bob (bearbeiten), johndoe (bearbeiten)"
    setup.lekto.users[bob]["active"] = False  # an admin deactivates bob
    assert await setup.run("check") == 0
    assert_planned_into_the_personal_space(row(setup, "check", 30), shared, johndoe)
    assert titled(setup, "Extra 30")["space_id"] == shared  # check changes nothing
    assert await setup.run("prepare") == 0
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["space_id"] == personal_id(johndoe["id"])
    assert shared in setup.lekto.spaces
    assert not any(d["space_id"] == shared for d in setup.lekto.documents.values())


async def test_a_document_a_person_moved_stays_when_its_member_is_deactivated_in_lekto(
    setup: Setup,
) -> None:
    bob = setup.lekto.add_user("bob")
    add_document(setup, 30, 1, permissions=SHARED_WITH_BOB)
    assert await setup.migrate() == 0
    johndoe = next(u for u in setup.lekto.users.values() if u["username"] == "johndoe")
    document = titled(setup, "Extra 30")
    document["space_id"] = personal_id(ADMIN["id"])  # a person filed it elsewhere
    setup.lekto.users[bob]["active"] = False  # the plan now puts it in a personal space
    assert await setup.run("check") == 0
    differences = row(setup, "check", 30)["differences"]
    assert [(d["what"], d["action"]) for d in differences] == [("space", "kept")]
    assert differences[0]["lekto"] == personal_id(ADMIN["id"])
    assert differences[0]["plan"] == personal_id(johndoe["id"])
    assert await setup.run("prepare") == 0
    assert await setup.run("run") == 0
    assert document["space_id"] == personal_id(ADMIN["id"])


async def test_a_member_deleted_since_is_not_known_until_a_run_has_to_wake_them(
    setup: Setup,
) -> None:
    add_document(setup, 30, 1, permissions=SHARED_WITH_GONE)
    assert await setup.migrate() == 0
    shared = titled(setup, "Extra 30")["space_id"]
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    setup.lekto.delete_user(gone["id"])
    for _ in range(2):  # no new document needs gone, so nothing wakes them
        assert await setup.run("check") == 0
        assert row(setup, "check", 30)["status"] == "same"
        assert await setup.run("prepare") == 0
        assert await setup.run("run") == 0
        assert titled(setup, "Extra 30")["space_id"] == shared
    assert not any("refuses" in m for m in setup.messages)


async def test_an_uploader_lekto_refuses_to_activate_is_inactive_from_the_next_run_on(
    setup: Setup,
) -> None:
    assert await setup.migrate() == 0
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    setup.lekto.delete_user(gone["id"])
    add_document(setup, 30, 4)
    assert await setup.run("check") == 0
    assert row(setup, "check", 30)["becomes"]["uploaded_by"] == "gone"
    assert await setup.run("prepare") == 0
    # run learns it: gone's document fails this time, the others do not.
    assert await setup.run("run") == 1
    assert row(setup, "run", 30)["status"] == "failed"
    assert any("gone: Lekto refuses to activate them" in m for m in setup.messages)
    # From now on gone is inactive: the fallback uploads the document.
    assert await setup.run("check") == 0
    assert row(setup, "check", 30)["becomes"]["uploaded_by"] == "(you)"
    assert (
        "gone is not an active user in Lekto: the fallback uploads it"
        in (row(setup, "check", 30)["notes"])
    )
    assert await setup.run("prepare") == 0
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["uploaded_by"] == ADMIN["id"]
    assert gone["active"] is False


async def test_a_user_restored_and_activated_since_uploads_again(setup: Setup) -> None:
    assert await setup.migrate() == 0
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    setup.lekto.delete_user(gone["id"])
    add_document(setup, 30, 4)
    assert await setup.run("run") == 1
    setup.lekto.restore_user(gone["id"])
    gone["active"] = True  # an admin activates them
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["uploaded_by"] == gone["id"]
    # Deactivated at the end of the run, as one inactive in Paperless: woken for the next.
    assert gone["active"] is False
    add_document(setup, 31, 4)
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 31")["uploaded_by"] == gone["id"]


async def test_prepare_wakes_a_user_it_deactivated_to_make_them_a_member(setup: Setup) -> None:
    assert await setup.migrate() == 0
    gone = next(u for u in setup.lekto.users.values() if u["username"] == "gone")
    assert gone["active"] is False
    # johndoe's new document is one gone (deactivated in Paperless) may change: a new space.
    add_document(
        setup,
        30,
        1,
        permissions={"view": {"users": [], "groups": []}, "change": {"users": [4], "groups": []}},
    )
    assert await setup.run("prepare") == 0
    space = next(
        s
        for s in setup.lekto.spaces.values()
        if s["name"] == "Geteilt: gone (bearbeiten), johndoe (bearbeiten)"
    )
    assert {"user_id": gone["id"], "role": "edit"} in space["members"]
    assert gone["active"] is False  # deactivated again
    assert await setup.run("run") == 0
    assert titled(setup, "Extra 30")["space_id"] == space["id"]


async def test_a_share_with_the_executing_admin_makes_it_an_editor(setup: Setup) -> None:
    setup.archive.users.append(
        {
            "id": 5,
            "username": ADMIN["username"],
            "is_active": True,
            "is_superuser": True,
            "groups": [],
        }
    )
    # No owner: the executing admin uploads the document, and the permissions name the admin.
    add_document(
        setup,
        31,
        None,
        permissions={
            "view": {"users": [5, 3], "groups": []},
            "change": {"users": [], "groups": []},
        },
    )
    assert await setup.migrate() == 0
    document = titled(setup, "Extra 31")
    assert document["uploaded_by"] == ADMIN["id"]
    space = setup.lekto.spaces[document["space_id"]]
    bob = next(u["id"] for u in setup.lekto.users.values() if u["username"] == "bob")
    # The uploader edits the space; the admin's own read share does not lower that.
    assert sorted((m["user_id"], m["role"]) for m in space["members"]) == sorted(
        [(ADMIN["id"], "edit"), (bob, "read")]
    )


async def test_a_space_that_cannot_be_made_holds_the_run_back(setup: Setup) -> None:
    setup.lekto.refuse["POST /spaces"] = 422
    assert await setup.migrate() == 1  # prepare
    spaces = [a for a in setup.report("prepare")["actions"] if a["kind"] == "space"]
    assert [a["status"] for a in spaces] == ["failed", "failed"]
    assert await setup.run("run") == 2
    assert setup.lekto.documents == {}
    setup.lekto.refuse.clear()
    assert await setup.migrate() == 0
    assert len(setup.lekto.documents) == 8


async def test_a_lost_answer_after_creating_a_user_is_not_an_error(setup: Setup) -> None:
    setup.lekto.lose_answer = {"erika", "ACME Energy"}
    assert await setup.migrate() == 0
    names = [u["username"] for u in setup.lekto.users.values()]
    assert names.count("erika") == 1
    assert [c["name"] for c in setup.lekto.contacts.values()].count("ACME Energy") == 1


async def test_a_refusal_of_prepare_leaves_a_report_and_no_document(setup: Setup) -> None:
    setup.lekto.refuse["POST /users"] = 422
    assert await setup.migrate() == 1
    users = [a for a in setup.report("prepare")["actions"] if a["kind"] == "user"]
    assert {u["status"] for u in users if u["name"] != "root"} == {"failed"}
    assert await setup.run("run") == 2
    assert setup.lekto.documents == {}


async def test_a_huge_value_is_left_out_not_the_whole_document(setup: Setup) -> None:
    setup.archive.documents[0]["custom_fields"][1] = {"field": 2, "value": "x" * 60_000}
    assert await setup.migrate() == 0
    document = titled(setup, "Document 10")
    assert len(json.dumps(document["fields"])) < 45_000
    assert any("too large" in note for note in row(setup, "run", 10)["notes"])


async def test_what_paperless_has_beyond_documents_is_counted(setup: Setup) -> None:
    setup.archive.trash, setup.archive.mail_accounts = 3, 2
    assert await setup.run("plan") == 0
    counts = setup.report("plan")["source_counts"]
    assert (counts["trash"], counts["mail_accounts"], counts["saved_views"]) == (3, 2, 2)


async def test_further_versions_of_a_file_are_reported(setup: Setup) -> None:
    setup.archive.documents[0]["versions"] = [
        {"id": 10, "is_root": True, "checksum": "x"},
        {"id": 99, "is_root": False, "checksum": "y"},
    ]
    assert await setup.migrate() == 0
    assert any("further versions" in note for note in row(setup, "run", 10)["notes"])


async def test_a_document_a_person_moved_stays_where_it_is(setup: Setup) -> None:
    assert await setup.migrate() == 0
    document = titled(setup, "Document 12")  # erika's, in her personal space
    document["space_id"] = personal_id(ADMIN["id"])  # a rule or a person filed it elsewhere
    assert await setup.run("check") == 0
    differences = row(setup, "check", 12)["differences"]
    assert [(d["what"], d["action"]) for d in differences] == [("space", "kept")]
    assert await setup.run("run") == 0
    assert document["space_id"] == personal_id(ADMIN["id"])


async def test_a_duplicate_gets_its_lane_too(setup: Setup) -> None:
    assert await setup.migrate() == 0
    other = setup.directory / "other.sqlite"
    assert await setup.run("prepare", state=other) == 0
    assert await setup.run("run", state=other) == 0
    lanes = {d["lane"] for d in setup.report("run")["documents"] if d["status"] == "duplicate"}
    assert lanes == {"green"}


async def test_a_state_binds_only_the_addresses_given(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    """A check without Lekto reads a state another check or run made; a plan needs no state."""
    assert await setup.migrate() == 0
    capsys.readouterr()
    assert await setup.run("check", lekto_url=None, lekto_token=None) != 2
    other = setup.directory / "other-plan.yaml"
    assert await setup.run("plan", paperless_url="http://other-paperless", plan=other) == 0
    assert "belongs to another" not in capsys.readouterr().err


def test_addresses_lose_their_credentials() -> None:
    assert public("https://user:secret@host:8000/base?x=1") == "https://host:8000/base"
    assert public("http://localhost:8765") == "http://localhost:8765"
    assert public(None) is None


async def test_a_run_notes_that_a_document_was_repaired_since(setup: Setup) -> None:
    setup.lekto.lanes["scan-12.pdf"] = "red"
    assert await setup.migrate() == 0
    assert setup.report("run")["lanes"] == {"green": 7, "red": 1}
    document = titled(setup, "Document 12")
    document["_lane"] = "green"  # retried and fixed in Lekto
    assert await setup.run("run") == 0
    report = setup.report("run")
    assert report["lanes"] == {"green": 8}
    assert row(setup, "run", 12)["reason"] is None
