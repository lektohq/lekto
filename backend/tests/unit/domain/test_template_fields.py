"""Fields computed from a template (`domain.template_fields`): what a template reads, cycles,
the order and the computing.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import date
from decimal import Decimal

import pytest

from lekto.adapters.outbound.liquid import LiquidTemplateRenderer
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldDefinition, FieldType, Money
from lekto.core.domain.ids import DocumentTypeId, FieldId, new_id
from lekto.core.domain.master_data import Assignment, Tag, TagScope
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.template_fields import (
    Reads,
    compute,
    computing_order,
    cycle,
    reads,
    unknown_reads,
)
from lekto.core.domain.templates import TemplateValue
from tests import builders

RENDERER = LiquidTemplateRenderer(locale="de", currency="EUR")
INVOICE = DocumentTypeId(new_id())
REMINDER = DocumentTypeId(new_id())
KEYS = {INVOICE: "rechnung", REMINDER: "mahnung"}


def field(
    name: str,
    template: str | None = None,
    data_type: FieldType = FieldType.AMOUNT,
    types: frozenset[DocumentTypeId] | None = None,
) -> FieldDefinition:
    return FieldDefinition.create(
        name=name,
        data_type=data_type,
        now=builders.NOW,
        document_type_ids=types,
        assignment=Assignment.TEMPLATE if template else Assignment.AUTO,
        template=template,
    )


def reading(*fields: FieldDefinition) -> dict[FieldId, Reads]:
    return {
        item.id: reads(item.template, RENDERER.check(item.template))
        for item in fields
        if item.template is not None
    }


def test_a_template_field_has_a_template_and_only_it() -> None:
    with pytest.raises(ValidationError) as raised:
        field("Netto", template=" ")
    assert raised.value.reason is not None
    assert raised.value.reason.code is ReasonCode.TEMPLATE_FIELD_NEEDS_TEMPLATE
    with pytest.raises(ValidationError) as raised:
        FieldDefinition.create(
            name="Netto", data_type=FieldType.AMOUNT, now=builders.NOW, template="{{ x }}"
        )
    assert raised.value.reason is not None
    assert raised.value.reason.code is ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS
    net = field("Netto", "{{ field.brutto }}")
    net.assign(Assignment.MANUAL)
    assert (net.assignment, net.template, net.is_computed) == (Assignment.MANUAL, None, False)
    net.assign(Assignment.TEMPLATE, "{{ field.brutto | divided_by: 1.19 }}")
    assert net.is_computed and not net.is_read


def test_a_tag_is_never_computed() -> None:
    with pytest.raises(ValidationError) as raised:
        Tag.create(
            name="Steuer", scope=TagScope.DOCUMENT, now=builders.NOW, assignment=Assignment.TEMPLATE
        )
    assert raised.value.reason is not None
    assert raised.value.reason.code is ReasonCode.TEMPLATE_FIELDS_ONLY


def test_what_a_template_reads() -> None:
    template = (
        "{{ field.brutto | minus: series.previous.field.summe }}"
        "{{ related.rechnung.field.betrag }}"
        "{% for m in related_list.mahnung %}{{ m.field['gebuehr'] }}{% endfor %}"
    )
    read = reads(template, RENDERER.check(template))
    assert read == Reads(
        own=frozenset({"brutto"}),
        types=frozenset({"rechnung", "mahnung"}),
        keys=frozenset({"brutto", "betrag", "gebuehr"}),
        series=True,
    )
    assert read.others


def test_unknown_reads() -> None:
    paths = RENDERER.check(
        "{{ field.netto }}{{ field.x }}{{ related.vertrag.title }}{{ related.rechnung.title }}"
        "{{ series.next.title }}{{ series.previous.title }}{{ steps.a }}{{ document_date }}"
    )
    assert unknown_reads(paths, {"netto"}, {"rechnung"}) == [
        "field.x",
        "related.vertrag.title",
        "series.next.title",
        "steps.a",
    ]


def test_a_template_field_reads_nothing_only_editors_see() -> None:
    paths = RENDERER.check(
        "{{ resubmission }}{{ resubmission_note }}{{ related.rechnung.resubmission }}"
        "{{ related_list.rechnung[0].resubmission_note }}"
        "{{ related_list.rechnung.first.resubmission }}"
        "{{ series.previous['resubmission_note'] }}{{ related.rechnung.field.resubmission }}"
        "{{ series.previous.title }}"
    )
    assert unknown_reads(paths, {"resubmission"}, {"rechnung"}) == [
        "related.rechnung.resubmission",
        "related_list.rechnung.first.resubmission",
        "related_list.rechnung[0].resubmission_note",
        "resubmission",
        "resubmission_note",
        "series.previous.resubmission_note",
    ]


def test_cycles() -> None:
    gross = field("Brutto", "{{ field.netto | times: 1.19 }}")
    net = field("Netto", "{{ field.brutto | divided_by: 1.19 }}")
    found = cycle([gross, net], reading(gross, net), KEYS)
    assert found is not None and {item.name for item in found} == {"Brutto", "Netto"}
    itself = field("Summe", "{{ field.summe }}")
    assert cycle([itself], reading(itself), KEYS) == [itself]


def test_a_running_sum_over_the_series_is_no_cycle() -> None:
    total = field("Summe", "{{ field.betrag | plus: series.previous.field.summe | default: 0 }}")
    assert cycle([total], reading(total), KEYS) is None


def test_a_cycle_through_related_documents() -> None:
    open_ = field("Offen", "{{ related.mahnung.field.gebuehr }}", types=frozenset({INVOICE}))
    fee = field("Gebuehr", "{{ related.rechnung.field.offen }}", types=frozenset({REMINDER}))
    found = cycle([open_, fee], reading(open_, fee), KEYS)
    assert found is not None and {item.name for item in found} == {"Offen", "Gebuehr"}
    itself = field("Rest", "{{ related.rechnung.field.rest }}", types=frozenset({INVOICE}))
    assert cycle([itself], reading(itself), KEYS) == [itself]
    other_type = field("Rest", "{{ related.mahnung.field.rest }}", types=frozenset({INVOICE}))
    assert cycle([other_type], reading(other_type), KEYS) is None


def test_the_order_follows_what_they_read() -> None:
    gross = field("Brutto")
    vat = field("Steuer", "{{ field.brutto | minus: field.netto }}")
    net = field("Netto", "{{ field.brutto | divided_by: 1.19 | round: 2 }}")
    assert [item.name for item in computing_order([gross, vat, net], reading(vat, net))] == [
        "Netto",
        "Steuer",
    ]


def test_computing() -> None:
    gross = field("Brutto")
    net = field("Netto", "{{ field.brutto.amount | divided_by: 1.19 | round: 2 }}")
    due = field("Zahlbar bis", "{{ document_date | shift: '14 days' }}", FieldType.DATE)
    later = field("Kündbar bis", "{{ field.laufzeit.end | shift: '-3 months' }}", FieldType.DATE)
    words = field("Hinweis", "{{ title }}", FieldType.DATE)
    nothing = field("Leer", "{% if false %}1{% endif %}", FieldType.NUMBER)
    typed = field("Nur Mahnung", "{{ title }}", FieldType.TEXT, frozenset({REMINDER}))
    fields = [gross, net, due, later, words, nothing, typed]
    values: dict[str, TemplateValue] = {
        "title": "Rechnung 11/2026",
        "document_date": date(2026, 11, 11),
        "field": {"brutto": Money(Decimal("119.00"), "EUR")},
    }
    result = compute(fields, reading(*fields), INVOICE, values, RENDERER.render, RENDERER.writing)
    assert result.values == {
        net.id: Money(Decimal("100.00"), "EUR"),
        due.id: date(2026, 11, 25),
        later.id: None,
        words.id: None,
        nothing.id: None,
    }
    assert {id: (reason.code, reason.params) for id, reason in result.empty.items()} == {
        later.id: (
            ReasonCode.TEMPLATE_FIELD_MISSING,
            {"field": "Kündbar bis", "value": "field.laufzeit"},
        ),
        words.id: (
            ReasonCode.TEMPLATE_FIELD_FAILED,
            {
                "field": "Hinweis",
                "error": "its template wrote 'Rechnung 11/2026', no date",
            },
        ),
        nothing.id: (
            ReasonCode.TEMPLATE_FIELD_FAILED,
            {"field": "Leer", "error": "its template wrote nothing"},
        ),
    }


def test_a_template_field_sees_those_computed_before_it() -> None:
    net = field("Netto", "{{ field.brutto | divided_by: 1.19 | round: 2 }}", FieldType.NUMBER)
    vat = field("Steuer", "{{ field.brutto | minus: field.netto }}", FieldType.NUMBER)
    values = {"field": {"brutto": Decimal("119")}}
    result = compute([vat, net], reading(vat, net), None, values, RENDERER.render, RENDERER.writing)
    assert result.values == {net.id: Decimal("100.0"), vat.id: Decimal("19.0")}
