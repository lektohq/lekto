"""Setting up the mail rules of the mailboxes (`.knowledge/decisions/2026-11-04-mail.md`, decision
12).

Mail rules are global and only who manages the intake (`manage:intake`) sees and changes them, as
the mailboxes. A rule's person must be active, its space one the person files into, its type one
that exists; `MailIntakeService` pauses a rule whose one is gone by the time a mail needs it.
"""

from dataclasses import dataclass

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import MailboxId, MailRuleId
from lekto.core.domain.intake import Decider, Fallback
from lekto.core.domain.mail_intake import MailRecord
from lekto.core.domain.mail_rules import MailRule, MailRuleChanges, first_match, record_facts
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.ports.clock import Clock
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._access import check_takes_for, require_right
from lekto.core.services.mail_intake import rule_unfit, schedule_fetch

DRY_RUN_MAILS = 50
"""The latest mails of a mailbox a dry run looks at, besides every mail still waiting for a
rule (`MailRecord.waiting`)."""


@dataclass(frozen=True)
class DryRunMail:
    """A mail fetched lately, or one still waiting for a rule, and what would become of it with
    the rule: whether its conditions hold, who would decide it (the rule, another before it,
    `rule` by name and `rule_id`, or the fallback). `waiting`: no rule took it yet, so the next
    fetch gives it to the rule that decides it now (not to the fallback)."""

    record: MailRecord
    matches: bool
    decider: Decider
    rule: str | None = None
    rule_id: MailRuleId | None = None
    waiting: bool = False


class MailRuleService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def list_rules(self, actor: Actor) -> list[MailRule]:
        """Every mail rule, by mailbox, priority and name."""
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.mail_rules.list_all()

    async def get(self, actor: Actor, id: MailRuleId) -> MailRule:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            return await uow.mail_rules.get(id)

    async def create(self, actor: Actor, mailbox: MailboxId, changes: MailRuleChanges) -> MailRule:
        """A rule for another person only from an admin (`check_takes_for`)."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.mailboxes.get(mailbox)
            rule = MailRule.create(mailbox_id=mailbox, changes=changes, now=self._clock.now())
            check_takes_for(user, None, rule.user_id)
            await _check(uow, rule)
            await uow.mail_rules.add(rule)
            if rule.enabled:
                await self._fetch_soon(uow, rule)
            await uow.commit()
            return rule

    async def change(self, actor: Actor, id: MailRuleId, changes: MailRuleChanges) -> MailRule:
        """Whom it takes for only an admin sets to another person, or changes from one
        (`check_takes_for`)."""
        async with self._uow() as uow:
            user = await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            rule = await uow.mail_rules.get(id)
            was_on, person = rule.enabled, rule.user_id
            rule.change(changes, now=self._clock.now())
            check_takes_for(user, person, rule.user_id)
            await _check(uow, rule)
            await uow.mail_rules.update(rule)
            if rule.enabled and not was_on:
                await self._fetch_soon(uow, rule)
            await uow.commit()
            return rule

    async def _fetch_soon(self, uow: UnitOfWork, rule: MailRule) -> None:
        """A rule switched on takes the mails waiting for a rule at the next fetch: it comes
        at once (the mailbox's, if it is not paused)."""
        mailbox = await uow.mailboxes.get(rule.mailbox_id)
        if mailbox.enabled:
            await schedule_fetch(uow, mailbox, self._clock.now())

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
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            box = await uow.mailboxes.get(mailbox)
            draft = MailRule.create(mailbox_id=box.id, changes=changes, now=self._clock.now())
            if rule is not None:
                draft.id = rule
            draft.enabled = True
            others = [item for item in await uow.mail_rules.of_mailbox(box.id) if item.id != rule]
            latest = await uow.mail_records.page(box.id, limit=DRY_RUN_MAILS)
            waiting = await uow.mail_records.waiting(box.id)
        seen = {record.id for record in latest}
        records = sorted(
            [*latest, *(record for record in waiting if record.id not in seen)],
            key=lambda record: (record.fetched_at, record.id),
            reverse=True,
        )
        found = []
        for record in records:
            facts = record_facts(record)
            first = first_match([*others, draft], facts)
            other = None if first is None or first is draft else first
            if first is draft:
                decider = Decider.RULE
            elif other is not None:
                decider = Decider.OTHER
            elif box.fallback is Fallback.EVERYTHING and not record.waiting:
                decider = Decider.FALLBACK
            else:
                decider = Decider.NOTHING
            found.append(
                DryRunMail(
                    record,
                    draft.matches(facts),
                    decider,
                    rule=None if other is None else other.name,
                    rule_id=None if other is None else other.id,
                    waiting=record.waiting,
                )
            )
        return found

    async def delete(self, actor: Actor, id: MailRuleId) -> None:
        async with self._uow() as uow:
            await require_right(uow, actor, TokenRight.MANAGE_INTAKE)
            await uow.mail_rules.remove(id)
            await uow.commit()


_UNFIT = {
    ReasonCode.MAIL_RULE_PERSON_GONE: "user_id: no such active user",
    ReasonCode.MAIL_RULE_SPACE_UNREACHABLE: "space_id: a space the person files into",
    ReasonCode.MAIL_RULE_TYPE_GONE: "text_type_id: no such document type",
}
"""What a rule that fetching would pause says when it is saved, by the part it names."""


async def _check(uow: UnitOfWork, rule: MailRule) -> None:
    """The person, space and type the rule names exist and fit, as fetching asks
    (`mail_intake.rule_unfit`); ValidationError naming the part otherwise."""
    code = await rule_unfit(uow, rule)
    if code is not None:
        raise ValidationError(_UNFIT[code])
