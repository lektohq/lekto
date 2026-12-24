"""A rule's steps: asking a webhook and condition steps, what a definition allows of them, their
JSON, and conditions on what a step brought."""

from typing import Any

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import Writing
from lekto.core.domain.ids import TagId, WebhookId, new_id
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.rule_conditions import Facts, evaluate
from lekto.core.domain.rules import (
    MAX_STEP_NAME,
    Action,
    AddTags,
    AskWebhook,
    Condition,
    ConditionField,
    Group,
    Missing,
    Operator,
    RuleDefinition,
    StepCondition,
    Trigger,
    check_fields,
)
from lekto.core.domain.rules_json import definition_from_json, definition_to_json
from lekto.core.domain.tasks import DEFAULT_TIMEOUT, MIN_TIMEOUT
from tests import builders, conditions
from tests.conditions import ALWAYS, all_, cond

HOOK = WebhookId(new_id())
TAG = TagId(new_id())


def on(path: str, op: Operator, value: JsonValue = None) -> Group[Condition]:
    return all_(cond(ConditionField.STEP, op, value, path=path))


def definition(*steps: Action, triggers: tuple[Trigger, ...] = (Trigger.INGEST,)) -> RuleDefinition:
    return conditions.definition("Invoices", ALWAYS, *steps, triggers=triggers)


def test_a_rule_asks_checks_the_answer_and_acts() -> None:
    rule = definition(
        AskWebhook("accounting", HOOK, timeout_seconds=120, missing=Missing.YELLOW),
        StepCondition(on("accounting.paid", Operator.IS, True)),
        AddTags(frozenset({TAG})),
    )
    assert [step.name for step in rule.asks] == ["accounting"]
    assert rule.has_steps and rule.references().webhooks == {HOOK}
    data = definition_to_json(rule)
    assert data["actions"] == [
        {
            "type": "ask_webhook",
            "name": "accounting",
            "webhook_id": str(HOOK),
            "timeout_seconds": 120,
            "missing": "yellow",
        },
        {
            "type": "condition",
            "conditions": {
                "all": [{"field": "step", "op": "is", "value": True, "path": "accounting.paid"}]
            },
        },
        {"type": "add_tags", "tag_ids": [str(TAG)]},
    ]
    assert definition_from_json(data) == rule


