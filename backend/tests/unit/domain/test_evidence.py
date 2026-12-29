"""Reading a text: normalising it, its dates, numbers, amounts, currencies and periods.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import date
from decimal import Decimal

import pytest

from lekto.core.domain.evidence import (
    DocumentText,
    amounts_in,
    contains,
    currencies_in,
    dates_in,
    normalise,
    numbers_in,
    periods_in,
    read_amount,
    read_date,
    read_number,
    read_period,
    truth_value,
)
from lekto.core.domain.periods import Period


def test_normalise() -> None:
    text = "**Rechnungs-\nnummer:**  4711\u00a0| Straße\tGROSS ﬁ #"
    assert normalise(text) == "rechnungsnummer: 4711 strasse gross fi"


def test_normalise_keeps_the_gaps_between_columns_and_the_line_ends_where_asked() -> None:
    text = "Kd-Nr. 4711        -86,00\n      Seite\t2  **3**\n\n4"
    assert normalise(text, columns=True) == "kd-nr. 4711\t-86,00\nseite\t2\t3\n4"
    # The same text at the same places.
    assert normalise(text, columns=True).replace("\t", " ").replace("\n", " ") == normalise(text)


@pytest.mark.parametrize(
    "written",
    [
        "31.03.2026",
        "31.3.2026",
        "31.03.26",
        "31/03/2026",
        "31-03-2026",
        "2026-03-31",
        "2026/03/31",
        "31. März 2026",
        "31. Maerz 2026",
        "31 Mär. 2026",
        "31. Mrz. 2026",
        "31st March 2026",
        "March 31, 2026",
        "Mar 31st 2026",
    ],
)
def test_dates_in_every_usual_notation(written: str) -> None:
    assert date(2026, 3, 31) in dates_in(normalise(f"Datum: {written}, Seite 1"))


def test_dates_need_a_whole_date() -> None:
    found = dates_in(normalise("Version 1.2.3.4, Zeitraum 03/2026, Konto 12.34.5678, 31.02.2026"))
    assert found == set()


def test_a_two_digit_year_gives_both_readings() -> None:
    # No fixed year divides the centuries.
    assert dates_in("01.02.69 01.02.70") == {
        date(1969, 2, 1),
        date(2069, 2, 1),
        date(1970, 2, 1),
        date(2070, 2, 1),
    }
    assert dates_in("29.02.00") == {date(2000, 2, 29)}  # 1900 was no leap year


def test_a_full_date_matches_its_two_digit_form() -> None:
    receipt = DocumentText("Kassenbon 12.03.24 14:02")
    assert receipt.has_date(date(2024, 3, 12))
    assert read_date("2024-03-12", receipt) == date(2024, 3, 12)


def test_a_two_digit_year_takes_the_reading_nearest_to_when_the_document_came_in() -> None:
    assert read_date("12.03.79", received=date(2080, 1, 15)) == date(2079, 3, 12)
    assert read_date("12.03.79", received=date(2026, 10, 5)) == date(1979, 3, 12)
    due = DocumentText("zahlbar bis 15.01.27")
    assert read_date("15.01.27", due, received=date(2026, 10, 5)) == date(2027, 1, 15)
    # The text decides before the day it came in does.
    assert read_date("15.01.27", DocumentText("Geburtstag 15.01.1927")) == date(1927, 1, 15)
    # Neither text nor the day it came in: no guess.
    assert read_date("12.03.79") is None


@pytest.mark.parametrize(
    ("written", "number"),
    [
        ("1.234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1 234,56", "1234.56"),
        ("1'234.56", "1234.56"),
        ("84,20", "84.2"),
        ("84.20", "84.2"),
        ("-84,20", "84.2"),
        ("2026", "2026"),
        ("1.000.000", "1000000"),
        ("0,125", "0.125"),
    ],
)
def test_numbers_in_german_and_english_notation(written: str, number: str) -> None:
    assert Decimal(number) in numbers_in(normalise(f"Betrag {written} EUR"))


def test_ambiguous_numbers_have_both_readings() -> None:
    assert {Decimal("1234"), Decimal("1.234")} <= numbers_in("1.234")


def test_dates_and_odd_groups_are_no_numbers() -> None:
    found = numbers_in(normalise("31.03.2026 1.23.456 12,3,4"))
    assert Decimal("31.03") not in found
    assert Decimal("123456") not in found


@pytest.mark.parametrize(
    ("written", "amount"),
    [
        ("620,00", "620"),
        ("1.234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("620 €", "620"),
        ("€620", "620"),
        ("EUR 620", "620"),
        ("620 Euro", "620"),
        ("620,-", "620"),
        ("620,\u2013 EUR", "620"),  # en dash
    ],
)
def test_amounts_as_amounts(written: str, amount: str) -> None:
    assert Decimal(amount) in amounts_in(normalise(f"Gesamt-Brutto {written}"))


@pytest.mark.parametrize("written", ["620", "1.234", "Kto.-Nr.: 620", "84,2", "Seite 620"])
def test_a_bare_number_is_no_amount(written: str) -> None:
    assert amounts_in(normalise(f"Gesamt-Brutto\n{written}\nNetto")) == set()


@pytest.mark.parametrize(
    ("written", "code"),
    [
        ("84,20 €", "EUR"),
        ("EUR 84,20", "EUR"),
        ("84,20 Euro", "EUR"),
        ("$84.20", "USD"),
        ("US$ 84.20", "USD"),
        ("84.20 USD", "USD"),
        ("£84.20", "GBP"),
        ("CHF 84.20", "CHF"),
        ("Fr. 84.20", "CHF"),
        ("84,20 kr", "SEK"),
    ],
)
def test_currencies(written: str, code: str) -> None:
    assert code in currencies_in(normalise(written))


def test_currency_not_shown() -> None:
    assert "USD" not in currencies_in(normalise("Betrag 84,20 €"))
    # Three-letter words that are no ISO 4217 code.
    assert currencies_in(normalise("bis den Sie von")) == set()


def test_contains() -> None:
    text = normalise("Mueller GmbH, IBAN DE12 3456 7890 1234 5678 90, Straße 1")
    assert contains(text, "Mueller GmbH")
    assert contains(text, "Müller GmbH")
    assert contains(text, "STRASSE 1")
    assert contains(text, "DE12345678901234567890")
    assert not contains(text, "Meier")
    assert not contains(text, "  ")
    assert not contains(normalise("1 2 3 4"), "1234")  # short values need their spaces
    assert not contains(normalise("Rechnung Z-3141"), "Z-3")  # whole words only
    assert not contains(normalise("vom 31.03.2026"), "31")
    assert contains(normalise("Rechnung Z-3141, bezahlt"), "Z-3141")


def test_document_text() -> None:
    facts = DocumentText("Rechnung vom 31.03.2026 über 84,20 €")
    assert facts.has_date(date(2026, 3, 31))
    assert not facts.has_date(date(2026, 3, 30))
    assert facts.has_number(Decimal("84.20"))
    assert facts.has_number(Decimal("-84.2"))
    assert facts.has_currency("EUR")
    assert facts.contains("rechnung")


@pytest.mark.parametrize(
    ("written", "number"),
    [
        ("2.111,68", "2111.68"),
        ("2111.68", "2111.68"),
        ("1,234.56", "1234.56"),
        ("84,20", "84.20"),
        ("1 234", "1234"),
        ("-12,50 €", "-12.50"),
        ("12,50-", "-12.50"),
        ("€ -5", "-5"),
        ("ca. 84,20 EUR", "84.20"),
    ],
)
def test_numbers_as_written(written: str, number: str) -> None:
    assert read_number(written) == Decimal(number)


def test_a_number_needs_to_stand_alone() -> None:
    assert read_number("R-2026") == Decimal("2026")
    assert read_number("R-2026-0815") is None
    assert read_number("keine Angabe") is None


def test_an_ambiguous_number_is_read_the_way_the_text_shows_it() -> None:
    assert read_number("1.234") == Decimal("1234")
    assert read_number("1.234", language="en") == Decimal("1.234")
    assert read_number("1.234", DocumentText("Faktor 1.2340")) == Decimal("1.234")
    assert read_number("1.234", DocumentText("Menge 1,234 kg")) == Decimal("1234")
    assert read_number("1.234", DocumentText("Menge 1234 Stück")) == Decimal("1234")


@pytest.mark.parametrize(
    "written", ["2026-03-12", "12.03.2026", "12.3.26", "12. März 2026", "March 12, 2026"]
)
def test_dates_as_written(written: str) -> None:
    assert read_date(written, received=date(2026, 3, 20)) == date(2026, 3, 12)


def test_of_several_dates_the_one_in_the_text() -> None:
    assert read_date("01.06.2026 bis 30.06.2026") is None
    facts = DocumentText("Leistung bis 30.06.2026")
    assert read_date("01.06.2026 bis 30.06.2026", facts) == date(2026, 6, 30)


def test_amounts_as_written() -> None:
    assert read_amount("2.111,68 EUR") == (Decimal("2111.68"), "EUR")
    assert read_amount("€ 84,20") == (Decimal("84.20"), "EUR")
    assert read_amount("84,20") is None
    assert read_amount("84,20", DocumentText("Summe 84,20 €")) == (Decimal("84.20"), "EUR")
    assert read_amount("120 kr", DocumentText("Pris 120 SEK")) == (Decimal("120"), "SEK")


def test_an_amount_in_a_text_without_currency_is_in_the_default_one() -> None:
    """A pay slip prints bare numbers; where the text shows a currency, that one counts."""
    bare = DocumentText("Gesamtbrutto 2.111,68 Netto 1.500,00")
    assert read_amount("2.111,68", bare, default="EUR") == (Decimal("2111.68"), "EUR")
    assert read_amount("2.111,68", bare) is None
    assert read_amount("2.111,68 USD", bare, default="EUR") == (Decimal("2111.68"), "USD")
    shown = DocumentText("Total 2,111.68 USD")
    assert read_amount("2,111.68", shown, default="EUR") == (Decimal("2111.68"), "USD")


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Sprechzeiten Mo. - Fr. 8-12 Uhr", set()),  # Friday
        ("Top-Arbeitgeber, all inclusive, Sek. I", set()),  # words that are codes in capitals
        ("Unsere All-Net-Flat für 84,20 €", {"EUR"}),
        ("Preis: Fr. 12.50", {"CHF"}),
        ("Summe 120,00 kr", {"SEK", "NOK", "DKK"}),
        ("Betrag CHF 12.50", {"CHF"}),
    ],
)
def test_a_text_shows_a_currency_by_its_code_in_capitals_or_beside_an_amount(
    text: str, shown: set[str]
) -> None:
    """A word that is a code in lower case, or an abbreviation beside no amount, shows no
    currency: an amount without one is read in the default."""
    assert DocumentText(text).currencies == shown
    if not shown:
        assert read_amount("84,20", DocumentText(text), default="EUR") == (Decimal("84.20"), "EUR")


def test_a_word_that_is_a_code_in_lower_case_makes_no_amount() -> None:
    assert DocumentText("Top 620 Angebote").amounts == set()
    assert DocumentText("EUR 620 bezahlt").amounts == {Decimal(620)}


# --- periods ------------------------------------------------------------------------------------

DOCUMENT_DATE = date(2026, 10, 5)
SEPTEMBER = Period.month(2026, 9)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("September 2026", SEPTEMBER),
        ("für Sept. 2026", SEPTEMBER),
        ("09/2026", SEPTEMBER),
        ("9.2026", SEPTEMBER),
        ("2026-09", SEPTEMBER),
        ("KW 38/2026", Period.week(2026, 38)),
        ("Kalenderwoche 38 2026", Period.week(2026, 38)),
        ("week 38, 2026", Period.week(2026, 38)),
        ("38. KW 2026", Period.week(2026, 38)),
        ("Q3 2026", Period.quarter(2026, 3)),
        ("3. Quartal 2026", Period.quarter(2026, 3)),
        ("Lohnsteuerbescheinigung 2025", Period.year(2025)),
        ("01.09.2026 \u2013 30.09.2026", SEPTEMBER),
        ("vom 01.09.2026 bis 30.09.2026", SEPTEMBER),
        ("01.09.-30.09.2026", SEPTEMBER),
        ("1.-30.09.2026", SEPTEMBER),
        ("1. bis 30. September 2026", SEPTEMBER),
        ("Leistungszeitraum 14.09.-18.09.2026", Period(date(2026, 9, 14), date(2026, 9, 18))),
        ("15. September 2026", Period.day(date(2026, 9, 15))),
        ("2026-09-30", Period.day(date(2026, 9, 30))),
    ],
)
def test_periods_as_written(raw: str, expected: Period) -> None:
    assert read_period(raw, DOCUMENT_DATE) == (expected, False)


def _span(start: str, end: str) -> Period:
    return Period(date.fromisoformat(start), date.fromisoformat(end))


LATE_SUMMER = _span("2026-08-28", "2026-09-27")
AUGUST_TO_OCTOBER = _span("2026-08-01", "2026-10-31")
WEEKS_38_TO_40 = _span("2026-09-14", "2026-10-04")
OVER_NEW_YEAR = _span("2026-12-01", "2027-01-31")
SPANS = [
    # days
    ("28. August bis 27. September 2026", LATE_SUMMER),
    ("28. Aug. - 27. Sept. 2026", LATE_SUMMER),
    ("28 August \u2013 27 September 2026", LATE_SUMMER),
    ("28th August to 27th September 2026", LATE_SUMMER),
    ("August 28 to September 27, 2026", LATE_SUMMER),
    ("Aug 28 - Sep 27, 2026", LATE_SUMMER),
    ("August 28, 2026 - September 27, 2026", LATE_SUMMER),
    ("28.08. bis 27. September 2026", LATE_SUMMER),
    ("28. August bis 27.09.2026", LATE_SUMMER),
    ("September 1-30, 2026", SEPTEMBER),
    ("September 1st to 30th, 2026", SEPTEMBER),
    ("1. Januar bis 31. Dezember 2026", Period.year(2026)),
    # months
    ("August bis Oktober 2026", AUGUST_TO_OCTOBER),
    ("Aug. - Okt. 2026", AUGUST_TO_OCTOBER),
    ("August through October 2026", AUGUST_TO_OCTOBER),
    ("August 2026 bis Oktober 2026", AUGUST_TO_OCTOBER),
    ("08/2026 - 10/2026", AUGUST_TO_OCTOBER),
    ("08/2026-10/2026", AUGUST_TO_OCTOBER),
    ("8.2026 bis 10.2026", AUGUST_TO_OCTOBER),
    ("08 bis 10/2026", AUGUST_TO_OCTOBER),
    ("Januar-März 2026", Period.quarter(2026, 1)),
    ("Januar \u2013 Dezember 2026", Period.year(2026)),
    # quarters
    ("Q1 bis Q3 2026", _span("2026-01-01", "2026-09-30")),
    ("Q1-Q2/2026", _span("2026-01-01", "2026-06-30")),
    ("Q1-3 2026", _span("2026-01-01", "2026-09-30")),
    ("1. bis 3. Quartal 2026", _span("2026-01-01", "2026-09-30")),
    ("1. Quartal bis 3. Quartal 2026", _span("2026-01-01", "2026-09-30")),
    ("Quartal 1 bis 3 2026", _span("2026-01-01", "2026-09-30")),
    ("Q4 2025 - Q1 2026", _span("2025-10-01", "2026-03-31")),
    # calendar weeks
    ("KW 38 bis 40/2026", WEEKS_38_TO_40),
    ("KW 38-40 2026", WEEKS_38_TO_40),
    ("KW 38 - KW 40 2026", WEEKS_38_TO_40),
    ("KW 38/2026 bis KW 40/2026", WEEKS_38_TO_40),
    ("38. bis 40. KW 2026", WEEKS_38_TO_40),
    ("week 38 to week 40, 2026", WEEKS_38_TO_40),
]
"""Spans whose start leaves out what the end gives, or that name no days."""


@pytest.mark.parametrize(("raw", "expected"), SPANS)
def test_a_span_is_read_whole_and_never_as_its_end(raw: str, expected: Period) -> None:
    assert read_period(raw) == (expected, False)
    assert read_period(raw, DOCUMENT_DATE, received=DOCUMENT_DATE) == (expected, False)
    assert DocumentText(f"Abrechnungszeitraum {raw}, Kunde 4711").has_period(expected)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01.12.-31.01.2027", OVER_NEW_YEAR),
        ("1. Dezember bis 31. Januar 2027", OVER_NEW_YEAR),
        ("December 1 to January 31, 2027", OVER_NEW_YEAR),
        ("Dezember bis Januar 2027", OVER_NEW_YEAR),
        ("Dezember 2026 bis Januar 2027", OVER_NEW_YEAR),
        ("Q4 bis Q1 2027", _span("2026-10-01", "2027-03-31")),
        ("KW 52 bis KW 2 2027", _span("2026-12-21", "2027-01-17")),
        ("01.10. - 30.09.2026", _span("2025-10-01", "2026-09-30")),
    ],
)
def test_a_start_that_would_lie_after_the_end_is_in_the_year_before(
    raw: str, expected: Period
) -> None:
    assert read_period(raw, DOCUMENT_DATE) == (expected, False)


def test_a_span_over_new_year_with_a_two_digit_year_takes_the_nearest_reading() -> None:
    assert read_period("15.12.-14.01.27", received=date(2027, 1, 20)) == (
        _span("2026-12-15", "2027-01-14"),
        False,
    )


@pytest.mark.parametrize(
    "raw",
    [
        "31.09.-30.10.2026",
        "30.09.-01.09.2026",
        "30. bis 1. September 2026",
        "31. September bis 30. Oktober 2026",
        "Oktober 2026 bis August 2026",
        "KW 38 bis 54/2026",
    ],
)
def test_a_span_the_calendar_does_not_have_is_no_reading(raw: str) -> None:
    assert read_period(raw, DOCUMENT_DATE, received=DOCUMENT_DATE) is None


@pytest.mark.parametrize(
    "raw",
    [
        "Q4 bis 31.01.2027",
        "Q4 2026 bis 31.01.2027",
        "1. Quartal bis 30.06.2026",
        "Quartal 4 bis 31. Januar 2027",
        "KW 5 bis 28.02.2026",
        "5. KW - 28.02.2026",
        "September bis 31.10.2026",
        "2025 bis 31.01.2026",
        "Q4 bis 10/2026",
        "September bis 10/2026",
        "1. Quartal bis Q3 2026",
        "01.10.2026 bis Q4",
        "01.10.2026 bis Dezember",
        "01.10.2026 bis 31.12.",
        "15.10. bis Dezember 2026",
        "28. August bis September 2026",
    ],
)
def test_a_span_no_pattern_reads_is_not_read_as_one_of_its_ends(raw: str) -> None:
    assert read_period(raw) is None
    assert read_period(raw, DOCUMENT_DATE, received=DOCUMENT_DATE) is None


@pytest.mark.parametrize(
    ("text", "never"),
    [
        ("Q4 bis 31.01.2027", _span("2027-01-04", "2027-01-31")),
        ("Quartal 4 bis 31. Januar 2027", _span("2027-01-04", "2027-01-31")),
        ("KW 5 bis 28.02.2026", _span("2026-02-05", "2026-02-28")),
        ("Kalenderwoche 15 bis 30.04.2026", _span("2026-04-15", "2026-04-30")),
        ("KW. 5 bis 28.02.2026", _span("2026-02-05", "2026-02-28")),
        ("Q4 bis 10/2026", _span("2026-04-01", "2026-10-31")),
        ("KW 8 bis 10/2026", _span("2026-08-01", "2026-10-31")),
        ("Q4/2026", Period.month(2026, 4)),
        ("KW 8/2026", Period.month(2026, 8)),
    ],
)
def test_a_number_that_a_word_counts_is_no_day_and_no_month(text: str, never: Period) -> None:
    assert not DocumentText(f"Abrechnungszeitraum {text}, Kunde 4711").has_period(never)


def test_two_months_beside_each_other_are_no_span() -> None:
    assert read_period("August und Oktober 2026", DOCUMENT_DATE) is None
    text = DocumentText("Bestellt am 28. August, geliefert am 27. September 2026")
    assert not text.has_period(LATE_SUMMER)
    assert text.has_period(Period.day(date(2026, 9, 27)))


def test_a_span_with_a_two_digit_year_takes_the_reading_nearest_to_when_it_came_in() -> None:
    assert read_period("01.09.-30.09.26", DOCUMENT_DATE, received=DOCUMENT_DATE) == (
        SEPTEMBER,
        False,
    )
    assert read_period("01.09.-30.09.26", DOCUMENT_DATE) is None
    assert read_period("01.09.26 - 30.09.26", received=date(2090, 1, 1)) == (
        Period.month(2026, 9),
        False,
    )


def test_the_readings_of_two_digit_years_never_span_a_century() -> None:
    found = periods_in(normalise("01.12.24 - 31.01.25"))
    assert Period(date(1924, 12, 1), date(1925, 1, 31)) in found
    assert Period(date(2024, 12, 1), date(2025, 1, 31)) in found
    assert Period(date(1924, 12, 1), date(2025, 1, 31)) not in found
    assert Period(date(1999, 12, 1), date(2000, 1, 31)) in periods_in(
        normalise("01.12.1999 - 31.01.00")
    )


def test_a_period_without_its_year_takes_that_of_the_document_date() -> None:
    assert read_period("für September", DOCUMENT_DATE) == (SEPTEMBER, True)
    # After the document date in its year: the year before.
    assert read_period("November", DOCUMENT_DATE) == (Period.month(2025, 11), True)
    assert read_period("KW 38", DOCUMENT_DATE) == (Period.week(2026, 38), True)
    assert read_period("September", None) is None


@pytest.mark.parametrize(
    "raw",
    ["September 2026 und Oktober 2026", "01.09.2026 und 05.09.2026", "30.09.2026 bis 01.09.2026"],
)
def test_two_periods_or_none_are_no_reading(raw: str) -> None:
    assert read_period(raw, DOCUMENT_DATE) is None


def test_a_text_shows_a_period_as_written_or_by_its_first_and_last_day() -> None:
    text = DocumentText("Abrechnung September 2026; erfasst vom 01.08.2026 ... bis 31.08.2026")
    assert text.has_period(SEPTEMBER)
    assert text.has_period(Period.month(2026, 8))  # its ends, apart
    assert not text.has_period(Period.month(2026, 10))
    assert DocumentText("für September").has_period(SEPTEMBER, DOCUMENT_DATE)
    assert not DocumentText("für September").has_period(SEPTEMBER)
    # Numbers that only look like a period are none: a customer number, a date's year.
    assert periods_in(normalise("Kunden-Nr. 2026-0412, Rechnung vom 01.09.2026")) == {
        Period.day(date(2026, 9, 1))
    }


def test_yes_and_no_as_written() -> None:
    assert [truth_value(text) for text in ("Ja", " yes ", "true", "nein", "No", "false")] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]
    assert truth_value("vielleicht") is None


def test_a_text_read_at_once_has_found_everything() -> None:
    text = DocumentText.read("Rechnung vom 31.03.2026 über 84,20 EUR")
    assert {"normalised", "dates", "periods", "numbers", "amounts", "currencies"} <= set(vars(text))
    assert text.has_date(date(2026, 3, 31)) and text.has_currency("EUR")


def test_a_month_s_name_is_a_whole_word() -> None:
    """ "Weimar 2025" is the year 2025, not March; "Mainz" is no May of the document's year."""
    assert periods_in(normalise("Stadt Weimar 2025")) == {Period.year(2025)}
    assert read_period("Weimar 2025") == (Period.year(2025), False)
    assert read_period("März 2025") == (Period.month(2025, 3), False)
    mainz = DocumentText("Stadtwerke Mainz, Marktplatz 1")
    assert not mainz.has_period(Period.month(2026, 5), date(2026, 6, 15))
    assert DocumentText("Abrechnung Mai").has_period(Period.month(2026, 5), date(2026, 6, 15))
