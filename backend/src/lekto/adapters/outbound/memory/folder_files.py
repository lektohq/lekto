"""The files of the intake folders in memory, for tests and the memory container
(`ports.folder_files`).

Files by their absolute path with content and time of change; a folder exists where one was
made or a file lies below it. A test makes a folder unreadable or unwritable to see what the
file system's refusal does.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from lekto.core.domain.folder_intake import FolderFile, left_out
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.folder_files import FolderCheck, FolderFiles, FolderFilesError


@dataclass
class MemoryFile:
    data: bytes
    modified_at: datetime


@dataclass
class MemoryFolderFiles(FolderFiles):
    files_by_path: dict[PurePosixPath, MemoryFile] = field(default_factory=dict)
    folders: set[PurePosixPath] = field(default_factory=set)
    unreadable: set[PurePosixPath] = field(default_factory=set)  # folders and files
    unwritable: set[PurePosixPath] = field(default_factory=set)  # folders

    def write(self, path: PurePosixPath | str, data: bytes, *, modified_at: datetime) -> None:
        """Put a file at `path`, with the folders on the way."""
        path = PurePosixPath(path)
        self.files_by_path[path] = MemoryFile(data, modified_at)
        self.folders.update(path.parents)

    def make_folder(self, path: PurePosixPath | str) -> None:
        path = PurePosixPath(path)
        self.folders.update((path, *path.parents))

    def read(self, path: PurePosixPath | str) -> bytes | None:
        found = self.files_by_path.get(PurePosixPath(path))
        return None if found is None else found.data

    async def check(self, path: PurePosixPath) -> FolderCheck:
        if path not in self.folders:
            return FolderCheck(exists=False)
        readable = path not in self.unreadable
        children = self._children(path) if readable else ([], [])
        return FolderCheck(
            exists=True,
            readable=readable,
            writable=path not in self.unwritable,
            files=len(children[0]),
            folders=len(children[1]),
        )

    async def files(
        self, path: PurePosixPath, *, recursive: bool, left_out: Collection[str] = ()
    ) -> list[FolderFile]:
        if path not in self.folders:
            raise FolderFilesError(because(ReasonCode.FOLDER_MISSING, path=str(path)))
        if path in self.unreadable:
            raise FolderFilesError(because(ReasonCode.FOLDER_NOT_READABLE, path=str(path)))
        found: list[FolderFile] = []
        pending = [path]
        while pending:
            folder = pending.pop()
            files, folders = self._children(folder)
            for file in files:
                entry = self.files_by_path[file]
                found.append(
                    FolderFile(
                        path=file.relative_to(path).as_posix(),
                        size=len(entry.data),
                        modified_at=entry.modified_at,
                    )
                )
            if recursive:
                pending.extend(
                    sub
                    for sub in folders
                    if sub.relative_to(path).as_posix() not in left_out
                    and sub not in self.unreadable
                )
        return sorted(found, key=lambda file: (file.modified_at, file.path))

    async def head(self, folder: PurePosixPath, path: str, size: int) -> bytes:
        return self._readable(folder / path).data[:size]

    async def copy(self, folder: PurePosixPath, path: str, to: Path) -> None:
        to.write_bytes(self._readable(folder / path).data)

    async def delete(self, folder: PurePosixPath, path: str) -> None:
        file = folder / path
        if file not in self.files_by_path:
            return
        if file.parent in self.unwritable:
            raise FolderFilesError(because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(file.parent)))
        del self.files_by_path[file]

    async def move(self, folder: PurePosixPath, path: str, to: PurePosixPath) -> PurePosixPath:
        file, wanted = folder / path, to / path
        if file not in self.files_by_path:
            raise FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=file.name))
        for place in (file.parent, *(item for item in wanted.parents if item in self.folders)):
            if place in self.unwritable:
                raise FolderFilesError(because(ReasonCode.FOLDER_NOT_WRITABLE, path=str(place)))
        target, number = wanted, 1
        while target in self.files_by_path:
            number += 1
            target = wanted.with_name(f"{wanted.stem} ({number}){wanted.suffix}")
        self.files_by_path[target] = self.files_by_path.pop(file)
        self.folders.update(target.parents)
        return target

    def _children(self, folder: PurePosixPath) -> tuple[list[PurePosixPath], list[PurePosixPath]]:
        """The files and folders directly in `folder`; hidden and temporary ones left out."""
        files = [
            path for path in self.files_by_path if path.parent == folder and not left_out(path.name)
        ]
        folders = [
            path
            for path in self.folders
            if path.parent == folder and path != folder and not left_out(path.name)
        ]
        return files, folders

    def _readable(self, file: PurePosixPath) -> MemoryFile:
        found = self.files_by_path.get(file)
        if found is None:
            raise FolderFilesError(because(ReasonCode.FOLDER_FILE_GONE, file=file.name))
        if file in self.unreadable:
            raise FolderFilesError(because(ReasonCode.FOLDER_FILE_UNREADABLE, file=file.name))
        return found
