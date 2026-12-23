"""Fixtures of every unit test: a clean environment, the logging as it was, and the CI held to
what the test reads outside `backend/`.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from tests.builders import SECRET_KEY, TRUSTED_PROXY
from tests.ci_files import OutsideReads, jobs, of_the_repository

NOT_ROOT = 1000
BACKEND = Path(__file__).parents[2]

outside_reads = OutsideReads()
outside_reads.start()


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The process environment (devcontainer, CI) must not leak into unit tests."""
    for name in list(os.environ):
        if name.upper().startswith("LEKTO_"):
            monkeypatch.delenv(name)
    # Required for the API; tests that check the requirement remove it.
    monkeypatch.setenv("LEKTO_SECRET_KEY", SECRET_KEY)
    monkeypatch.setenv("LEKTO_API_FORWARDED_ALLOW_IPS", TRUSTED_PROXY)
    # Whoever runs pytest, `lekto` runs as a user here; the test of the check for root sets
    # the uid itself.
    monkeypatch.delenv("PUID", raising=False)
    monkeypatch.setattr(os, "geteuid", lambda: NOT_ROOT)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:], root.level = handlers, level
    structlog.reset_defaults()


@pytest.fixture(autouse=True)
def run_by_the_ci_for_what_it_reads(request: pytest.FixtureRequest) -> Iterator[None]:
    """A test that reads a file outside `backend/` runs in the CI when that file changes."""
    yield
    test_file = request.path.relative_to(BACKEND).as_posix()
    left_out = [file for file in outside_reads.take() if not jobs().run(test_file, file)]
    if left_out and (left_out := of_the_repository(left_out)):
        pytest.fail(
            f"{test_file} reads what the CI does not run it for: {', '.join(left_out)}. In "
            ".github/workflows/ci.yml, add the test file to the job `guards`, or the files to "
            "the pattern `read` (not documentation, for which `guards` alone runs). A test file "
            "that reads one when it is imported shows here at the first test that ran.",
            pytrace=False,
        )
