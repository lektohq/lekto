"""Contract suite for `FolderFiles`. The adapter test provides `folder_files` and a `world`: an
empty folder of its own (`root`) where it writes files with their time of change.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Protocol

import pytest

from lekto.core.domain.folder_intake import FolderFile
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError

EARLY = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
LATE = EARLY + timedelta(hours=1)


class FolderWorld(Protocol):
    root: PurePosixPath

    def write(self, path: PurePosixPath, data: bytes, *, modified_at: datetime) -> None:
        """A file at `path`, with the folders on the way."""
        ...

    def make_folder(self, path: PurePosixPath) -> None: ...

    def read(self, path: PurePosixPath) -> bytes | None:
        """None where no file is."""
        ...


class FolderFilesContract:
    async def test_lists_the_files_below_the_folder(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        root = world.root / "inbox"
        world.write(root / "b.pdf", b"bb", modified_at=EARLY)
        world.write(root / "a.pdf", b"a", modified_at=EARLY)
        world.write(root / "kunden" / "x" / "post" / "brief.pdf", b"brief", modified_at=LATE)
        world.write(root / "done" / "old.pdf", b"old", modified_at=EARLY)
        world.write(root / "deep" / "done" / "kept.pdf", b"kept", modified_at=EARLY)
        for name in (".hidden.pdf", "~lock.pdf", "scan.pdf.part", "Thumbs.db", "c.pdf~"):
            world.write(root / name, b"no", modified_at=EARLY)
        world.write(root / ".cache" / "inner.pdf", b"no", modified_at=EARLY)
        world.make_folder(root / "empty")

        found = await folder_files.files(root, recursive=True, left_out=["done"])

        assert found == [
            FolderFile("a.pdf", 1, EARLY),
            FolderFile("b.pdf", 2, EARLY),
            FolderFile("deep/done/kept.pdf", 4, EARLY),
            FolderFile("kunden/x/post/brief.pdf", 5, LATE),
        ]
        assert [item.path for item in await folder_files.files(root, recursive=False)] == [
            "a.pdf",
            "b.pdf",
        ]

    async def test_a_missing_folder_cannot_be_listed(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        with pytest.raises(FolderFilesError) as raised:
            await folder_files.files(world.root / "missing", recursive=True)
        assert raised.value.reason.code is ReasonCode.FOLDER_MISSING

    async def test_checks_what_is_at_a_path(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        root = world.root / "inbox"
        world.write(root / "a.pdf", b"a", modified_at=EARLY)
        world.write(root / ".hidden", b"a", modified_at=EARLY)
        world.write(root / "sub" / "b.pdf", b"b", modified_at=EARLY)
        world.make_folder(root / "other")

        assert await folder_files.check(root) == FolderCheck(
            exists=True, readable=True, writable=True, files=1, folders=2
        )
        assert await folder_files.check(world.root / "missing") == FolderCheck(exists=False)
        assert await folder_files.check(root / "a.pdf") == FolderCheck(exists=False)

    async def test_reads_the_head_and_copies_a_file(
        self, folder_files: FolderFiles, world: FolderWorld, tmp_path: Path
    ) -> None:
        inbox = world.root / "inbox"
        world.write(inbox / "post" / "a.pdf", b"%PDF-1.7 body", modified_at=EARLY)

        assert await folder_files.head(inbox, "post/a.pdf", 4) == b"%PDF"
        assert await folder_files.head(inbox, "post/a.pdf", 100) == b"%PDF-1.7 body"
        copy = tmp_path / "copy"
        await folder_files.copy(inbox, "post/a.pdf", copy)
        assert copy.read_bytes() == b"%PDF-1.7 body"
        assert world.read(inbox / "post" / "a.pdf") == b"%PDF-1.7 body"  # it stays

    async def test_a_file_gone_cannot_be_read(
        self, folder_files: FolderFiles, world: FolderWorld, tmp_path: Path
    ) -> None:
        inbox = world.root / "inbox"
        world.make_folder(inbox)
        for read in (
            folder_files.head(inbox, "gone.pdf", 4),
            folder_files.copy(inbox, "gone.pdf", tmp_path / "copy"),
        ):
            with pytest.raises(FolderFilesError) as raised:
                await read
            assert raised.value.reason.code is ReasonCode.FOLDER_FILE_GONE

    async def test_deletes_a_file_and_one_gone_counts_as_deleted(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        inbox = world.root / "inbox"
        world.write(inbox / "post" / "a.pdf", b"a", modified_at=EARLY)

        await folder_files.delete(inbox, "post/a.pdf")
        await folder_files.delete(inbox, "post/a.pdf")
        await folder_files.delete(inbox, "gone/a.pdf")

        assert world.read(inbox / "post" / "a.pdf") is None

    async def test_moves_a_file_making_the_folders_and_numbering_the_name(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        inbox, archive = world.root / "inbox", world.root / "archive" / "scans"
        world.write(inbox / "post" / "brief.pdf", b"one", modified_at=EARLY)
        world.write(inbox / "brief.pdf", b"two", modified_at=EARLY)
        world.write(inbox / "x.tar.gz", b"three", modified_at=EARLY)
        world.write(inbox / "failed.pdf", b"four", modified_at=EARLY)

        first = await folder_files.move(inbox, "post/brief.pdf", archive)
        world.write(archive / "brief.pdf", b"there", modified_at=EARLY)
        second = await folder_files.move(inbox, "brief.pdf", archive)
        world.write(archive / "x.tar.gz", b"there", modified_at=EARLY)
        third = await folder_files.move(inbox, "x.tar.gz", archive)
        fourth = await folder_files.move(inbox, "failed.pdf", inbox / "failed")

        assert first == archive / "post" / "brief.pdf"
        assert second == archive / "brief (2).pdf"
        assert third == archive / "x.tar (2).gz"
        assert fourth == inbox / "failed" / "failed.pdf"
        assert world.read(first) == b"one"
        assert world.read(second) == b"two"
        assert world.read(third) == b"three"
        assert world.read(fourth) == b"four"
        assert world.read(inbox / "brief.pdf") is None

    async def test_a_file_gone_cannot_be_moved(
        self, folder_files: FolderFiles, world: FolderWorld
    ) -> None:
        world.make_folder(world.root / "inbox")
        with pytest.raises(FolderFilesError) as raised:
            await folder_files.move(world.root / "inbox", "gone.pdf", world.root / "done")
        assert raised.value.reason.code is ReasonCode.FOLDER_FILE_GONE
