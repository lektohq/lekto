"""Intake folders: the intake channel folder (`.knowledge/plans/intake-folder.md`).

Admins set up folders that Lekto reads files from, every `interval`: a path in the container
(mounted into it; a share of SMB or NFS the host mounts), with its subfolders or without. What a
file brings in, for whom and where, the folder rules decide; a file no rule takes goes by the
folder's `fallback`: nothing (it stays until a rule takes it), or everything for one person.
When that person is deleted or deactivated, Lekto sets the fallback to nothing and keeps why
(`fallback_reason`) until an admin chooses the fallback anew.

After Lekto took a file it deletes it, or moves it to `move_to`; a file it cannot take goes to
`failed_to`. Both are a path relative to the folder (the default, `done` and `failed`; reading
leaves them out) or an absolute one elsewhere in the container. Neither the folder nor a target
overlaps Lekto's own data (`own_clash`).

`status` is what the last runs found: when Lekto last tried and last succeeded, why the last
attempt failed (a reason), how many files and documents it has taken, and the latest file it
could not take or not delete or move.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import PurePosixPath

from lekto.core.domain.changes import UNSET, Unset, apply_changes
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import IntakeFolderId, UserId, new_id
from lekto.core.domain.intake import MAX_INTERVAL, MIN_INTERVAL, Fallback
from lekto.core.domain.reasons import Reason
from lekto.core.domain.validation import require_utc

MAX_NAME = 100
MAX_PATH = 1000  # characters of a path
DEFAULT_INTERVAL = timedelta(minutes=1)
DEFAULT_MOVE_TO = "done"
DEFAULT_FAILED_TO = "failed"


class AfterTaking(StrEnum):
    """What becomes of a file once Lekto took it: deleted, or moved to the folder's `move_to`."""

    DELETE = "delete"
    MOVE = "move"


@dataclass(frozen=True, kw_only=True)
class IntakeFolderStatus:
    """What the runs of a folder found; nothing before the first."""

    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    error: Reason | None = None  # why the last attempt failed; none after a success
    files: int = 0  # files taken in
    documents: int = 0  # documents made from them
    file_failed_at: datetime | None = None  # when a file last could not be taken, moved or deleted
    file_failed: Reason | None = None  # which and why


@dataclass(frozen=True, kw_only=True)
class IntakeFolderChanges:
    """A change of a folder; parts left UNSET stay as they are. `fallback_user_id` counts only
    with `EVERYTHING`: otherwise it is cleared."""

    name: str | Unset = UNSET
    path: str | Unset = UNSET
    recursive: bool | Unset = UNSET
    interval: timedelta | Unset = UNSET
    fallback: Fallback | Unset = UNSET
    fallback_user_id: UserId | Unset | None = UNSET
    after: AfterTaking | Unset = UNSET
    move_to: str | Unset = UNSET
    failed_to: str | Unset = UNSET
    enabled: bool | Unset = UNSET


@dataclass(kw_only=True)
class IntakeFolder:
    id: IntakeFolderId
    name: str
    path: str  # absolute, without a slash at the end
    recursive: bool  # its subfolders too
    interval: timedelta
    fallback: Fallback
    fallback_user_id: UserId | None  # with `EVERYTHING`
    after: AfterTaking
    move_to: str  # relative to `path`, or absolute
    failed_to: str  # likewise
    enabled: bool
    status: IntakeFolderStatus
    created_at: datetime
    updated_at: datetime
    fallback_reason: Reason | None = None  # why Lekto set the fallback to nothing (`drop_fallback`)
    version: int = 0

    @classmethod
    def create(
        cls,
        *,
        name: str,
        path: str,
        recursive: bool = True,
        interval: timedelta = DEFAULT_INTERVAL,
        fallback: Fallback = Fallback.NOTHING,
        fallback_user_id: UserId | None = None,
        after: AfterTaking = AfterTaking.DELETE,
        move_to: str = DEFAULT_MOVE_TO,
        failed_to: str = DEFAULT_FAILED_TO,
        enabled: bool = True,
        now: datetime,
        id: IntakeFolderId | None = None,
    ) -> IntakeFolder:
        require_utc(now, "now")
        folder = cls(
            id=id or IntakeFolderId(new_id()),
            name=name,
            path=path,
            recursive=recursive,
            interval=interval,
            fallback=fallback,
            fallback_user_id=fallback_user_id,
            after=after,
            move_to=move_to,
            failed_to=failed_to,
            enabled=enabled,
            status=IntakeFolderStatus(),
            created_at=now,
            updated_at=now,
        )
        folder._normalise()
        return folder

    def change(self, changes: IntakeFolderChanges, *, now: datetime) -> None:
        """Apply `changes`; ValidationError if the result is not a valid folder (nothing is
        changed then). Choosing the fallback clears why Lekto dropped it."""
        require_utc(now, "now")
        apply_changes(self, changes, self._normalise)
        if changes.fallback is not UNSET or changes.fallback_user_id is not UNSET:
            self.fallback_reason = None
        self.updated_at = now

    def drop_fallback(self, reason: Reason, *, now: datetime) -> None:
        """Take nothing without a rule from now on, and keep why: the person the fallback took
        everything for is gone."""
        require_utc(now, "now")
        self.fallback, self.fallback_user_id = Fallback.NOTHING, None
        self.fallback_reason = reason
        self.updated_at = now

    def record(self, status: IntakeFolderStatus) -> None:
        """What a run found (no change of the settings: `updated_at` stays)."""
        self.status = status

    def target(self, to: str) -> PurePosixPath:
        """Where `move_to` or `failed_to` lies in the container."""
        return target_of(self.path, to)

    @property
    def left_out(self) -> tuple[str, ...]:
        """The paths below the folder that reading leaves out: the targets that lie in it,
        relative to it."""
        root = PurePosixPath(self.path)
        found: list[str] = []
        for to in (self.move_to, self.failed_to):
            target = self.target(to)
            if target.is_relative_to(root) and target != root:
                found.append(target.relative_to(root).as_posix())
        return tuple(dict.fromkeys(found))

    def _normalise(self) -> None:
        self.name = self.name.strip()
        if not self.name or len(self.name) > MAX_NAME:
            raise ValidationError(f"name: 1 to {MAX_NAME} characters")
        self.path = folder_path(self.path)
        if not MIN_INTERVAL <= self.interval <= MAX_INTERVAL:
            raise ValidationError("interval: from one minute to one day")
        self.move_to = target_path(self.move_to, "move_to")
        self.failed_to = target_path(self.failed_to, "failed_to")
        for label, to in (("move_to", self.move_to), ("failed_to", self.failed_to)):
            target = self.target(to)
            if PurePosixPath(self.path).is_relative_to(target):
                raise ValidationError(f"{label}: not the folder itself or one above it")
        if self.fallback is not Fallback.EVERYTHING:
            self.fallback_user_id = None
        elif self.fallback_user_id is None:
            raise ValidationError("fallback_user_id: the person everything is taken for")


