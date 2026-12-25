"""Fetching mail: a job per mailbox that looks into its folders, takes what is new and plans
the next fetch (`.knowledge/decisions/2026-11-04-mail.md`).

Each mailbox has one job (`fetch_key`): it runs, then queues the next after the mailbox's
interval; "Jetzt abrufen" brings the waiting one forward (`fetch_now`); the job is the one of
every intake channel (`_channel.ChannelIntake`). A fetch signs in once, looks into each folder
for the mails its start allows (since setup, from a day, unread, all) that were not fetched before
(by the folder's UIDVALIDITY and UID, by Message-ID across folders and mailboxes), reads each
with `BODY.PEEK` (nothing marked) and records what became of it. At most `MAX_PER_RUN` mails a
run; with more, the next run comes at once. A mailbox that takes nothing, without a rule switched
on and without a fallback, reads only as many as may wait for a rule (`room_left`), then holds
until there is one.

What a mail brings in, the first mail rule that matches decides, else the mailbox's fallback:
nothing, or everything for one person into their personal space. Of each letter of the mail
(`mail_intake.letters`) the readable attachments come first, then the letter's text as its
`.eml`; each becomes a document through `PipelineService.receive` with the channel `mail`, its
origin kept beside it. An attachment Lekto has already is not taken again; the cover letter
refers to it where the person reads it. A failure of the server ends the fetch and shows at
the mailbox; a mail that cannot be taken is recorded as failed and the fetch goes on.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-mail.md`.
"""

import asyncio
import logging
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from itertools import batched
from pathlib import Path
from zoneinfo import ZoneInfo

from lekto.core.domain.documents import Channel, Document
from lekto.core.domain.errors import (
    DomainError,
    DuplicateDocumentError,
    UnprocessableDocumentError,
)
from lekto.core.domain.events import MailboxFetched
from lekto.core.domain.ids import DocumentId, MailboxId, new_id
from lekto.core.domain.intake import Fallback, first_match, megabytes
from lekto.core.domain.jobs import JobKind
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.mail import (
    FetchStart,
    MailAction,
    Mailbox,
    MailboxStatus,
    MailLogin,
    MailStep,
    StepOutcome,
    password_context,
    step_flags,
)
from lekto.core.domain.mail_intake import (
    KEPT_RECORDS,
    Letter,
    MailDecision,
    MailOrigin,
    MailOutcome,
    MailParts,
    MailRecord,
    OriginRole,
    attachments_left,
    letters,
    mail_limit,
    record_id,
    room_left,
    taken_names,
)
from lekto.core.domain.mail_message import MailMessage, address_line, read_mail
from lekto.core.domain.mail_rules import MailFacts, MailRule, mail_facts, record_facts, unfit
from lekto.core.domain.mail_traits import MailMarks
from lekto.core.domain.periods import local_day
from lekto.core.domain.push import PushKind
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.domain.rights import Actor
from lekto.core.domain.users import User
from lekto.core.ports.clock import Clock
from lekto.core.ports.identity import DecryptionError, SecretCipher
from lekto.core.ports.mail_server import (
    FolderMails,
    MailInfo,
    MailSearch,
    MailServer,
    MailServerError,
    MailSession,
)
from lekto.core.ports.repository import MailboxRepository, MailOriginRepository, MailRuleRepository
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services._channel import MAX_PER_RUN, ChannelIntake, ChannelJob, RunCount, named
from lekto.core.services.pipeline import IncomingFile, PipelineService

log = logging.getLogger(__name__)

FETCH_JOB = JobKind.MAIL_FETCH
"""Job kind of a mailbox's fetch; payload: the mailbox's id under `mailbox_id`."""
FETCH = ChannelJob(FETCH_JOB, "mailbox_id", "mail", MailboxId)


def fetch_key(id: MailboxId) -> str:
    """The dedup key of a mailbox's one job."""
    return FETCH.key(id)


async def schedule_fetch(uow: UnitOfWork, mailbox: Mailbox, run_at: datetime) -> None:
    """Queue the mailbox's fetch at `run_at`, or bring the queued one forward to it."""
    await FETCH.schedule(uow, mailbox.id, run_at)


