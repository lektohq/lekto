"""Setting up the mail rules of the mailboxes (`.knowledge/decisions/2026-11-04-mail.md`, decision
12).

Mail rules are global and only who manages the intake (`manage:intake`) sees and changes them, as
the mailboxes. A rule's person must be active, its space one the person files into, its type one
that exists; `MailIntakeService` pauses a rule whose one is gone by the time a mail needs it. The
service is the one of every channel's rules (`_channel_rules.ChannelRuleService`); a dry run reads
the mails as their records keep them, and the fallback never takes a mail waiting for a rule.
"""

from datetime import datetime

from lekto.core.domain.ids import MailboxId, MailRuleId
from lekto.core.domain.mail import Mailbox
from lekto.core.domain.mail_intake import MailRecord
from lekto.core.domain.mail_rules import MailFacts, MailRule, MailRuleChanges, record_facts
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor
from lekto.core.ports.repository import MailboxRepository, MailRuleRepository
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._channel_rules import ChannelRuleService, DryRunItem, unfit_says
from lekto.core.services.mail_intake import FETCH, rule_unfit

DRY_RUN_MAILS = 50
"""The latest mails of a mailbox a dry run looks at, besides every mail still waiting for a
rule (`MailRecord.waiting`)."""

DryRunMail = DryRunItem[MailRecord]
"""A mail fetched lately, or one still waiting for a rule, and what would become of it with the
rule; one waiting goes to the rule that decides it now at the next fetch (not to the
fallback)."""


class MailRuleService(
    ChannelRuleService[
        MailboxId, MailRuleId, Mailbox, MailRule, MailRuleChanges, MailRecord, MailFacts
    ]
):
    job = FETCH
    unfit_says = unfit_says(
        MailRule, {ReasonCode.MAIL_RULE_TYPE_GONE: "text_type_id: no such document type"}
    )
    latest = DRY_RUN_MAILS
    fallback_takes_waiting = False
    matches = staticmethod(MailRule.matches)

    async def create(self, actor: Actor, mailbox: MailboxId, changes: MailRuleChanges) -> MailRule:
        return await self._create(
            actor,
            mailbox,
            lambda now: MailRule.create(mailbox_id=mailbox, changes=changes, now=now),
        )

    async def dry_run(
        self,
        actor: Actor,
        mailbox: MailboxId,
        changes: MailRuleChanges,
        *,
        rule: MailRuleId | None = None,
    ) -> list[DryRunMail]:
        """What a rule as `changes` describe it (in place of `rule`, a stored one being edited)
        would do with the mailbox's latest mails and those still waiting for a rule, as their
        records keep them, the latest first; reads only. The rule counts as active.
        ValidationError if it is no valid rule."""

        def draft(now: datetime) -> MailRule:
            made = MailRule.create(mailbox_id=mailbox, changes=changes, now=now)
            if rule is not None:
                made.id = rule
            made.enabled = True
            return made

        return await self._dry_run(actor, mailbox, draft, rule)

    def _rules(self, uow: UnitOfWork) -> MailRuleRepository:
        return uow.mail_rules

    def _channels(self, uow: UnitOfWork) -> MailboxRepository:
        return uow.mailboxes

    def _channel_of(self, rule: MailRule) -> MailboxId:
        return rule.mailbox_id

    def _change(self, rule: MailRule, changes: MailRuleChanges, now: datetime) -> None:
        rule.change(changes, now=now)

    async def _of_channel(self, uow: UnitOfWork, channel: Mailbox) -> list[MailRule]:
        return await uow.mail_rules.of_mailbox(channel.id)

    async def _records(
        self, uow: UnitOfWork, channel: Mailbox
    ) -> tuple[list[MailRecord], list[MailRecord]]:
        latest = await uow.mail_records.page(channel.id, limit=self.latest)
        return latest, await uow.mail_records.waiting(channel.id)

    def _when(self, record: MailRecord) -> datetime:
        return record.fetched_at

    async def _facts(self, rules: list[MailRule], record: MailRecord) -> MailFacts:
        return record_facts(record)

    async def _unfit(self, uow: UnitOfWork, rule: MailRule) -> ReasonCode | None:
        return await rule_unfit(uow, rule)
