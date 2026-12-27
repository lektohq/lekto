"""Fetching mail: a job per mailbox, what each mail brings in by the mailbox's fallback, what is
not fetched twice, and what shows at the mailbox.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services.md`."""

import asyncio
import threading
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lekto.adapters.outbound.memory.mail_records import (
    MemoryMailOriginRepository,
    MemoryMailRecordRepository,
)
from lekto.adapters.outbound.memory.mail_rules import MemoryMailRuleRepository
from lekto.adapters.outbound.memory.mail_server import MemoryMailAccount, MemoryMailSession
from lekto.core.domain import mail_intake as intake_domain
from lekto.core.domain import mail_message
from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import ConflictError, PermissionDeniedError, ValidationError
from lekto.core.domain.events import MailboxFetched
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.ids import DocumentId, DocumentTypeId, SpaceId, new_id
from lekto.core.domain.intake import Decider, Fallback
from lekto.core.domain.jobs import JobStatus
from lekto.core.domain.mail import (
    FetchStart,
    MailAction,
    Mailbox,
    MailboxChanges,
    MailboxStatus,
    MailLogin,
    MailSecurity,
    MailStep,
    StepOutcome,
)
from lekto.core.domain.mail_intake import (
    MailOrigin,
    MailOutcome,
    MailParts,
    MailRecord,
    OriginRole,
)
from lekto.core.domain.mail_rules import (
    MailCondition,
    MailField,
    MailOperator,
    MailRule,
    MailRuleChanges,
)
from lekto.core.domain.mail_traits import FlagColor, Importance, MailMarks
from lekto.core.domain.master_data import DocumentType
from lekto.core.domain.pipeline import Node
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.relations import EvidenceKind
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import Condition, ConditionField, Operator
from lekto.core.domain.spaces import SpaceRole
from lekto.core.domain.users import Role, User
from lekto.core.ports.mail_server import MailInfo
from lekto.core.services import mail_intake as intake_module
from lekto.core.services._channel import LEASE, MAX_PER_RUN
from lekto.core.services._push_queue import PUSH_JOB
from lekto.core.services.mail_intake import FETCH_JOB, MailIntakeService, fetch_key
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.relating import relate
from tests import builders, mails
from tests.builders import drain, incoming
from tests.conditions import all_, any_, cond
from tests.mails import LOGIN
from tests.unit.services.classification_support import read_facts
from tests.unit.services.intake_suite import IntakeSuite
from tests.unit.services.support import World

LATER = timedelta(minutes=1)


async def _setup(
    world: World, *, everything: bool = True, **changes: object
) -> tuple[User, User, Mailbox]:
    admin, person = await world.user(role=Role.ADMIN), await world.user()
    world.mail_server.add_account(LOGIN)
    settings = MailboxChanges(
        fallback=Fallback.EVERYTHING if everything else Fallback.NOTHING,
        fallback_user_id=person.id if everything else None,
        **changes,  # type: ignore[arg-type]
    )
    mailbox = await world.mailboxes.create(
        Actor(admin.id),
        name="Household",
        host=LOGIN.host,
        port=LOGIN.port,
        security=LOGIN.security,
        username=LOGIN.username,
        password=LOGIN.password,
        changes=settings,
    )
    return admin, person, mailbox


async def _another_mailbox(world: World, admin: User, changes: MailboxChanges) -> Mailbox:
    """A mailbox with a login of its own, where the plain mail lies as well."""
    login = MailLogin(
        host="imap.other.test", port=993, security=MailSecurity.TLS, username="x", password="y"
    )
    world.mail_server.add_account(login).deliver(
        "INBOX", mails.plain_mail(), arrived_at=world.clock.now() + LATER
    )
    return await world.mailboxes.create(
        Actor(admin.id),
        name="Other",
        host=login.host,
        port=login.port,
        security=login.security,
        username=login.username,
        password=login.password,
        changes=changes,
    )


async def _letter_type(world: World) -> DocumentType:
    """The type a mailbox gives the documents of the mails themselves."""
    letter = builders.document_type("E-Mail")
    await world.add(letter)
    return letter


def _account(world: World) -> MemoryMailAccount:
    return world.mail_server.servers[(LOGIN.host, LOGIN.port)][LOGIN.username]


def _deliver(
    world: World,
    data: bytes,
    *,
    folder: str = "INBOX",
    seen: bool = False,
    flags: frozenset[str] = frozenset(),
) -> int:
    return _account(world).deliver(
        folder, data, arrived_at=world.clock.now() + LATER, seen=seen, flags=flags
    )


async def _fetch(world: World, service: MailIntakeService) -> None:
    world.clock.advance(2 * LATER)
    await drain(service)


async def _records(world: World, mailbox: Mailbox) -> list[MailRecord]:
    async with world.uow() as uow:
        found = await uow.mail_records.page(mailbox.id, limit=100)
    return sorted(found, key=lambda r: (r.fetched_at, r.uid))


async def _record(world: World, mailbox: Mailbox) -> MailRecord:
    """The record of the only mail of the mailbox."""
    (record,) = await _records(world, mailbox)
    return record


async def _status(world: World, mailbox: Mailbox) -> MailboxStatus:
    async with world.uow() as uow:
        return (await uow.mailboxes.get(mailbox.id)).status


async def test_everything_for_a_person_makes_documents_of_a_mail(world: World) -> None:
    _, person, mailbox = await _setup(world)
    service = world.mail_intake()
    _deliver(world, mails.rich_mail())
    await _fetch(world, service)

    documents = await world.visible(person.id)
    assert len(documents) == 3  # the PDF, the mail's own text, the attached mail
    assert {document.channel for document in documents} == {Channel.MAIL}
    assert sorted(document.media_type for document in documents) == [
        "application/pdf",
        "message/rfc822",
        "message/rfc822",
    ]
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        origins = await uow.mail_origins.of_record(record.id)
        stored = await uow.mailboxes.get(mailbox.id)
    queued = world.jobs_of(FETCH_JOB, status=JobStatus.QUEUED)
    assert (record.outcome, record.documents, record.subject) == (
        MailOutcome.TAKEN,
        3,
        "Ihre Rechnung über 123,45 €",
    )
    assert [(origin.letter, origin.role) for origin in origins] == [
        (0, OriginRole.COVER),
        (0, OriginRole.ATTACHMENT),
        (1, OriginRole.COVER),
    ]
    assert origins[1].filename == "Rechnung 4711.pdf"
    assert origins[0].outer and origins[2].forwarded_by[0].address == "rechnung@stadtwerke.example"
    assert (stored.status.mails, stored.status.documents, stored.status.error) == (1, 3, None)
    assert stored.status.last_success_at is not None
    assert [job.dedup_key for job in queued] == [fetch_key(mailbox.id)]
    assert queued[0].run_at > world.clock.now()

    await _fetch(world, service)  # nothing new
    assert len(await world.visible(person.id)) == 3


async def test_names_and_header_values_from_a_sender_lose_paths_and_control_characters(
    world: World,
) -> None:
    """A sender writes the names of the attachments and the subject as they like: path parts,
    NUL and names longer than a title may be. Every part still comes in,
    under the name an upload would get."""
    _, person, mailbox = await _setup(world)
    _deliver(
        world,
        mails.named_attachments_mail(
            "klein.pdf",
            "x" * 3000 + ".pdf",
            "../../etc/a\x00b\x07.pdf",
            subject="=?utf-8?q?Rechnung=00_1?=",
        ),
    )
    await _fetch(world, world.mail_intake())

    assert len(await world.visible(person.id)) == 4  # three PDFs and the text
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        origins = await uow.mail_origins.of_record(record.id)
    assert (record.outcome, record.documents, record.subject) == (
        MailOutcome.TAKEN,
        4,
        "Rechnung 1",
    )
    # Within a letter the origins come by document id, not in the mail's order.
    names = {origin.filename for origin in origins if origin.role is OriginRole.ATTACHMENT}
    assert names == {"klein.pdf", "x" * 255, "ab.pdf"}


