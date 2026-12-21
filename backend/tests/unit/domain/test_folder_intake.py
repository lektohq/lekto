"""What reading an intake folder looks at: which files, when they stand still, their kind."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from lekto.core.domain.folder_intake import (
    STABLE_AFTER,
    FileAfter,
    FileType,
    FolderFile,
    FolderOutcome,
    FolderRecord,
    FolderSighting,
    file_type,
    left_out,
    record_id,
)
from lekto.core.domain.ids import IntakeFolderId, new_id
from tests.builders import NOW

FOLDER = IntakeFolderId(new_id())


@pytest.mark.parametrize(
    ("name", "out"),
    [
        ("scan.pdf", False),
        (".DS_Store", True),
        ("~$brief.docx", True),
        ("scan.pdf~", True),
        ("scan.pdf.part", True),
        ("SCAN.TMP", True),
        ("Thumbs.db", True),
    ],
)
def test_hidden_and_temporary_files_are_left_out(name: str, out: bool) -> None:
    assert left_out(name) is out


def test_the_kind_of_a_file_is_known_by_its_content() -> None:
    assert file_type(b"%PDF-1.7\n%\xe2\xe3\n1 0 obj") is FileType.PDF
    assert file_type(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20) is FileType.IMAGE
    mail = b"From: a@example.test\r\nTo: b@example.test\r\nSubject: Hallo\r\n\r\nText"
    assert file_type(mail) is FileType.MAIL
    assert file_type(b"PK\x03\x04 a zip") is None


def test_a_file_knows_its_subfolder_and_name() -> None:
    file = FolderFile("kunden/meier/post/Rechnung.pdf", 10, NOW)
    assert (file.subfolder, file.filename) == ("kunden/meier/post", "Rechnung.pdf")
    assert FolderFile("scan.pdf", 10, NOW).subfolder == ""


def test_a_file_stands_still_after_two_runs_and_thirty_seconds() -> None:
    file = FolderFile("scan.pdf", 10, NOW)
    seen = FolderSighting(file.path, file.size, file.modified_at, NOW)
    assert not seen.stands_still(file, NOW + STABLE_AFTER - timedelta(seconds=1))
    assert seen.stands_still(file, NOW + STABLE_AFTER)
    grown = FolderFile("scan.pdf", 20, NOW)
    assert not seen.stands_still(grown, NOW + STABLE_AFTER)


def test_a_file_has_the_same_record_id_at_every_read() -> None:
    file = FolderFile("scan.pdf", 10, NOW)
    assert record_id(FOLDER, file) == record_id(FOLDER, FolderFile("scan.pdf", 10, NOW))


def test_a_record_id_is_the_same_in_every_version_of_lekto() -> None:
    # Ids computed by earlier versions stay what they were.
    folder = IntakeFolderId(UUID("00000000-0000-0000-0000-000000000001"))
    file = FolderFile("kunden/scan.pdf", 42, datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))
    assert record_id(folder, file) == UUID("8216c09e-2ee8-5ab8-83cc-f5917d1d72f9")


def test_each_part_of_where_a_file_lies_makes_another_record_id() -> None:
    file = FolderFile("a/scan.pdf", 10, NOW)
    ids = {
        record_id(FOLDER, file),
        record_id(IntakeFolderId(new_id()), file),
        record_id(FOLDER, FolderFile("a/other.pdf", 10, NOW)),
        record_id(FOLDER, FolderFile("b/scan.pdf", 10, NOW)),
        record_id(FOLDER, FolderFile("a/scan.pdf", 11, NOW)),
        record_id(FOLDER, FolderFile("a/scan.pdf", 10, NOW + timedelta(seconds=1))),
        record_id(FOLDER, FolderFile("a/scan.pdf1", 0, NOW)),  # no part runs into the next
        record_id(FOLDER, FolderFile("a/scan.pdf", 10, NOW + timedelta(microseconds=1))),
    }
    assert len(ids) == 8


def test_a_record_waits_or_still_has_to_leave_the_folder() -> None:
    record = FolderRecord(
        id=record_id(FOLDER, FolderFile("a/scan.pdf", 1, NOW)),
        folder_id=FOLDER,
        path="a/scan.pdf",
        size=1,
        modified_at=NOW,
        file_type=FileType.PDF,
        outcome=FolderOutcome.NO_RULE,
        read_at=NOW,
    )
    assert record.waiting and not record.leaving
    assert record.facts.subfolder == "a"
    record.outcome = FolderOutcome.TAKEN
    assert record.leaving and not record.waiting
    record.after = FileAfter.DELETED
    assert not record.leaving
