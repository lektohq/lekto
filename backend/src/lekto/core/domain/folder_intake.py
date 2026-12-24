"""What Lekto takes from an intake folder (`.knowledge/plans/intake-folder.md`).

A file is taken once it stands still: seen at two runs at least `STABLE_AFTER` apart with the
same size and time of change (a scanner still writing it, a copy over the network, changes
them). Hidden and temporary files and the folder's own targets are left out. Each file Lekto
looked at has a record: what became of it (taken, no rule, known already, failed), the rule,
the document, and where the file went (deleted, moved). The record of a file is the same at
every run while its path, size and time of change stay; a file no rule took stays and is asked
again at every run, the fallback too.

Why it is built so: `.knowledge/plans/intake-folder.md`.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import PurePosixPath
from uuid import UUID, uuid5

from lekto.core.domain import media_types
from lekto.core.domain.ids import (
    DocumentId,
    FolderRecordId,
    FolderRuleId,
    IntakeFolderId,
    SpaceId,
    UserId,
)
from lekto.core.domain.reasons import Reason
from lekto.core.domain.text_match import PathMatches, TextOp, text_holds
from lekto.core.domain.validation import require_utc

STABLE_AFTER = timedelta(seconds=30)
"""How long a file stands still, seen at two runs, before Lekto takes it."""
KEPT_RECORDS = 1000
"""A folder's records Lekto keeps, the latest; a file no rule took keeps its record while it lies
in the folder."""

_TEMPORARY_SUFFIXES = (".tmp", ".temp", ".part", ".partial", ".crdownload", ".download", ".swp")


def left_out(name: str) -> bool:
    """A file or folder reading leaves out: hidden (`.name`), a temporary file (`~name`,
    `name~`, `*.tmp`, `*.part`, …) or what a system leaves behind (`Thumbs.db`,
    `desktop.ini`)."""
    folded = name.casefold()
    return (
        name.startswith((".", "~", "$"))
        or name.endswith("~")
        or folded.endswith(_TEMPORARY_SUFFIXES)
        or folded in {"thumbs.db", "desktop.ini"}
    )


class FileType(StrEnum):
    """What kind of file it is, as a folder rule looks at it: by its content."""

    PDF = "pdf"
    IMAGE = "image"
    MAIL = "mail"


def file_type(head: bytes) -> FileType | None:
    """The kind of a file starting with `head`; None for one Lekto does not take."""
    media_type = media_types.detect(head[: media_types.SNIFF_SIZE])
    if media_type is None:
        return None
    if media_type == media_types.PDF:
        return FileType.PDF
    if media_type == media_types.EML:
        return FileType.MAIL
    return FileType.IMAGE if media_type.startswith("image/") else None


@dataclass(frozen=True)
class FolderFile:
    """A file in a folder: its path relative to the folder (levels joined by `/`), size and time
    of its last change."""

    path: str
    size: int
    modified_at: datetime

    @property
    def subfolder(self) -> str:
        """The folder it lies in below the folder; empty directly in it."""
        return subfolder_of(self.path)

    @property
    def filename(self) -> str:
        return PurePosixPath(self.path).name


def subfolder_of(path: str) -> str:
    parent = PurePosixPath(path).parent.as_posix()
    return "" if parent == "." else parent


@dataclass(frozen=True)
class FolderSighting:
    """A file as a run saw it, not taken yet: from when on it stood still as it is."""

    path: str
    size: int
    modified_at: datetime
    seen_at: datetime

    def stands_still(self, file: FolderFile, now: datetime) -> bool:
        """Whether `file` is unchanged since this sighting and `STABLE_AFTER` has passed."""
        return (file.size, file.modified_at) == (
            self.size,
            self.modified_at,
        ) and now - self.seen_at >= STABLE_AFTER


@dataclass(frozen=True, kw_only=True)
class PathFacts:
    """Where a file lay in an intake folder, as the conditions of both kinds of rule look at it
    (`FolderFacts`, `rule_conditions.FolderOf`): the subfolder below it (empty: directly in it)
    and the file's name. `matches`: the patterns of the rules on them, computed beforehand
    (`PathMatches`, by `paths`)."""

    subfolder: str
    filename: str
    matches: PathMatches = field(default_factory=dict)

    @property
    def paths(self) -> dict[str, str]:
        """What a condition compares or a pattern runs against, by its trait."""
        return {"subfolder": self.subfolder, "filename": self.filename}

    def holds(self, trait: str, op: str, wanted: str) -> bool:
        """Whether a condition on one of `paths` holds; an empty one holds none."""
        text = self.paths[trait]
        if op == TextOp.MATCHES:
            return bool(text) and self.matches.get((trait, wanted), False)
        return bool(text) and text_holds(op, text, wanted)


@dataclass(frozen=True, kw_only=True)
class FolderFacts(PathFacts):
    """What the conditions of a folder rule look at in a file."""

    file_type: FileType | None


@dataclass(frozen=True, kw_only=True)
class FolderDecision:
    """What becomes of a file: taken for `user` (into `space`, else their personal one). `rule`
    and `rule_id`: the rule that decided; None for the folder's fallback."""

    user_id: UserId
    space_id: SpaceId | None = None
    rule: str | None = None
    rule_id: FolderRuleId | None = None


