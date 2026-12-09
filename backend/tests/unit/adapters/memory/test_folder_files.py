"""The intake folders in memory pass the contract and refuse as a file system does."""

from pathlib import PurePosixPath

import pytest

from lekto.adapters.outbound.memory import MemoryFolderFiles
from lekto.core.domain.reasons import ReasonCode
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError
from tests.contracts.folder_files import EARLY, FolderFilesContract

ROOT = PurePosixPath("/world")


class _World:
    root = ROOT

    def __init__(self, files: MemoryFolderFiles) -> None:
        self.write = files.write
        self.make_folder = files.make_folder
        self.read = files.read


@pytest.fixture
def memory_files() -> MemoryFolderFiles:
    return MemoryFolderFiles()


@pytest.fixture
def folder_files(memory_files: MemoryFolderFiles) -> FolderFiles:
    return memory_files


@pytest.fixture
def world(memory_files: MemoryFolderFiles) -> _World:
    return _World(memory_files)


class TestMemoryFolderFiles(FolderFilesContract):
    pass


async def test_what_lekto_may_not_read_or_write(memory_files: MemoryFolderFiles) -> None:
    inbox = ROOT / "inbox"
    memory_files.write(inbox / "a.pdf", b"a", modified_at=EARLY)
    memory_files.write(inbox / "closed" / "b.pdf", b"b", modified_at=EARLY)
    memory_files.write(inbox / "secret.pdf", b"s", modified_at=EARLY)
    memory_files.unreadable |= {inbox / "closed", inbox / "secret.pdf"}

    listed = [item.path for item in await memory_files.files(inbox, recursive=True)]
    assert listed == ["a.pdf", "secret.pdf"]
    with pytest.raises(FolderFilesError) as raised:
        await memory_files.head(inbox / "secret.pdf", 4)
    assert raised.value.reason.code is ReasonCode.FOLDER_FILE_UNREADABLE

    memory_files.unwritable.add(inbox)
    assert await memory_files.check(inbox) == FolderCheck(
        exists=True, readable=True, writable=False, files=2, folders=1
    )
    for change in (
        memory_files.delete(inbox / "a.pdf"),
        memory_files.move(inbox / "a.pdf", inbox / "x"),
    ):
        with pytest.raises(FolderFilesError) as raised:
            await change
        assert raised.value.reason.code is ReasonCode.FOLDER_NOT_WRITABLE

    memory_files.unreadable.add(inbox)
    with pytest.raises(FolderFilesError) as raised:
        await memory_files.files(inbox, recursive=True)
    assert raised.value.reason.code is ReasonCode.FOLDER_NOT_READABLE
