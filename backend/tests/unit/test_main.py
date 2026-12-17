"""The command `lekto`: its commands, and how the API and the worker start and stop.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import asyncio
import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from lekto.adapters.outbound.memory import FakeLogoFetcher, FakeOcr, FakeParser, MemorySearchIndex
from lekto.composition import container
from lekto.composition.__main__ import main
from lekto.composition.settings import load_settings
from lekto.core.domain.documents import DocumentChanges
from lekto.core.domain.master_data import Contact
from lekto.core.services.objects import text_key
from tests import builders
from tests.builders import PASSWORD, SECRET_KEY, TRUSTED_PROXY


@pytest.fixture
def sqlite_instance(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A migrated SQLite database in `tmp_path`; OCR and parser are fakes."""
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(tmp_path / "lekto.db"))
    monkeypatch.setitem(container.OCR_ENGINES, "ocrmypdf", lambda _: FakeOcr())
    monkeypatch.setitem(container.PARSERS, "layout", lambda _: FakeParser())
    assert main(["migrate"]) == 0


def test_valid_configuration_exits_zero_and_masks_secrets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    secret = tmp_path / "key"
    secret.write_text("top-secret")
    monkeypatch.setenv("LEKTO_MEILISEARCH_API_KEY_FILE", str(secret))
    monkeypatch.setenv("LEKTO_DB_TYPO", "x")

    assert main() == 0

    err = capsys.readouterr().err
    assert "top-secret" not in err
    events = [json.loads(line) for line in err.splitlines()]
    assert [e["event"] for e in events] == ["unknown configuration variable", "configuration valid"]
    assert events[0]["variable"] == "LEKTO_DB_TYPO"
    assert events[1]["meilisearch_api_key"] == "**********"


def test_external_language_models_are_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LEKTO_LLM_MODEL", "large")
    monkeypatch.setenv("LEKTO_EMBEDDING_BASE_URL", "http://127.128.129.23:11434/v1")
    monkeypatch.setenv("LEKTO_EMBEDDING_MODEL", "small")

    assert main() == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    warnings = [e for e in events if e["level"] == "warning"]
    assert [(e["variable"], e["host"]) for e in warnings] == [
        ("LEKTO_LLM_BASE_URL", "api.example.com")
    ]
    assert "outside the local network" in warnings[0]["event"]


