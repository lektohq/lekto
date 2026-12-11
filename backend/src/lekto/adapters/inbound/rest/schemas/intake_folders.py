"""Intake folders Lekto reads files from."""

from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from lekto.adapters.inbound.rest.schemas.common import following_offset
from lekto.adapters.inbound.rest.schemas.intake import IntakeRuleRefOut
from lekto.adapters.inbound.schemas import DocumentRefOut, ReasonOut, RequestBody
from lekto.core.domain.changes import UNSET
from lekto.core.domain.folder_intake import KEPT_RECORDS, FileAfter, FileType, FolderOutcome
from lekto.core.domain.ids import UserId
from lekto.core.domain.intake import MAX_INTERVAL, MIN_INTERVAL, Fallback
from lekto.core.domain.intake_folders import (
    MAX_NAME,
    MAX_PATH,
    AfterTaking,
    IntakeFolder,
    IntakeFolderChanges,
)
from lekto.core.services.intake_folders import (
    FilesPage,
    FileSummary,
    FileView,
    PathCheck,
    PathRole,
)

_MINUTE = timedelta(minutes=1)

PATH_HELP = (
    "The folder's absolute path in the container, such as `/inbox`: a folder mounted into it, "
    "or a share the host mounts. Not `/` itself, no `.` or `..`."
)
FALLBACK_HELP = (
    "What a file no folder rule takes brings in: `nothing` (it stays in the folder until a rule "
    "takes it), or `everything` for the person `fallback_user_id`."
)
AFTER_HELP = "What becomes of a file once taken: `delete`, or `move` to `move_to`."
TARGET_HELP = (
    "A folder relative to the folder (reading leaves it out), or an absolute path elsewhere in "
    "the container; Lekto makes it when it first moves a file there, keeping the subfolder."
)


def _minutes(value: timedelta) -> int:
    return int(value / _MINUTE)


class _Settings(RequestBody):
    """What a folder does, beside its name and path."""

    recursive: bool | None = Field(default=None, description="Its subfolders too.")
    interval_minutes: int | None = Field(
        default=None,
        ge=_minutes(MIN_INTERVAL),
        le=_minutes(MAX_INTERVAL),
        description="Minutes between two runs.",
    )
    fallback: Fallback | None = Field(default=None, description=FALLBACK_HELP)
    fallback_user_id: UUID | None = Field(default=None, description="With `fallback: everything`.")
    after: AfterTaking | None = Field(default=None, description=AFTER_HELP)
    move_to: str | None = Field(
        default=None, min_length=1, max_length=MAX_PATH, description=f"With `move`. {TARGET_HELP}"
    )
    failed_to: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_PATH,
        description=f"Where a file goes that Lekto cannot take. {TARGET_HELP}",
    )
    enabled: bool | None = Field(default=None, description="Whether Lekto reads it.")

    def settings(self) -> IntakeFolderChanges:
        """The settings given; `fallback_user_id` also when given as null."""
        given = self.model_fields_set
        return IntakeFolderChanges(
            recursive=UNSET if self.recursive is None else self.recursive,
            interval=(
                UNSET if self.interval_minutes is None else timedelta(minutes=self.interval_minutes)
            ),
            fallback=UNSET if self.fallback is None else self.fallback,
            fallback_user_id=(
                (None if self.fallback_user_id is None else UserId(self.fallback_user_id))
                if "fallback_user_id" in given
                else UNSET
            ),
            after=UNSET if self.after is None else self.after,
            move_to=UNSET if self.move_to is None else self.move_to,
            failed_to=UNSET if self.failed_to is None else self.failed_to,
            enabled=UNSET if self.enabled is None else self.enabled,
        )


class IntakeFolderCreate(_Settings):
    """A new folder; what is left out gets the default (with its subfolders, every minute,
    nothing without a rule, files deleted once taken, `done` and `failed` as targets,
    enabled)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Scanner",
                    "path": "/inbox",
                    "fallback": "everything",
                    "fallback_user_id": "01a1a7fc-7013-741e-ae72-58401e634e5d",
                    "after": "move",
                }
            ]
        },
    )

    name: str = Field(min_length=1, max_length=MAX_NAME)
    path: str = Field(min_length=1, max_length=MAX_PATH, description=PATH_HELP)


class IntakeFolderPatch(_Settings):
    """What changes; what is left out stays. `fallback_user_id` given as null clears it."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"enabled": False}]})

    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME)
    path: str | None = Field(default=None, min_length=1, max_length=MAX_PATH, description=PATH_HELP)

    def changes(self) -> IntakeFolderChanges:
        return replace(
            self.settings(),
            name=UNSET if self.name is None else self.name,
            path=UNSET if self.path is None else self.path,
        )


