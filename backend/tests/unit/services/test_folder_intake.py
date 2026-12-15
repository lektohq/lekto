"""Reading intake folders: a job per folder, files taken once they stand still, what each brings
in by the folder rules and the fallback, where the file goes after, and what shows at the folder.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

from datetime import timedelta
from pathlib import PurePosixPath
from typing import Any

import pytest

from lekto.adapters.outbound.memory import fake_pdf
from lekto.core.domain.condition_tree import Group
from lekto.core.domain.dates import UTC_ZONE
from lekto.core.domain.documents import Channel
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.events import IntakeFolderScanned
from lekto.core.domain.folder_intake import (
    STABLE_AFTER,
    FileAfter,
    FileType,
    FolderOutcome,
    FolderRecord,
)
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRuleChanges,
)
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import AfterTaking, IntakeFolder, IntakeFolderChanges
from lekto.core.domain.jobs import JobState
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import Condition, ConditionField, Operator, RuleScope
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.text_match import path_regex
from lekto.core.domain.users import Role, User
from lekto.core.services import folder_intake as intake_module
from lekto.core.services._push_queue import PUSH_JOB, queue_push
from lekto.core.services.folder_intake import SCAN_JOB, FolderIntakeService
from lekto.core.services.rules.management import RuleService
from lekto.core.services.rules.nodes import ApplyRulesNode
from tests.builders import TEMPLATES, drain
from tests.unit.services.rules_support import ZONE, FakeMatcher, add_tags, all_of, definition
from tests.unit.services.support import World

INBOX = PurePosixPath("/inbox")
HOUR = timedelta(hours=1)


async def _setup(
    world: World, *, everything: bool = True, **changes: Any
) -> tuple[User, User, IntakeFolder]:
    admin, person = await world.user(role=Role.ADMIN), await world.user()
    world.folder_files.make_folder(INBOX)
    folder = await world.intake_folders.create(
        Actor(admin.id),
        name="Scanner",
        path=str(INBOX),
        changes=IntakeFolderChanges(
            fallback=Fallback.EVERYTHING if everything else Fallback.NOTHING,
            fallback_user_id=person.id if everything else None,
            **changes,
        ),
    )
    return admin, person, folder


def _drop(world: World, path: str, data: bytes | None = None) -> PurePosixPath:
    file = INBOX / path
    world.folder_files.write(
        file, fake_pdf(1, path) if data is None else data, modified_at=world.clock.now() - HOUR
    )
    return file


async def _read(world: World, service: FolderIntakeService, runs: int = 2) -> None:
    """Runs of the folder `STABLE_AFTER` apart: a file seen at the first stands still at the
    second."""
    for number in range(runs):
        if number:
            world.clock.advance(STABLE_AFTER)
        await drain(service)


async def _records(world: World, folder: IntakeFolder) -> dict[str, FolderRecord]:
    async with world.uow() as uow:
        return {record.path: record for record in await uow.folder_records.page(folder.id)}


def _pushes(world: World) -> list[Any]:
    return [job for job in world.database.jobs.values() if job.kind == PUSH_JOB]


async def _planned(world: World) -> list[Any]:
    async with world.uow() as uow:
        return await uow.jobs.find(
            now=world.clock.now(), states=[JobState.PLANNED], kind=SCAN_JOB, limit=5
        )


async def test_a_file_that_stands_still_becomes_a_document_and_is_deleted(world: World) -> None:
    _, person, folder = await _setup(world)
    service = world.folder_intake()
    file = _drop(world, "scan.pdf")

    await drain(service)
    assert await world.visible(person.id) == []  # seen once: not yet
    (job,) = await _planned(world)
    assert job.run_at == world.clock.now() + STABLE_AFTER  # looked at again soon

    world.clock.advance(STABLE_AFTER)
    await drain(service)

    (document,) = await world.visible(person.id)
    assert document.channel is Channel.FOLDER
    assert document.original_filename == "scan.pdf"
    assert world.folder_files.read(file) is None
    record = (await _records(world, folder))["scan.pdf"]
    assert record.outcome is FolderOutcome.TAKEN
    assert record.document_id == document.id
    assert record.file_type is FileType.PDF
    assert record.after is FileAfter.DELETED
    assert record.rule is None  # the fallback
    async with world.uow() as uow:
        origin = await uow.folder_origins.find(document.id)
        stored = await uow.intake_folders.get(folder.id)
    assert origin is not None
    assert (origin.folder, origin.path, origin.record_id) == ("Scanner", "scan.pdf", record.id)
    assert (stored.status.files, stored.status.documents) == (1, 1)
    assert stored.status.error is None
    assert stored.status.last_success_at is not None
    (job,) = await _planned(world)
    assert job.run_at == world.clock.now() + folder.interval
    scanned = [event for event in world.events() if isinstance(event, IntakeFolderScanned)]
    assert [event.files for event in scanned] == [0, 1]
    assert await service.origin(Actor(person.id), document.id) == origin


async def test_a_file_still_changing_waits(world: World) -> None:
    _, person, _ = await _setup(world)
    service = world.folder_intake()
    _drop(world, "scan.pdf", b"%PDF-1.7 part")
    await drain(service)
    world.clock.advance(STABLE_AFTER)
    _drop(world, "scan.pdf", b"%PDF-1.7 part and more")  # still being written
    await drain(service)
    assert await world.visible(person.id) == []

    world.clock.advance(STABLE_AFTER)
    await drain(service)
    assert len(await world.visible(person.id)) == 1


async def test_a_taken_file_moves_to_the_target_with_its_subfolder(world: World) -> None:
    _, person, folder = await _setup(world, after=AfterTaking.MOVE)
    service = world.folder_intake()
    _drop(world, "kunden/a/brief.pdf")
    _drop(world, "done/old.pdf")  # the target lies in the folder: not read

    await _read(world, service)

    assert len(await world.visible(person.id)) == 1
    assert world.folder_files.read(INBOX / "done/kunden/a/brief.pdf") is not None
    assert world.folder_files.read(INBOX / "kunden/a/brief.pdf") is None
    records = await _records(world, folder)
    assert set(records) == {"kunden/a/brief.pdf"}
    assert records["kunden/a/brief.pdf"].after is FileAfter.MOVED
    assert records["kunden/a/brief.pdf"].moved_to == "done/kunden/a/brief.pdf"


async def test_a_file_no_rule_takes_waits_until_one_does(world: World) -> None:
    admin, person, folder = await _setup(world, everything=False)
    service = world.folder_intake()
    post = _drop(world, "kunden/a/post/brief.pdf")
    other = _drop(world, "archiv/2026/brief.pdf")

    await _read(world, service)

    records = await _records(world, folder)
    assert {path: item.outcome for path, item in records.items()} == {
        "kunden/a/post/brief.pdf": FolderOutcome.NO_RULE,
        "archiv/2026/brief.pdf": FolderOutcome.NO_RULE,
    }
    assert world.folder_files.read(post) is not None  # it stays

    world.clock.advance(timedelta(minutes=5))
    space = await world.spaces.create(Actor(person.id), name="Post")
    rule = await world.folder_rules.create(
        Actor(admin.id),
        folder.id,
        person.id,
        FolderRuleChanges(
            name="Post",
            conditions=Group(
                mode="all",
                items=(FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post"),),
            ),
            space_id=space.id,
        ),
    )
    await drain(service)  # a rule switched on: the run comes at once

    (document,) = await world.visible(person.id)
    assert document.space_id == space.id
    records = await _records(world, folder)
    taken = records["kunden/a/post/brief.pdf"]
    assert (taken.outcome, taken.rule, taken.rule_id) == (FolderOutcome.TAKEN, "Post", rule.id)
    assert taken.decided_at is not None and taken.decided_at > taken.read_at
    assert world.folder_files.read(post) is None
    assert records["archiv/2026/brief.pdf"].waiting
    assert world.folder_files.read(other) is not None


async def test_a_pattern_runs_through_the_pattern_matcher_and_out_of_time_matches_not(
    world: World,
) -> None:
    matcher = FakeMatcher()
    matcher.slow.add(path_regex("**/archiv"))
    world.patterns = matcher
    admin, person, folder = await _setup(world, everything=False)
    for name, pattern in (("Archiv", "**/archiv"), ("Post", "**/post")):
        await world.folder_rules.create(
            Actor(admin.id),
            folder.id,
            person.id,
            FolderRuleChanges(
                name=name,
                conditions=Group(
                    mode="all",
                    items=(
                        FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, pattern),
                    ),
                ),
            ),
        )
    _drop(world, "kunden/a/post/brief.pdf")
    _drop(world, "kunden/a/archiv/brief.pdf")

    await _read(world, world.folder_intake())

    records = await _records(world, folder)
    assert (
        records["kunden/a/post/brief.pdf"].outcome,
        records["kunden/a/post/brief.pdf"].rule,
    ) == (
        FolderOutcome.TAKEN,
        "Post",
    )
    assert records["kunden/a/archiv/brief.pdf"].outcome is FolderOutcome.NO_RULE
    assert {path_regex("**/post"), path_regex("**/archiv")} <= set(matcher.searched)
    page = await world.intake_folders.files(Actor(admin.id), folder.id)
    assert [view.next_rule for view in page.files] == [None, None]  # out of time again


async def test_a_waiting_file_gone_no_longer_waits(world: World) -> None:
    _, _, folder = await _setup(world, everything=False)
    service = world.folder_intake()
    file = _drop(world, "brief.pdf")
    await _read(world, service)
    del world.folder_files.files_by_path[file]

    world.clock.advance(folder.interval)
    await drain(service)

    record = (await _records(world, folder))["brief.pdf"]
    assert record.gone_at is not None
    assert not record.waiting


async def test_a_file_lekto_has_already_is_known_and_leaves(world: World) -> None:
    _, person, folder = await _setup(world)
    service = world.folder_intake()
    data = fake_pdf(1, "same")
    _drop(world, "a.pdf", data)
    await _read(world, service)
    copy = _drop(world, "kopie/a.pdf", data)

    world.clock.advance(folder.interval)
    await _read(world, service)

    (document,) = await world.visible(person.id)
    record = (await _records(world, folder))["kopie/a.pdf"]
    assert (record.outcome, record.document_id) == (FolderOutcome.KNOWN, document.id)
    assert record.after is FileAfter.DELETED
    assert world.folder_files.read(copy) is None
    async with world.uow() as uow:
        stored = await uow.intake_folders.get(folder.id)
    assert (stored.status.files, stored.status.documents) == (2, 1)


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"plain text, no document", ReasonCode.FILE_TYPE_UNSUPPORTED),
        (b"", ReasonCode.FILE_EMPTY),
    ],
)
async def test_a_file_lekto_cannot_take_goes_to_the_failed_ones(
    world: World, data: bytes, code: ReasonCode
) -> None:
    _, person, folder = await _setup(world)
    service = world.folder_intake()
    _drop(world, "sub/notiz.txt", data)

    await _read(world, service)

    assert await world.visible(person.id) == []
    record = (await _records(world, folder))["sub/notiz.txt"]
    assert record.outcome is FolderOutcome.FAILED
    assert record.reason is not None and record.reason.code is code
    assert (record.after, record.moved_to) == (FileAfter.MOVED, "failed/sub/notiz.txt")
    assert world.folder_files.read(INBOX / "failed/sub/notiz.txt") == data
    async with world.uow() as uow:
        stored = await uow.intake_folders.get(folder.id)
    pushes = _pushes(world)
    assert stored.status.file_failed is not None
    assert stored.status.file_failed.code is ReasonCode.FOLDER_FILE_FAILED
    assert stored.status.error is None
    assert len(pushes) == 1
    assert pushes[0].payload["params"] == {
        "folder_id": str(folder.id),
        "name": "Scanner",
        "file": "notiz.txt",
    }


async def test_a_file_too_large_goes_to_the_failed_ones(world: World) -> None:
    _, _, folder = await _setup(world)
    service = world.folder_intake(max_file=10)
    _drop(world, "big.pdf", b"%PDF-1.7 more than ten bytes")

    await _read(world, service)

    record = (await _records(world, folder))["big.pdf"]
    assert record.outcome is FolderOutcome.FAILED
    assert record.reason is not None
    assert record.reason.code is ReasonCode.FOLDER_FILE_TOO_LARGE
    assert record.moved_to == "failed/big.pdf"


async def test_a_file_that_cannot_leave_is_tried_again(world: World) -> None:
    _, person, folder = await _setup(world)
    service = world.folder_intake()
    file = _drop(world, "scan.pdf")
    world.folder_files.unwritable.add(INBOX)

    await _read(world, service)

    record = (await _records(world, folder))["scan.pdf"]
    assert record.outcome is FolderOutcome.TAKEN
    assert record.leaving
    async with world.uow() as uow:
        stored = await uow.intake_folders.get(folder.id)
    assert stored.status.file_failed is not None
    assert stored.status.file_failed.code is ReasonCode.FOLDER_AFTER_FAILED

    world.folder_files.unwritable.clear()
    world.clock.advance(folder.interval)
    await drain(service)

    assert world.folder_files.read(file) is None
    assert (await _records(world, folder))["scan.pdf"].after is FileAfter.DELETED
    assert len(await world.visible(person.id)) == 1  # taken once


async def test_the_admins_hear_once_of_a_file_that_cannot_leave(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[Any] = []

    async def counted(uow: Any, now: Any, users: Any, kind: Any, params: Any = None) -> None:
        told.append(params)
        await queue_push(uow, now, users, kind, params)

    monkeypatch.setattr(intake_module, "queue_push", counted)
    _, _, folder = await _setup(world)
    service = world.folder_intake()
    _drop(world, "scan.pdf")
    world.folder_files.unwritable.add(INBOX)  # a share mounted read-only, say

    await _read(world, service)
    first = (await _records(world, folder))["scan.pdf"].after_failed_at
    for _ in range(5):
        world.clock.advance(folder.interval)
        await drain(service)

    record = (await _records(world, folder))["scan.pdf"]
    async with world.uow() as uow:
        stored = await uow.intake_folders.get(folder.id)
    assert [params["file"] for params in told] == ["scan.pdf"]
    assert first is not None
    assert record.after_failed_at == first
    assert record.leaving  # still tried at each run
    assert stored.status.file_failed is not None
    assert stored.status.file_failed.code is ReasonCode.FOLDER_AFTER_FAILED


async def test_a_missing_folder_shows_at_the_folder_and_the_admins_hear_once(
    world: World,
) -> None:
    _, _, folder = await _setup(world)
    service = world.folder_intake()
    world.folder_files.folders.clear()

    await drain(service)
    world.clock.advance(folder.interval)
    await drain(service)

    async with world.uow() as uow:
        stored = await uow.intake_folders.get(folder.id)
    pushes = _pushes(world)
    assert stored.status.error is not None
    assert stored.status.error.code is ReasonCode.FOLDER_MISSING
    assert stored.status.last_success_at is None
    assert len(pushes) == 1
    assert pushes[0].payload["params"]["file"] == ""
    (job,) = await _planned(world)
    assert job.run_at == world.clock.now() + folder.interval


async def test_more_files_than_a_run_takes_bring_the_next_run_at_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(intake_module, "MAX_PER_RUN", 2)
    _, person, _ = await _setup(world)
    service = world.folder_intake()
    for name in ("a.pdf", "b.pdf", "c.pdf"):
        _drop(world, name)

    await drain(service)
    world.clock.advance(STABLE_AFTER)
    await service.run_next_job()

    assert len(await world.visible(person.id)) == 2
    (job,) = await _planned(world) or [None]  # due at once, not planned
    assert job is None
    await drain(service)
    assert len(await world.visible(person.id)) == 3


async def test_a_rule_whose_space_is_out_of_reach_is_paused(world: World) -> None:
    admin, person, folder = await _setup(world)
    owner = await world.user()
    space = await world.spaces.create(Actor(owner.id), name="Shared")
    await world.spaces.set_member(Actor(owner.id), space.id, person.id, SpaceRole.EDIT)
    rule = await world.folder_rules.create(
        Actor(admin.id), folder.id, person.id, FolderRuleChanges(name="All", space_id=space.id)
    )
    await world.spaces.remove_member(Actor(owner.id), space.id, person.id)
    service = world.folder_intake()
    _drop(world, "scan.pdf")

    await _read(world, service)

    async with world.uow() as uow:
        paused = await uow.folder_rules.get(rule.id)
    assert not paused.enabled
    assert paused.disabled_reason is not None
    assert paused.disabled_reason.code is ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE
    (document,) = await world.visible(person.id)  # the fallback took it, into their own space
    assert document.space_id == (await world.personal_space(person)).id


async def test_a_paused_folder_is_not_read(world: World) -> None:
    admin, person, folder = await _setup(world)
    service = world.folder_intake()
    _drop(world, "scan.pdf")
    await world.intake_folders.change(
        Actor(admin.id), folder.id, IntakeFolderChanges(enabled=False)
    )

    await _read(world, service)

    assert await world.visible(person.id) == []
    assert await _planned(world) == []
    with pytest.raises(ValidationError):
        await world.intake_folders.scan_now(Actor(admin.id), folder.id)


async def test_a_document_rule_looks_at_the_folder_a_document_came_from(world: World) -> None:
    admin, person, folder = await _setup(world)
    tag = await world.master_data.create_tag(Actor(admin.id), "Post")
    late = await world.master_data.create_tag(Actor(admin.id), "Archiv")
    matcher = FakeMatcher()
    matcher.slow.add(path_regex("archiv/**"))
    rules = RuleService(world.uow, world.clock, TEMPLATES, matcher, zone=ZONE, language="en")
    for name, pattern, tagged in (("Post", "**/post", tag), ("Archiv", "archiv/**", late)):
        await rules.create(
            Actor(admin.id),
            RuleScope.GLOBAL,
            definition(
                name,
                all_of(
                    Condition(field=ConditionField.FOLDER, op=Operator.IS, value=str(folder.id)),
                    Condition(
                        field=ConditionField.FOLDER_SUBFOLDER, op=Operator.MATCHES, value=pattern
                    ),
                ),
                add_tags(tagged.id),
            ),
        )
    step = ApplyRulesNode(
        world.uow,
        world.object_store,
        matcher,
        TEMPLATES,
        max_text=200_000,
        pipeline_version="test",
        zone=UTC_ZONE,
    )
    pipeline = world.pipeline({Node.APPLY_RULES: step})
    _drop(world, "kunden/a/post/brief.pdf")
    _drop(world, "archiv/2026/akte.pdf")
    _drop(world, "scan.pdf")
    await _read(world, world.folder_intake(pipeline))
    await world.drain(pipeline)
    by_name = {document.original_filename: document for document in await world.visible(person.id)}
    assert tag.id in by_name["brief.pdf"].tag_ids
    assert tag.id not in by_name["scan.pdf"].tag_ids
    assert late.id not in by_name["akte.pdf"].tag_ids  # its pattern ran out of time
    assert path_regex("**/post") in matcher.searched
