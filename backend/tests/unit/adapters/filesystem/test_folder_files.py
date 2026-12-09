"""The intake folders on the local file system pass the contract, leave links out and report
what the file system refuses."""

import os
from datetime import datetime
from pathlib import Path, PurePosixPath

import pytest

from lekto.adapters.outbound.filesystem import FilesystemFolderFiles
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError
from tests.contracts.folder_files import EARLY, FolderFilesContract

_ROOT_USER = hasattr(os, "geteuid") and os.geteuid() == 0
_needs_permissions = pytest.mark.skipif(_ROOT_USER, reason="root may read and write anything")


class _World:
    def __init__(self, root: Path) -> None:
        self.root = PurePosixPath(root)

    def write(self, path: PurePosixPath, data: bytes, *, modified_at: datetime) -> None:
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        stamp = modified_at.timestamp()
        os.utime(file, (stamp, stamp))

    def make_folder(self, path: PurePosixPath) -> None:
        Path(path).mkdir(parents=True, exist_ok=True)

    def read(self, path: PurePosixPath) -> bytes | None:
        file = Path(path)
        return file.read_bytes() if file.is_file() else None


@pytest.fixture
def world(tmp_path: Path) -> _World:
    return _World(tmp_path / "world")


@pytest.fixture
def folder_files() -> FolderFiles:
    return FilesystemFolderFiles()


class TestFilesystemFolderFiles(FolderFilesContract):
    pass


async def test_links_are_left_out(world: _World) -> None:
    root = Path(world.root / "inbox")
    world.write(world.root / "outside" / "secret.pdf", b"x", modified_at=EARLY)
    world.write(world.root / "inbox" / "a.pdf", b"a", modified_at=EARLY)
    (root / "to-file.pdf").symlink_to(root / "a.pdf")
    (root / "to-folder").symlink_to(Path(world.root / "outside"))
    (root / "loop").symlink_to(root)

    found = await FilesystemFolderFiles().files(world.root / "inbox", recursive=True)

    assert [item.path for item in found] == ["a.pdf"]


@_needs_permissions
async def test_what_lekto_may_not_read_or_write(world: _World, tmp_path: Path) -> None:
    files = FilesystemFolderFiles()
    inbox = world.root / "inbox"
    world.write(inbox / "a.pdf", b"a", modified_at=EARLY)
    world.write(inbox / "closed" / "b.pdf", b"b", modified_at=EARLY)
    world.write(inbox / "secret.pdf", b"s", modified_at=EARLY)
    Path(inbox / "closed").chmod(0o000)
    Path(inbox / "secret.pdf").chmod(0o000)
    try:
        # A subfolder it may not read is left out; the file shows, and reading it is refused.
        listed = [item.path for item in await files.files(inbox, recursive=True)]
        assert listed == ["a.pdf", "secret.pdf"]
        with pytest.raises(FolderFilesError) as raised:
            await files.head(inbox / "secret.pdf", 4)
        assert raised.value.reason.code is ReasonCode.FOLDER_FILE_UNREADABLE

        Path(inbox).chmod(0o555)
        assert await files.check(inbox) == FolderCheck(
            exists=True, readable=True, writable=False, files=2, folders=1
        )
        for change in (files.delete(inbox / "a.pdf"), files.move(inbox / "a.pdf", inbox / "x")):
            with pytest.raises(FolderFilesError) as raised:
                await change
            assert raised.value.reason.code is ReasonCode.FOLDER_NOT_WRITABLE
            assert raised.value.reason.params["path"] == str(inbox)

        Path(inbox).chmod(0o000)
        with pytest.raises(FolderFilesError) as raised:
            await files.files(inbox, recursive=True)
        assert raised.value.reason.code is ReasonCode.FOLDER_NOT_READABLE
    finally:
        Path(inbox).chmod(0o755)
        Path(inbox / "closed").chmod(0o755)
