"""Stored reasons this version cannot read (`reasons.read_reason`): every column that keeps
one, found in the tables, and that no other module of the adapter reads reasons by itself."""

import re
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from lekto.adapters.outbound import sql
from lekto.adapters.outbound.sql import Database
from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.repositories import stored_reason, stored_reasons
from lekto.core import services
from lekto.core.domain.bulk import BulkAction, BulkKind, BulkOperation
from lekto.core.domain.documents import RuleReview
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.mail import MailAction, MailStep, StepOutcome
from lekto.core.domain.mail_rules import MailRule, MailRuleChanges
from lekto.core.domain.pipeline import Node, NodeResult, Outcome
from lekto.core.domain.reasons import (
    Reason,
    ReasonCode,
    because,
    read_reason,
    reasons_to_json,
    written,
)
from lekto.core.domain.webhooks import DeliveryOutcome
from lekto.core.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from lekto.core.services.classification.signals import ABSTAINED_REASON, abstained, abstained_reason
from tests import builders
from tests.builders import NOW
from tests.contracts import intake_folders, mail_records, mailboxes, rules, webhooks
from tests.contracts.unit_of_work import owner_with_space

NEWER = "code_of_a_newer_version"

NAMED = re.compile(r"(^|_)(reasons?|error|skipped|failed)$")
"""How a JSON column that is a reason, or a list of them, is named."""

WITHIN = {("documents", "reviews"), ("mail_records", "steps")}
"""The columns that keep a reason as a part of something else."""

TEXT_BESIDE = {
    ("processing_log", "reasons"): "reason",
    ("rules", "disabled_reasons"): "disabled_reason",
    ("webhook_deliveries", "reason"): "error",
}
"""The columns whose reasons have their English text in a column beside them."""

type Load = Callable[[UnitOfWork], Awaitable[Any]]
type Break = Callable[[dict[str, Any]], dict[str, Any]]


def a_newer_code(reason: dict[str, Any]) -> dict[str, Any]:
    return {**reason, "code": NEWER}


def other_parameters(reason: dict[str, Any]) -> dict[str, Any]:
    return {**reason, "params": {"of_a_newer_version": 1}}


def a_reason(what: str) -> Reason:
    return because(ReasonCode.MAIL_RULE_UNREADABLE, detail=what)


def unreadable(reason: Reason, code: str) -> Reason:
    """What is read for `reason` stored with `code` and no text."""
    return replace(
        written(f"a reason this version of Lekto cannot read: {code}"),
        subject=reason.subject,
        rule=reason.rule,
        field=reason.field,
    )