async def test_what_apple_mail_sends_inline_becomes_a_document(world: World) -> None:
    """Apple Mail sends a PDF `inline` with a file name: it is taken as an
    attachment beside the mail's text; the logo the HTML embeds is not."""
    _, person, _ = await _setup(world)
    _deliver(world, mails.apple_mail())
    await _fetch(world, world.mail_intake())
    documents = await world.visible(person.id)
    assert sorted(document.original_filename for document in documents) == [
        "Ein Test mit Anhang.eml",
        "Foto.png",
        "Rechnung.pdf",
    ]


async def test_nothing_without_a_rule(world: World) -> None:
    _, person, mailbox = await _setup(world, everything=False)
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    assert await world.visible(person.id) == []
    record = await _record(world, mailbox)
    assert record.outcome is MailOutcome.NO_RULE


async def test_a_forward_is_unwrapped_and_a_known_attachment_related(world: World) -> None:
    _, person, mailbox = await _setup(world)
    pipeline = world.pipeline()
    existing = await pipeline.receive(Actor(person.id), incoming(mails.PDF), filename="schon.pdf")
    inner = mails.with_attachments("Rechnung", ("r.pdf", mails.PDF))
    outer = mails.forwarding("Fwd: Rechnung", inner)
    _deliver(world, outer)
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        (origin,) = await uow.mail_origins.of_record(record.id)
    assert origin.role is OriginRole.COVER and origin.subject == "Rechnung"
    assert [item.address for item in origin.forwarded_by] == ["ben@example.test"]
    assert origin.related == (existing.id,)
    assert record.documents == 1


