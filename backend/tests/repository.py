"""The repository the tests stand in: its folders, and the text files it tracks."""

import subprocess
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
EVALUATION = BACKEND / "evaluation"
WEB_LIB = ROOT / "web" / "src" / "lib"

API_HISTORY = "web/api-history/"
"""The published documents of earlier API versions, which stay as they were released."""


def tracked_texts(without: tuple[str, ...] = ()) -> Iterator[tuple[str, str]]:
    """Each text file git tracks, by its path below `ROOT`, with its text; without those whose
    path begins with one of `without`."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True
    ).stdout.decode()
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if name.startswith(without) or not path.is_file():
            continue
        try:
            yield name, path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
