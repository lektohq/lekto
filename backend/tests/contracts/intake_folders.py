"""Contract suite for the repositories of the intake folders in the unit of work: folders, folder
rules, records, sightings and origins.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.core.domain.condition_tree import Group
from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.folder_intake import (
    FileAfter,
    FileType,
    FolderOrigin,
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
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.unit_of_work import a_user, owner_with_space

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

    async def test_names_are_unique_regardless_of_case(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        await stored_folder(uow_factory, "Scanner")
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.intake_folders.add(a_folder("SCANNER", "/inbox/other"))
                await uow.commit()

    async def test_update_checks_the_version(self, uow_factory: UnitOfWorkFactory) -> None:
        folder = await stored_folder(uow_factory)
        async with uow_factory() as uow:
            stored = await uow.intake_folders.get(folder.id)
            stored.change(IntakeFolderChanges(name="Renamed"), now=NOW + HOUR)
            await uow.intake_folders.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.intake_folders.get(folder.id)).name == "Renamed"
            with pytest.raises(ConcurrencyError):
                await uow.intake_folders.update(replace(folder, name="Stale"))

    async def test_lists_all_and_removes_with_what_belongs_to_it(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        gone, kept = a_folder("zeta", "/inbox/zeta"), a_folder("Alpha", "/inbox/alpha")
        rule, record = a_rule(gone.id), a_record(gone.id)
        sighting = FolderSighting(path="neu.pdf", size=1, modified_at=NOW, seen_at=NOW)
        async with uow_factory() as uow:
            await uow.intake_folders.add(gone)
            await uow.intake_folders.add(kept)
            await uow.folder_rules.add(rule)
            await uow.folder_records.put(record)
            await uow.folder_sightings.replace(gone.id, [sighting])
            await uow.commit()
        async with uow_factory() as uow:
            listed = [item.name for item in await uow.intake_folders.list_all()]
            assert sorted(listed) == ["Alpha", "zeta"]  # in no order: the service sorts
            await uow.intake_folders.remove(gone.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.intake_folders.find(gone.id) is None
            assert await uow.folder_rules.find(rule.id) is None
            assert await uow.folder_records.find(record.id) is None
            assert await uow.folder_sightings.of_folder(gone.id) == []
            with pytest.raises(NotFoundError):
                await uow.intake_folders.remove(gone.id)

    async def test_the_person_it_names_stays(self, uow_factory: UnitOfWorkFactory) -> None:
        person = await a_user(uow_factory)
        async with uow_factory() as uow:
            await uow.intake_folders.add(
                a_folder(fallback=Fallback.EVERYTHING, fallback_user_id=person.id)
            )
            await uow.commit()
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.users.remove(person.id)
                await uow.commit()


class FolderRuleRepositoryContract:
    async def test_a_rule_needs_its_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.folder_rules.add(a_rule(IntakeFolderId(new_id())))
                await uow.commit()

    async def test_update_checks_the_version_and_a_rule_goes_once(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        folder = await stored_folder(uow_factory)
        rule = a_rule(folder.id, "Strom")
        async with uow_factory() as uow:
            await uow.folder_rules.add(rule)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.folder_rules.get(rule.id)
            stored.change(FolderRuleChanges(name="Gas"), now=NOW + HOUR)
            await uow.folder_rules.update(stored)
            await uow.commit()
        with pytest.raises(ConcurrencyError):
            async with uow_factory() as uow:
                rule.change(FolderRuleChanges(name="Wasser"), now=NOW + HOUR)
                await uow.folder_rules.update(rule)
                await uow.commit()
        async with uow_factory() as uow:
            await uow.folder_rules.remove(rule.id)
            await uow.commit()
        with pytest.raises(NotFoundError):
            async with uow_factory() as uow:
                await uow.folder_rules.remove(rule.id)

    async def test_rules_by_folder_priority_and_name(self, uow_factory: UnitOfWorkFactory) -> None:
        first = await stored_folder(uow_factory, "A", "/inbox/a")
        second = await stored_folder(uow_factory, "B", "/inbox/b")
        full = a_rule(
            first.id,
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
        later, earlier = a_rule(first.id, "b", priority=5), a_rule(first.id, "A", priority=5)
        # Umlauts as their letters, whatever the database's collation says.
        umlauts = [a_rule(first.id, name, priority=5) for name in ("zahnarzt", "Öl", "Ärzte")]
        other = a_rule(second.id, "Other", priority=9)
        async with uow_factory() as uow:
            for rule in (later, full, other, earlier, *umlauts):
                await uow.folder_rules.add(rule)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_rules.get(full.id) == full
            names = [rule.name for rule in await uow.folder_rules.of_folder(first.id)]
            assert names == ["A", "Ärzte", "b", "Öl", "zahnarzt", "Post"]
            everything = [rule.id for rule in await uow.folder_rules.list_all()]
            assert set(everything) == {item.id for item in (full, later, earlier, other, *umlauts)}
            assert everything.index(other.id) in (0, len(everything) - 1)  # by folder


class FolderRecordRepositoryContract:
    async def test_a_record_needs_its_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.folder_records.put(a_record(IntakeFolderId(new_id())))
                await uow.commit()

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

    async def test_pages_counts_and_files_present(self, uow_factory: UnitOfWorkFactory) -> None:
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
            assert [item.path for item in await records.page(folder.id, offset=1, limit=2)] == [
                "d.pdf",
                "c.pdf",
            ]
            assert [
                item.path
                for item in await records.page(
                    folder.id, outcomes=[FolderOutcome.NO_RULE, FolderOutcome.FAILED]
                )
            ] == ["e.pdf", "d.pdf", "b.pdf"]
            assert [item.path for item in await records.page(folder.id, rule=rule)] == [
                "c.pdf",
                "a.pdf",
            ]
            assert await records.counts(folder.id) == {
                FolderOutcome.TAKEN: 2,
                FolderOutcome.NO_RULE: 2,
                FolderOutcome.FAILED: 1,
            }
            assert await records.counts(folder.id, rule=rule) == {FolderOutcome.TAKEN: 2}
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

    async def test_a_sighting_needs_its_folder(self, uow_factory: UnitOfWorkFactory) -> None:
        sighting = FolderSighting(path="a.pdf", size=1, modified_at=NOW, seen_at=NOW)
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.folder_sightings.replace(IntakeFolderId(new_id()), [sighting])
                await uow.commit()


class FolderOriginRepositoryContract:
    async def test_an_origin_needs_its_document(self, uow_factory: UnitOfWorkFactory) -> None:
        folder = await stored_folder(uow_factory)
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.folder_origins.add(_origin(DocumentId(new_id()), folder.id))
                await uow.commit()

    async def test_an_origin_goes_with_its_document_not_its_folder(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        kept, gone = builders.document(owner, space), builders.document(owner, space)
        folder = await stored_folder(uow_factory)
        origin = _origin(kept.id, folder.id, rule="Post")
        async with uow_factory() as uow:
            await uow.documents.add(kept)
            await uow.documents.add(gone)
            await uow.folder_origins.add(origin)
            await uow.folder_origins.add(_origin(gone.id, folder.id))
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_origins.find(kept.id) == origin
            await uow.documents.remove(gone.id)
            await uow.intake_folders.remove(folder.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.folder_origins.find(gone.id) is None
            assert await uow.folder_origins.find(kept.id) == origin


def _origin(document: DocumentId, folder: IntakeFolderId, rule: str | None = None) -> FolderOrigin:
    return FolderOrigin(
        document_id=document,
        record_id=FolderRecordId(new_id()),
        folder_id=folder,
        folder="Scanner",
        rule=rule,
        path="kunden/a/post/brief.pdf",
        read_at=NOW,
    )
