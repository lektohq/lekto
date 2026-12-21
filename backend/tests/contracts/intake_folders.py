"""Contract suite for the repositories of the intake folders in the unit of work: folders, folder
rules, records, sightings and origins.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ConflictError
from lekto.core.domain.folder_intake import (
    FileAfter,
    FileType,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
)
from lekto.core.domain.folder_rules import (
    FolderCondition,
    FolderField,
    FolderOperator,
    FolderRule,
    FolderRuleChanges,
)
from lekto.core.domain.ids import (
    DocumentId,
    FolderRecordId,
    FolderRuleId,
    IntakeFolderId,
    SpaceId,
    UserId,
    new_id,
)
from lekto.core.domain.intake import Fallback
from lekto.core.domain.intake_folders import (
    AfterTaking,
    IntakeFolder,
    IntakeFolderChanges,
    IntakeFolderStatus,
)
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests.builders import HOUR, NOW
from tests.contracts.unit_of_work import a_user

MINUTE = timedelta(minutes=1)


def a_folder(name: str = "Scanner", path: str = "/inbox/scanner", **parts: Any) -> IntakeFolder:
    folder = IntakeFolder.create(name=name, path=path, now=NOW)
    if parts:
        folder.change(IntakeFolderChanges(**parts), now=NOW)
    return folder


async def stored_folder(
    uow_factory: UnitOfWorkFactory, name: str = "Scanner", path: str = "/inbox/scanner"
) -> IntakeFolder:
    folder = a_folder(name, path)
    async with uow_factory() as uow:
        await uow.intake_folders.add(folder)
        await uow.commit()
    return folder


def a_rule(folder: IntakeFolderId, name: str = "Post", **changes: Any) -> FolderRule:
    user_id = changes.pop("user_id", UserId(new_id()))
    return FolderRule.create(
        folder_id=folder,
        user_id=user_id,
        changes=FolderRuleChanges(name=name, **changes),
        now=NOW,
    )


def a_record(folder: IntakeFolderId, path: str = "brief.pdf", **parts: Any) -> FolderRecord:
    values: dict[str, Any] = {
        "id": FolderRecordId(new_id()),
        "folder_id": folder,
        "path": path,
        "size": 2048,
        "modified_at": NOW - HOUR,
        "file_type": FileType.PDF,
        "outcome": FolderOutcome.TAKEN,
        "read_at": NOW,
        "after": FileAfter.DELETED,
    }
    values.update(parts)
    return FolderRecord(**values)


class IntakeFolderRepositoryContract:
    async def test_a_folder_round_trips_with_all_its_parts(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        person = await a_user(uow_factory)
        folder = a_folder(
            recursive=False,
            interval=timedelta(minutes=15),
            fallback=Fallback.EVERYTHING,
            fallback_user_id=person.id,
            after=AfterTaking.MOVE,
            move_to="/archive/scanner",
            failed_to="fehler",
            enabled=False,
        )
        folder.record(
            IntakeFolderStatus(
                last_attempt_at=NOW + HOUR,
                last_success_at=NOW,
                error=because(ReasonCode.FOLDER_MISSING, path="/inbox/scanner"),
                files=12,
                documents=11,
                file_failed_at=NOW,
                file_failed=because(ReasonCode.FOLDER_FILE_TOO_LARGE, size=200, max=134),
            )
        )
        plain = a_folder("Plain", "/inbox/plain")
        plain.drop_fallback(because(ReasonCode.FOLDER_FALLBACK_PERSON_GONE, user="anna"), now=NOW)
        async with uow_factory() as uow:
            await uow.intake_folders.add(folder)
            await uow.intake_folders.add(plain)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.intake_folders.get(folder.id) == folder
            assert await uow.intake_folders.get(plain.id) == plain


class FolderRuleRepositoryContract:
    async def test_a_rule_round_trips_with_all_its_parts(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        folder = await stored_folder(uow_factory)
        full = a_rule(
            folder.id,
            "Post",
            priority=1,
            conditions=Group(
                mode="any",
                items=(
                    FolderCondition(FolderField.SUBFOLDER, FolderOperator.MATCHES, "**/post"),
                    Group(
                        mode="all",
                        items=(FolderCondition(FolderField.FILE_TYPE, FolderOperator.IS, "pdf"),),
                        negate=True,
                    ),
                ),
            ),
            space_id=SpaceId(new_id()),
        )
        full.pause(because(ReasonCode.FOLDER_RULE_PERSON_GONE), now=NOW + HOUR)
        async with uow_factory() as uow:
            await uow.folder_rules.add(full)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_rules.get(full.id) == full


class FolderRecordRepositoryContract:
    async def test_a_record_round_trips_and_put_replaces_it(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        folder = await stored_folder(uow_factory)
        record = a_record(
            folder.id,
            "kunden/a/post/brief.pdf",
            outcome=FolderOutcome.KNOWN,
            reason=because(ReasonCode.FOLDER_FILE_GONE, file="brief.pdf"),
            rule="Post",
            rule_id=FolderRuleId(new_id()),
            document_id=DocumentId(new_id()),
            decided_at=NOW + MINUTE,
            after=FileAfter.MOVED,
            moved_to="done/kunden/a/post/brief (2).pdf",
            after_failed_at=NOW + 2 * MINUTE,
        )
        bare = a_record(
            folder.id,
            "notiz.txt",
            file_type=None,
            outcome=FolderOutcome.NO_RULE,
            after=None,
        )
        async with uow_factory() as uow:
            await uow.folder_records.put(record)
            await uow.folder_records.put(bare)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_records.find(record.id) == record
            assert await uow.folder_records.find(bare.id) == bare
            assert await uow.folder_records.find(FolderRecordId(new_id())) is None
            await uow.folder_records.put(replace(bare, gone_at=NOW + HOUR))
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_records.find(bare.id) == replace(bare, gone_at=NOW + HOUR)

    async def test_the_files_present_are_those_still_in_the_folder(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        folder = await stored_folder(uow_factory)
        other = await stored_folder(uow_factory, "Other", "/inbox/other")
        rule = FolderRuleId(new_id())
        taken = a_record(folder.id, "a.pdf", read_at=NOW, rule_id=rule)
        waiting = a_record(
            folder.id, "b.pdf", read_at=NOW + MINUTE, outcome=FolderOutcome.NO_RULE, after=None
        )
        leaving = a_record(folder.id, "c.pdf", read_at=NOW + 2 * MINUTE, rule_id=rule, after=None)
        gone = a_record(
            folder.id,
            "d.pdf",
            read_at=NOW + 3 * MINUTE,
            outcome=FolderOutcome.NO_RULE,
            after=None,
            gone_at=NOW + HOUR,
        )
        failed = a_record(
            folder.id, "e.pdf", read_at=NOW + 4 * MINUTE, outcome=FolderOutcome.FAILED
        )
        elsewhere = a_record(other.id, "a.pdf", read_at=NOW + 5 * MINUTE)
        async with uow_factory() as uow:
            for record in (taken, waiting, leaving, gone, failed, elsewhere):
                await uow.folder_records.put(record)
            await uow.commit()
        async with uow_factory() as uow:
            records = uow.folder_records
            assert [item.path for item in await records.page(folder.id)] == [
                "e.pdf",
                "d.pdf",
                "c.pdf",
                "b.pdf",
                "a.pdf",
            ]
            assert [item.path for item in await records.present(folder.id)] == ["c.pdf", "b.pdf"]

    async def test_prune_keeps_the_latest_and_those_present(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        folder = await stored_folder(uow_factory)
        other = await stored_folder(uow_factory, "Other", "/inbox/other")
        waiting = a_record(
            folder.id, "old.pdf", read_at=NOW, outcome=FolderOutcome.NO_RULE, after=None
        )
        done = [
            a_record(folder.id, f"{number}.pdf", read_at=NOW + number * MINUTE)
            for number in range(1, 5)
        ]
        elsewhere = a_record(other.id, "a.pdf", read_at=NOW)
        async with uow_factory() as uow:
            for record in (waiting, *done, elsewhere):
                await uow.folder_records.put(record)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_records.prune(folder.id, keep=2) == 2
            await uow.commit()
        async with uow_factory() as uow:
            assert [item.path for item in await uow.folder_records.page(folder.id)] == [
                "4.pdf",
                "3.pdf",
                "old.pdf",
            ]
            assert await uow.folder_records.find(elsewhere.id) is not None


class FolderSightingRepositoryContract:
    async def test_sightings_are_replaced_by_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        folder = await stored_folder(uow_factory)
        other = await stored_folder(uow_factory, "Other", "/inbox/other")

        def seen(path: str, size: int = 10) -> FolderSighting:
            return FolderSighting(path=path, size=size, modified_at=NOW - HOUR, seen_at=NOW)

        async with uow_factory() as uow:
            await uow.folder_sightings.replace(folder.id, [seen("b/neu.pdf"), seen("a.pdf")])
            await uow.folder_sightings.replace(other.id, [seen("a.pdf", 99)])
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_sightings.of_folder(folder.id) == [
                seen("a.pdf"),
                seen("b/neu.pdf"),
            ]
            await uow.folder_sightings.replace(folder.id, [seen("a.pdf", 20)])
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_sightings.of_folder(folder.id) == [seen("a.pdf", 20)]
            assert await uow.folder_sightings.of_folder(other.id) == [seen("a.pdf", 99)]
            await uow.folder_sightings.replace(folder.id, [])
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_sightings.of_folder(folder.id) == []

    async def test_sightings_go_with_their_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        folder = await stored_folder(uow_factory)
        sighting = FolderSighting(path="neu.pdf", size=1, modified_at=NOW, seen_at=NOW)
        async with uow_factory() as uow:
            await uow.folder_sightings.replace(folder.id, [sighting])
            await uow.commit()
        async with uow_factory() as uow:
            await uow.intake_folders.remove(folder.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_sightings.of_folder(folder.id) == []

    async def test_a_sighting_needs_its_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        sighting = FolderSighting(path="a.pdf", size=1, modified_at=NOW, seen_at=NOW)
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.folder_sightings.replace(IntakeFolderId(new_id()), [sighting])
                await uow.commit()
