"""The backend's checks run on the Python the images ship: `python3 -m unittest discover -s
.github/scripts`.

`backend/.python-version` names the Python `uv` takes in CI and in the devcontainer. Renovate
raises the images' base without it."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
        pinned = (ROOT / "backend/.python-version").read_text(encoding="utf-8").strip()
        self.assertRegex(pinned, r"^\d+\.\d+$")
        images = image_pythons()
        self.assertLessEqual({"Dockerfile", "migration/Dockerfile"}, set(images))
        self.assertEqual(images, {name: {pinned} for name in images})


if __name__ == "__main__":
    unittest.main()
