"""Contract of the unit of work and its repositories.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Collection
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from lekto.core.domain.appearance import ContactLogo, FailedLogoFetch, LogoSource
from lekto.core.domain.bulk import BulkAction, BulkKind, BulkOperation
from lekto.core.domain.classifier import ClassifierModel
from lekto.core.domain.configuration import ConfigurationView, Setting, SettingValue
from lekto.core.domain.date_trigger import DateBase, DateRun, DateTrigger
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactCriterion,
    FactOrigin,
    FactState,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.documents import Channel, Document, DocumentChanges, Sha256
from lekto.core.domain.errors import (
    ConcurrencyError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from lekto.core.domain.fields import FieldDefinition, FieldType, Money, Url
from lekto.core.domain.filters import Without
from lekto.core.domain.folder_intake import FolderOrigin
from lekto.core.domain.hiding import Hidden
from lekto.core.domain.identifiers import Identifier, IdentifierKind, IdentifierSource
from lekto.core.domain.identity import LoginMethod, Session
from lekto.core.domain.ids import (
    BulkOperationId,
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    FolderRecordId,
    IntakeFolderId,
    MailboxId,
    MailRecordId,
    RuleId,
    SpaceId,
    TagId,
    UserId,
    new_id,
    short_id,
)
from lekto.core.domain.mail_intake import MailOrigin, OriginRole
from lekto.core.domain.mail_message import Address
from lekto.core.domain.mail_traits import FlagColor, Importance, MailMarks
from lekto.core.domain.master_data import Assignment, Contact, DocumentType, Tag, TagScope
from lekto.core.domain.periods import Period
from lekto.core.domain.permissions import can_read_document
from lekto.core.domain.pipeline import (
    NOT_GREEN,
    Lane,
    Node,
    NodeResult,
    NodeRun,
    Outcome,
    ProcessingStatus,
)
from lekto.core.domain.profiles import Profile
from lekto.core.domain.progress import ProgressStatus
from lekto.core.domain.proposals import Proposal, ProposalKind, ProposalStatus
from lekto.core.domain.reasons import ReasonCode, because, written
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.releases import Release, UpdateCheck
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.retention_periods import RetentionBasis, RetentionPeriod
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rules import (
    AddTags,
    Condition,
    ConditionField,
    Group,
    Operator,
    Rule,
    RuleDefinition,
    RuleScope,
)
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.trash import Trash, TrashReason
from lekto.core.domain.users import User
from lekto.core.domain.verdict import KnownLabels
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.repository import (
    NEWEST_FIRST,
    Check,
    CountBy,
    DateColumn,
    DateSource,
    DocumentFilter,
    DocumentOrder,
    DocumentPosition,
    Expiry,
    FacetBy,
    Resubmitted,
    SortKey,
    TagSets,
    TrashPosition,
    Within,
)
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from tests import builders
from tests.builders import FAILED, NOW, OK, UNCERTAIN


async def seed(
    uow_factory: UnitOfWorkFactory, *users: User, spaces: tuple[Space, ...] = ()
) -> None:
    async with uow_factory() as uow:
        for user in users:
            await uow.users.add(user)
        for space in spaces:
            await uow.spaces.add(space)
        await uow.commit()


async def _with_trash(uow: UnitOfWork, id: DocumentId) -> Document:
    found = await uow.documents.find_with_trash(id)
    assert found is not None
    return found


async def users(uow_factory: UnitOfWorkFactory, count: int) -> list[User]:
    """Users without spaces, stored directly."""
    created = [builders.user() for _ in range(count)]
    await seed(uow_factory, *created)
    return created


async def a_user(uow_factory: UnitOfWorkFactory) -> User:
    """A user without spaces, stored directly."""
    (user,) = await users(uow_factory, 1)
    return user


async def owner_with_space(uow_factory: UnitOfWorkFactory) -> tuple[User, Space]:
    """A user with their personal space."""
    owner = await builders.seed_user(uow_factory)
    async with uow_factory() as uow:
        return owner, await uow.spaces.get_personal(owner.id)


type Dangling = Callable[[UnitOfWork, User, Space, Document], Awaitable[None]]


async def _in_no_space(uow: UnitOfWork, owner: User, space: Space, document: Document) -> None:
    await uow.documents.add(builders.processed(owner, builders.space(owner)))


async def _of_no_contact(uow: UnitOfWork, owner: User, space: Space, document: Document) -> None:
    added = builders.processed(owner, space)
    added.contact_id = ContactId(new_id())
    await uow.documents.add(added)


async def _by_no_user(uow: UnitOfWork, owner: User, space: Space, document: Document) -> None:
    await uow.documents.add(builders.processed(builders.user(), space))


async def _session_of_no_user(
    uow: UnitOfWork, owner: User, space: Space, document: Document
) -> None:
    session, _ = Session.start(
        user_id=builders.user().id,
        method=LoginMethod.PASSWORD,
        now=NOW,
        max_age=timedelta(hours=24),
    )
    await uow.sessions.add(session)


async def _member_no_user(uow: UnitOfWork, owner: User, space: Space, document: Document) -> None:
    await uow.spaces.add(builders.space(owner, readers=[builders.user()]))


async def _relation_to_no_document(
    uow: UnitOfWork, owner: User, space: Space, document: Document
) -> None:
    relation = Relation(
        newer=document.id,
        older=DocumentId(new_id()),
        origin=RelationOrigin.LEKTO,
        state=RelationState.SUGGESTED,
        evidence={},
        created_at=NOW,
    )
    await uow.document_relations.put(relation)


async def _log_of_no_document(
    uow: UnitOfWork, owner: User, space: Space, document: Document
) -> None:
    entry = NodeRun(
        document_id=DocumentId(new_id()),
        node=Node.RECEIVE,
        run=1,
        result=OK,
        pipeline_version="0.1.0",
        started_at=NOW,
        duration=timedelta(0),
    )
    await uow.processing_log.append(entry)


_DANGLING: dict[str, Dangling] = {
    "document in no space": _in_no_space,
    "document of no contact": _of_no_contact,
    "document by no user": _by_no_user,
    "session of no user": _session_of_no_user,
    "space member no user": _member_no_user,
    "relation to no document": _relation_to_no_document,
    "log entry of no document": _log_of_no_document,
}


_RULE_DEFINITION = RuleDefinition(
    name="Tag API uploads",
    priority=100,
    conditions=Group(
        mode="all", items=(Condition(field=ConditionField.CHANNEL, op=Operator.IS, value="api"),)
    ),
    actions=(AddTags(frozenset({TagId(new_id())})),),
)


def _repository_of(item: object) -> str:
    return {
        Contact: "contacts",
        DocumentType: "document_types",
        Tag: "tags",
    }[type(item)]


async def all_pages(
    uow_factory: UnitOfWorkFactory,
    user: UserId,
    order: DocumentOrder,
    filter: DocumentFilter | None = None,
) -> list[Document]:
    """Every document `user` reads in `order`, in pages of two, each after the last one of
    the page before (`DocumentPosition`)."""
    found: list[Document] = []
    after = None
    async with uow_factory() as uow:
        while page := await uow.documents.query_visible(
            user, filter or DocumentFilter(), order=order, after=after, limit=2
        ):
            found += page
            after = DocumentPosition.of(page[-1], order)
    return found


class UnitOfWorkContract:
    # --- transactions ---------------------------------------------------------------------------

    async def test_the_instance_keeps_its_last_update_check(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async with uow_factory() as uow:
            assert await uow.instance.update_check() is None
        found = Release(
            version="0.16.0",
            published_at=datetime(2026, 11, 19, 20, 12, tzinfo=UTC),
            url="https://github.com/lektohq/lekto/releases/tag/v0.16.0",
        )
        first = UpdateCheck(checked_at=datetime(2026, 11, 19, 21, tzinfo=UTC), latest=found)
        async with uow_factory() as uow:
            await uow.instance.record_update_check(first)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.instance.update_check() == first
            id = await uow.instance.id()
        nothing = UpdateCheck(checked_at=datetime(2026, 11, 19, 22, tzinfo=UTC), latest=None)
        async with uow_factory() as uow:
            await uow.instance.record_update_check(nothing)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.instance.update_check() == nothing
            assert await uow.instance.id() == id  # the id stays

    async def test_the_instance_keeps_the_last_run_of_the_dates(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async with uow_factory() as uow:
            assert await uow.instance.date_run() is None
        first = DateRun(day=date(2027, 3, 17), at=datetime(2027, 3, 17, 6, tzinfo=UTC))
        second = DateRun(day=date(2027, 3, 18), at=datetime(2027, 3, 18, 6, 1, tzinfo=UTC))
        for run in (first, second):
            async with uow_factory() as uow:
                await uow.instance.record_date_run(run)
                await uow.commit()
            async with uow_factory() as uow:
                assert await uow.instance.date_run() == run

    async def test_the_instance_keeps_the_last_configuration_of_the_worker(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async with uow_factory() as uow:
            assert await uow.instance.worker_configuration() is None

        def view(
            at: datetime, level: str, config_file: str | None, zone: str | None = None
        ) -> ConfigurationView:
            return ConfigurationView(
                host="worker-1",
                version="0.17.0",
                config_file=config_file,
                time_zone=zone,
                recorded_at=at,
                settings=(
                    Setting(
                        name="log_level",
                        key="log.level",
                        section="log",
                        role="both",
                        secret=False,
                        default="INFO",
                        current=SettingValue(value=level, is_set=True, source="file"),
                    ),
                    Setting(
                        name="llm_api_key",
                        key="llm.api_key",
                        section="llm",
                        role="worker",
                        secret=True,
                        default=None,
                        current=SettingValue(
                            value=None,
                            is_set=True,
                            source="environment",
                            secret_file="/run/secrets/llm",
                        ),
                    ),
                    Setting(
                        name="worker_concurrency",
                        key="worker.concurrency",
                        section="worker",
                        role="worker",
                        secret=False,
                        default="2",
                        current=SettingValue(value="2", is_set=False, source="default"),
                    ),
                ),
            )

        first = view(
            datetime(2026, 12, 7, 21, tzinfo=UTC), "DEBUG", "/etc/lekto/lekto.yaml", "Europe/Berlin"
        )
        async with uow_factory() as uow:
            await uow.instance.record_worker_configuration(first)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.instance.worker_configuration() == first
            id = await uow.instance.id()
        second = view(datetime(2026, 12, 7, 22, tzinfo=UTC), "INFO", None)
        async with uow_factory() as uow:
            await uow.instance.record_worker_configuration(second)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.instance.worker_configuration() == second
            assert await uow.instance.id() == id  # the id stays

    async def test_the_instance_has_one_id_that_stays(self, uow_factory: UnitOfWorkFactory) -> None:
        """Made once (by revision 0083, else by the first unit that asks) and kept; units that
        ask at the same time get the same (`.knowledge/closed/instance-id-fas.md`)."""

        async def ask() -> UUID:
            async with uow_factory() as uow:
                id = await uow.instance.id()
                await uow.commit()
                return id

        first, second = await asyncio.gather(ask(), ask())
        assert first == second
        assert await ask() == first
        async with uow_factory() as uow:
            assert await uow.instance.id() == first  # also in a unit that is not committed

    async def test_committed_changes_are_stored(self, uow_factory: UnitOfWorkFactory) -> None:
        user = builders.user()
        async with uow_factory() as uow:
            await uow.users.add(user)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.users.get(user.id) == user

    async def test_without_commit_nothing_is_stored(self, uow_factory: UnitOfWorkFactory) -> None:
        user = builders.user()
        async with uow_factory() as uow:
            await uow.users.add(user)
            assert await uow.users.get(user.id) == user  # own changes are visible
        async with uow_factory() as uow:
            await uow.users.add(other := builders.user())
            await uow.rollback()
        async with uow_factory() as uow:
            assert await uow.users.find(user.id) is None
            assert await uow.users.find(other.id) is None

    async def test_exception_rolls_back(self, uow_factory: UnitOfWorkFactory) -> None:
        user = builders.user()
        with pytest.raises(LookupError):
            async with uow_factory() as uow:
                await uow.users.add(user)
                raise LookupError
        async with uow_factory() as uow:
            assert await uow.users.find(user.id) is None

    async def test_uncommitted_changes_are_invisible_to_others(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        user = builders.user()
        async with uow_factory() as writer:
            await writer.users.add(user)
            async with uow_factory() as reader:
                assert await reader.users.find(user.id) is None
            await writer.commit()
        async with uow_factory() as reader:
            assert await reader.users.find(user.id) == user

    async def test_closed_after_commit(self, uow_factory: UnitOfWorkFactory) -> None:
        async with uow_factory() as uow:
            await uow.commit()
            with pytest.raises(RuntimeError):
                await uow.commit()

    async def test_reads_are_copies(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, _ = await owner_with_space(uow_factory)
        async with uow_factory() as uow:
            loaded = await uow.users.get(owner.id)
            loaded.username = "changed"
            assert (await uow.users.get(owner.id)).username == owner.username
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.users.get(owner.id)).username == owner.username

    async def test_failed_commit_stores_nothing(self, uow_factory: UnitOfWorkFactory) -> None:
        first = builders.user("taken")
        await seed(uow_factory, first)
        bystander = builders.user()
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.users.add(bystander)
                await uow.users.add(builders.user("TAKEN"))
                await uow.commit()
        async with uow_factory() as uow:
            assert await uow.users.find(bystander.id) is None

    # --- versions -------------------------------------------------------------------------------

    async def test_update_increments_the_version(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, _ = await owner_with_space(uow_factory)
        async with uow_factory() as uow:
            user = await uow.users.get(owner.id)
            user.username = "renamed"
            await uow.users.update(user)
            assert user.version == 2
            await uow.users.update(user)
            assert user.version == 3
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.users.get(owner.id)
            assert (stored.username, stored.version) == ("renamed", 3)

    async def test_stale_update_is_rejected(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, _ = await owner_with_space(uow_factory)
        async with uow_factory() as first, uow_factory() as second:
            mine = await first.users.get(owner.id)
            theirs = await second.users.get(owner.id)
            mine.username = "first"
            await first.users.update(mine)
            await first.commit()
            theirs.username = "second"
            with pytest.raises(ConcurrencyError):
                await second.users.update(theirs)
                await second.commit()
        async with uow_factory() as uow:
            assert (await uow.users.get(owner.id)).username == "first"

    async def test_concurrent_updates_one_wins(self, uow_factory: UnitOfWorkFactory) -> None:
        """Both units read the same version and update it; exactly one commit succeeds.

        The two units run as concurrent tasks, so an adapter may block the second write until
        the first unit commits (row locks) or detect the conflict on commit.
        """
        owner, _ = await owner_with_space(uow_factory)
        both_read = asyncio.Barrier(2)

        async def rename(name: str) -> str:
            async with uow_factory() as uow:
                user = await uow.users.get(owner.id)
                async with asyncio.timeout(10):
                    await both_read.wait()
                user.username = name
                await uow.users.update(user)
                await asyncio.sleep(0)
                await uow.commit()
            return name

        results = await asyncio.gather(rename("first"), rename("second"), return_exceptions=True)
        winners = [result for result in results if isinstance(result, str)]
        assert len(winners) == 1
        assert any(isinstance(result, ConcurrencyError) for result in results)
        async with uow_factory() as uow:
            stored = await uow.users.get(owner.id)
        assert (stored.username, stored.version) == (winners[0], 2)

    async def test_a_failed_write_leaves_only_rollback(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A write that breaks a constraint fails the unit: with every adapter only rollback
        remains."""
        user = builders.user()
        await seed(uow_factory, user)
        async with uow_factory() as uow:
            with pytest.raises(ConflictError):
                await uow.users.add(user)
            with pytest.raises(RuntimeError):
                await uow.users.find(user.id)
            with pytest.raises(RuntimeError):
                await uow.commit()
            await uow.rollback()

    async def test_a_failed_commit_closes_the_unit(self, uow_factory: UnitOfWorkFactory) -> None:
        """Two units add users of the same name; the one refused, at its write or its commit,
        is closed or failed after it: committing again is an error."""

        async def add(name: str) -> str:
            async with uow_factory() as uow:
                try:
                    await uow.users.add(builders.user(name))
                    await asyncio.sleep(0)
                    await uow.commit()
                except ConflictError:
                    with pytest.raises(RuntimeError):
                        await uow.commit()
                    return "refused"
            return "added"

        assert sorted(await asyncio.gather(add("Dora"), add("dora"))) == ["added", "refused"]

    async def test_update_of_missing_entity(self, uow_factory: UnitOfWorkFactory) -> None:
        async with uow_factory() as uow:
            with pytest.raises(NotFoundError):
                await uow.users.update(builders.user())

    # --- lookups and uniqueness -----------------------------------------------------------------

    async def test_get_and_find_missing(self, uow_factory: UnitOfWorkFactory) -> None:
        missing = builders.user()
        async with uow_factory() as uow:
            assert await uow.users.find(missing.id) is None
            with pytest.raises(NotFoundError):
                await uow.users.get(missing.id)

    async def test_add_twice_is_a_conflict(self, uow_factory: UnitOfWorkFactory) -> None:
        user = builders.user()
        await seed(uow_factory, user)
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.users.add(user)
                await uow.commit()

    async def test_usernames_are_unique_regardless_of_case(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        await seed(uow_factory, builders.user("Alice"))
        async with uow_factory() as uow:
            found = await uow.users.find_by_username("ALICE")
            assert found is not None and found.username == "Alice"
            assert await uow.users.find_by_username("bob") is None
        with pytest.raises(ConflictError):
            await seed(uow_factory, builders.user("alice"))

    async def test_a_user_read_holds_the_rights_of_their_roles(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """What the roles of a user give is read with them: the union of their rights; none
        without a role."""
        contacts = CustomRole.create(
            name="Contacts",
            rights=[TokenRight.MANAGE_CONTACTS, TokenRight.MANAGE_TAGS],
            now=NOW,
        )
        tags = CustomRole.create(
            name="Tags", rights=[TokenRight.MANAGE_TAGS, TokenRight.MANAGE_FIELDS], now=NOW
        )
        member, bystander = builders.user("member"), builders.user("bystander")
        await seed(uow_factory, member, bystander)
        async with uow_factory() as uow:
            await uow.roles.add(contacts)
            await uow.roles.add(tags)
            changed = await uow.users.get(member.id)
            changed.roles = frozenset({contacts.id, tags.id})
            await uow.users.update(changed)
            await uow.commit()
        everything = frozenset(
            {TokenRight.MANAGE_CONTACTS, TokenRight.MANAGE_TAGS, TokenRight.MANAGE_FIELDS}
        )
        async with uow_factory() as uow:
            assert (await uow.users.get(member.id)).granted == everything
            assert (await uow.users.get(member.id)).held == everything
            assert (await uow.users.get(bystander.id)).granted == frozenset()
            found = await uow.users.find_by_username("member")
            assert found is not None and found.granted == everything
            listed = {user.username: user.granted for user in await uow.users.list_all()}
            assert listed["member"] == everything
            assert listed["bystander"] == frozenset()

    async def test_role_names_are_unique_regardless_of_case(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async with uow_factory() as uow:
            await uow.roles.add(CustomRole.create(name="Contacts", rights=[], now=NOW))
            await uow.commit()
        async with uow_factory() as uow:
            found = await uow.roles.find_by_name("CONTACTS")
            assert found is not None and found.name == "Contacts"
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.roles.add(CustomRole.create(name="contacts", rights=[], now=NOW))
                await uow.commit()

    async def test_names_compare_with_unicode_case_folding(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Not only ASCII: "Ärzte" and "ärzte" are the same name, as are "Straße" and "STRASSE"."""
        await seed(uow_factory, builders.user("Jürgen"))
        async with uow_factory() as uow:
            await uow.tags.add(Tag.create(name="Ärzte", now=NOW))
            await uow.contacts.add(Contact.create(name="Straße", now=NOW))
            await uow.commit()
        async with uow_factory() as uow:
            found = await uow.users.find_by_username("JÜRGEN")
            assert found is not None and found.username == "Jürgen"
            tag = await uow.tags.find_by_name("ärzte")
            assert tag is not None and tag.name == "Ärzte"
            contact = await uow.contacts.find_by_name("STRASSE")
            assert contact is not None and contact.name == "Straße"
        duplicates: list[User | Tag | Contact] = [
            builders.user("jürgen"),
            Tag.create(name="ÄRZTE", now=NOW),
            Contact.create(name="strasse", now=NOW),
        ]
        for duplicate in duplicates:
            with pytest.raises(ConflictError):
                async with uow_factory() as uow:
                    if isinstance(duplicate, User):
                        await uow.users.add(duplicate)
                    elif isinstance(duplicate, Tag):
                        await uow.tags.add(duplicate)
                    else:
                        await uow.contacts.add(duplicate)
                    await uow.commit()

    async def test_concurrent_adds_of_the_same_name_conflict(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        async def add(name: str) -> User:
            user = builders.user(name)
            async with uow_factory() as uow:
                await uow.users.add(user)
                await asyncio.sleep(0)
                await uow.commit()
            return user

        results = await asyncio.gather(add("carol"), add("Carol"), return_exceptions=True)
        added = [result for result in results if isinstance(result, User)]
        assert len(added) == 1
        assert any(isinstance(result, ConflictError) for result in results)

    async def test_list_all(self, uow_factory: UnitOfWorkFactory) -> None:
        users = [builders.user() for _ in range(3)]
        await seed(uow_factory, *users)
        async with uow_factory() as uow:
            assert {user.id for user in await uow.users.list_all()} >= {u.id for u in users}

    # --- spaces --------------------------------------------------------------------------------

    async def test_space_round_trip(self, uow_factory: UnitOfWorkFactory) -> None:
        editor, reader, other = builders.user(), builders.user(), builders.user()
        space = builders.space(editor, "Household", readers=[reader], editors=[other])
        personal = builders.personal_space(reader)
        personal.set_member(editor.id, SpaceRole.READ)
        await seed(uow_factory, editor, reader, other, spaces=(space, personal))
        async with uow_factory() as uow:
            assert await uow.spaces.get(space.id) == space
            assert await uow.spaces.get(personal.id) == personal
            space = await uow.spaces.get(space.id)
            space.remove_member(other.id)
            space.set_member(reader.id, SpaceRole.EDIT)
            await uow.spaces.update(space)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.spaces.get(space.id)
            assert stored.members == {editor.id: SpaceRole.EDIT, reader.id: SpaceRole.EDIT}

    async def test_names_of_shared_spaces_are_unique(self, uow_factory: UnitOfWorkFactory) -> None:
        alice, bob = builders.user(), builders.user()
        await seed(
            uow_factory,
            alice,
            bob,
            spaces=(
                builders.space(alice, "Taxes"),
                builders.personal_space(alice),
                builders.personal_space(bob),
            ),
        )
        with pytest.raises(ConflictError):
            await seed(uow_factory, spaces=(builders.space(bob, "TAXES"),))
        async with uow_factory() as uow:
            found = await uow.spaces.find_by_name("taxes")
            assert found is not None and found.name == "Taxes"
            assert await uow.spaces.find_by_name("Personal") is None  # personal ones apart

    async def test_one_personal_space_per_user(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, _ = await owner_with_space(uow_factory)
        with pytest.raises(ConflictError):
            await seed(uow_factory, spaces=(builders.personal_space(owner),))

    async def test_personal_and_accessible_spaces(self, uow_factory: UnitOfWorkFactory) -> None:
        alice, bob, carol = builders.user(), builders.user(), builders.user()
        alice_personal, bob_personal = builders.personal_space(alice), builders.personal_space(bob)
        shared = builders.space(alice, "Shared", readers=[bob])
        await seed(uow_factory, alice, bob, carol, spaces=(alice_personal, bob_personal, shared))
        async with uow_factory() as uow:
            assert await uow.spaces.get_personal(alice.id) == alice_personal
            assert await uow.spaces.personal_ids() == {
                alice.id: alice_personal.id,
                bob.id: bob_personal.id,
            }
            with pytest.raises(NotFoundError):
                await uow.spaces.get_personal(carol.id)
            accessible = {space.id for space in await uow.spaces.list_accessible(bob.id)}
            assert accessible == {bob_personal.id, shared.id}
            assert await uow.spaces.list_accessible(carol.id) == []
            every = {space.id for space in await uow.spaces.list_all()}
            assert every >= {alice_personal.id, bob_personal.id, shared.id}

    async def test_a_space_goes_with_its_members_and_rules(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        editor, reader = builders.user(), builders.user()
        shared = builders.space(editor, "Gone", readers=[reader])
        await seed(uow_factory, editor, reader, spaces=(shared,))
        rule = Rule.create(
            scope=RuleScope.SPACE,
            space_id=shared.id,
            definition=_RULE_DEFINITION,
            by=editor.id,
            now=NOW,
        )
        async with uow_factory() as uow:
            await uow.rules.add(rule)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.spaces.remove(shared.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.spaces.find(shared.id) is None
            assert await uow.rules.find(rule.id) is None
            assert await uow.spaces.list_accessible(reader.id) == []

    # --- master data ----------------------------------------------------------------------------

    async def test_master_data_round_trip_and_names(self, uow_factory: UnitOfWorkFactory) -> None:
        contact = Contact.create(name="Stadtwerke", now=NOW)
        document_type = DocumentType.create(name="Invoice", now=NOW)
        tag = Tag.create(name="Tax 2026", now=NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.document_types.add(document_type)
            await uow.tags.add(tag)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.contacts.get(contact.id) == contact
            assert await uow.document_types.find_by_name("invoice") == document_type
            assert await uow.tags.find_by_name("TAX 2026") == tag
            assert await uow.contacts.find_by_name("Unknown") is None
            # The same name in another kind is fine; in the same kind it is a conflict.
            await uow.tags.add(Tag.create(name="Stadtwerke", now=NOW))
            with pytest.raises(ConflictError):
                await uow.contacts.add(Contact.create(name="stadtwerke", now=NOW))
                await uow.commit()

    async def test_proposals_keep_their_documents_one_per_kind_and_name(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        first, second = builders.processed(owner, space), builders.processed(owner, space)
        proposal = Proposal.create(
            kind=ProposalKind.CONTACT,
            name="Muster Verkehr",
            document=first.id,
            user=owner.id,
            now=NOW,
        )
        async with uow_factory() as uow:
            for document in (first, second):
                await uow.documents.add(document)
            await uow.proposals.add(proposal)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.proposals.get(proposal.id)
            assert stored == proposal
            stored.propose(second.id, owner.id, NOW + timedelta(hours=1))
            stored.reject(owner.id, "Spelt otherwise", NOW + timedelta(hours=2))
            await uow.proposals.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            found = await uow.proposals.find_by_name(ProposalKind.CONTACT, "MUSTER VERKEHR")
            assert found == stored and found is not None and found.version == 2
            spaced = await uow.proposals.find_by_name(ProposalKind.CONTACT, " muster\t verkehr")
            assert spaced == found
            assert [item.document_id for item in found.documents] == [first.id, second.id]
            assert await uow.proposals.find_by_name(ProposalKind.TAG, "Muster Verkehr") is None
            assert await uow.proposals.list_for_document(second.id) == [found]
            assert await uow.proposals.list_by_status(ProposalStatus.REJECTED) == [found]
            assert await uow.proposals.list_by_status(ProposalStatus.OPEN) == []
            # The same name of another kind is another proposal; of the same kind a conflict.
            await uow.proposals.add(
                Proposal.create(
                    kind=ProposalKind.TAG,
                    name="Muster Verkehr",
                    document=first.id,
                    user=owner.id,
                    now=NOW,
                )
            )
            with pytest.raises(ConflictError):
                await uow.proposals.add(
                    Proposal.create(
                        kind=ProposalKind.CONTACT,
                        name="muster verkehr",
                        document=first.id,
                        user=owner.id,
                        now=NOW,
                    )
                )
                await uow.commit()
        # A document removed for good leaves its proposals; they stay.
        async with uow_factory() as uow:
            await uow.documents.remove(first.id)
            await uow.commit()
        async with uow_factory() as uow:
            kept = await uow.proposals.get(proposal.id)
            assert [item.document_id for item in kept.documents] == [second.id]
            assert await uow.proposals.list_for_document(first.id) == []
            await uow.proposals.remove(proposal.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.proposals.find(proposal.id) is None
            assert await uow.proposals.list_for_document(second.id) == []
            with pytest.raises(NotFoundError):
                await uow.proposals.remove(proposal.id)

    async def test_tags_keep_scope_parent_assignment_and_display(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        top = Tag.create(name="Insurance", now=NOW)
        child = Tag.create(
            name="Health", now=NOW, parent_id=top.id, assignment=Assignment.MANUAL, shown=False
        )
        group = Tag.create(name="Insurance", now=NOW, scope=TagScope.CONTACT)
        type_group = Tag.create(name="Bills", now=NOW, scope=TagScope.DOCUMENT_TYPE, shown=True)
        async with uow_factory() as uow:
            for item in (top, child, group, type_group):
                await uow.tags.add(item)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.tags.get(child.id) == child
            assert await uow.tags.get(type_group.id) == type_group
            assert await uow.tags.find_by_name("INSURANCE") == top
            assert await uow.tags.find_by_name("insurance", TagScope.CONTACT) == group
            assert await uow.tags.find_by_name("Bills") is None
            stored = await uow.tags.get(child.id)
            stored.move(None)
            stored.rename("Health insurance")
            await uow.tags.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.tags.get(child.id)).parent_id is None
            stored = await uow.tags.get(child.id)
            stored.close(NOW)
            await uow.tags.update(stored)
            await uow.commit()
        async with uow_factory() as uow:  # when it was closed is kept, and goes again
            stored = await uow.tags.get(child.id)
            assert stored.closed_at == NOW
            stored.reopen()
            await uow.tags.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.tags.get(child.id)).closed_at is None
        # Names are unique per scope.
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.tags.add(Tag.create(name="insurance", now=NOW, scope=TagScope.CONTACT))
                await uow.commit()

    async def test_master_data_keeps_icons_colours_and_logos(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        tag = Tag.create(name="Health", now=NOW, icon="heart-pulse", color="pink")
        own = Tag.create(name="Car", now=NOW, scope=TagScope.TOPIC, icon="car", color="#b45309")
        plain = Tag.create(name="Plain", now=NOW)
        kind = DocumentType.create(name="Invoice", now=NOW, icon="receipt-euro")
        uploaded = Contact.create(name="Nord", now=NOW)
        uploaded.set_logo(ContactLogo(source=LogoSource.UPLOADED, stored_at=NOW))
        failed = Contact.create(name="Süd", now=NOW)
        failed.note_failed_fetch(["sued.example", "sued-ag.example"], NOW)
        async with uow_factory() as uow:
            for item in (tag, own, plain):
                await uow.tags.add(item)
            await uow.document_types.add(kind)
            await uow.contacts.add(uploaded)
            await uow.contacts.add(failed)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.tags.get(tag.id) == tag
            assert (await uow.tags.get(own.id)).color == "#b45309"
            assert (await uow.tags.get(plain.id)).icon is None
            assert (await uow.document_types.get(kind.id)).icon == "receipt-euro"
            stored = await uow.contacts.get(uploaded.id)
            assert stored.logo == uploaded.logo and stored.logo_failure is None
            other = await uow.contacts.get(failed.id)
            assert other.logo is None and other.logo_failure == FailedLogoFetch(
                domains=frozenset({"sued.example", "sued-ag.example"}), failed_at=NOW
            )
            later = NOW + timedelta(minutes=1)
            other.set_logo(
                ContactLogo(source=LogoSource.FETCHED, stored_at=later, domain="sued.example")
            )
            stored.remove_logo()
            for contact in (stored, other):
                await uow.contacts.update(contact)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(uploaded.id)).logo is None
            fetched = await uow.contacts.get(failed.id)
            assert fetched.logo == ContactLogo(
                source=LogoSource.FETCHED, stored_at=later, domain="sued.example"
            )
            assert fetched.logo_failure is None

    async def test_contacts_and_types_keep_their_groups(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        insurer = Tag.create(name="Insurer", now=NOW, scope=TagScope.CONTACT)
        employer = Tag.create(name="Employer", now=NOW, scope=TagScope.CONTACT)
        bills = Tag.create(name="Bills", now=NOW, scope=TagScope.DOCUMENT_TYPE)
        contact = Contact.create(name="Nord", now=NOW)
        contact.set_groups([insurer.id, employer.id])
        kind = DocumentType.create(name="Invoice", now=NOW)
        kind.set_groups([bills.id])
        async with uow_factory() as uow:
            for tag in (insurer, employer, bills):
                await uow.tags.add(tag)
            await uow.contacts.add(contact)
            await uow.document_types.add(kind)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.contacts.get(contact.id)
            assert stored.group_ids == {insurer.id, employer.id}
            assert (await uow.document_types.get(kind.id)).group_ids == {bills.id}
            stored.set_groups([employer.id])
            await uow.contacts.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(contact.id)).group_ids == {employer.id}
            await uow.contacts.remove(contact.id)
            await uow.document_types.remove(kind.id)
            await uow.commit()
        async with uow_factory() as uow:
            # The groups stay; what was in them went with the contact and the type.
            assert {tag.id for tag in await uow.tags.list_all()} >= {insurer.id, bills.id}
            await uow.tags.remove(employer.id)
            await uow.commit()

    async def test_topics_at_contacts_identifiers_and_documents(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A contact keeps the topics it enables and the topic of each identifier; a document
        keeps its topic, is found by it (one of a set) and counted by it."""
        owner, space = await owner_with_space(uow_factory)
        stranger = builders.user()
        await seed(uow_factory, stranger)
        insurance = Tag.create(name="Insurance", now=NOW, scope=TagScope.TOPIC)
        health = Tag.create(name="Health", now=NOW, scope=TagScope.TOPIC, parent_id=insurance.id)
        work = Tag.create(name="Work", now=NOW, scope=TagScope.TOPIC)
        number = Identifier.parse(IdentifierKind.PERSONNEL_NUMBER, "4711", topic_id=work.id)
        policy = Identifier.parse(IdentifierKind.CUSTOMER_NUMBER, "KV-2026-1")
        contact = Contact.create(
            name="Nord", now=NOW, topic_ids=[work.id, health.id], identifiers=[number, policy]
        )
        contact.set_learned(
            [Identifier(IdentifierKind.EMAIL_DOMAIN, "nord.example", topic_id=health.id)]
        )
        documents = []
        for topic in (work.id, health.id, None):
            document = builders.processed(owner, space)
            document.apply_changes(DocumentChanges(contact_id=contact.id, topic_id=topic), {}, NOW)
            document.mark_confirmed(NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for tag in (insurance, health, work):
                await uow.tags.add(tag)
            await uow.contacts.add(contact)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        numbers = {document.id: index for index, document in enumerate(documents)}
        async with uow_factory() as uow:
            stored = await uow.contacts.get(contact.id)
            assert stored == contact
            assert stored.topic_ids == {work.id, health.id}
            assert [item.topic_id for item in stored.identifiers] == [None, work.id, health.id]
            assert (await uow.documents.get(documents[0].id)).topic_id == work.id

            async def found(topics: frozenset[TagId]) -> set[int]:
                filter = DocumentFilter(topics=topics)
                listed = await uow.documents.query(filter, limit=9)
                assert listed == await uow.documents.query_visible(owner.id, filter, limit=9)
                return {numbers[document.id] for document in listed}

            assert await found(frozenset({work.id})) == {0}
            assert await found(frozenset({work.id, health.id})) == {0, 1}
            assert await found(frozenset({insurance.id})) == set()
            assert await uow.documents.count_by(CountBy.TOPIC, None) == {work.id: 1, health.id: 1}
            assert await uow.documents.count_by(CountBy.TOPIC, stranger.id) == {}
            assert (await uow.documents.confirmed_labels(owner.id)).topics == {work.id, health.id}
            assert await uow.documents.exists(topic=work.id)
            assert await uow.documents.exists(contact=contact.id, topic=health.id)
            assert not await uow.documents.exists(topic=insurance.id)
            # Taking a topic away leaves its identifiers without one.
            stored.set_topics([work.id])
            await uow.contacts.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.contacts.get(contact.id)
            assert stored.topic_ids == {work.id}
            assert [item.topic_id for item in stored.identifiers] == [None, work.id, None]
            for document in documents:
                await uow.documents.remove(document.id)
            await uow.contacts.remove(contact.id)
            await uow.commit()
        async with uow_factory() as uow:
            # The topics stay; the contact took its enabling with it.
            await uow.tags.remove(work.id)
            await uow.commit()

    async def test_contact_aliases_and_type_description(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Aliases keep their order, change with the contact and go with it; an alias is unique
        across contacts. A document type keeps its description."""
        example = Contact.create(
            name="Nord Versicherungsgruppe",
            now=NOW,
            aliases=["Nord Krankenversicherung AG", "Nord Lebensversicherung AG"],
        )
        pay = DocumentType.create(name="Pay slip", now=NOW, description="Entgeltbescheinigung")
        async with uow_factory() as uow:
            await uow.contacts.add(example)
            await uow.document_types.add(pay)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.contacts.get(example.id) == example
            assert (await uow.document_types.get(pay.id)).description == "Entgeltbescheinigung"
            stored = await uow.contacts.get(example.id)
            stored.set_aliases(["Nord Lebensversicherung AG", "Nord Allgemeine"])
            await uow.contacts.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(example.id)).aliases == [
                "Nord Lebensversicherung AG",
                "Nord Allgemeine",
            ]
            with pytest.raises(ConflictError):
                await uow.contacts.add(
                    Contact.create(name="Other", now=NOW, aliases=["nord allgemeine"])
                )
                await uow.commit()
        other = Contact.create(name="Other", now=NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(other)
            await uow.commit()
        async with uow_factory() as uow:
            # An alias moves to another contact in one transaction.
            source, target = await uow.contacts.get(example.id), await uow.contacts.get(other.id)
            source.set_aliases(["Nord Lebensversicherung AG"])
            target.set_aliases(["Nord Allgemeine"])
            await uow.contacts.update(source)
            await uow.contacts.update(target)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(other.id)).aliases == ["Nord Allgemeine"]
            await uow.contacts.remove(example.id)
            await uow.contacts.remove(other.id)
            await uow.commit()
        async with uow_factory() as uow:
            # The aliases went with the contact: they are free again.
            await uow.contacts.add(Contact.create(name="New", now=NOW, aliases=["Nord Allgemeine"]))
            await uow.commit()

    async def test_contact_identifiers(self, uow_factory: UnitOfWorkFactory) -> None:
        """Identifiers keep their source, change with the contact and go with it; kind and
        value are unique across contacts, also when rejected."""
        iban = Identifier.parse(IdentifierKind.CONTRACT_NUMBER, "V-778899")  # was an IBAN
        domain = Identifier.parse(IdentifierKind.EMAIL_DOMAIN, "stadtwerke.example")
        contact = Contact.create(name="Stadtwerke", now=NOW, identifiers=[iban])
        contact.set_learned([domain])
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.contacts.get(contact.id)
            assert stored == contact
            assert [item.source for item in stored.identifiers] == [
                IdentifierSource.MANUAL,
                IdentifierSource.LEARNED,
            ]
            stored.set_identifiers([iban], rejected=[domain])
            await uow.contacts.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.contacts.get(contact.id)
            assert stored.identifiers[1] == Identifier(
                IdentifierKind.EMAIL_DOMAIN, "stadtwerke.example", IdentifierSource.REJECTED
            )
            with pytest.raises(ConflictError):
                await uow.contacts.add(Contact.create(name="Other", now=NOW, identifiers=[domain]))
                await uow.commit()
        other = Contact.create(name="Other", now=NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(other)
            await uow.commit()
        async with uow_factory() as uow:
            # A value moves to another contact in one transaction, given up first.
            source, target = await uow.contacts.get(contact.id), await uow.contacts.get(other.id)
            source.set_identifiers([])
            target.set_identifiers([iban])
            await uow.contacts.update(source)
            await uow.contacts.update(target)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(other.id)).identifiers == [iban]
            await uow.contacts.remove(contact.id)
            await uow.contacts.remove(other.id)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.contacts.add(Contact.create(name="New", now=NOW, identifiers=[iban, domain]))
            await uow.commit()

    async def test_a_contact_is_found_by_an_identifier(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """By kind and value, in any source; another kind or value finds none."""
        number = Identifier(IdentifierKind.CUSTOMER_NUMBER, "12345")
        learned = Identifier(
            IdentifierKind.EMAIL_DOMAIN, "muster.example", IdentifierSource.LEARNED
        )
        rejected = Identifier(IdentifierKind.CONTRACT_NUMBER, "12345", IdentifierSource.REJECTED)
        contact = Contact.create(name="Muster Werke", now=NOW, identifiers=[number])
        contact.set_learned([learned])
        contact.set_identifiers([number], rejected=[rejected])
        other = Contact.create(name="Muster Bäckerei", now=NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.contacts.add(other)
            await uow.commit()
        async with uow_factory() as uow:
            for item in (number, learned, rejected):
                assert await uow.contacts.find_by_identifier(*item.key) == contact
            meter = await uow.contacts.find_by_identifier(IdentifierKind.METER_NUMBER, "12345")
            assert meter is None
            assert await uow.contacts.find_by_identifier(number.kind, "54321") is None
            stored = await uow.contacts.get(contact.id)
            stored.set_identifiers([])
            await uow.contacts.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.contacts.find_by_identifier(*number.key) is None

    async def test_numbers_of_users(self, uow_factory: UnitOfWorkFactory) -> None:
        """A learned identifier keeps the user it belongs to and the spaces it was learned in;
        the numbers that name a user go when the user is deleted (`remove_identifiers_of`), and
        the contact gets a new version; a contact that does not name her keeps its version."""
        erika, bob = builders.user(), builders.user()
        await seed(uow_factory, erika, bob)
        spaces = frozenset({SpaceId(new_id()), SpaceId(new_id())})
        contract = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=erika.id)
        learned = IdentifierSource.LEARNED
        personnel = Identifier(
            IdentifierKind.PERSONNEL_NUMBER, "12345", learned, None, erika.id, spaces
        )
        iban = Identifier(  # a contract number that names nobody (once an IBAN)
            IdentifierKind.CONTRACT_NUMBER, "V778899", IdentifierSource.LEARNED, learned_in=spaces
        )
        bobs = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K0815", user_id=bob.id)
        bobs_too = Identifier(IdentifierKind.CUSTOMER_NUMBER, "K0816", user_id=bob.id)
        contact = Contact.create(name="Employer", now=NOW, identifiers=[contract, bobs])
        contact.set_learned([personnel, iban])
        other = Contact.create(name="Insurer", now=NOW, identifiers=[bobs_too])
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.contacts.add(other)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.contacts.get(contact.id)).identifiers == [
                bobs,
                contract,
                personnel,
                iban,
            ]
            await uow.contacts.remove_identifiers_of(erika.id)
            await uow.commit()
        async with uow_factory() as uow:
            kept = await uow.contacts.get(contact.id)
            assert kept.identifiers == [bobs, iban]
            assert kept.version == contact.version + 1
            assert (await uow.contacts.get(other.id)).version == other.version

    async def test_field_definition_round_trip(self, uow_factory: UnitOfWorkFactory) -> None:
        """Scope and choices; a field required for some of its types or, global, everywhere.
        A document type keeps its title pattern and whether it is a relation target."""
        invoice = DocumentType.create(
            name="Invoice", now=NOW, title_pattern="{document_date:YYYY} {field:Number}"
        )
        reminder = DocumentType.create(name="Reminder", now=NOW, relation_target=True)
        bound = FieldDefinition.create(
            name="Billing period",
            data_type=FieldType.CHOICE,
            now=NOW,
            document_type_ids=[invoice.id, reminder.id],
            choices=["monthly", "yearly"],
            required_types=[invoice.id],
        )
        global_ = FieldDefinition.create(
            name="Note", data_type=FieldType.TEXT, now=NOW, required=True
        )
        async with uow_factory() as uow:
            await uow.document_types.add(invoice)
            await uow.document_types.add(reminder)
            await uow.fields.add(bound)
            await uow.fields.add(global_)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.fields.get(bound.id) == bound
            assert await uow.fields.get(global_.id) == global_
            assert await uow.fields.find_by_name("NOTE") == global_
            assert (await uow.document_types.get(invoice.id)).title_pattern == (
                "{document_date:YYYY} {field:Number}"
            )
            assert await uow.document_types.get(reminder.id) == reminder
            assert not (await uow.document_types.get(invoice.id)).relation_target
            stored = await uow.fields.get(bound.id)
            assert stored.is_required_for(invoice.id)
            assert not stored.is_required_for(reminder.id)

    async def test_a_field_keeps_its_description(self, uow_factory: UnitOfWorkFactory) -> None:
        gross = FieldDefinition.create(
            name="LA_Brutto",
            data_type=FieldType.AMOUNT,
            now=NOW,
            description="Gesamtbrutto des Monats, nicht das Grundgehalt",
        )
        async with uow_factory() as uow:
            await uow.fields.add(gross)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.fields.get(gross.id)
            assert stored.description == "Gesamtbrutto des Monats, nicht das Grundgehalt"
            stored.describe("  ")
            await uow.fields.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.fields.get(gross.id)).description is None

    async def test_a_field_keeps_whether_it_is_set_by_hand(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        asn = FieldDefinition.create(
            name="ASN", data_type=FieldType.NUMBER, now=NOW, assignment=Assignment.MANUAL
        )
        async with uow_factory() as uow:
            await uow.fields.add(asn)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.fields.get(asn.id)
            assert stored.assignment is Assignment.MANUAL and not stored.is_read
            stored.assignment = Assignment.AUTO
            await uow.fields.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.fields.get(asn.id)).is_read

    async def test_a_field_keeps_its_position(self, uow_factory: UnitOfWorkFactory) -> None:
        net = FieldDefinition.create(name="Net", data_type=FieldType.AMOUNT, now=NOW, position=-3)
        async with uow_factory() as uow:
            await uow.fields.add(net)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.fields.get(net.id)
            assert stored.position == -3
            stored.place(20)
            await uow.fields.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.fields.get(net.id)).position == 20

    # --- documents ------------------------------------------------------------------------------

    async def test_document_round_trip_with_all_fields(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        contact = Contact.create(name="Bank", now=NOW)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        tags = [Tag.create(name=name, now=NOW) for name in ("a", "b")]
        definitions = [
            FieldDefinition.create(
                name=f"field {data_type}",
                data_type=data_type,
                now=NOW,
                choices=["x", "y"] if data_type is FieldType.CHOICE else (),
            )
            for data_type in FieldType
        ]
        values: dict[FieldType, object] = {
            FieldType.TEXT: "Contract 7",
            FieldType.NUMBER: Decimal("1234.5678"),
            FieldType.AMOUNT: Money(Decimal("-12.30"), "CHF"),
            FieldType.DATE: date(2026, 2, 28),
            FieldType.BOOLEAN: False,
            FieldType.CHOICE: "y",
            FieldType.LINK: Url("https://example.org/contract?id=7"),
            FieldType.PERIOD: Period(date(2026, 9, 1), date(2026, 9, 30)),
        }
        document = builders.document(owner, space)
        document.apply_changes(
            DocumentChanges(
                title="Statement",
                contact_id=contact.id,
                document_type_id=invoice.id,
                tag_ids=frozenset(tag.id for tag in tags),
                document_date=date(2026, 3, 1),
                fields={d.id: values[d.data_type] for d in definitions},
            ),
            {d.id: d for d in definitions},
            NOW,
        )
        builders.run_pipeline(document, {Node.JUDGE: UNCERTAIN})
        document.pull_events()
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.document_types.add(invoice)
            for tag in tags:
                await uow.tags.add(tag)
            for definition in definitions:
                await uow.fields.add(definition)
            await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.get(document.id) == document

    async def test_document_processing_state_round_trip(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        failed = builders.processed(owner, space, {Node.PARSE: FAILED})
        failed.retry(NOW)
        failed.pull_events()
        assert failed.processing.baseline == NOT_GREEN  # it was red: new if it ends green
        received = builders.document(owner, space)
        in_review = builders.processed(owner, space, {Node.JUDGE: UNCERTAIN})
        assert in_review.processing.status is ProcessingStatus.REVIEW
        # A person asked that the vision language model read it.
        read_again = builders.processed(owner, space, {})
        read_again.read_with_vision(NOW)
        read_again.pull_events()
        assert read_again.processing.vision
        # New since its first run; the run now compares with what it had (`metadata_digest`).
        assert read_again.new_at == NOW and read_again.processing.baseline is not None
        confirmed = builders.processed(owner, space, {Node.JUDGE: UNCERTAIN})
        confirmed.confirm(Node.APPLY_RULES, NOW)
        confirmed.pull_events()
        assert confirmed.processing.decided
        # Taken over from another system: the vision language model does not read by itself
        # in this run.
        migrated = Document.receive(
            uploaded_by=owner.id,
            space_id=space.id,
            sha256=builders.sha256(),
            original_filename="scan.pdf",
            media_type="application/pdf",
            result=OK,
            now=NOW,
            channel=Channel.MIGRATION,
        )
        migrated.pull_events()
        assert not migrated.processing.vision_by_setting and received.processing.vision_by_setting
        documents = (failed, received, in_review, read_again, confirmed, migrated)
        # The lane each first run ended in stays, whatever came after it.
        assert [document.first_lane for document in documents] == [
            Lane.RED,
            None,
            Lane.YELLOW,
            Lane.GREEN,
            Lane.YELLOW,
            None,
        ]
        async with uow_factory() as uow:
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            for document in documents:
                assert await uow.documents.get(document.id) == document

    async def test_loaded_documents_carry_no_events(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = builders.document(owner, space)
        builders.run_pipeline(document)  # events recorded but not pulled
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.get(document.id)).pull_events() == []

    async def test_many_documents_are_read_at_once(self, uow_factory: UnitOfWorkFactory) -> None:
        """The other ends of a document's relations, without a query each."""
        alice, space = await owner_with_space(uow_factory)
        documents = [builders.document(alice, space, content=f"many {n}") for n in range(3)]
        async with uow_factory() as uow:
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        first, _, third = documents
        missing = DocumentId(new_id())
        async with uow_factory() as uow:
            found = await uow.documents.find_many([first.id, third.id, missing, first.id])
            assert found == {first.id: first, third.id: third}
            assert await uow.documents.find_many([]) == {}

    async def test_original_is_unique(self, uow_factory: UnitOfWorkFactory) -> None:
        """Every file exists once per installation, whatever space it lies in."""
        alice, alice_space = await owner_with_space(uow_factory)
        bob, bob_space = await owner_with_space(uow_factory)
        first = builders.document(alice, alice_space, content="same")
        async with uow_factory() as uow:
            await uow.documents.add(first)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.find_by_sha256(first.sha256) == first
            assert await uow.documents.find_by_sha256(builders.sha256()) is None
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.documents.add(builders.document(bob, bob_space, content="same"))
                await uow.commit()

    async def test_a_document_in_the_trash_is_out_of_sight(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Every lookup, list and count sees the documents in use only, unless it asks for the
        trash; the checks before deleting what documents refer to count it."""
        alice, space = await owner_with_space(uow_factory)
        kept = builders.document(alice, space, content="kept")
        first = builders.document(alice, space, content="first gone")
        second = builders.document(alice, space, content="second gone")
        async with uow_factory() as uow:
            for document in (kept, first, second):
                await uow.documents.add(document)
            await uow.commit()
        reasons = {
            first.id: Trash(at=NOW, by=alice.id, reason=TrashReason.DELETED),
            second.id: Trash(
                at=NOW + timedelta(minutes=1),
                by=None,
                reason=TrashReason.MERGED,
                detail={"document": str(kept.id), "title": "Kept"},
            ),
        }
        async with uow_factory() as uow:
            for id, trash in reasons.items():
                document = await uow.documents.get(id)
                document.put_in_trash(trash, [alice.id])
                await uow.documents.update(document)
            await uow.commit()
        everything = DocumentFilter()
        async with uow_factory() as uow:
            assert await uow.documents.find(first.id) is None
            with pytest.raises(NotFoundError):
                await uow.documents.get(first.id)
            assert await uow.documents.find_by_sha256(first.sha256) is None
            assert set(await uow.documents.find_many([kept.id, first.id])) == {kept.id}
            both = await uow.documents.find_many([kept.id, first.id], with_trash=True)
            assert set(both) == {kept.id, first.id}
            assert [item.id for item in await uow.documents.query(everything, limit=9)] == [kept.id]
            visible = await uow.documents.query_visible(alice.id, everything, limit=9)
            assert [item.id for item in visible] == [kept.id]
            assert await uow.documents.count(everything, None) == 1
            assert await uow.documents.count(everything, alice.id) == 1
            assert await uow.documents.count_all() == 1
            assert [item.id for item in await uow.documents.list_all()] == [kept.id]
            # It still refers to its space and file.
            assert await uow.documents.exists(sha256=first.sha256)
            assert await uow.documents.exists(space=space.id)

            trashed = await uow.documents.find_in_trash(second.id)
            assert trashed is not None
            assert trashed.trash == reasons[second.id]
            assert await uow.documents.find_in_trash(kept.id) is None
            assert await uow.documents.find_with_trash(second.id) == trashed
            assert await uow.documents.find_with_trash(kept.id) == kept
            assert await uow.documents.find_in_trash_by_sha256(second.sha256) == trashed
            assert await uow.documents.find_in_trash_by_sha256(kept.sha256) is None
            latest = await uow.documents.query_trash(alice.id, limit=1)
            assert [item.id for item in latest] == [second.id]
            after = TrashPosition(at=reasons[second.id].at, id=second.id)
            rest = await uow.documents.query_trash(None, after=after, limit=9)
            assert [item.id for item in rest] == [first.id]
            assert await uow.documents.count_trash(None) == 2
            assert await uow.documents.count_trash(alice.id, space=space.id) == 2
            assert await uow.documents.count_trash(builders.user().id) == 0
            of_space = await uow.documents.query_trash(None, space=space.id, limit=9)
            assert [item.id for item in of_space] == [second.id, first.id]
            elsewhere = SpaceId(new_id())
            assert await uow.documents.query_trash(None, space=elsewhere, limit=9) == []
            second_page = await uow.documents.query_trash(None, offset=1, limit=9)
            assert [item.id for item in second_page] == [first.id]
            # By the end of the id, as `DocumentFilter.ids`, or by the whole id.
            ends = frozenset({short_id(first.id), kept.id.hex})
            by_end = await uow.documents.query_trash(alice.id, ids=ends, limit=9)
            assert [item.id for item in by_end] == [first.id]
            due = await uow.documents.trash_due(NOW, limit=9)
            assert [item.id for item in due] == [first.id]
            assert await uow.documents.trash_due(NOW - timedelta(seconds=1), limit=9) == []
            assert await uow.documents.merged_in_trash() == {second.id: kept.id}

            # Out of the trash, it is in sight again.
            trashed.restore(NOW + timedelta(minutes=2))
            await uow.documents.update(trashed)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.get(second.id)).trash is None
            assert await uow.documents.count_trash(None) == 1
            # Removing a document in the trash deletes it for good.
            await uow.documents.remove(first.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.find_with_trash(first.id) is None

    async def test_a_file_in_the_trash_may_come_in_again(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """The originals are unique among the documents in use: a document in the trash may
        share its file with one that came in again, until it is restored."""
        alice, space = await owner_with_space(uow_factory)
        old = builders.document(alice, space, content="again")
        version = DocumentVersion(
            document_id=old.id,
            number=1,
            sha256=old.sha256,
            original_filename="scan.pdf",
            media_type="application/pdf",
            kind=VersionKind.RECEIVED,
            created_at=NOW,
            created_by=alice.id,
        )
        async with uow_factory() as uow:
            await uow.documents.add(old)
            await uow.document_versions.add(version)
            await uow.commit()
        async with uow_factory() as uow:
            document = await uow.documents.get(old.id)
            document.put_in_trash(Trash(at=NOW, by=alice.id, reason=TrashReason.DELETED))
            await uow.documents.update(document)
            await uow.document_versions.mark_trashed(old.id, True)
            await uow.commit()
        new = builders.document(alice, space, content="again")
        again = replace(version, document_id=new.id)
        async with uow_factory() as uow:
            assert await uow.document_versions.find_by_sha256(old.sha256) is None
            assert await uow.document_versions.find_in_trash_by_sha256(old.sha256) == version
            await uow.documents.add(new)
            await uow.document_versions.add(again)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.find_by_sha256(old.sha256) == new
            assert await uow.document_versions.find_by_sha256(old.sha256) == again
            assert await uow.document_versions.find_in_trash_by_sha256(old.sha256) == version
        # Restored while the file lives in the other: the uniqueness refuses it.
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                document = await _with_trash(uow, old.id)
                document.restore(NOW)
                await uow.documents.update(document)
                await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(new.id)
            await uow.commit()
        async with uow_factory() as uow:
            document = await _with_trash(uow, old.id)
            document.restore(NOW)
            await uow.documents.update(document)
            await uow.document_versions.mark_trashed(old.id, False)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.find_by_sha256(old.sha256) == document
            assert await uow.document_versions.find_by_sha256(old.sha256) == version
            assert await uow.document_versions.find_in_trash_by_sha256(old.sha256) is None

    async def test_document_facts_tell_the_contacts_that_show_them(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Only confirmed documents with a contact count, and facts not rejected."""
        owner, space = await owner_with_space(uow_factory)
        utility, bank = (Contact.create(name=name, now=NOW) for name in ("Stadtwerke", "Bank"))
        own = (IdentifierKind.IBAN, "DE02120300000000202051")
        customer = (IdentifierKind.CUSTOMER_NUMBER, "12345678")
        other = (IdentifierKind.METER_NUMBER, "7654321")
        documents = [builders.processed(owner, space) for _ in range(4)]
        shows = [{own, customer}, {own}, {other}, {own}]
        for document, contact in zip(documents, [utility, bank, utility, None], strict=True):
            document.contact_id = None if contact is None else contact.id
        for document in (documents[0], documents[1], documents[3]):
            document.mark_confirmed(NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(utility)
            await uow.contacts.add(bank)
            for document, keys in zip(documents, shows, strict=True):
                await uow.documents.add(document)
                await uow.document_facts.replace_found(document.id, [found(*key) for key in keys])
            await uow.commit()
        unknown = (IdentifierKind.EMAIL_DOMAIN, "example.org")
        async with uow_factory() as uow:
            assert await uow.document_facts.contacts_of([own, customer, other, unknown]) == {
                own: frozenset({utility.id, bank.id}),
                customer: frozenset({utility.id}),
            }
            assert await uow.document_facts.contacts_of([]) == {}
            await uow.document_facts.replace_found(documents[0].id, [found(*customer)])
            await uow.documents.remove(documents[1].id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_facts.contacts_of([own, customer]) == {
                customer: frozenset({utility.id})
            }

    async def test_document_facts_tell_where_they_stand_confirmed(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Only confirmed documents with a contact, facts not rejected, of the kinds asked; a
        document without a date is dated by the day it came; the owner of the personal space it
        lies in."""
        owner, space = await owner_with_space(uow_factory)
        utility = Contact.create(name="Stadtwerke", now=NOW)
        iban = (IdentifierKind.IBAN, "DE02120300000000202051")
        invoice = (IdentifierKind.INVOICE_NUMBER, "R-4711")
        meter = (IdentifierKind.METER_NUMBER, "7654321")
        documents = [builders.processed(owner, space) for _ in range(4)]
        for document in documents:
            document.contact_id = utility.id
        documents[0].document_date = date(2026, 9, 30)
        documents[3].contact_id = None
        for document in (documents[0], documents[1], documents[3]):
            document.mark_confirmed(NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(utility)
            for document in documents:
                await uow.documents.add(document)
                await uow.document_facts.replace_found(
                    document.id, [found(*iban), found(*invoice), found(*meter, position=40)]
                )
            await uow.document_facts.decide(
                documents[1].id, replace(found(*meter, position=40), state=FactState.REJECTED)
            )
            await uow.commit()
        async with uow_factory() as uow:
            seen = await uow.document_facts.sightings(
                [IdentifierKind.IBAN, IdentifierKind.METER_NUMBER]
            )
            assert await uow.document_facts.sightings([]) == []
        assert sorted((item.document, item.fact.key) for item in seen) == sorted(
            [(documents[0].id, iban), (documents[0].id, meter), (documents[1].id, iban)]
        )
        assert {item.contact for item in seen} == {utility.id}
        assert {item.owner for item in seen} == {owner.id}  # their personal space
        dated = {item.document: item.dated for item in seen}
        assert dated[documents[0].id] == date(2026, 9, 30)
        assert dated[documents[1].id] == documents[1].created_at.date()
        assert next(item.fact for item in seen if item.fact.key == meter).position == 40

    async def test_document_facts_keep_what_they_are_and_a_person_s_decision(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A fact keeps its role, origins, as written, position and holder; the facts found
        again replace those found before, but not what a person decided."""
        owner, space = await owner_with_space(uow_factory)
        document = builders.processed(owner, space)
        iban = DocumentFact(
            kind=IdentifierKind.IBAN,
            value="DE02120300000000202051",
            origins=frozenset({FactOrigin.PATTERN, FactOrigin.CODE}),
            written="DE02 1203 0000 0000 2020 51",
            position=120,
            holder=Holder(HolderKind.THIRD_PARTY, HolderSource.RULE, "Stadtwerke Musterstadt"),
        )
        meter = found(IdentifierKind.METER_NUMBER, "7654321", position=40)
        coded = found(IdentifierKind.CUSTOMER_NUMBER, "777", position=None)
        async with uow_factory() as uow:
            await uow.documents.add(document)
            assert await uow.document_facts.of_document(document.id) == []
            await uow.document_facts.replace_found(document.id, [iban, coded, meter])
            await uow.commit()
        async with uow_factory() as uow:
            # As the text reads: by position, those only in a code last.
            assert await uow.document_facts.of_document(document.id) == [meter, iban, coded]
            # Several documents at once; one without facts is left out.
            other = DocumentId(new_id())
            assert await uow.document_facts.of_documents([document.id, other]) == {
                document.id: [meter, iban, coded]
            }
        rejected = replace(meter, state=FactState.REJECTED)
        async with uow_factory() as uow:
            await uow.document_facts.decide(document.id, rejected)
            with pytest.raises(ValidationError):
                await uow.document_facts.decide(document.id, meter)  # a decision is a person's
            with pytest.raises(ValidationError):
                await uow.document_facts.replace_found(document.id, [rejected])
            with pytest.raises(ValidationError):
                await uow.document_facts.replace_found(document.id, [meter, meter])
            await uow.commit()
        again = replace(meter, written="765 4321")
        async with uow_factory() as uow:
            await uow.document_facts.replace_found(document.id, [again, coded])
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_facts.of_document(document.id) == [rejected, coded]
            await uow.documents.remove(document.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_facts.of_document(document.id) == []

    async def test_a_person_s_decision_about_a_fact_is_withdrawn(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A fact a source found is as found again, one only a person gave goes; a fact as
        found stays as it is."""
        owner, space = await owner_with_space(uow_factory)
        document = builders.processed(owner, space)
        meter = found(IdentifierKind.METER_NUMBER, "7654321", position=40)
        iban = found(IdentifierKind.IBAN, "DE02120300000000202051", position=10)
        given = DocumentFact(
            kind=IdentifierKind.INVOICE_NUMBER,
            value="4711",
            origins=frozenset({FactOrigin.PERSON}),
            state=FactState.ADDED,
        )
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.document_facts.replace_found(document.id, [meter, iban])
            await uow.document_facts.decide(document.id, replace(meter, state=FactState.REJECTED))
            await uow.document_facts.decide(document.id, given)
            await uow.commit()
        async with uow_factory() as uow:
            for key in (meter.key, given.key, iban.key, (IdentifierKind.IBAN, "DE00")):
                await uow.document_facts.withdraw(document.id, key)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_facts.of_document(document.id) == [iban, meter]

    async def test_versions_of_a_document(self, uow_factory: UnitOfWorkFactory) -> None:
        """A document's versions in their order; a file once per installation across all
        versions; a number once per document; gone with their document."""
        owner, space = await owner_with_space(uow_factory)
        document, other = builders.processed(owner, space), builders.processed(owner, space)
        first = DocumentVersion(
            document_id=document.id,
            number=1,
            sha256=document.sha256,
            original_filename="stack.pdf",
            media_type="application/pdf",
            kind=VersionKind.RECEIVED,
            created_at=NOW,
            created_by=owner.id,
        )
        second = replace(
            first,
            number=2,
            sha256=Sha256(hashlib.sha256(b"part").hexdigest()),
            original_filename="part.pdf",
            kind=VersionKind.EDITED,
            created_at=NOW + timedelta(minutes=1),
            detail={"from": 1, "pages": [5, 6]},
        )
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.documents.add(other)
            await uow.document_versions.add(second)
            await uow.document_versions.add(first)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_versions.of_document(document.id) == [first, second]
            assert await uow.document_versions.of_document(other.id) == []
            assert await uow.document_versions.find_by_sha256(second.sha256) == second
            assert await uow.document_versions.find_by_sha256(other.sha256) is None
        for clash in (
            replace(second, document_id=other.id, number=1),  # the file of another version
            replace(first, sha256=other.sha256),  # the number again
        ):
            with pytest.raises(ConflictError):
                async with uow_factory() as uow:
                    await uow.document_versions.add(clash)
                    await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(document.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_versions.of_document(document.id) == []
            assert await uow.document_versions.find_by_sha256(first.sha256) is None
            # Gone with it: its files may come in again.
            await uow.document_versions.add(replace(second, document_id=other.id, number=1))
            await uow.commit()

    async def test_versions_relations_and_the_log_are_copies(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """What a unit hands over or gets back is its own: changing it after the write or the
        read changes nothing stored."""
        owner, space = await owner_with_space(uow_factory)
        newer, older = builders.processed(owner, space), builders.processed(owner, space)
        version = DocumentVersion(
            document_id=newer.id,
            number=1,
            sha256=newer.sha256,
            original_filename="scan.pdf",
            media_type="application/pdf",
            kind=VersionKind.RECEIVED,
            created_at=NOW,
            created_by=owner.id,
            detail={"pages": 1},
        )
        relation = Relation(
            newer=newer.id,
            older=older.id,
            origin=RelationOrigin.LEKTO,
            state=RelationState.SUGGESTED,
            evidence={"kind": "mail"},
            created_at=NOW,
        )
        run = NodeRun(
            document_id=newer.id,
            node=Node.RECEIVE,
            run=1,
            result=NodeResult(outcome=Outcome.OK, output={"pages": 1}),
            pipeline_version="0.1.0",
            started_at=NOW,
            duration=timedelta(0),
        )

        def change(version: DocumentVersion, relation: Relation, run: NodeRun) -> None:
            version.detail["pages"] = 9
            relation.evidence["kind"] = "changed"
            run.result.output["pages"] = 9

        async with uow_factory() as uow:
            for document in (newer, older):
                await uow.documents.add(document)
            await uow.document_versions.add(version)
            await uow.document_relations.put(relation)
            await uow.processing_log.append(run)
            change(version, relation, run)
            await uow.commit()
        for _ in range(2):
            async with uow_factory() as uow:
                (stored_version,) = await uow.document_versions.of_document(newer.id)
                stored_relation = await uow.document_relations.find(newer.id, older.id)
                (stored_run,) = await uow.processing_log.list_for(newer.id)
                assert stored_version.detail == {"pages": 1}
                assert stored_relation is not None
                assert stored_relation.evidence == {"kind": "mail"}
                assert stored_run.result.output == {"pages": 1}
                change(stored_version, stored_relation, stored_run)
                await uow.commit()

    async def test_a_version_moves_to_another_document(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A merged document's version goes to the target under the next number, its file the
        same; not onto a number taken, and only from where it is."""
        owner, space = await owner_with_space(uow_factory)
        source, target = builders.processed(owner, space), builders.processed(owner, space)
        mine = DocumentVersion(
            document_id=source.id,
            number=1,
            sha256=source.sha256,
            original_filename="scan.pdf",
            media_type="application/pdf",
            kind=VersionKind.RECEIVED,
            created_at=NOW,
            created_by=owner.id,
        )
        kept = replace(mine, document_id=target.id, sha256=target.sha256)
        moved = replace(mine, document_id=target.id, number=2, detail={"moved": {"version": 1}})
        async with uow_factory() as uow:
            await uow.documents.add(source)
            await uow.documents.add(target)
            await uow.document_versions.add(mine)
            await uow.document_versions.add(kept)
            await uow.commit()
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.document_versions.move(mine, replace(moved, number=1))
                await uow.commit()
        async with uow_factory() as uow:
            await uow.document_versions.move(mine, moved)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_versions.of_document(source.id) == []
            assert await uow.document_versions.of_document(target.id) == [kept, moved]
            assert await uow.document_versions.find_by_sha256(source.sha256) == moved
            with pytest.raises(NotFoundError):
                await uow.document_versions.move(mine, replace(moved, number=3))

    async def test_relations_between_documents(self, uow_factory: UnitOfWorkFactory) -> None:
        """A relation from the newer to the older document: found from either end, replaced in
        place, removed, and gone with either document."""
        owner, space = await owner_with_space(uow_factory)
        invoice, reminder, other = (builders.processed(owner, space) for _ in range(3))
        relation = Relation(
            newer=reminder.id,
            older=invoice.id,
            origin=RelationOrigin.LEKTO,
            state=RelationState.SUGGESTED,
            evidence={"kind": "fact", "fact_kind": "invoice_number", "value": "4711"},
            created_at=NOW,
        )
        async with uow_factory() as uow:
            for document in (invoice, reminder, other):
                await uow.documents.add(document)
            await uow.document_relations.put(relation)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_relations.of_document(invoice.id) == [relation]
            assert await uow.document_relations.of_document(reminder.id) == [relation]
            assert await uow.document_relations.of_document(other.id) == []
            assert await uow.document_relations.find(reminder.id, invoice.id) == relation
            assert await uow.document_relations.find(invoice.id, reminder.id) is None
        accepted = replace(
            relation,
            state=RelationState.SET,
            decided_by=owner.id,
            decided_at=NOW + timedelta(minutes=1),
            decided_via=builders.VIA,
        )
        later = Relation(
            newer=other.id,
            older=invoice.id,
            origin=RelationOrigin.PERSON,
            state=RelationState.SET,
            created_at=NOW + timedelta(minutes=2),
        )
        async with uow_factory() as uow:
            await uow.document_relations.put(accepted)
            await uow.document_relations.put(later)
            await uow.commit()
        async with uow_factory() as uow:
            # Newest first.
            assert await uow.document_relations.of_documents([invoice.id]) == [later, accepted]
            # Of several documents: each relation once, though both its documents are asked.
            several = [reminder.id, other.id, invoice.id]
            assert await uow.document_relations.of_documents(several) == [later, accepted]
            await uow.document_relations.remove(other.id, invoice.id)
            await uow.document_relations.remove(other.id, reminder.id)  # none: nothing
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_relations.of_document(invoice.id) == [accepted]
            await uow.documents.remove(reminder.id)
            await uow.document_relations.put(later)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_relations.of_document(invoice.id) == [later]
            # Gone with the older document too.
            await uow.documents.remove(invoice.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.document_relations.of_document(other.id) == []

    async def test_remove_document(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = builders.document(owner, space)
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(document.id)
            assert await uow.documents.find(document.id) is None
            with pytest.raises(NotFoundError):
                await uow.documents.remove(document.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.find(document.id) is None

    async def test_visible_documents_follow_the_permission_rules(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, reader, stranger = builders.user(), builders.user(), builders.user()
        private = builders.personal_space(owner)
        shared = builders.space(owner, "Shared", readers=[reader])
        reader_default = builders.personal_space(reader)
        await seed(uow_factory, owner, reader, stranger, spaces=(private, shared, reader_default))
        documents = [
            builders.processed(owner, private),
            builders.processed(owner, shared),
            builders.processed(owner, shared, {Node.JUDGE: UNCERTAIN}),
            builders.processed(owner, shared, {Node.OCR: FAILED}),
            builders.document(owner, shared),
            builders.processed(reader, shared),
            builders.processed(reader, shared, {Node.JUDGE: UNCERTAIN}),
            builders.processed(reader, reader_default),
        ]
        async with uow_factory() as uow:
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        spaces = {space.id: space for space in (private, shared, reader_default)}
        async with uow_factory() as uow:
            for user in (owner, reader, stranger):
                expected = {
                    document.id
                    for document in documents
                    if can_read_document(user, document, spaces[document.space_id])
                }
                queried = await uow.documents.query_visible(user.id, DocumentFilter(), limit=100)
                assert {document.id for document in queried} == expected, user.username
                for lane in (Lane.YELLOW, Lane.RED, None):
                    only = DocumentFilter(lanes=frozenset({lane}), spaces=frozenset({shared.id}))
                    found = await uow.documents.query_visible(user.id, only, limit=100)
                    wanted = {
                        d.id
                        for d in documents
                        if d.id in expected and d.lane is lane and d.space_id == shared.id
                    }
                    assert {d.id for d in found} == wanted, (user.username, lane)
        assert len(expected) == 0  # the stranger sees nothing
        async with uow_factory() as uow:
            every = await uow.documents.query(DocumentFilter(), limit=100)
            assert {d.id for d in every} >= {d.id for d in documents}
            yellow = DocumentFilter(lanes=frozenset({Lane.YELLOW}), spaces=frozenset({shared.id}))
            yellow_ids = {d.id for d in await uow.documents.query(yellow, limit=100)}
            assert yellow_ids == {d.id for d in documents if d.lane is Lane.YELLOW}

    async def test_confirmed_documents(self, uow_factory: UnitOfWorkFactory) -> None:
        """The time a person confirmed the metadata is kept; documents filter and count by it."""
        owner, space = await owner_with_space(uow_factory)
        early, late, never = (builders.processed(owner, space) for _ in range(3))
        early.mark_confirmed(NOW)
        late.mark_confirmed(NOW + timedelta(hours=1))
        async with uow_factory() as uow:
            for document in (early, late, never):
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.get(late.id)).confirmed_at == NOW + timedelta(hours=1)
            assert (await uow.documents.get(never.id)).confirmed_at is None
            confirmed = await uow.documents.query(DocumentFilter(confirmed=True), limit=9)
            assert {document.id for document in confirmed} == {early.id, late.id}
            open_ = await uow.documents.query(DocumentFilter(confirmed=False), limit=9)
            assert [document.id for document in open_] == [never.id]
            assert await uow.documents.count_confirmed() == 2
            assert await uow.documents.count_confirmed(after=NOW) == 1
            assert await uow.documents.count_all() == 3

    async def test_dated_documents(self, uow_factory: UnitOfWorkFactory) -> None:
        """`dated`: contact, type and document date are set, the documents a series can have."""
        owner, home = await owner_with_space(uow_factory)
        contact = Contact.create(name="Stadtwerke", now=NOW)
        kind = DocumentType.create(name="Rechnung", now=NOW)
        full, no_date, no_type, bare = (builders.processed(owner, home) for _ in range(4))
        for document in (full, no_date, no_type):
            document.contact_id = contact.id
        for document in (full, no_date):
            document.document_type_id = kind.id
        for document in (full, no_type):
            document.document_date = date(2026, 3, 1)
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.document_types.add(kind)
            for document in (full, no_date, no_type, bare):
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            dated = await uow.documents.query(DocumentFilter(dated=True), limit=9)
            assert [item.id for item in dated] == [full.id]
            assert len(await uow.documents.query(DocumentFilter(), limit=9)) == 4
            # Where they stand in time, read without them.
            aged = await uow.documents.ages(DocumentFilter(dated=True), limit=9)
            assert aged == [(full.id, date(2026, 3, 1), full.created_at)]
            everyone = await uow.documents.ages(DocumentFilter(), limit=9)
            assert sorted(everyone) == sorted(
                (item.id, item.document_date, item.created_at)
                for item in (full, no_date, no_type, bare)
            )
            assert len(await uow.documents.ages(DocumentFilter(), limit=2)) == 2

    async def test_a_document_keeps_its_resubmission_retention_and_hidden_state(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """The resubmission, the retention date and the state hidden are stored, and documents
        filter by them; types and tags keep their retention periods."""
        owner, home = await owner_with_space(uow_factory)
        kind = DocumentType.create(name="Rechnung", now=NOW)
        kind.set_retention(RetentionPeriod(DateTrigger(base=DateBase.DOCUMENT_DATE)))
        tag = Tag.create(name="Steuer", now=NOW)
        tag.set_retention(RetentionPeriod.never())
        due, ahead, kept, hidden, bare = (builders.processed(owner, home) for _ in range(5))
        due.resubmit(
            Resubmission(day=date(2026, 3, 1), note="Frist prüfen", at=NOW, by=owner.id), NOW
        )
        due.keep(
            Retention(
                until=date(2026, 3, 15), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=kind.id
            ),
            NOW,
        )
        ahead.keep(
            Retention(until=date(2036, 12, 31), origin=RetentionOrigin.TAG, source_id=tag.id), NOW
        )
        kept.set_retention(
            Retention(until=KEPT_FOR_GOOD, origin=RetentionOrigin.MANUAL, by=owner.id, at=NOW),
            NOW,
        )
        rule = RuleId(UUID(int=7))
        hidden.hide(Hidden(at=NOW, rule_id=rule, rule_version=2))
        async with uow_factory() as uow:
            await uow.document_types.add(kind)
            await uow.tags.add(tag)
            for document in (due, ahead, kept, hidden, bare):
                await uow.documents.add(document)
            await uow.commit()

        async def found(filter: DocumentFilter) -> set[DocumentId]:
            async with uow_factory() as uow:
                return {item.id for item in await uow.documents.query(filter, limit=9)}

        async with uow_factory() as uow:
            assert (await uow.document_types.get(kind.id)).retention == kind.retention
            assert (await uow.tags.get(tag.id)).retention == RetentionPeriod.never()
            stored = await uow.documents.get(due.id)
            assert stored.resubmission == due.resubmission
            assert stored.retention == due.retention
            assert (await uow.documents.get(kept.id)).retention == kept.retention
            assert (await uow.documents.get(hidden.id)).hidden == Hidden(
                at=NOW, rule_id=rule, rule_version=2
            )
            assert (await uow.documents.get(bare.id)).hidden is None
        everyone = {due.id, ahead.id, kept.id, hidden.id, bare.id}
        assert await found(DocumentFilter(hidden=True)) == {hidden.id}
        assert await found(DocumentFilter(hidden=False)) == everyone - {hidden.id}
        assert await found(DocumentFilter()) == everyone
        # Expired on the day itself; kept for good never.
        today = date(2026, 3, 15)
        assert await found(DocumentFilter(expiry=Expiry(today, expired=True))) == {due.id}
        assert await found(DocumentFilter(expiry=Expiry(today, expired=False))) == everyone - {
            due.id
        }
        assert await found(DocumentFilter(expiry=Expiry(date(2026, 3, 14), True))) == set()
        # A resubmission counts only in the spaces the caller edits.
        assert await found(DocumentFilter(resubmission=Resubmitted(True))) == {due.id}
        mine = frozenset({home.id})
        assert await found(DocumentFilter(resubmission=Resubmitted(True, mine))) == {due.id}
        assert await found(DocumentFilter(resubmission=Resubmitted(True, frozenset()))) == set()
        assert await found(DocumentFilter(resubmission=Resubmitted(False, mine))) == everyone - {
            due.id
        }
        assert await found(DocumentFilter(resubmission=Resubmitted(False, frozenset()))) == everyone

        def dated(
            field: ConditionField,
            op: Operator,
            value: str | None = None,
            spaces: frozenset[SpaceId] | None = None,
        ) -> DocumentFilter:
            check = Check(condition=Condition(field=field, op=op, value=value), spaces=spaces)
            return DocumentFilter(checks=Group(mode="all", items=(check,)))

        resubmission, retention = ConditionField.RESUBMISSION, ConditionField.RETENTION
        # As the rules compare the days: kept for good is set and after every day, before none.
        assert await found(dated(retention, Operator.PRESENT)) == {due.id, ahead.id, kept.id}
        assert await found(dated(retention, Operator.MISSING)) == {hidden.id, bare.id}
        assert await found(dated(retention, Operator.GT, "2030-01-01")) == {ahead.id, kept.id}
        assert await found(dated(retention, Operator.LT, "2030-01-01")) == {due.id}
        assert await found(dated(retention, Operator.IS, "2026-03-15")) == {due.id}
        assert await found(dated(retention, Operator.GT, "2026-03-15")) == {ahead.id, kept.id}
        assert await found(dated(retention, Operator.LT, "2026-03-15")) == set()
        # Only a resubmission is seen by the spaces the caller edits, not a retention date.
        assert await found(dated(retention, Operator.PRESENT, spaces=frozenset())) == {
            due.id,
            ahead.id,
            kept.id,
        }
        assert await found(dated(resubmission, Operator.IS, "2026-03-01")) == {due.id}
        assert await found(dated(resubmission, Operator.LT, "2026-03-01")) == set()
        # Outside the spaces the caller edits a document has none.
        assert await found(dated(resubmission, Operator.PRESENT, spaces=mine)) == {due.id}
        assert await found(dated(resubmission, Operator.PRESENT, spaces=frozenset())) == set()
        assert await found(dated(resubmission, Operator.MISSING, spaces=frozenset())) == everyone
        async with uow_factory() as uow:
            assert await uow.documents.count(DocumentFilter(hidden=False), None) == 4

    async def test_a_resubmission_a_rule_set_keeps_its_rule(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, home = await owner_with_space(uow_factory)
        ruled, by_hand = (builders.processed(owner, home) for _ in range(2))
        rule = RuleId(UUID(int=11))
        ruled.resubmit(Resubmission(day=date(2026, 3, 1), at=NOW, rule_id=rule), NOW)
        by_hand.resubmit(Resubmission(day=date(2026, 3, 2), at=NOW, by=owner.id), NOW)
        async with uow_factory() as uow:
            await uow.documents.add(ruled)
            await uow.documents.add(by_hand)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.get(ruled.id)).resubmission == ruled.resubmission
            assert (await uow.documents.get(ruled.id)).resubmission.rule_id == rule  # type: ignore[union-attr]
            assert (await uow.documents.get(by_hand.id)).resubmission == by_hand.resubmission

    async def test_the_documents_in_use_a_retention_date_came_from(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """By the type, type group or tag; one in the trash does not count."""
        owner, home = await owner_with_space(uow_factory)
        kind, other = (
            DocumentType.create(name="Rechnung", now=NOW),
            DocumentType.create(name="Brief", now=NOW),
        )
        tag = Tag.create(name="Steuer", now=NOW)
        first, second, trashed, elsewhere, plain = (
            builders.processed(owner, home) for _ in range(5)
        )
        first.keep(
            Retention(
                until=date(2026, 3, 15), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=kind.id
            ),
            NOW,
        )
        second.keep(
            Retention(
                until=date(2026, 4, 15),
                origin=RetentionOrigin.DOCUMENT_TYPE_GROUP,
                source_id=kind.id,
            ),
            NOW,
        )
        trashed.keep(
            Retention(
                until=date(2026, 3, 15), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=kind.id
            ),
            NOW,
        )
        trashed.put_in_trash(Trash(at=NOW, by=owner.id, reason=TrashReason.DELETED))
        elsewhere.keep(
            Retention(
                until=date(2026, 3, 15), origin=RetentionOrigin.DOCUMENT_TYPE, source_id=other.id
            ),
            NOW,
        )
        plain.set_retention(
            Retention(until=KEPT_FOR_GOOD, origin=RetentionOrigin.MANUAL, by=owner.id, at=NOW), NOW
        )
        async with uow_factory() as uow:
            await uow.document_types.add(kind)
            await uow.document_types.add(other)
            await uow.tags.add(tag)
            for document in (first, second, trashed, elsewhere, plain):
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert set(await uow.documents.retained_by(kind.id)) == {first.id, second.id}
            assert await uow.documents.retained_by(other.id) == [elsewhere.id]
            assert await uow.documents.retained_by(tag.id) == []

    async def test_the_documents_dated_by_their_resubmission_or_retention_date(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Each own date by its column, in the spaces asked for; none in the trash."""
        owner, space = await owner_with_space(uow_factory)
        other = builders.space(owner)
        first, second, elsewhere, gone, bare = (
            builders.document(owner, where, content=f"{where.id}{n}")
            for n, where in enumerate((space, space, other, space, space))
        )
        for document, resubmission, until in (
            (first, date(2027, 3, 5), date(2027, 3, 20)),
            (second, date(2027, 3, 6), date(2027, 3, 25)),
            (elsewhere, date(2027, 3, 7), date(2027, 3, 26)),
            (gone, date(2027, 3, 8), date(2027, 3, 27)),
        ):
            document.resubmit(Resubmission(day=resubmission, at=NOW, by=owner.id), NOW)
            document.set_retention(
                Retention(until=until, origin=RetentionOrigin.MANUAL, by=owner.id, at=NOW), NOW
            )
        gone.put_in_trash(Trash(at=NOW, by=owner.id, reason=TrashReason.DELETED))
        async with uow_factory() as uow:
            await uow.spaces.add(other)
            for document in (first, second, elsewhere, gone, bare):
                await uow.documents.add(document)
            await uow.commit()
        window = (date(2027, 3, 1), date(2027, 3, 31))
        resubmitted = DateSource(column=DateColumn.RESUBMISSION)
        retained = DateSource(column=DateColumn.RETENTION)
        async with uow_factory() as uow:
            assert await uow.documents.dated(resubmitted, *window, spaces=None) == sorted(
                [
                    (first.id, date(2027, 3, 5)),
                    (second.id, date(2027, 3, 6)),
                    (elsewhere.id, date(2027, 3, 7)),
                ]
            )
            assert await uow.documents.dated(retained, *window, spaces=[space.id]) == sorted(
                [(first.id, date(2027, 3, 20)), (second.id, date(2027, 3, 25))]
            )
            assert await uow.documents.dated(
                retained, date(2027, 3, 21), date(2027, 3, 26), spaces=None
            ) == sorted([(second.id, date(2027, 3, 25)), (elsewhere.id, date(2027, 3, 26))])
            assert (
                await uow.documents.dated(resubmitted, date(2027, 3, 20), window[1], spaces=None)
                == []
            )

    async def test_the_retention_bases_of_documents(self, uow_factory: UnitOfWorkFactory) -> None:
        """What the retention dates are computed from, read without the documents: type, tags,
        document date, the values of the fields asked for alone, when it came in; whether it is
        done (green and out of processing) and whether a person set its date; by id, in pages,
        none in the trash."""
        owner, home = await owner_with_space(uow_factory)
        kind, other = (DocumentType.create(name=name, now=NOW) for name in ("Rechnung", "Brief"))
        tax, receipts = (Tag.create(name=name, now=NOW) for name in ("Steuer", "Belege"))
        due = FieldDefinition.create(name="Due", data_type=FieldType.DATE, now=NOW)
        term = FieldDefinition.create(name="Term", data_type=FieldType.PERIOD, now=NOW)
        note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
        done, yellow, processing, by_hand, trashed, elsewhere = (
            builders.processed(owner, home) for _ in range(6)
        )
        for document in (done, yellow, processing, by_hand, trashed):
            document.document_type_id = kind.id
        elsewhere.document_type_id = other.id
        done.tag_ids = {tax.id, receipts.id}
        done.document_date = date(2026, 3, 1)
        done.fields = {
            due.id: date(2027, 1, 31),
            term.id: Period(date(2026, 1, 1), date(2026, 12, 31)),
            note.id: "Kündigung",
        }
        done.keep(
            Retention(until=date(2036, 12, 31), origin=RetentionOrigin.TAG, source_id=tax.id), NOW
        )
        yellow.lane = Lane.YELLOW
        processing.processing.status = ProcessingStatus.PROCESSING
        by_hand.set_retention(
            Retention(until=date(2030, 6, 30), origin=RetentionOrigin.MANUAL, by=owner.id, at=NOW),
            NOW,
        )
        trashed.put_in_trash(Trash(at=NOW, by=owner.id, reason=TrashReason.DELETED))
        async with uow_factory() as uow:
            for item in (kind, other):
                await uow.document_types.add(item)
            for tag in (tax, receipts):
                await uow.tags.add(tag)
            for definition in (due, term, note):
                await uow.fields.add(definition)
            for document in (done, yellow, processing, by_hand, trashed, elsewhere):
                await uow.documents.add(document)
            await uow.commit()

        def basis(
            document: Document, *, fields: dict[FieldId, Any], is_done: bool, manual: bool
        ) -> RetentionBasis:
            return RetentionBasis(
                id=document.id,
                document_type_id=document.document_type_id,
                tag_ids=frozenset(document.tag_ids),
                document_date=document.document_date,
                fields=fields,
                created_at=document.created_at,
                done=is_done,
                by_hand=manual,
            )

        dates = {due.id: date(2027, 1, 31), term.id: Period(date(2026, 1, 1), date(2026, 12, 31))}
        expected = sorted(
            [
                basis(done, fields=dates, is_done=True, manual=False),
                basis(yellow, fields={}, is_done=False, manual=False),
                basis(processing, fields={}, is_done=False, manual=False),
                basis(by_hand, fields={}, is_done=True, manual=True),
            ],
            key=lambda item: item.id,
        )
        of_kind = DocumentFilter(document_types=frozenset({kind.id}))
        async with uow_factory() as uow:
            bases = uow.documents.retention_bases
            assert await bases(of_kind, [due.id, term.id], limit=9) == expected
            # The fields asked for alone; none asked, none read.
            (only,) = await bases(
                DocumentFilter(tags=(frozenset({receipts.id}),)), [due.id], limit=9
            )
            assert only.fields == {due.id: date(2027, 1, 31)}
            (bare,) = await bases(DocumentFilter(tags=(frozenset({tax.id}),)), [], limit=9)
            assert bare.fields == {} and bare.tag_ids == {tax.id, receipts.id}
            # In pages by id.
            first = await bases(of_kind, [due.id, term.id], limit=2)
            rest = await bases(of_kind, [due.id, term.id], after=first[-1].id, limit=9)
            assert first + rest == expected
            assert await bases(of_kind, [], after=expected[-1].id, limit=9) == []
            every = await bases(DocumentFilter(), [], limit=9)
            assert [item.id for item in every] == sorted(
                document.id for document in (done, yellow, processing, by_hand, elsewhere)
            )

    async def test_decided_spaces(self, uow_factory: UnitOfWorkFactory) -> None:
        """When a person decided a document's space is kept; such documents are labelled (the
        classifier's examples) and count as decisions; the decided spaces of the confirmed
        documents a reader may read (those that vote as neighbours) are known, one in its
        uploader's personal space as the reader's own."""
        owner, home = await owner_with_space(uow_factory)
        other, theirs = await owner_with_space(uow_factory)
        shared = builders.space(owner, "Haushalt", readers=[other])
        placed, kept, confirmed, plain = (builders.processed(owner, home) for _ in range(4))
        placed.move_to(shared.id, NOW + timedelta(hours=2), by_person=True)
        placed.mark_confirmed(NOW)
        kept.confirm_space(NOW)
        kept.mark_confirmed(NOW)
        confirmed.mark_confirmed(NOW - timedelta(hours=1))
        foreign = builders.processed(other, theirs)
        foreign.confirm_space(NOW)
        async with uow_factory() as uow:
            await uow.spaces.add(shared)
            for document in (placed, kept, confirmed, plain, foreign):
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.get(placed.id)).space_confirmed_at == NOW + timedelta(
                hours=2
            )
            labelled = await uow.documents.query(DocumentFilter(labelled=True), limit=9)
            assert {item.id for item in labelled} == {placed.id, kept.id, confirmed.id, foreign.id}
            unlabelled = await uow.documents.query(DocumentFilter(labelled=False), limit=9)
            assert [item.id for item in unlabelled] == [plain.id]
            assert await uow.documents.count_confirmed() == 4
            assert await uow.documents.count_confirmed(after=NOW - timedelta(minutes=1)) == 3
            # The other user reads the shared space (green documents) and their own: John's
            # document in his personal space is not theirs to read; theirs has a decided space
            # but no confirmed metadata, so it votes nowhere and is not known.
            known = await uow.documents.confirmed_labels(other.id)
            assert known.spaces == {shared.id}
            assert (await uow.documents.confirmed_labels(owner.id)).spaces == {shared.id, home.id}

    @pytest.mark.parametrize("write", list(_DANGLING.values()), ids=list(_DANGLING))
    async def test_a_reference_to_no_row_is_refused(
        self, uow_factory: UnitOfWorkFactory, write: Dangling
    ) -> None:
        """A row that refers to a row that does not exist is refused, at the commit at the
        latest, as the SQL schema's foreign keys refuse it."""
        owner, space = await owner_with_space(uow_factory)
        document = builders.processed(owner, space)
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.commit()
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await write(uow, owner, space, document)
                await uow.commit()

    async def test_a_contact_removed_while_a_document_gets_it(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """One unit removes a contact while another files a document to it: one of them is
        refused, and no document is left with a contact that is gone."""
        owner, space = await owner_with_space(uow_factory)
        contact = Contact.create(name="Muster Versicherung", now=NOW)
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.commit()
        document = builders.processed(owner, space)
        document.contact_id = contact.id

        async def remove() -> str:
            async with uow_factory() as uow:
                await uow.contacts.remove(contact.id)
                await asyncio.sleep(0)
                await uow.commit()
            return "removed"

        async def add() -> str:
            async with uow_factory() as uow:
                await uow.documents.add(document)
                await asyncio.sleep(0)
                await uow.commit()
            return "added"

        results = await asyncio.gather(add(), remove(), return_exceptions=True)
        assert len([result for result in results if isinstance(result, str)]) == 1
        assert any(isinstance(result, ConflictError) for result in results)
        async with uow_factory() as uow:
            stored = await uow.documents.find(document.id)
            assert stored is None or await uow.contacts.find(contact.id) is not None

    async def test_a_shared_space_stays_known_without_the_uploader(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A confirmed document in a shared space whose uploader is gone (deleted, the column
        emptied) is known in that space, not in the reader's personal space."""
        owner, _ = await owner_with_space(uow_factory)
        shared = builders.space(owner, "Haushalt")
        orphan = builders.processed(None, shared)
        orphan.confirm_space(NOW)
        orphan.mark_confirmed(NOW)
        async with uow_factory() as uow:
            await uow.spaces.add(shared)
            await uow.documents.add(orphan)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.documents.confirmed_labels(owner.id)).spaces == {shared.id}

    async def test_a_space_s_description(self, uow_factory: UnitOfWorkFactory) -> None:
        editor = builders.user()
        space = builders.space(editor, "Haushalt")
        space.describe("Wohnung, Nebenkosten")
        await seed(uow_factory, editor, spaces=(space,))
        async with uow_factory() as uow:
            stored = await uow.spaces.get(space.id)
            assert stored.description == "Wohnung, Nebenkosten"
            stored.describe(None)
            await uow.spaces.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.spaces.get(space.id)).description is None

    async def test_confirmed_labels(self, uow_factory: UnitOfWorkFactory) -> None:
        """What the confirmed documents a user may read carry; not what the open ones do, nor
        another owner's."""
        owner, space = await owner_with_space(uow_factory)
        stranger, elsewhere = await owner_with_space(uow_factory)
        known, other, foreign = (
            Contact.create(name=name, now=NOW) for name in ("Known", "Other", "Foreign")
        )
        kind = DocumentType.create(name="Invoice", now=NOW)
        tag, untouched = (Tag.create(name=name, now=NOW) for name in ("Energy", "Unused"))
        confirmed, open_ = builders.processed(owner, space), builders.processed(owner, space)
        theirs = builders.processed(stranger, elsewhere)
        confirmed.apply_changes(
            DocumentChanges(
                contact_id=known.id, document_type_id=kind.id, tag_ids=frozenset({tag.id})
            ),
            {},
            NOW,
        )
        open_.apply_changes(
            DocumentChanges(contact_id=other.id, tag_ids=frozenset({untouched.id})), {}, NOW
        )
        theirs.apply_changes(DocumentChanges(contact_id=foreign.id), {}, NOW)
        for document in (confirmed, theirs):
            document.mark_confirmed(NOW)
        async with uow_factory() as uow:
            for contact in (known, other, foreign):
                await uow.contacts.add(contact)
            await uow.document_types.add(kind)
            for label in (tag, untouched):
                await uow.tags.add(label)
            for document in (confirmed, open_, theirs):
                await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.documents.confirmed_labels(owner.id) == KnownLabels(
                contacts=frozenset({known.id}),
                document_types=frozenset({kind.id}),
                tags=frozenset({tag.id}),
            )
            assert await uow.documents.confirmed_labels(stranger.id) == KnownLabels(
                contacts=frozenset({foreign.id})
            )

    async def test_classifier_models(self, uow_factory: UnitOfWorkFactory) -> None:
        """Newest first by number; a number is used once."""
        first, second = (
            ClassifierModel.create(
                number=number,
                now=NOW,
                examples=40 * number,
                examples_until=None if number == 1 else NOW,
                object_key=f"classifier/model-{number}.npz",
                summary={"classes": {"contact": number}},
            )
            for number in (1, 2)
        )
        async with uow_factory() as uow:
            assert await uow.classifier_models.latest() is None
            await uow.classifier_models.add(first)
            await uow.classifier_models.add(second)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.classifier_models.latest() == second
            assert await uow.classifier_models.list_all() == [second, first]
        async with uow_factory() as uow:
            with pytest.raises(ConflictError):
                again = ClassifierModel.create(
                    number=2, now=NOW, examples=1, examples_until=None, object_key="x", summary={}
                )
                await uow.classifier_models.add(again)
                await uow.commit()

    async def test_query_filters_and_pages(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        other = builders.space(owner, "Other")
        await seed(uow_factory, spaces=(other,))
        contact = Contact.create(name="ACME", now=NOW)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        tax, paid = Tag.create(name="tax", now=NOW), Tag.create(name="paid", now=NOW)
        documents = []
        for number in range(6):
            document = builders.processed(
                owner,
                other if number == 5 else space,
                {Node.JUDGE: UNCERTAIN} if number == 4 else None,
            )
            tags = frozenset({tax.id, paid.id} if number < 2 else {tax.id} if number < 4 else set())
            document.apply_changes(
                DocumentChanges(
                    contact_id=contact.id if number % 2 == 0 else None,
                    document_type_id=invoice.id if number < 3 else None,
                    tag_ids=tags,
                ),
                {},
                NOW,
            )
            documents.append(document)
        processing = builders.document(owner, space)
        async with uow_factory() as uow:
            for item in (contact, invoice, tax, paid):
                await getattr(uow, _repository_of(item)).add(item)
            for document in [*documents, processing]:
                await uow.documents.add(document)
            await uow.commit()

        numbers = {document.id: number for number, document in enumerate(documents)}

        def ids(found: list[Document]) -> list[int]:
            return [numbers.get(document.id, -1) for document in found]

        async with uow_factory() as uow:
            query = uow.documents.query_visible
            everything = await query(owner.id, DocumentFilter(), limit=100)
            all_ids = [d.id for d in [*documents, processing]]
            assert [d.id for d in everything] == sorted(all_ids, reverse=True)
            # Pages by number: skip so many, in the same order.
            second = await query(owner.id, DocumentFilter(), limit=3, offset=3)
            assert [d.id for d in second] == [d.id for d in everything[3:6]]
            assert await query(owner.id, DocumentFilter(), limit=3, offset=99) == []
            assert [
                d.id for d in await uow.documents.query(DocumentFilter(), limit=2, offset=1)
            ] == [d.id for d in everything[1:3]]
            by_contact = DocumentFilter(contacts=frozenset({contact.id}))
            assert set(ids(await query(owner.id, by_contact, limit=9))) == {0, 2, 4}
            by_type = DocumentFilter(document_types=frozenset({invoice.id}))
            assert set(ids(await query(owner.id, by_type, limit=9))) == {0, 1, 2}
            # Several contacts, types or spaces: one of them.
            unknown = new_id()
            either_contact = DocumentFilter(contacts=frozenset({contact.id, ContactId(unknown)}))
            assert set(ids(await query(owner.id, either_contact, limit=9))) == {0, 2, 4}
            either_type = DocumentFilter(
                document_types=frozenset({invoice.id, DocumentTypeId(unknown)})
            )
            assert set(ids(await query(owner.id, either_type, limit=9))) == {0, 1, 2}
            either_space = DocumentFilter(spaces=frozenset({space.id, other.id}))
            assert set(ids(await query(owner.id, either_space, limit=9))) == {-1, 0, 1, 2, 3, 4, 5}
            both_tags = DocumentFilter(tags=(frozenset({tax.id}), frozenset({paid.id})))
            assert set(ids(await query(owner.id, both_tags, limit=9))) == {0, 1}
            either_tag = DocumentFilter(tags=(frozenset({tax.id, paid.id}),))
            assert set(ids(await query(owner.id, either_tag, limit=9))) == {0, 1, 2, 3}
            assert set(
                ids(await query(owner.id, DocumentFilter(spaces=frozenset({other.id})), limit=9))
            ) == {5}
            yellow = DocumentFilter(lanes=frozenset({Lane.YELLOW}))
            assert set(ids(await query(owner.id, yellow, limit=9))) == {4}
            in_processing = await query(owner.id, DocumentFilter(lanes=frozenset({None})), limit=9)
            assert [d.id for d in in_processing] == [processing.id]
            combined = DocumentFilter(
                contacts=frozenset({contact.id}),
                document_types=frozenset({invoice.id}),
                tags=(frozenset({paid.id}),),
            )
            assert set(ids(await query(owner.id, combined, limit=9))) == {0}
            # By id: a short id (its end, any case), the whole id with or without hyphens; an
            # end that is no document's finds none.
            by_id = DocumentFilter(
                ids=frozenset(
                    {
                        short_id(documents[1].id),
                        documents[3].id.hex,
                        str(documents[5].id).replace("-", "")[-12:],
                        "00000000",
                    }
                )
            )
            assert set(ids(await query(owner.id, by_id, limit=9))) == {1, 3, 5}
            assert set(ids(await uow.documents.query(by_id, limit=9))) == {1, 3, 5}
            with_type = replace(by_id, document_types=frozenset({invoice.id}))
            assert set(ids(await query(owner.id, with_type, limit=9))) == {1}

            # Pages of two, following the last id.
            pages: list[DocumentId] = []
            after = None
            while page := await query(owner.id, DocumentFilter(), after=after, limit=2):
                assert len(page) <= 2
                pages += [d.id for d in page]
                after = DocumentPosition(page[-1].id)
            assert pages == [d.id for d in everything]

            # Over every document: the same filters and paging.
            assert [d.id for d in await query(owner.id, both_tags, limit=9)] == [
                d.id for d in await uow.documents.query(both_tags, limit=9)
            ]
            in_space = [d.id for d in everything if d.space_id == space.id]
            first = await uow.documents.query(DocumentFilter(spaces=frozenset({space.id})), limit=2)
            rest = await uow.documents.query(
                DocumentFilter(spaces=frozenset({space.id})),
                after=DocumentPosition(first[-1].id),
                limit=100,
            )
            assert [d.id for d in [*first, *rest]] == in_space

    async def test_query_by_groups_and_counts_of_tag_sets(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger = builders.user()
        await seed(uow_factory, stranger)
        insurer = Tag.create(name="Insurer", now=NOW, scope=TagScope.CONTACT)
        employer = Tag.create(name="Employer", now=NOW, scope=TagScope.CONTACT)
        bills = Tag.create(name="Bills", now=NOW, scope=TagScope.DOCUMENT_TYPE)
        tax, paid = Tag.create(name="tax", now=NOW), Tag.create(name="paid", now=NOW)
        nord, sued = Contact.create(name="Nord", now=NOW), Contact.create(name="Süd", now=NOW)
        nord.set_groups([insurer.id, employer.id])
        sued.set_groups([employer.id])
        invoice = DocumentType.create(name="Invoice", now=NOW)
        invoice.set_groups([bills.id])
        documents = []
        for contact, kind, tags in (
            (nord, invoice, {tax.id, paid.id}),
            (sued, None, {tax.id}),
            (None, None, set()),
        ):
            document = builders.processed(owner, space)
            changes = DocumentChanges(
                contact_id=None if contact is None else contact.id,
                document_type_id=None if kind is None else kind.id,
                tag_ids=frozenset(tags),
            )
            document.apply_changes(changes, {}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for tag in (insurer, employer, bills, tax, paid):
                await uow.tags.add(tag)
            await uow.contacts.add(nord)
            await uow.contacts.add(sued)
            await uow.document_types.add(invoice)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        numbers = {document.id: number for number, document in enumerate(documents)}

        async with uow_factory() as uow:

            async def found(
                contacts: TagSets = (), types: TagSets = (), tags: TagSets = ()
            ) -> set[int]:
                filter = DocumentFilter(
                    contact_groups=contacts, document_type_groups=types, tags=tags
                )
                listed = await uow.documents.query(filter, limit=9)
                assert listed == await uow.documents.query_visible(owner.id, filter, limit=9)
                return {numbers[document.id] for document in listed}

            assert await found(contacts=(frozenset({insurer.id}),)) == {0}
            assert await found(contacts=(frozenset({employer.id}),)) == {0, 1}
            assert await found(contacts=(frozenset({insurer.id, employer.id}),)) == {0, 1}
            assert await found(contacts=(frozenset({insurer.id}), frozenset({employer.id}))) == {0}
            assert await found(types=(frozenset({bills.id}),)) == {0}
            assert await found(
                contacts=(frozenset({employer.id}),), tags=(frozenset({paid.id}),)
            ) == {0}
            assert await found(types=(frozenset({employer.id}),)) == set()

            either, only_paid, none = (TagId(new_id()) for _ in range(3))
            sets: dict[UUID, Collection[TagId]] = {
                either: {tax.id, paid.id},
                only_paid: {paid.id},
                none: {insurer.id},
            }
            assert await uow.documents.count_tagged(sets, None) == {either: 2, only_paid: 1}
            assert await uow.documents.count_tagged(sets, owner.id) == {either: 2, only_paid: 1}
            assert await uow.documents.count_tagged(sets, stranger.id) == {}

    async def test_query_leaves_out_values_and_takes_documents_without(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger = builders.user()
        await seed(uow_factory, stranger)
        insurer = Tag.create(name="Insurer", now=NOW, scope=TagScope.CONTACT)
        employer = Tag.create(name="Employer", now=NOW, scope=TagScope.CONTACT)
        bills = Tag.create(name="Bills", now=NOW, scope=TagScope.DOCUMENT_TYPE)
        tax, paid = Tag.create(name="tax", now=NOW), Tag.create(name="paid", now=NOW)
        nord, sued = Contact.create(name="Nord", now=NOW), Contact.create(name="Süd", now=NOW)
        nord.set_groups([insurer.id, employer.id])
        sued.set_groups([employer.id])
        invoice = DocumentType.create(name="Invoice", now=NOW)
        invoice.set_groups([bills.id])
        documents = []
        for contact, kind, tags in (
            (nord, invoice, {tax.id, paid.id}),
            (sued, None, {tax.id}),
            (None, None, set()),
        ):
            document = builders.processed(owner, space)
            changes = DocumentChanges(
                contact_id=None if contact is None else contact.id,
                document_type_id=None if kind is None else kind.id,
                tag_ids=frozenset(tags),
            )
            document.apply_changes(changes, {}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for tag in (insurer, employer, bills, tax, paid):
                await uow.tags.add(tag)
            await uow.contacts.add(nord)
            await uow.contacts.add(sued)
            await uow.document_types.add(invoice)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        numbers = {document.id: number for number, document in enumerate(documents)}

        async with uow_factory() as uow:

            async def found(**criteria: Any) -> set[int]:
                filter = DocumentFilter(**criteria)
                listed = await uow.documents.query(filter, limit=9)
                assert listed == await uow.documents.query_visible(owner.id, filter, limit=9)
                assert await uow.documents.count(filter, owner.id) == len(listed)
                return {numbers[document.id] for document in listed}

            assert await found(not_contacts=frozenset({nord.id})) == {1, 2}
            assert await found(without=frozenset({Without.CONTACT})) == {2}
            assert await found(
                contacts=frozenset({nord.id}), without=frozenset({Without.CONTACT})
            ) == {0, 2}
            assert await found(not_document_types=frozenset({invoice.id})) == {1, 2}
            assert await found(
                document_types=frozenset({invoice.id}),
                without=frozenset({Without.DOCUMENT_TYPE}),
            ) == {0, 1, 2}
            assert await found(not_tags=frozenset({paid.id})) == {1, 2}
            assert await found(not_tags=frozenset({tax.id})) == {2}
            assert await found(without=frozenset({Without.TAGS})) == {2}
            assert await found(tags=(frozenset({paid.id}),), without=frozenset({Without.TAGS})) == {
                0,
                2,
            }
            assert await found(tags=(frozenset({tax.id}),), not_tags=frozenset({paid.id})) == {1}
            assert await found(not_contact_groups=frozenset({insurer.id})) == {1, 2}
            assert await found(not_contact_groups=frozenset({employer.id})) == {2}
            assert await found(not_document_type_groups=frozenset({bills.id})) == {1, 2}
            assert await found(not_spaces=frozenset({space.id})) == set()
            assert await found(without=frozenset({Without.TOPIC})) == {0, 1, 2}

            first, second = documents[0].id, documents[1].id
            left_out = DocumentFilter(not_tags=frozenset({paid.id}))
            assert await uow.documents.matching_ids(left_out, owner.id, [first, second]) == {second}
            assert await uow.documents.matching_ids(left_out, None, [first, second]) == {second}
            assert await uow.documents.matching_ids(left_out, stranger.id, [second]) == set()
            assert await uow.documents.matching_ids(left_out, owner.id, []) == set()

    async def test_query_asks_the_conditions_of_a_filter(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Every condition a filter takes, in groups, turned around and as a lens: a document
        without a value is taken where a criterion on it is turned around."""
        owner, space = await owner_with_space(uow_factory)
        stranger, elsewhere = await owner_with_space(uow_factory)
        nord = Contact.create(name="Nord", now=NOW)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        contract = DocumentType.create(name="Contract", now=NOW)
        amount = FieldDefinition.create(name="Amount", data_type=FieldType.AMOUNT, now=NOW)
        number = FieldDefinition.create(name="Number", data_type=FieldType.NUMBER, now=NOW)
        due = FieldDefinition.create(name="Due", data_type=FieldType.DATE, now=NOW)
        term = FieldDefinition.create(name="Term", data_type=FieldType.PERIOD, now=NOW)
        paid = FieldDefinition.create(name="Paid", data_type=FieldType.BOOLEAN, now=NOW)
        status = FieldDefinition.create(
            name="Status", data_type=FieldType.CHOICE, choices=("open", "done"), now=NOW
        )
        fields = {item.id: item for item in (amount, number, due, term, paid, status)}
        rows: list[tuple[Space, str, Contact | None, DocumentType | None, date, dict[Any, Any]]]
        rows = [
            (
                space,
                "mail",
                nord,
                invoice,
                date(2026, 3, 1),
                {
                    amount.id: Money(Decimal("120.00"), "EUR"),
                    number.id: Decimal("5"),
                    due.id: date(2026, 3, 1),
                    paid.id: True,
                    status.id: "open",
                },
            ),
            (
                space,
                "web",
                None,
                None,
                date(2026, 4, 1),
                {
                    amount.id: Money(Decimal("80.00"), "EUR"),
                    number.id: Decimal("7.5"),
                    term.id: Period(date(2026, 1, 1), date(2026, 12, 31)),
                    paid.id: False,
                    status.id: "done",
                },
            ),
            (
                space,
                "api",
                None,
                None,
                date(2026, 6, 1),
                {
                    amount.id: Money(Decimal("100"), "USD"),
                },
            ),
            (elsewhere, "api", None, contract, date(2026, 1, 1), {}),
        ]
        documents = []
        for where, channel, contact, kind, day, values in rows:
            document = builders.processed(stranger if where is elsewhere else owner, where)
            document.channel = Channel(channel)
            changes = DocumentChanges(
                contact_id=None if contact is None else contact.id,
                document_type_id=None if kind is None else kind.id,
                document_date=day,
                fields=values,
            )
            document.apply_changes(changes, fields, NOW)
            documents.append(document)
        first, second, third, foreign = documents
        mailbox, folder = new_id(), new_id()

        def mail(document: Document, marks: MailMarks | None) -> MailOrigin:
            return MailOrigin(
                document_id=document.id,
                record_id=MailRecordId(new_id()),
                mailbox_id=MailboxId(mailbox if marks is not None else new_id()),
                mailbox="Household",
                rule=None,
                role=OriginRole.COVER,
                letter=0,
                message_id=None,
                sender=(Address("Stadtwerke", "rechnung@stadtwerke.example"),),
                to=(),
                cc=(),
                subject="Rechnung",
                sent_at=None,
                arrived_at=NOW,
                importance=Importance.HIGH if marks is not None else None,
                marks=marks,
            )

        def related(newer: Document, older: Document) -> Relation:
            return Relation(
                newer=newer.id,
                older=older.id,
                origin=RelationOrigin.PERSON,
                state=RelationState.SET,
                evidence={},
                created_at=NOW,
            )

        async with uow_factory() as uow:
            await uow.contacts.add(nord)
            for item in (invoice, contract):
                await uow.document_types.add(item)
            for field in fields.values():
                await uow.fields.add(field)
            for document in documents:
                await uow.documents.add(document)
            iban = IdentifierKind.IBAN
            await uow.document_facts.replace_found(
                first.id, [found(iban, "DE02120300000000202051")]
            )
            rejected = found(iban, "DE89370400440532013000")
            await uow.document_facts.replace_found(third.id, [rejected])
            await uow.document_facts.decide(third.id, replace(rejected, state=FactState.REJECTED))
            await uow.mail_origins.add(
                mail(first, MailMarks(keywords=("Paid",), flag=FlagColor.RED))
            )
            await uow.mail_origins.add(mail(third, None))
            await uow.folder_origins.add(
                FolderOrigin(
                    document_id=second.id,
                    record_id=FolderRecordId(new_id()),
                    folder_id=IntakeFolderId(folder),
                    folder="Scanner",
                    rule=None,
                    path="post/brief.pdf",
                    read_at=NOW,
                )
            )
            # Stored the other way round; by the dates now the second refers to the first.
            await uow.document_relations.put(related(first, second))
            await uow.document_relations.put(related(third, foreign))
            await uow.commit()
        numbers = {document.id: number for number, document in enumerate(documents)}

        def check(field: ConditionField, op: Operator, value: Any = None, **parts: Any) -> Check:
            definition = parts.pop("definition", None)
            condition = Condition(field=field, op=op, value=value, **parts)
            return Check(condition=condition, field=definition)

        def on(field: FieldDefinition, op: Operator, value: Any = None) -> Check:
            condition = Condition(field=ConditionField.FIELD, op=op, value=value, field_id=field.id)
            return Check(condition=condition, field=field)

        def tree(*items: Any, mode: Any = "all", negate: bool = False) -> Group[Any]:
            return Group(mode=mode, items=items, negate=negate)

        async with uow_factory() as uow:

            async def found_by(
                *items: Any, user: UserId | None = owner.id, **tree_: Any
            ) -> set[int]:
                filter = DocumentFilter(checks=tree(*items, **tree_))
                if user is None:
                    listed = await uow.documents.query(filter, limit=9)
                else:
                    listed = await uow.documents.query_visible(user, filter, limit=9)
                assert await uow.documents.count(filter, user) == len(listed)
                ids = [document.id for document in documents]
                assert await uow.documents.matching_ids(filter, user, ids) == {
                    document.id for document in listed
                }
                return {numbers[document.id] for document in listed}

            euros = {"amount": "100.00", "currency": "EUR"}
            assert await found_by(on(amount, Operator.GT, euros)) == {0}
            assert await found_by(on(amount, Operator.LT, euros)) == {1}
            assert await found_by(
                on(amount, Operator.IS, {"amount": "100", "currency": "USD"})
            ) == {2}
            assert await found_by(on(number, Operator.GT, 6)) == {1}
            assert await found_by(on(number, Operator.IS, "5.0")) == {0}
            assert await found_by(on(due, Operator.LT, "2026-04-01")) == {0}
            assert await found_by(on(due, Operator.IS, "2026-03-01")) == {0}
            june = {"start": "2026-06-01", "end": "2026-06-30"}
            assert await found_by(on(term, Operator.OVERLAPS, june)) == {1}
            assert await found_by(on(term, Operator.GT, "2025-12-31")) == {1}
            assert await found_by(on(term, Operator.LT, "2026-12-31")) == set()
            assert await found_by(on(paid, Operator.IS, True)) == {0}
            assert await found_by(on(paid, Operator.IS, False)) == {1}
            assert await found_by(on(status, Operator.IN, ["done"])) == {1}
            assert await found_by(on(amount, Operator.PRESENT)) == {0, 1, 2}
            assert await found_by(on(number, Operator.MISSING)) == {2}
            gone = Check(condition=on(number, Operator.MISSING).condition, field=None)
            assert await found_by(gone) == set()

            fact = ConditionField.FACT
            assert await found_by(check(fact, Operator.PRESENT, fact_kind=iban)) == {0}
            assert await found_by(check(fact, Operator.MISSING, fact_kind=iban)) == {1, 2}
            assert await found_by(
                check(fact, Operator.IS, "DE02 1203 0000 0000 2020 51", fact_kind=iban)
            ) == {0}

            relation = ConditionField.RELATION
            assert await found_by(check(relation, Operator.PRESENT)) == {1}
            assert await found_by(check(relation, Operator.PRESENT), user=None) == {1, 2}
            assert await found_by(check(relation, Operator.MISSING)) == {0, 2}
            assert await found_by(check(relation, Operator.IS, str(invoice.id))) == {1}
            assert await found_by(check(relation, Operator.IN, [str(contract.id)]), user=None) == {
                2
            }

            assert await found_by(check(ConditionField.CHANNEL, Operator.IS, "mail")) == {0}
            mailboxes = ConditionField.MAIL_MAILBOX
            assert await found_by(check(mailboxes, Operator.PRESENT)) == {0, 2}
            assert await found_by(check(mailboxes, Operator.MISSING)) == {1}
            assert await found_by(check(mailboxes, Operator.IS, str(mailbox))) == {0}
            assert await found_by(check(ConditionField.MAIL_IMPORTANCE, Operator.IS, "high")) == {0}
            flag = ConditionField.MAIL_FLAG
            assert await found_by(check(flag, Operator.PRESENT)) == {0}
            assert await found_by(check(flag, Operator.MISSING)) == set()  # marks unknown
            assert await found_by(check(flag, Operator.IS, "red")) == {0}
            folders = ConditionField.FOLDER
            assert await found_by(check(folders, Operator.IS, str(folder))) == {1}
            assert await found_by(check(folders, Operator.MISSING)) == {0, 2}
            subject = Condition(field=ConditionField.MAIL_SUBJECT, op=Operator.CONTAINS, value="x")
            assert await found_by(Check(condition=subject, holders=frozenset({second.id}))) == {1}
            assert await found_by(Check(condition=subject, holders=frozenset())) == set()

            assert await found_by(
                on(amount, Operator.GT, euros), on(paid, Operator.IS, False), mode="any"
            ) == {0, 1}
            assert await found_by(check(mailboxes, Operator.PRESENT), negate=True) == {1}
            assert await found_by(
                tree(on(paid, Operator.IS, True), check(folders, Operator.PRESENT), mode="any"),
                negate=True,
            ) == {2}

            # A lens: a document without a contact is not in a lens of a contact.
            by_nord = DocumentFilter(contacts=frozenset({nord.id}))
            assert await found_by(Within(filter=by_nord)) == {0}
            assert await found_by(Within(filter=by_nord, inside=False)) == {1, 2}
            assert await found_by(Within(filter=by_nord), negate=True) == {1, 2}
            assert await found_by(tree(Within(filter=by_nord), negate=True), negate=True) == {0}
            assert await found_by(Within(filter=None)) == set()
            assert await found_by(Within(filter=None, inside=False)) == {0, 1, 2}
            dear = DocumentFilter(checks=tree(on(amount, Operator.GT, euros)))
            assert await found_by(Within(filter=dear, inside=False)) == {1, 2}
            assert await found_by(
                Within(filter=by_nord, inside=False), on(amount, Operator.PRESENT)
            ) == {1, 2}

            # Conditions as a person writes them are the core's to prepare first.
            unprepared = DocumentFilter(conditions=tree(on(amount, Operator.PRESENT).condition))
            with pytest.raises(ValueError, match="prepares"):
                await uow.documents.count(unprepared, owner.id)

    @pytest.mark.parametrize(
        "unprepared", [DocumentFilter(expired=True), DocumentFilter(resubmitted=True)]
    )
    async def test_a_state_the_core_did_not_prepare_is_refused(
        self, uow_factory: UnitOfWorkFactory, unprepared: DocumentFilter
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        async with uow_factory() as uow:
            await uow.documents.add(builders.processed(owner, space))
            await uow.commit()
        async with uow_factory() as uow:
            with pytest.raises(ValueError, match="prepares"):
                await uow.documents.query(unprepared, limit=9)
            with pytest.raises(ValueError, match="prepares"):
                await uow.documents.count(unprepared, owner.id)

    async def test_query_sorts_by_date_and_title_and_filters_by_field(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
        rows = [  # title, document date, note; in the order they come in
            ("Ärztebrief", date(2026, 3, 1), "a"),
            ("arzt", date(2026, 3, 1), None),
            ("Zahnarzt", None, "z"),
            ("bank", date(2025, 12, 24), None),
            ("Abrechnung", None, None),
        ]
        documents = []
        for title, day, value in rows:
            document = builders.processed(owner, space)
            values = {note.id: value} if value else {}
            changes = DocumentChanges(title=title, document_date=day, fields=values)
            document.apply_changes(changes, {note.id: note}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            await uow.fields.add(note)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        titles = {document.id: document.title for document in documents}

        async def paged(order: DocumentOrder, filter: DocumentFilter | None = None) -> list[str]:
            found = await all_pages(uow_factory, owner.id, order, filter or DocumentFilter())
            return [titles[document.id] for document in found]

        def by_id(*names: str, descending: bool = False) -> list[str]:
            ids = {title: id for id, title in titles.items()}
            return sorted(names, key=lambda name: ids[name], reverse=descending)

        # By date, ties by id the same way; without a date last in both directions.
        newest = await paged(DocumentOrder(SortKey.DOCUMENT_DATE))
        assert newest == [
            *by_id("arzt", "Ärztebrief", descending=True),
            "bank",
            *by_id("Abrechnung", "Zahnarzt", descending=True),
        ], newest
        oldest = await paged(DocumentOrder(SortKey.DOCUMENT_DATE, ascending=True))
        assert oldest == [
            "bank",
            *by_id("arzt", "Ärztebrief"),
            *by_id("Abrechnung", "Zahnarzt"),
        ], oldest
        # By title: case and accents aside.
        by_title = ["Abrechnung", "arzt", "Ärztebrief", "bank", "Zahnarzt"]
        assert await paged(DocumentOrder(SortKey.TITLE, ascending=True)) == by_title
        assert await paged(DocumentOrder(SortKey.TITLE)) == by_title[::-1]
        assert await paged(DocumentOrder(SortKey.CREATED, ascending=True)) == by_id(
            *(title for title, _, _ in rows)
        )
        # Documents with a value for the field.
        with_note = DocumentFilter(field=note.id)
        assert await paged(NEWEST_FIRST, with_note) == by_id(
            "Zahnarzt", "Ärztebrief", descending=True
        )
        async with uow_factory() as uow:
            assert len(await uow.documents.query(with_note, limit=9)) == 2
        # Documents dated within a period, both days included; one without a date never.
        march = DocumentFilter(document_dates=Period.month(2026, 3))
        assert sorted(await paged(NEWEST_FIRST, march)) == ["arzt", "Ärztebrief"]
        since_christmas = DocumentFilter(document_dates=Period(date(2025, 12, 24), date.max))
        assert sorted(await paged(NEWEST_FIRST, since_christmas)) == ["arzt", "bank", "Ärztebrief"]
        before = DocumentFilter(document_dates=Period(date.min, date(2025, 12, 23)))
        assert await paged(NEWEST_FIRST, before) == []

    async def test_query_filters_by_a_fields_value_within_a_period(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A period shares a day with the one asked for, a date lies in it, both days included;
        a value of another type, or of another field, never matches."""
        owner, space = await owner_with_space(uow_factory)
        period = FieldDefinition.create(name="Period", data_type=FieldType.PERIOD, now=NOW)
        due = FieldDefinition.create(name="Due", data_type=FieldType.DATE, now=NOW)
        note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
        definitions = {field.id: field for field in (period, due, note)}
        rows: dict[str, dict[FieldId, object]] = {
            "september": {period.id: Period.month(2026, 9), due.id: date(2026, 12, 31)},
            "summer": {period.id: Period.quarter(2026, 3)},
            "last year": {period.id: Period.year(2025), note.id: "2026-09"},
            "none": {},
        }
        titles = {}
        async with uow_factory() as uow:
            for field in definitions.values():
                await uow.fields.add(field)
            for title, values in rows.items():
                document = builders.processed(owner, space)
                document.apply_changes(
                    DocumentChanges(title=title, fields=values), definitions, NOW
                )
                await uow.documents.add(document)
                titles[document.id] = title
            await uow.commit()

        async def within(field: FieldDefinition, values: Period) -> set[str]:
            filter = DocumentFilter(field=field.id, field_values=values)
            found = await all_pages(uow_factory, owner.id, NEWEST_FIRST, filter)
            async with uow_factory() as uow:
                assert await uow.documents.count(filter, owner.id) == len(found)
            return {titles[document.id] for document in found}

        assert await within(period, Period.day(date(2026, 9, 15))) == {"september", "summer"}
        assert await within(period, Period(date(2026, 7, 1), date(2026, 8, 31))) == {"summer"}
        assert await within(period, Period(date(2026, 9, 30), date.max)) == {"september", "summer"}
        assert await within(period, Period(date(2026, 10, 1), date.max)) == set()
        assert await within(period, Period(date.min, date(2025, 1, 1))) == {"last year"}
        assert await within(due, Period.quarter(2026, 4)) == {"september"}
        assert await within(due, Period(date.min, date(2026, 12, 30))) == set()
        assert await within(note, Period.year(2026)) == set()

    async def test_query_finds_documents_by_their_facts(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """A fact by kind, value and role, or a part of it; none a person rejected."""
        owner, space = await owner_with_space(uow_factory)
        reminder, invoice, other = (builders.processed(owner, space) for _ in range(3))
        number = found(IdentifierKind.INVOICE_NUMBER, "4711", position=1)
        async with uow_factory() as uow:
            for document in (reminder, invoice, other):
                await uow.documents.add(document)
            await uow.document_facts.replace_found(reminder.id, [replace(number)])
            await uow.document_facts.replace_found(invoice.id, [number])
            await uow.document_facts.replace_found(other.id, [number])
            await uow.document_facts.decide(other.id, replace(number, state=FactState.REJECTED))
            await uow.commit()

        async def having(*criteria: FactCriterion) -> set[DocumentId]:
            async with uow_factory() as uow:
                listed = await uow.documents.query(DocumentFilter(facts=criteria), limit=9)
                visible = await uow.documents.query_visible(
                    owner.id, DocumentFilter(facts=criteria), limit=9
                )
            assert {item.id for item in listed} == {item.id for item in visible}
            return {item.id for item in listed}

        kind = IdentifierKind.INVOICE_NUMBER
        assert await having(FactCriterion(kind, "4711")) == {reminder.id, invoice.id}
        assert await having(FactCriterion(kind)) == {reminder.id, invoice.id}
        assert await having(FactCriterion(kind, "4712")) == set()

    async def test_query_sorts_by_when_documents_came_in_and_by_arrival(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        # In the order they reach Lekto; two came in at the same moment, the last long before
        # (a migration took over the source system's date).
        came_in = [
            datetime(2026, 5, 1, 9, 0, tzinfo=UTC),
            datetime(2026, 7, 1, 9, 0, tzinfo=UTC),
            datetime(2026, 5, 1, 9, 0, tzinfo=UTC),
            datetime(2023, 1, 2, 8, 30, tzinfo=UTC),
        ]
        documents = []
        for at in came_in:
            document = builders.processed(owner, space)
            document.apply_changes(DocumentChanges(created_at=at), {}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        index = {document.id: number for number, document in enumerate(documents)}

        async def paged(order: DocumentOrder) -> list[int]:
            found = await all_pages(uow_factory, owner.id, order)
            return [index[document.id] for document in found]

        def by_id(*numbers: int, descending: bool = False) -> list[int]:
            # Ids of one millisecond need not grow in the order they were made.
            return sorted(numbers, key=lambda number: documents[number].id, reverse=descending)

        # By when they came in, ties by id the same way.
        newest = await paged(DocumentOrder(SortKey.CREATED))
        assert newest == [1, *by_id(0, 2, descending=True), 3], newest
        oldest = await paged(DocumentOrder(SortKey.CREATED, ascending=True))
        assert oldest == [3, *by_id(0, 2), 1], oldest
        # By when they reached Lekto: their ids, whatever date they carry.
        assert await paged(NEWEST_FIRST) == by_id(0, 1, 2, 3, descending=True)
        assert await paged(DocumentOrder(SortKey.ARRIVAL, ascending=True)) == by_id(0, 1, 2, 3)
        async with uow_factory() as uow:
            assert (await uow.documents.get(documents[3].id)).created_at == came_in[3]

    async def test_query_sorts_by_the_value_of_a_field(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        due = FieldDefinition.create(name="Due", data_type=FieldType.DATE, now=NOW)
        total = FieldDefinition.create(name="Total", data_type=FieldType.AMOUNT, now=NOW)
        span = FieldDefinition.create(name="Span", data_type=FieldType.PERIOD, now=NOW)
        definitions = {item.id: item for item in (due, total, span)}
        rows = [  # title, due, total, span; in the order they come in
            ("a", date(2026, 11, 1), Money(Decimal("100"), "EUR"), Period.year(2025)),
            ("b", date(2026, 10, 1), Money(Decimal("9.50"), "EUR"), None),
            ("c", None, Money(Decimal("10.00"), "EUR"), Period.month(2024, 5)),
            ("d", date(2026, 10, 1), Money(Decimal("10"), "USD"), Period.month(2025, 1)),
            ("e", date(2027, 1, 1), None, None),
        ]
        documents = []
        for title, day, amount, period in rows:
            document = builders.processed(owner, space)
            values = {due.id: day, total.id: amount, span.id: period}
            changes = DocumentChanges(
                title=title,
                fields={id: value for id, value in values.items() if value is not None},
            )
            document.apply_changes(changes, definitions, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for definition in definitions.values():
                await uow.fields.add(definition)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()
        titles = {document.id: document.title for document in documents}

        async def paged(field: FieldDefinition, *, ascending: bool) -> list[str]:
            order = DocumentOrder(SortKey.FIELD, ascending=ascending, field=field.id)
            found = await all_pages(uow_factory, owner.id, order)
            return [titles[document.id] for document in found]

        def by_id(*names: str, descending: bool = False) -> list[str]:
            ids = {title: id for id, title in titles.items()}
            return sorted(names, key=lambda name: ids[name], reverse=descending)

        # Ties by id the same way, without a value last in both directions.
        assert await paged(due, ascending=True) == [*by_id("b", "d"), "a", "e", "c"]
        assert await paged(due, ascending=False) == [
            "e",
            "a",
            *by_id("b", "d", descending=True),
            "c",
        ]
        # Amounts by value, whatever the currency; 9.50 before 10 before 100, not as text.
        assert await paged(total, ascending=True) == ["b", *by_id("c", "d"), "a", "e"]
        assert await paged(total, ascending=False) == [
            "a",
            *by_id("c", "d", descending=True),
            "b",
            "e",
        ]
        # Periods by their first day: January 2025 and the year 2025 tie.
        assert await paged(span, ascending=True) == ["c", *by_id("a", "d"), *by_id("b", "e")]

    async def test_fields_are_added_up_exactly_by_currency_within_filter_and_reach(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger, theirs = await owner_with_space(uow_factory)
        total = FieldDefinition.create(name="Total", data_type=FieldType.AMOUNT, now=NOW)
        hours = FieldDefinition.create(name="Hours", data_type=FieldType.NUMBER, now=NOW)
        definitions = {total.id: total, hours.id: hours}
        rows = [  # whose, title, total, hours
            (owner, space, "a", Money(Decimal("0.10"), "EUR"), Decimal("1.5")),
            (owner, space, "b", Money(Decimal("0.20"), "EUR"), None),
            (owner, space, "c", Money(Decimal("89"), "CHF"), Decimal("2")),
            (owner, space, "x", Money(Decimal("1000"), "EUR"), None),
            (stranger, theirs, "a", Money(Decimal("5"), "EUR"), Decimal("4")),
        ]
        documents = []
        for user, place, title, amount, number in rows:
            document = builders.processed(user, place)
            values = {total.id: amount, hours.id: number}
            changes = DocumentChanges(
                title=title,
                fields={id: value for id, value in values.items() if value is not None},
            )
            document.apply_changes(changes, definitions, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for definition in definitions.values():
                await uow.fields.add(definition)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()

        chosen = (document.id.hex for document in documents if document.title != "x")
        some = DocumentFilter(ids=frozenset(chosen))
        async with uow_factory() as uow:
            sums = await uow.documents.sum_fields(some, owner.id, [total.id, hours.id])
            # 0.10 + 0.20 is 0.30, not 0.30000000000000004; francs apart from euros.
            assert {(sum.field, sum.currency): (sum.total, sum.documents) for sum in sums} == {
                (total.id, "EUR"): (Decimal("0.30"), 2),
                (total.id, "CHF"): (Decimal("89"), 1),
                (hours.id, None): (Decimal("3.5"), 2),
            }
            everyone = await uow.documents.sum_fields(DocumentFilter(), None, [hours.id])
            assert [(sum.total, sum.documents) for sum in everyone] == [(Decimal("7.5"), 3)]
            assert await uow.documents.sum_fields(some, owner.id, []) == []
            # A field named twice counts once.
            twice = await uow.documents.sum_fields(some, owner.id, [hours.id, hours.id])
            assert [(sum.total, sum.documents) for sum in twice] == [(Decimal("3.5"), 2)]

    async def test_documents_are_counted_by_master_data(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger, theirs = await owner_with_space(uow_factory)
        contact = Contact.create(name="ACME", now=NOW)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        tax = Tag.create(name="tax", now=NOW)
        note = FieldDefinition.create(name="Note", data_type=FieldType.TEXT, now=NOW)
        documents = []
        for number, (user, place) in enumerate(
            [(owner, space), (owner, space), (stranger, theirs)]
        ):
            document = builders.processed(user, place)
            changes = DocumentChanges(
                contact_id=contact.id,
                document_type_id=invoice.id if number == 0 else None,
                tag_ids=frozenset({tax.id}),
                fields={note.id: "x"} if number != 1 else {},
            )
            document.apply_changes(changes, {note.id: note}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for item in (contact, invoice, tax):
                await getattr(uow, _repository_of(item)).add(item)
            await uow.fields.add(note)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()

        async with uow_factory() as uow:
            count = uow.documents.count_by
            # Within the owner's reach: their own two (the stranger's space is not shared).
            assert await count(CountBy.CONTACT, owner.id) == {contact.id: 2}
            assert await count(CountBy.DOCUMENT_TYPE, owner.id) == {invoice.id: 1}
            assert await count(CountBy.TAG, owner.id) == {tax.id: 2}
            assert await count(CountBy.FIELD, owner.id) == {note.id: 1}
            # Every document.
            assert await count(CountBy.CONTACT, None) == {contact.id: 3}
            assert await count(CountBy.FIELD, None) == {note.id: 2}

    async def test_counts_by_value_follow_the_filter_and_the_reach(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger, theirs = await owner_with_space(uow_factory)
        contact = Contact.create(name="ACME", now=NOW)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        tax, paid = Tag.create(name="tax", now=NOW), Tag.create(name="paid", now=NOW)
        topic = Tag.create(name="Car", scope=TagScope.TOPIC, now=NOW)
        documents = []
        for number, (user, place) in enumerate(
            [(owner, space), (owner, space), (stranger, theirs)]
        ):
            document = builders.processed(user, place)
            changes = DocumentChanges(
                contact_id=contact.id if number != 1 else None,
                document_type_id=invoice.id if number == 0 else None,
                topic_id=topic.id if number == 0 else None,
                tag_ids=frozenset({tax.id, paid.id} if number == 0 else {tax.id}),
                document_date=date(2026, 9, 30) if number == 0 else None,
            )
            document.apply_changes(changes, {}, NOW)
            documents.append(document)
        async with uow_factory() as uow:
            for item in (contact, invoice, tax, paid, topic):
                await getattr(uow, _repository_of(item)).add(item)
            for document in documents:
                await uow.documents.add(document)
            await uow.commit()

        september = date(2026, 9, 30)
        async with uow_factory() as uow:
            grouped = uow.documents.count_grouped
            # Within the owner's reach: their own two, the stranger's space is not shared; the
            # documents without a value under None.
            assert await grouped(DocumentFilter(), owner.id, FacetBy.CONTACT) == {
                contact.id: 1,
                None: 1,
            }
            assert await grouped(DocumentFilter(), None, FacetBy.CONTACT) == {
                contact.id: 2,
                None: 1,
            }
            assert await grouped(DocumentFilter(), owner.id, FacetBy.DOCUMENT_TYPE) == {
                invoice.id: 1,
                None: 1,
            }
            assert await grouped(DocumentFilter(), owner.id, FacetBy.TOPIC) == {
                topic.id: 1,
                None: 1,
            }
            assert await grouped(DocumentFilter(), owner.id, FacetBy.DOCUMENT_DATE) == {
                september: 1,
                None: 1,
            }
            by_contact = DocumentFilter(contacts=frozenset({contact.id}))
            assert await grouped(by_contact, owner.id, FacetBy.DOCUMENT_DATE) == {september: 1}
            in_september = DocumentFilter(document_dates=Period.month(2026, 9))
            assert await grouped(in_september, None, FacetBy.CONTACT) == {contact.id: 1}
            # A tag set counts each document once, within the filter and the reach.
            sets: dict[UUID, Collection[TagId]] = {tax.id: [tax.id, paid.id], paid.id: [paid.id]}
            tagged = uow.documents.count_tagged
            assert await tagged(sets, owner.id) == {tax.id: 2, paid.id: 1}
            assert await tagged(sets, None) == {tax.id: 3, paid.id: 1}
            assert await tagged(sets, None, by_contact) == {tax.id: 2, paid.id: 1}
            assert await tagged(sets, owner.id, in_september) == {tax.id: 1, paid.id: 1}
            # Counted alone: the same documents.
            count = uow.documents.count
            assert await count(DocumentFilter(), owner.id) == 2
            assert await count(DocumentFilter(), None) == 3
            assert await count(by_contact, owner.id) == 1
            assert await count(by_contact, None) == 2
            assert await count(in_september, owner.id) == 1

    async def test_removing_a_document_removes_its_processing_log(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        document = builders.document(owner, space)
        entry = NodeRun(
            document_id=document.id,
            node=Node.RECEIVE,
            run=1,
            result=OK,
            pipeline_version="0.1.0",
            started_at=NOW,
            duration=timedelta(0),
        )
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.processing_log.append(entry)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(document.id)
            assert await uow.processing_log.list_for(document.id) == []
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.processing_log.list_for(document.id) == []

    # --- processing log -------------------------------------------------------------------------

    async def test_processing_log(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        document, other = builders.document(owner, space), builders.document(owner, space)
        entries = [
            NodeRun(
                document_id=document.id,
                node=node,
                run=1,
                result=result,
                pipeline_version="0.1.0",
                started_at=NOW,
                duration=timedelta(milliseconds=250),
            )
            for node, result in [
                (Node.RECEIVE, OK),
                (
                    Node.OCR,
                    NodeResult(
                        outcome=Outcome.UNCERTAIN,
                        reasons=(
                            written("low quality scan"),
                            because(ReasonCode.PAGE_POORLY_READ, page=2, share=0.5),
                            because(ReasonCode.AMOUNT_NOT_IN_TEXT).about("Amount").for_field("x"),
                        ),
                        confidence=0.25,
                        model_version="tesseract 5.5",
                        input={"pages": 2},
                        output={"languages": ["deu", "eng"], "ratio": 0.5, "ok": None},
                    ),
                ),
                (Node.PARSE, FAILED),
            ]
        ]
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.documents.add(other)
            for entry in entries:
                await uow.processing_log.append(entry)
            assert await uow.processing_log.list_for(document.id) == entries
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.processing_log.list_for(document.id) == entries
            assert await uow.processing_log.list_for(other.id) == []
            await uow.processing_log.append(entries[0])
        async with uow_factory() as uow:
            assert len(await uow.processing_log.list_for(document.id)) == 3

    async def test_newest_entries_of_one_kind(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        documents = [builders.document(owner, space) for _ in range(3)]

        def entry(document: Document, version: str | None, run: int) -> NodeRun:
            return NodeRun(
                document_id=document.id,
                node=Node.FIELDS,
                run=run,
                result=NodeResult(outcome=Outcome.OK, model_version=version, output={"n": run}),
                pipeline_version="0.1.0",
                started_at=NOW,
                duration=timedelta(0),
            )

        first, second, gone = documents
        entries = [
            entry(first, "fields:template", 1),
            entry(second, "rules", 2),
            entry(second, "fields:template", 3),
            entry(gone, "fields:template", 4),
            entry(first, "fields:template", 5),
        ]
        async with uow_factory() as uow:
            for document in documents:
                await uow.documents.add(document)
            for item in entries:
                await uow.processing_log.append(item)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(gone.id)
            # The newest first, only that kind, none of a removed document.
            found = await uow.processing_log.newest("fields:template", limit=10)
            assert [item.result.output["n"] for item in found] == [5, 3, 1]
            limited = await uow.processing_log.newest("fields:template", limit=2)
            assert [item.result.output["n"] for item in limited] == [5, 3]
            assert await uow.processing_log.newest("person", limit=10) == []

    # --- removal and references -----------------------------------------------------------------

    async def test_a_document_whose_filing_failed_is_read_back(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Its processing has failed with no node open (filing is the last): a store that
        builds the state anew reads it, the document and the list keep working."""
        owner, space = await owner_with_space(uow_factory)
        document = builders.processed(owner, space, {Node.FILE: builders.FAILED})
        async with uow_factory() as uow:
            await uow.documents.add(document)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.documents.get(document.id)
            listed = await uow.documents.query(DocumentFilter(), limit=10)
        assert stored.processing == document.processing
        assert stored.processing.status is ProcessingStatus.FAILED
        assert [item.id for item in listed] == [document.id]

    async def test_users_keep_their_state(self, uow_factory: UnitOfWorkFactory) -> None:
        """Whether they are active, and since when they are deleted."""
        user = builders.user()
        user.active = False
        await seed(uow_factory, user)
        async with uow_factory() as uow:
            stored = await uow.users.get(user.id)
            assert (stored.active, stored.deleted_at) == (False, None)
            stored.delete(NOW)
            await uow.users.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            deleted = await uow.users.get(user.id)
            assert (deleted.active, deleted.deleted_at) == (False, NOW)
            deleted.restore()
            deleted.active = True
            await uow.users.update(deleted)
            await uow.commit()
        async with uow_factory() as uow:
            restored = await uow.users.get(user.id)
            assert (restored.active, restored.deleted_at) == (True, None)

    async def test_spaces_are_removed(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        other = builders.user()
        shared = builders.space(owner, readers=[other])
        await seed(uow_factory, other, spaces=(shared,))
        async with uow_factory() as uow:
            await uow.spaces.remove(shared.id)
            await uow.spaces.remove(space.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.spaces.find(shared.id) is None
            assert await uow.spaces.list_accessible(other.id) == []
            with pytest.raises(NotFoundError):
                await uow.spaces.remove(space.id)

    async def test_bulk_operations_round_trip(self, uow_factory: UnitOfWorkFactory) -> None:
        """An action on many documents keeps its action, documents and progress, with the
        reasons of the skipped ones."""
        owner, _ = await owner_with_space(uow_factory)
        documents = (DocumentId(new_id()), DocumentId(new_id()), DocumentId(new_id()))
        tags = frozenset({TagId(new_id())})
        operation = BulkOperation.create(
            user_id=owner.id,
            action=BulkAction(kind=BulkKind.CHANGE_TAGS, add=tags),
            documents=documents,
            now=NOW,
            via=builders.VIA,
        )
        async with uow_factory() as uow:
            await uow.bulk_operations.add(operation)
            await uow.commit()
        async with uow_factory() as uow:
            stored = await uow.bulk_operations.get(operation.id)
            assert (stored.action, stored.documents, stored.status, stored.via) == (
                BulkAction(kind=BulkKind.CHANGE_TAGS, add=tags),
                documents,
                ProgressStatus.QUEUED,
                builders.VIA,
            )
            stored.record_changed()
            stored.record_skipped(documents[1], because(ReasonCode.NO_DOCUMENT_TEXT))
            await uow.bulk_operations.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            again = await uow.bulk_operations.get(operation.id)
            assert (again.position, again.changed, again.status) == (2, 1, ProgressStatus.RUNNING)
            assert [(id, reason.code) for id, reason in again.skipped] == [
                (documents[1], ReasonCode.NO_DOCUMENT_TEXT)
            ]
            assert again.remaining == documents[2:]
            assert await uow.bulk_operations.find(BulkOperationId(new_id())) is None
        field_action = BulkAction(
            kind=BulkKind.SET_FIELD,
            field=FieldId(new_id()),
            value={"amount": "12.50", "currency": "EUR"},
        )
        setting = BulkOperation.create(
            user_id=owner.id, action=field_action, documents=documents, now=NOW
        )
        async with uow_factory() as uow:
            await uow.bulk_operations.add(setting)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.bulk_operations.get(setting.id)).action == field_action

    async def test_bulk_operations_are_removed_for_their_user(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """Queued, running or done: all of the user's operations go, no one else's."""
        owner, _ = await owner_with_space(uow_factory)
        other = await a_user(uow_factory)
        action = BulkAction(kind=BulkKind.CHANGE_TAGS, add=frozenset({TagId(new_id())}))
        documents = (DocumentId(new_id()), DocumentId(new_id()))
        queued, running, kept = (
            BulkOperation.create(user_id=user, action=action, documents=documents, now=NOW)
            for user in (owner.id, owner.id, other.id)
        )
        running.record_changed()
        async with uow_factory() as uow:
            for operation in (queued, running, kept):
                await uow.bulk_operations.add(operation)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.bulk_operations.remove_for_user(owner.id) == 2
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.bulk_operations.find(queued.id) is None
            assert await uow.bulk_operations.find(running.id) is None
            assert await uow.bulk_operations.find(kept.id) is not None

    async def test_profiles_round_trip_and_go_with_their_user(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        erika, bob = builders.user(), builders.user()
        erika.display_name = "Erika Mustermann"
        await seed(uow_factory, erika, bob)
        iban = Identifier(IdentifierKind.IBAN, "DE89370400440532013000")
        profile = Profile(
            id=erika.id,
            aliases=["E. Mustermann", "Erika M."],
            birth_date=date(1980, 6, 15),
            email="erika@mail.example",
            identifiers=[Identifier(IdentifierKind.TAX_ID, "12345678911"), iban],
            declined=[Identifier(IdentifierKind.IBAN, "DE02120300000000202051")],
            version=1,
        )
        contact = Contact.create(name="Insurer", now=NOW)
        contact.set_identifiers(
            [Identifier(IdentifierKind.CUSTOMER_NUMBER, "K4711", user_id=erika.id)]
        )
        async with uow_factory() as uow:
            await uow.profiles.add(profile)
            await uow.profiles.add(Profile(id=bob.id, identifiers=[iban], version=1))  # joint
            await uow.contacts.add(contact)
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.users.get(erika.id)).display_name == "Erika Mustermann"
            stored = await uow.profiles.get(erika.id)
            assert stored.aliases == ["E. Mustermann", "Erika M."]
            assert stored.birth_date == date(1980, 6, 15)
            assert stored.email == "erika@mail.example"
            assert {item.key for item in stored.identifiers} == {
                (IdentifierKind.TAX_ID, "12345678911"),
                iban.key,
            }
            assert [item.key for item in stored.declined] == [
                (IdentifierKind.IBAN, "DE02120300000000202051")
            ]
            assert (await uow.contacts.get(contact.id)).identifiers[0].user_id == erika.id
            stored.aliases = ["Erika M."]
            stored.birth_date = None
            await uow.profiles.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            changed = await uow.profiles.get(erika.id)
            assert (changed.aliases, changed.birth_date, changed.version) == (
                ["Erika M."],
                None,
                2,
            )
            assert await uow.profiles.find(UserId(new_id())) is None
            await uow.profiles.remove(erika.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.profiles.find(erika.id) is None
            assert [item.id for item in await uow.profiles.list_all()] == [bob.id]
            with pytest.raises(NotFoundError):
                await uow.profiles.remove(erika.id)
        async with uow_factory() as uow:  # a new profile of the same user starts empty
            await uow.profiles.add(Profile(id=erika.id, version=1))
            await uow.commit()
        async with uow_factory() as uow:
            fresh = await uow.profiles.get(erika.id)
            assert (fresh.aliases, fresh.identifiers, fresh.declined) == ([], [], [])

    async def test_display_names_are_unique_and_aliases_need_not_be(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        erika, bob = builders.user(), builders.user()
        erika.display_name = "Erika"
        await seed(uow_factory, erika, bob)
        bob.display_name = "ERIKA"
        async with uow_factory() as uow:
            with pytest.raises(ConflictError):
                await uow.users.update(bob)
                await uow.commit()
        # Aliases are private: two users may have the same.
        async with uow_factory() as uow:
            await uow.profiles.add(Profile(id=erika.id, aliases=["Ann"], version=1))
            await uow.profiles.add(Profile(id=bob.id, aliases=["ann"], version=1))
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.profiles.get(bob.id)).aliases == ["ann"]

    async def test_a_lock_makes_other_units_wait(self, uow_factory: UnitOfWorkFactory) -> None:
        order: list[str] = []
        locked = asyncio.Event()

        async def first() -> None:
            async with uow_factory() as uow:
                await uow.lock("originals/abc")
                locked.set()
                await asyncio.sleep(0.2)
                order.append("first ends")
                await uow.commit()

        async def second() -> None:
            await locked.wait()
            async with uow_factory() as uow:
                await uow.lock("originals/abc")
                order.append("second holds the lock")
                await uow.commit()

        await asyncio.gather(first(), second())
        assert order == ["first ends", "second holds the lock"]

    async def test_a_lock_ends_with_a_rollback(self, uow_factory: UnitOfWorkFactory) -> None:
        async with uow_factory() as uow:
            await uow.lock("originals/abc")
            await uow.rollback()
        with pytest.raises(LookupError):
            async with uow_factory() as uow:
                await uow.lock("originals/abc")
                raise LookupError
        async with asyncio.timeout(5), uow_factory() as uow:
            await uow.lock("originals/abc")
            await uow.commit()

    async def test_documents_by_a_date_in_a_window(self, uow_factory: UnitOfWorkFactory) -> None:
        """By the document date, a date field, a period's start or end, or when they came in;
        in the spaces asked for; the window includes both ends (when they came in: not the
        end); none in the trash."""
        owner, space = await owner_with_space(uow_factory)
        other = builders.space(owner)
        due = FieldDefinition.create(name="Due", data_type=FieldType.DATE, now=NOW)
        term = FieldDefinition.create(name="Term", data_type=FieldType.PERIOD, now=NOW)
        definitions = {due.id: due, term.id: term}

        def dated(where: Space, day: date, *, trashed: bool = False) -> Document:
            document = builders.document(owner, where, content=f"{where.id}{day}{trashed}")
            period = Period(start=day, end=day + timedelta(days=30))
            document.apply_changes(
                DocumentChanges(document_date=day, fields={due.id: day, term.id: period}),
                definitions,
                NOW,
            )
            if trashed:
                document.put_in_trash(Trash(at=NOW, by=owner.id, reason=TrashReason.DELETED))
            return document

        early = dated(space, date(2027, 3, 1))
        late = dated(space, date(2027, 3, 31))
        elsewhere = dated(other, date(2027, 3, 15))
        gone = dated(space, date(2027, 3, 15), trashed=True)
        async with uow_factory() as uow:
            await uow.spaces.add(other)
            await uow.fields.add(due)
            await uow.fields.add(term)
            for document in (early, late, elsewhere, gone):
                await uow.documents.add(document)
            await uow.commit()
        march = (date(2027, 3, 1), date(2027, 3, 31))
        async with uow_factory() as uow:
            for source in (DateSource(), DateSource(due.id), DateSource(term.id)):
                assert await uow.documents.dated(source, *march, spaces=None) == sorted(
                    [
                        (early.id, date(2027, 3, 1)),
                        (late.id, date(2027, 3, 31)),
                        (elsewhere.id, date(2027, 3, 15)),
                    ]
                )
                assert await uow.documents.dated(source, *march, spaces=[space.id]) == sorted(
                    [(early.id, date(2027, 3, 1)), (late.id, date(2027, 3, 31))]
                )
            assert await uow.documents.dated(
                DateSource(term.id, end=True), date(2027, 3, 31), date(2027, 4, 15), spaces=None
            ) == sorted([(early.id, date(2027, 3, 31)), (elsewhere.id, date(2027, 4, 14))])
            assert (
                await uow.documents.dated(
                    DateSource(due.id), date(2027, 4, 1), date(2027, 4, 30), spaces=None
                )
                == []
            )
            came = await uow.documents.added(NOW, NOW + timedelta(seconds=1), spaces=[other.id])
            assert came == [(elsewhere.id, NOW)]
            # None in the trash, also in a space asked for or in every one.
            kept = sorted([(early.id, NOW), (late.id, NOW)])
            second = NOW + timedelta(seconds=1)
            assert await uow.documents.added(NOW, second, spaces=[space.id]) == kept
            assert await uow.documents.added(NOW, second, spaces=None) == sorted(
                [*kept, (elsewhere.id, NOW)]
            )
            # The start is in the window, the end is not.
            before = NOW - timedelta(seconds=1)
            assert await uow.documents.added(before, NOW, spaces=None) == []
            later = NOW + timedelta(hours=1)
            assert await uow.documents.added(second, later, spaces=None) == []

    async def test_field_values_in_use(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        invoice = DocumentType.create(name="Invoice", now=NOW)
        letter = DocumentType.create(name="Letter", now=NOW)
        kind = FieldDefinition.create(
            name="Kind", data_type=FieldType.CHOICE, now=NOW, choices=["a", "b", "c"]
        )
        typed, untyped = builders.document(owner, space), builders.document(owner, space)
        definitions = {kind.id: kind}
        typed.apply_changes(
            DocumentChanges(document_type_id=invoice.id, fields={kind.id: "a"}),
            definitions,
            NOW,
        )
        untyped.apply_changes(DocumentChanges(fields={kind.id: "b"}), definitions, NOW)
        async with uow_factory() as uow:
            for item in (invoice, letter):
                await uow.document_types.add(item)
            await uow.fields.add(kind)
            await uow.documents.add(typed)
            await uow.documents.add(untyped)
            await uow.commit()
        async with uow_factory() as uow:
            in_use = uow.documents.field_in_use
            assert await in_use(kind.id)
            assert await in_use(kind.id, values=["a", "c"])
            assert not await in_use(kind.id, values=["c"])
            assert await in_use(kind.id, outside_types=[invoice.id])  # the untyped one
            assert await in_use(kind.id, outside_types=[letter.id])
            assert not await in_use(kind.id, values=["a"], outside_types=[invoice.id])
            assert await in_use(kind.id, values=["b"], outside_types=[invoice.id, letter.id])

    async def test_master_data_is_removed(self, uow_factory: UnitOfWorkFactory) -> None:
        tag, contact = Tag.create(name="old", now=NOW), Contact.create(name="Gone", now=NOW)
        async with uow_factory() as uow:
            await uow.tags.add(tag)
            await uow.contacts.add(contact)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.tags.remove(tag.id)
            await uow.contacts.remove(contact.id)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.tags.find(tag.id) is None
            assert await uow.contacts.find_by_name("gone") is None
            with pytest.raises(NotFoundError):
                await uow.tags.remove(tag.id)

    async def test_a_row_others_refer_to_is_not_removed(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        parent = Tag.create(name="parent", now=NOW)
        child = Tag.create(name="child", now=NOW, parent_id=parent.id)
        group = Tag.create(name="group", now=NOW, scope=TagScope.CONTACT)
        grouped = Contact.create(name="Grouped", now=NOW)
        grouped.group_ids = frozenset({group.id})
        contact = Contact.create(name="ACME", now=NOW)
        invoice, scoped = (DocumentType.create(name=name, now=NOW) for name in ("Invoice", "Bill"))
        tagged = Tag.create(name="tax", now=NOW)
        note = FieldDefinition.create(name="note", data_type=FieldType.TEXT, now=NOW)
        typed = FieldDefinition.create(
            name="amount",
            data_type=FieldType.TEXT,
            now=NOW,
            document_type_ids=frozenset({scoped.id}),
        )
        document = builders.document(owner, space)
        document.apply_changes(
            DocumentChanges(
                contact_id=contact.id,
                document_type_id=invoice.id,
                tag_ids=frozenset({tagged.id}),
                fields={note.id: "x"},
            ),
            {note.id: note},
            NOW,
        )
        async with uow_factory() as uow:
            for tag in (parent, child, group, tagged):
                await uow.tags.add(tag)
            for item in (grouped, contact):
                await uow.contacts.add(item)
            for kind in (invoice, scoped):
                await uow.document_types.add(kind)
            for field in (note, typed):
                await uow.fields.add(field)
            await uow.documents.add(document)
            await uow.commit()
        removals: list[Callable[[UnitOfWork], Awaitable[None]]] = [
            lambda uow: uow.tags.remove(parent.id),  # a tag's parent
            lambda uow: uow.tags.remove(group.id),  # a contact's group
            lambda uow: uow.tags.remove(tagged.id),  # a document's tag
            lambda uow: uow.contacts.remove(contact.id),
            lambda uow: uow.document_types.remove(invoice.id),
            lambda uow: uow.document_types.remove(scoped.id),  # a field's scope
            lambda uow: uow.fields.remove(note.id),
            lambda uow: uow.spaces.remove(space.id),
        ]
        for remove in removals:
            async with uow_factory() as uow:
                with pytest.raises(ConflictError):
                    await remove(uow)
                    await uow.commit()
        async with uow_factory() as uow:
            assert await uow.tags.find(parent.id) is not None
            assert await uow.contacts.find(contact.id) is not None
            assert await uow.users.find(owner.id) is not None

    async def test_documents_exist_by_reference(self, uow_factory: UnitOfWorkFactory) -> None:
        owner, space = await owner_with_space(uow_factory)
        stranger, empty = await owner_with_space(uow_factory)
        contact = Contact.create(name="ACME", now=NOW)
        document_type = DocumentType.create(name="Invoice", now=NOW)
        tag = Tag.create(name="tax", now=NOW)
        field = FieldDefinition.create(name="note", data_type=FieldType.TEXT, now=NOW)
        document = builders.document(owner, space)
        document.apply_changes(
            DocumentChanges(
                contact_id=contact.id,
                document_type_id=document_type.id,
                tag_ids=frozenset({tag.id}),
                fields={field.id: "x"},
            ),
            {field.id: field},
            NOW,
        )
        async with uow_factory() as uow:
            await uow.contacts.add(contact)
            await uow.document_types.add(document_type)
            await uow.tags.add(tag)
            await uow.fields.add(field)
            await uow.documents.add(document)
            await uow.commit()
        unused_tag = Tag.create(name="unused", now=NOW)
        async with uow_factory() as uow:
            assert await uow.documents.exists(uploaded_by=owner.id)
            assert await uow.documents.exists(space=space.id)
            assert await uow.documents.exists(contact=contact.id)
            assert await uow.documents.exists(document_type=document_type.id)
            assert await uow.documents.exists(tag=tag.id)
            assert await uow.documents.exists(field=field.id)
            assert await uow.documents.exists(uploaded_by=owner.id, tag=tag.id)
            assert not await uow.documents.exists(uploaded_by=stranger.id)
            assert not await uow.documents.exists(space=empty.id)
            assert not await uow.documents.exists(uploaded_by=stranger.id, tag=tag.id)
            assert not await uow.documents.exists(tag=unused_tag.id)
            assert await uow.documents.exists(sha256=document.sha256)
            assert not await uow.documents.exists(sha256=builders.sha256("other"))
            with pytest.raises(ValueError):
                await uow.documents.exists()


def found(kind: IdentifierKind, value: str, *, position: int | None = 0) -> DocumentFact:
    """A fact the patterns of the text found, with the role of its kind."""
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.PATTERN if position is not None else FactOrigin.CODE}),
        position=position,
    )
