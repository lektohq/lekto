"""The files of the intake folders on the local file system, in a thread (`ports.folder_files`).

A share of SMB or NFS the host mounts into the container is read the same way. Links are left
out, files and folders alike: a link could lead out of the folder, or around in a circle. A
subfolder Lekto may not read, and a file gone while the folder is listed, are left out of a
listing; only the folder itself failing ends it.

Nothing below a folder or a target is reached through a link, also where one took the place of
a file or a folder after the listing: each level is opened from the one above it without
following a link (`O_NOFOLLOW`), and the file is read, deleted or moved from there. The folder's
path and an absolute target are taken as set up. A move tries a rename and copies across file
systems (an absolute target on another mount): only a file its folder lets go, through a hidden
part file, so that no run leaves a copy beside a file that stays.
"""

import asyncio
import errno
import logging
import os
import secrets
import shutil
import stat
from collections.abc import Collection, Iterator, Sequence
from contextlib import ExitStack, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from lekto.core.domain.folder_intake import FolderFile, left_out
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError

log = logging.getLogger(__name__)

_GONE = (FileNotFoundError, NotADirectoryError, IsADirectoryError)
_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_BELOW = _FOLDER | os.O_NOFOLLOW  # a level below the folder or the target
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC  # no waiting at a pipe


class FilesystemFolderFiles(FolderFiles):
    async def check(self, path: PurePosixPath) -> FolderCheck:
        return await asyncio.to_thread(_check, Path(path))

    async def files(
        self, path: PurePosixPath, *, recursive: bool, left_out: Collection[str] = ()
    ) -> list[FolderFile]:
        return await asyncio.to_thread(_files, Path(path), recursive, frozenset(left_out))

    async def head(self, folder: PurePosixPath, path: str, size: int) -> bytes:
        def read() -> bytes:
            with _reading(Path(folder), PurePosixPath(path)) as opened:
                return opened.read(size)

        return await asyncio.to_thread(read)

    async def copy(self, folder: PurePosixPath, path: str, to: Path) -> None:
        def copy() -> None:
            with _reading(Path(folder), PurePosixPath(path)) as opened, to.open("wb") as copied:
                shutil.copyfileobj(opened, copied)

        await asyncio.to_thread(copy)

    async def delete(self, folder: PurePosixPath, path: str) -> None:
        await asyncio.to_thread(_delete, Path(folder), PurePosixPath(path))

    async def move(self, folder: PurePosixPath, path: str, to: PurePosixPath) -> PurePosixPath:
        return await asyncio.to_thread(_move, Path(folder), PurePosixPath(path), Path(to))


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


class _LinkError(Exception):
    """A link at `path`, below a folder or a target."""

    def __init__(self, path: Path) -> None:
        super().__init__(str(path))
        self.path = path


def _open_folder(base: Path, levels: Sequence[str], *, make: bool = False) -> int:
    """A descriptor of the folder `base`/`levels`: `base` as it is set up, each level below it
    opened from the one above without following a link (`_LinkError` where one is). With `make`,
    missing folders are made, `base` with the folders above it. OSError for the rest."""
    if make:
        base.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(base, _FOLDER)
    try:
        for index, level in enumerate(levels):
            if make:
                with suppress(FileExistsError):
                    os.mkdir(level, dir_fd=descriptor)
            try:
                inner = os.open(level, _BELOW, dir_fd=descriptor)
            except OSError:
                if _is_link(level, descriptor):
                    raise _LinkError(base.joinpath(*levels[: index + 1])) from None
                raise
            os.close(descriptor)
            descriptor = inner
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _is_link(name: str, folder: int) -> bool:
    try:
        return stat.S_ISLNK(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode)
    except OSError:
        return False


def _is_file(name: str, folder: int) -> bool:
    """Whether `name` in `folder` is a file, not a link or anything else."""
    try:
        return stat.S_ISREG(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode)
    except _GONE:
        return False


def _gone(path: PurePosixPath) -> FolderFilesError:
    return FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=path.name))


@contextmanager
def _reading(folder: Path, path: PurePosixPath) -> Iterator[BinaryIO]:
    """The file `path` of `folder`, open to read. What goes wrong comes as a FolderFilesError;
    a file that is a link now, or lies below one, counts as gone."""
    try:
        parent = _open_folder(folder, path.parent.parts)
        try:
            descriptor = os.open(path.name, _FILE, dir_fd=parent)
        finally:
            os.close(parent)
        with os.fdopen(descriptor, "rb") as opened:
            if not stat.S_ISREG(os.fstat(opened.fileno()).st_mode):
                raise _gone(path)
            yield opened
    except (_LinkError, *_GONE):
        raise _gone(path) from None
    except PermissionError:
        raise FolderFilesError(because(ReasonCode.FOLDER_FILE_UNREADABLE, file=path.name)) from None
    except OSError as error:
        if error.errno == errno.ELOOP:  # the file is a link now
            raise _gone(path) from None
        raise _io_failed(PurePosixPath(folder, path), error) from None


