"""The intake folders on the local file system pass the contract, leave links out and report
what the file system refuses."""

import errno
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from lekto.adapters.outbound.filesystem import FilesystemFolderFiles
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError
from tests.contracts.folder_files import EARLY, FolderFilesContract

_ROOT_USER = hasattr(os, "geteuid") and os.geteuid() == 0
_needs_permissions = pytest.mark.skipif(_ROOT_USER, reason="root may read and write anything")
_SHM = Path("/dev/shm")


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
            await files.head(inbox, "secret.pdf", 4)
        assert raised.value.reason.code is ReasonCode.FOLDER_FILE_UNREADABLE

        Path(inbox).chmod(0o555)
        assert await files.check(inbox) == FolderCheck(
            exists=True, readable=True, writable=False, files=2, folders=1
        )
        for change in (files.delete(inbox, "a.pdf"), files.move(inbox, "a.pdf", inbox / "x")):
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


async def test_a_move_follows_no_link_put_in_place_of_a_target(world: _World) -> None:
    """Whoever writes in the folder may put a link where `failed/`, `done/` or a folder below
    them would be; the file stays and nothing lands where the link points."""
    files = FilesystemFolderFiles()
    inbox, elsewhere = world.root / "inbox", world.root / "data"
    world.write(inbox / "zz.pth", b"any content", modified_at=EARLY)
    world.write(inbox / "post" / "a.pdf", b"a", modified_at=EARLY)
    world.make_folder(elsewhere)
    world.make_folder(inbox / "done")
    Path(inbox / "failed").symlink_to(Path(elsewhere))
    Path(inbox / "done" / "post").symlink_to(Path(elsewhere))

    for path, to, link in (
        ("zz.pth", inbox / "failed", inbox / "failed"),
        ("post/a.pdf", inbox / "done", inbox / "done" / "post"),
    ):
        with pytest.raises(FolderFilesError) as raised:
            await files.move(inbox, path, to)
        assert raised.value.reason.code is ReasonCode.FOLDER_LINK
        assert raised.value.reason.params["path"] == str(link)
        assert world.read(inbox / path) is not None
    assert list(Path(elsewhere).iterdir()) == []


async def test_an_absolute_target_is_taken_as_set_up_and_no_link_below_it(world: _World) -> None:
    files = FilesystemFolderFiles()
    inbox, real, elsewhere = world.root / "inbox", world.root / "real", world.root / "data"
    world.write(inbox / "a.pdf", b"a", modified_at=EARLY)
    world.write(inbox / "post" / "b.pdf", b"b", modified_at=EARLY)
    world.make_folder(real)
    world.make_folder(elsewhere)
    Path(world.root / "archive").symlink_to(Path(real))  # as an admin set the target up
    Path(real / "post").symlink_to(Path(elsewhere))

    assert await files.move(inbox, "a.pdf", world.root / "archive") == world.root / "archive/a.pdf"
    assert world.read(real / "a.pdf") == b"a"
    with pytest.raises(FolderFilesError) as raised:
        await files.move(inbox, "post/b.pdf", world.root / "archive")
    assert raised.value.reason.code is ReasonCode.FOLDER_LINK
    assert list(Path(elsewhere).iterdir()) == []


async def test_a_file_or_a_folder_that_became_a_link_counts_as_gone(
    world: _World, tmp_path: Path
) -> None:
    """After the listing, a file or a subfolder may be swapped for a link: Lekto reads, deletes
    or moves nothing it leads to."""
    files = FilesystemFolderFiles()
    inbox, elsewhere = world.root / "inbox", world.root / "data"
    world.write(elsewhere / "secret.pdf", b"%PDF secret", modified_at=EARLY)
    world.make_folder(inbox)
    Path(inbox / "a.pdf").symlink_to(Path(elsewhere / "secret.pdf"))
    Path(inbox / "sub").symlink_to(Path(elsewhere))

    for path in ("a.pdf", "sub/secret.pdf"):
        for change in (
            files.head(inbox, path, 4),
            files.copy(inbox, path, tmp_path / "copy"),
            files.move(inbox, path, inbox / "done"),
        ):
            with pytest.raises(FolderFilesError) as raised:
                await change
            assert raised.value.reason.code is ReasonCode.FOLDER_FILE_GONE
        await files.delete(inbox, path)
    assert world.read(elsewhere / "secret.pdf") == b"%PDF secret"
    assert not (tmp_path / "copy").exists()
    assert Path(inbox / "a.pdf").is_symlink()


