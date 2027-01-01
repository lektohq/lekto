"""pnpm and uv wait as long as Renovate does: `python3 -m unittest discover -s .github/scripts`.

Renovate proposes a release 10 days after it came out at the earliest (`renovate.json`). pnpm
(`web/pnpm-workspace.yaml`, in minutes) and uv (`exclude-newer` in each `pyproject.toml`) keep their
own age at every resolution, transitive packages and Renovate's lock runs included; all are the
same.

Why it is built so: `.knowledge/architecture/lekto-reasons-ci-release.md`."""

import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ("backend", "migration")
DAYS = re.compile(r"(\d+) days")
PNPM = re.compile(r"^minimumReleaseAge: (\d+)$", re.MULTILINE)


class ReleaseAgeTest(unittest.TestCase):
    def setUp(self) -> None:
        renovate = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
        self.age = renovate["minimumReleaseAge"]
        days = DAYS.fullmatch(self.age)
        self.assertIsNotNone(days, self.age)
        assert days is not None
        self.days = int(days.group(1))

    def test_pnpm_waits_as_long_as_renovate(self) -> None:
        workspace = (ROOT / "web" / "pnpm-workspace.yaml").read_text(encoding="utf-8")
        minutes = PNPM.search(workspace)
        self.assertIsNotNone(minutes, "no minimumReleaseAge in web/pnpm-workspace.yaml")
        assert minutes is not None
        self.assertEqual(int(minutes.group(1)), self.days * 24 * 60)

    def test_uv_waits_as_long_as_renovate(self) -> None:
        for project in PROJECTS:
            with self.subTest(project):
                settings = tomllib.loads(
                    (ROOT / project / "pyproject.toml").read_text(encoding="utf-8")
                )
                self.assertEqual(settings["tool"]["uv"]["exclude-newer"], self.age)
                # The lock file was written with it.
                lock = tomllib.loads((ROOT / project / "uv.lock").read_text(encoding="utf-8"))
                self.assertEqual(lock["options"]["exclude-newer-span"], f"P{self.days}D")


if __name__ == "__main__":
    unittest.main()
