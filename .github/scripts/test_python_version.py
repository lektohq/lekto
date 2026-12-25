"""The checks of the backend and the migration client run on the Python their images ship:
`python3 -m unittest discover -s .github/scripts`.

`backend/.python-version` and `migration/.python-version` name the Python `uv` takes in CI and in
the devcontainer; `requires-python` of each promises no older one. Renovate raises the images'
base without them."""

import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The Dockerfile of each project's image.
PROJECTS = {"backend": "Dockerfile", "migration": "migration/Dockerfile"}
# `FROM python:3.15.2-slim…`, with or without `--platform=…`.
FROM_PYTHON = re.compile(r"^FROM (?:--platform=\S+ )?python:(\d+\.\d+)", re.MULTILINE)


def image_pythons() -> dict[str, set[str]]:
    """Major.Minor of the Python base of each Dockerfile that builds on one."""
    found: dict[str, set[str]] = {}
    for dockerfile in (*ROOT.glob("Dockerfile"), *ROOT.glob("*/Dockerfile")):
        versions = set(FROM_PYTHON.findall(dockerfile.read_text(encoding="utf-8")))
        if versions:
            found[dockerfile.relative_to(ROOT).as_posix()] = versions
    return found


class PythonVersionTest(unittest.TestCase):
    def test_every_image_runs_the_python_of_the_checks(self) -> None:
        pinned = {}
        for project, dockerfile in PROJECTS.items():
            version = (ROOT / project / ".python-version").read_text(encoding="utf-8").strip()
            self.assertRegex(version, r"^\d+\.\d+$", project)
            pinned[dockerfile] = {version}
        self.assertEqual(image_pythons(), pinned)

    def test_no_project_promises_a_python_the_checks_do_not_run_on(self) -> None:
        for project in PROJECTS:
            version = (ROOT / project / ".python-version").read_text(encoding="utf-8").strip()
            about = tomllib.loads((ROOT / project / "pyproject.toml").read_text(encoding="utf-8"))
            self.assertEqual(about["project"]["requires-python"], f">={version}", project)


if __name__ == "__main__":
    unittest.main()
