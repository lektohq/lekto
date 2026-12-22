"""Contract suite for what goes with a removed row: each reference of `REFERENCES` that cascades
or is emptied, as the foreign keys of the SQL schema do. A case per reference has a scene in
`SCENES`; `tests/unit/adapters/memory/test_references.py` checks that none is left out."""

import asyncio
import contextlib
import hashlib
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

import pytest

from lekto.adapters.outbound.memory.database import USERS
from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete, Reference
from lekto.core.domain.date_trigger import DateMark
from lekto.core.domain.documents import Document, Sha256
from lekto.core.domain.errors import ConcurrencyError, ConflictError, NotFoundError
from lekto.core.domain.folder_intake import FolderOrigin, FolderSighting
from lekto.core.domain.folder_rules import FolderRuleChanges
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.identity import ApiToken
from lekto.core.domain.ids import FolderRecordId, MailRecordId, new_id
from lekto.core.domain.inbox import Confirmation
from lekto.core.domain.mail_intake import MailOrigin, MailOutcome, OriginRole
from lekto.core.domain.mail_rules import MailRule, MailRuleChanges
from lekto.core.domain.master_data import DocumentType
from lekto.core.domain.proposals import Proposal, ProposalKind
from lekto.core.domain.push import PushDevice
from lekto.core.domain.relations import Relation, RelationOrigin, RelationState
from lekto.core.domain.rights import TokenRight
from lekto.core.domain.roles import CustomRole
from lekto.core.domain.rules import Rule
from lekto.core.domain.users import User
from lekto.core.domain.versions import DocumentVersion, VersionKind
from lekto.core.ports.repository import DateEventMark, DateSource
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.intake_folders import a_record as a_folder_record
from tests.contracts.intake_folders import a_rule as a_folder_rule
from tests.contracts.intake_folders import stored_folder
from tests.contracts.mail_records import a_mailbox
from tests.contracts.mail_records import a_record as a_mail_record
from tests.contracts.processing_facts import first_run, verdict
from tests.contracts.push import a_device
from tests.contracts.rules import application, global_rule, simple, space_rule
from tests.contracts.unit_of_work import a_user, found, owner_with_space
from tests.contracts.webhooks import a_delivery, a_webhook

DAY = date(2027, 3, 17)
WAIT = 0.05  # seconds a unit gives the other one to remove the row, which may wait for it

type Step = Callable[[UnitOfWork], Awaitable[None]]


@dataclass(frozen=True)
class Scene:
    """A stored row and one that refers to it. `write` stores the referring row, `change` is
    another change of it (None: it is only ever added), `remove` removes the row it refers to,
    `left` reads what the ports show of the reference: nothing once it is gone or emptied.
    `kept` tells whether `change` is still there, where the row stays."""

    write: Step
    remove: Step
    left: Callable[[UnitOfWork], Awaitable[object]]
    change: Step | None = None
    kept: Callable[[UnitOfWork], Awaitable[bool]] | None = None


type Build = Callable[[UnitOfWorkFactory], Awaitable[Scene]]


async def _run(uow_factory: UnitOfWorkFactory, step: Step) -> None:
    async with uow_factory() as uow:
        await step(uow)
        await uow.commit()


# --- what goes with a document ------------------------------------------------------------------


async def _documents(uow_factory: UnitOfWorkFactory) -> tuple[User, Document, Document]:
    owner, space = await owner_with_space(uow_factory)
    one, two = (builders.processed(owner, space) for _ in range(2))

    async def add(uow: UnitOfWork) -> None:
        await uow.documents.add(one)
        await uow.documents.add(two)

    await _run(uow_factory, add)
    return owner, one, two