class IntakeFolderStatusOut(BaseModel):
    """What the runs found."""

    last_attempt_at: datetime | None
    last_success_at: datetime | None
    error: ReasonOut | None = Field(
        description="Why the last attempt failed (the folder missing, not readable); none after "
        "a success."
    )
    files: int = Field(description="Files taken in.")
    documents: int = Field(description="Documents made from them.")
    file_failed_at: datetime | None = Field(
        description="When a file last could not be taken, deleted or moved."
    )
    file_failed: ReasonOut | None = Field(description="Which file that was, and why.")


class IntakeFolderOut(BaseModel):
    id: UUID
    name: str
    path: str
    recursive: bool
    interval_minutes: int
    fallback: Fallback
    fallback_user_id: UUID | None
    fallback_reason: ReasonOut | None = Field(
        description="Why Lekto set the fallback to nothing: the person it took everything for "
        "was deleted or deactivated. Null otherwise; choosing the fallback anew clears it."
    )
    after: AfterTaking
    move_to: str
    failed_to: str
    enabled: bool
    status: IntakeFolderStatusOut
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, folder: IntakeFolder) -> IntakeFolderOut:
        status = folder.status
        return cls(
            id=folder.id,
            name=folder.name,
            path=folder.path,
            recursive=folder.recursive,
            interval_minutes=_minutes(folder.interval),
            fallback=folder.fallback,
            fallback_user_id=folder.fallback_user_id,
            fallback_reason=(
                None if folder.fallback_reason is None else ReasonOut.of(folder.fallback_reason)
            ),
            after=folder.after,
            move_to=folder.move_to,
            failed_to=folder.failed_to,
            enabled=folder.enabled,
            status=IntakeFolderStatusOut(
                last_attempt_at=status.last_attempt_at,
                last_success_at=status.last_success_at,
                error=None if status.error is None else ReasonOut.of(status.error),
                files=status.files,
                documents=status.documents,
                file_failed_at=status.file_failed_at,
                file_failed=(
                    None if status.file_failed is None else ReasonOut.of(status.file_failed)
                ),
            ),
            created_at=folder.created_at,
            updated_at=folder.updated_at,
        )


class FolderCheckBody(RequestBody):
    """A folder's paths as the form holds them."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"path": "/inbox"}]})

    path: str = Field(min_length=1, max_length=MAX_PATH, description=PATH_HELP)
    after: AfterTaking = Field(default=AfterTaking.DELETE, description=AFTER_HELP)
    move_to: str | None = Field(
        default=None, min_length=1, max_length=MAX_PATH, description="Left out: `done`."
    )
    failed_to: str | None = Field(
        default=None, min_length=1, max_length=MAX_PATH, description="Left out: `failed`."
    )
    folder_id: UUID | None = Field(
        default=None, description="The folder being changed: it does not clash with itself."
    )


class PathCheckOut(BaseModel):
    """What is at one of a folder's paths in the container."""

    role: PathRole = Field(
        description="`folder`: the one Lekto reads; `move_to`: where taken files go (with "
        "`move`); `failed_to`: where files go Lekto cannot take."
    )
    path: str = Field(description="Absolute, in the container.")
    exists: bool = Field(description="A folder is there; a missing target Lekto makes.")
    readable: bool
    writable: bool = Field(description="Lekto may make, delete and move files in it.")
    files: int = Field(description="Files directly in it.")
    folders: int = Field(description="Folders directly in it.")

    @classmethod
    def of(cls, check: PathCheck) -> PathCheckOut:
        found = check.found
        return cls(
            role=check.role,
            path=check.path,
            exists=found.exists,
            readable=found.readable,
            writable=found.writable,
            files=found.files,
            folders=found.folders,
        )


