"""Setting up the intake folders Lekto reads files from (`.knowledge/plans/intake-folder.md`).

Only who manages the intake (`manage:intake`) sees and changes folders (System, Intake channels,
Folders). Two folders keep apart: neither lies in the other, nor does a target of one
(`intake_folders.clash`), or a file would be read twice; folders are made and changed one at a time
(`INTAKE_FOLDERS_LOCK`), so that two at once do not both pass. No folder or target overlaps Lekto's
own data (`intake_folders.own_clash`), or Lekto would take or move its own files. Checking a folder
looks at its path and its targets in the container, as the dialog's "Ordner prüfen" shows them; a
missing target Lekto makes when it first moves a file there.
"""

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.folder_intake import FolderOutcome, FolderRecord
from lekto.core.domain.folder_rules import FolderRule, first_match
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId
from lekto.core.domain.intake_folders import (
    DEFAULT_FAILED_TO,
    DEFAULT_MOVE_TO,
    AfterTaking,
    IntakeFolder,
    IntakeFolderChanges,
    clash,
    own_clash,
)
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.sorting import sort_key
from lekto.core.ports.clock import Clock
from lekto.core.ports.folder_files import FolderCheck, FolderFiles
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.repository import PAGE_LIMIT, PAGE_SIZE
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import (
    DocumentRef,
    ReadableDocuments,
    admin_only,
    check_takes_for,
    require_right,
)
from lekto.core.services._path_patterns import folder_facts
from lekto.core.services.folder_intake import schedule_scan

INTAKE_FOLDERS_LOCK = "intake-folders"
"""Held while a folder is made or changed, before the others are read: two at once could each
miss the other's path (`_check_clash`)."""


class PathRole(StrEnum):
    """Which of a folder's paths."""

    FOLDER = "folder"  # the folder Lekto reads
    MOVE_TO = "move_to"  # where taken files go
    FAILED_TO = "failed_to"  # where files go that Lekto could not take


@dataclass(frozen=True)
class PathCheck:
    """What is at one of a folder's paths in the container (`path`, absolute)."""

    role: PathRole
    path: str
    found: FolderCheck


@dataclass(frozen=True)
class FileView:
    """A file Lekto looked at, as the page of its folder shows it: its record, the document as
    far as the caller may read it (`hidden` one they may not), and for a file still waiting for
    a rule the rule that takes it at the next run (`next_rule`; none: no rule matches it now)."""

    record: FolderRecord
    document: DocumentRef | None = None
    hidden: bool = False
    next_rule: FolderRule | None = None


@dataclass(frozen=True)
class FilesPage:
    """A page of a folder's files and how many match in all."""

    files: tuple[FileView, ...]
    total: int


@dataclass(frozen=True)
class FileSummary:
    """What a folder's log holds: how many files by outcome (of `rule`, if asked; outcomes
    without any left out), the folder's rules to choose, and how many waiting files each active
    rule takes at the next run (rules without any left out)."""

    counts: Mapping[FolderOutcome, int]
    rules: tuple[FolderRule, ...]
    waiting: tuple[tuple[FolderRule, int], ...]


