"""The files of the intake folders: folders in the container Lekto reads files from
(`domain.intake_folders`).

First adapter: the local file system, in a thread; a share of SMB or NFS the host mounts into
the container is one too. A folder's path and a target are absolute in the container; a file
is named by its path relative to its folder. Links are left out, as are hidden and temporary
files and folders (`folder_intake.left_out`).

Nothing below a folder or a target is reached through a link, as people who write in the
folder may put one there after a listing: a file that is a link now, or lies below one, counts
as gone (`FOLDER_FILE_GONE`), and a move whose way into the target meets a link is refused
(`FOLDER_LINK`); a target in the folder lies below it. The folder's path and an absolute target
are taken as set up.

What goes wrong comes back as a `FolderFilesError` with a reason an admin can act on: the folder
missing, not readable or not writable, a file gone or not readable, a link, or the file
system's own error.
"""

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

from lekto.core.domain.errors import DomainError
from lekto.core.domain.folder_intake import FolderFile
from lekto.core.domain.reasons import Reason


class FolderFilesError(DomainError):
    """The file system did not do what was asked; `reason` says why (`FOLDER_...`)."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)


@dataclass(frozen=True)
class FolderCheck:
    """What is at a path: a folder (`exists`), whether Lekto may read and write in it, and the
    files and folders directly in it."""

    exists: bool
    readable: bool = False
    writable: bool = False
    files: int = 0
    folders: int = 0


class FolderFiles(Protocol):
    async def check(self, path: PurePosixPath) -> FolderCheck:
        """What is at `path`; nothing goes wrong: what cannot be read counts as not readable."""
        ...

    async def files(
        self, path: PurePosixPath, *, recursive: bool, left_out: Collection[str] = ()
    ) -> list[FolderFile]:
        """The files in the folder at `path`, with those of its subfolders where `recursive`,
        the earliest change first; paths relative to the folder. The subfolders `left_out`
        (relative to the folder) are left out with what they hold. FolderFilesError:
        `FOLDER_MISSING`, `FOLDER_NOT_READABLE`, `FOLDER_IO_FAILED`."""
        ...

    async def head(self, folder: PurePosixPath, path: str, size: int) -> bytes:
        """The first `size` bytes of the file `path` of the folder at `folder` (fewer if it is
        shorter). FolderFilesError: `FOLDER_FILE_GONE`, `FOLDER_FILE_UNREADABLE`,
        `FOLDER_IO_FAILED`."""
        ...

    async def copy(self, folder: PurePosixPath, path: str, to: Path) -> None:
        """Copy the file `path` of the folder at `folder` to `to`, a local file. FolderFilesError
        as `head`."""
        ...

    async def delete(self, folder: PurePosixPath, path: str) -> None:
        """Delete the file `path` of the folder at `folder`; one gone already counts as
        deleted. FolderFilesError: `FOLDER_NOT_WRITABLE`, `FOLDER_IO_FAILED`."""
        ...

    async def move(self, folder: PurePosixPath, path: str, to: PurePosixPath) -> PurePosixPath:
        """Move the file `path` of the folder at `folder` to the same path below the target
        `to`, making the folders on the way where they are missing; where a file has that name
        already, the name gets a number (`name (2).pdf`). The path it went to.
        FolderFilesError: `FOLDER_FILE_GONE`, `FOLDER_NOT_WRITABLE`, `FOLDER_LINK`,
        `FOLDER_IO_FAILED`."""
        ...
