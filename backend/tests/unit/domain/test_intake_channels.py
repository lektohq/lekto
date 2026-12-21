"""The intake channels, held once for both: a mailbox and an intake folder take the same name,
interval and fallback, drop their fallback alike, keep why until it is chosen anew, and record
what a run found without touching their settings.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.intake import MAX_INTERVAL, MIN_INTERVAL, Fallback
from lekto.core.domain.intake_folders import IntakeFolder, IntakeFolderChanges, IntakeFolderStatus
from lekto.core.domain.mail import Mailbox, MailboxChanges, MailboxStatus, MailSecurity
from lekto.core.domain.reasons import Reason, ReasonCode, because
from tests.builders import HOUR, NOW


class Kept(Protocol):
    """What the channels have alike."""

    name: str
    interval: timedelta
    fallback: Fallback
    fallback_user_id: UserId | None
    fallback_reason: Reason | None
    status: Any
    updated_at: datetime

    def change(self, changes: Any, *, now: datetime) -> None: ...

    def drop_fallback(self, reason: Reason, *, now: datetime) -> None: ...

    def record(self, status: Any) -> None: ...


@dataclass(frozen=True)
class Channel:
    """One channel, as far as the shared cases go."""

    name: str
    make: Callable[..., Kept]  # with parts of its settings as keywords
    changes: Callable[..., Any]  # the channel's change, parts as keywords
    status: Callable[..., Any]  # the channel's status, the shared parts as keywords
    fallback_gone: ReasonCode
    failed: Reason  # why a run failed


def _mailbox(**parts: Any) -> Mailbox:
    return Mailbox.create(
        **{
            "name": "Household",
            "host": "imap.example.test",
            "port": 993,
            "security": MailSecurity.TLS,
            "username": "household@example.test",
            "encrypted_password": b"sealed",
            **parts,
        },
        now=NOW,
    )


def _folder(**parts: Any) -> IntakeFolder:
    return IntakeFolder.create(**{"name": "Scanner", "path": "/inbox/scanner", **parts}, now=NOW)


MAIL = Channel(
    name="mail",
    make=_mailbox,
    changes=lambda **parts: MailboxChanges(**parts),
    status=lambda **parts: MailboxStatus(**parts),
    fallback_gone=ReasonCode.MAIL_FALLBACK_PERSON_GONE,
    failed=because(ReasonCode.MAIL_LOGIN_FAILED),
)
FOLDER = Channel(
    name="folder",
    make=_folder,
    changes=lambda **parts: IntakeFolderChanges(**parts),
    status=lambda **parts: IntakeFolderStatus(**parts),
    fallback_gone=ReasonCode.FOLDER_FALLBACK_PERSON_GONE,
    failed=because(ReasonCode.FOLDER_NOT_READABLE, path="/inbox/scanner"),
)
CHANNELS = pytest.mark.parametrize("channel", [MAIL, FOLDER], ids=lambda c: c.name)


@CHANNELS
def test_the_name_is_trimmed_and_one_to_a_hundred_characters(channel: Channel) -> None:
    assert channel.make(name="  Post ").name == "Post"
    assert channel.make(name="x" * 100).name == "x" * 100
    for bad in (" ", "x" * 101):
        with pytest.raises(ValidationError, match=r"^name: 1 to 100 characters$"):
            channel.make(name=bad)


@CHANNELS
def test_the_interval_is_from_a_minute_to_a_day(channel: Channel) -> None:
    assert channel.make(interval=MIN_INTERVAL).interval == timedelta(minutes=1)
    assert channel.make(interval=MAX_INTERVAL).interval == timedelta(days=1)
    for bad in (MIN_INTERVAL - timedelta(seconds=1), MAX_INTERVAL + timedelta(seconds=1)):
        with pytest.raises(ValidationError, match=r"^interval: from one minute to one day$"):
            channel.make(interval=bad)


@CHANNELS
def test_everything_needs_a_person_and_nothing_clears_one(channel: Channel) -> None:
    with pytest.raises(ValidationError, match=r"^fallback_user_id: the person everything"):
        channel.make(fallback=Fallback.EVERYTHING)
    person = UserId(new_id())
    kept = channel.make(fallback=Fallback.EVERYTHING, fallback_user_id=person)
    assert (kept.fallback, kept.fallback_user_id) == (Fallback.EVERYTHING, person)
    assert channel.make(fallback_user_id=person).fallback_user_id is None
    kept.change(channel.changes(fallback=Fallback.NOTHING), now=NOW + HOUR)
    assert (kept.fallback_user_id, kept.updated_at) == (None, NOW + HOUR)


@CHANNELS
def test_a_failed_change_leaves_the_channel_as_it_was(channel: Channel) -> None:
    kept = channel.make()
    before = vars(kept).copy()
    with pytest.raises(ValidationError):
        kept.change(channel.changes(name="Neu", interval=timedelta(days=2)), now=NOW + HOUR)
    assert vars(kept) == before


@CHANNELS
def test_dropping_the_fallback_takes_nothing_and_keeps_why(channel: Channel) -> None:
    person = UserId(new_id())
    kept = channel.make(fallback=Fallback.EVERYTHING, fallback_user_id=person)
    reason = because(channel.fallback_gone, user="anna")
    kept.drop_fallback(reason, now=NOW + HOUR)
    assert (kept.fallback, kept.fallback_user_id) == (Fallback.NOTHING, None)
    assert (kept.fallback_reason, kept.updated_at) == (reason, NOW + HOUR)


@CHANNELS
@pytest.mark.parametrize(
    ("parts", "kept_why"),
    [
        ({"name": "Post"}, True),
        ({"interval": timedelta(hours=1)}, True),
        ({"enabled": False}, True),
        ({"fallback": Fallback.NOTHING}, False),
        ({"fallback_user_id": None}, False),
    ],
)
def test_why_the_fallback_was_dropped_stays_until_it_is_chosen_anew(
    channel: Channel, parts: dict[str, Any], kept_why: bool
) -> None:
    kept = channel.make(fallback=Fallback.EVERYTHING, fallback_user_id=UserId(new_id()))
    reason = because(channel.fallback_gone, user="anna")
    kept.drop_fallback(reason, now=NOW)
    kept.change(channel.changes(**parts), now=NOW + HOUR)
    assert kept.fallback_reason == (reason if kept_why else None)


@CHANNELS
def test_dropping_the_fallback_needs_a_time_in_utc(channel: Channel) -> None:
    kept = channel.make()
    with pytest.raises(ValidationError):
        kept.drop_fallback(because(channel.fallback_gone, user="anna"), now=datetime(2026, 1, 1))


@CHANNELS
def test_a_channel_starts_with_nothing_found(channel: Channel) -> None:
    status = channel.make().status
    assert status == channel.status()
    assert (status.last_attempt_at, status.last_success_at, status.error) == (None, None, None)
    assert status.documents == 0


@CHANNELS
def test_recording_a_run_does_not_touch_the_settings(channel: Channel) -> None:
    kept = channel.make()
    found = channel.status(
        last_attempt_at=NOW + HOUR,
        last_success_at=NOW + HOUR,
        error=channel.failed,
        documents=3,
    )
    kept.record(found)
    assert (kept.status, kept.updated_at) == (found, NOW)