class IntakeFolderService:
    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        files: FolderFiles,
        patterns: PatternMatcher,
        *,
        own: Collection[PurePosixPath] = (),
    ) -> None:
        """`patterns`: runs the rules' patterns for the rule that takes a waiting file
        (`_path_patterns`). `own`: where Lekto keeps its own data in the container (the stored
        files, the database, the configuration), which no folder or target overlaps."""
        self._uow = uow
        self._clock = clock
        self._files = files
        self._patterns = patterns
        self._own = tuple(own)

    async def list_folders(self, actor: Actor) -> list[IntakeFolder]:
        """By name, as every list sorts names (`sort_key`)."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            folders = await uow.intake_folders.list_all()
        return sorted(folders, key=lambda folder: (sort_key(folder.name), str(folder.id)))

    async def get(self, actor: Actor, id: IntakeFolderId) -> IntakeFolder:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.intake_folders.get(id)

    async def create(
        self,
        actor: Actor,
        *,
        name: str,
        path: str,
        changes: IntakeFolderChanges | None = None,
    ) -> IntakeFolder:
        """A new folder with the defaults of `IntakeFolder.create`, then `changes`: an admin's,
        since only an admin sets where a folder is (`SET_INTAKE_PATHS`). ConflictError if it
        clashes with another folder (`FOLDER_OVERLAPS`) or has another's name; ValidationError
        if it or a target overlaps Lekto's own data (`FOLDER_OWN_DATA`)."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            admin_only(user, Action.SET_INTAKE_PATHS)
            await uow.lock(INTAKE_FOLDERS_LOCK)
            folder = IntakeFolder.create(name=name, path=path, now=now)
            if changes is not None:
                folder.change(changes, now=now)
            await _check(uow, folder, self._own)
            await uow.intake_folders.add(folder)
            if folder.enabled:
                await schedule_scan(uow, folder, now)
            await uow.commit()
            return folder

    async def change(
        self, actor: Actor, id: IntakeFolderId, changes: IntakeFolderChanges
    ) -> IntakeFolder:
        """Where it is and where its files go (`_paths`) only an admin changes
        (`SET_INTAKE_PATHS`), a fallback for another person too (`check_takes_for`)."""
        now = self._clock.now()
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.lock(INTAKE_FOLDERS_LOCK)
            folder = await uow.intake_folders.get(id)
            paths, fallback = _paths(folder), folder.fallback_user_id
            folder.change(changes, now=now)
            if _paths(folder) != paths:
                admin_only(user, Action.SET_INTAKE_PATHS)
            check_takes_for(user, fallback, folder.fallback_user_id)
            await _check(uow, folder, self._own)
            await uow.intake_folders.update(folder)
            if folder.enabled:
                await schedule_scan(uow, folder, now)  # what changed counts at once
            await uow.commit()
            return folder

    async def delete(self, actor: Actor, id: IntakeFolderId) -> None:
        """With its rules and log; the files in the folder stay, the documents too."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.intake_folders.remove(id)
            await uow.commit()

    async def scan_now(self, actor: Actor, id: IntakeFolderId) -> None:
        """Read the folder as soon as a worker can. ValidationError if it is paused."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            folder = await uow.intake_folders.get(id)
            if not folder.enabled:
                raise ValidationError(because(ReasonCode.FOLDER_PAUSED))
            await schedule_scan(uow, folder, self._clock.now())
            await uow.commit()

    async def check(
        self,
        actor: Actor,
        *,
        path: str,
        after: AfterTaking = AfterTaking.DELETE,
        move_to: str | None = None,
        failed_to: str | None = None,
        folder_id: IntakeFolderId | None = None,
    ) -> list[PathCheck]:
        """What is at a folder's path and its targets (the target files are moved to only with
        `MOVE`), as the form holds them; other paths than those of `folder_id` only for an
        admin (`SET_INTAKE_PATHS`). ValidationError for a path that is none or one that
        overlaps Lekto's own data; ConflictError if it clashes with another folder than
        `folder_id`, the one being changed."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            draft = IntakeFolder.create(
                name="check",
                path=path,
                after=after,
                move_to=DEFAULT_MOVE_TO if move_to is None else move_to,
                failed_to=DEFAULT_FAILED_TO if failed_to is None else failed_to,
                now=self._clock.now(),
            )
            if folder_id is not None:
                draft.id = folder_id
            stored = None if folder_id is None else await uow.intake_folders.find(folder_id)
            if stored is None or _paths(stored) != _paths(draft):
                admin_only(user, Action.SET_INTAKE_PATHS)
            _check_own(draft, self._own)
            await _check_clash(uow, draft)
        paths = [(PathRole.FOLDER, PurePosixPath(draft.path))]
        if draft.after is AfterTaking.MOVE:
            paths.append((PathRole.MOVE_TO, draft.target(draft.move_to)))
        paths.append((PathRole.FAILED_TO, draft.target(draft.failed_to)))
        return [
            PathCheck(role, item.as_posix(), await self._files.check(item)) for role, item in paths
        ]

    async def files(
        self,
        actor: Actor,
        id: IntakeFolderId,
        *,
        outcomes: Collection[FolderOutcome] | None = None,
        rule: FolderRuleId | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> FilesPage:
        """The files Lekto looked at in the folder, the latest first, `offset` in; only
        `outcomes` and those `rule` took where given (`manage:intake`). NotFoundError for no such
        folder."""
        limit = max(1, min(limit, PAGE_LIMIT))
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            folder = await uow.intake_folders.get(id)
            records = await uow.folder_records.page(
                folder.id, outcomes=outcomes, rule=rule, offset=max(0, offset), limit=limit
            )
            counts = await uow.folder_records.counts(folder.id, rule=rule)
            active = _active(await uow.folder_rules.of_folder(folder.id))
            readable = ReadableDocuments(uow, user)
            views = []
            for record in records:
                ref = None if record.document_id is None else await readable.ref(record.document_id)
                views.append(
                    FileView(
                        record,
                        ref,
                        hidden=record.document_id is not None and ref is None,
                        next_rule=await self._next_rule(active, record),
                    )
                )
        total = sum(n for outcome, n in counts.items() if not outcomes or outcome in outcomes)
        return FilesPage(tuple(views), total)

    async def file_summary(
        self, actor: Actor, id: IntakeFolderId, *, rule: FolderRuleId | None = None
    ) -> FileSummary:
        """How many of the folder's files by outcome (of those `rule` took, if given), its rules,
        and how many waiting files each active rule takes at the next run (`manage:intake`)."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            folder = await uow.intake_folders.get(id)
            counts = await uow.folder_records.counts(folder.id, rule=rule)
            rules = await uow.folder_rules.of_folder(folder.id)
            present = await uow.folder_records.present(folder.id)
        active = _active(rules)
        taking: Counter[FolderRuleId] = Counter()
        for record in present:
            if (found := await self._next_rule(active, record)) is not None:
                taking[found.id] += 1
        return FileSummary(
            counts,
            tuple(rules),
            tuple((item, taking[item.id]) for item in active if taking[item.id]),
        )

    async def _next_rule(self, active: list[FolderRule], record: FolderRecord) -> FolderRule | None:
        """The rule that takes a waiting file at the next run."""
        if not record.waiting:
            return None
        return first_match(active, await folder_facts(self._patterns, active, record.facts))


