"""Setting up intake folders and their rules: admins only, folders that keep apart, what a check
of the paths finds, the log of a folder and a rule's dry run.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
from datetime import timedelta
from pathlib import PurePosixPath

import pytest

from lekto.adapters.outbound.memory import fake_pdf
from lekto.adapters.outbound.memory.intake_folders import MemoryIntakeFolderRepository
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from lekto.core.domain.folder_intake import STABLE_AFTER, FolderOutcome
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRuleChanges,
)
from lekto.core.domain.intake import Decider, Fallback
from lekto.core.domain.intake_folders import AfterTaking, IntakeFolder, IntakeFolderChanges
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.ports.folder_files import FolderCheck
from lekto.core.services.intake_folders import IntakeFolderService, PathCheck, PathRole
from tests.builders import drain
from tests.unit.services.support import World

HOUR = timedelta(hours=1)


def _post(pattern: str = "**/post") -> Group[FolderCondition]:
    return Group(
        mode="all",
        items=(FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, pattern),),
    )


async def _admin(world: World) -> User:
    return await world.user(role=Role.ADMIN)


async def _folder(
    world: World, admin: User, name: str, path: str, **changes: object
) -> IntakeFolder:
    world.folder_files.make_folder(path)
    return await world.intake_folders.create(
        Actor(admin.id),
        name=name,
        path=path,
        changes=IntakeFolderChanges(**changes) if changes else None,  # type: ignore[arg-type]
    )


async def test_only_admins_set_up_folders(world: World) -> None:
    person = await world.user()
    with pytest.raises(PermissionDeniedError):
        await world.intake_folders.list_folders(Actor(person.id))
    with pytest.raises(PermissionDeniedError):
        await world.intake_folders.create(Actor(person.id), name="Scanner", path="/inbox")
    with pytest.raises(PermissionDeniedError):
        await world.folder_rules.list_rules(Actor(person.id))


async def test_folders_by_name_and_gone_with_their_rules(world: World) -> None:
    admin = await _admin(world)
    zeta = await _folder(world, admin, "zeta", "/inbox/zeta")
    alpha = await _folder(world, admin, "Ärzte", "/inbox/aerzte")
    rule = await world.folder_rules.create(
        Actor(admin.id), zeta.id, admin.id, FolderRuleChanges(name="Alles")
    )

    listed = await world.intake_folders.list_folders(Actor(admin.id))
    assert [item.name for item in listed] == ["Ärzte", "zeta"]
    assert await world.intake_folders.get(Actor(admin.id), alpha.id) == alpha

    await world.intake_folders.delete(Actor(admin.id), zeta.id)
    with pytest.raises(NotFoundError):
        await world.folder_rules.get(Actor(admin.id), rule.id)


@pytest.mark.parametrize(
    ("path", "changes", "clashing"),
    [
        ("/inbox", {}, "/inbox"),  # holds the folder
        ("/inbox/scanner/sub", {}, "/inbox/scanner/sub"),  # lies in it
        (
            "/inbox/post",
            {"after": AfterTaking.MOVE, "move_to": "/inbox/scanner/x"},
            "/inbox/scanner/x",
        ),
        ("/inbox/post", {"failed_to": "/inbox/scanner"}, "/inbox/scanner"),
    ],
)
async def test_folders_keep_apart(
    world: World, path: str, changes: dict[str, object], clashing: str
) -> None:
    admin = await _admin(world)
    await _folder(world, admin, "Scanner", "/inbox/scanner")
    with pytest.raises(ConflictError) as raised:
        await _folder(world, admin, "Other", path, **changes)
    assert raised.value.reason.code is ReasonCode.FOLDER_OVERLAPS
    assert raised.value.reason.params == {"path": clashing, "name": "Scanner"}


async def test_two_folders_set_up_at_once_do_not_both_overlap(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    listing = MemoryIntakeFolderRepository.list_all

    async def slowly(self: MemoryIntakeFolderRepository) -> list[IntakeFolder]:
        found = await listing(self)
        await asyncio.sleep(0.01)  # the other one checks meanwhile
        return found

    monkeypatch.setattr(MemoryIntakeFolderRepository, "list_all", slowly)
    admin = await _admin(world)
    folder = await _folder(world, admin, "Scanner", "/scans")

    made = await asyncio.gather(
        world.intake_folders.create(Actor(admin.id), name="Post", path="/inbox/post"),
        world.intake_folders.create(Actor(admin.id), name="Inbox", path="/inbox"),
        world.intake_folders.change(
            Actor(admin.id), folder.id, IntakeFolderChanges(failed_to="/inbox/post/failed")
        ),
        return_exceptions=True,
    )

    assert [isinstance(item, ConflictError) for item in made] == [False, True, True]


async def test_a_target_of_another_folder_in_this_one_clashes(world: World) -> None:
    admin = await _admin(world)
    await _folder(
        world, admin, "Scanner", "/inbox/scanner", after=AfterTaking.MOVE, move_to="/archive/done"
    )
    with pytest.raises(ConflictError):
        await _folder(world, admin, "Archive", "/archive")
    beside = await _folder(world, admin, "Post", "/inbox/post")  # its own targets lie in it
    changed = await world.intake_folders.change(
        Actor(admin.id), beside.id, IntakeFolderChanges(name="Briefe")
    )
    assert changed.name == "Briefe"  # no clash with itself


OWN = (PurePosixPath("/data/objects"), PurePosixPath("/data/lekto.db"))
"""Where Lekto keeps its stored files and its database, as the image sets them."""


@pytest.mark.parametrize(
    ("path", "changes", "overlapping"),
    [
        ("/data/objects", {}, ("/data/objects", "/data/objects")),
        ("/data/objects/ab", {}, ("/data/objects/ab", "/data/objects")),
        ("/data", {}, ("/data", "/data/objects")),  # reading it would take them
        (
            "/inbox",
            {"after": AfterTaking.MOVE, "move_to": "/data/objects/done"},
            ("/data/objects/done", "/data/objects"),
        ),
        ("/inbox", {"failed_to": "/data"}, ("/data", "/data/objects")),
        ("/inbox", {"failed_to": "/data/lekto.db"}, ("/data/lekto.db", "/data/lekto.db")),
    ],
)
async def test_a_folder_and_its_targets_keep_out_of_lektos_own_data(
    world: World,
    path: str,
    changes: dict[str, object],
    overlapping: tuple[str, str],
) -> None:
    admin = await _admin(world)
    service = IntakeFolderService(
        world.uow, world.clock, world.folder_files, world.patterns, own=OWN
    )
    with pytest.raises(ValidationError) as raised:
        await service.create(
            Actor(admin.id),
            name="Scanner",
            path=path,
            changes=IntakeFolderChanges(**changes) if changes else None,  # type: ignore[arg-type]
        )
    assert raised.value.reason.code is ReasonCode.FOLDER_OWN_DATA
    assert raised.value.reason.params == {"path": overlapping[0], "own": overlapping[1]}
    with pytest.raises(ValidationError):
        await service.check(Actor(admin.id), path=path, **changes)  # type: ignore[arg-type]

    beside = await service.create(Actor(admin.id), name="Scanner", path="/data/inbox")
    with pytest.raises(ValidationError):
        await service.change(
            Actor(admin.id),
            beside.id,
            IntakeFolderChanges(after=AfterTaking.MOVE, move_to="/data/objects/done"),
        )


async def test_the_fallback_person_must_be_active(world: World) -> None:
    admin, person = await _admin(world), await world.user()
    await world.users.update(Actor(admin.id), person.id, active=False)
    with pytest.raises(ValidationError):
        await _folder(
            world,
            admin,
            "Scanner",
            "/inbox",
            fallback=Fallback.EVERYTHING,
            fallback_user_id=person.id,
        )


async def test_a_check_finds_what_is_at_the_paths(world: World) -> None:
    admin = await _admin(world)
    files = world.folder_files
    files.write(PurePosixPath("/inbox/a.pdf"), b"a", modified_at=world.clock.now())
    files.make_folder("/inbox/sub")
    files.make_folder("/archive")
    files.unwritable.add(PurePosixPath("/archive"))

    found = await world.intake_folders.check(
        Actor(admin.id), path="/inbox/", after=AfterTaking.MOVE, move_to="/archive"
    )

    assert found == [
        PathCheck(PathRole.FOLDER, "/inbox", FolderCheck(True, True, True, files=1, folders=1)),
        PathCheck(PathRole.MOVE_TO, "/archive", FolderCheck(True, True, False)),
        PathCheck(PathRole.FAILED_TO, "/inbox/failed", FolderCheck(exists=False)),
    ]
    deleting = await world.intake_folders.check(Actor(admin.id), path="/inbox")
    assert [item.role for item in deleting] == [PathRole.FOLDER, PathRole.FAILED_TO]
    with pytest.raises(ValidationError):
        await world.intake_folders.check(Actor(admin.id), path="inbox")


async def test_a_check_names_a_clash_but_not_with_the_folder_itself(world: World) -> None:
    admin = await _admin(world)
    folder = await _folder(world, admin, "Scanner", "/inbox")
    with pytest.raises(ConflictError):
        await world.intake_folders.check(Actor(admin.id), path="/inbox/sub")
    found = await world.intake_folders.check(
        Actor(admin.id), path="/inbox/sub", folder_id=folder.id
    )
    assert found[0].found == FolderCheck(exists=False)


async def test_the_log_shows_files_their_documents_and_the_rule_that_waits(
    world: World,
) -> None:
    admin, person = await _admin(world), await world.user()
    folder = await _folder(world, admin, "Scanner", "/inbox", fallback=Fallback.NOTHING)
    service = world.folder_intake()
    for path in ("kunden/post/a.pdf", "archiv/b.pdf"):
        world.folder_files.write(
            PurePosixPath("/inbox", path), fake_pdf(1, path), modified_at=world.clock.now() - HOUR
        )
    await drain(service)
    world.clock.advance(STABLE_AFTER)
    await drain(service)
    rule = await world.folder_rules.create(
        Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="Post", conditions=_post())
    )
    off = await world.folder_rules.create(
        Actor(admin.id),
        folder.id,
        person.id,
        FolderRuleChanges(name="Aus", conditions=_post("archiv"), enabled=False),
    )

    summary = await world.intake_folders.file_summary(Actor(admin.id), folder.id)
    assert summary.counts == {FolderOutcome.NO_RULE: 2}
    assert [item.name for item in summary.rules] == ["Aus", "Post"]
    assert [(item.id, count) for item, count in summary.waiting] == [(rule.id, 1)]
    page = await world.intake_folders.files(Actor(admin.id), folder.id)
    assert page.total == 2
    assert {view.record.path: view.next_rule and view.next_rule.id for view in page.files} == {
        "kunden/post/a.pdf": rule.id,
        "archiv/b.pdf": None,  # the rule that would take it is off
    }
    assert off.enabled is False

    await drain(service)  # the rule takes its file
    page = await world.intake_folders.files(
        Actor(admin.id), folder.id, outcomes=[FolderOutcome.TAKEN]
    )
    (view,) = page.files
    assert view.record.rule_id == rule.id
    assert view.document is not None and view.document.id == view.record.document_id
    assert not view.hidden
    by_rule = await world.intake_folders.file_summary(Actor(admin.id), folder.id, rule=rule.id)
    assert by_rule.counts == {FolderOutcome.TAKEN: 1}


async def test_scanning_now_brings_the_run_forward(world: World) -> None:
    admin = await _admin(world)
    folder = await _folder(world, admin, "Scanner", "/inbox")
    service = world.folder_intake()
    await drain(service)
    assert await drain(service) == 0  # the next run waits for the interval

    await world.intake_folders.scan_now(Actor(admin.id), folder.id)

    assert await drain(service) == 1


async def test_a_rule_needs_an_active_person_and_a_space_they_file_into(world: World) -> None:
    admin, person, other = await _admin(world), await world.user(), await world.user()
    folder = await _folder(world, admin, "Scanner", "/inbox")
    theirs = await world.spaces.create(Actor(other.id), "Fremd")
    with pytest.raises(ValidationError):
        await world.folder_rules.create(
            Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="X", space_id=theirs.id)
        )
    await world.users.update(Actor(admin.id), person.id, active=False)
    with pytest.raises(ValidationError):
        await world.folder_rules.create(
            Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="X")
        )


async def test_deleting_what_a_rule_names_pauses_it_at_once(world: World) -> None:
    admin, person = await _admin(world), await world.user()
    leaving, gone = await world.user(), await world.user()
    folder = await _folder(world, admin, "Scanner", "/inbox")
    household = await world.spaces.create(
        Actor(admin.id), "Haushalt", members={person.id: SpaceRole.EDIT, admin.id: SpaceRole.EDIT}
    )
    for name, user, space in (
        ("Space", person, household.id),
        ("Inaktiv", leaving, None),
        ("Gelöscht", gone, None),
        ("Bleibt", person, None),
    ):
        await world.folder_rules.create(
            Actor(admin.id), folder.id, user.id, FolderRuleChanges(name=name, space_id=space)
        )
    await world.spaces.delete(Actor(admin.id), household.id)
    await world.users.update(Actor(admin.id), leaving.id, active=False)
    await world.users.delete_user(Actor(admin.id), gone.id)

    reasons = {
        rule.name: (rule.enabled, rule.disabled_reason and rule.disabled_reason.code)
        for rule in await world.folder_rules.list_rules(Actor(admin.id))
    }
    assert reasons == {
        "Space": (False, ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE),
        "Inaktiv": (False, ReasonCode.FOLDER_RULE_PERSON_GONE),
        "Gelöscht": (False, ReasonCode.FOLDER_RULE_PERSON_GONE),
        "Bleibt": (True, None),
    }


async def test_a_dry_run_shows_who_would_decide_each_file(world: World) -> None:
    admin, person = await _admin(world), await world.user()
    folder = await _folder(world, admin, "Scanner", "/inbox", fallback=Fallback.NOTHING)
    service = world.folder_intake()
    for path in ("kunden/post/a.pdf", "archiv/b.pdf", "c.pdf"):
        world.folder_files.write(
            PurePosixPath("/inbox", path), fake_pdf(1, path), modified_at=world.clock.now() - HOUR
        )
    await drain(service)
    world.clock.advance(STABLE_AFTER)
    await drain(service)
    archive = await world.folder_rules.create(
        Actor(admin.id),
        folder.id,
        person.id,
        FolderRuleChanges(name="Archiv", priority=9, conditions=_post("archiv"), enabled=False),
    )
    await world.folder_rules.change(Actor(admin.id), archive.id, FolderRuleChanges(enabled=True))
    await world.intake_folders.change(
        Actor(admin.id),
        folder.id,
        IntakeFolderChanges(enabled=False),  # no run takes them
    )

    found = await world.folder_rules.dry_run(
        Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="Post", conditions=_post())
    )

    assert {
        item.record.path: (item.matches, item.decider, item.rule, item.waiting) for item in found
    } == {
        "kunden/post/a.pdf": (True, Decider.RULE, None, True),
        "archiv/b.pdf": (False, Decider.OTHER, "Archiv", True),
        "c.pdf": (False, Decider.NOTHING, None, True),
    }
    await world.intake_folders.change(
        Actor(admin.id),
        folder.id,
        IntakeFolderChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
    )
    again = await world.folder_rules.dry_run(
        Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="Post", conditions=_post())
    )
    assert {item.record.path: item.decider for item in again}["c.pdf"] is Decider.FALLBACK
