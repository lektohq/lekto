"""The files of the intake folders on the local file system, in a thread (`ports.folder_files`).

A share of SMB or NFS the host mounts into the container is read the same way. Links are left
out, files and folders alike: a link could lead out of the folder, or around in a circle. A
subfolder Lekto may not read, and a file gone while the folder is listed, are left out of a
listing; only the folder itself failing ends it. A move tries a rename and copies across file
systems (an absolute target on another mount).
"""

import asyncio
import errno
import logging
import os
import shutil
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from lekto.core.domain.folder_intake import FolderFile, left_out
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError

log = logging.getLogger(__name__)

_GONE = (FileNotFoundError, NotADirectoryError, IsADirectoryError)


class FilesystemFolderFiles(FolderFiles):
    async def check(self, path: PurePosixPath) -> FolderCheck:
        return await asyncio.to_thread(_check, Path(path))

    async def files(
        self, path: PurePosixPath, *, recursive: bool, left_out: Collection[str] = ()
    ) -> list[FolderFile]:
        return await asyncio.to_thread(_files, Path(path), recursive, frozenset(left_out))

    async def head(self, file: PurePosixPath, size: int) -> bytes:
        def read() -> bytes:
            with _reading(file), Path(file).open("rb") as opened:
                return opened.read(size)

        return await asyncio.to_thread(read)

    async def copy(self, file: PurePosixPath, to: Path) -> None:
        def copy() -> None:
            with _reading(file):
                shutil.copyfile(Path(file), to)

        await asyncio.to_thread(copy)

    async def delete(self, file: PurePosixPath) -> None:
        def delete() -> None:
            try:
                Path(file).unlink()
            except _GONE:
                pass
            except PermissionError:
                raise FolderFilesError(
                    because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(file.parent))
                ) from None
            except OSError as error:
                raise _io_failed(file, error) from None

        await asyncio.to_thread(delete)

    async def move(self, file: PurePosixPath, to: PurePosixPath) -> PurePosixPath:
        return await asyncio.to_thread(_move, Path(file), Path(to))


def _check(path: Path) -> FolderCheck:
    if not path.is_dir():
        return FolderCheck(exists=False)
    readable = os.access(path, os.R_OK | os.X_OK)
    writable = os.access(path, os.W_OK | os.X_OK)
    files = folders = 0
    if readable:
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    if left_out(entry.name) or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        folders += 1
                    elif entry.is_file(follow_symlinks=False):
                        files += 1
        except OSError:
            readable = False
    return FolderCheck(
        exists=True, readable=readable, writable=writable, files=files, folders=folders
    )


def _files(root: Path, recursive: bool, skipped: frozenset[str]) -> list[FolderFile]:
    found: list[FolderFile] = []
    try:
        _list(root, "", recursive, skipped, found)
    except _GONE:
        raise FolderFilesError(because(ReasonCode.FOLDER_MISSING, path=str(root))) from None
    except PermissionError:
        raise FolderFilesError(because(ReasonCode.FOLDER_NOT_READABLE, path=str(root))) from None
    except OSError as error:
        raise _io_failed(PurePosixPath(root), error) from None
    return sorted(found, key=lambda file: (file.modified_at, file.path))


def _list(
    folder: Path, prefix: str, recursive: bool, skipped: frozenset[str], found: list[FolderFile]
) -> None:
    """The files of `folder` (`prefix` below the root) into `found`; raises OSError only for
    `folder` itself."""
    with os.scandir(folder) as entries:
        for entry in entries:
            if left_out(entry.name) or entry.is_symlink():
                continue
            relative = f"{prefix}{entry.name}"
            try:
                if entry.is_dir(follow_symlinks=False):
                    if recursive and relative not in skipped:
                        _list(Path(entry.path), f"{relative}/", recursive, skipped, found)
                elif entry.is_file(follow_symlinks=False):
                    stat = entry.stat(follow_symlinks=False)
                    found.append(
                        FolderFile(
                            path=relative,
                            size=stat.st_size,
                            modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
                        )
                    )
            except OSError as error:
                # A subfolder Lekto may not read, a file gone meanwhile: the rest is read.
                log.info(
                    "left out of an intake folder",
                    extra={"path": entry.path, "detail": error.strerror},
                )


@contextmanager
def _reading(file: PurePosixPath) -> Iterator[None]:
    """Turns what goes wrong reading `file` into a FolderFilesError."""
    try:
        yield
    except _GONE:
        raise FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=file.name)) from None
    except PermissionError:
        raise FolderFilesError(because(ReasonCode.FOLDER_FILE_UNREADABLE, file=file.name)) from None
    except OSError as error:
        raise _io_failed(file, error) from None


def _move(file: Path, to: Path) -> PurePosixPath:
    if not file.is_file():
        raise FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=file.name))
    try:
        to.parent.mkdir(parents=True, exist_ok=True)
        target = _free(to)
        try:
            os.rename(file, target)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            shutil.copy2(file, target)  # another file system: copy, then delete
            file.unlink()
    except _GONE:
        raise FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=file.name)) from None
    except PermissionError as error:
        # Moving out needs the folder the file lies in writable, moving in the target's.
        folder = file.parent if error.filename == str(file) else to.parent
        raise FolderFilesError(because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(folder))) from None
    except OSError as error:
        raise _io_failed(PurePosixPath(to), error) from None
    return PurePosixPath(target)


def _free(to: Path) -> Path:
    """`to`, or with a number where a file has that name: `name (2).pdf`."""
    candidate, number = to, 1
    while candidate.exists() or candidate.is_symlink():
        number += 1
        candidate = to.with_name(f"{to.stem} ({number}){to.suffix}")
    return candidate


def _io_failed(path: PurePosixPath, error: OSError) -> FolderFilesError:
    detail = error.strerror or type(error).__name__
    return FolderFilesError(because(ReasonCode.FOLDER_IO_FAILED, path=str(path), detail=detail))
