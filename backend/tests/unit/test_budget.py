"""The watch over the CPU time of the unit tests (`tests/budget.py`)."""

import gc
import importlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests import budget
from tests.budget import BUDGET, Watch, aside
from tests.budget_exceptions import EXCEPTIONS

UNIT = Path(__file__).parent
BURNING = "import time\nwhile time.process_time() < 0.1: pass"

TESTS = """
import time

import pytest


def burn():
    until = time.process_time() + 0.06
    while time.process_time() < until:
        pass


@pytest.fixture(scope="module")
def shared():
    burn()


@pytest.fixture
def own():
    yield
    burn()


@pytest.mark.unit
def test_quick(shared): ...


@pytest.mark.unit
def test_long():
    burn()


@pytest.mark.unit
def test_long_in_its_fixture(own): ...


@pytest.mark.unit
def test_listed():
    burn()


@pytest.mark.unit
def test_long_and_failing():
    burn()
    raise AssertionError("its own")


def test_long_of_another_layer():
    burn()
"""


def burn(seconds: float) -> None:
    """Take `seconds` of CPU time."""
    until = time.process_time() + seconds
    while time.process_time() < until:
        pass


def test_a_test_may_take_the_budget_unless_the_list_names_it() -> None:
    watch = Watch(
        exceptions={
            "a/test_x.py": (2, "the file"),
            "a/test_x.py::TestThese": (3, "the class"),
            "a/test_x.py::TestThese::test_one": (4, "the test"),
            "test_y.py::test_one": (5, "all its cases"),
        }
    )
    allowed = {
        "tests/unit/a/test_x.py::test_any": 2,
        "tests/unit/a/test_x.py::TestThese::test_other": 3,
        "tests/unit/a/test_x.py::TestThese::test_one": 4,
        "tests/unit/a/test_x.py::TestThese::test_one[case]": 4,
        "tests/unit/a/test_x.py::TestThese::test_one_more": 3,  # only begins like the one named
        "tests/unit/test_y.py::test_one[a-b]": 5,
        "tests/unit/test_y.py::test_other": BUDGET,
        "tests/unit/b/test_x.py::test_any": BUDGET,
    }
    assert {name: watch.allowed(name) for name in allowed} == allowed


def test_every_exception_names_tests_there_are_and_what_they_do() -> None:
    for key, (seconds, what) in EXCEPTIONS.items():
        file, *names = key.split("::")
        assert (UNIT / file).is_file(), key
        with aside():  # not imported yet where only this file runs
            found: object = importlib.import_module(
                "tests.unit." + file.removesuffix(".py").replace("/", ".")
            )
        for name in names:
            found = getattr(found, name.partition("[")[0], None)
            assert found is not None, key
        assert seconds > BUDGET, key
        assert what.strip(), key


def test_the_watch_counts_the_cpu_time_of_the_test_and_of_its_child_processes() -> None:
    watch = Watch()
    watch.start()
    burn(0.05)
    assert 0.05 <= watch.spent() < 0.5
    subprocess.run([sys.executable, "-I", "-S", "-c", BURNING], check=True)
    assert watch.spent() >= 0.15


def test_waiting_is_not_counted() -> None:
    watch = Watch()
    watch.start()
    time.sleep(0.1)
    assert watch.spent() < 0.05


def test_what_runs_aside_and_the_garbage_collector_are_not_counted() -> None:
    watch = Watch()
    watch.start()
    with watch.aside():
        burn(0.05)
        with watch.aside():  # one inside another
            burn(0.05)
        burn(0.05)
    watch.collecting("start", {})
    burn(0.05)
    watch.collecting("stop", {})
    assert watch.spent() < 0.05
    burn(0.05)
    assert 0.05 <= watch.spent() < 0.1

    watch.start()
    assert watch.spent() < 0.05  # the next test begins at nothing


def test_a_unit_test_over_its_time_fails_with_what_to_do(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\nmarkers = unit\nasyncio_default_fixture_loop_scope = function\n")
    pytester.makepyfile(test_these=TESTS)
    watch = Watch(budget=0.03, exceptions={"test_these.py::test_listed": (5, "is listed")})
    gc.callbacks.append(watch.collecting)
    try:
        run = pytester.inline_run("-p", "no:cacheprovider", plugins=[watch])
    finally:
        gc.callbacks.remove(watch.collecting)

    passed, skipped, failed = run.listoutcomes()
    assert len(passed) == 6 - 1 and not skipped  # the calls; one fails by itself
    failures = {report.nodeid.partition("::")[2]: report for report in failed}
    assert {name: report.when for name, report in failures.items()} == {
        "test_long": "teardown",
        "test_long_in_its_fixture": "teardown",
        "test_long_and_failing": "call",
    }
    told = str(failures["test_long"].longrepr)
    assert told.startswith("test_these.py::test_long took 0.1 s of CPU time; it may take 0.03 s.")
    assert "`tests/budget_exceptions.py`" in told


def test_this_run_is_watched(request: pytest.FixtureRequest) -> None:
    config = request.config
    watched = config.pluginmanager.get_plugin(budget.NAME) is budget.WATCH
    assert watched is not config.getoption(budget.OPTION)
    assert (budget.WATCH.collecting in gc.callbacks) is watched