def _paths(folder: IntakeFolder) -> tuple[str, str, str]:
    """Where the folder is and where its files go: what only an admin sets."""
    return folder.path, folder.move_to, folder.failed_to


async def _check(uow: UnitOfWork, folder: IntakeFolder, own: Collection[PurePosixPath]) -> None:
    """The person a fallback takes everything for is active; the folder keeps apart from
    Lekto's own data and from the others."""
    if folder.fallback_user_id is not None:
        person = await uow.users.find(folder.fallback_user_id)
        if person is None or not person.active:
            raise ValidationError("fallback_user_id: no such active user")
    _check_own(folder, own)
    await _check_clash(uow, folder)


def _check_own(folder: IntakeFolder, own: Collection[PurePosixPath]) -> None:
    found = own_clash(folder, own)
    if found is not None:
        path, mine = found
        raise ValidationError(because(ReasonCode.FOLDER_OWN_DATA, path=path, own=mine))


async def _check_clash(uow: UnitOfWork, folder: IntakeFolder) -> None:
    for other in await uow.intake_folders.list_all():
        if other.id == folder.id:
            continue
        found = clash(folder, other)
        if found is not None:
            raise ConflictError(because(ReasonCode.FOLDER_OVERLAPS, path=found, name=other.name))


def _active(rules: list[FolderRule]) -> list[FolderRule]:
    return [rule for rule in rules if rule.enabled]
