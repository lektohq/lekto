"""The Python files a guard over the sources reads, counted: a guard that finds nothing in them
has read at least as many as it says."""

from pathlib import Path

import lekto.composition
import lekto.core

CORE = Path(lekto.core.__file__).parent
"""The package `lekto.core`, wherever the tests stand."""

COMPOSITION = Path(lekto.composition.__file__).parent

CORE_FILES = 200
"""Fewer Python files than this under `CORE`, and a guard reads the wrong folder."""


def python_files(root: Path, *, at_least: int) -> list[Path]:
    """Every Python file below `root`, sorted; fails when there are fewer than `at_least`."""
    files = sorted(root.rglob("*.py"))
    assert len(files) >= at_least, f"read {len(files)} Python files below {root}"
    return files