async def test_a_mail_attached_deeper_than_five_levels_is_a_document_of_its_own(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Five levels of forwards are unwrapped; the mail attached to the fifth is an attachment of
    its letter. The mail is read and its letter written outside the event loop."""
    _, _, mailbox = await _setup(world)
    reading, writing = mail_message.read_mail, mail_message._bytes
    threads: dict[str, list[int]] = {"read": [], "written": []}

    def read(data: bytes) -> Any:
        threads["read"].append(threading.get_ident())
        return reading(data)

    def write(message: Any) -> bytes:
        threads["written"].append(threading.get_ident())
        return writing(message)

    monkeypatch.setattr(intake_module, "read_mail", read)
    monkeypatch.setattr(mail_message, "_bytes", write)
    _deliver(world, mails.nested_mail(8))
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        origins = await uow.mail_origins.of_record(record.id)
    assert record.documents == 2
    assert sorted(
        (origin.role, origin.subject, len(origin.forwarded_by)) for origin in origins
    ) == [
        (OriginRole.ATTACHMENT, "Weitergeleitet 2", 5),
        (OriginRole.COVER, "Weitergeleitet 2", 5),
    ]
    # Read once; written: the mail attached to the fifth level, and the fifth as its letter.
    assert [len(threads["read"]), len(threads["written"])] == [1, 2]
    assert threading.get_ident() not in threads["read"] + threads["written"]


async def test_a_mail_is_fetched_once_across_mailboxes(world: World) -> None:
    admin, _, first = await _setup(world)
    _deliver(world, mails.plain_mail())
    # The second mailbox's fetch is queued a second later: the first one's runs first, not the
    # one whose id happens to be smaller.
    world.clock.advance(timedelta(seconds=1))
    second = await _another_mailbox(world, admin, MailboxChanges())
    await _fetch(world, world.mail_intake())
    of_first, of_second = await _record(world, first), await _record(world, second)
    # The first mailbox's job was queued first and runs first: it takes the mail, the other
    # mailbox knows its Message-ID then.
    assert (of_first.outcome, of_second.outcome) == (MailOutcome.TAKEN, MailOutcome.KNOWN)


async def test_a_mail_no_rule_took_is_taken_where_one_does(world: World) -> None:
    """Only a mail taken is known by its Message-ID: one no rule took, moved to a folder a rule
    takes from, or in another mailbox, is taken there."""
    admin, person, first = await _setup(world, everything=False)
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    takes = MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id)
    second = await _another_mailbox(world, admin, takes)
    await _fetch(world, world.mail_intake())
    assert [record.outcome for record in await _records(world, first)] == [MailOutcome.NO_RULE]
    assert [record.outcome for record in await _records(world, second)] == [MailOutcome.TAKEN]
    # The same mail again in the first mailbox (moved, its UID new), which takes it now.
    await world.mailboxes.change(Actor(admin.id), first.id, takes)
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    assert [record.outcome for record in await _records(world, first)][-1] is MailOutcome.KNOWN
    assert len(await world.visible(person.id)) == 1


async def test_the_start_of_a_mailbox(world: World) -> None:
    _, person, _ = await _setup(world, start=FetchStart.UNREAD)
    _deliver(world, mails.plain_mail("Gelesen"), seen=True)
    _deliver(world, mails.plain_mail("Neu"))
    await _fetch(world, world.mail_intake())
    documents = await world.visible(person.id)
    assert [document.original_filename for document in documents] == ["Neu.eml"]


async def test_a_mailbox_that_takes_every_mail(world: World) -> None:
    """However old, read or unread, and none a second time."""
    _, person, _ = await _setup(world, start=FetchStart.ALL)
    account = _account(world)
    account.deliver("INBOX", mails.plain_mail("Alt"), arrived_at=datetime(1999, 5, 1, tzinfo=UTC))
    _deliver(world, mails.plain_mail("Gelesen"), seen=True)
    _deliver(world, mails.plain_mail("Neu"))
    service = world.mail_intake()
    for _ in range(2):
        await _fetch(world, service)
        names = {document.original_filename for document in await world.visible(person.id)}
        assert names == {"Alt.eml", "Gelesen.eml", "Neu.eml"}


async def test_a_mail_before_the_setup_is_left(world: World) -> None:
    _, person, _ = await _setup(world)
    account = _account(world)
    account.deliver("INBOX", mails.plain_mail(), arrived_at=world.clock.now() - timedelta(hours=1))
    await _fetch(world, world.mail_intake())
    assert await world.visible(person.id) == []


async def test_mails_before_the_setup_leave_the_room_to_the_new_ones(world: World) -> None:
    """More mails of the day before the setup than a run takes: they are not recorded, so they
    come back every run; they must not fill the run, nor make it repeat at once."""
    _, person, mailbox = await _setup(world)
    account = _account(world)
    earlier = world.clock.now() - timedelta(hours=1)
    for number in range(MAX_PER_RUN + 10):
        account.deliver("INBOX", mails.plain_mail(f"Alt {number}"), arrived_at=earlier)
    _deliver(world, mails.plain_mail("Neu"))
    service = world.mail_intake()
    world.clock.advance(2 * LATER)
    assert await service.run_next_job()
    names = [document.original_filename for document in await world.visible(person.id)]
    assert names == ["Neu.eml"]
    (job,) = world.jobs_of(FETCH_JOB, status=JobStatus.QUEUED)
    assert job.run_at == world.clock.now() + mailbox.interval  # not at once


async def test_a_mail_too_large_is_left_out_and_shows_at_the_mailbox(world: World) -> None:
    _, person, mailbox = await _setup(world)
    _deliver(world, mails.plain_mail("Fotos", "x" * (1024 * 1024 + 10)))
    _deliver(world, mails.plain_mail("Klein"))
    await _fetch(world, world.mail_intake(api_max_upload_size=1))  # limit: 1 MB and a byte
    records = {record.subject: record for record in await _records(world, mailbox)}
    status = await _status(world, mailbox)
    large = records["Fotos"]
    assert large.outcome is MailOutcome.TOO_LARGE
    assert large.reason is not None and large.reason.code is ReasonCode.MAIL_TOO_LARGE
    assert large.reason.params == {"subject": "Fotos", "size": 2, "max": 2}
    # Named by its header lines alone, fetched without the rest.
    assert large.sender == "Stadtwerke Musterstadt <rechnung@stadtwerke.example>"
    assert large.message_id is not None and large.sent_at is not None
    assert status.skipped == large.reason and status.skipped_at is not None
    assert status.error is None  # the fetch itself went well
    names = [document.original_filename for document in await world.visible(person.id)]
    assert names == ["Klein.eml"]


async def test_a_refused_login_shows_at_the_mailbox(world: World) -> None:
    admin, _, mailbox = await _setup(world)
    await world.mailboxes.change(Actor(admin.id), mailbox.id, MailboxChanges(), password="wrong")
    await _fetch(world, world.mail_intake())
    status = await _status(world, mailbox)
    assert status.error is not None
    assert status.error.code is ReasonCode.MAIL_LOGIN_FAILED
    assert status.last_success_at is None and status.last_attempt_at is not None
    # The admins hear of it once: a fetch that fails again tells nobody.
    notices = world.jobs_of(PUSH_JOB)
    assert [(j.payload["user_id"], j.payload["kind"]) for j in notices] == [
        (str(admin.id), "mailbox_failed")
    ]
    world.clock.advance(timedelta(hours=1))
    await _fetch(world, world.mail_intake())
    assert len(world.jobs_of(PUSH_JOB)) == 1


async def test_fetch_now_brings_the_next_fetch_forward(world: World) -> None:
    admin, person, mailbox = await _setup(world)
    service = world.mail_intake()
    await _fetch(world, service)  # the first fetch; the next is due after the interval
    _deliver(world, mails.plain_mail("Später"))
    world.clock.advance(2 * LATER)
    assert await drain(service) == 0
    await service.fetch_now(Actor(admin.id), mailbox.id)
    assert await drain(service) == 1
    names = [document.original_filename for document in await world.visible(person.id)]
    assert names == ["Später.eml"]


async def test_a_mail_a_stopped_run_left_is_recorded_once_with_all_its_documents(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker stops after the first file of a mail: the mail has no record yet, the next run
    takes it again, the file it has is the mail's own, and every document names the mail's one
    record."""
    _, person, mailbox = await _setup(world)
    service = world.mail_intake()
    _deliver(world, mails.rich_mail())
    receive = PipelineService.receive
    calls = 0

    async def stops_at_the_second(self: PipelineService, *args: Any, **kwargs: Any) -> Document:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise asyncio.CancelledError("the worker stopped")
        return await receive(self, *args, **kwargs)

    monkeypatch.setattr(PipelineService, "receive", stops_at_the_second)
    with pytest.raises(asyncio.CancelledError, match="stopped"):
        await _fetch(world, service)
    assert await _records(world, mailbox) == []

    monkeypatch.setattr(PipelineService, "receive", receive)
    world.clock.advance(LEASE)  # the stopped run's job comes again
    await _fetch(world, service)

    documents = await world.visible(person.id)
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        found = [await uow.mail_origins.find(document.id) for document in documents]
    origins = [origin for origin in found if origin is not None]
    assert (record.outcome, record.documents) == (MailOutcome.TAKEN, 3)
    assert len(origins) == 3
    assert {origin.record_id for origin in origins} == {record.id}
    (cover,) = [o for o in origins if o.letter == 0 and o.role is OriginRole.COVER]
    assert cover.related == ()  # the PDF the first run made is the mail's, not one Lekto had


async def test_a_document_comes_with_its_mail_or_not_at_all(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The origin is written in the transaction that creates the document."""
    _, person, _ = await _setup(world)
    service = world.mail_intake()
    _deliver(world, mails.plain_mail("Strom"))

    async def fails(self: MemoryMailOriginRepository, origin: MailOrigin) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(MemoryMailOriginRepository, "add", fails)
    await _fetch(world, service)
    assert await world.visible(person.id) == []


async def test_a_mail_that_cannot_be_read_fails_and_the_next_comes_in(world: World) -> None:
    """Mails attached a hundred and fifty deep make the standard library recurse too deep: that
    mail is recorded as failed, the one after it still comes in."""
    _, person, mailbox = await _setup(world)
    _deliver(world, mails.nested_mail(150))
    _deliver(world, mails.plain_mail("Danach"))
    await _fetch(world, world.mail_intake())
    names = [document.original_filename for document in await world.visible(person.id)]
    assert names == ["Danach.eml"]
    records = await _records(world, mailbox)
    status = await _status(world, mailbox)
    assert sorted(record.outcome for record in records) == sorted(
        [MailOutcome.FAILED, MailOutcome.TAKEN]
    )
    assert status.error is None


async def test_the_documents_of_a_mail_relate_and_stay_related(world: World) -> None:
    _, _, mailbox = await _setup(world)
    _deliver(world, mails.rich_mail())
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        cover, pdf, inner = (
            item.document_id for item in await uow.mail_origins.of_record(record.id)
        )
        made = await relate(uow, await uow.documents.get(cover), world.clock.now(), zone=world.zone)
        await uow.commit()
    assert {frozenset(relation.key) for relation in made.made} == {
        frozenset((cover, pdf)),
        frozenset((cover, inner)),
    }
    assert {relation.evidence_kind for relation in made.made} == {EvidenceKind.MAIL}
    async with world.uow() as uow:
        again = await relate(uow, await uow.documents.get(pdf), world.clock.now(), zone=world.zone)
        await uow.commit()
    assert again.dropped == ()


async def test_an_attachment_counts_its_sender_as_evidence(world: World) -> None:
    admin = await world.user(role=Role.ADMIN)
    domain = Identifier.parse(IdentifierKind.EMAIL_DOMAIN, "stadtwerke.example")
    utility = await world.master_data.create_contact(
        Actor(admin.id), "Stadtwerke", identifiers=[domain]
    )
    _, _, mailbox = await _setup(world)
    _deliver(world, mails.rich_mail())
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    async with world.uow() as uow:
        origins = await uow.mail_origins.of_record(record.id)
        attachment = await uow.documents.get(origins[1].document_id)
    assert origins[1].role is OriginRole.ATTACHMENT
    await world.put_text(attachment, b"Rechnung 4711")
    found = await read_facts(world, attachment)
    identifiers = found.result.output["identifiers"]
    assert isinstance(identifiers, list)
    assert {item["contact_id"] for item in identifiers if isinstance(item, dict)} == {
        str(utility.id)
    }


async def _rule(world: World, admin: User, mailbox: Mailbox, **changes: Any) -> MailRule:
    values: dict[str, Any] = {"name": "Strom"}
    values.update(changes)
    return await world.mail_rules.create(Actor(admin.id), mailbox.id, MailRuleChanges(**values))


async def test_a_rule_on_the_marks_and_importance_of_a_mail(world: World) -> None:
    """Flag, keyword and importance decide; the record, the origin and the mailbox keep them."""
    admin, person, mailbox = await _setup(world, everything=False)
    await _rule(
        world,
        admin,
        mailbox,
        conditions=all_(
            MailCondition(MailField.FLAG, MailOperator.IS, "green"),
            MailCondition(MailField.KEYWORD, MailOperator.CONTAINS, "lekto"),
            all_(MailCondition(MailField.IMPORTANCE, MailOperator.IS, "low"), negate=True),
        ),
        user_id=person.id,
    )
    urgent = mails.plain_mail("Dringend").replace(b"Subject:", b"Importance: high\r\nSubject:", 1)
    green = frozenset({"\\Flagged", "$MailFlagBit0", "$MailFlagBit1", "Lekto"})
    _deliver(world, urgent, flags=green)
    _deliver(world, mails.plain_mail("Blau"), flags=frozenset({"\\Flagged", "$MailFlagBit2"}))
    await _fetch(world, world.mail_intake())

    (document,) = await world.visible(person.id)
    assert document.original_filename == "Dringend.eml"
    records = {record.subject: record for record in await _records(world, mailbox)}
    async with world.uow() as uow:
        origin = await uow.mail_origins.find(document.id)
        stored = await uow.mailboxes.get(mailbox.id)
    taken = records["Dringend"]
    assert (taken.importance, taken.marks) == (
        Importance.HIGH,
        MailMarks(keywords=("Lekto",), flag=FlagColor.GREEN),
    )
    assert records["Blau"].outcome is MailOutcome.NO_RULE
    assert origin is not None and (origin.importance, origin.marks) == (
        taken.importance,
        taken.marks,
    )
    assert (stored.status.keywords, stored.status.own_keywords) == (("Lekto",), True)


async def test_the_steps_on_a_mail_go_in_order_and_a_refused_one_shows(world: World) -> None:
    """Read, flag and keyword before the move, which the mail keeps; a server that stores no
    keywords of Lekto's own refuses the keyword and the flag's colour (Apple Mail's keywords),
    the mailbox says so, and the next steps go on."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    account.add_folders("Erledigt")
    steps = (
        MailStep(MailAction.READ),
        MailStep(MailAction.FLAG, "blue"),
        MailStep(MailAction.ADD_KEYWORD, "Lekto"),
        MailStep(MailAction.MOVE, "Erledigt"),
    )
    await _rule(world, admin, mailbox, user_id=person.id, after=steps)
    account.own_keywords = False
    _deliver(world, mails.plain_mail("Zweite"))
    await _fetch(world, world.mail_intake())
    (moved,) = account.boxes["Erledigt"].mails  # moved all the same, with its marks
    assert account.boxes["INBOX"].mails == []
    assert moved.seen and moved.flags == {"\\Flagged"}  # its colour is a keyword too
    status = await _status(world, mailbox)
    failed = status.step_failed
    assert failed is not None and failed.code is ReasonCode.MAIL_STEP_FAILED
    assert (failed.params["step"], failed.params["subject"]) == ("mail_step:add_keyword", "Zweite")
    assert status.step_failed_at is not None


def _stops_once(monkeypatch: pytest.MonkeyPatch, name: str, *, after: bool = False) -> None:
    """The worker stops at the session's step `name` once: before it, or after it was done."""
    done = getattr(MemoryMailSession, name)
    calls = 0

    async def stops(self: MemoryMailSession, *args: Any, **kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 1 and after:
            await done(self, *args, **kwargs)
        if calls == 1:
            raise asyncio.CancelledError("the worker stopped")
        await done(self, *args, **kwargs)

    monkeypatch.setattr(MemoryMailSession, name, stops)


async def _again(world: World, service: MailIntakeService) -> None:
    """The next fetch, once the stopped run's job comes again."""
    world.clock.advance(LEASE)
    await _fetch(world, service)


async def test_the_next_fetch_runs_the_steps_a_stopped_one_left(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker stops after keeping the mail's record, before its steps on the server: the
    record keeps them due, the next fetch runs them and takes the mail only once."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    account.add_folders("Erledigt")
    steps = (MailStep(MailAction.READ), MailStep(MailAction.MOVE, "Erledigt"))
    await _rule(world, admin, mailbox, user_id=person.id, after=steps)
    _deliver(world, mails.plain_mail("Strom"))
    service = world.mail_intake()
    _stops_once(monkeypatch, "mark")
    with pytest.raises(asyncio.CancelledError, match="stopped"):
        await _fetch(world, service)
    record = await _record(world, mailbox)
    assert (record.outcome, record.steps, record.steps_due) == (MailOutcome.TAKEN, (), steps)

    await _again(world, service)
    (moved,) = account.boxes["Erledigt"].mails
    assert moved.seen and account.boxes["INBOX"].mails == []
    record = await _record(world, mailbox)
    assert record.steps == tuple(StepOutcome(step) for step in steps)
    assert record.steps_due == ()
    assert len(await world.visible(person.id)) == 1


async def test_steps_left_due_count_as_done_when_the_mail_went_with_the_last(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker stops right after moving the mail: it is gone from its folder at the next
    fetch, its last step moved it, so all its steps count as done."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    account.add_folders("Erledigt")
    steps = (MailStep(MailAction.READ), MailStep(MailAction.MOVE, "Erledigt"))
    await _rule(world, admin, mailbox, user_id=person.id, after=steps)
    _deliver(world, mails.plain_mail("Strom"))
    service = world.mail_intake()
    _stops_once(monkeypatch, "move", after=True)
    with pytest.raises(asyncio.CancelledError, match="stopped"):
        await _fetch(world, service)
    assert len(account.boxes["Erledigt"].mails) == 1

    await _again(world, service)
    record = await _record(world, mailbox)
    status = await _status(world, mailbox)
    assert record.steps == tuple(StepOutcome(step) for step in steps)
    assert record.steps_due == ()
    assert status.step_failed is None


async def test_steps_left_due_fail_when_the_mail_is_gone_otherwise(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mail the person deleted before the next fetch: its steps could not run, and the
    mailbox says so."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    steps = (MailStep(MailAction.READ), MailStep(MailAction.FLAG, "blue"))
    await _rule(world, admin, mailbox, user_id=person.id, after=steps)
    _deliver(world, mails.plain_mail("Strom"))
    service = world.mail_intake()
    _stops_once(monkeypatch, "mark")
    with pytest.raises(asyncio.CancelledError, match="stopped"):
        await _fetch(world, service)
    account.boxes["INBOX"].mails = []  # deleted by the person

    await _again(world, service)
    record = await _record(world, mailbox)
    status = await _status(world, mailbox)
    assert [step.step for step in record.steps] == list(steps)
    assert {step.failed.code for step in record.steps if step.failed} == {ReasonCode.MAIL_STEP_GONE}
    assert len([step for step in record.steps if step.failed]) == 2
    assert record.steps_due == ()
    failed = status.step_failed
    assert failed is not None and failed.code is ReasonCode.MAIL_STEP_FAILED
    assert failed.params["subject"] == "Strom"


async def test_a_waiting_mail_a_rule_takes_keeps_its_outcome_and_steps_due(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rule switched on later takes a waiting mail, and the worker stops before its steps:
    the record says it was taken, with the steps due, and the next fetch runs them."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    _deliver(world, mails.plain_mail("Ihre Rechnung"))
    service = world.mail_intake()
    await _fetch(world, service)
    rule = await _rule(
        world, admin, mailbox, user_id=person.id, after=(MailStep(MailAction.READ),), enabled=False
    )
    world.clock.advance(LATER)
    await world.mail_rules.change(Actor(admin.id), rule.id, MailRuleChanges(enabled=True))
    _stops_once(monkeypatch, "mark")
    with pytest.raises(asyncio.CancelledError, match="stopped"):
        await drain(service)
    record = await _record(world, mailbox)
    assert (record.outcome, record.documents) == (MailOutcome.TAKEN, 1)
    assert record.steps_due == (MailStep(MailAction.READ),)

    await _again(world, service)
    (mail,) = account.boxes["INBOX"].mails
    record = await _record(world, mailbox)
    assert mail.seen and record.steps == (StepOutcome(MailStep(MailAction.READ)),)
    assert record.steps_due == ()


async def test_a_rule_switched_on_later_takes_the_mails_no_rule_took(world: World) -> None:
    """Mails no rule took wait; a rule switched on afterwards takes those it
    matches at the next fetch, which switching it on brings forward. A mail gone from its folder
    no longer waits; the fallback never takes a waiting mail."""
    admin, person, mailbox = await _setup(world, everything=False)
    account = _account(world)
    _deliver(world, mails.plain_mail("Ihre Rechnung"))
    _deliver(world, mails.plain_mail("Unser Newsletter"))
    gone = _deliver(world, mails.plain_mail("Rechnung, gelöscht"))
    await _fetch(world, world.mail_intake())
    async with world.uow() as uow:
        assert len(await uow.mail_records.waiting(mailbox.id)) == 3
    inbox = account.boxes["INBOX"]
    inbox.mails = [mail for mail in inbox.mails if mail.uid != gone]  # deleted by the person

    rule = await _rule(
        world,
        admin,
        mailbox,
        conditions=all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Rechnung")),
        user_id=person.id,
        after=(MailStep(MailAction.READ),),
        enabled=False,
    )
    world.clock.advance(LATER)
    await world.mail_rules.change(Actor(admin.id), rule.id, MailRuleChanges(enabled=True))
    await drain(world.mail_intake())  # switching it on brought the fetch forward to now
    fetched = [event for event in world.events() if isinstance(event, MailboxFetched)]
    assert [(e.mailbox_id, e.mails, e.later) for e in fetched[-1:]] == [(mailbox.id, 0, 1)]

    (document,) = await world.visible(person.id)
    assert document.original_filename == "Ihre Rechnung.eml"
    records = {record.subject: record for record in await _records(world, mailbox)}
    async with world.uow() as uow:
        origin = await uow.mail_origins.find(document.id)
    taken = records["Ihre Rechnung"]
    assert (taken.outcome, taken.rule, taken.rule_id, taken.documents) == (
        MailOutcome.TAKEN,
        "Strom",
        rule.id,
        1,
    )
    assert taken.later and [item.step.action for item in taken.steps] == [MailAction.READ]
    assert origin is not None and origin.rule == "Strom"
    assert next(mail for mail in inbox.mails if mail.uid == taken.uid).seen
    assert records["Rechnung, gelöscht"].gone_at is not None
    assert records["Unser Newsletter"].waiting

    await world.mailboxes.change(
        Actor(admin.id),
        mailbox.id,
        MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
    )
    intake = world.mail_intake()
    await intake.fetch_now(Actor(admin.id), mailbox.id)
    await drain(intake)
    assert len(await world.visible(person.id)) == 1  # not the fallback's
    async with world.uow() as uow:
        assert [r.subject for r in await uow.mail_records.waiting(mailbox.id)] == [
            "Unser Newsletter"
        ]


async def test_a_mailbox_nothing_decides_for_holds_while_a_rule_can_take_its_mails(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new mailbox is fetched before it can have a rule. It reads no more mails than wait for
    one with what their heads said, says so, and reads on when a rule is switched on: the rule
    takes every mail, though the cleanup runs after each fetch."""
    kept, per_run, delivered = 3, 2, 8
    for module in (intake_domain, intake_module):
        monkeypatch.setattr(module, "KEPT_RECORDS", kept)
    monkeypatch.setattr(intake_module, "MAX_PER_RUN", per_run)

    async def clean_up() -> int:
        async with world.uow() as uow:
            forgotten = await uow.mail_records.forget_beyond(
                mailbox.id, keep=kept, now=world.clock.now()
            )
            await uow.commit()
        return forgotten

    admin, person, mailbox = await _setup(world, everything=False, start=FetchStart.ALL)
    for number in range(delivered):
        _deliver(world, mails.plain_mail(f"Rechnung {number}"))
    service = world.mail_intake()
    for _ in range(2):  # the second finds nothing changed
        await _fetch(world, service)
        assert len(await _records(world, mailbox)) == kept
        assert (await _status(world, mailbox)).held
        (job,) = world.jobs_of(FETCH_JOB, status=JobStatus.QUEUED)
        assert job.run_at == world.clock.now() + mailbox.interval  # not at once
        assert await clean_up() == 0
        world.clock.advance(mailbox.interval)

    await _rule(world, admin, mailbox, user_id=person.id)
    while await service.run_next_job():
        await clean_up()
    assert not (await _status(world, mailbox)).held
    names = {document.original_filename for document in await world.visible(person.id)}
    assert names == {f"Rechnung {number}.eml" for number in range(delivered)}


async def test_the_waiting_mails_of_every_folder_come_before_new_ones(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """New mails of the first folder would push the waiting ones of the second out of what the
    records keep before their turn comes."""
    kept = 3
    for module in (intake_domain, intake_module):
        monkeypatch.setattr(module, "KEPT_RECORDS", kept)
    monkeypatch.setattr(intake_module, "MAX_PER_RUN", 2)
    admin, person, mailbox = await _setup(
        world, everything=False, start=FetchStart.ALL, folders=("INBOX", "Belege")
    )
    service = world.mail_intake()
    names = set()
    for folder in ("Belege", "INBOX"):
        for number in range(kept):
            _deliver(world, mails.plain_mail(f"{folder} {number}"), folder=folder)
            names.add(f"{folder} {number}.eml")
        await _fetch(world, service)  # with those of INBOX the mailbox holds already
        world.clock.advance(mailbox.interval)
    assert {record.folder for record in await _records(world, mailbox)} == {"Belege"}

    await _rule(world, admin, mailbox, user_id=person.id)
    while await service.run_next_job():
        async with world.uow() as uow:
            await uow.mail_records.forget_beyond(mailbox.id, keep=kept, now=world.clock.now())
            await uow.commit()
    assert {document.original_filename for document in await world.visible(person.id)} == names


async def test_a_mailbox_holds_only_for_mails_that_wait(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fallback decides for every mail: none waits, and the mailbox reads on. Without it, the
    mails it took before take no room from those that wait."""
    for module in (intake_domain, intake_module):
        monkeypatch.setattr(module, "KEPT_RECORDS", 2)
    admin, person, mailbox = await _setup(world)
    service = world.mail_intake()
    for number in range(3):
        _deliver(world, mails.plain_mail(f"Erste {number}"))
    await _fetch(world, service)
    assert len(await world.visible(person.id)) == 3
    assert not (await _status(world, mailbox)).held

    await world.mailboxes.change(
        Actor(admin.id), mailbox.id, MailboxChanges(fallback=Fallback.NOTHING)
    )
    for number, held in ((0, False), (1, False), (2, True)):
        _deliver(world, mails.plain_mail(f"Zweite {number}"))
        world.clock.advance(mailbox.interval)
        await _fetch(world, service)
        assert (await _status(world, mailbox)).held is held
    waiting = [record.subject for record in await _records(world, mailbox) if record.waiting]
    assert waiting == ["Zweite 0", "Zweite 1"]


async def test_a_waiting_mail_goes_on_waiting_when_its_rule_is_paused_at_the_fetch(
    world: World,
) -> None:
    """A rule that matches a waiting mail and cannot take it (its person gone) is paused at the
    fetch; the mail goes on waiting, and the fallback does not take it."""
    admin, person, mailbox = await _setup(world, everything=False)
    other = await world.user()
    _deliver(world, mails.plain_mail("Ihre Rechnung"))
    await _fetch(world, world.mail_intake())
    rule = await _rule(world, admin, mailbox, user_id=person.id)
    await world.mailboxes.change(
        Actor(admin.id),
        mailbox.id,
        MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=other.id),
    )
    await world.set_active(person, False)  # gone without the rule being paused at once

    await drain(world.mail_intake())  # the rule switched on brought the fetch forward

    assert await world.visible(other.id) == []
    async with world.uow() as uow:
        assert [r.subject for r in await uow.mail_records.waiting(mailbox.id)] == ["Ihre Rechnung"]
        paused = await uow.mail_rules.get(rule.id)
    assert paused.enabled is False
    assert paused.disabled_reason is not None
    assert paused.disabled_reason.code is ReasonCode.MAIL_RULE_PERSON_GONE


async def test_the_dry_run_names_the_mails_waiting_for_a_rule(world: World) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    _deliver(world, mails.plain_mail("Ihre Rechnung"))
    await _fetch(world, world.mail_intake())
    draft = MailRuleChanges(
        name="Rechnungen",
        conditions=all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Rechnung")),
        user_id=person.id,
    )
    (item,) = await world.mail_rules.dry_run(Actor(admin.id), mailbox.id, draft)
    assert (item.waiting, item.decider, item.matches) == (True, Decider.RULE, True)


async def test_the_first_matching_rule_takes_a_mail(world: World) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    household = await world.spaces.create(
        Actor(admin.id), "Haushalt", members={person.id: SpaceRole.EDIT}
    )
    letter = await _letter_type(world)
    await _rule(
        world,
        admin,
        mailbox,
        name="Newsletter",
        priority=2,
        conditions=all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Newsletter")),
        parts=MailParts.NOTHING,
        after=(MailStep(MailAction.TRASH),),
    )
    await _rule(
        world,
        admin,
        mailbox,
        priority=1,
        conditions=all_(
            MailCondition(MailField.SENDER, MailOperator.ENDS_WITH, "@stadtwerke.example")
        ),
        user_id=person.id,
        space_id=household.id,
        text_type_id=letter.id,
        after=(MailStep(MailAction.READ),),
    )
    account = _account(world)
    account.add_folders("Trash")
    _deliver(world, mails.plain_mail("Unser Newsletter"))
    _deliver(world, mails.plain_mail("Ihre Rechnung"))
    await _fetch(world, world.mail_intake())

    (document,) = await world.visible(person.id)
    assert (document.original_filename, document.space_id) == ("Ihre Rechnung.eml", household.id)
    records = await _records(world, mailbox)
    async with world.uow() as uow:
        origin = await uow.mail_origins.find(document.id)
    assert [(record.outcome, record.rule) for record in records] == [
        (MailOutcome.NOTHING, "Newsletter"),
        (MailOutcome.TAKEN, "Strom"),
    ]
    assert origin is not None and (origin.rule, origin.body_type_id) == ("Strom", letter.id)
    assert [mail.seen for mail in account.boxes["INBOX"].mails] == [True]  # read; the other gone
    assert len(account.boxes["Trash"].mails) == 1


async def test_a_rule_whose_person_is_gone_pauses_and_the_fallback_takes(world: World) -> None:
    admin, person, mailbox = await _setup(world)
    other = await world.user()
    rule = await _rule(world, admin, mailbox, user_id=other.id)
    await world.users.update(Actor(admin.id), other.id, active=False)
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    async with world.uow() as uow:
        stored = await uow.mail_rules.get(rule.id)
    assert not stored.enabled
    assert stored.disabled_reason is not None
    assert stored.disabled_reason.code is ReasonCode.MAIL_RULE_PERSON_GONE
    assert len(await world.visible(person.id)) == 1  # by the fallback


async def test_only_admins_set_up_mail_rules_that_fit(world: World) -> None:
    admin, person, mailbox = await _setup(world)
    user = await world.user()
    with pytest.raises(PermissionDeniedError):
        await world.mail_rules.list_rules(Actor(user.id))
    with pytest.raises(PermissionDeniedError):
        await _rule(world, user, mailbox, user_id=person.id)
    stranger = await world.spaces.create(Actor(admin.id), "Fremd")
    with pytest.raises(ValidationError):
        await _rule(world, admin, mailbox, user_id=person.id, space_id=stranger.id)
    with pytest.raises(ValidationError):
        await _rule(world, admin, mailbox, user_id=person.id, text_type_id=DocumentTypeId(new_id()))
    made = await _rule(world, admin, mailbox, user_id=person.id)
    changed = await world.mail_rules.change(Actor(admin.id), made.id, MailRuleChanges(priority=7))
    assert changed.priority == 7
    assert [item.id for item in await world.mail_rules.list_rules(Actor(admin.id))] == [made.id]
    await world.mail_rules.delete(Actor(admin.id), made.id)
    assert await world.mail_rules.list_rules(Actor(admin.id)) == []


async def test_the_mail_text_gets_the_type_of_its_rule(world: World) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    letter = await _letter_type(world)
    await _rule(world, admin, mailbox, user_id=person.id, text_type_id=letter.id)
    pipeline = world.pipeline(keep={Node.APPLY_RULES})
    _deliver(world, mails.rich_mail())
    await _fetch(world, world.mail_intake())
    await world.drain(pipeline)
    documents = {document.media_type: document for document in await world.visible(person.id)}
    assert documents["message/rfc822"].document_type_id == letter.id
    assert documents["application/pdf"].document_type_id is None  # an attachment: not the text


async def test_a_dry_run_over_the_latest_mails(world: World) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    other = await _rule(
        world,
        admin,
        mailbox,
        name="Newsletter",
        priority=3,
        conditions=all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Newsletter")),
        parts=MailParts.NOTHING,
    )
    _deliver(world, mails.plain_mail("Unser Newsletter"))
    _deliver(world, mails.rich_mail())
    _deliver(world, mails.plain_mail("Etwas anderes"))
    await _fetch(world, world.mail_intake())
    draft = MailRuleChanges(
        name="Mit Anhängen",
        priority=2,
        conditions=all_(MailCondition(MailField.ATTACHMENTS, MailOperator.PRESENT)),
        user_id=person.id,
    )
    found = await world.mail_rules.dry_run(Actor(admin.id), mailbox.id, draft)
    by_subject = {item.record.subject: item for item in found}
    assert len(found) == 3
    newsletter = by_subject["Unser Newsletter"]
    assert (newsletter.decider, newsletter.rule, newsletter.rule_id) == (
        Decider.OTHER,
        "Newsletter",
        other.id,
    )
    rich = by_subject["Ihre Rechnung über 123,45 €"]
    assert (rich.matches, rich.decider) == (True, Decider.RULE)
    assert rich.record.attachments == ("Rechnung 4711.pdf",)
    assert by_subject["Etwas anderes"].decider is Decider.NOTHING
    # Editing the stored rule: the draft stands in its place.
    edited = await world.mail_rules.dry_run(
        Actor(admin.id), mailbox.id, replace(draft, priority=0), rule=other.id
    )
    assert {item.decider for item in edited} == {Decider.RULE, Decider.NOTHING}
    with pytest.raises(PermissionDeniedError):
        await world.mail_rules.dry_run(Actor(person.id), mailbox.id, draft)


async def test_a_folder_whose_uidvalidity_changed_is_read_again_without_doubles(
    world: World,
) -> None:
    _, person, mailbox = await _setup(world)
    _deliver(world, mails.plain_mail())
    service = world.mail_intake()
    await _fetch(world, service)
    account = _account(world)
    account.boxes["INBOX"].uidvalidity = 99  # the server renumbered the folder
    world.clock.advance(mailbox.interval)
    await _fetch(world, service)
    records = await _records(world, mailbox)
    assert [(record.uidvalidity, record.outcome) for record in records] == [
        (1, MailOutcome.TAKEN),
        (99, MailOutcome.KNOWN),  # the same Message-ID: fetched, not taken again
    ]
    assert len(await world.visible(person.id)) == 1


async def test_an_unreadable_mail_is_recorded_as_failed_and_the_fetch_goes_on(
    world: World,
) -> None:
    _, person, mailbox = await _setup(world)
    _deliver(world, b"no header lines at all\r\n")
    _deliver(world, mails.plain_mail("Gut"))
    await _fetch(world, world.mail_intake())
    records = await _records(world, mailbox)
    assert [record.outcome for record in records] == [MailOutcome.FAILED, MailOutcome.TAKEN]
    assert records[0].reason is not None and records[0].reason.code is ReasonCode.FILE_DAMAGED
    assert [d.original_filename for d in await world.visible(person.id)] == ["Gut.eml"]
    status = await _status(world, mailbox)
    assert (status.mails, status.documents, status.error) == (2, 1, None)


async def test_a_mail_gone_between_the_search_and_the_fetch_is_not_counted(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, person, mailbox = await _setup(world)
    _deliver(world, mails.plain_mail())

    async def gone(self: MemoryMailSession, folder: str, uid: int) -> bytes | None:
        return None

    monkeypatch.setattr(MemoryMailSession, "fetch", gone)
    await _fetch(world, world.mail_intake())
    assert await _records(world, mailbox) == []  # looked at next time, if it comes back
    assert await world.visible(person.id) == []
    assert (await _status(world, mailbox)).mails == 0


async def test_a_mail_that_cannot_be_taken_is_recorded_as_failed_with_its_rule(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    await _rule(world, admin, mailbox, user_id=person.id)
    _deliver(world, mails.plain_mail())

    async def refuse(self: PipelineService, *args: object, **kwargs: object) -> None:
        raise ValidationError("the store is full")

    monkeypatch.setattr(PipelineService, "receive", refuse)
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    assert (record.outcome, record.rule, record.documents) == (MailOutcome.FAILED, "Strom", 0)
    assert record.reason is not None and "full" in record.reason.text
    assert (await _status(world, mailbox)).error is None  # the fetch itself went well


async def test_a_type_a_mailbox_files_mail_texts_as_stays(world: World) -> None:
    """The mailbox's type for the mail text is a use like a field's: deleting the type is
    refused, not left to the database's foreign key."""
    letter = await _letter_type(world)
    admin, _, _ = await _setup(world, body_type_id=letter.id)
    with pytest.raises(ConflictError) as raised:
        await world.master_data.delete_document_type(Actor(admin.id), letter.id)
    assert raised.value.reason == because(ReasonCode.IN_USE, name="E-Mail")


async def test_a_rule_whose_space_or_type_is_gone_pauses_with_the_reason(world: World) -> None:
    admin, person, mailbox = await _setup(world)
    household = await world.spaces.create(
        Actor(admin.id), "Haushalt", members={person.id: SpaceRole.EDIT, admin.id: SpaceRole.EDIT}
    )
    letter = await _letter_type(world)
    spaced = await _rule(
        world, admin, mailbox, name="Space", priority=2, user_id=person.id, space_id=household.id
    )
    typed = await _rule(
        world, admin, mailbox, name="Typ", priority=1, user_id=person.id, text_type_id=letter.id
    )
    await world.spaces.remove_member(Actor(admin.id), household.id, person.id)
    await world.master_data.delete_document_type(Actor(admin.id), letter.id)
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    async with world.uow() as uow:
        reasons = {
            rule.name: rule.disabled_reason.code if rule.disabled_reason else None
            for rule in await uow.mail_rules.of_mailbox(mailbox.id)
        }
    assert reasons == {
        spaced.name: ReasonCode.MAIL_RULE_SPACE_UNREACHABLE,
        typed.name: ReasonCode.MAIL_RULE_TYPE_GONE,
    }
    record = await _record(world, mailbox)
    assert (record.outcome, record.rule) == (MailOutcome.TAKEN, None)  # by the fallback


async def test_deleting_the_type_a_rule_names_pauses_it_at_once(world: World) -> None:
    """Without a mail coming: a deleted type pauses the mail rules that name it in the same
    transaction."""
    admin, person, mailbox = await _setup(world)
    letter = await _letter_type(world)
    await _rule(world, admin, mailbox, name="Typ", user_id=person.id, text_type_id=letter.id)
    await _rule(world, admin, mailbox, name="Bleibt", user_id=person.id)
    await world.master_data.delete_document_type(Actor(admin.id), letter.id)
    async with world.uow() as uow:
        reasons = {
            rule.name: (rule.enabled, rule.disabled_reason and rule.disabled_reason.code)
            for rule in await uow.mail_rules.of_mailbox(mailbox.id)
        }
    assert reasons == {
        "Typ": (False, ReasonCode.MAIL_RULE_TYPE_GONE),
        "Bleibt": (True, None),
    }


async def test_a_password_that_cannot_be_read_shows_at_the_mailbox(world: World) -> None:
    _, _, mailbox = await _setup(world)
    async with world.uow() as uow:
        stored = await uow.mailboxes.get(mailbox.id)
        stored.set_password(b"written with another key", now=world.clock.now())
        await uow.mailboxes.update(stored)
        await uow.commit()
    await _fetch(world, world.mail_intake())
    status = await _status(world, mailbox)
    assert status.error is not None and status.error.code is ReasonCode.MAIL_PASSWORD_UNREADABLE


async def test_a_mailbox_that_starts_from_a_day(world: World) -> None:
    _, person, _ = await _setup(
        world, start=FetchStart.SINCE_DATE, since=world.clock.now().date() - timedelta(days=7)
    )
    account = _account(world)
    account.deliver(
        "INBOX", mails.plain_mail("Alt"), arrived_at=world.clock.now() - timedelta(days=8)
    )
    account.deliver(
        "INBOX", mails.plain_mail("Neuer"), arrived_at=world.clock.now() - timedelta(days=6)
    )
    await _fetch(world, world.mail_intake())
    names = [d.original_filename for d in await world.visible(person.id)]
    assert names == ["Neuer.eml"]


@pytest.mark.parametrize(
    ("zone", "server"),
    [
        ("Europe/Berlin", 1),
        ("Europe/Berlin", 0),
        ("Europe/Berlin", -5),
        ("Europe/Berlin", 14),  # a server ahead: there the evening before is the day already
        ("Pacific/Kiritimati", -12),  # the day begins two days before it does there
    ],
)
async def test_the_day_a_mailbox_starts_from_counts_in_the_zone_of_tz(
    world: World, zone: str, server: int
) -> None:
    """Not in the server's, by which it searches: the first mails of the day are fetched, the
    last of the day before are not."""
    world.clock.set(datetime(2026, 12, 7, 12, tzinfo=UTC))
    _, person, _ = await _setup(world, start=FetchStart.SINCE_DATE, since=date(2026, 12, 1))
    there = ZoneInfo(zone)
    account = _account(world)
    begins = datetime(2026, 12, 1, tzinfo=there).astimezone(timezone(timedelta(hours=server)))
    for name, minutes in (("Vorabend", -1), ("Nacht", 0), ("Mittag", 720)):
        arrived = begins + timedelta(minutes=minutes)
        account.deliver("INBOX", mails.plain_mail(name), arrived_at=arrived)
    await _fetch(world, world.mail_intake(zone=there))
    names = {document.original_filename for document in await world.visible(person.id)}
    assert names == {"Nacht.eml", "Mittag.eml"}


@pytest.mark.parametrize("since", [date.min, date(1, 1, 2), date(1, 1, 3)])
async def test_a_mailbox_may_start_from_the_first_day_there_is(world: World, since: date) -> None:
    """As one may write "from the beginning"."""
    _, person, _ = await _setup(world, start=FetchStart.SINCE_DATE, since=since)
    account = _account(world)
    account.deliver("INBOX", mails.plain_mail("Alt"), arrived_at=datetime(1999, 5, 1, tzinfo=UTC))
    await _fetch(world, world.mail_intake())
    assert [d.original_filename for d in await world.visible(person.id)] == ["Alt.eml"]


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many mails each question to the server named."""
    asked: list[int] = []
    ask = MemoryMailSession.info

    async def info(self: MemoryMailSession, folder: str, uids: Sequence[int]) -> list[MailInfo]:
        asked.append(len(uids))
        return await ask(self, folder, uids)

    monkeypatch.setattr(MemoryMailSession, "info", info)
    return asked


async def test_the_server_is_asked_about_as_many_mails_as_a_run_takes(
    world: World, asked: list[int]
) -> None:
    """Also from a day long ago: a command that names many thousand mails is longer than a server
    has to take."""
    _, person, _ = await _setup(world, start=FetchStart.SINCE_DATE, since=date(2020, 1, 1))
    for number in range(3 * MAX_PER_RUN):
        _deliver(world, mails.plain_mail(f"Mail {number}"))
    service = world.mail_intake()
    world.clock.advance(2 * LATER)
    assert await service.run_next_job()
    assert len(await world.visible(person.id)) == MAX_PER_RUN
    assert asked == [MAX_PER_RUN] * 2  # the second tells that there is more
    await drain(service)
    assert len(await world.visible(person.id)) == 3 * MAX_PER_RUN


async def test_the_server_is_asked_about_waiting_mails_and_steps_due_in_the_same_pieces(
    world: World, asked: list[int]
) -> None:
    admin, person, mailbox = await _setup(world, everything=False)
    for number in range(MAX_PER_RUN + 10):
        _deliver(world, mails.plain_mail(f"Mail {number}"))
    await _fetch(world, world.mail_intake())
    asked.clear()
    async with world.uow() as uow:
        waiting = await uow.mail_records.waiting(mailbox.id)
        for record in waiting:
            await uow.mail_records.settle(replace(record, steps_due=(MailStep(MailAction.READ),)))
        await uow.commit()
    assert len(waiting) == MAX_PER_RUN + 10
    other = all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Rechnung"))
    await _rule(world, admin, mailbox, conditions=other, user_id=person.id)
    await _fetch(world, world.mail_intake())
    assert asked == [MAX_PER_RUN, 10] * 2  # the steps due, then the waiting mails


async def test_a_run_takes_its_mails_from_all_folders_together(world: World) -> None:
    _, person, _ = await _setup(world, folders=("INBOX", "Belege"))
    for folder in ("INBOX", "Belege"):
        for number in range(MAX_PER_RUN - 10):
            _deliver(world, mails.plain_mail(f"{folder} {number}"), folder=folder)
    service = world.mail_intake()
    world.clock.advance(2 * LATER)
    assert await service.run_next_job()
    assert len(await world.visible(person.id)) == MAX_PER_RUN
    await drain(service)
    assert len(await world.visible(person.id)) == 2 * (MAX_PER_RUN - 10)


async def test_a_mail_after_the_setup_is_fetched_from_a_server_in_another_zone(
    world: World,
) -> None:
    """Set up just after midnight by UTC: on a server five hours behind it is still the day
    before, by which it searches. What came before the setup stays out."""
    world.clock.set(datetime(2026, 10, 6, 0, 10, tzinfo=UTC))
    _, person, _ = await _setup(world)
    account = _account(world)
    server = timezone(timedelta(hours=-5))
    for name, minutes in (("Davor", -1), ("Danach", 1)):
        at = (world.clock.now() + timedelta(minutes=minutes)).astimezone(server)
        assert at.date() == date(2026, 10, 5)
        account.deliver("INBOX", mails.plain_mail(name), arrived_at=at)
    await _fetch(world, world.mail_intake())
    assert [d.original_filename for d in await world.visible(person.id)] == ["Danach.eml"]


async def test_a_missing_folder_ends_the_fetch_after_the_others(world: World) -> None:
    _, person, mailbox = await _setup(world, folders=("INBOX", "Nirgends"))
    _deliver(world, mails.plain_mail())
    await _fetch(world, world.mail_intake())
    assert len(await world.visible(person.id)) == 1  # INBOX came first
    status = await _status(world, mailbox)
    assert status.error is not None and status.error.code is ReasonCode.MAIL_FOLDER_MISSING
    assert status.error.params == {"folder": "Nirgends"}
    assert (status.mails, status.last_success_at) == (1, None)


async def test_attachments_beyond_the_limit_are_left_and_noted_at_the_record(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The others are named in the head of the cover letter; the record says how many. A limit
    of two stands in for the hundred."""
    monkeypatch.setattr(intake_domain, "MAX_ATTACHMENTS", 2)
    _, person, mailbox = await _setup(world)
    files = [(f"{number}.pdf", mails.PDF + bytes([number])) for number in range(1, 5)]
    _deliver(world, mails.with_attachments("Unterlagen", *files))
    await _fetch(world, world.mail_intake())
    names = sorted(d.original_filename for d in await world.visible(person.id))
    assert names == ["1.pdf", "2.pdf", "Unterlagen.eml"]
    record = await _record(world, mailbox)
    assert (record.outcome, record.documents) == (MailOutcome.TAKEN, 3)
    assert record.reason == because(ReasonCode.MAIL_ATTACHMENTS_LEFT, count=2, max=2)


async def test_a_mail_within_the_limit_has_no_note(world: World) -> None:
    _, _, mailbox = await _setup(world)
    _deliver(world, mails.rich_mail())
    await _fetch(world, world.mail_intake())
    record = await _record(world, mailbox)
    assert record.outcome is MailOutcome.TAKEN and record.reason is None


async def test_an_attachment_larger_than_an_upload_is_left_out(world: World) -> None:
    """The mail itself fits (`mail_limit` leaves room for its head); the attachment does not."""
    _, person, mailbox = await _setup(world)
    large = ("Gross.pdf", mails.PDF + b"x" * 3000)
    _deliver(world, mails.with_attachments("Fotos", large))
    await _fetch(world, world.mail_intake(api_max_upload_size=2000))
    names = [d.original_filename for d in await world.visible(person.id)]
    assert names == ["Fotos.eml"]  # the text, without the attachment
    record = await _record(world, mailbox)
    assert (record.outcome, record.documents) == (MailOutcome.TAKEN, 1)


class TestMailIntake(IntakeSuite):
    kind = FETCH_JOB
    origin_repository = MemoryMailOriginRepository
    rule_repository = MemoryMailRuleRepository
    record_repository = MemoryMailRecordRepository
    fallback_takes_waiting = False
    run_failed = ReasonCode.MAIL_FETCH_FAILED
    space_unreachable = ReasonCode.MAIL_RULE_SPACE_UNREACHABLE
    person_gone = ReasonCode.MAIL_RULE_PERSON_GONE

    async def setup(self, world: World, *, everything: bool = True) -> tuple[User, User, Any]:
        return await _setup(world, everything=everything)

    async def another(self, world: World, admin: User, *, enabled: bool) -> Any:
        return await world.mailboxes.create(
            Actor(admin.id),
            name="Pausiert",
            host=LOGIN.host,
            port=LOGIN.port,
            security=LOGIN.security,
            username="other",
            password="x",
            changes=MailboxChanges(enabled=enabled),
        )

    def key(self, channel: Any) -> str:
        return fetch_key(channel.id)

    async def pause(self, world: World, admin: User, channel: Any) -> None:
        await world.mailboxes.change(Actor(admin.id), channel.id, MailboxChanges(enabled=False))

    async def delete(self, world: World, admin: User, channel: Any) -> None:
        await world.mailboxes.delete(Actor(admin.id), channel.id)

    async def read_now(self, world: World, admin: User, channel: Any) -> None:
        await world.mail_intake().fetch_now(Actor(admin.id), channel.id)

    def service(self, world: World) -> Any:
        return world.mail_intake()

    def drop(self, world: World, number: int = 0) -> str:
        _deliver(world, mails.plain_mail(f"Mail {number}"))
        return f"Mail {number}.eml"

    def drop_several(self, world: World) -> int:
        _deliver(world, mails.rich_mail())
        return 3  # the PDF, the mail's own text, the attached mail

    def drop_for_the_rule(self, world: World) -> None:
        _deliver(world, mails.plain_mail())

    def document_rule(self, channel: Any) -> list[Condition]:
        return [
            cond(ConditionField.MAIL_SENDER, Operator.ENDS_WITH, "@stadtwerke.example"),
            cond(ConditionField.MAIL_MAILBOX, Operator.IS, str(channel.id)),
        ]

    async def ready(self, world: World, service: Any) -> None:
        world.clock.advance(2 * LATER)

    async def rule(
        self,
        world: World,
        admin: User,
        channel: Any,
        person: User,
        name: str,
        space: SpaceId | None,
    ) -> None:
        await _rule(world, admin, channel, name=name, user_id=person.id, space_id=space)

    async def rules(self, world: World, admin: User) -> list[Any]:
        return list(await world.mail_rules.list_rules(Actor(admin.id)))

    async def delete_rule(self, world: World, admin: User, rule: Any) -> None:
        await world.mail_rules.delete(Actor(admin.id), rule.id)

    def rule_service(self, world: World) -> Any:
        return world.mail_rules

    async def make_rule(
        self, world: World, actor: User, channel: Any, person: User, **changes: Any
    ) -> Any:
        return await _rule(world, actor, channel, user_id=person.id, **changes)

    async def change_rule(self, world: World, actor: User, rule: Any, **changes: Any) -> Any:
        return await world.mail_rules.change(Actor(actor.id), rule.id, MailRuleChanges(**changes))

    async def dry_run(
        self, world: World, actor: User, channel: Any, person: User, **changes: Any
    ) -> list[Any]:
        rule = changes.pop("rule", None)
        draft = MailRuleChanges(**{"name": "Probe", "user_id": person.id, **changes})
        return list(await world.mail_rules.dry_run(Actor(actor.id), channel.id, draft, rule=rule))

    def never(self) -> Any:
        return all_(MailCondition(MailField.SUBJECT, MailOperator.CONTAINS, "Nie"))

    def only(self, *numbers: int) -> Any:
        return any_(
            *(
                MailCondition(MailField.SUBJECT, MailOperator.IS, f"Mail {number}")
                for number in numbers
            )
        )

    async def fallback_for(self, world: World, admin: User, channel: Any, person: User) -> None:
        await world.mailboxes.change(
            Actor(admin.id),
            channel.id,
            MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
        )

    async def another_for(self, world: World, admin: User, person: User) -> Any:
        return await world.mailboxes.create(
            Actor(admin.id),
            name="Zweites",
            host=LOGIN.host,
            port=LOGIN.port,
            security=LOGIN.security,
            username="other",
            password="x",
            changes=MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person.id),
        )

    async def log(self, world: World, actor: User, channel: Any, **filters: Any) -> Any:
        return await world.mailboxes.mails(Actor(actor.id), channel.id, **filters)

    def entries(self, page: Any) -> list[Any]:
        return list(page.mails)

    def documents(self, entry: Any) -> list[DocumentId]:
        return [document.id for document in entry.documents]

    async def summary(self, world: World, actor: User, channel: Any, **filters: Any) -> Any:
        return await world.mailboxes.mail_summary(Actor(actor.id), channel.id, **filters)

    def outcome(self, value: str) -> Any:
        return MailOutcome(value)

    async def status(self, world: World, channel: Any) -> Any:
        return await _status(world, channel)

    def taken(self, status: Any) -> int:
        return int(status.mails)

    async def outcomes(self, world: World, channel: Any) -> list[str]:
        return [record.outcome.value for record in await _records(world, channel)]

    async def origin(self, world: World, document: DocumentId) -> Any:
        async with world.uow() as uow:
            return await uow.mail_origins.find(document)
