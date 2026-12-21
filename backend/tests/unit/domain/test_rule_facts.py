"""Facts in rules: the condition "fact" (its kind; `is`, `in`, `matches`,
`present`, `missing`) and what templates see of the facts (`facts`, `fact_list`)."""

from dataclasses import MISSING, fields, replace
from decimal import Decimal
from typing import Any, TypeAliasType, get_args, get_origin, get_type_hints

import pytest

from lekto.core.domain.codes import Code
from lekto.core.domain.date_trigger import DateBase, DateTrigger
from lekto.core.domain.document_facts import (
    DocumentFact,
    FactOrigin,
    FactState,
    Holder,
    HolderKind,
    HolderSource,
)
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import Money
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentTypeId, new_id
from lekto.core.domain.locations import Box
from lekto.core.domain.rule_conditions import Facts, evaluate, pattern_subjects
from lekto.core.domain.rules import (
    Action,
    AddTags,
    AskWebhook,
    Condition,
    ConditionField,
    Hide,
    Operator,
    RuleDefinition,
    StepCondition,
    Trigger,
)
from lekto.core.domain.rules_json import condition_from_json, condition_to_json
from lekto.core.domain.templates import FACT_LIST, facts_values, unknown_values
from tests.unit.domain.rules_support import ALWAYS, PAID, all_, doc, rule

K = IdentifierKind


def fact(
    kind: IdentifierKind,
    value: str,
    *,
    written: str | None = None,
    position: int | None = 0,
    origins: frozenset[FactOrigin] = frozenset({FactOrigin.PATTERN}),
    state: FactState = FactState.FOUND,
    holder: Holder | None = None,
) -> DocumentFact:
    return DocumentFact(
        kind=kind,
        value=value,
        origins=origins,
        written=written,
        position=position,
        state=state,
        holder=holder,
    )


REMINDER = (
    fact(K.INVOICE_NUMBER, "M77", written="M-77", position=10),
    fact(K.INVOICE_NUMBER, "4711", written="4711", position=40),
    fact(K.INVOICE_NUMBER, "4712", written="4712", position=60),
    fact(K.CUSTOMER_NUMBER, "887766", state=FactState.REJECTED),
    fact(K.TAX_ID, "86095742001", position=80),
)


def on(condition: Condition, kept: tuple[DocumentFact, ...] = REMINDER) -> bool | None:
    facts = Facts.of(doc(), kept_facts=kept)
    return evaluate(all_(condition), facts, {})


def fact_cond(op: Operator, value: object = None, kind: K = K.INVOICE_NUMBER) -> Condition:
    return Condition(
        field=ConditionField.FACT,
        op=op,
        value=value,  # type: ignore[arg-type]
        fact_kind=kind,
    )


def test_a_fact_condition_looks_at_the_facts_of_its_kind() -> None:
    assert on(fact_cond(Operator.PRESENT))
    assert not on(fact_cond(Operator.PRESENT, kind=K.ORDER_NUMBER))
    assert on(fact_cond(Operator.IS, "M-77"))  # as written, compared as Lekto compares
    assert not on(fact_cond(Operator.IS, "M-78"))
    assert on(fact_cond(Operator.IN, ["9999", "47 11"]))
    # A fact a person rejected does not count.
    assert on(fact_cond(Operator.MISSING, kind=K.CUSTOMER_NUMBER))


def test_a_fact_condition_is_checked_and_kept() -> None:
    for wrong in (
        {"field": ConditionField.FACT, "op": Operator.PRESENT},
        {"field": ConditionField.TEXT, "op": Operator.PRESENT, "fact_kind": K.INVOICE_NUMBER},
        {"field": ConditionField.FACT, "op": Operator.CONTAINS, "fact_kind": K.INVOICE_NUMBER},
        {
            "field": ConditionField.FACT,
            "op": Operator.IS,
            "value": "DE00",
            "fact_kind": K.IBAN,
        },
    ):
        with pytest.raises(ValidationError):
            Condition(**wrong)
    kept = fact_cond(Operator.IS, "M-77")
    assert kept.value == "M77"
    assert condition_from_json(condition_to_json(kept)) == kept
    assert condition_to_json(kept) == {
        "field": "fact",
        "op": "is",
        "value": "M77",
        "fact_kind": "invoice_number",
    }


