"""Reading JSON values: of the expected type, compared by content, within the parser's limits.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

import json
from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import pytest

from lekto.core.domain.codes import Code
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import (
    MAX_OBJECTS,
    JsonObject,
    JsonValue,
    Written,
    as_bool,
    as_date,
    as_int,
    as_list,
    as_number,
    as_object,
    as_text,
    as_texts,
    as_uuid,
    is_text,
    loads,
    objects_in,
    plain,
    require_bool,
    require_date,
    require_int,
    require_known,
    require_list,
    require_member,
    require_object,
    require_text,
    require_texts,
    require_uuid,
    same_json,
)
from lekto.core.domain.pipeline import Outcome
from lekto.core.domain.reading import readings_from_json


def test_values_of_the_expected_type() -> None:
    assert (as_text("a"), as_text(1)) == ("a", None)
    assert (as_int(3), as_int(3.0), as_int(True)) == (3, None, None)
    assert (as_number(3), as_number(2.5), as_number(False)) == (3.0, 2.5, None)
    assert (as_bool(True), as_bool(1)) == (True, None)
    assert (as_list([1]), as_list({"a": 1})) == ([1], [])
    assert as_texts(["a", 1, "b"]) == ("a", "b")
    assert as_texts("ab") == ()


def test_a_truth_value_is_no_page() -> None:
    assert readings_from_json([{"page": True, "words": 3, "unsure": 0}]) == ()
    box: JsonObject = {"x": 0, "y": 0, "width": 0.5, "height": 0.5}
    code: JsonObject = {"page": 1, "format": "QR_CODE", "text": "x", "box": box}
    assert Code.from_json(code).page == 1
    with pytest.raises(ValidationError):
        Code.from_json({**code, "page": True})


ID = "0192a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"


def test_dates_ids_and_objects() -> None:
    assert (as_date("2026-03-31"), as_date("31.03.2026"), as_date(20260331)) == (
        date(2026, 3, 31),
        None,
        None,
    )
    assert (as_uuid(ID), as_uuid("nope"), as_uuid(1)) == (UUID(ID), None, None)
    assert (as_object({"a": 1}), as_object([1])) == ({"a": 1}, None)


@pytest.mark.parametrize(
    ("read", "value", "message"),
    [
        (require_date, "2026-02-30", r"^document_date: '2026-02-30' is no date \(YYYY-MM-DD\)$"),
        (require_uuid, 42, r"^document_date: 42 is no id$"),
        (require_object, [], r"^document_date: expected an object$"),
    ],
)
def test_input_that_must_fit_names_its_place(
    read: Callable[[JsonValue, str], object], value: JsonValue, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        read(value, "document_date")


def test_the_same_json_is_the_same_whatever_the_order_of_its_keys() -> None:
    period: JsonObject = {"start": "2026-01-01", "end": "2026-01-31"}
    sorted_back: JsonObject = {"end": "2026-01-31", "start": "2026-01-01"}
    assert same_json(period, sorted_back)
    assert same_json([period, 1], [sorted_back, 1])
    assert not same_json(period, {"start": "2026-01-01", "end": "2026-02-28"})
    assert not same_json(True, 1)
    assert not same_json(1, 1.0)


def test_json_nested_deeper_than_the_parser_goes_is_none() -> None:
    assert loads('{"a": [1]}') == {"a": [1]}
    for deep in ("[" * 500_000, b"[" * 500_000):
        with pytest.raises(ValueError, match="nested too deeply"):
            loads(deep)


def test_a_number_that_is_not_finite_is_no_json() -> None:
    assert loads('{"paid": 1.5, "big": 1e300}') == {"paid": 1.5, "big": 1e300}
    for text in ('{"paid": NaN}', "[Infinity]", "[-Infinity]", '{"big": 1e999}'):
        with pytest.raises(ValueError):
            loads(text)


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("0.1", 0.1),
        ("84.20", 84.2),
        ("1e2", 100.0),
        ("0.30000000000000004", 0.30000000000000004),
        ("-2987.45", -2987.45),
        ("123456789012345678901234567890", 123456789012345678901234567890),
        ("-42", -42),
        ("12345678901234567.25", "12345678901234567.25"),
        ("-12345678901234567.25", "-12345678901234567.25"),
        ("1.00000000000000001", "1.00000000000000001"),
        ("1234567890123456.789", "1234567890123456.789"),
        ("1.2345678901234567891E+20", "1.2345678901234567891E+20"),
        ("1e-400", "1e-400"),
        ("1e-999999999999999999999", "1e-999999999999999999999"),
    ],
)
def test_a_number_a_float_does_not_hold_exactly_can_stay_as_written(
    written: str, read: object
) -> None:
    assert loads(f'{{"a": [{written}]}}', inexact_as_text=True) == {"a": [read]}
    assert loads(written, inexact_as_text=True) == read
    # What stays as written is marked as the number it is.
    assert isinstance(loads(written, inexact_as_text=True), Written) is isinstance(read, str)
    assert loads(written) == json.loads(written)  # without it, every number is a number


def test_a_number_kept_as_written_is_a_number_to_who_asks_for_a_text() -> None:
    read = loads('{"a": [12345678901234567.25, "b", 84.2]}', inexact_as_text=True)
    kept = read["a"][0]
    assert isinstance(kept, Written) and kept == "12345678901234567.25"
    assert (is_text(kept), is_text("b"), is_text(84.2)) == (False, True, False)
    assert as_text(kept) is None and as_texts(read["a"]) == ("b",)
    # Made plain it is a text like any other, wherever it stands.
    made: Any = plain(read)
    assert made == {"a": ["12345678901234567.25", "b", 84.2]}
    assert type(made["a"][0]) is str and as_texts(made["a"]) == ("12345678901234567.25", "b")
    assert isinstance(read["a"][0], Written)  # a copy: what was read is as it was


def test_a_value_is_made_plain_as_deep_as_it_is_read() -> None:
    depth = 5_000  # deeper than Python calls go
    nested = "[" * depth + '{"a": 12345678901234567.25}' + "]" * depth
    made: Any = plain(loads(nested, inexact_as_text=True))
    for _ in range(depth):
        (made,) = made
    assert made == {"a": "12345678901234567.25"} and type(made["a"]) is str


def test_the_limits_hold_when_numbers_stay_as_written() -> None:
    for text in ('{"paid": NaN}', "[Infinity]", '{"big": 1e999}', "[" * 500_000):
        with pytest.raises(ValueError):
            loads(text, inexact_as_text=True)


def test_the_objects_of_a_text_with_words_between_them() -> None:
    def values(text: str) -> list[object]:
        return [found.value for found in objects_in(text)]

    text = '{"a": 1} Wait, corrected: {"a": 2, "b": {"c": 3}} done'
    assert values(text) == [{"a": 1}, {"a": 2, "b": {"c": 3}}]
    assert [(found.start, found.end) for found in objects_in(text)] == [(0, 8), (26, 49)]
    # One cut off has no value, then what stands within it.
    assert values('{"a": 1} {"b": {"c": 3}, "d":') == [{"a": 1}, None, {"c": 3}]
    assert values("no object [1, 2]") == []
    assert values('{"a": NaN} {"a": 1}') == [None, {"a": 1}]  # no JSON number: none
    with pytest.raises(ValueError, match=f"more than {MAX_OBJECTS}"):
        objects_in("{" * 500_000)


@pytest.mark.parametrize(
    ("read", "value", "found", "refused", "message"),
    [
        (require_text, "x", "x", 20260101, "at: expected text"),
        (require_bool, False, False, 0, "at: expected true or false"),
        (require_int, 3, 3, True, "at: expected a whole number"),
        (require_list, [1], [1], "x", "at: expected a list"),
        (require_texts, ["a"], ("a",), ["a", 1], "at: expected a list of texts"),
        (require_date, "2026-01-01", date(2026, 1, 1), 20260101, "at: 20260101 is no date"),
    ],
)
def test_input_must_be_of_its_kind(
    read: Callable[[JsonValue, str], object],
    value: JsonValue,
    found: object,
    refused: JsonValue,
    message: str,
) -> None:
    assert read(value, "at") == found
    with pytest.raises(ValidationError, match=message):
        read(refused, "at")


def test_input_names_a_member_and_only_known_keys() -> None:
    assert require_member(Outcome, "ok", "at") is Outcome.OK
    with pytest.raises(ValidationError, match=r"at: one of ok, .*, not 'fine'"):
        require_member(Outcome, "fine", "at")
    require_known({"a": 1}, {"a", "b"}, "at")
    with pytest.raises(ValidationError, match="at: unknown key 'c'"):
        require_known({"c": 1, "d": 1}, {"a"}, "at")
