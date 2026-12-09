import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.text_match import check_pattern, pattern_holds, text_holds


@pytest.mark.parametrize(
    ("op", "text", "wanted", "holds"),
    [
        ("is", "Rechnung.PDF", "rechnung.pdf", True),
        ("is", "Rechnung.pdf", "rechnung", False),
        ("starts_with", "Rechnung_1.pdf", "RECHNUNG", True),
        ("ends_with", "Rechnung_1.pdf", ".PDF", True),
        ("contains", "Ihre Rechnung", "rechnung", True),
        ("contains", "Ihre Rechnung", "brief", False),
        ("matches", "kunden/meier/post", "**/post", True),
    ],
)
def test_a_text_holds_by_its_operator_regardless_of_case(
    op: str, text: str, wanted: str, holds: bool
) -> None:
    assert text_holds(op, text, wanted) is holds


def test_an_unknown_operator_is_a_mistake() -> None:
    with pytest.raises(ValueError, match="no operator"):
        text_holds("near", "a", "a")


@pytest.mark.parametrize(
    ("path", "pattern", "holds"),
    [
        ("kunden/meier/post", "**/post", True),
        ("post", "**/post", True),
        ("kunden/meier/archiv", "**/post", False),
        ("postfach", "**/post", False),
        ("kunden/meier/post", "kunden/*/post", True),
        ("kunden/a/b/post", "kunden/*/post", False),
        ("post/2026/12", "post/**", True),
        ("post", "post/**", True),
        ("Post", "**/**/post/", True),
        ("Rechnung_12.PDF", "rechnung_*.pdf", True),
        ("Rechnung_12.pdf", "rechnung_?.pdf", False),
        ("", "**", False),
    ],
)
def test_a_path_matches_a_pattern_as_in_gitignore(path: str, pattern: str, holds: bool) -> None:
    assert pattern_holds(path, pattern) is holds


@pytest.mark.parametrize("pattern", ["", "/", " // ", "post/../geheim", "./post"])
def test_a_pattern_needs_a_level_and_no_dots(pattern: str) -> None:
    with pytest.raises(ValidationError, match="subfolder"):
        check_pattern(pattern, label="subfolder")


def test_a_pattern_may_have_wildcards_at_every_level() -> None:
    check_pattern("**/kunden/*/post?/", label="subfolder")