def test_settings_anthropic_s_api_does_not_take_are_warned_of_and_the_start_goes_on(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_LLM_TYPE", "anthropic")
    monkeypatch.setenv("LEKTO_LLM_BASE_URL", "http://gateway:4000/v1")
    monkeypatch.setenv("LEKTO_LLM_MODEL", "claude-sonnet-5-5")

    assert main() == 0
    assert '"warning"' not in capsys.readouterr().err  # the defaults are not warned of

    monkeypatch.setenv("LEKTO_LLM_TEMPERATURE", "0.2")
    monkeypatch.setenv("LEKTO_LLM_SEED", "7")
    monkeypatch.setenv("LEKTO_LLM_RESPONSE_FORMAT", "json_object")
    assert main() == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    warnings = [e for e in events if e["level"] == "warning"]
    assert [e["variable"] for e in warnings] == [
        "LEKTO_LLM_TEMPERATURE",
        "LEKTO_LLM_SEED",
        "LEKTO_LLM_RESPONSE_FORMAT",
    ]
    assert warnings[0]["event"] == (
        "LEKTO_LLM_TEMPERATURE does not apply to LEKTO_LLM_TYPE=anthropic and is ignored"
    )


def test_anthropic_s_effort_is_warned_of_with_an_openai_compatible_endpoint(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_LLM_BASE_URL", "http://ollama:11434/v1")
    monkeypatch.setenv("LEKTO_LLM_MODEL", "qwen")
    monkeypatch.setenv("LEKTO_LLM_ANTHROPIC_EFFORT", "medium")
    monkeypatch.setenv("LEKTO_VISION_ANTHROPIC_EFFORT", "low")

    assert main() == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    warnings = [e for e in events if e["level"] == "warning"]
    assert [e["event"] for e in warnings] == [
        "LEKTO_LLM_ANTHROPIC_EFFORT does not apply to LEKTO_LLM_TYPE=openai-compatible and is "
        "ignored",
        "LEKTO_VISION_ANTHROPIC_EFFORT does not apply to LEKTO_VISION_TYPE=openai-compatible and "
        "is ignored",
    ]

    monkeypatch.setenv("LEKTO_VISION_TYPE", "anthropic")
    assert main() == 0
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [e["variable"] for e in events if e["level"] == "warning"] == [
        "LEKTO_LLM_ANTHROPIC_EFFORT"
    ]


def test_a_search_index_without_a_key_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_MEILISEARCH_URL", "http://meilisearch:7700")

    assert main() == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    [warning] = [e for e in events if e["level"] == "warning"]
    assert warning["variable"] == "LEKTO_MEILISEARCH_API_KEY"
    assert "without a key" in warning["event"]

    monkeypatch.setenv("LEKTO_MEILISEARCH_API_KEY", "a-key")
    assert main() == 0
    assert '"warning"' not in capsys.readouterr().err


def test_check_gives_the_image_the_settings_as_lekto_reads_them(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The image's scripts go by these lines, not by the environment as it is
    (`LEKTO_ROLE="api "`)."""
    monkeypatch.setenv("LEKTO_ROLE", " API ")
    monkeypatch.setenv("LEKTO_DB_TYPE", "SQLite ")
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", " /data/lekto.db ")
    monkeypatch.setenv("LEKTO_STORAGE_TYPE", " ")  # blank: not set
    monkeypatch.setenv("LEKTO_STORAGE_PATH", "/data/objects")
    monkeypatch.delenv("LEKTO_API_HOST", raising=False)
    monkeypatch.setenv("LEKTO_API_PORT", " 8000")

    assert main(["check", "--environment"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        "LEKTO_ROLE=api",
        "LEKTO_DB_TYPE=sqlite",
        "LEKTO_DB_SQLITE_PATH=/data/lekto.db",
        "LEKTO_STORAGE_TYPE=filesystem",
        "LEKTO_STORAGE_PATH=/data/objects",
        "LEKTO_API_HOST=0.0.0.0",
        "LEKTO_API_PORT=8000",
    ]
    assert main(["check"]) == 0
    assert capsys.readouterr().out == ""  # the configuration goes to the log, on stderr
    monkeypatch.setenv("LEKTO_STORAGE_PATH", "/data/a\nb")
    assert main(["check", "--environment"]) == 1
    assert "LEKTO_STORAGE_PATH must be a single line" in capsys.readouterr().err


def test_invalid_configuration_exits_one_with_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_DB_TYPE", "mysql")

    assert main() == 1

    assert "LEKTO_DB_TYPE" in capsys.readouterr().err


def test_migrate_sets_up_an_empty_sqlite_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "data" / "lekto.db"
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(path))

    assert main(["migrate"]) == 0
    assert main(["migrate"]) == 0  # up to date: nothing to do

    with sqlite3.connect(path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
    assert {"documents", "jobs", "outbox", "alembic_version"} <= tables
    events = [json.loads(line)["event"] for line in capsys.readouterr().err.splitlines()]
    assert events.count("database migrated") == 2


def test_reindex_needs_a_search_index(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["reindex"]) == 1
    assert "LEKTO_MEILISEARCH_URL is not set" in capsys.readouterr().err


def test_train_needs_a_classifier(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_CLASSIFIER_TYPE", "none")
    assert main(["train"]) == 1
    assert "LEKTO_CLASSIFIER_TYPE is none" in capsys.readouterr().err


@pytest.mark.usefixtures("sqlite_instance")
def test_train_without_confirmed_documents_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["train"]) == 1
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert "training the classifier failed" in [event["event"] for event in events]


def test_calibrate_needs_a_classifier(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_CLASSIFIER_TYPE", "none")
    assert main(["calibrate"]) == 1
    assert "LEKTO_CLASSIFIER_TYPE is none" in capsys.readouterr().err


@pytest.mark.usefixtures("sqlite_instance")
def test_calibrate_without_enough_confirmed_documents_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "calibration.md"
    assert main(["calibrate", "--output", str(report)]) == 1
    assert "fewer than 50 confirmed documents" in capsys.readouterr().err
    assert not report.exists()


@pytest.mark.usefixtures("sqlite_instance")
def test_calibrate_refuses_a_report_it_cannot_write_before_measuring(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "missing" / "calibration.md"
    assert main(["calibrate", "--output", str(report)]) == 1
    assert f"cannot write the report to {report}" in capsys.readouterr().err


@pytest.mark.usefixtures("sqlite_instance")
def test_calibrate_writes_a_report_of_numbers(tmp_path: Path) -> None:
    """Sixty confirmed letters of two contacts: the classifier (scikit-learn) learns from four
    fifths in memory and stores no model; without a search index, no neighbours."""
    asyncio.run(_confirmed_letters(60))
    report = tmp_path / "calibration.md"
    assert main(["calibrate", "--output", str(report)]) == 0
    text = report.read_text(encoding="utf-8")
    assert "60 confirmed documents, 12 held out" in text
    assert "| Tested | 12 | 12 | 0 | 0 |" in text  # without a type, a named one is wrong
    assert "Not measured" in text
    assert "Muster" not in text
    assert asyncio.run(_models()) == 0


async def _models() -> int:
    built = container.build_container(load_settings())
    try:
        async with built.unit_of_work() as uow:
            return len(await uow.classifier_models.list_all())
    finally:
        await built.aclose()


async def _confirmed_letters(count: int) -> None:
    settings = load_settings()
    built = container.build_container(settings)
    try:
        owner = builders.user()
        space = builders.space(owner)
        contacts = [
            Contact.create(name=name, now=builders.NOW)
            for name in ("Muster Stadtwerke", "Muster Bank")
        ]
        async with built.unit_of_work() as uow:
            await uow.users.add(owner)
            await uow.spaces.add(space)
            for contact in contacts:
                await uow.contacts.add(contact)
            await uow.commit()
        for index in range(count):
            contact = contacts[index % 2]
            text = f"{contact.name} {'Abschlag Strom' if index % 2 == 0 else 'Kontoauszug'} {index}"
            document = builders.processed(owner, space, content=text)
            document.apply_changes(DocumentChanges(contact_id=contact.id), {}, builders.NOW)
            document.mark_confirmed(builders.NOW)
            async with built.unit_of_work() as uow:
                await uow.documents.add(document)
                await uow.commit()
            await built.object_store.put(
                text_key(document.id), text.encode(), content_type="text/markdown"
            )
    finally:
        await built.aclose()


@pytest.mark.usefixtures("sqlite_instance")
def test_render_pages_queues_the_documents_without_page_images(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["render-pages"]) == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [e["documents"] for e in events if e["event"] == "render-pages queued"] == [0]


@pytest.mark.usefixtures("sqlite_instance")
def test_read_facts_queues_the_documents_to_read_the_facts_of(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["read-facts"]) == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [e["documents"] for e in events if e["event"] == "read-facts queued"] == [0]


@pytest.mark.usefixtures("sqlite_instance")
def test_fetch_logos_queues_the_contacts_without_a_logo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(container.LOGO_FETCHERS, "httpx2", lambda _: FakeLogoFetcher())

    # Off by default: Lekto asks no website.
    assert main(["fetch-logos"]) == 1
    assert "set LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED=true" in capsys.readouterr().err

    monkeypatch.setenv("LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED", "true")
    assert main(["fetch-logos"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [e["contacts"] for e in events if e["event"] == "fetch-logos queued"] == [0]


@pytest.mark.usefixtures("sqlite_instance")
def test_reparse_queues_the_documents_to_read_again(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["reparse"]) == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [e["documents"] for e in events if e["event"] == "reparse queued"] == [0]


@pytest.mark.usefixtures("sqlite_instance")
def test_reindex_rebuilds_the_index(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_MEILISEARCH_URL", "http://meilisearch:7700")
    index = MemorySearchIndex()
    monkeypatch.setitem(container.SEARCH_INDEXES, "meilisearch", lambda _: container.Opened(index))

    assert main(["reindex"]) == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    done = [event for event in events if event["event"] == "reindex finished"]
    assert [(e["documents"], e["queued"], e["removed"]) for e in done] == [(0, 0, 0)]


def test_failed_migration_exits_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, value in {
        "DB_TYPE": "postgres",
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "1",  # nothing listens here
        "DB_NAME": "lekto",
        "DB_USER": "lekto",
        "DB_PASSWORD": "secret",
    }.items():
        monkeypatch.setenv(f"LEKTO_{name}", value)

    assert main(["migrate"]) == 1

    assert "database migration failed" in capsys.readouterr().err


def test_a_service_only_runs_in_its_role(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEKTO_ROLE", "api")

    assert main(["worker"]) == 1
    monkeypatch.setenv("LEKTO_ROLE", "worker")
    assert main(["api"]) == 1

    events = [json.loads(line)["event"] for line in capsys.readouterr().err.splitlines()]
    assert "the worker does not run with LEKTO_ROLE=api" in events
    assert events[-1] == "the api does not run with LEKTO_ROLE=worker"


AS_ROOT = {"PUID": "0"} if os.geteuid() == 0 else {}
"""pytest as root (a container, `sudo`): the processes it starts run as root, which is meant
then. Read on import, before `clean_environment` sets another uid."""


def test_the_worker_stops_cleanly_on_sigterm(tmp_path: Path) -> None:
    """In a process of its own: start on SQLite and the filesystem, then SIGTERM."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("LEKTO_")}
    environment |= {
        "LEKTO_DB_SQLITE_PATH": str(tmp_path / "lekto.db"),
        "LEKTO_STORAGE_PATH": str(tmp_path / "objects"),
        "LEKTO_LOG_LEVEL": "INFO",
        "LEKTO_SECRET_KEY": SECRET_KEY,
        "LEKTO_API_FORWARDED_ALLOW_IPS": TRUSTED_PROXY,
        **AS_ROOT,
    }
    command = [sys.executable, "-m", "lekto.composition"]
    subprocess.run([*command, "migrate"], env=environment, check=True, capture_output=True)

    with subprocess.Popen(
        [*command, "worker"], env=environment, stderr=subprocess.PIPE, text=True
    ) as process:
        assert process.stderr is not None
        lines: list[str] = []
        for line in process.stderr:
            lines.append(line)
            if json.loads(line)["event"] == "worker started":
                break
        process.send_signal(signal.SIGTERM)
        lines += process.stderr.readlines()
        assert process.wait(timeout=30) == 0
    events = [json.loads(line)["event"] for line in lines]
    assert events[-2:] == ["worker stopping", "worker stopped"]
    # It kept its configuration for the admins' page of the settings.
    with sqlite3.connect(tmp_path / "lekto.db") as connection:
        row = connection.execute("SELECT worker_configuration FROM instance").fetchone()
    assert row is not None and row[0] is not None, "the worker kept no configuration"
    kept = {item["name"]: item for item in json.loads(row[0])["settings"]}
    assert (kept["log_level"]["value"], kept["log_level"]["source"]) == ("INFO", "environment")


def test_the_api_serves_health_and_stops_on_sigterm(tmp_path: Path) -> None:
    """In a process of its own: start on SQLite and the filesystem, on the port the operating
    system picks, which the start line names; ask /health, SIGTERM. The first admin is created
    from the configuration; the password never shows in the log."""
    password_file = tmp_path / "admin-password"
    password_file.write_text(PASSWORD + "\n")
    environment = {key: value for key, value in os.environ.items() if not key.startswith("LEKTO_")}
    environment |= {
        "LEKTO_DB_SQLITE_PATH": str(tmp_path / "lekto.db"),
        "LEKTO_STORAGE_PATH": str(tmp_path / "objects"),
        "LEKTO_API_HOST": "127.0.0.1",
        "LEKTO_API_PORT": "0",
        "LEKTO_SECRET_KEY": SECRET_KEY,
        "LEKTO_API_FORWARDED_ALLOW_IPS": TRUSTED_PROXY,
        "LEKTO_ADMIN_USERNAME": "admin",
        "LEKTO_ADMIN_PASSWORD_FILE": str(password_file),
        **AS_ROOT,
    }
    command = [sys.executable, "-m", "lekto.composition"]
    subprocess.run([*command, "migrate"], env=environment, check=True, capture_output=True)

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with subprocess.Popen(
        [*command, "api"], env=environment, stderr=subprocess.PIPE, text=True
    ) as process:
        assert process.stderr is not None
        lines: list[str] = []
        port = None
        for line in process.stderr:
            lines.append(line)
            event = json.loads(line)
            if event["event"] == "api started":
                port = event["port"]
                break
        assert port is not None, "".join(lines)
        with opener.open(f"http://127.0.0.1:{port}/api/v1/health", timeout=5) as answer:
            health = json.load(answer)
        login = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/auth/login",
            data=json.dumps({"username": "admin", "password": PASSWORD}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(login, timeout=5) as answer:
            signed_in = json.load(answer)
            cookie = answer.headers["Set-Cookie"]
        process.send_signal(signal.SIGTERM)
        output = "".join(lines) + process.stderr.read()
        assert process.wait(timeout=30) == 0, output
    assert health == {"status": "ok", "checks": {"database": "ok", "object_store": "ok"}}
    assert signed_in["user"]["role"] == "admin"
    assert cookie.startswith("__Host-lekto_session=") and "Secure" in cookie
    assert "first admin created" in output
    assert PASSWORD not in output


def _events(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [json.loads(line)["event"] for line in capsys.readouterr().err.splitlines()]


def test_check_schema_tells_whether_the_database_is_migrated(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "data" / "lekto.db"
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(path))

    assert main(["check-schema"]) == 1
    assert not path.exists()  # looking does not create the file
    assert "the database schema is not migrated" in _events(capsys)

    assert main(["migrate"]) == 0
    capsys.readouterr()
    assert main(["check-schema"]) == 0
    assert "database schema is current" in _events(capsys)


def test_check_schema_rejects_a_database_of_a_newer_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "lekto.db"
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(path))
    assert main(["migrate"]) == 0
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE alembic_version SET version_num = '9999'")
    capsys.readouterr()

    started = time.monotonic()
    assert main(["check-schema", "--wait", "30"]) == 1  # no waiting

    assert time.monotonic() - started < 10
    assert any("newer version" in event for event in _events(capsys))


def test_check_schema_only_reads_a_sqlite_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # A missing file stays missing, and so does its directory: the migration creates them.
    missing = tmp_path / "data" / "lekto.db"
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(missing))
    assert main(["check-schema"]) == 1
    assert not missing.parent.exists()

    # A fresh file the migration just created is not switched to WAL by the check.
    fresh = tmp_path / "fresh.db"
    fresh.touch()
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(fresh))
    assert main(["check-schema"]) == 1
    assert fresh.stat().st_size == 0
    assert not (tmp_path / "fresh.db-wal").exists()
    capsys.readouterr()


def test_check_schema_waits_for_the_migration(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "lekto.db"
    monkeypatch.setenv("LEKTO_DB_SQLITE_PATH", str(path))
    monkeypatch.setattr("lekto.composition.database.SCHEMA_POLL_INTERVAL", 0.1)

    timer = threading.Timer(1.0, lambda: main(["migrate"]))
    timer.start()
    try:
        assert main(["check-schema", "--wait", "30"]) == 0
    finally:
        timer.join()

    assert "waiting for the database schema to be migrated" in _events(capsys)


def test_wait_only_goes_with_check_schema(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["migrate", "--wait", "5"])
    assert "unrecognized arguments: --wait" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("command", "target"),
    [
        (["evaluate", "--fake"], "lekto.composition.__main__.run_evaluation"),
        (["check-schema"], "lekto.composition.__main__.check_schema"),
    ],
)
def test_a_command_that_breaks_logs_why_and_exits_one(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    target: str,
) -> None:
    async def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(target, broken)
    assert main(command) == 1
    failed = [json.loads(line) for line in capsys.readouterr().err.splitlines()][-1]
    assert failed["level"] == "error" and "RuntimeError: broken" in failed["exception"]


@pytest.fixture
def environment() -> Iterator[None]:
    """`--env-file` changes the process' environment; it is restored afterwards."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


def test_the_settings_can_come_from_a_file(
    environment: None, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "dev.env"
    path.write_text(
        f"LEKTO_SECRET_KEY={SECRET_KEY}\nLEKTO_DB_SQLITE_PATH={tmp_path / 'dev.db'}\n"
        "LEKTO_API_FORWARDED_ALLOW_IPS=127.0.0.1\n"
    )
    os.environ["LEKTO_DB_TYPO"] = "from the environment, not the file"

    assert main(["--env-file", str(path)]) == 0
    assert main(["check", "--env-file", str(path)]) == 0  # after the command, too

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert "unknown configuration variable" not in [e["event"] for e in events]
    assert events[-1]["db_sqlite_path"] == str(tmp_path / "dev.db")


def test_a_file_that_is_no_setting_exits_one(
    environment: None, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "dev.env"
    path.write_text("LEKTO_DB_NAME=two words\n")
    assert main(["--env-file", str(path)]) == 1
    assert "needs quotes" in capsys.readouterr().err


def test_the_settings_can_come_from_a_configuration_file(
    environment: None, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "lekto.yaml"
    path.write_text(f"db:\n  sqlite_path: {tmp_path / 'lekto.db'}\nllm_api_key: inline\n")
    path.chmod(0o644)

    assert main(["check", "--config", str(path)]) == 0

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    warning, valid = events[-2], events[-1]
    assert warning["event"].startswith(f"{path} holds secrets (llm_api_key)")
    assert valid["config_file"] == str(path)
    assert valid["sources"]["file"] == ["db_sqlite_path", "llm_api_key"]
    assert "secret_key" in valid["sources"]["environment"]
    assert valid["llm_api_key"] == "**********"


def test_an_invalid_configuration_file_exits_one(
    environment: None, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "lekto.yaml"
    path.write_text("db_prot: 5\n")
    assert main(["--config", str(path)]) == 1
    assert "db_prot is no setting; did you mean db_port?" in capsys.readouterr().err


def test_as_root_it_warns_and_stops_unless_root_is_meant(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.delenv("PUID", raising=False)
    assert main(["check"]) == 1
    assert "lekto-run lekto" in capsys.readouterr().err
    monkeypatch.setenv("PUID", "0")
    assert main(["check"]) == 0


def test_the_command_is_called_lekto(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert out.startswith("usage: lekto ")
    assert "reindex          rebuild the search index" in out
