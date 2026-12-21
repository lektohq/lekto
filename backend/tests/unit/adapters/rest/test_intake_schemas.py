"""Both intake channels, held once: a mailbox's and a folder's shared settings become the same
changes, and their status, a page and the summary of their log, and a dry run of their rules
show what the service found, field by field."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest

from lekto.adapters.inbound.rest.schemas.folder_rules import DryRunFileOut
from lekto.adapters.inbound.rest.schemas.intake_folders import (
    FolderFilePageOut,
    FolderFileSummaryOut,
    IntakeFolderCreate,
    IntakeFolderOut,
    IntakeFolderPatch,
)
from lekto.adapters.inbound.rest.schemas.mail_rules import DryRunMailOut
from lekto.adapters.inbound.rest.schemas.mailboxes import (
    MailboxCreate,
    MailboxOut,
    MailboxPatch,
    MailPageOut,
    MailSummaryOut,
)
from lekto.core.domain.changes import UNSET
from lekto.core.domain.folder_intake import FolderOutcome
from lekto.core.domain.folder_rules import FolderRule
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.intake import Decider, Fallback, IntakeChannelChanges
from lekto.core.domain.intake_folders import IntakeFolderStatus
from lekto.core.domain.mail import MailboxStatus
from lekto.core.domain.mail_intake import MailOutcome
from lekto.core.domain.mail_rules import MailRule, MailRuleChanges
from lekto.core.domain.reasons import Reason, ReasonCode, because
from lekto.core.services.folder_rules import DryRunFile
from lekto.core.services.intake_folders import FilesPage, FileSummary, FileView
from lekto.core.services.mail_rules import DryRunMail
from lekto.core.services.mailboxes import MailsPage, MailSummary, MailView
from tests.builders import HOUR, NOW
from tests.contracts import intake_folders, mail_records
from tests.contracts.mailboxes import a_mailbox

MAILBOX = a_mailbox()
FOLDER = intake_folders.a_folder()


def _mail_rule(name: str) -> MailRule:
    return MailRule.create(
        mailbox_id=MAILBOX.id, changes=MailRuleChanges(name=name, user_id=UserId(new_id())), now=NOW
    )


def _folder_rule(name: str) -> FolderRule:
    return intake_folders.a_rule(FOLDER.id, name)


@dataclass(frozen=True)
class Channel:
    """One channel, as far as its answers go."""

    name: str
    answer: Callable[[Any], dict[str, Any]]  # the channel with a status, as the API shows it
    make: Callable[[], Any]  # a new channel
    status: Callable[..., Any]  # the channel's status, the shared parts as keywords
    failed: Reason  # why a run failed
    record: Callable[[], Any]  # a thing its log holds
    page: Callable[[list[Any], int, int], dict[str, Any]]  # records, total, offset: the answer
    rule: Callable[[str], Any]
    outcome: Any  # one outcome of its things
    summary: Callable[[dict[Any, int], list[Any], list[tuple[Any, int]]], dict[str, Any]]
    counted: str  # what the summary counts at a rule waiting
    dry_run: Callable[..., dict[str, Any]]  # a record and the verdict as keywords: the answer
    create: dict[str, Any]  # what a new channel needs beside its settings
    created: Callable[[dict[str, Any]], IntakeChannelChanges]  # a body of a new one: its settings
    patched: Callable[[dict[str, Any]], IntakeChannelChanges]  # a body of a change: the changes


MAIL = Channel(
    name="mail",
    answer=lambda mailbox: MailboxOut.of(mailbox).model_dump(),
    make=a_mailbox,
    status=MailboxStatus,
    failed=because(ReasonCode.MAIL_LOGIN_FAILED),
    record=lambda: mail_records.a_record(MAILBOX, 1),
    page=lambda records, total, offset: MailPageOut.of(
        MailsPage(tuple(MailView(record) for record in records), total), offset
    ).model_dump(),
    rule=_mail_rule,
    outcome=MailOutcome.NO_RULE,
    summary=lambda counts, rules, waiting: MailSummaryOut.of(
        MailSummary(counts, tuple(rules), tuple(waiting))
    ).model_dump(),
    counted="mails",
    dry_run=lambda record, **verdict: DryRunMailOut.of(DryRunMail(record, **verdict)).model_dump(),
    create={
        "name": "Household",
        "host": "imap.example.test",
        "port": 993,
        "security": "tls",
        "username": "household@example.test",
        "password": "app-password",
    },
    created=lambda body: MailboxCreate.model_validate(body).settings(),
    patched=lambda body: MailboxPatch.model_validate(body).changes(),
)
FOLDER_CHANNEL = Channel(
    name="folder",
    answer=lambda folder: IntakeFolderOut.of(folder).model_dump(),
    make=intake_folders.a_folder,
    status=IntakeFolderStatus,
    failed=because(ReasonCode.FOLDER_NOT_READABLE, path="/inbox/scanner"),
    record=lambda: intake_folders.a_record(FOLDER.id),
    page=lambda records, total, offset: FolderFilePageOut.of(
        FilesPage(tuple(FileView(record) for record in records), total), offset
    ).model_dump(),
    rule=_folder_rule,
    outcome=FolderOutcome.NO_RULE,
    summary=lambda counts, rules, waiting: FolderFileSummaryOut.of(
        FileSummary(counts, tuple(rules), tuple(waiting))
    ).model_dump(),
    counted="files",
    dry_run=lambda record, **verdict: DryRunFileOut.of(DryRunFile(record, **verdict)).model_dump(),
    create={"name": "Scanner", "path": "/inbox"},
    created=lambda body: IntakeFolderCreate.model_validate(body).settings(),
    patched=lambda body: IntakeFolderPatch.model_validate(body).changes(),
)
CHANNELS = pytest.mark.parametrize("channel", [MAIL, FOLDER_CHANNEL], ids=lambda c: c.name)


def _shared(changes: IntakeChannelChanges) -> tuple[Any, ...]:
    return (changes.interval, changes.fallback, changes.fallback_user_id, changes.enabled)


@CHANNELS
def test_settings_left_out_stay(channel: Channel) -> None:
    assert _shared(channel.patched({})) == (UNSET, UNSET, UNSET, UNSET)
    assert _shared(channel.created(channel.create)) == (UNSET, UNSET, UNSET, UNSET)


@CHANNELS
def test_the_shared_settings_become_changes(channel: Channel) -> None:
    person = new_id()
    body = {
        "interval_minutes": 15,
        "fallback": "everything",
        "fallback_user_id": str(person),
        "enabled": False,
    }
    expected = (timedelta(minutes=15), Fallback.EVERYTHING, UserId(person), False)
    assert _shared(channel.patched(body)) == expected
    assert _shared(channel.created(channel.create | body)) == expected
    assert channel.patched({"enabled": True}).enabled is True


@CHANNELS
def test_the_person_of_the_fallback_given_as_null_is_cleared(channel: Channel) -> None:
    changes = channel.patched({"fallback_user_id": None})
    assert _shared(changes) == (UNSET, UNSET, None, UNSET)
    assert channel.patched({"fallback": "nothing"}).fallback == Fallback.NOTHING


@CHANNELS
def test_the_status_shows_the_last_attempt_the_last_success_and_why_it_failed(
    channel: Channel,
) -> None:
    made = channel.make()
    made.record(
        channel.status(last_attempt_at=NOW, last_success_at=NOW - HOUR, error=channel.failed)
    )
    status = channel.answer(made)["status"]
    assert (status["last_attempt_at"], status["last_success_at"], status["error"]["code"]) == (
        NOW,
        NOW - HOUR,
        channel.failed.code,
    )


@CHANNELS
def test_a_page_of_the_log_names_the_offset_after_it(channel: Channel) -> None:
    page = channel.page([channel.record(), channel.record()], 10, 4)
    assert (len(page["items"]), page["total"], page["next_offset"]) == (2, 10, 6)
    assert channel.page([channel.record()], 5, 4)["next_offset"] is None


@CHANNELS
def test_the_summary_names_the_things_waiting_for_each_rule(channel: Channel) -> None:
    first, second = channel.rule("Erste"), channel.rule("Zweite")
    summary = channel.summary({channel.outcome: 3}, [first, second], [(first, 2), (second, 1)])
    assert summary["counts"] == {channel.outcome: 3}
    assert [rule["name"] for rule in summary["rules"]] == ["Erste", "Zweite"]
    assert [(item["rule"]["name"], item[channel.counted]) for item in summary["waiting"]] == [
        ("Erste", 2),
        ("Zweite", 1),
    ]


@CHANNELS
def test_a_dry_run_shows_what_would_become_of_a_thing(channel: Channel) -> None:
    before = new_id()
    for verdict in (
        {"matches": True, "decider": Decider.OTHER, "rule": "Davor", "rule_id": before},
        {"matches": False, "decider": Decider.NOTHING, "waiting": True},
    ):
        found = channel.dry_run(channel.record(), **verdict)
        assert (
            found["matches"],
            found["decider"],
            found["rule"],
            found["rule_id"],
            found["waiting"],
        ) == (
            verdict["matches"],
            verdict["decider"],
            verdict.get("rule"),
            verdict.get("rule_id"),
            verdict.get("waiting", False),
        )