class FolderFileOut(BaseModel):
    """A file Lekto looked at in the folder, and what became of it."""

    id: UUID
    path: str = Field(description="Relative to the folder.")
    subfolder: str = Field(description="The folder it lay in below the folder; empty: in it.")
    filename: str
    size: int = Field(description="Bytes.")
    modified_at: datetime = Field(description="When the file last changed.")
    file_type: FileType | None = Field(description="By its content; null: none Lekto takes.")
    outcome: FolderOutcome = Field(
        description=(
            "`taken`: a document made; `no_rule`: no rule took it and the fallback takes nothing "
            "(it stays); `known`: Lekto has that file already; `failed`: it could not be taken."
        )
    )
    reason: ReasonOut | None = Field(description="Why it failed, or why it could not leave.")
    rule: str | None = Field(description="The rule that took it, by its name then.")
    rule_id: UUID | None = Field(description="That rule; null for the fallback or no rule.")
    read_at: datetime = Field(description="When Lekto first looked at it.")
    decided_at: datetime | None = Field(
        description="When a rule or the fallback took it; later than `read_at`: afterwards."
    )
    later: bool = Field(description="A rule switched on after it came took it.")
    document: DocumentRefOut | None = Field(description="The document, if the caller reads it.")
    document_hidden: bool = Field(description="It has a document the caller may not read.")
    after: FileAfter | None = Field(description="Where the file went; null: it lies there still.")
    moved_to: str | None = Field(
        description="Its path after a move: relative to the folder, or absolute."
    )
    gone_at: datetime | None = Field(
        description="When a run found it gone while it waited for a rule or should have left."
    )
    waiting: bool = Field(description="No rule took it yet, and one switched on later may.")
    leaving: bool = Field(
        description="It should have left the folder, but deleting or moving it failed; the next "
        "run tries again."
    )
    next_rule: IntakeRuleRefOut | None = Field(
        description="For a waiting file: the rule that takes it at the next run."
    )

    @classmethod
    def of(cls, view: FileView) -> FolderFileOut:
        record = view.record
        return cls(
            id=record.id,
            path=record.path,
            subfolder=record.subfolder,
            filename=record.filename,
            size=record.size,
            modified_at=record.modified_at,
            file_type=record.file_type,
            outcome=record.outcome,
            reason=None if record.reason is None else ReasonOut.of(record.reason),
            rule=record.rule,
            rule_id=record.rule_id,
            read_at=record.read_at,
            decided_at=record.decided_at,
            later=record.later,
            document=None if view.document is None else DocumentRefOut.of(view.document),
            document_hidden=view.hidden,
            after=record.after,
            moved_to=record.moved_to,
            gone_at=record.gone_at,
            waiting=record.waiting,
            leaving=record.leaving,
            next_rule=None if view.next_rule is None else IntakeRuleRefOut.of(view.next_rule),
        )


class FolderFilePageOut(BaseModel):
    items: list[FolderFileOut]
    total: int = Field(description="How many files match in all.")
    next_offset: int | None = Field(
        description="Pass as `offset` for the next page; null on the last page."
    )

    @classmethod
    def of(cls, page: FilesPage, offset: int) -> FolderFilePageOut:
        return cls(
            items=[FolderFileOut.of(view) for view in page.files],
            total=page.total,
            next_offset=following_offset(offset, len(page.files), page.total),
        )


class FolderWaitingOut(BaseModel):
    rule: IntakeRuleRefOut
    files: int = Field(description="Waiting files it takes at the next run.")


class FolderFileSummaryOut(BaseModel):
    """What the log of a folder holds."""

    counts: dict[FolderOutcome, int] = Field(
        description="Files by outcome (of `rule_id`, if given); outcomes without any left out."
    )
    rules: list[IntakeRuleRefOut] = Field(description="The folder's rules, to narrow the log.")
    waiting: list[FolderWaitingOut] = Field(
        description=(
            "Files no rule took yet that an active rule takes at the next run, by rule (those "
            "without any left out)."
        )
    )
    kept: int = Field(
        description=f"Files whose record Lekto keeps, the latest {KEPT_RECORDS}, and every file "
        "that lies in the folder still."
    )

    @classmethod
    def of(cls, summary: FileSummary) -> FolderFileSummaryOut:
        return cls(
            counts=dict(summary.counts),
            rules=[IntakeRuleRefOut.of(rule) for rule in summary.rules],
            waiting=[
                FolderWaitingOut(rule=IntakeRuleRefOut.of(rule), files=count)
                for rule, count in summary.waiting
            ],
            kept=KEPT_RECORDS,
        )