def test_a_fact_pattern_runs_against_each_value_as_written() -> None:
    matches = fact_cond(Operator.MATCHES, "^47")
    subjects = pattern_subjects(
        [rule(AddTags(frozenset({PAID})), when=all_(matches))], doc(), None, REMINDER
    )
    # Each on its own: a pattern does not run across two values.
    assert subjects == {("fact:invoice_number", "^47", False): ("M-77", "4711", "4712")}
    wrapped = fact(K.INVOICE_NUMBER, "RE20260042", written="RE-2026/\n00\u00ad42")
    across = fact_cond(Operator.MATCHES, "^RE")
    assert pattern_subjects(
        [rule(AddTags(frozenset({PAID})), when=all_(across))], doc(), None, (wrapped,)
    ) == {("fact:invoice_number", "^RE", False): ("RE-2026/ 0042",)}
    facts = Facts.of(
        doc(),
        kept_facts=REMINDER,
        patterns={("fact:invoice_number", "^47", False): True},
    )
    assert evaluate(all_(matches), facts, {})


def test_templates_see_the_facts() -> None:
    giro = Code(
        page=1,
        format="QR Code",
        text="BCD\n002\n1\nSCT\n\nStadtwerke\nDE89370400440532013000\nEUR84.20\n\n\nStrom März",
        box=Box(0.1, 0.1, 0.1, 0.1),
    )
    values = facts_values(REMINDER, [giro])
    assert values["facts"] == {
        "invoice_number": "M-77",
        "girocode": {
            "name": "Stadtwerke",
            "iban": "DE89370400440532013000",
            "amount": Money(Decimal("84.20"), "EUR"),
            "purpose": "Strom März",
        },
    }
    listed: Any = values["fact_list"]
    assert isinstance(listed, list)
    # Not the rejected one, not a person's number.
    assert [item["value"] for item in listed] == ["M77", "4711", "4712"]
    assert listed[0] == {
        "kind": "invoice_number",
        "value": "M77",
        "written": "M-77",
        "origin": "pattern",
    }
    # On one line, a soft hyphen gone; a user's own IBAN (its holder the recipient) is left out.
    wrapped = fact(K.INVOICE_NUMBER, "RE20260042", written="RE-2026/\n00\u00ad42")
    private = fact(
        K.IBAN,
        "DE89370400440532013000",
        written="DE89 3704",
        holder=Holder(HolderKind.RECIPIENT, HolderSource.RULE),
    )
    assert facts_values([wrapped, private])["facts"] == {"invoice_number": "RE-2026/ 0042"}
    corrected = replace(REMINDER[0], origins=frozenset({FactOrigin.PATTERN, FactOrigin.PERSON}))
    origins: Any = facts_values([corrected])["fact_list"]
    assert origins[0]["origin"] == "person"
    assert facts_values([]) == {"facts": None, "fact_list": None}


def test_a_template_names_facts_a_document_can_have() -> None:
    paths = [
        "facts.invoice_number",
        "facts.girocode.amount.currency",
        "facts.girocode.iban",
        "facts",
        "facts.invoice_numbr",
        "facts.tax_id",  # a person's alone: templates never see it
        "facts.girocode.amout",
        "facts.invoice_number.x",
        "facts.refers.invoice_number",  # numbers have no roles
    ]
    assert unknown_values(paths, set()) == [
        "facts.girocode.amout",
        "facts.invoice_number.x",
        "facts.invoice_numbr",
        "facts.refers.invoice_number",
        "facts.tax_id",
    ]


ON_FACTS = {
    "facts": "Zahlung {{ facts.girocode.amount }}",
    FACT_LIST: f'Zahlung {{{{ {FACT_LIST} | map: "value" | join: ", " }}}}',
}
"""A template on the facts, for each of the two names a template has for them."""
ACTIONS: tuple[type[Action], ...] = get_args(Action.__value__)


