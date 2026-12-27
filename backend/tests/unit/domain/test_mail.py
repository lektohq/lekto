"""A mailbox's settings: checked as a whole, a failed change leaves it as it was.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.intake import MAX_INTERVAL, MAX_NAME, MIN_INTERVAL, Fallback
from lekto.core.domain.mail import (
    MAX_FOLDER,
    MAX_FOLDERS,
    FetchStart,
    Mailbox,
    MailboxChanges,
    MailboxStatus,
    MailSecurity,
)
from lekto.core.domain.mail_oauth import MailOAuth, OAuthClient, OAuthGrant, OAuthProvider
from lekto.core.domain.reasons import ReasonCode, because
from tests.builders import HOUR, NOW
from tests.mails import OAUTH_CLIENT

GRANT = OAuthGrant(
    encrypted_refresh_token=b"refresh",
    encrypted_access_token=b"access",
    expires_at=NOW + HOUR,
    granted_at=NOW,
)


def _mailbox() -> Mailbox:
    return Mailbox.create(
        name="  Household ",
        host=" imap.example.test ",
        port=993,
        security=MailSecurity.TLS,
        username=" household@example.test",
        encrypted_password=b"sealed",
        folders=("INBOX", " Rechnungen ", "INBOX"),
        now=NOW,
    )


def test_create_trims_and_keeps_the_defaults() -> None:
    mailbox = _mailbox()
    assert (mailbox.name, mailbox.host, mailbox.username) == (
        "Household",
        "imap.example.test",
        "household@example.test",
    )
    assert mailbox.folders == ("INBOX", "Rechnungen")
    assert mailbox.interval == timedelta(minutes=5)
    assert (mailbox.start, mailbox.fallback, mailbox.enabled) == (
        FetchStart.SINCE_SETUP,
        Fallback.NOTHING,
        True,
    )
    assert mailbox.status == MailboxStatus()


@pytest.mark.parametrize(
    "changes",
    [
        MailboxChanges(name=" "),
        MailboxChanges(name="x" * (MAX_NAME + 1)),
        MailboxChanges(host="imap example"),
        MailboxChanges(port=0),
        MailboxChanges(port=70000),
        MailboxChanges(username=""),
        MailboxChanges(folders=()),
        MailboxChanges(folders=("INBOX", " ")),
        MailboxChanges(folders=tuple(f"f{index}" for index in range(MAX_FOLDERS + 1))),
        MailboxChanges(
            folders=("INBOX", "x" * (MAX_FOLDER + 1))
        ),  # also in the core, not only REST
        MailboxChanges(interval=MIN_INTERVAL - timedelta(seconds=1)),
        MailboxChanges(interval=MAX_INTERVAL + timedelta(seconds=1)),
        MailboxChanges(start=FetchStart.SINCE_DATE),
        MailboxChanges(fallback=Fallback.EVERYTHING),
    ],
)
def test_a_bad_change_is_refused_and_changes_nothing(changes: MailboxChanges) -> None:
    mailbox = _mailbox()
    before = vars(mailbox).copy()
    with pytest.raises(ValidationError):
        mailbox.change(changes, now=NOW + HOUR)
    assert vars(mailbox) == before


def test_parts_go_together() -> None:
    mailbox = _mailbox()
    person = UserId(new_id())
    mailbox.change(
        MailboxChanges(start=FetchStart.SINCE_DATE, since=date(2026, 1, 1)), now=NOW + HOUR
    )
    mailbox.change(
        MailboxChanges(fallback=Fallback.EVERYTHING, fallback_user_id=person), now=NOW + HOUR
    )
    assert (mailbox.since, mailbox.fallback_user_id, mailbox.updated_at) == (
        date(2026, 1, 1),
        person,
        NOW + HOUR,
    )
    mailbox.change(MailboxChanges(name="Only the name"), now=NOW)
    assert (mailbox.since, mailbox.fallback_user_id) == (date(2026, 1, 1), person)
    mailbox.change(MailboxChanges(start=FetchStart.UNREAD, fallback=Fallback.NOTHING), now=NOW)
    assert (mailbox.since, mailbox.fallback_user_id) == (None, None)
    mailbox.change(MailboxChanges(name="Only the name"), now=NOW)
    assert mailbox.start is FetchStart.UNREAD


def test_recording_a_fetch_does_not_touch_the_settings() -> None:
    mailbox = _mailbox()
    mailbox.record(MailboxStatus(last_attempt_at=NOW + HOUR, mails=2))
    assert mailbox.updated_at == NOW
    assert mailbox.status.mails == 2


def _with_oauth(client: OAuthClient = OAUTH_CLIENT) -> Mailbox:
    mailbox = _mailbox()
    oauth = MailOAuth(client=client, encrypted_secret=b"secret")
    mailbox.change(MailboxChanges(oauth=oauth), now=NOW)
    return mailbox


def test_with_oauth_a_mailbox_is_ready_once_someone_signed_in() -> None:
    mailbox = _with_oauth()
    assert mailbox.encrypted_password == b""
    assert (mailbox.enabled, mailbox.signed_in, mailbox.ready) == (True, False, False)
    mailbox.record(MailboxStatus(error=because(ReasonCode.MAIL_OAUTH_LOGIN_FAILED), mails=3))
    mailbox.sign_in(GRANT)
    assert (mailbox.signed_in, mailbox.ready) == (True, True)
    assert mailbox.status == MailboxStatus(mails=3)  # why it failed counts no longer
    mailbox.change(MailboxChanges(enabled=False), now=NOW)
    assert (mailbox.signed_in, mailbox.ready) == (True, False)


@pytest.mark.parametrize(
    "changes",
    [
        MailboxChanges(host="imap.other.test"),
        MailboxChanges(port=143, security=MailSecurity.STARTTLS),
        MailboxChanges(username="other@example.test"),
        MailboxChanges(
            oauth=MailOAuth(
                client=replace(OAUTH_CLIENT, client_id="another"),
                encrypted_secret=b"secret",
                grant=GRANT,
            )
        ),
    ],
    ids=["host", "port", "username", "client"],
)
def test_the_access_goes_with_what_it_was_given_for(changes: MailboxChanges) -> None:
    mailbox = _with_oauth()
    mailbox.sign_in(GRANT)
    mailbox.change(changes, now=NOW)
    assert not mailbox.signed_in


def test_the_access_stays_with_every_other_change() -> None:
    """Also with a new secret of the same client: the one at the provider ends some day."""
    mailbox = _with_oauth()
    mailbox.sign_in(GRANT)
    assert mailbox.oauth is not None
    renewed = replace(mailbox.oauth, encrypted_secret=b"new")
    changes = MailboxChanges(name="Other", host="IMAP.example.test", oauth=renewed)
    mailbox.change(changes, now=NOW + HOUR)
    assert mailbox.oauth == renewed and renewed.grant == GRANT
    before = mailbox.updated_at
    mailbox.renew(replace(GRANT, encrypted_access_token=b"next"))
    assert mailbox.updated_at == before


def test_a_known_provider_brings_its_mail_server() -> None:
    mailbox = _with_oauth(OAuthClient(provider=OAuthProvider.GOOGLE, client_id="lekto"))
    server = ("imap.gmail.com", 993, MailSecurity.TLS)
    assert (mailbox.host, mailbox.port, mailbox.security) == server
    mailbox.change(MailboxChanges(host="imap.example.test", port=143), now=NOW)
    assert (mailbox.host, mailbox.port, mailbox.security) == server


def test_an_access_never_goes_without_encryption() -> None:
    with pytest.raises(ValidationError, match="security"):
        _with_oauth().change(MailboxChanges(security=MailSecurity.NONE), now=NOW)


def test_a_mailbox_with_a_password_takes_no_access() -> None:
    mailbox = _mailbox()
    with pytest.raises(ValidationError):
        mailbox.sign_in(GRANT)
    assert mailbox.ready