class FolderOutcome(StrEnum):
    """What became of a file."""

    TAKEN = "taken"  # a document made
    NO_RULE = "no_rule"  # no rule took it, and the fallback takes nothing: it stays
    KNOWN = "known"  # Lekto has that file already
    FAILED = "failed"  # it could not be taken (moved to the folder's `failed_to`)


class FileAfter(StrEnum):
    """Where the file went."""

    DELETED = "deleted"
    MOVED = "moved"  # to `FolderRecord.moved_to`


DONE_OUTCOMES = frozenset({FolderOutcome.TAKEN, FolderOutcome.KNOWN, FolderOutcome.FAILED})
"""What became of a file that leaves the folder: deleted or moved."""


# The namespace of the records' ids (UUID v5); it never changes.
_RECORDS = UUID("5d3e2a8c-1f0b-5c47-9a65-2b9f0d4e7c13")


def record_id(folder: IntakeFolderId, file: FolderFile) -> FolderRecordId:
    """The id of the record of `file`: the same at every run while its path, size and time of
    change stay."""
    key = json.dumps([str(folder), file.path, file.size, file.modified_at.isoformat()])
    return FolderRecordId(uuid5(_RECORDS, key))


@dataclass(kw_only=True)
class FolderRecord:
    """A file Lekto looked at in a folder, and what became of it."""

    id: FolderRecordId
    folder_id: IntakeFolderId
    path: str
    size: int
    modified_at: datetime
    file_type: FileType | None
    outcome: FolderOutcome
    reason: Reason | None = None
    rule: str | None = None
    rule_id: FolderRuleId | None = None
    document_id: DocumentId | None = None
    """The document made of it, or the one Lekto had (`KNOWN`)."""
    read_at: datetime
    """When Lekto first looked at it."""
    decided_at: datetime | None = None
    """When a rule or the fallback took it: at once, or later, at a run after a rule came."""
    after: FileAfter | None = None
    """Where the file went; none while it lies in the folder."""
    moved_to: str | None = None
    """Its path after a move: relative to the folder, or absolute."""
    gone_at: datetime | None = None
    """When a run found the file no longer in the folder while it waited (no rule took it) or
    was leaving (`leaving`)."""
    after_failed_at: datetime | None = None
    """When deleting or moving it first failed: the admins hear of it then, not again at each
    run that tries anew."""

    def __post_init__(self) -> None:
        require_utc(self.read_at, "read_at")

    @property
    def subfolder(self) -> str:
        return subfolder_of(self.path)

    @property
    def filename(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def facts(self) -> FolderFacts:
        return FolderFacts(
            subfolder=self.subfolder, filename=self.filename, file_type=self.file_type
        )

    @property
    def later(self) -> bool:
        """Whether a later run took it: a rule switched on after it came."""
        return self.decided_at is not None and self.decided_at > self.read_at

    @property
    def waiting(self) -> bool:
        """Whether a rule may still take it: no rule took it and it lies in the folder."""
        return self.outcome is FolderOutcome.NO_RULE and self.gone_at is None

    @property
    def leaving(self) -> bool:
        """Whether it should have left the folder but lies there still: deleting or moving it
        failed. The next run tries again."""
        return self.outcome in DONE_OUTCOMES and self.after is None and self.gone_at is None

    @property
    def present(self) -> bool:
        """Whether the file lies in the folder still, as far as Lekto knows: waiting or
        leaving."""
        return self.after is None and self.gone_at is None


@dataclass(kw_only=True)
class FolderOrigin:
    """Where a document came from: the file, the folder and the rule that took it."""

    document_id: DocumentId
    record_id: FolderRecordId
    folder_id: IntakeFolderId
    folder: str
    rule: str | None
    path: str
    read_at: datetime

    @property
    def id(self) -> DocumentId:
        return self.document_id

    @property
    def subfolder(self) -> str:
        return subfolder_of(self.path)

    @property
    def filename(self) -> str:
        return PurePosixPath(self.path).name