async def _stored_everywhere(uow_factory: UnitOfWorkFactory) -> dict[str, Load]:
    """One row in each table that keeps a reason, with one in each of its columns; how to load
    the row, per table."""
    owner, space = await owner_with_space(uow_factory)
    document = builders.processed(owner, space)
    rule = rules.global_rule(owner)
    document.ask_review([RuleReview(a_reason("review").by_rule("Audit"), rule.id, 1, NOW)], NOW)
    rule.disable(NOW, a_reason("rule"))
    applied = rules.application(rule, owner)
    applied.skipped.append((applied.documents[0], a_reason("applied")))
    bulk = BulkOperation.create(
        user_id=owner.id,
        action=BulkAction(kind=BulkKind.CONFIRM),
        documents=(document.id,),
        now=NOW,
    )
    bulk.skipped.append((document.id, a_reason("bulk")))
    run = builders.node_run(
        document,
        Node.JUDGE,
        NodeResult(outcome=Outcome.UNCERTAIN, reasons=(a_reason("node"),), confidence=0.4),
    )

    webhook = webhooks.a_webhook(owner)
    webhook.active, webhook.disabled_reason = False, a_reason("webhook")
    unsent = a_reason("delivery")
    delivery = replace(
        webhooks.a_delivery(webhook, outcome=DeliveryOutcome.DROPPED),
        error=unsent.text,
        reason=unsent,
    )
    task = builders.task()
    task.reason = a_reason("task")

    mailbox = mailboxes.a_mailbox()
    mailbox.fallback_reason = a_reason("fallback")
    mailbox.status = replace(
        mailbox.status,
        error=a_reason("error"),
        skipped=a_reason("skipped"),
        step_failed=a_reason("step"),
    )
    mail_rule = MailRule.create(
        mailbox_id=mailbox.id, changes=MailRuleChanges(name="Strom", user_id=owner.id), now=NOW
    )
    mail_rule.pause(a_reason("mail rule"), now=NOW)
    mail = mail_records.a_record(
        mailbox,
        1,
        reason=a_reason("mail"),
        steps=(
            StepOutcome(MailStep(MailAction.READ)),
            StepOutcome(MailStep(MailAction.TRASH), a_reason("trash")),
        ),
    )

    folder = intake_folders.a_folder()
    folder.fallback_reason = a_reason("fallback")
    folder.status = replace(folder.status, error=a_reason("error"), file_failed=a_reason("file"))
    folder_rule = intake_folders.a_rule(folder.id)
    folder_rule.pause(a_reason("folder rule"), now=NOW)
    file = intake_folders.a_record(folder.id, reason=a_reason("record"))

    async with uow_factory() as uow:
        await uow.documents.add(document)
        await uow.processing_log.append(run)
        await uow.rules.add(rule)
        await uow.rule_applications.add(applied)
        await uow.bulk_operations.add(bulk)
        await uow.webhooks.add(webhook)
        await uow.webhooks.add_delivery(delivery)
        await uow.tasks.add(task)
        await uow.mailboxes.add(mailbox)
        await uow.mail_rules.add(mail_rule)
        await uow.mail_records.add(mail)
        await uow.intake_folders.add(folder)
        await uow.folder_rules.add(folder_rule)
        await uow.folder_records.put(file)
        await uow.commit()
    return {
        "documents": lambda uow: uow.documents.get(document.id),
        "processing_log": lambda uow: uow.processing_log.list_for(document.id),
        "rules": lambda uow: uow.rules.get(rule.id),
        "rule_applications": lambda uow: uow.rule_applications.get(applied.id),
        "bulk_operations": lambda uow: uow.bulk_operations.get(bulk.id),
        "webhooks": lambda uow: uow.webhooks.list_all(),
        "webhook_deliveries": lambda uow: uow.webhooks.deliveries(webhook.id),
        "tasks": lambda uow: uow.tasks.get(task.id),
        "mailboxes": lambda uow: uow.mailboxes.list_all(),
        "mail_rules": lambda uow: uow.mail_rules.list_all(),
        "mail_records": lambda uow: uow.mail_records.page(mailbox.id),
        "intake_folders": lambda uow: uow.intake_folders.list_all(),
        "folder_rules": lambda uow: uow.folder_rules.list_all(),
        "folder_records": lambda uow: uow.folder_records.page(folder.id),
    }


def _json_columns() -> list[sa.Column[Any]]:
    return [
        column
        for table in t.metadata.sorted_tables
        for column in table.columns
        if isinstance(column.type, sa.JSON)
    ]


def _broken(value: Any, change: Break, found: list[Reason]) -> Any:
    """`value` with each reason in it changed; `found` gets them as they were."""
    if isinstance(value, dict):
        if value.get("code") in set(ReasonCode) and "params" in value:
            found.append(Reason.from_json(value))
            return change(value)
        return {key: _broken(item, change, found) for key, item in value.items()}
    if isinstance(value, list):
        return [_broken(item, change, found) for item in value]
    return value


def _without_reasons(value: Any, found: list[Reason]) -> Any:
    """`value` as plain data without its reasons; `found` gets them, in order."""
    if isinstance(value, Reason):
        found.append(value)
        return "a reason"
    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: _without_reasons(getattr(value, item.name), found) for item in fields(value)
        }
    if isinstance(value, Mapping):
        return {key: _without_reasons(item, found) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_without_reasons(item, found) for item in value]
    return value


async def _read(uow_factory: UnitOfWorkFactory, load: Load) -> tuple[Any, list[Reason]]:
    found: list[Reason] = []
    async with uow_factory() as uow:
        return _without_reasons(await load(uow), found), found


