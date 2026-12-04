"""The devcontainer's `uv` gives each uv project an environment of its own:
`python3 -m unittest discover -s .github/scripts`.

The wrapper (`.devcontainer/uv`) picks the environment by the project, which `--directory` and
`--project` name among uv's own arguments, not among those of the program `uv run` starts; any
uv project below /workspaces gets one by its folder, so no unknown one installs into the
backend's (review 0.19, OP-11). Run on a copy whose paths point into a temporary folder, with a
stand-in for the real uv that prints what it got.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WRAPPER = Path(__file__).resolve().parents[2] / ".devcontainer" / "uv"
PROJECTS = (
    "lekto/backend",
    "lekto/migration",
    "lekto/examples/model-calls",
    "pylekto",
    "lekto-homeassistant",
)
FOLDERS = ("lekto/migration/src", "lekto/web", "pylekto/src/pylekto", "lekto-knowledge")
REAL = '#!/usr/bin/env bash\necho "$UV_PROJECT_ENVIRONMENT ${VIRTUAL_ENV-unset}"\n'


class UvWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, root)
        self.workspaces = root / "workspaces"
        self.home = root / "home"
        for project in PROJECTS:
            (self.workspaces / project).mkdir(parents=True)
            (self.workspaces / project / "pyproject.toml").write_text("[project]\n")
        for folder in FOLDERS:
            (self.workspaces / folder).mkdir(parents=True, exist_ok=True)
        real = root / "real-uv"
        real.write_text(REAL, encoding="utf-8")
        real.chmod(0o755)
        text = WRAPPER.read_text(encoding="utf-8")
        for name, value in (("real", real), ("home", self.home), ("workspaces", self.workspaces)):
            line = next(line for line in text.splitlines() if line.startswith(f"{name}="))
            text = text.replace(line, f"{name}={value}", 1)
        self.wrapper = root / "uv"
        self.wrapper.write_text(text, encoding="utf-8")
        self.wrapper.chmod(0o755)
        self.backend = f"{self.home}/.venv"
        self.environment = {
            key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"
        } | {"UV_PROJECT_ENVIRONMENT": self.backend}

    def uv(self, where: str, *arguments: str, **environment: str) -> tuple[str, str]:
        """What the real uv gets: UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV."""
        result = subprocess.run(
            [str(self.wrapper), *arguments],
            cwd=self.workspaces / where,
            env={**self.environment, **environment},
            capture_output=True,
            text=True,
            check=True,
        )
        project, virtual = result.stdout.split()
        return project, virtual

    def venv(self, name: str) -> str:
        return f"{self.home}/.venvs/{name}"

    def test_the_four_projects_keep_their_environments(self) -> None:
        self.assertEqual(self.uv("lekto/backend", "run", "pytest")[0], self.backend)
        self.assertEqual(self.uv("lekto/migration/src", "sync")[0], self.venv("lekto-migration"))
        self.assertEqual(self.uv("pylekto/src/pylekto", "run", "x")[0], self.venv("pylekto"))
        self.assertEqual(
            self.uv("lekto-homeassistant", "sync")[0], self.venv("lekto-homeassistant")
        )

    def test_a_project_named_by_option_counts(self) -> None:
        migration = self.venv("lekto-migration")
        self.assertEqual(self.uv("lekto", "run", "--project", "migration", "x")[0], migration)
        self.assertEqual(self.uv("lekto", "--directory=migration", "run", "x")[0], migration)
        self.assertEqual(
            self.uv("lekto", "run", "--with", "httpx", "--project", "migration")[0], migration
        )
        # --project is relative to --directory, as uv reads it.
        self.assertEqual(
            self.uv(".", "--directory", "lekto", "--project", "migration", "sync")[0], migration
        )

    def test_the_options_of_the_program_uv_runs_do_not_count(self) -> None:
        for arguments in (
            ("run", "pytest", "--project", "../migration"),
            ("run", "-m", "pytest", "--directory=../migration"),
            ("run", "--", "pytest", "--project", "../migration"),
            ("run", "--project=.", "python", "-c", "x", "--project", "../migration"),
        ):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.uv("lekto/backend", *arguments)[0], self.backend)

    def test_any_other_project_gets_an_environment_of_its_own(self) -> None:
        self.assertEqual(
            self.uv("lekto/examples/model-calls", "run", "x")[0],
            self.venv("lekto-examples-model-calls"),
        )

    def test_without_a_project_it_stays_with_the_backend(self) -> None:
        self.assertEqual(self.uv("lekto/web", "run", "x")[0], self.backend)
        self.assertEqual(self.uv("lekto-knowledge", "run", "tools/index.py")[0], self.backend)

    def test_another_environment_set_is_kept(self) -> None:
        other = "/elsewhere/.venv"
        self.assertEqual(self.uv("pylekto", "sync", UV_PROJECT_ENVIRONMENT=other)[0], other)

    def test_an_activated_backend_environment_follows(self) -> None:
        pylekto = self.venv("pylekto")
        self.assertEqual(self.uv("pylekto", "sync", VIRTUAL_ENV=self.backend), (pylekto, pylekto))
        self.assertEqual(self.uv("pylekto", "sync"), (pylekto, "unset"))


if __name__ == "__main__":
    unittest.main()