def _delete(folder: Path, path: PurePosixPath) -> None:
    """Delete the file; one gone, or no file any more (a link in its place), counts as
    deleted."""
    where = folder.joinpath(*path.parent.parts)
    try:
        parent = _open_folder(folder, path.parent.parts)
    except (_LinkError, *_GONE):
        return
    except OSError as error:
        raise _io_failed(PurePosixPath(where), error) from None
    try:
        if _is_file(path.name, parent):
            os.unlink(path.name, dir_fd=parent)
    except _GONE:
        pass
    except PermissionError:
        raise FolderFilesError(because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(where))) from None
    except OSError as error:
        raise _io_failed(PurePosixPath(folder, path), error) from None
    finally:
        os.close(parent)


def _move(folder: Path, path: PurePosixPath, to: Path) -> PurePosixPath:
    """Move the file `path` of `folder` to the same path below `to`. Nothing below the folder or
    the target is reached through a link: a target in the folder lies below it."""
    levels = path.parent.parts
    base, above = (folder, to.relative_to(folder).parts) if to.is_relative_to(folder) else (to, ())
    into = to.joinpath(*levels)  # the folder it goes into
    with ExitStack() as closing:
        try:
            source = _open_folder(folder, levels)
        except (_LinkError, *_GONE):
            raise _gone(path) from None
        except OSError as error:
            raise _io_failed(PurePosixPath(folder, path), error) from None
        closing.callback(os.close, source)
        try:
            if not _is_file(path.name, source):
                raise _gone(path)
            target = _open_folder(base, (*above, *levels), make=True)
            closing.callback(os.close, target)
            name = _free(path.name, target)
            try:
                os.rename(path.name, name, src_dir_fd=source, dst_dir_fd=target)
            except OSError as error:
                if error.errno != errno.EXDEV:
                    raise
                _copy_across(path.name, source, name, target)
        except _LinkError as link:
            raise FolderFilesError(because(ReasonCode.FOLDER_LINK, path=str(link.path))) from None
        except _GONE:
            raise _gone(path) from None
        except PermissionError:
            # Moving out needs the folder the file lies in writable, moving in the target's.
            writable = os.access(".", os.W_OK | os.X_OK, dir_fd=source)
            unwritable = into if writable else folder.joinpath(*levels)
            raise FolderFilesError(
                because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(unwritable))
            ) from None
        except OSError as error:
            raise _io_failed(PurePosixPath(into), error) from None
    return PurePosixPath(into, name)


def _copy_across(name: str, source: int, copy: str, target: int) -> None:
    """Another file system: copy `name` of the folder `source`, with its time of change, to a
    hidden part file in `target` (`.lekto-….part`, which no listing shows), delete `name`, then
    name the copy `copy`. A file its folder will not let go is not copied at all, and a copy
    left half or beside a file that stays is removed: a run that tries again makes no second
    one."""
    if not os.access(".", os.W_OK | os.X_OK, dir_fd=source):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    part = f".lekto-{secrets.token_hex(8)}.part"
    try:
        with ExitStack() as closing:
            read = closing.enter_context(os.fdopen(os.open(name, _FILE, dir_fd=source), "rb"))
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            made = os.open(part, flags, 0o644, dir_fd=target)
            written = closing.enter_context(os.fdopen(made, "wb"))
            shutil.copyfileobj(read, written)
            written.flush()
            found = os.fstat(read.fileno())
            with suppress(OSError):  # a share that keeps no times or modes still takes the file
                os.fchmod(written.fileno(), stat.S_IMODE(found.st_mode))
                os.utime(written.fileno(), ns=(found.st_atime_ns, found.st_mtime_ns))
            os.fsync(written.fileno())  # whole on the disk before the file goes
        os.unlink(name, dir_fd=source)
    except BaseException:
        with suppress(OSError):
            os.unlink(part, dir_fd=target)
        raise
    os.rename(part, copy, src_dir_fd=target, dst_dir_fd=target)


def _free(name: str, folder: int) -> str:
    """`name`, or with a number where something in `folder` has that name: `name (2).pdf`."""
    stem, suffix = PurePosixPath(name).stem, PurePosixPath(name).suffix
    candidate, number = name, 1
    while _taken(candidate, folder):
        number += 1
        candidate = f"{stem} ({number}){suffix}"
    return candidate


def _taken(name: str, folder: int) -> bool:
    try:
        os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def _io_failed(path: PurePosixPath, error: OSError) -> FolderFilesError:
    detail = error.strerror or type(error).__name__
    return FolderFilesError(because(ReasonCode.FOLDER_IO_FAILED, path=str(path), detail=detail))