def admits_text(kind: object) -> bool:
    """Whether a field of this type can hold a text: a text, or a value that may be one."""
    if isinstance(kind, TypeAliasType):
        return admits_text(kind.__value__)
    return kind is str or str in get_args(kind)


def plain(action: type[Action], **given: Any) -> Action:
    """The action with `given`, its texts plain and its other fields a value of their type."""
    hints = get_type_hints(action)
    values: dict[str, Any] = {}
    for field in fields(action):
        kind = hints[field.name]
        if field.name in given:
            values[field.name] = given[field.name]
        elif field.name == "type":
            continue
        elif admits_text(kind):
            values[field.name] = "nachfassen"
        elif field.default is not MISSING:
            values[field.name] = field.default
        elif field.default_factory is not MISSING:
            values[field.name] = field.default_factory()
        elif kind is DateTrigger:
            values[field.name] = DateTrigger(base=DateBase.RUN_DAY)
        elif type(None) in get_args(kind):
            values[field.name] = None
        elif get_origin(kind) is frozenset:
            (item,) = get_args(kind)
            values[field.name] = frozenset({item(new_id())})
        else:  # an id
            values[field.name] = kind(new_id())
    return action(**values)


def defined(action: Action) -> RuleDefinition:
    """A rule of this step, run on arrival (hiding after a condition step: a step follows it)."""
    return RuleDefinition(
        name="zahlung",
        conditions=ALWAYS,
        actions=(action, Hide()) if isinstance(action, StepCondition) else (action,),
        triggers=frozenset({Trigger.INGEST}),
    )


def templates(action: type[Action]) -> list[str]:
    """The texts of an action that take a template: those that take one on the facts (a name
    refuses it)."""
    found = []
    for field in fields(action):
        if field.name == "type" or not admits_text(get_type_hints(action)[field.name]):
            continue
        try:
            defined(plain(action, **{field.name: ON_FACTS["facts"]}))
        except ValidationError:
            continue
        found.append(field.name)
    return found


def test_the_templates_of_the_actions_are_found() -> None:
    assert len(ACTIONS) >= 16
    found = {(action.__name__, name) for action in ACTIONS for name in templates(action)}
    assert len(found) >= 6
    assert ("Notify", "text") in found


@pytest.mark.parametrize("action", ACTIONS, ids=lambda action: action.__name__)
def test_only_a_template_on_facts_or_an_ask_needs_the_codes(action: type[Action]) -> None:
    """Every action: with plain texts it needs the codes only if it asks a webhook (its body
    sees them); with a template on the facts in any of its templates, under either name for
    them, it needs them."""
    assert defined(plain(action)).uses_codes is (action is AskWebhook)
    for name in templates(action):
        for through, text in ON_FACTS.items():
            assert defined(plain(action, **{name: text})).uses_codes, (name, through)


def test_a_condition_on_facts_needs_no_codes() -> None:
    present = fact_cond(Operator.PRESENT)
    assert not rule(AddTags(frozenset({PAID})), when=all_(present)).definition.uses_codes


def test_a_relation_condition_looks_at_the_types_it_refers_to() -> None:
    invoice, contract = DocumentTypeId(new_id()), DocumentTypeId(new_id())

    def holds(
        op: Operator,
        value: object = None,
        referred: tuple[DocumentTypeId | None, ...] = (invoice, None),
    ) -> bool:
        condition = Condition(field=ConditionField.RELATION, op=op, value=value)  # type: ignore[arg-type]
        facts = Facts.of(doc(), referred_types=referred)
        return bool(evaluate(all_(condition), facts, {}))

    assert holds(Operator.PRESENT)
    assert holds(Operator.MISSING, referred=())
    assert holds(Operator.IS, str(invoice))
    assert not holds(Operator.IN, [str(contract)])
    with pytest.raises(ValidationError):
        Condition(field=ConditionField.RELATION, op=Operator.IS, value="Rechnung")
    kept = Condition(field=ConditionField.RELATION, op=Operator.IN, value=[str(invoice)])
    assert condition_from_json(condition_to_json(kept)) == kept
    rule_ = rule(AddTags(frozenset({PAID})), when=all_(kept))
    assert rule_.definition.references().document_types == frozenset({invoice})
