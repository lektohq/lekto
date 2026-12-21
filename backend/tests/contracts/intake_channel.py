"""Contract suite for what a mailbox and an intake folder share in the unit of work: the channel,
its rules, the log of what it read and the origins of the documents it made.
`MailIntakeChannelContract` and `FolderIntakeChannelContract` run the cases for each channel;
what only one channel has stays in `mailboxes.py`, `mail_records.py` and `intake_folders.py`.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.folder_intake import FolderOrigin, FolderOutcome
from lekto.core.domain.folder_rules import FolderRuleChanges
from lekto.core.domain.ids import (
    DocumentId,
    FolderRecordId,
    FolderRuleId,
    MailRecordId,
    MailRuleId,
    UserId,
    new_id,
)
from lekto.core.domain.intake_folders import IntakeFolderChanges
from lekto.core.domain.mail import MailboxChanges
from lekto.core.domain.mail_intake import MailOrigin, MailOutcome, OriginRole
from lekto.core.domain.mail_rules import MailRule, MailRuleChanges
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.intake_folders import a_folder
from tests.contracts.intake_folders import a_record as folder_record
from tests.contracts.intake_folders import a_rule as folder_rule
from tests.contracts.mail_records import a_record as mail_record
from tests.contracts.mailboxes import a_mailbox
from tests.contracts.unit_of_work import owner_with_space

MINUTE = timedelta(minutes=1)


class IntakeChannelSuite:
    """The cases both channels share. An heir gives the channel: its repositories in a unit of
    work and how to build a channel, a rule, a record and an origin."""

    # --- the channel ----------------------------------------------------------------------------

    def channels(self, uow: UnitOfWork) -> Any:
        raise NotImplementedError

    def rules(self, uow: UnitOfWork) -> Any:
        raise NotImplementedError

    def records(self, uow: UnitOfWork) -> Any:
        raise NotImplementedError

    def origins(self, uow: UnitOfWork) -> Any:
        raise NotImplementedError

    async def rules_of(self, uow: UnitOfWork, channel: Any) -> list[Any]:
        """The channel's rules in the order they are asked in."""
        raise NotImplementedError

    async def put(self, uow: UnitOfWork, record: Any) -> None:
        """Store a new record."""
        raise NotImplementedError

    def a_channel(self, name: str) -> Any:
        """A channel named `name`, not stored; channels of other names do not clash."""
        raise NotImplementedError

    def renamed(self, name: str) -> Any:
        """The channel's changes that rename it."""
        raise NotImplementedError

    def a_rule(self, channel: Any, name: str, priority: int = 100) -> Any:
        raise NotImplementedError

    def rule_renamed(self, name: str) -> Any:
        """The rule's changes that rename it."""
        raise NotImplementedError

    def a_record(self, channel: Any, number: int, outcome: str = "taken", rule: Any = None) -> Any:
        """The channel's record of the `number`th thing it read, `number` minutes after `NOW`,
        with the outcome of that value and taken by `rule`, if given."""
        raise NotImplementedError

    def a_rule_id(self) -> Any:
        raise NotImplementedError

    def an_origin(self, document: DocumentId, channel: Any) -> Any:
        raise NotImplementedError

    def outcome(self, value: str) -> Any:
        """The channel's outcome of that value."""
        raise NotImplementedError

    async def stored(self, uow_factory: UnitOfWorkFactory, name: str = "Household") -> Any:
        channel = self.a_channel(name)
        async with uow_factory() as uow:
            await self.channels(uow).add(channel)
            await uow.commit()
        return channel

    # --- the cases ------------------------------------------------------------------------------

    async def test_names_are_unique_regardless_of_case(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        await self.stored(uow_factory, "Household")
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await self.channels(uow).add(self.a_channel("HOUSEHOLD"))
                await uow.commit()

    async def test_update_checks_the_version(self, uow_factory: UnitOfWorkFactory) -> None:
        channel = await self.stored(uow_factory)
        async with uow_factory() as uow:
            stored = await self.channels(uow).get(channel.id)
            stored.change(self.renamed("Renamed"), now=NOW + HOUR)
            await self.channels(uow).update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await self.channels(uow).get(channel.id)).name == "Renamed"
            with pytest.raises(ConcurrencyError):
                await self.channels(uow).update(replace(channel, name="Stale"))

    async def test_lists_all_and_removes_with_its_rules_and_records(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        gone, kept = self.a_channel("zeta"), self.a_channel("Alpha")
        rule, record = self.a_rule(gone, "Post"), self.a_record(gone, 1)
        async with uow_factory() as uow:
            await self.channels(uow).add(gone)
            await self.channels(uow).add(kept)
            await self.rules(uow).add(rule)
            await self.put(uow, record)
            await uow.commit()
        async with uow_factory() as uow:
            listed = [item.name for item in await self.channels(uow).list_all()]
            assert sorted(listed) == ["Alpha", "zeta"]  # in no order: the service sorts
            await self.channels(uow).remove(gone.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await self.channels(uow).find(gone.id) is None
            assert await self.rules(uow).find(rule.id) is None
            assert await self.rules_of(uow, gone) == []
            assert await self.records(uow).page(gone.id) == []
            with pytest.raises(NotFoundError):
                await self.channels(uow).remove(gone.id)

    async def test_a_rule_needs_its_channel(self, uow_factory: UnitOfWorkFactory) -> None:
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await self.rules(uow).add(self.a_rule(self.a_channel("Gone"), "Post"))
                await uow.commit()

    async def test_update_checks_the_version_and_a_rule_goes_once(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        channel = await self.stored(uow_factory)
        rule = self.a_rule(channel, "Strom")
        async with uow_factory() as uow:
            await self.rules(uow).add(rule)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await self.rules(uow).get(rule.id)
            stored.change(self.rule_renamed("Gas"), now=NOW + HOUR)
            await self.rules(uow).update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await self.rules(uow).get(rule.id)).name == "Gas"
        with pytest.raises(ConcurrencyError):
            async with uow_factory() as uow:
                rule.change(self.rule_renamed("Wasser"), now=NOW + HOUR)
                await self.rules(uow).update(rule)
                await uow.commit()
        async with uow_factory() as uow:
            await self.rules(uow).remove(rule.id)
            await uow.commit()
        with pytest.raises(NotFoundError):
            async with uow_factory() as uow:
                await self.rules(uow).remove(rule.id)

    async def test_rules_by_channel_priority_and_name(self, uow_factory: UnitOfWorkFactory) -> None:
        first = await self.stored(uow_factory, "A")
        second = await self.stored(uow_factory, "B")
        last = self.a_rule(first, "Post", priority=1)
        later, earlier = self.a_rule(first, "b", priority=5), self.a_rule(first, "A", priority=5)
        # Umlauts as their letters, whatever the database's collation says.
        umlauts = [self.a_rule(first, name, priority=5) for name in ("zahnarzt", "Öl", "öko")]
        umlauts.append(self.a_rule(first, "Ärzte", priority=5))
        other = self.a_rule(second, "Other", priority=9)
        async with uow_factory() as uow:
            for rule in (later, last, other, earlier, *umlauts):
                await self.rules(uow).add(rule)
            await uow.commit()
        async with uow_factory() as uow:
            names = [rule.name for rule in await self.rules_of(uow, first)]
            assert names == ["A", "Ärzte", "b", "öko", "Öl", "zahnarzt", "Post"]
            everything = [rule.id for rule in await self.rules(uow).list_all()]
            assert sorted(everything) == sorted(
                item.id for item in (last, later, earlier, other, *umlauts)
            )
            assert everything.index(other.id) in (0, len(everything) - 1)  # by channel

    async def test_a_record_needs_its_channel(self, uow_factory: UnitOfWorkFactory) -> None:
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await self.put(uow, self.a_record(self.a_channel("Gone"), 1))
                await uow.commit()

    async def test_a_page_of_the_log_and_its_counts(self, uow_factory: UnitOfWorkFactory) -> None:
        channel = await self.stored(uow_factory)
        other = await self.stored(uow_factory, "Other")
        rule = self.a_rule_id()
        one = self.a_record(channel, 1, rule=rule)
        two = self.a_record(channel, 2, "no_rule")
        three = self.a_record(channel, 3, rule=rule)
        four = self.a_record(channel, 4, "failed")
        elsewhere = self.a_record(other, 5)
        async with uow_factory() as uow:
            for record in (one, two, three, four, elsewhere):
                await self.put(uow, record)
            await uow.commit()
        async with uow_factory() as uow:
            log = self.records(uow)

            async def page(**query: Any) -> list[Any]:
                return [item.id for item in await log.page(channel.id, **query)]

            assert await page() == [four.id, three.id, two.id, one.id]
            assert await page(offset=1, limit=2) == [three.id, two.id]
            failed = {self.outcome("no_rule"), self.outcome("failed")}
            assert await page(outcomes=failed) == [four.id, two.id]
            assert await page(rule=rule) == [three.id, one.id]
            assert await log.counts(channel.id) == {
                self.outcome("taken"): 2,
                self.outcome("no_rule"): 1,
                self.outcome("failed"): 1,
            }
            assert await log.counts(channel.id, rule=rule) == {self.outcome("taken"): 2}

    async def test_an_origin_needs_its_document(self, uow_factory: UnitOfWorkFactory) -> None:
        channel = await self.stored(uow_factory)
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await self.origins(uow).add(self.an_origin(DocumentId(new_id()), channel))
                await uow.commit()

    async def test_an_origin_goes_with_its_document_not_its_channel(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        kept, gone = builders.document(owner, space), builders.document(owner, space)
        channel = await self.stored(uow_factory)
        origin = self.an_origin(kept.id, channel)
        async with uow_factory() as uow:
            await uow.documents.add(kept)
            await uow.documents.add(gone)
            await self.origins(uow).add(origin)
            await self.origins(uow).add(self.an_origin(gone.id, channel))
            await uow.commit()
        async with uow_factory() as uow:
            assert await self.origins(uow).find(kept.id) == origin
            await uow.documents.remove(gone.id)
            await self.channels(uow).remove(channel.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await self.origins(uow).find(gone.id) is None
            assert await self.origins(uow).find(kept.id) == origin


class MailIntakeChannelContract(IntakeChannelSuite):
    def channels(self, uow: UnitOfWork) -> Any:
        return uow.mailboxes

    def rules(self, uow: UnitOfWork) -> Any:
        return uow.mail_rules

    def records(self, uow: UnitOfWork) -> Any:
        return uow.mail_records

    def origins(self, uow: UnitOfWork) -> Any:
        return uow.mail_origins

    async def rules_of(self, uow: UnitOfWork, channel: Any) -> list[Any]:
        return list(await uow.mail_rules.of_mailbox(channel.id))

    async def put(self, uow: UnitOfWork, record: Any) -> None:
        await uow.mail_records.add(record)

    def a_channel(self, name: str) -> Any:
        return a_mailbox(name)

    def renamed(self, name: str) -> Any:
        return MailboxChanges(name=name)

    def a_rule(self, channel: Any, name: str, priority: int = 100) -> Any:
        changes = MailRuleChanges(name=name, priority=priority, user_id=UserId(new_id()))
        return MailRule.create(mailbox_id=channel.id, changes=changes, now=NOW)

    def rule_renamed(self, name: str) -> Any:
        return MailRuleChanges(name=name)

    def a_record(self, channel: Any, number: int, outcome: str = "taken", rule: Any = None) -> Any:
        return mail_record(
            channel,
            number,
            outcome=MailOutcome(outcome),
            rule_id=rule,
            documents=2 if outcome == "taken" else 0,
            fetched_at=NOW + number * MINUTE,
        )

    def a_rule_id(self) -> Any:
        return MailRuleId(new_id())

    def an_origin(self, document: DocumentId, channel: Any) -> Any:
        return MailOrigin(
            document_id=document,
            record_id=MailRecordId(new_id()),
            mailbox_id=channel.id,
            mailbox=channel.name,
            rule="Strom",
            role=OriginRole.COVER,
            letter=0,
            message_id=None,
            sender=(),
            to=(),
            cc=(),
            subject="Rechnung",
            sent_at=None,
            arrived_at=NOW,
        )

    def outcome(self, value: str) -> Any:
        return MailOutcome(value)


class FolderIntakeChannelContract(IntakeChannelSuite):
    def channels(self, uow: UnitOfWork) -> Any:
        return uow.intake_folders

    def rules(self, uow: UnitOfWork) -> Any:
        return uow.folder_rules

    def records(self, uow: UnitOfWork) -> Any:
        return uow.folder_records

    def origins(self, uow: UnitOfWork) -> Any:
        return uow.folder_origins

    async def rules_of(self, uow: UnitOfWork, channel: Any) -> list[Any]:
        return list(await uow.folder_rules.of_folder(channel.id))

    async def put(self, uow: UnitOfWork, record: Any) -> None:
        await uow.folder_records.put(record)

    def a_channel(self, name: str) -> Any:
        return a_folder(name, f"/inbox/{name.lower()}")

    def renamed(self, name: str) -> Any:
        return IntakeFolderChanges(name=name)

    def a_rule(self, channel: Any, name: str, priority: int = 100) -> Any:
        return folder_rule(channel.id, name, priority=priority)

    def rule_renamed(self, name: str) -> Any:
        return FolderRuleChanges(name=name)

    def a_record(self, channel: Any, number: int, outcome: str = "taken", rule: Any = None) -> Any:
        return folder_record(
            channel.id,
            f"{number}.pdf",
            outcome=FolderOutcome(outcome),
            rule_id=rule,
            read_at=NOW + number * MINUTE,
        )

    def a_rule_id(self) -> Any:
        return FolderRuleId(new_id())

    def an_origin(self, document: DocumentId, channel: Any) -> Any:
        return FolderOrigin(
            document_id=document,
            record_id=FolderRecordId(new_id()),
            folder_id=channel.id,
            folder=channel.name,
            rule="Post",
            path="kunden/a/post/brief.pdf",
            read_at=NOW,
        )

    def outcome(self, value: str) -> Any:
        return FolderOutcome(value)