def folder_path(value: str) -> str:
    """The absolute path of a folder in the container, without a slash at the end: no `.` or
    `..` level, not `/` itself. ValidationError otherwise."""
    value = value.strip()
    if not value.startswith("/"):
        raise ValidationError("path: an absolute path in the container, such as /inbox")
    return _clean(value, "path")


def target_path(value: str, label: str) -> str:
    """A target as stored: relative to the folder (no `/` at the start) or absolute, without a
    slash at the end, no `.` or `..` level. ValidationError otherwise."""
    value = value.strip()
    if not value.strip("/"):
        raise ValidationError(f"{label}: a folder, such as {DEFAULT_MOVE_TO}")
    return _clean(value, label)


def target_of(path: str, to: str) -> PurePosixPath:
    """Where the target `to` of the folder at `path` lies."""
    return PurePosixPath(path, to)


def _clean(value: str, label: str) -> str:
    levels = [level for level in value.split("/") if level]
    if not levels:
        raise ValidationError(f"{label}: not / itself")
    if any(level in (".", "..") for level in levels):
        raise ValidationError(f"{label}: no . or .. in a path")
    cleaned = ("/" if value.startswith("/") else "") + "/".join(levels)
    if len(cleaned) > MAX_PATH:
        raise ValidationError(f"{label}: at most {MAX_PATH} characters")
    return cleaned


def overlapping(path: str, other: str) -> bool:
    """Whether one of two folders lies in the other (or both are one): reading both would take
    a file twice."""
    one, two = PurePosixPath(path), PurePosixPath(other)
    return one.is_relative_to(two) or two.is_relative_to(one)


def own_clash(folder: IntakeFolder, own: Iterable[PurePosixPath]) -> tuple[str, str] | None:
    """Where the folder or one of its targets overlaps a path of Lekto's own data (`own`: the
    stored files, the database, the configuration): that path of the folder's and Lekto's one.
    Reading or moving there would take Lekto's own files. None if they keep apart."""
    paths = [
        folder.path,
        *(folder.target(to).as_posix() for to in (folder.move_to, folder.failed_to)),
    ]
    for path in dict.fromkeys(paths):
        for mine in own:
            if overlapping(path, mine.as_posix()):
                return path, mine.as_posix()
    return None


def clash(folder: IntakeFolder, other: IntakeFolder) -> str | None:
    """Where reading one of two folders would take a file of the other: the path of `folder`
    (it lies in `other`, or holds it) or one of its targets elsewhere in the container (it lies
    in `other`, or holds it); also where a target of `other` lies in `folder`. None if they keep
    apart. A target in its own folder is left out of reading there."""
    if overlapping(folder.path, other.path):
        return folder.path
    for one, two in ((folder, other), (other, folder)):
        own = PurePosixPath(one.path)
        for to in (one.move_to, one.failed_to):
            target = one.target(to)
            if not target.is_relative_to(own) and overlapping(target.as_posix(), two.path):
                return target.as_posix() if one is folder else folder.path
    return None
