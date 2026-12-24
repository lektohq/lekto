""".devcontainer/dev-setup.sh creates the database the instance's configuration file names."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.repository import ROOT

DEVCONTAINER = ROOT / ".devcontainer"
# Stands in for asyncpg: prints what the script connects to and what it runs.
ASYNCPG = """\
import json


class _Connection:
    async def fetchval(self, query, name):
        print("asked " + json.dumps(name))

    async def execute(self, statement):
        print("ran " + json.dumps(statement))

    async def close(self):
        pass


async def connect(**arguments):
    print("connected " + json.dumps(arguments))
    return _Connection()
"""
KEY = "ZGV2LWtleS1kZXYta2V5LWRldi1rZXktZGV2LWtleS0="


def run(tmp_path: Path, config: str | None) -> dict[str, object]:
    """Run the script in a copy of the repository's parts it needs, with `config` as
    dev.local.yaml (None: it writes its own from the example); what it connected with and the
    statements it ran."""
    devcontainer = tmp_path / ".devcontainer"
    devcontainer.mkdir()
    (tmp_path / "backend").mkdir()  # no web/build: the UI is built after the setup
    for name in ("dev-setup.sh", "dev.local.example.yaml"):
        shutil.copy(DEVCONTAINER / name, devcontainer / name)
    if config is not None:
        (devcontainer / "dev.local.yaml").write_text(config, encoding="utf-8")
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "asyncpg.py").write_text(ASYNCPG, encoding="utf-8")
    uv = stubs / "uv"  # `uv run python …` runs this test's Python
    uv.write_text(f'#!/bin/sh\nshift 2\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    uv.chmod(0o755)
    environment = {
        **os.environ,
        "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(stubs),
        # The devcontainer's variables are the tests', not the instance's.
        "LEKTO_DB_NAME": "lekto",
    }
    done = subprocess.run(
        ["bash", str(devcontainer / "dev-setup.sh")],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    found: dict[str, object] = {}
    for line in done.stdout.splitlines():
        kind, _, rest = line.partition(" ")
        if kind in ("connected", "asked", "ran"):
            found[kind] = json.loads(rest)
    return found


def flat(name: str) -> str:
    return (
        f'secret_key: "{KEY}"\nsession_cookie_secure: false\nui_dir: ../web/build\n'
        f"db_type: postgres\ndb_host: postgres\ndb_name: {name}\n"
        "db_user: lekto\ndb_password: lekto\n"
    )


@pytest.mark.parametrize("config", [None, flat("lekto_dev")], ids=["the example", "flat names"])
def test_it_creates_the_database_of_the_file(tmp_path: Path, config: str | None) -> None:
    found = run(tmp_path, config)

    assert found["asked"] == "lekto_dev"
    assert found["ran"] == 'CREATE DATABASE "lekto_dev"'
    assert found["connected"] == {
        "host": "postgres",
        "port": 5432,
        "user": "lekto",
        "password": "lekto",
        "database": "postgres",
    }


def test_digits_stay_the_text_written(tmp_path: Path) -> None:
    sections = (
        f'secret_key: "{KEY}"\nsession_cookie_secure: false\ndb:\n  type: postgres\n'
        "  host: postgres\n  name: 0123\n  user: 2026_12\n  password: 007\n"
    )
    found = run(tmp_path, sections)

    assert found["ran"] == 'CREATE DATABASE "0123"'
    connected = found["connected"]
    assert isinstance(connected, dict)
    assert (connected["user"], connected["password"]) == ("2026_12", "007")


def test_a_file_without_a_database_server_creates_none(tmp_path: Path) -> None:
    found = run(tmp_path, f'secret_key: "{KEY}"\nsession_cookie_secure: false\n')

    assert found == {}
