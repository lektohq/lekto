"""Contract suite for `MailboxRepository` in the unit of work."""

from datetime import date, timedelta
from typing import Any

import pytest

from lekto.core.domain.errors import ConflictError
from lekto.core.domain.intake import Fallback
from lekto.core.domain.mail import FetchStart, Mailbox, MailboxChanges, MailboxStatus, MailSecurity
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.unit_of_work import a_user


def a_mailbox(name: str = "Household", **parts: Any) -> Mailbox:
    mailbox = Mailbox.create(
        name=name,
        host="imap.example.test",
        port=993,
        security=MailSecurity.TLS,
        username="household@example.test",
        encrypted_password=b"\x00sealed",
        now=NOW,
    )
    if parts:
        mailbox.change(MailboxChanges(**parts), now=NOW)
    return mailbox


class MailboxRepositoryContract:
    async def test_a_mailbox_round_trips_with_all_its_parts(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        person = await a_user(uow_factory)
        kind = builders.document_type("Mail")
        async with uow_factory() as uow:
            await uow.document_types.add(kind)
            await uow.commit()
        mailbox = a_mailbox(
            folders=("INBOX", "Rechnungen/Strom"),
            interval=timedelta(minutes=15),
            start=FetchStart.SINCE_DATE,
            since=date(2026, 1, 1),
            fallback=Fallback.EVERYTHING,
            fallback_user_id=person.id,
            body_type_id=kind.id,
            enabled=False,
        )
        mailbox.record(
            MailboxStatus(
                last_attempt_at=NOW + HOUR,
                last_success_at=NOW,
                error=because(ReasonCode.MAIL_FOLDER_MISSING, folder="Rechnungen/Strom"),
                mails=12,
                documents=30,
                skipped_at=NOW,
                skipped=because(ReasonCode.MAIL_TOO_LARGE, subject="Fotos", size=200, max=134),
                step_failed_at=NOW + HOUR,
                step_failed=because(
                    ReasonCode.MAIL_STEP_FAILED,
                    step="mail_step:add_keyword",
                    subject="Fotos",
                    detail="keywords are not stored",
                ),
                keywords=("$label1", "Lekto"),
                own_keywords=False,
                held=True,
            )
        )
        plain = a_mailbox("Plain")
        plain.drop_fallback(because(ReasonCode.MAIL_FALLBACK_PERSON_GONE, user="anna"), now=NOW)
        async with uow_factory() as uow:
            await uow.mailboxes.add(mailbox)
            await uow.mailboxes.add(plain)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.mailboxes.get(mailbox.id) == mailbox
            assert await uow.mailboxes.get(plain.id) == plain
            status = (await uow.mailboxes.get(plain.id)).status
            assert (status.own_keywords, status.held) == (None, False)  # not known yet

    async def test_the_type_it_names_stays(self, uow_factory: UnitOfWorkFactory) -> None:
        person = await a_user(uow_factory)
        kind = builders.document_type("Mail")
        async with uow_factory() as uow:
            await uow.document_types.add(kind)
            await uow.mailboxes.add(
                a_mailbox(
                    fallback=Fallback.EVERYTHING,
                    fallback_user_id=person.id,
                    body_type_id=kind.id,
                )
            )
            await uow.commit()
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.document_types.remove(kind.id)
                await uow.commit()
