"""Setting up the folder rules of the intake folders (`.knowledge/plans/intake-folder.md`).

Folder rules are global and only who manages the intake (`manage:intake`) sees and changes them, as
the folders. A rule's person must be active, its space one the person files into;
`FolderIntakeService` pauses a rule whose one is gone by the time a file needs it. A dry run shows
what a rule would do with the folder's latest files and those still waiting for a rule.
"""

from dataclasses import dataclass

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.folder_intake import FolderRecord
from lekto.core.domain.folder_rules import FolderRule, FolderRuleChanges, first_match
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, UserId
from lekto.core.domain.intake import Decider, Fallback
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import check_takes_for, require_right
from lekto.core.services._path_patterns import folder_facts
from lekto.core.services.folder_intake import folder_rule_unfit, schedule_scan

DRY_RUN_FILES = 50
"""The latest files of a folder a dry run looks at, besides every file still waiting for a
rule (`FolderRecord.waiting`)."""


@dataclass(frozen=True)
class DryRunFile:
    """A file read lately, or one still waiting for a rule, and what would become of it with
    the rule: whether its conditions hold, who would decide it (the rule, another before it,
    `rule` by name and `rule_id`, or the fallback). `waiting`: no rule took it yet; the next run
    gives it to the one that decides it now."""

    record: FolderRecord
    matches: bool
    decider: Decider
    rule: str | None = None
    rule_id: FolderRuleId | None = None
    waiting: bool = False


class FolderRuleService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, patterns: PatternMatcher) -> None:
        """`patterns`: runs the rules' patterns in a dry run (`_path_patterns`)."""
        self._uow = uow
        self._clock = clock
        self._patterns = patterns

    async def list_rules(self, actor: Actor) -> list[FolderRule]:
        """Every folder rule, by folder, priority and name."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.folder_rules.list_all()

    async def get(self, actor: Actor, id: FolderRuleId) -> FolderRule:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.folder_rules.get(id)

    async def create(
        self,
        actor: Actor,
        folder: IntakeFolderId,
        user_id: UserId,
        changes: FolderRuleChanges,
    ) -> FolderRule:
        """A rule for another person only from an admin (`check_takes_for`)."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.intake_folders.get(folder)
            rule = FolderRule.create(
                folder_id=folder, user_id=user_id, changes=changes, now=self._clock.now()
            )
            check_takes_for(user, None, rule.user_id)
            await _check(uow, rule)
            await uow.folder_rules.add(rule)
            if rule.enabled:
                await self._scan_soon(uow, rule)
            await uow.commit()
            return rule

    async def change(
        self, actor: Actor, id: FolderRuleId, changes: FolderRuleChanges
    ) -> FolderRule:
        """Whom it takes for only an admin sets to another person, or changes from one
        (`check_takes_for`)."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            rule = await uow.folder_rules.get(id)
            was_on, person = rule.enabled, rule.user_id
            rule.change(changes, now=self._clock.now())
            check_takes_for(user, person, rule.user_id)
            await _check(uow, rule)
            await uow.folder_rules.update(rule)
            if rule.enabled and not was_on:
                await self._scan_soon(uow, rule)
            await uow.commit()
            return rule

    async def delete(self, actor: Actor, id: FolderRuleId) -> None:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.folder_rules.remove(id)
            await uow.commit()

    async def _scan_soon(self, uow: UnitOfWork, rule: FolderRule) -> None:
        """A rule switched on takes the files waiting for a rule at the next run: it comes at
        once (the folder's, if it is not paused)."""
        folder = await uow.intake_folders.get(rule.folder_id)
        if folder.enabled:
            await schedule_scan(uow, folder, self._clock.now())

    async def dry_run(
        self,
        actor: Actor,
        folder: IntakeFolderId,
        user_id: UserId,
        changes: FolderRuleChanges,
        *,
        rule: FolderRuleId | None = None,
    ) -> list[DryRunFile]:
        """What a rule as `changes` describe it (in place of `rule`, a stored one being edited)
        would do with the folder's latest files and those still waiting for a rule, as their
        records keep them, the latest first; reads only. The rule counts as active.
        ValidationError if it is no valid rule."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            stored = await uow.intake_folders.get(folder)
            draft = FolderRule.create(
                folder_id=stored.id, user_id=user_id, changes=changes, now=self._clock.now()
            )
            if rule is not None:
                draft.id = rule
            draft.enabled = True
            others = [
                item for item in await uow.folder_rules.of_folder(stored.id) if item.id != rule
            ]
            latest = await uow.folder_records.page(stored.id, limit=DRY_RUN_FILES)
            present = await uow.folder_records.present(stored.id)
        seen = {record.id for record in latest}
        records = sorted(
            [*latest, *(item for item in present if item.waiting and item.id not in seen)],
            key=lambda record: (record.read_at, record.id),
            reverse=True,
        )
        found = []
        for record in records:
            facts = await folder_facts(self._patterns, [*others, draft], record.facts)
            first = first_match([*others, draft], facts)
            other = None if first is None or first is draft else first
            if first is draft:
                decider = Decider.RULE
            elif other is not None:
                decider = Decider.OTHER
            elif stored.fallback is Fallback.EVERYTHING:
                decider = Decider.FALLBACK
            else:
                decider = Decider.NOTHING
            found.append(
                DryRunFile(
                    record,
                    draft.matches(facts),
                    decider,
                    rule=None if other is None else other.name,
                    rule_id=None if other is None else other.id,
                    waiting=record.waiting,
                )
            )
        return found


_UNFIT = {
    ReasonCode.FOLDER_RULE_PERSON_GONE: "user_id: no such active user",
    ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE: "space_id: a space the person files into",
}
"""What a rule that reading would pause says when it is saved, by the part it names."""


async def _check(uow: UnitOfWork, rule: FolderRule) -> None:
    """The person and space the rule names exist and fit, as reading asks
    (`folder_intake.folder_rule_unfit`); ValidationError naming the part otherwise."""
    code = await folder_rule_unfit(uow, rule)
    if code is not None:
        raise ValidationError(_UNFIT[code])