@dataclass
class _Count(RunCount):
    mails: int = 0
    skipped: Reason | None = None  # the latest mail left out, too large
    later: int = 0  # mails without a rule a rule switched on since took
    step_failed: Reason | None = None  # the latest step on a mail the server refused
    keywords: set[str] = field(default_factory=set)  # those the folders know
    own_keywords: bool | None = None  # whether the server stores Lekto's own (in every folder)
    room: int | None = None  # the mails a mailbox that takes nothing may read; none: any
    held: bool = False  # mails were left because of it

    @property
    def free(self) -> int:
        """The mails the run may still take."""
        return MAX_PER_RUN - self.mails - self.later


class MailIntakeService(
    ChannelIntake[MailboxId, Mailbox, MailRule, MailFacts, MailDecision, _Count, MailOrigin]
):
    job = FETCH
    paused = ReasonCode.MAILBOX_PAUSED
    run_failed = ReasonCode.MAIL_FETCH_FAILED
    told = PushKind.MAILBOX_FAILED
    broke = "fetching mail broke"
    failed = "fetching mail failed"
    rule_paused = "a mail rule paused"
    matches = staticmethod(MailRule.matches)

    def __init__(
        self,
        uow: UnitOfWorkFactory,
        clock: Clock,
        cipher: SecretCipher,
        server: MailServer,
        pipeline: PipelineService,
        *,
        max_attachment: int,
        zone: ZoneInfo,
    ) -> None:
        """`max_attachment`: the largest file taken from a mail, as an upload
        (`LEKTO_API_MAX_UPLOAD_SIZE`); `zone`: where the day a mailbox starts from begins."""
        super().__init__(uow, clock)
        self._cipher = cipher
        self._server = server
        self._pipeline = pipeline
        self._max_attachment = max_attachment
        self._max_mail = mail_limit(max_attachment)
        self._zone = zone

    async def fetch_now(self, actor: Actor, id: MailboxId) -> None:
        """Fetch the mailbox as soon as a worker can (`manage:intake`). ValidationError if it is
        paused."""
        await self._read_now(actor, id)

    def _channels(self, uow: UnitOfWork) -> MailboxRepository:
        return uow.mailboxes

    def _rule_store(self, uow: UnitOfWork) -> MailRuleRepository:
        return uow.mail_rules

    async def _stored(self, uow: UnitOfWork, rule: MailRule) -> MailRule | None:
        return await uow.mail_rules.find(rule.id)

    def _origins(self, uow: UnitOfWork) -> MailOriginRepository:
        return uow.mail_origins

    async def _rules(self, uow: UnitOfWork, channel: Mailbox) -> list[MailRule]:
        return await uow.mail_rules.of_mailbox(channel.id)

    def _count(self) -> _Count:
        return _Count()

    async def _read(self, channel: Mailbox, count: _Count) -> None:
        """The waiting mails of every folder first, then the new ones: these would push the
        waiting ones, also another folder's, out of what the records keep (`KEPT_RECORDS`). A
        folder that is missing ends the run after the new mails of those before it."""
        login = self._login(channel)
        count.room = await self._room(channel)
        read: list[tuple[str, FolderMails]] = []
        missing: MailServerError | None = None
        async with self._server.session(login) as session:
            for folder in channel.folders:
                try:
                    read.append((folder, await self._folder(session, channel, folder, count)))
                except MailServerError as error:
                    if error.reason.code is not ReasonCode.MAIL_FOLDER_MISSING:
                        raise
                    missing = error
                    break
            for folder, found in read:
                await self._new(session, channel, folder, found, count)
        if missing is not None:
            raise missing

    def _known(self, error: Exception) -> Reason | None:
        if isinstance(error, DecryptionError):
            return because(ReasonCode.MAIL_PASSWORD_UNREADABLE)
        if isinstance(error, MailServerError):
            return error.reason
        return None

    def _record(
        self, channel: Mailbox, started: datetime, count: _Count, error: Reason | None
    ) -> None:
        status = channel.status
        channel.record(
            MailboxStatus(
                last_attempt_at=started,
                last_success_at=status.last_success_at if error else started,
                error=error,
                mails=status.mails + count.mails,
                documents=status.documents + count.documents,
                skipped_at=started if count.skipped else status.skipped_at,
                skipped=count.skipped or status.skipped,
                step_failed_at=started if count.step_failed else status.step_failed_at,
                step_failed=count.step_failed or status.step_failed,
                keywords=(
                    status.keywords if error else tuple(sorted(count.keywords, key=str.casefold))
                ),
                own_keywords=status.own_keywords if error else count.own_keywords,
                held=status.held if error else count.held,
            )
        )

    def _event(self, channel: Mailbox, count: _Count, now: datetime) -> MailboxFetched:
        return MailboxFetched(
            occurred_at=now, mailbox_id=channel.id, mails=count.mails, later=count.later
        )

    def _result(self, count: _Count) -> JsonObject:
        return {"mails": count.mails, "documents": count.documents}

    def _decision(self, rule: MailRule) -> MailDecision:
        return rule.decision()

    def _fallback(self, channel: Mailbox, person: User) -> MailDecision:
        return MailDecision(user_id=person.id, body_type_id=channel.body_type_id)

    async def _unfit(self, uow: UnitOfWork, rule: MailRule) -> ReasonCode | None:
        return await rule_unfit(uow, rule)

    def _login(self, mailbox: Mailbox) -> MailLogin:
        """Raises DecryptionError."""
        password = self._cipher.decrypt(
            mailbox.encrypted_password, context=password_context(mailbox.id)
        ).decode()
        return MailLogin(
            host=mailbox.host,
            port=mailbox.port,
            security=mailbox.security,
            username=mailbox.username,
            password=password,
        )

    async def _room(self, mailbox: Mailbox) -> int | None:
        """How many mails the mailbox may read while it takes nothing; None where a rule or the
        fallback takes mails."""
        if mailbox.fallback is Fallback.EVERYTHING:
            return None
        async with self._uow() as uow:
            if any(rule.enabled for rule in await self._rules(uow, mailbox)):
                return None
            return room_left(await uow.mail_records.page(mailbox.id, limit=KEPT_RECORDS))

    async def _folder(
        self, session: MailSession, mailbox: Mailbox, folder: str, count: _Count
    ) -> FolderMails:
        """What the folder holds; its steps still due and its waiting mails are done."""
        search = _search(mailbox)
        found = await session.search(folder, search)
        count.keywords.update(found.keywords)
        count.own_keywords = found.own_keywords and count.own_keywords is not False
        await self._steps_due(session, mailbox, folder, found.uidvalidity, count)
        await self._waiting(session, mailbox, folder, found.uidvalidity, count)
        return found

    async def _new(
        self,
        session: MailSession,
        mailbox: Mailbox,
        folder: str,
        found: FolderMails,
        count: _Count,
    ) -> None:
        """The folder's mails not fetched before."""
        async with self._uow() as uow:
            known = await uow.mail_records.known_uids(mailbox.id, folder, found.uidvalidity)
        new = [uid for uid in found.uids if uid not in known]
        for info in await self._due(session, mailbox, folder, new, count):
            made = await self._mail(session, mailbox, folder, found.uidvalidity, info, count)
            if made is not None:
                count.mails += 1
                count.documents += made

    async def _waiting(
        self,
        session: MailSession,
        mailbox: Mailbox,
        folder: str,
        uidvalidity: int,
        count: _Count,
    ) -> None:
        """The folder's mails no rule took (`MailRecord.waiting`): a rule switched on since may
        take them now; the fallback does not. Lekto judges them by what their
        records keep, with their flags as they are now, and fetches only those a rule takes,
        within the room of the run. A mail gone from the folder (or behind a new UIDVALIDITY) is
        noted so and no longer waits."""
        async with self._uow() as uow:
            rules = [rule for rule in await uow.mail_rules.of_mailbox(mailbox.id) if rule.enabled]
            waiting = [
                record
                for record in await uow.mail_records.waiting(mailbox.id)
                if record.folder == folder
            ]
        if not rules or not waiting:
            return
        current = [record for record in waiting if record.uidvalidity == uidvalidity]
        infos = await _infos(session, folder, [record.uid for record in current])
        now = self._clock.now()
        for record in waiting:
            if record.uidvalidity != uidvalidity or record.uid not in infos:
                await self._settle(replace(record, gone_at=now))
        for record in current:
            info = infos.get(record.uid)
            if info is None:
                continue
            facts = replace(record_facts(record), marks=MailMarks.of_flags(info.flags))
            if first_match(rules, facts, self.matches) is None:
                continue
            if count.free <= 0:
                count.more = True
                return
            made = await self._later(session, mailbox, record, facts, count)
            if made is not None:
                count.later += 1
                count.documents += made

    async def _later(
        self,
        session: MailSession,
        mailbox: Mailbox,
        record: MailRecord,
        facts: MailFacts,
        count: _Count,
    ) -> int | None:
        """Take a mail without a rule that a rule takes now; the documents it made, or None if
        no rule took it after all (one paused) or it is gone."""
        decision = await self._decide(mailbox, facts, fallback=False)
        if decision is None:
            return None
        data = await session.fetch(record.folder, record.uid)
        if data is None:
            await self._settle(replace(record, gone_at=self._clock.now()))
            return None
        now = self._clock.now()
        decided = replace(record, rule=decision.rule, rule_id=decision.rule_id, decided_at=now)
        try:
            message = await asyncio.to_thread(read_mail, data)
        except UnprocessableDocumentError as error:
            await self._settle(replace(decided, outcome=MailOutcome.FAILED, reason=error.reason))
            return 0
        try:
            made = await self._take(mailbox, record, message, decision)
        except DomainError as error:
            log.warning(
                "a waiting mail could not be taken",
                extra={"mailbox_id": str(mailbox.id), "reason": error.reason.text},
            )
            await self._settle(replace(decided, outcome=MailOutcome.FAILED, reason=error.reason))
            return 0
        documents = await self._documents(record)
        taken = replace(
            decided,
            outcome=MailOutcome.TAKEN if documents else MailOutcome.NOTHING,
            reason=_left(message, decision),
            documents=documents,
            steps_due=decision.after,
        )
        await self._settle(taken)
        await self._run_steps(session, taken, count)
        return made

    async def _due(
        self,
        session: MailSession,
        mailbox: Mailbox,
        folder: str,
        new: list[int],
        count: _Count,
    ) -> list[MailInfo]:
        """The mails of `new` (not fetched before) this run takes: at most the room `MAX_PER_RUN`
        leaves; the rest waits for the next run, which comes at once, or, in a mailbox that takes
        nothing and has no room left for more (`_Count.room`), until a rule is switched on. What
        came before the mailbox starts (`_search` finds it too) gets no record and takes no
        room."""
        due: list[MailInfo] = []
        left = None if count.room is None else count.room - count.mails
        free = count.free if left is None else min(count.free, left)
        for uids in batched(new, MAX_PER_RUN, strict=False):
            for info in await session.info(folder, uids):
                if self._too_early(mailbox, info):
                    continue
                if len(due) == free:
                    if free == left:
                        count.held = True
                    else:
                        count.more = True
                    return due
                due.append(info)
        return due

    def _too_early(self, mailbox: Mailbox, info: MailInfo) -> bool:
        """Whether the mail came before the mailbox starts: before its setup, or before its day
        in the zone of `TZ`."""
        if mailbox.start is FetchStart.SINCE_SETUP:
            return info.arrived_at < mailbox.created_at
        return mailbox.since is not None and local_day(info.arrived_at, self._zone) < mailbox.since

    async def _mail(
        self,
        session: MailSession,
        mailbox: Mailbox,
        folder: str,
        uidvalidity: int,
        info: MailInfo,
        count: _Count,
    ) -> int | None:
        """Take one mail; the number of documents it made, or None for a mail gone meanwhile
        (looked at next time, if it comes back)."""
        record = MailRecord(
            id=record_id(mailbox.id, folder, uidvalidity, info.uid),
            mailbox_id=mailbox.id,
            folder=folder,
            uidvalidity=uidvalidity,
            uid=info.uid,
            message_id=None,
            sender="",
            subject="",
            sent_at=None,
            arrived_at=info.arrived_at,
            size=info.size,
            outcome=MailOutcome.TOO_LARGE,
            fetched_at=self._clock.now(),
            marks=MailMarks.of_flags(info.flags),
        )
        if info.size > self._max_mail:
            record = _named(record, await session.head(folder, info.uid))
            reason = because(
                ReasonCode.MAIL_TOO_LARGE,
                subject=record.subject,
                size=megabytes(info.size),
                max=megabytes(self._max_mail),
            )
            log.warning(
                "a mail too large to fetch",
                extra={"mailbox_id": str(mailbox.id), "size": info.size},
            )
            count.skipped = reason
            await self._keep(replace(record, reason=reason))
            return 0
        data = await session.fetch(folder, info.uid)
        if data is None:
            return None
        try:
            message = await asyncio.to_thread(read_mail, data)
        except UnprocessableDocumentError as error:
            await self._keep(replace(record, outcome=MailOutcome.FAILED, reason=error.reason))
            return 0
        facts = mail_facts(message, folder, info.flags)
        record = replace(
            record,
            message_id=message.message_id,
            sender=address_line(message.sender),
            subject=message.subject,
            sent_at=message.date,
            senders=facts.senders,
            recipients=facts.recipients,
            to=facts.to,
            cc=facts.cc,
            importance=facts.importance,
            attachments=taken_names(message),
        )
        if message.message_id is not None:
            async with self._uow() as uow:
                if await uow.mail_records.has_message(message.message_id):
                    await self._keep(replace(record, outcome=MailOutcome.KNOWN))
                    return 0
        decision = await self._decide(mailbox, facts)
        if decision is None:
            await self._keep(replace(record, outcome=MailOutcome.NO_RULE))
            return 0
        try:
            made = await self._take(mailbox, record, message, decision)
        except DomainError as error:
            log.warning(
                "a mail could not be taken",
                extra={"mailbox_id": str(mailbox.id), "reason": error.reason.text},
            )
            await self._keep(
                replace(
                    record,
                    outcome=MailOutcome.FAILED,
                    reason=error.reason,
                    rule=decision.rule,
                    rule_id=decision.rule_id,
                    decided_at=record.fetched_at,
                )
            )
            return 0
        documents = await self._documents(record)
        record = replace(
            record,
            outcome=MailOutcome.TAKEN if documents else MailOutcome.NOTHING,
            reason=_left(message, decision),
            rule=decision.rule,
            rule_id=decision.rule_id,
            documents=documents,
            decided_at=record.fetched_at,
            steps_due=decision.after,
        )
        await self._keep(record)
        await self._run_steps(session, record, count)
        return made

    async def _take(
        self, mailbox: Mailbox, record: MailRecord, message: MailMessage, decision: MailDecision
    ) -> int:
        made = 0
        if decision.user_id is None or decision.parts is MailParts.NOTHING:
            return made
        with tempfile.TemporaryDirectory(prefix="lekto-mail-") as work:
            folder = Path(work)
            for number, letter in enumerate(letters(message)):
                origin = self._origin(mailbox, record, letter, number, decision)
                related: list[DocumentId] = []
                if decision.parts in (MailParts.ALL, MailParts.ATTACHMENTS):
                    for index, part in enumerate(letter.taken):
                        if len(part.data) > self._max_attachment:
                            continue
                        name = part.filename or f"attachment-{index + 1}"
                        attachment = replace(origin, role=OriginRole.ATTACHMENT, filename=name)
                        found = await self._receive(folder, part.data, name, decision, attachment)
                        if found is None:
                            continue
                        document, new = found
                        if new:
                            made += 1
                        elif not await self._made_by(record.id, document):
                            related.append(document)
                if decision.parts in (MailParts.ALL, MailParts.TEXT):
                    name = f"{_stem(letter.message.subject)}.eml"
                    cover = replace(
                        origin,
                        role=OriginRole.COVER,
                        filename=name,
                        related=tuple(related),
                        body_type_id=decision.body_type_id,
                    )
                    # An attached mail is written as a file only now, in a thread.
                    raw = await asyncio.to_thread(_written, letter.message)
                    found = await self._receive(folder, raw, name, decision, cover)
                    if found is not None and found[1]:
                        made += 1
        return made

    def _origin(
        self,
        mailbox: Mailbox,
        record: MailRecord,
        letter: Letter,
        number: int,
        decision: MailDecision,
    ) -> MailOrigin:
        message = letter.message
        return MailOrigin(
            document_id=DocumentId(new_id()),
            record_id=record.id,
            mailbox_id=mailbox.id,
            mailbox=mailbox.name,
            rule=decision.rule,
            role=OriginRole.COVER,
            letter=number,
            outer=letter.outer,
            message_id=message.message_id,
            sender=message.sender,
            to=message.to,
            cc=message.cc,
            subject=message.subject,
            sent_at=message.date,
            arrived_at=record.arrived_at,
            forwarded_by=letter.forwarded_by,
            importance=message.importance,
            marks=record.marks,
        )

    async def _receive(
        self, folder: Path, data: bytes, name: str, decision: MailDecision, origin: MailOrigin
    ) -> tuple[DocumentId, bool] | None:
        """The document made of `data`, and whether it is new; for a file Lekto has already the
        one the person reads (None where they read it not). A new document gets `origin` in
        the transaction that creates it; no document is left without it."""

        async def keep_origin(uow: UnitOfWork, document: Document) -> None:
            await uow.mail_origins.add(replace(origin, document_id=document.id))

        assert decision.user_id is not None, "a decision that takes names its person"
        path = folder / new_id().hex
        await asyncio.to_thread(path.write_bytes, data)
        file = await asyncio.to_thread(IncomingFile.of, path)
        try:
            document = await self._pipeline.receive(
                Actor(decision.user_id),
                file,
                filename=name,
                space=decision.space_id,
                channel=Channel.MAIL,
                also=keep_origin,
            )
        except DuplicateDocumentError as duplicate:
            existing = duplicate.existing
            return None if existing is None else (DocumentId(existing), False)
        finally:
            await asyncio.to_thread(path.unlink, missing_ok=True)
        return document.id, True

    async def _keep(self, record: MailRecord) -> None:
        async with self._uow() as uow:
            await uow.mail_records.add(record)
            await uow.commit()

    async def _settle(self, record: MailRecord) -> None:
        async with self._uow() as uow:
            await uow.mail_records.settle(record)
            await uow.commit()

    async def _documents(self, record: MailRecord) -> int:
        """The documents the mail of `record` made: also those of a run interrupted before it
        kept the record."""
        async with self._uow() as uow:
            return len(await uow.mail_origins.of_record(record.id))

    async def _run_steps(self, session: MailSession, record: MailRecord, count: _Count) -> None:
        """Run the record's steps due on the server and store how each went."""
        if not record.steps_due:
            return
        steps = await self._after(
            session, record.folder, record.uid, record.steps_due, record.subject, count
        )
        await self._settle(replace(record, steps=steps, steps_due=()))

    async def _steps_due(
        self,
        session: MailSession,
        mailbox: Mailbox,
        folder: str,
        uidvalidity: int,
        count: _Count,
    ) -> None:
        """Run the steps on the server that an interrupted fetch left due in `folder`. A mail
        no longer there (or behind a new UIDVALIDITY) went with its last step if that moved it
        or put it in the trash: all its steps count as done. Else none of them could run."""
        async with self._uow() as uow:
            due = [r for r in await uow.mail_records.steps_due(mailbox.id) if r.folder == folder]
        current = [record.uid for record in due if record.uidvalidity == uidvalidity]
        present = await _infos(session, folder, current)
        for record in due:
            if record.uidvalidity == uidvalidity and record.uid in present:
                await self._run_steps(session, record, count)
                continue
            last = record.steps_due[-1]
            if last.action in (MailAction.MOVE, MailAction.TRASH):
                steps = tuple(StepOutcome(step) for step in record.steps_due)
            else:
                gone = because(ReasonCode.MAIL_STEP_GONE)
                steps = tuple(StepOutcome(step, gone) for step in record.steps_due)
                count.step_failed = because(
                    ReasonCode.MAIL_STEP_FAILED,
                    step=f"mail_step:{record.steps_due[0].action.value}",
                    subject=record.subject,
                    detail=gone.text,
                )
            await self._settle(replace(record, steps=steps, steps_due=()))

    async def _after(
        self,
        session: MailSession,
        folder: str,
        uid: int,
        steps: tuple[MailStep, ...],
        subject: str,
        count: _Count,
    ) -> tuple[StepOutcome, ...]:
        """The steps on the mail on the server, in order, each with why the server refused it.
        A refused step (a keyword where it stores none) is noted at the mailbox, the next ones
        go on; the mail stays taken."""
        done: list[StepOutcome] = []
        for step in steps:
            try:
                match step.action:
                    case MailAction.MOVE:
                        await session.move(folder, uid, str(step.value))
                    case MailAction.TRASH:
                        await session.trash(folder, uid)
                    case _:
                        await _mark(session, folder, uid, *step_flags(step))
            except MailServerError as error:
                log.warning("a step on a mail failed", extra={"reason": error.reason.text})
                count.step_failed = because(
                    ReasonCode.MAIL_STEP_FAILED,
                    step=f"mail_step:{step.action.value}",
                    subject=subject,
                    detail=error.reason.text,
                )
                done.append(StepOutcome(step, error.reason))
            else:
                done.append(StepOutcome(step))
        return tuple(done)


