"""The words Lekto reads in documents stand in `vocabulary` alone, not in the modules that
build their patterns from them.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from pathlib import Path

import pytest

from lekto.core.domain import evidence, vocabulary
from tests.source_files import CORE, CORE_FILES, python_files


@pytest.mark.parametrize(
    "word",
    [
        *('"Januar"', '"nein"', '"KW ', "kalenderwoche", '"pfund"', "jänner", "okt"),
        *('"quartal', "|quartal", "€$", '"sfr"', '"sfr."', "lastschrift(", "kontoinhaber|"),
    ],
)
def test_no_module_of_the_core_holds_words_of_its_own(word: str) -> None:
    """Forms no docstring has."""
    words = Path(vocabulary.__file__)
    holding = [
        str(path.relative_to(CORE))
        for path in python_files(CORE, at_least=CORE_FILES)
        if path != words and word in path.read_text(encoding="utf-8")
    ]
    assert holding == []


@pytest.mark.parametrize(
    "between", ["-", "bis", "bis zum", "bis einschl.", "bis einschließlich", "until", "through"]
)
def test_the_words_between_the_ends_of_a_span_still_read(between: str) -> None:
    found = evidence.periods_in(f"01.09.2026 {between} 30.09.2026")
    assert any(
        (period.start.isoformat(), period.end.isoformat()) == ("2026-09-01", "2026-09-30")
        for period in found
    )
