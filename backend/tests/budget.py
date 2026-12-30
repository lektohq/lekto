"""The time a unit test may take: `BUDGET` seconds of CPU time over its setup, run and
teardown, in this process and in the ones it started and waited for. Not counted is what falls
to a test by chance: a fixture of a wider scope it is the first to need, what a helper builds
once for many tests (`aside`), and the garbage collector.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

import gc
import resource
import time
from collections.abc import Generator, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from typing import Any

import pytest

from tests.budget_exceptions import EXCEPTIONS

BUDGET = 1.0
"""The seconds of CPU time a unit test may take that `EXCEPTIONS` does not name."""

OPTION = "--no-budget"
NAME = "unit-test-budget"


def cpu() -> float:
    """The CPU time of this process and of the ones it started and waited for, in seconds."""
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


class Watch:
    """Counts the CPU time of the test that runs, and fails a unit test that passed but took
    more than it may: as an error of its teardown, after which its time is known.

    `exceptions`: the tests that may take more than `budget`, as `EXCEPTIONS` names them."""

    def __init__(
        self, budget: float = BUDGET, exceptions: Mapping[str, tuple[float, str]] = EXCEPTIONS
    ) -> None:
        self._budget = budget
        self._exceptions = exceptions
        self._started = 0.0
        self._aside = 0.0
        self._depth = 0
        self._since = 0.0
        self._passed = True

    def allowed(self, nodeid: str) -> float:
        """The seconds of CPU time the test `nodeid` may take."""
        name = nodeid.removeprefix("tests/unit/")
        fitting = [
            key
            for key in self._exceptions
            if name == key or name.startswith((f"{key}::", f"{key}["))
        ]
        return self._exceptions[max(fitting, key=len)][0] if fitting else self._budget

    def verdict(self, nodeid: str, spent: float) -> str | None:
        """What to do about the test `nodeid` that took `spent` seconds of CPU time, if that is
        more than it may take."""
        most = self.allowed(nodeid)
        if spent <= most:
            return None
        return (
            f"{nodeid} took {spent:.1f} s of CPU time; it may take {most:g} s. Make it faster, "
            "have what it builds for other tests too built once (`tests/budget.py::aside`), or "
            "name it in `tests/budget_exceptions.py` with what it does."
        )

    def start(self) -> None:
        """A test begins."""
        self._aside = 0.0
        self._passed = True
        self._started = cpu()

    def spent(self) -> float:
        """The CPU time of the test that runs, so far."""
        return cpu() - self._started - self._aside

    @contextmanager
    def aside(self) -> Iterator[None]:
        """What runs inside is not counted for the test that runs."""
        self._leave_the_test()
        try:
            yield
        finally:
            self._back_in_the_test()

    def collecting(self, phase: str, info: Mapping[str, int]) -> None:
        """For `gc.callbacks`: the garbage collector starts or stops."""
        if phase == "start":
            self._leave_the_test()
        else:
            self._back_in_the_test()

    def _leave_the_test(self) -> None:
        if self._depth == 0:
            self._since = cpu()
        self._depth += 1

    def _back_in_the_test(self) -> None:
        self._depth -= 1
        if self._depth == 0:
            self._aside += cpu() - self._since

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item: pytest.Item) -> Generator[None, Any, Any]:
        self.start()
        return (yield)

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef: pytest.FixtureDef[Any]) -> Generator[None, Any, Any]:
        if fixturedef.scope == "function":
            return (yield)
        with self.aside():
            return (yield)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(
        self, item: pytest.Item, call: pytest.CallInfo[None]
    ) -> Generator[None, pytest.TestReport, pytest.TestReport]:
        report = yield
        self._passed = self._passed and report.passed
        if call.when == "teardown" and self._passed and item.get_closest_marker("unit"):
            wrong = self.verdict(item.nodeid, self.spent())
            if wrong is not None:
                report.outcome = "failed"
                report.longrepr = wrong
        return report


WATCH = Watch()
"""The watch of this process."""


def aside() -> AbstractContextManager[None]:
    """What runs inside is not counted for the test that runs: for what a helper builds once
    for the tests of a process."""
    return WATCH.aside()


def watch(config: pytest.Config) -> None:
    """Have `WATCH` hold the unit tests of this run to their time, unless `OPTION` is given."""
    if not config.getoption(OPTION):
        gc.callbacks.append(WATCH.collecting)
        config.pluginmanager.register(WATCH, NAME)
