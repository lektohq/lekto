"""Files written beside their place, which a reader sees whole or not at all."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def beside(path: Path, ending: str = ".tmp") -> Path:
    """A path in the folder of `path` that no other run takes: hidden (it starts with a dot),
    named after it, with `ending`."""
    return path.with_name(f".{path.name}.{uuid.uuid4().hex}{ending}")


@contextmanager
def atomic_target(path: Path, *, durable: bool = False) -> Iterator[Path]:
    """Where the `with` block writes the file for `path` (`beside`): it takes the place of
    `path` as the block ends, and is removed if the block fails. With `durable`, it is on the
    disk before it does, and its name after (`fsync`)."""
    temporary = beside(path)
    try:
        yield temporary
        if durable:
            _fsync(temporary)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    if durable:
        _fsync_directory(path.parent)


def _fsync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _fsync_directory(directory: Path) -> None:
    """Make the rename durable. Not every platform can open directories; skip it there."""
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