async def _facts(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    number, iban = (
        found(IdentifierKind.INVOICE_NUMBER, "4711"),
        found(IdentifierKind.IBAN, "DE02120300000000202051"),
    )
    return Scene(
        write=lambda uow: uow.document_facts.replace_found(document.id, [number]),
        change=lambda uow: uow.document_facts.replace_found(document.id, [number, iban]),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.document_facts.of_document(document.id),
    )


def _relation(*, newer_goes: bool) -> Build:
    async def build(uow_factory: UnitOfWorkFactory) -> Scene:
        owner, newer, older = await _documents(uow_factory)
        gone, kept = (newer, older) if newer_goes else (older, newer)
        relation = Relation(
            newer=newer.id,
            older=older.id,
            origin=RelationOrigin.LEKTO,
            state=RelationState.SUGGESTED,
            created_at=NOW,
        )
        decided = replace(
            relation, state=RelationState.SET, decided_by=owner.id, decided_at=NOW + HOUR
        )
        return Scene(
            write=lambda uow: uow.document_relations.put(relation),
            change=lambda uow: uow.document_relations.put(decided),
            remove=lambda uow: uow.documents.remove(gone.id),
            left=lambda uow: uow.document_relations.of_document(kept.id),
        )

    return build


async def _versions(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, document, _ = await _documents(uow_factory)
    version = DocumentVersion(
        document_id=document.id,
        number=1,
        sha256=Sha256(hashlib.sha256(b"scan").hexdigest()),
        original_filename="scan.pdf",
        media_type="application/pdf",
        kind=VersionKind.RECEIVED,
        created_at=NOW,
        created_by=owner.id,
    )
    return Scene(
        write=lambda uow: uow.document_versions.add(version),
        change=lambda uow: uow.document_versions.mark_trashed(document.id, True),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.document_versions.of_document(document.id),
    )


async def _mail_origin(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    mailbox = await a_mailbox(uow_factory)
    origin = MailOrigin(
        document_id=document.id,
        record_id=MailRecordId(new_id()),
        mailbox_id=mailbox.id,
        mailbox=mailbox.name,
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

    async def left(uow: UnitOfWork) -> object:
        origins = uow.mail_origins
        return [
            *filter(None, [await origins.find(document.id)]),
            *await origins.of_record(origin.record_id),
        ]

    return Scene(
        write=lambda uow: uow.mail_origins.add(origin),
        remove=lambda uow: uow.documents.remove(document.id),
        left=left,
    )


async def _folder_origin(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    folder = await stored_folder(uow_factory)
    origin = FolderOrigin(
        document_id=document.id,
        record_id=FolderRecordId(new_id()),
        folder_id=folder.id,
        folder=folder.name,
        rule="Post",
        path="brief.pdf",
        read_at=NOW,
    )

    async def left(uow: UnitOfWork) -> object:
        origins = uow.folder_origins
        return [*filter(None, [await origins.find(document.id)]), *await origins.list_all()]

    return Scene(
        write=lambda uow: uow.folder_origins.add(origin),
        remove=lambda uow: uow.documents.remove(document.id),
        left=left,
    )


async def _date_event_mark(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    return Scene(
        write=lambda uow: uow.date_event_marks.add([DateEventMark(document.id, DateSource(), DAY)]),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.date_event_marks.within(DAY, DAY),
    )


async def _seen_mark(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, document, _ = await _documents(uow_factory)

    async def left(uow: UnitOfWork) -> object:
        # The mark as its reader sees it, and the marks there are, whatever they mark.
        seen = await uow.inbox.seen(owner.id, [document.id])
        return seen or await uow.inbox.remove_for_user(owner.id)

    return Scene(
        write=lambda uow: uow.inbox.mark_seen(owner.id, document.id, NOW),
        change=lambda uow: uow.inbox.mark_seen(owner.id, document.id, NOW + HOUR),
        remove=lambda uow: uow.documents.remove(document.id),
        left=left,
    )


async def _confirmation(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, document, _ = await _documents(uow_factory)

    def confirm(at: timedelta) -> Step:
        confirmation = Confirmation(owner.id, NOW + at)
        return lambda uow: uow.inbox.record_confirmation(document.id, confirmation)

    return Scene(
        write=confirm(timedelta(0)),
        change=confirm(HOUR),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.inbox.purge(before=NOW + 2 * HOUR),  # how many there were
    )


async def _first_run(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    return Scene(
        write=lambda uow: uow.processing_facts.add_first_run(first_run(document)),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.processing_facts.first_run(document.id),
    )


async def _verdict(uow_factory: UnitOfWorkFactory) -> Scene:
    _, document, _ = await _documents(uow_factory)
    return Scene(
        write=lambda uow: uow.processing_facts.add_verdicts([verdict(document)]),
        remove=lambda uow: uow.documents.remove(document.id),
        left=lambda uow: uow.processing_facts.verdicts(document.id),
    )


# --- what goes with a space and its rules -------------------------------------------------------


async def _rule(uow_factory: UnitOfWorkFactory) -> tuple[User, Rule, Step]:
    """A rule of a space, not stored, and the removal of the space: no port removes a rule by
    itself."""
    owner, space = await owner_with_space(uow_factory)
    return owner, space_rule(owner, space.id), lambda uow: uow.spaces.remove(space.id)


async def _space_rule(uow_factory: UnitOfWorkFactory) -> Scene:
    _, rule, remove = await _rule(uow_factory)

    async def disable(uow: UnitOfWork) -> None:
        stored = await uow.rules.get(rule.id)
        stored.disable(NOW + HOUR)
        await uow.rules.update(stored)

    return Scene(
        write=lambda uow: uow.rules.add(rule),
        change=disable,
        remove=remove,
        left=lambda uow: uow.rules.find(rule.id),
    )


async def _rule_version(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, rule, remove = await _rule(uow_factory)
    await _run(uow_factory, lambda uow: uow.rules.add(rule))

    async def new_version(uow: UnitOfWork) -> None:
        stored = await uow.rules.get(rule.id)
        stored.change(simple(f"Version {stored.version}"), by=owner.id, now=NOW + HOUR)
        await uow.rules.update(stored)

    async def left(uow: UnitOfWork) -> object:
        with contextlib.suppress(NotFoundError):
            return await uow.rules.versions(rule.id)
        return []

    return Scene(write=new_version, change=new_version, remove=remove, left=left)


async def _rule_application(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, rule, remove = await _rule(uow_factory)
    await _run(uow_factory, lambda uow: uow.rules.add(rule))
    applied = application(rule, owner)

    async def advance(uow: UnitOfWork) -> None:
        stored = await uow.rule_applications.get(applied.id)
        stored.applied += 1
        await uow.rule_applications.update(stored)

    return Scene(
        write=lambda uow: uow.rule_applications.add(applied),
        change=advance,
        remove=remove,
        left=lambda uow: uow.rule_applications.find(applied.id),
    )


def _rule_date_mark(*, document_goes: bool) -> Build:
    async def build(uow_factory: UnitOfWorkFactory) -> Scene:
        _, document, _ = await _documents(uow_factory)
        _, rule, remove_rule = await _rule(uow_factory)
        await _run(uow_factory, lambda uow: uow.rules.add(rule))
        mark = DateMark(rule_id=rule.id, document_id=document.id, day=DAY, pending=True)

        async def left(uow: UnitOfWork) -> object:
            return [
                *await uow.rules.pending_date_marks(),
                *await uow.rules.date_marks(rule.id, [document.id]),
            ]

        return Scene(
            write=lambda uow: uow.rules.mark_dates([mark]),
            change=lambda uow: uow.rules.mark_dates([replace(mark, pending=False)]),
            remove=(lambda uow: uow.documents.remove(document.id))
            if document_goes
            else remove_rule,
            left=left,
        )

    return build


# --- what goes with a mailbox, an intake folder or a webhook ------------------------------------


async def _mail_record(uow_factory: UnitOfWorkFactory) -> Scene:
    mailbox = await a_mailbox(uow_factory)
    record = a_mail_record(mailbox, 1)
    settled = replace(record, outcome=MailOutcome.FAILED)
    return Scene(
        write=lambda uow: uow.mail_records.add(record),
        change=lambda uow: uow.mail_records.settle(settled),
        remove=lambda uow: uow.mailboxes.remove(mailbox.id),
        left=lambda uow: uow.mail_records.page(mailbox.id),
    )


async def _mail_rule(uow_factory: UnitOfWorkFactory) -> Scene:
    person = await a_user(uow_factory)
    mailbox = await a_mailbox(uow_factory)
    rule = MailRule.create(
        mailbox_id=mailbox.id, changes=MailRuleChanges(name="Strom", user_id=person.id), now=NOW
    )

    async def rename(uow: UnitOfWork) -> None:
        stored = await uow.mail_rules.get(rule.id)
        stored.change(MailRuleChanges(name="Gas"), now=NOW + HOUR)
        await uow.mail_rules.update(stored)

    return Scene(
        write=lambda uow: uow.mail_rules.add(rule),
        change=rename,
        remove=lambda uow: uow.mailboxes.remove(mailbox.id),
        left=lambda uow: uow.mail_rules.of_mailbox(mailbox.id),
    )


async def _folder_record(uow_factory: UnitOfWorkFactory) -> Scene:
    folder = await stored_folder(uow_factory)
    record = a_folder_record(folder.id)
    return Scene(
        write=lambda uow: uow.folder_records.put(record),
        change=lambda uow: uow.folder_records.put(replace(record, size=4096)),
        remove=lambda uow: uow.intake_folders.remove(folder.id),
        left=lambda uow: uow.folder_records.page(folder.id),
    )


async def _folder_rule(uow_factory: UnitOfWorkFactory) -> Scene:
    folder = await stored_folder(uow_factory)
    rule = a_folder_rule(folder.id)

    async def rename(uow: UnitOfWork) -> None:
        stored = await uow.folder_rules.get(rule.id)
        stored.change(FolderRuleChanges(name="Scans"), now=NOW + HOUR)
        await uow.folder_rules.update(stored)

    return Scene(
        write=lambda uow: uow.folder_rules.add(rule),
        change=rename,
        remove=lambda uow: uow.intake_folders.remove(folder.id),
        left=lambda uow: uow.folder_rules.of_folder(folder.id),
    )


async def _folder_sighting(uow_factory: UnitOfWorkFactory) -> Scene:
    folder = await stored_folder(uow_factory)
    seen = FolderSighting(path="a.pdf", size=1, modified_at=NOW, seen_at=NOW)
    return Scene(
        write=lambda uow: uow.folder_sightings.replace(folder.id, [seen]),
        change=lambda uow: uow.folder_sightings.replace(folder.id, [replace(seen, size=2)]),
        remove=lambda uow: uow.intake_folders.remove(folder.id),
        left=lambda uow: uow.folder_sightings.of_folder(folder.id),
    )


async def _delivery(uow_factory: UnitOfWorkFactory) -> Scene:
    webhook = a_webhook(await a_user(uow_factory))
    await _run(uow_factory, lambda uow: uow.webhooks.add(webhook))
    return Scene(
        write=lambda uow: uow.webhooks.add_delivery(a_delivery(webhook)),
        remove=lambda uow: uow.webhooks.remove(webhook.id),
        left=lambda uow: uow.webhooks.deliveries(webhook.id),
    )


# --- what stays without its reference -----------------------------------------------------------


async def _user_role(uow_factory: UnitOfWorkFactory) -> Scene:
    member = await a_user(uow_factory)
    gone, kept = (
        CustomRole.create(name=name, rights=[right], now=NOW)
        for name, right in (
            ("Contacts", TokenRight.MANAGE_CONTACTS),
            ("Tags", TokenRight.MANAGE_TAGS),
        )
    )

    async def add(uow: UnitOfWork) -> None:
        await uow.roles.add(gone)
        await uow.roles.add(kept)

    async def give(uow: UnitOfWork) -> None:
        stored = await uow.users.get(member.id)
        stored.roles = frozenset({gone.id, kept.id})
        await uow.users.update(stored)

    async def rename(uow: UnitOfWork) -> None:
        stored = await uow.users.get(member.id)
        stored.display_name = "Erika Mustermann"
        await uow.users.update(stored)

    async def left(uow: UnitOfWork) -> object:
        stored = await uow.users.get(member.id)
        return stored.roles - {kept.id} or stored.granted - set(kept.rights)

    async def renamed(uow: UnitOfWork) -> bool:
        stored = await uow.users.get(member.id)
        return stored.display_name == "Erika Mustermann" and stored.roles == {kept.id}

    await _run(uow_factory, add)
    return Scene(
        write=give,
        change=rename,
        remove=lambda uow: uow.roles.remove(gone.id),
        left=left,
        kept=renamed,
    )


async def _title_rule(uow_factory: UnitOfWorkFactory) -> Scene:
    kind = DocumentType.create(name="Invoice", now=NOW)
    await _run(uow_factory, lambda uow: uow.document_types.add(kind))
    rule = global_rule(await a_user(uow_factory))
    rule.managed_by = kind.id

    async def disable(uow: UnitOfWork) -> None:
        stored = await uow.rules.get(rule.id)
        stored.disable(NOW + HOUR)
        await uow.rules.update(stored)

    async def left(uow: UnitOfWork) -> object:
        return (await uow.rules.get(rule.id)).managed_by

    async def disabled(uow: UnitOfWork) -> bool:
        return not (await uow.rules.get(rule.id)).enabled

    return Scene(
        write=lambda uow: uow.rules.add(rule),
        change=disable,
        remove=lambda uow: uow.document_types.remove(kind.id),
        left=left,
        kept=disabled,
    )


async def _proposal(uow_factory: UnitOfWorkFactory) -> Scene:
    owner, gone, kept = await _documents(uow_factory)
    proposal = Proposal.create(
        kind=ProposalKind.CONTACT,
        name="Muster Verkehr",
        document=gone.id,
        user=owner.id,
        now=NOW,
    )

    async def propose(uow: UnitOfWork) -> None:
        stored = await uow.proposals.get(proposal.id)
        stored.propose(kept.id, owner.id, NOW + HOUR)
        await uow.proposals.update(stored)

    async def left(uow: UnitOfWork) -> object:
        stored = await uow.proposals.get(proposal.id)
        return stored.at(gone.id) or await uow.proposals.list_for_document(gone.id)

    async def proposed(uow: UnitOfWork) -> bool:
        stored = await uow.proposals.get(proposal.id)
        return [item.document_id for item in stored.documents] == [kept.id]

    return Scene(
        write=lambda uow: uow.proposals.add(proposal),
        change=propose,
        remove=lambda uow: uow.documents.remove(gone.id),
        left=left,
        kept=proposed,
    )


async def _token(uow_factory: UnitOfWorkFactory) -> tuple[User, ApiToken]:
    user = await a_user(uow_factory)
    token, _ = ApiToken.issue(
        user_id=user.id, name="n8n", rights=frozenset({TokenRight.DOCUMENTS_READ}), now=NOW
    )
    await _run(uow_factory, lambda uow: uow.api_tokens.add(token))
    return user, token


async def _webhook_token(uow_factory: UnitOfWorkFactory) -> Scene:
    user, token = await _token(uow_factory)
    webhook = a_webhook(user, api_token_id=token.id)

    async def rename(uow: UnitOfWork) -> None:
        stored = await uow.webhooks.get(webhook.id)
        stored.change(now=NOW + HOUR, name="Home")
        await uow.webhooks.update(stored)

    async def left(uow: UnitOfWork) -> object:
        stored = await uow.webhooks.get(webhook.id)
        return stored.api_token_id or await uow.webhooks.list_for_token(token.id)

    async def renamed(uow: UnitOfWork) -> bool:
        return (await uow.webhooks.get(webhook.id)).name == "Home"

    return Scene(
        write=lambda uow: uow.webhooks.add(webhook),
        change=rename,
        remove=lambda uow: uow.api_tokens.remove(token.id),
        left=left,
        kept=renamed,
    )


async def _push_device_token(uow_factory: UnitOfWorkFactory) -> Scene:
    user, token = await _token(uow_factory)
    device = a_device(user.id, api_token_id=token.id)

    async def stored(uow: UnitOfWork) -> PushDevice:
        found = await uow.push_devices.find(device.id)
        assert found is not None
        return found

    async def fail(uow: UnitOfWork) -> None:
        changed = await stored(uow)
        changed.failures = 3
        await uow.push_devices.update(changed)

    async def left(uow: UnitOfWork) -> object:
        return (await stored(uow)).api_token_id

    async def failed(uow: UnitOfWork) -> bool:
        return (await stored(uow)).failures == 3

    return Scene(
        write=lambda uow: uow.push_devices.add(device),
        change=fail,
        remove=lambda uow: uow.api_tokens.remove(token.id),
        left=left,
        kept=failed,
    )


SCENES: Mapping[str, Build] = {
    "document facts of document": _facts,
    "document relation of document": _relation(newer_goes=True),
    "document relation of document 2": _relation(newer_goes=False),
    "document version of document": _versions,
    "mail origin of document": _mail_origin,
    "folder origin of document": _folder_origin,
    "date event mark of document": _date_event_mark,
    "seen mark of document": _seen_mark,
    "confirmation of document": _confirmation,
    "first run of document": _first_run,
    "field verdict of document": _verdict,
    "rule of space": _space_rule,
    "rule version of rule": _rule_version,
    "rule application of rule": _rule_application,
    "rule date mark of rule": _rule_date_mark(document_goes=False),
    "rule date mark of document": _rule_date_mark(document_goes=True),
    "mail record of mailbox": _mail_record,
    "mail rule of mailbox": _mail_rule,
    "folder record of intake folder": _folder_record,
    "folder rule of intake folder": _folder_rule,
    "folder sighting of intake folder": _folder_sighting,
    "webhook delivery of webhook": _delivery,
    "user of role": _user_role,
    "rule of document type": _title_rule,
    "proposal of document": _proposal,
    "webhook of API token": _webhook_token,
    "push device of API token": _push_device_token,
}
"""The scene of each case, by the name `cascades` gives its reference."""

NOT_RUN: Mapping[str, str] = {
    USERS.name: "no port removes a user: deleting one keeps the row (`UserRepository`)",
}
"""The rows no case removes, by the name of their table, with why."""


def cascades() -> dict[str, Reference]:
    """The references of `REFERENCES` whose target's removal changes the referring row, by name:
    the referring table and the target, numbered from the second between the same two."""
    named: dict[str, Reference] = {}
    count: Counter[str] = Counter()
    for reference in REFERENCES:
        if reference.on_delete is not OnDelete.RESTRICT:
            name = f"{reference.table.name} of {reference.target.name}"
            count[name] += 1
            named[name if count[name] == 1 else f"{name} {count[name]}"] = reference
    return named


def cases() -> list[str]:
    """The names of the cascades a case runs."""
    return [name for name, found in cascades().items() if found.target.name not in NOT_RUN]


@pytest.mark.parametrize("case", cases())
class CascadeContract:
    async def test_a_row_changed_while_another_unit_removes_its_target(
        self, uow_factory: UnitOfWorkFactory, case: str
    ) -> None:
        """One unit changes the referring row, another removes its target before that is
        committed: both commit, and the change does not keep the row; a row that stays without
        its reference keeps the change."""
        scene = await SCENES[case](uow_factory)
        if scene.change is not None:
            await _run(uow_factory, scene.write)
        changed, removed, committed = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def change() -> None:
            async with uow_factory() as uow:
                await (scene.change or scene.write)(uow)
                changed.set()
                with contextlib.suppress(TimeoutError):  # the other unit waits for this one
                    async with asyncio.timeout(WAIT):
                        await removed.wait()
                await uow.commit()
            committed.set()

        async def remove() -> None:
            await changed.wait()
            async with uow_factory() as uow:
                await scene.remove(uow)
                removed.set()
                await committed.wait()
                await uow.commit()

        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
            tasks.create_task(change())
            tasks.create_task(remove())
        async with uow_factory() as uow:
            assert not await scene.left(uow)
            assert scene.kept is None or await scene.kept(uow)

    async def test_a_row_written_while_another_unit_removes_its_target_first(
        self, uow_factory: UnitOfWorkFactory, case: str
    ) -> None:
        """One unit writes or changes the referring row, another removes its target and commits
        before it, if it need not wait for it: the first one's commit fails, or what it wrote
        goes with the target."""
        scene = await SCENES[case](uow_factory)
        if scene.change is not None:
            await _run(uow_factory, scene.write)
        written = asyncio.Event()

        async def write() -> None:
            with contextlib.suppress(ConflictError, ConcurrencyError, NotFoundError):
                async with uow_factory() as uow:
                    await (scene.change or scene.write)(uow)
                    written.set()
                    await asyncio.sleep(WAIT)  # the other unit removes it meanwhile, or waits
                    await uow.commit()

        async def remove() -> None:
            await written.wait()
            await _run(uow_factory, scene.remove)

        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
            tasks.create_task(write())
            tasks.create_task(remove())
        async with uow_factory() as uow:
            assert not await scene.left(uow)

    async def test_the_removing_unit_sees_the_reference_no_more(
        self, uow_factory: UnitOfWorkFactory, case: str
    ) -> None:
        scene = await SCENES[case](uow_factory)
        await _run(uow_factory, scene.write)
        async with uow_factory() as uow:
            assert await scene.left(uow)
        async with uow_factory() as uow:
            await scene.remove(uow)
            assert not await scene.left(uow)
            await uow.commit()
        async with uow_factory() as uow:
            assert not await scene.left(uow)

    async def test_the_removing_unit_cannot_refer_to_the_row_again(
        self, uow_factory: UnitOfWorkFactory, case: str
    ) -> None:
        scene = await SCENES[case](uow_factory)
        with pytest.raises((ConflictError, NotFoundError)):
            async with uow_factory() as uow:
                await scene.remove(uow)
                await scene.write(uow)
                await uow.commit()


class AddedAgainContract:
    """A row removed and added again by one unit: what went with it on the removal does not come
    back with it, as the database's cascade took it then."""

    async def test_a_role_added_again_is_no_user_s(self, uow_factory: UnitOfWorkFactory) -> None:
        member = await a_user(uow_factory)
        role = CustomRole.create(name="Contacts", rights=[TokenRight.MANAGE_CONTACTS], now=NOW)
        async with uow_factory() as uow:
            await uow.roles.add(role)
            stored = await uow.users.get(member.id)
            stored.roles = frozenset({role.id})
            await uow.users.update(stored)
            await uow.commit()
        async with uow_factory() as uow:
            await uow.roles.remove(role.id)
            await uow.roles.add(role)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.roles.find(role.id) is not None
            assert (await uow.users.get(member.id)).roles == frozenset()

    async def test_a_space_added_again_has_none_of_its_rules(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        owner, space = await owner_with_space(uow_factory)
        rule = space_rule(owner, space.id)
        await _run(uow_factory, lambda uow: uow.rules.add(rule))
        async with uow_factory() as uow:
            await uow.spaces.remove(space.id)
            await uow.spaces.add(space)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.spaces.find(space.id) is not None
            assert await uow.rules.find(rule.id) is None
