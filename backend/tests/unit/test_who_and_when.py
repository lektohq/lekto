"""The repository tells what the code does; who decided, when and in which issue stand in the
vault (`.knowledge/process/one-home-per-knowledge.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import codecs
import re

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
