"""The repository tells what the code does; who decided, when and in which issue stand in the
vault (`.knowledge/process/one-home-per-knowledge.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import ast
import codecs
import io
import re
import tokenize
from collections.abc import Iterator

import pytest

from tests.repository import API_HISTORY, tracked_texts

# The maintainer's first name, encoded with rot13.
MAINTAINER = codecs.decode("Gbov", "rot13")
WHO_OR_WHEN = re.compile(rf"\b{MAINTAINER}s?\b|\b[Ii]ssue #\d+")


def test_no_file_names_who_decided_or_an_issue() -> None:
    """A comment, a docstring or a page names neither the person who decided nor an issue: the
    reason goes into the vault, and the code points there."""
    found = [
        f"{name}:{number}: {line.strip()[:100]}"
        for name, text in tracked_texts(without=(API_HISTORY,))
        for number, line in enumerate(text.splitlines(), 1)
        if WHO_OR_WHEN.search(line)
    ]
    assert not found, "who or when belongs in the vault:\n" + "\n".join(found)


FINDING = re.compile(r"(?<![\w-])[A-Z]{1,2}\d?-K?\d{2}(?![\w-])")
"""The ID of a finding in a review: a capital or two, perhaps a digit, a hyphen, perhaps a K, and
two digits."""
TEXTS = "backend/evaluation/"
"""Example documents with their numbers, and the texts about them."""
COMMENTED = (".yml", ".yaml", ".sh", ".toml", "Dockerfile")


def told(name: str, text: str) -> Iterator[tuple[int, str]]:
    """What a file tells its reader, each with its line: the comments and docstrings of Python, the
    comments of configuration and scripts, a page whole. In the code itself such an ID is a value,
    the number of a document."""
    if name.endswith(".py"):
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                yield token.start[0], token.string
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                yield node.lineno, str(node.value.value)
    elif name.endswith(COMMENTED):
        for number, line in enumerate(text.splitlines(), 1):
            yield number, line.partition("#")[2]
    elif name.endswith(".md"):
        yield from enumerate(text.splitlines(), 1)


def findings(name: str, text: str) -> list[str]:
    if not FINDING.search(text):
        return []
    return [
        f"{name}:{number}: {found[0]}"
        for number, words in told(name, text)
        if (found := FINDING.search(words))
    ]


def test_no_text_carries_the_id_of_a_finding() -> None:
    """The web UI holds its own files to the same (`web/tests/test-hygiene.test.ts`)."""
    read = 0
    found = []
    for name, text in tracked_texts(without=(API_HISTORY, TEXTS)):
        read += name.endswith((".py", ".md", *COMMENTED))
        found += findings(name, text)
    assert read >= 1200, f"read {read} files"
    assert not found, "why and when belong in the vault:\n" + "\n".join(found)


# Each in two parts, so that this file, which the guard reads too, carries none.
@pytest.mark.parametrize("parts", [("G", "03"), ("P3", "01"), ("AB", "12"), ("AB1", "K07")])
@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.py", "a = 1  # as {} asked\n"),
        ("a.py", 'def a() -> None:\n    """As {} asked."""\n'),
        ("a.yaml", "a: 1 # as {} asked\n"),
        ("Dockerfile", "# as {} asked\n"),
        ("a.md", "as {} asked\n"),
    ],
)
def test_the_id_of_a_finding_is_seen(parts: tuple[str, str], name: str, text: str) -> None:
    assert findings(name, text.format("-".join(parts)))


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.py", 'number = "KD-{}"\n'),
        ("a.py", "# UTF-8, ISO-27001, SHA-256, 123-X-{}, A4-{}0\n"),
        ("a.yaml", "number: KD-{}\n"),
    ],
)
def test_a_number_is_no_id_of_a_finding(name: str, text: str) -> None:
    assert not findings(name, text.replace("{}", "55"))