@pytest.mark.parametrize("change", [a_newer_code, other_parameters])
async def test_a_reason_that_cannot_be_read_stays_one_in_every_column(
    database: Database, uow_factory: UnitOfWorkFactory, change: Break
) -> None:
    """In each column that keeps a reason, one this version cannot read loads with all else of
    its row, and is still a reason: as the English text beside it, or naming its code."""
    loads = await _stored_everywhere(uow_factory)
    seen: set[tuple[str, str]] = set()
    for column in _json_columns():
        table, place = column.table, (column.table.name, column.name)
        async with database.reading() as connection:
            stored = (await connection.execute(sa.select(column))).scalars().all()
        kept: list[Reason] = []
        broken = [_broken(value, change, kept) for value in stored]
        if not kept:
            continue
        seen.add(place)
        assert len(stored) == 1, place
        beside = TEXT_BESIDE.get(place)
        before, reasons = await _read(uow_factory, loads[table.name])

        async def write(values: dict[str, Any], table: Any = table) -> None:
            async with database.writing() as connection:
                await connection.execute(sa.update(table).values(values))

        def as_read(reason: Reason) -> Reason:
            return unreadable(reason, change(reason.to_json())["code"])

        with_text = beside is not None or place == ("rule_applications", "skipped")
        await write({column.name: broken[0]})
        after, read = await _read(uow_factory, loads[table.name])
        assert after == before, place
        assert read == [
            item if item not in kept else written(item.text) if with_text else as_read(item)
            for item in reasons
        ], place

        if beside is not None:
            async with database.reading() as connection:
                text = (await connection.execute(sa.select(table.c[beside]))).scalar_one()
            await write({beside: None})
            _, read = await _read(uow_factory, loads[table.name])
            assert read == [as_read(item) for item in reasons], place
            await write({beside: text})
        await write({column.name: stored[0]})

    named = {(c.table.name, c.name) for c in _json_columns() if NAMED.search(c.name)}
    assert not named & WITHIN
    assert seen == named | WITHIN, "a column with a reason that _stored_everywhere leaves out"
    assert len(seen) == 20


def _modules() -> Iterator[tuple[str, str]]:
    for path in sorted(Path(sql.__file__).parent.glob("*.py")):
        yield path.name, path.read_text(encoding="utf-8")


def test_only_the_helpers_of_the_repositories_read_reasons() -> None:
    reading = re.compile(r"\bReason\.from_json\b|\breasons_from_json\b")
    assert [name for name, code in _modules() if reading.search(code)] == ["repositories.py"]


def test_the_services_read_a_reason_of_the_log_with_what_a_newer_version_wrote() -> None:
    files = sorted(Path(services.__file__).parent.rglob("*.py"))
    assert len(files) > 50
    assert not [
        path.name for path in files if "Reason.from_json" in path.read_text(encoding="utf-8")
    ]


def test_a_signal_that_abstained_for_a_newer_reason_says_it_as_written() -> None:
    output = abstained(a_reason("x")).output
    newer = {**output, ABSTAINED_REASON: a_newer_code(a_reason("x").to_json())}
    assert abstained_reason(output) == a_reason("x")
    assert abstained_reason(newer) == written(a_reason("x").text)
    assert abstained_reason({}) is None


def test_none_stays_none_and_a_readable_reason_is_read() -> None:
    reason = a_reason("x").by_rule("Audit")
    assert stored_reason(None) is None
    assert stored_reason(None, "a text") is None
    assert stored_reason(reason.to_json(), "a text") == reason
    assert stored_reasons(None, None) == ()
    assert stored_reasons([], None) == ()
    assert stored_reasons(None, "a text") == (written("a text"),)
    assert stored_reasons(reasons_to_json([reason, reason]), reason.text) == (reason, reason)


def test_a_reason_that_names_its_code_keeps_its_subject_rule_and_field() -> None:
    reason = replace(a_reason("x"), subject="scan.pdf", rule="Audit", field="amount")
    read = read_reason(a_newer_code(reason.to_json()))
    assert (read.subject, read.rule, read.field) == ("scan.pdf", "Audit", "amount")


@pytest.mark.parametrize("value", ["text", 7, [], {}, {"code": None}, {"code": NEWER, "params": 1}])
def test_whatever_is_stored_as_a_reason_is_read_as_one(value: JsonValue) -> None:
    assert read_reason(value).code is ReasonCode.TEXT
    assert read_reason(value, "a text") == written("a text")
    assert stored_reasons([value], None) == (read_reason(value),)