async def _infos(session: MailSession, folder: str, uids: Iterable[int]) -> dict[int, MailInfo]:
    """The mails `uids` still in `folder`, asked for as many at once as a run takes: a command
    that names thousands is longer than some servers read."""
    return {
        info.uid: info
        for some in batched(uids, MAX_PER_RUN, strict=False)
        for info in await session.info(folder, some)
    }


async def _mark(
    session: MailSession, folder: str, uid: int, add: tuple[str, ...], remove: tuple[str, ...]
) -> None:
    """System flags first, then keywords, each in a command of its own."""

    def system(names: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(name for name in names if name.startswith("\\"))

    def own(names: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(name for name in names if not name.startswith("\\"))

    if system(add) or system(remove):
        await session.mark(folder, uid, add=system(add), remove=system(remove))
    if own(add) or own(remove):
        await session.mark(folder, uid, add=own(add), remove=own(remove))


async def rule_unfit(uow: UnitOfWork, rule: MailRule) -> ReasonCode | None:
    """Why the rule cannot take a mail (`mail_rules.unfit`), with what it names loaded."""
    if rule.user_id is None:
        return None
    person, space = await named(uow, rule)
    kind = None if rule.text_type_id is None else await uow.document_types.find(rule.text_type_id)
    return unfit(rule, person, space, kind)


def _written(message: MailMessage) -> bytes:
    return message.raw


def _named(record: MailRecord, head: bytes | None) -> MailRecord:
    """The record with the sender, subject and Message-ID of the mail's header lines."""
    if not head:
        return record
    try:
        message = read_mail(head)
    except UnprocessableDocumentError:
        return record
    return replace(
        record,
        message_id=message.message_id,
        sender=address_line(message.sender),
        subject=message.subject,
        sent_at=message.date,
    )


def _search(mailbox: Mailbox) -> MailSearch:
    if mailbox.start is FetchStart.ALL:
        return MailSearch()
    if mailbox.start is FetchStart.UNREAD:
        return MailSearch(unseen=True)
    # A server dates a mail in a zone of its own, up to two days behind another; what is too early
    # `_due` leaves out.
    start = mailbox.since or local_day(mailbox.created_at, UTC)
    return MailSearch(since=start - min(timedelta(days=2), start - date.min))


def _stem(subject: str) -> str:
    """A file name of a subject: no separators, at most 100 characters."""
    cleaned = "".join("_" if char in '/\\:*?"<>|' else char for char in subject).strip(" .")
    return cleaned[:100] or "Mail"


def _left(message: MailMessage, decision: MailDecision) -> Reason | None:
    """The note on a taken mail's record that attachments beyond the limit were left; none
    where the decision takes no attachments."""
    if decision.parts not in (MailParts.ALL, MailParts.ATTACHMENTS):
        return None
    return attachments_left(message)
