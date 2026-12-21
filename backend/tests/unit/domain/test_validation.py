"""Checks of moments, names, file names and text from outside.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.validation import (
    MAX_FILENAME,
    clean_filename,
    distinct_aliases,
    name_key,
    require_name,
    require_utc,
    to_utc,
    without_control,
)


def test_require_utc_accepts_utc() -> None:
    value = datetime(2026, 1, 1, tzinfo=UTC)
    assert require_utc(value) == value


def test_require_utc_accepts_zero_offset_and_normalises() -> None:
    value = datetime(2026, 1, 1, tzinfo=timezone(timedelta(0)))
    assert require_utc(value).tzinfo is UTC


@pytest.mark.parametrize(
    "value",
    [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=2)))],
)
def test_require_utc_rejects_naive_and_offset_times(value: datetime) -> None:
    with pytest.raises(ValidationError, match="UTC"):
        require_utc(value)


def test_to_utc_moves_an_offset_to_utc() -> None:
    value = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=2)))
    assert to_utc(value) == datetime(2026, 1, 1, 10, tzinfo=UTC)
    assert to_utc(value).tzinfo is UTC


@pytest.mark.parametrize(
    "value",
    [
        datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone(timedelta(hours=-14))),
        datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=14))),
        datetime(2026, 1, 1),
    ],
)
def test_to_utc_refuses_what_has_no_moment_in_utc(value: datetime) -> None:
    """At the edge of the calendar, or without an offset."""
    with pytest.raises(ValidationError, match="created_at"):
        to_utc(value, "created_at")


def test_require_name_strips_and_rejects_blank() -> None:
    assert require_name("  Invoice ") == "Invoice"
    with pytest.raises(ValidationError, match="title must not be empty"):
        require_name("   ", "title")


def test_name_key_ignores_case_and_surrounding_space() -> None:
    assert name_key(" Straße ") == name_key("STRASSE")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Rechnung 12345.pdf", "Rechnung 12345.pdf"),
        ("../../etc/a\x00b\x07c.pdf", "abc.pdf"),
        ("C:\\Users\\scan.pdf", "scan.pdf"),
        ("..", ""),
        ("\x00\x01", ""),
        ("a" * 3000 + ".pdf", "a" * MAX_FILENAME),
    ],
)
def test_a_file_name_keeps_its_last_segment_without_control_characters(
    raw: str, expected: str
) -> None:
    assert clean_filename(raw) == expected


def test_text_from_outside_loses_its_control_characters() -> None:
    assert without_control("Rechnung\x00 1\x1b\x7f") == "Rechnung 1"


def test_aliases_are_one_line_each_and_the_same_name_once() -> None:
    given = [" Nord AG ", "nord ag", "Nord\n\x00KV", "NORD KV", "Süd"]
    assert distinct_aliases(given) == ["Nord AG", "Nord KV", "Süd"]
    assert distinct_aliases([]) == []
    with pytest.raises(ValidationError):
        distinct_aliases(["Nord", " "])
    with pytest.raises(ValidationError):
        distinct_aliases(["x" * 11], max_length=10)
