"""How long a part of an edit may be (`check_parts`): as long as a document, or as the document
edited was. The other rules are tested with the service that applies them
(`tests/unit/services/test_editing.py`, `test_merging.py`)."""

import pytest

from lekto.core.domain.documents import MAX_DOCUMENT_PAGES
from lekto.core.domain.editing import ORIGINAL, EditPart, PagePick, check_parts
from lekto.core.domain.errors import ValidationError
from lekto.core.domain.reasons import ReasonCode, because

LONG = MAX_DOCUMENT_PAGES + 500


def pages(first: int, last: int, *, source: int = ORIGINAL, rotate: int = 0) -> list[PagePick]:
    return [PagePick(source, page, rotate) for page in range(first, last + 1)]


def whole(*picks: list[PagePick]) -> EditPart:
    return EditPart(tuple(pick for each in picks for pick in each), replaces=True)


def new(*picks: list[PagePick]) -> EditPart:
    return EditPart(tuple(pick for each in picks for pick in each))


@pytest.mark.parametrize(
    ("parts", "counts"),
    [
        pytest.param(
            [whole(pages(1, MAX_DOCUMENT_PAGES - 1), pages(1, 1, source=1))],
            [MAX_DOCUMENT_PAGES - 1, 1],
            id="as long as a document may be",
        ),
        pytest.param([whole(pages(11, LONG))], [LONG], id="a long one without ten pages"),
        pytest.param([whole(pages(1, LONG, rotate=90))], [LONG], id="a long one turned"),
        pytest.param(
            [whole(pages(1, LONG - 300)), new(pages(LONG - 299, LONG))], [LONG], id="a long one cut"
        ),
        pytest.param(
            [whole(pages(11, LONG), pages(1, 10, source=1))],
            [LONG, 10],
            id="ten pages of a long one replaced",
        ),
    ],
)
def test_an_edit_that_makes_no_document_too_long_passes(
    parts: list[EditPart], counts: list[int]
) -> None:
    check_parts(parts, counts)


@pytest.mark.parametrize(
    ("parts", "counts", "merged", "found", "most"),
    [
        pytest.param(
            [whole(pages(1, 600), pages(1, 600, source=1))],
            [600, 600],
            1,
            1_200,
            MAX_DOCUMENT_PAGES,
            id="two merged",
        ),
        pytest.param(
            [whole(pages(1, 3)), new(pages(1, LONG, source=1))],
            [3, LONG],
            0,
            LONG,
            MAX_DOCUMENT_PAGES,
            id="a new document of a long file",
        ),
        pytest.param(
            [whole(pages(1, LONG), pages(1, 10, source=1))],
            [LONG, 10],
            0,
            LONG + 10,
            LONG,
            id="a long one longer still",
        ),
        pytest.param(
            [whole(pages(1, 3), pages(1, LONG - 3, source=1))],
            [3, LONG],
            1,
            LONG,
            MAX_DOCUMENT_PAGES,
            id="the length of another document does not count",
        ),
    ],
)
def test_a_part_that_makes_a_document_too_long_is_refused(
    parts: list[EditPart], counts: list[int], merged: int, found: int, most: int
) -> None:
    with pytest.raises(ValidationError) as refused:
        check_parts(parts, counts, merged=merged)
    assert refused.value.reason == because(ReasonCode.EDIT_TOO_MANY_PAGES, pages=found, max=most)
