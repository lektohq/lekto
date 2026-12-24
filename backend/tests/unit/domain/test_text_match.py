import re
from enum import StrEnum

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.filters import FilterOp
from lekto.core.domain.folder_rules import FolderOperator
from lekto.core.domain.mail_rules import MailOperator
from lekto.core.domain.rules import Operator
from lekto.core.domain.text_match import (
    MAX_STARS,
    PATH_OPERATORS,
    TEXT_OPERATORS,
    check_pattern,
    path_regex,
    path_subject,
    text_holds,
)


@pytest.mark.parametrize(
    ("op", "text", "wanted", "holds"),
    [
        ("is", "Rechnung.PDF", "rechnung.pdf", True),
        ("is", "Rechnung.pdf", "rechnung", False),
        ("starts_with", "Rechnung_1.pdf", "RECHNUNG", True),
        ("ends_with", "Rechnung_1.pdf", ".PDF", True),
        ("contains", "Ihre Rechnung", "rechnung", True),
        ("contains", "Ihre Rechnung", "brief", False),
    ],
)
def test_a_text_holds_by_its_operator_regardless_of_case(
    op: str, text: str, wanted: str, holds: bool
) -> None:
    assert text_holds(op, text, wanted) is holds


@pytest.mark.parametrize(
    ("operators", "of_text"),
    [
        (Operator, PATH_OPERATORS),
        (FolderOperator, PATH_OPERATORS),
        (MailOperator, TEXT_OPERATORS),
        (FilterOp, TEXT_OPERATORS),
    ],
)
def test_every_kind_of_condition_has_the_operators_of_a_text(
    operators: type[StrEnum], of_text: frozenset[str]
) -> None:
    """Under the same values, which `text_holds` compares by."""
    assert of_text <= {op.value for op in operators}


@pytest.mark.parametrize("op", ["near", "matches"])
def test_an_unknown_operator_is_a_mistake_and_a_pattern_is_looked_up(op: str) -> None:
    with pytest.raises(ValueError, match="no operator"):
        text_holds(op, "a", "a")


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
        ("/kunden//post/", "kunden/post", True),
        ("Rechnung_12.PDF", "rechnung_*.pdf", True),
        ("Rechnung_12.pdf", "rechnung_?.pdf", False),
        ("Brief (2).pdf", "brief (2).pdf", True),
        ("b.pdf", "[ab]*.pdf", True),
        ("", "**", False),
        ("/", "**", False),
    ],
)
def test_a_path_matches_a_pattern_as_in_gitignore(path: str, pattern: str, holds: bool) -> None:
    subject = path_subject(path)
    found = subject is not None and re.search(path_regex(pattern), subject, re.IGNORECASE)
    assert bool(found) is holds


@pytest.mark.parametrize("pattern", ["", "/", " // ", "post/../geheim", "./post"])
def test_a_pattern_needs_a_level_and_no_dots(pattern: str) -> None:
    with pytest.raises(ValidationError, match="subfolder"):
        check_pattern(pattern, label="subfolder")


def test_a_pattern_may_have_wildcards_at_every_level() -> None:
    check_pattern("**/kunden/*/post?/", label="subfolder")
    check_pattern("**/" + "*_" * MAX_STARS + ".pdf/***/a**b[*]", label="subfolder")


@pytest.mark.parametrize("pattern", ["*?" * (MAX_STARS + 1) + "#", "post/" + "*a" * 5 + "/**"])
def test_a_level_has_few_stars(pattern: str) -> None:
    """Each `*` more in a level multiplies the ways a long name is tried."""
    with pytest.raises(ValidationError, match=f"at most {MAX_STARS}"):
        check_pattern(pattern, label="filename")
