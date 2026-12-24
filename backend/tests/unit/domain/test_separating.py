"""Finding separator sheets by the codes of the pages, and the parts between them.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from lekto.core.domain.separating import separated_parts, separator_pages


def test_a_sheet_is_a_page_with_a_code_of_its_whole_text_in_any_case() -> None:
    codes = [(4, "patcht"), (2, "PATCHT-1"), (8, "PATCHT"), (4, "PATCHT"), (6, "other")]
    assert separator_pages(codes, ["PATCHT"]) == [4, 8]
    assert separator_pages(codes, ["PATCHT", "other"]) == [4, 6, 8]


def test_no_part_is_empty_and_the_sheets_are_left_out() -> None:
    assert separated_parts(8, [3, 6]) == [(1, 2), (4, 5), (7, 8)]
    assert separated_parts(6, [1, 3, 4, 6]) == [(2,), (5,)]
    assert separated_parts(3, []) == [(1, 2, 3)]
    assert separated_parts(2, [1, 2]) == []
