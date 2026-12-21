"""Setting up the folder rules of the intake folders (`.knowledge/plans/intake-folder.md`).

Folder rules are global and only who manages the intake (`manage:intake`) sees and changes them, as
the folders. A rule's person must be active, its space one the person files into;
`FolderIntakeService` pauses a rule whose one is gone by the time a file needs it. A dry run shows
what a rule would do with the folder's latest files and those still waiting for a rule. The
service is the one of every channel's rules (`_channel_rules.ChannelRuleService`).
"""

from datetime import datetime

from lekto.core.domain.folder_intake import FolderFacts, FolderRecord
from lekto.core.domain.folder_rules import FolderRule, FolderRuleChanges
from lekto.core.domain.ids import FolderRuleId, IntakeFolderId, UserId
from lekto.core.domain.intake_folders import IntakeFolder
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.ports.clock import Clock
from lekto.core.ports.patterns import PatternMatcher
from lekto.core.ports.repository import FolderRuleRepository, IntakeFolderRepository
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._channel_rules import ChannelRuleService, DryRunItem, unfit_says
from lekto.core.services._path_patterns import folder_facts
from lekto.core.services.folder_intake import SCAN, folder_rule_unfit

DRY_RUN_FILES = 50
"""The latest files of a folder a dry run looks at, besides every file still waiting for a
rule (`FolderRecord.waiting`)."""

DryRunFile = DryRunItem[FolderRecord]
"""A file read lately, or one still waiting for a rule, and what would become of it with the
rule; one waiting goes to the rule or the fallback that decides it now at the next run."""


class FolderRuleService(
    ChannelRuleService[
        IntakeFolderId,
        FolderRuleId,
        IntakeFolder,
        FolderRule,
        FolderRuleChanges,
        FolderRecord,
        FolderFacts,
    ]
):
    job = SCAN
    unfit_says = unfit_says(FolderRule)
    latest = DRY_RUN_FILES
    fallback_takes_waiting = True
    matches = staticmethod(FolderRule.matches)

    def __init__(self, uow: UnitOfWorkFactory, clock: Clock, patterns: PatternMatcher) -> None:
        """`patterns`: runs the rules' patterns in a dry run (`_path_patterns`)."""
        super().__init__(uow, clock)
        self._patterns = patterns

    async def create(
        self,
        actor: Actor,
        folder: IntakeFolderId,
        user_id: UserId,
        changes: FolderRuleChanges,
    ) -> FolderRule:
        return await self._create(
            actor,
            folder,
            lambda now: FolderRule.create(
                folder_id=folder, user_id=user_id, changes=changes, now=now
            ),
        )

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

        def draft(now: datetime) -> FolderRule:
            made = FolderRule.create(folder_id=folder, user_id=user_id, changes=changes, now=now)
            if rule is not None:
                made.id = rule
            made.enabled = True
            return made

        return await self._dry_run(actor, folder, draft, rule)

    def _rules(self, uow: UnitOfWork) -> FolderRuleRepository:
        return uow.folder_rules

    def _channels(self, uow: UnitOfWork) -> IntakeFolderRepository:
        return uow.intake_folders

    def _channel_of(self, rule: FolderRule) -> IntakeFolderId:
        return rule.folder_id

    def _change(self, rule: FolderRule, changes: FolderRuleChanges, now: datetime) -> None:
        rule.change(changes, now=now)

    async def _of_channel(self, uow: UnitOfWork, channel: IntakeFolder) -> list[FolderRule]:
        return await uow.folder_rules.of_folder(channel.id)

    async def _records(
        self, uow: UnitOfWork, channel: IntakeFolder
    ) -> tuple[list[FolderRecord], list[FolderRecord]]:
        latest = await uow.folder_records.page(channel.id, limit=self.latest)
        present = await uow.folder_records.present(channel.id)
        return latest, [record for record in present if record.waiting]

    def _when(self, record: FolderRecord) -> datetime:
        return record.read_at

    async def _facts(self, rules: list[FolderRule], record: FolderRecord) -> FolderFacts:
        return await folder_facts(self._patterns, rules, record.facts)

    async def _unfit(self, uow: UnitOfWork, rule: FolderRule) -> ReasonCode | None:
        return await folder_rule_unfit(uow, rule)
