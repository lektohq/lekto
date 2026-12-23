from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.documents import Document
from lekto.core.domain.fields import FieldDefinition, FieldType, Money, Url, template_key
from lekto.core.domain.ids import SpaceId, UserId, new_id
from lekto.core.domain.resubmission import Resubmission
from lekto.core.domain.retention import KEPT_FOR_GOOD, Retention, RetentionOrigin
from lekto.core.domain.templates import (
    EDITORS_ONLY,
    TemplateValue,
    template_values,
    unknown_values,
    writing_templates,
)
from tests import builders


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("LA_Brutto", "la_brutto"),
        ("Fällig am", "faellig_am"),
        ("Straße", "strasse"),
        ("Café-Nr.", "cafe_nr"),
        ("  Rechnungs  Nummer ", "rechnungs_nummer"),
        ("2. Mahnung", "f_2_mahnung"),
        ("€", "field"),
    ],
)
def test_a_field_s_key_in_templates(name: str, key: str) -> None:
    assert template_key(name) == key
    definition = FieldDefinition.create(name=name, data_type=FieldType.TEXT, now=builders.NOW)
    assert definition.key == key


@pytest.mark.parametrize(("zone", "at", "day"), builders.ARRIVALS)
def test_the_values_of_a_document(zone: ZoneInfo, at: datetime, day: date) -> None:
    """The day it came in (`added`) in the zone."""
    document = builders.document(UserId(new_id()), SpaceId(new_id()), filename="Scan 2026-03.pdf")
    document.created_at = at
    amount = FieldDefinition.create(name="LA_Brutto", data_type=FieldType.AMOUNT, now=builders.NOW)
    link = FieldDefinition.create(name="Portal", data_type=FieldType.LINK, now=builders.NOW)
    empty = FieldDefinition.create(name="Netto", data_type=FieldType.AMOUNT, now=builders.NOW)
    values = template_values(
        document,
        zone=zone,
        editor=True,
        contact="Stadtwerke",
        document_type=None,
        space="Privat",
        uploaded_by="john",
        tags=["strom", "Gas"],
        document_date=date(2026, 3, 31),
        fields=[
            (amount, Money(Decimal("3650.00"), "EUR")),
            (link, Url("https://example.org/a")),
            (empty, None),
        ],
        contact_groups=["Versorger", "Arbeitgeber"],
    )
    assert values == {
        "title": document.title,
        "filename": "Scan 2026-03",
        "original_filename": "Scan 2026-03.pdf",
        "contact": "Stadtwerke",
        "document_date": date(2026, 3, 31),
        "added": day,
        "tags": ["Gas", "strom"],
        "contact_groups": ["Arbeitgeber", "Versorger"],
        "document_type_groups": [],
        "space": "Privat",
        "uploaded_by": "john",
        "channel": document.channel.value,
        "field": {"la_brutto": Money(Decimal("3650.00"), "EUR"), "portal": "https://example.org/a"},
    }
    # Not there, not None: a template tests it, writing it is a missing value.
    assert "document_type" not in values and "pages" not in values


def bare_values(document: Document, *, editor: bool = True) -> dict[str, TemplateValue]:
    """The values of `document` without names, tags or fields."""
    return template_values(
        document,
        zone=builders.ZONE,
        editor=editor,
        contact=None,
        document_type=None,
        space=None,
        uploaded_by=None,
        tags=[],
        document_date=None,
        fields=[],
    )


def test_who_only_reads_the_document_sees_no_resubmission() -> None:
    document = builders.document(UserId(new_id()), SpaceId(new_id()))
    day = date(2027, 1, 15)
    document.resubmit(
        Resubmission(day=day, note="Kündigung prüfen", at=builders.NOW, by=UserId(new_id())),
        builders.NOW,
    )
    shown = bare_values(document)
    assert (shown["resubmission"], shown["resubmission_note"]) == (day, "Kündigung prüfen")
    read = bare_values(document, editor=False)
    assert not set(EDITORS_ONLY) & set(read)
    assert read == {name: value for name, value in shown.items() if name not in EDITORS_ONLY}


def test_a_document_kept_for_good_has_no_retain_until() -> None:
    document = builders.document(UserId(new_id()), SpaceId(new_id()))

    def kept(until: date) -> TemplateValue | None:
        by_hand = Retention(
            until=until, origin=RetentionOrigin.MANUAL, by=UserId(new_id()), at=builders.NOW
        )
        document.set_retention(by_hand, builders.NOW)
        return bare_values(document).get("retain_until")

    assert kept(date(2036, 12, 31)) == date(2036, 12, 31)
    assert kept(KEPT_FOR_GOOD) is None


def test_the_template_that_writes_each_value() -> None:
    values: dict[str, TemplateValue] = {
        "contact": "Stadtwerke",
        "tags": ["Strom", "Steuer"],
        "pages": 2,
        "field": {"la_brutto": Money(Decimal("3650.00"), "EUR"), "notiz": "x"},
    }
    assert writing_templates(values) == {
        "contact": "{{ contact }}",
        "tags": "{{ tags | join: ', ' }}",
        "pages": "{{ pages }}",
        "field.la_brutto": "{{ field.la_brutto }}",
        "field.notiz": "{{ field.notiz }}",
    }


def test_unknown_values() -> None:
    paths = {"contact", "field.la_brutto.amount", "field.brutto", "kontakt", "tags"}
    assert unknown_values(paths, {"la_brutto"}) == ["field.brutto", "kontakt"]
    assert unknown_values({"field"}, set()) == ["field"]
