"""Counting and summing over documents (`.knowledge/decisions/2026-11-01-mcp.md`, decision 7)."""

from datetime import date
from decimal import Decimal

from lekto.core.domain.aggregates import FieldSum, Group, GroupBy, add_up, aggregate
from lekto.core.domain.documents import Document
from lekto.core.domain.fields import Money, decimal_text
from lekto.core.domain.ids import ContactId, FieldId, SpaceId, TagId, UserId, new_id
from tests import builders

AMOUNT, COUNT = FieldId(new_id()), FieldId(new_id())
STROM, GAS = ContactId(new_id()), ContactId(new_id())
HOME = TagId(new_id())


def bill(
    dated: date | None,
    amount: str | None,
    currency: str = "EUR",
    contact: ContactId | None = STROM,
    tags: frozenset[TagId] = frozenset(),
) -> Document:
    document = builders.document(UserId(new_id()), SpaceId(new_id()))
    document.document_date = dated
    document.contact_id = contact
    document.tag_ids = set(tags)
    if amount is not None:
        document.fields = {AMOUNT: Money(Decimal(amount), currency)}
    return document


def test_count_and_sum_per_currency() -> None:
    bills = [
        bill(date(2025, 1, 31), "80.10"),
        bill(date(2025, 2, 28), "79.90"),
        bill(date(2025, 3, 31), "12.00", "CHF"),
        bill(None, None),
    ]

    counted = aggregate(bills, None, AMOUNT)

    assert counted.total == 4
    assert counted.sums == (
        FieldSum(AMOUNT, "CHF", Decimal("12.00"), 1),
        FieldSum(AMOUNT, "EUR", Decimal("160.00"), 2),
    )
    assert counted.groups is None


def test_by_year_and_month_in_the_order_of_time_undated_last() -> None:
    bills = [
        bill(date(2025, 3, 1), "1"),
        bill(None, "2"),
        bill(date(2024, 12, 1), "3"),
        bill(date(2025, 3, 20), "4"),
    ]

    assert aggregate(bills, GroupBy.YEAR, AMOUNT).groups == (
        Group("2024", 1, (FieldSum(AMOUNT, "EUR", Decimal(3), 1),)),
        Group("2025", 2, (FieldSum(AMOUNT, "EUR", Decimal(5), 2),)),
        Group(None, 1, (FieldSum(AMOUNT, "EUR", Decimal(2), 1),)),
    )
    months = aggregate(bills, GroupBy.MONTH, None).groups
    assert months is not None
    assert [(group.key, group.count) for group in months] == [
        ("2024-12", 1),
        ("2025-03", 2),
        (None, 1),
    ]


def test_by_contact_the_largest_first_and_each_tag_of_a_document() -> None:
    bills = [
        bill(None, None, contact=GAS),
        bill(None, None, contact=STROM, tags=frozenset({HOME})),
        bill(None, None, contact=STROM),
        bill(None, None, contact=None, tags=frozenset({HOME})),
    ]

    by_contact = aggregate(bills, GroupBy.CONTACT, None).groups
    assert by_contact is not None
    assert [(group.key, group.count) for group in by_contact] == [(STROM, 2), (GAS, 1), (None, 1)]
    by_tag = aggregate(bills, GroupBy.TAG, None).groups
    assert by_tag is not None
    assert [(group.key, group.count) for group in by_tag] == [(HOME, 2), (None, 2)]


def test_a_number_field_is_added_up_as_it_is_and_other_values_are_left_out() -> None:
    counted = [bill(None, None) for _ in range(3)]
    counted[0].fields = {COUNT: Decimal("0.10")}
    counted[1].fields = {COUNT: Decimal("0.20")}
    counted[2].fields = {COUNT: "zwei"}

    assert aggregate(counted, None, COUNT).sums == (FieldSum(COUNT, None, Decimal("0.30"), 2),)


def test_add_up_exactly_by_field_and_currency() -> None:
    assert add_up(
        [
            (AMOUNT, "EUR", Decimal("0.10")),
            (AMOUNT, "EUR", Decimal("0.20")),
            (COUNT, None, Decimal(1)),
        ]
    ) == sorted(
        [FieldSum(AMOUNT, "EUR", Decimal("0.30"), 2), FieldSum(COUNT, None, Decimal(1), 1)],
        key=lambda sum: str(sum.field),
    )


def test_a_long_number_is_added_up_exactly() -> None:
    value = Decimal("1234567890123456789012345678901")  # more digits than the default context
    [sum] = add_up([(COUNT, None, value)])
    assert sum.total == value


def test_cents_on_a_large_amount_are_kept() -> None:
    values = [Decimal("99999999999999999999999999.99"), Decimal("0.01")]
    [sum] = add_up([(AMOUNT, "EUR", value) for value in values])
    assert decimal_text(sum.total) == "100000000000000000000000000.00"
