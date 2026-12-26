"""Contract suite for `MailboxRepository` in the unit of work."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from lekto.core.domain.errors import ConflictError
from lekto.core.domain.intake import Fallback
from lekto.core.domain.mail import FetchStart, Mailbox, MailboxChanges, MailboxStatus, MailSecurity
from lekto.core.domain.mail_oauth import MailOAuth, OAuthClient, OAuthGrant, OAuthProvider
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.builders import HOUR, NOW
from tests.contracts.unit_of_work import a_user
from tests.mails import OAUTH_CLIENT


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

    async def test_a_mailbox_with_oauth_round_trips(self, uow_factory: UnitOfWorkFactory) -> None:
        """Each kind of client; signed in or not yet, with an end of the access token or not."""
        lasting = OAuthGrant(
            encrypted_refresh_token=b"\x00refresh",
            encrypted_access_token=b"\x00access",
            expires_at=NOW + HOUR,
            granted_at=NOW,
        )
        microsoft = OAuthClient(
            provider=OAuthProvider.MICROSOFT, client_id="lekto", tenant="example.test"
        )
        google = OAuthClient(provider=OAuthProvider.GOOGLE, client_id="lekto")
        boxes = [
            a_mailbox("Own", oauth=MailOAuth(client=OAUTH_CLIENT, encrypted_secret=b"\x00s")),
            a_mailbox("Microsoft", oauth=MailOAuth(client=microsoft, encrypted_secret=b"\x00s")),
            a_mailbox("Google", oauth=MailOAuth(client=google, encrypted_secret=b"\x00s")),
        ]
        boxes[1].sign_in(lasting)
        boxes[2].sign_in(replace(lasting, expires_at=None))
        async with uow_factory() as uow:
            for box in boxes:
                await uow.mailboxes.add(box)
            await uow.commit()
        async with uow_factory() as uow:
            for box in boxes:
                assert await uow.mailboxes.get(box.id) == box
            boxes[1].change(MailboxChanges(oauth=None), now=NOW)
            await uow.mailboxes.update(boxes[1])
            await uow.commit()
        async with uow_factory() as uow:
            assert (await uow.mailboxes.get(boxes[1].id)).oauth is None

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
