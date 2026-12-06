"""The repository tells what the code does; who decided, when and in which issue stand in the
vault (`.knowledge/process/one-home-per-knowledge.md`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import codecs
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# The published documents of earlier API versions stay as they were released.
HISTORY = ("web/api-history/",)
# The maintainer's first name, encoded with rot13.
MAINTAINER = codecs.decode("Gbov", "rot13")
WHO_OR_WHEN = re.compile(rf"\b{MAINTAINER}s?\b|\b[Ii]ssue #\d+")


def _texts() -> list[tuple[str, str]]:
    """Each text file the repository tracks, by its path, with its text."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True
    ).stdout.decode()
    texts = []
    for name in listed.split("\0"):
        path = ROOT / name
        if not name or name.startswith(HISTORY) or not path.is_file():
            continue
        try:
            texts.append((name, path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
    return texts


def test_no_file_names_who_decided_or_an_issue() -> None:
    """A comment, a docstring or a page names neither the person who decided nor an issue: the
    reason goes into the vault, and the code points there."""
    found = [
        f"{name}:{number}: {line.strip()[:100]}"
        for name, text in _texts()
        for number, line in enumerate(text.splitlines(), 1)
        if WHO_OR_WHEN.search(line)
    ]
    assert not found, "who or when belongs in the vault:\n" + "\n".join(found)