@pytest.fixture
def across(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every folder on a file system of its own: a rename from one into another fails as across
    mounts, and the move copies."""
    rename = os.rename

    def renaming(
        source: Any, target: Any, *, src_dir_fd: Any = None, dst_dir_fd: Any = None
    ) -> None:
        if src_dir_fd != dst_dir_fd:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV))
        rename(source, target, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

    monkeypatch.setattr(os, "rename", renaming)


@_needs_permissions
@pytest.mark.usefixtures("across")
async def test_a_file_its_folder_will_not_let_go_is_not_copied_across(world: _World) -> None:
    files = FilesystemFolderFiles()
    inbox, done = world.root / "inbox", world.root / "archive"
    world.write(inbox / "scan.pdf", b"%PDF scan", modified_at=EARLY)
    Path(inbox).chmod(0o555)  # a share mounted read-only, say
    try:
        for _ in range(3):  # a run each, as the intake tries a file again
            with pytest.raises(FolderFilesError) as raised:
                await files.move(inbox, "scan.pdf", done)
            assert raised.value.reason.code is ReasonCode.FOLDER_NOT_WRITABLE
            assert raised.value.reason.params["path"] == str(inbox)
        assert not Path(done).exists() or list(Path(done).iterdir()) == []
    finally:
        Path(inbox).chmod(0o755)

    assert await files.move(inbox, "scan.pdf", done) == done / "scan.pdf"
    assert sorted(path.name for path in Path(done).iterdir()) == ["scan.pdf"]
    assert (world.read(done / "scan.pdf"), world.read(inbox / "scan.pdf")) == (b"%PDF scan", None)


@pytest.mark.usefixtures("across")
async def test_a_copy_across_that_fails_leaves_nothing_behind(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = FilesystemFolderFiles()
    inbox, done = world.root / "inbox", world.root / "archive"
    world.write(inbox / "scan.pdf", b"%PDF scan", modified_at=EARLY)
    copying, unlink = shutil.copyfileobj, os.unlink

    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    def kept(path: Any, *, dir_fd: Any = None) -> None:
        if path == "scan.pdf":
            raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
        unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(shutil, "copyfileobj", full)  # the disk full halfway
    with pytest.raises(FolderFilesError) as raised:
        await files.move(inbox, "scan.pdf", done)
    assert raised.value.reason.code is ReasonCode.FOLDER_IO_FAILED
    monkeypatch.setattr(shutil, "copyfileobj", copying)
    monkeypatch.setattr(os, "unlink", kept)  # the file stays though its folder is open
    with pytest.raises(FolderFilesError):
        await files.move(inbox, "scan.pdf", done)

    assert list(Path(done).iterdir()) == []
    assert world.read(inbox / "scan.pdf") == b"%PDF scan"


@_needs_permissions
@pytest.mark.skipif(not _SHM.is_dir(), reason="needs a tmpfs at /dev/shm")
async def test_a_move_to_another_file_system_copies_once(world: _World) -> None:
    """An absolute target on another mount, here a tmpfs, and a folder Lekto may only read."""
    inbox = world.root / "inbox"
    world.write(inbox / "scan.pdf", b"%PDF scan", modified_at=EARLY)
    assert os.stat(inbox).st_dev != os.stat(_SHM).st_dev
    done = PurePosixPath(_SHM / f"lekto-test-{uuid.uuid4().hex}")
    files = FilesystemFolderFiles()
    try:
        Path(inbox).chmod(0o555)
        for _ in range(3):
            with pytest.raises(FolderFilesError):
                await files.move(inbox, "scan.pdf", done)
        Path(inbox).chmod(0o755)
        await files.move(inbox, "scan.pdf", done)
        copies = sorted(path.name for path in Path(done).iterdir())
    finally:
        Path(inbox).chmod(0o755)
        shutil.rmtree(done, ignore_errors=True)

    assert copies == ["scan.pdf"]
