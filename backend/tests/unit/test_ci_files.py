"""Which unit tests the CI runs for a changed file, as the fixture that holds them to it reads it
(`tests/ci_files.py`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-guards.md`."""

import os
import subprocess
from importlib.util import cache_from_source
from pathlib import Path

import pytest
import yaml

from tests.ci_files import Jobs, OutsideReads, held_to_the_ci, jobs, of_the_repository
from tests.repository import ROOT

WORKFLOW = r"""
          code='^backend/'
          read='^docs/|^web/labels\.json$'
          backend_tests="$code|$read"
          prose='\.md$|^docs/'
          data='^examples/'
          files=$(git diff)
      - run: pytest tests/unit/test_all.py
          tests/unit/adapters/test_page.py
"""


@pytest.mark.parametrize(
    ("test_file", "changed", "runs"),
    [
        ("tests/unit/test_one.py", "backend/a.py", True),
        ("tests/unit/test_one.py", "web/labels.json", True),
        ("tests/unit/test_one.py", "web/labels_json", False),
        ("tests/unit/test_one.py", "web/a.ts", False),
        # Documentation only: the whole suite does not run, whatever its pattern says.
        ("tests/unit/test_one.py", "docs/index.md", False),
        ("tests/unit/test_all.py", "docs/index.md", True),
        ("tests/unit/adapters/test_page.py", "web/a.ts", True),
    ],
)
def test_a_changed_file_runs_the_tests_the_workflow_names(
    test_file: str, changed: str, runs: bool
) -> None:
    assert Jobs.of(WORKFLOW).run(test_file, changed) is runs


def test_a_sample_among_the_data_is_no_documentation() -> None:
    of = Jobs.of(WORKFLOW.replace("read='", "read='^examples/|"))
    assert of.run("tests/unit/test_one.py", "examples/a.md")


def test_the_workflow_is_read() -> None:
    assert {"backend_tests", "prose", "data"} <= set(jobs().patterns)
    for test_file in jobs().guards:
        assert (ROOT / "backend" / test_file).is_file(), test_file


@pytest.mark.parametrize(
    ("changed", "suite"),
    [
        ("backend/src/lekto/core/domain/users.py", True),
        ("backend/tests/samples/a.md", True),
        ("examples/documents/README.md", True),
        ("web/package.json", True),
        (".github/workflows/ci.yml", True),
        ("web/src/lib/dates.ts", False),
        ("LICENSE", False),
        ("README.md", False),
        ("docs/reference/configuration.md", False),
    ],
)
def test_the_workflow_runs_the_suite_or_the_guards(
    changed: str, suite: bool, tmp_path: Path
) -> None:
    started = started_for(tmp_path, changed)
    assert ("backend=true" in started, "guards=true" in started) == (suite, not suite)
    assert jobs().run("tests/unit/test_other.py", changed) is suite


def test_the_page_of_the_keys_runs_the_web_s_test_of_it(tmp_path: Path) -> None:
    """`web/src/lib/shortcuts-docs.test.ts` compares the page with the keys."""
    page = "docs/use/keyboard.md"
    assert "guards_web=true" in started_for(tmp_path, page)
    assert "web=true" in started_for(tmp_path, page, "LICENSE")
    assert "guards_web=true" not in started_for(tmp_path, "docs/use/inbox.md")
    assert "web=true" not in started_for(tmp_path, "docs/use/inbox.md", "LICENSE")


def started_for(tmp_path: Path, *changed: str) -> set[str]:
    """What the script of the job `changes` itself starts for a pull request that changes these
    files."""
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    (script,) = [step["run"] for step in workflow["jobs"]["changes"]["steps"] if "run" in step]
    git = tmp_path / "git"
    git.write_text(f'#!/bin/sh\n[ "$1" != diff ] || printf "%s\\n" {" ".join(changed)}\n')
    git.chmod(0o755)
    output = tmp_path / "output"
    output.write_text("")
    subprocess.run(
        ["bash", "-e", "-c", script],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_OUTPUT": str(output),
            "BASE": "main",
            "EVENT": "pull_request",
            "DRAFT": "false",
        },
        check=True,
        capture_output=True,
    )
    return set(output.read_text().split())


def test_the_files_opened_outside_the_backend_are_noted() -> None:
    reads = OutsideReads()
    reads._note("open", (str(ROOT / "docs" / "index.md"), "r", 0))
    reads._note("open", (ROOT / "migration" / ".." / "zensical.toml", None, 0))
    reads._note("open", ("../LICENSE", "r", 0))
    reads._note("open", (cache_from_source(f"{ROOT}/migration/one.py"), "rb", 0))
    reads._note("open", (str(ROOT / "backend" / "pyproject.toml"), "r", 0))
    reads._note("open", (3, "r", 0))
    reads._note("import", (str(ROOT / "docs" / "404.md"),))
    assert reads.take() == {"docs/index.md", "zensical.toml", "LICENSE", "migration/one.py"}
    assert reads.take() == set()


def test_what_git_ignores_is_none_of_the_repository_s() -> None:
    assert of_the_repository(["web/build/index.html", "README.md", ".knowledge/INDEX.md"]) == [
        "README.md"
    ]


def test_a_test_that_reads_what_the_ci_does_not_run_it_for_fails(
    run_by_the_ci: OutsideReads,
) -> None:
    def read(test_file: str, *files: str) -> None:
        held = held_to_the_ci(test_file, run_by_the_ci)
        next(held)
        for file in files:
            (ROOT / file).read_bytes()
        assert next(held, None) is None

    (guard, *_) = jobs().guards
    read(guard, "LICENSE", "web/package.json")
    read("tests/unit/test_other.py", "web/package.json")
    with pytest.raises(pytest.fail.Exception, match=r"test_other\.py reads .* for: LICENSE\. In"):
        read("tests/unit/test_other.py", "LICENSE", "web/package.json")