def test_an_ask_step_takes_defaults() -> None:
    data: dict[str, Any] = definition_to_json(definition(AskWebhook("a", HOOK)))
    data["actions"] = [{"type": "ask_webhook", "name": "a", "webhook_id": str(HOOK)}]
    (step,) = definition_from_json(data).asks
    assert (step.timeout_seconds, step.missing) == (
        DEFAULT_TIMEOUT.total_seconds(),
        Missing.RED,
    )


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: AskWebhook("Accounting", HOOK), "small letters"),
        (lambda: AskWebhook("a" * (MAX_STEP_NAME + 1), HOOK), "small letters"),
        (lambda: AskWebhook("a", HOOK, timeout_seconds=10), f"{MIN_TIMEOUT.seconds} seconds"),
        (lambda: on("1st.paid", Operator.IS, 1), "path"),
        (lambda: on("a.paid", Operator.GT, "soon"), "number .* or a date"),
        (lambda: on("a.paid", Operator.IS, float("inf")), "finite"),
        (lambda: on("a.paid", Operator.CONTAINS, True), "true or false"),
        (lambda: cond(ConditionField.STEP, Operator.IS, 1), "path"),
        (
            lambda: cond(ConditionField.TEXT, Operator.CONTAINS, "x", path="a"),
            "path",
        ),
    ],
)
def test_steps_and_step_conditions_are_checked(make: Any, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make()


@pytest.mark.parametrize(
    ("steps", "triggers", "message"),
    [
        ((AskWebhook("a", HOOK),), (Trigger.INGEST, Trigger.CHANGE), "on arrival only"),
        ((StepCondition(ALWAYS),), (Trigger.INGEST,), "at least one action"),
        (
            (StepCondition(on("a.paid", Operator.PRESENT)), AskWebhook("a", HOOK)),
            (Trigger.INGEST,),
            "no step before it is named 'a'",
        ),
        (
            (AskWebhook("a", HOOK), AskWebhook("a", HOOK)),
            (Trigger.INGEST,),
            "step a",
        ),
    ],
)
def test_a_definition_keeps_steps_in_order(
    steps: tuple[Action, ...], triggers: tuple[Trigger, ...], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        definition(*steps, triggers=triggers)


@pytest.mark.parametrize("value", [84.2, ["x", 84.2]])
def test_a_float_to_compare_with_is_refused_when_the_rule_is_saved_and_kept_after(
    value: JsonValue,
) -> None:
    """A rule saved now gives a number as text or whole; one saved before with a float still
    fits."""

    def rule(value: JsonValue) -> RuleDefinition:
        tagged = AddTags(frozenset({TAG}))
        op = Operator.IN if isinstance(value, list) else Operator.IS
        return definition(AskWebhook("a", HOOK), StepCondition(on("a.b", op, value)), tagged)

    writing = Writing(language="de", currency="EUR")
    with pytest.raises(ValidationError, match=r"actions\[1\].*as text"):
        check_fields(rule(value), {}, writing, saved=True)
    check_fields(rule(value), {}, writing)
    taken: list[JsonValue] = ["84.20", 84, ["x", "84.20"]]
    for given in taken:
        check_fields(rule(given), {}, writing, saved=True)


def test_the_head_has_no_condition_on_steps() -> None:
    with pytest.raises(ValidationError, match="belongs in a condition step"):
        RuleDefinition(
            name="x", conditions=on("a.b", Operator.PRESENT), actions=(AskWebhook("a", HOOK),)
        )


def facts(steps: dict[str, JsonValue]) -> Facts:
    return Facts.of(builders.received(), steps=steps)


ANSWER: dict[str, JsonValue] = {
    "a": {
        "paid": True,
        "amount": 12.5,
        "status": "Booked",
        "due": "2026-11-01",
        "receipt": 12345678901234567,
        "total": "12345678901234567.25",
        "code": "007",
        "items": ["x", 2],
        "none": None,
    }
}


@pytest.mark.parametrize(
    ("path", "op", "value", "holds"),
    [
        ("a.paid", Operator.IS, True, True),
        ("a.paid", Operator.IS, 1, False),
        ("a.amount", Operator.IS, "12.50", True),
        ("a.amount", Operator.IN, ["7", "12.5"], True),
        ("a.amount", Operator.IS, "12,5", False),
        ("a.amount", Operator.IS, 12.50, True),  # as a rule saved before has it
        ("a.amount", Operator.GT, "12.4", True),
        ("a.amount", Operator.GT, 12, True),
        ("a.amount", Operator.LT, 12, False),
        ("a.amount", Operator.GT, "2026-10-31", False),
        # Every digit counts, of a whole number and of one the answer gives as text.
        ("a.receipt", Operator.IS, "12345678901234567", True),
        ("a.receipt", Operator.IS, "12345678901234568", False),
        ("a.total", Operator.IS, "12345678901234567.25", True),
        ("a.total", Operator.LT, "12345678901234567.26", True),
        ("a.total", Operator.GT, "12345678901234567.25", False),
        # A text is no number unless it is ordered.
        ("a.code", Operator.IS, "7", False),
        ("a.code", Operator.IS, "007", True),
        ("a.code", Operator.GT, "6", True),
        ("a.code", Operator.CONTAINS, 7, True),
        ("a.paid", Operator.GT, "0", False),
        ("a.status", Operator.IS, "booked", True),
        ("a.status", Operator.IN, ["open", "BOOKED"], True),
        ("a.status", Operator.CONTAINS, "ook", True),
        ("a.due", Operator.GT, "2026-10-31", True),
        ("a.due", Operator.LT, "2026-10-31", False),
        ("a.items", Operator.CONTAINS, "x", True),
        ("a.items", Operator.CONTAINS, "2", True),
        ("a.items.1", Operator.IS, 2, True),
        ("a.items.5", Operator.PRESENT, None, False),
        ("a.none", Operator.MISSING, None, True),
        ("a.gone", Operator.MISSING, None, True),
        ("b", Operator.PRESENT, None, False),
        ("a.status.deeper", Operator.PRESENT, None, False),
    ],
)
def test_a_condition_on_what_a_step_brought(
    path: str, op: Operator, value: JsonValue, holds: bool
) -> None:
    assert evaluate(on(path, op, value), facts(ANSWER), {}) is holds
