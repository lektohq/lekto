"""Adapters on the local file system: the object store (an equal alternative to S3) and the
files of the intake folders."""

from lekto.adapters.outbound.filesystem.folder_files import FilesystemFolderFiles
from lekto.adapters.outbound.filesystem.object_store import FilesystemObjectStore

__all__ = ["FilesystemFolderFiles", "FilesystemObjectStore"]
