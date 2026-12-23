"""What the unit tests read outside `backend/`, held to the CI: a test runs when one of these
files changes. The job `changes` of `.github/workflows/ci.yml` starts the whole suite by the
pattern `backend_tests`; without it, and for documentation only, the job `guards` runs the test
files it names.

Seen is what this process opens, not what a program started by a test reads, nor whether a file
exists.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-guards.md`."""

import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.util import source_from_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
OUTSIDE = f"{ROOT}{os.sep}"
INSIDE = f"{ROOT / 'backend'}{os.sep}"
# `name='…'` or `name="…$other…"`, a line of the job's script.
PATTERN = re.compile(r"""^ +([a-z_]+)=(['"])(.*)\2$""", re.MULTILINE)
TEST_FILE = re.compile(r"tests/unit/\S+\.py")


@dataclass(frozen=True)
class Jobs:
    """What of the workflow decides whether a unit test runs."""

    patterns: Mapping[str, str]
    """The patterns of the job `changes` by name, each with those it names filled in."""
    guards: frozenset[str]
    """The test files the job `guards` runs."""

    @classmethod
    def of(cls, workflow: str) -> Jobs:
        patterns: dict[str, str] = {}
        for name, quote, value in PATTERN.findall(workflow):
            patterns[name] = (
                re.sub(r"\$([a-z_]+)", lambda other: patterns[other[1]], value)
                if quote == '"'
                else value
            )
        return cls(patterns, frozenset(TEST_FILE.findall(workflow)))

    def run(self, test_file: str, changed: str) -> bool:
        """Whether a change of the file `changed` alone runs `test_file`."""
        if test_file in self.guards:
            return True
        only_prose = self._is("prose", changed) and not self._is("data", changed)
        return self._is("backend_tests", changed) and not only_prose

    def _is(self, pattern: str, file: str) -> bool:
        return re.search(self.patterns[pattern], file) is not None


@cache
def jobs() -> Jobs:
    return Jobs.of((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def of_the_repository(files: Iterable[str]) -> list[str]:
    """`files` without what git ignores: builds, environments, the vault."""
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *files]
    listed = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    return sorted(set(listed.stdout.splitlines()))


class OutsideReads:
    """The files of the checkout outside `backend/` that this process opens, from `start` on."""

    def __init__(self) -> None:
        self._opened: set[str] = set()

    def start(self) -> None:
        # Stays until the process ends.
        sys.addaudithook(self._note)

    def take(self) -> set[str]:
        """Those opened since the last call, from the root of the repository."""
        opened, self._opened = self._opened, set()
        return {
            (source_from_cache(path) if path.endswith(".pyc") else path).removeprefix(OUTSIDE)
            for path in opened
        }

    def _note(self, event: str, arguments: tuple[object, ...]) -> None:
        if event != "open" or not isinstance(arguments[0], str | bytes | os.PathLike):
            return
        path = os.path.abspath(os.fsdecode(arguments[0]))
        if path.startswith(OUTSIDE) and not path.startswith(INSIDE):
            self._opened.add(path)


def held_to_the_ci(test_file: str, reads: OutsideReads) -> Iterator[OutsideReads]:
    """Around a test of `test_file`: fails it if the CI does not run it for a file it read."""
    yield reads
    left_out = [file for file in reads.take() if not jobs().run(test_file, file)]
    if left_out and (left_out := of_the_repository(left_out)):
        pytest.fail(
            f"{test_file} reads what the CI does not run it for: {', '.join(left_out)}. In "
            ".github/workflows/ci.yml, add the test file to the job `guards`, or the files to "
            "the pattern `read` (not documentation, for which `guards` alone runs). A test file "
            "that reads one when it is imported shows here at the first test that ran.",
            pytrace=False,
        )
