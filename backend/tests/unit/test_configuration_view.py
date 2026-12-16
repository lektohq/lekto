"""The settings of this process as the page of the settings shows them
(`composition.configuration`)."""

import logging
from pathlib import Path
from typing import Any

import pytest
import yaml

from lekto.composition.configuration import configuration_view
from lekto.composition.settings import (
    API_ONLY,
    CONFIG_FILE_VARIABLE,
    ENVIRONMENT_ONLY,
    SUBSECTIONS,
    WORKER_ONLY,
    Settings,
    key_of,
    load_settings,
    read_settings_file,
    role_of,
    section_of,
)
from lekto.composition.worker import record_configuration
from lekto.core.domain.configuration import ConfigurationView, SettingValue, side_by_side
from tests.unit.test_settings import _documented


def test_each_value_with_its_source_default_section_and_role(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "llm"
    secret.write_text("key")
    vision = tmp_path / "vision"
    vision.write_text("key")
    config = tmp_path / "lekto.yaml"
    config.write_text(f"llm:\n  api_key_file: {secret}\n  timeout: 60\nmeilisearch_api_key: k\n")
    config.chmod(0o600)
    monkeypatch.setenv(CONFIG_FILE_VARIABLE, str(config))
    monkeypatch.setenv("LEKTO_LOG_LEVEL", "debug")
    monkeypatch.setenv("LEKTO_MEILISEARCH_URL", "http://user:pw@search:7700")
    monkeypatch.setenv("LEKTO_VISION_API_KEY_FILE", str(vision))
    monkeypatch.setenv("TZ", "Europe/Berlin")

    view = configuration_view(load_settings())
    settings = {setting.name: setting for setting in view.settings}

    assert view.config_file == str(config)
    assert view.time_zone == "Europe/Berlin"
    assert [setting.name for setting in view.settings] == list(Settings.model_fields)
    assert settings["log_level"].current == SettingValue(
        value="DEBUG", is_set=True, source="environment"
    )
    assert settings["llm_timeout"].current == SettingValue(value="PT1M", is_set=True, source="file")
    assert settings["llm_api_key"].current == SettingValue(
        value=None, is_set=True, source="file", secret_file=str(secret)
    )
    assert settings["vision_api_key"].current == SettingValue(
        value=None, is_set=True, source="environment", secret_file=str(vision)
    )
    assert settings["meilisearch_api_key"].current == SettingValue(
        value=None, is_set=True, source="file"
    )
    assert settings["embedding_api_key"].current == SettingValue(
        value=None, is_set=False, source="default"
    )
    assert settings["meilisearch_url"].current.value == "http://***@search:7700/"
    llm = settings["llm_timeout"]
    assert (llm.section, llm.role, llm.secret, llm.default) == ("llm", "worker", False, "PT5M")
    assert settings["api_max_upload_size"].default == "104857600"
    assert settings["session_cookie_secure"].default == "true"
    assert settings["db_host"].default is None


def test_settings_made_otherwise_come_from_defaults() -> None:
    view = configuration_view(Settings())
    assert view.config_file is None
    assert view.time_zone is None
    assert {setting.current.source for setting in view.settings} == {"default"}


@pytest.mark.parametrize(
    ("name", "section"),
    [
        ("db_host", "db"),
        ("storage_s3_bucket", "storage"),
        ("master_data_contact_match_threshold", "master_data"),
        ("update_check_enabled", "update_check"),
        ("role", None),
        ("secret_key", None),
        ("public_url", None),
    ],
)
def test_the_section_is_the_start_of_the_name(name: str, section: str | None) -> None:
    assert section_of(name) == section


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("db_host", "db.host"),
        ("db_ssl_mode", "db.ssl_mode"),
        ("db_sqlite_path", "db.sqlite.path"),
        ("storage_path", "storage.path"),
        ("storage_s3_bucket", "storage.s3.bucket"),
        ("llm_type", "llm.type"),
        ("llm_anthropic_effort", "llm.anthropic.effort"),
        ("vision_anthropic_effort", "vision.anthropic.effort"),
        ("master_data_contact_logo_fetch_enabled", "master_data.contact.logo_fetch_enabled"),
        ("update_check_enabled", "update_check.enabled"),
        ("api_forwarded_allow_ips", "api.forwarded_allow_ips"),
        ("role", "role"),
        ("secret_key", "secret_key"),
    ],
)
def test_the_key_nests_the_name_by_section_and_subsection(name: str, key: str) -> None:
    assert key_of(name) == key


def test_each_key_written_nested_in_the_file_is_its_setting(tmp_path: Path) -> None:
    """The name the web UI shows is the one to write in the file: each key, nested by its dots,
    reads back as its own setting and no other."""
    for name in Settings.model_fields.keys() - ENVIRONMENT_ONLY:
        nested: dict[str, Any] = {}
        *parents, last = key_of(name).split(".")
        level = nested
        for part in parents:
            level = level.setdefault(part, {})
        level[last] = "x"
        path = tmp_path / f"{name}.yaml"
        path.write_text(yaml.safe_dump(nested), encoding="utf-8")
        path.chmod(0o600)
        assert set(read_settings_file(path).values) == {name}, key_of(name)


def test_each_subsection_holds_settings() -> None:
    for section, subsections in SUBSECTIONS.items():
        for sub in subsections:
            assert any(
                key_of(name).startswith(f"{section}.{sub}.") for name in Settings.model_fields
            )


def test_the_roles_are_those_of_the_reference() -> None:
    """docs/reference/configuration.md, column Role, says the same as `API_ONLY` and
    `WORKER_ONLY`."""
    documented = {name: cells[0] for name, cells in _documented().items()}
    expected = {
        f"LEKTO_{name.upper()}": {"api": "API", "worker": "Worker", "both": "both"}[role_of(name)]
        for name in Settings.model_fields
    }
    assert documented == expected
    assert set(Settings.model_fields) >= (API_ONLY | WORKER_ONLY)


def _view_with(monkeypatch: pytest.MonkeyPatch, **variables: str) -> ConfigurationView:
    with monkeypatch.context() as patch:
        for name, value in variables.items():
            patch.setenv(name, value)
        return configuration_view(load_settings())


def test_the_split_setup_of_the_compose_example_differs_in_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`docker/compose.postgres.yml`: one environment, `LEKTO_ROLE` api in one container and
    worker in the other; the role is each service's own."""
    monkeypatch.setenv("LEKTO_LOG_LEVEL", "info")
    api = _view_with(monkeypatch, LEKTO_ROLE="api")
    worker = _view_with(monkeypatch, LEKTO_ROLE="worker")
    assert [row.setting.name for row in side_by_side(api, worker).rows if row.differs] == []


def test_a_setting_only_one_service_reads_does_not_differ_for_lack_of_it_in_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _view_with(monkeypatch, LEKTO_ROLE="api", LEKTO_API_PORT="9000")
    worker = _view_with(
        monkeypatch,
        LEKTO_ROLE="worker",
        LEKTO_LLM_BASE_URL="http://ollama:11434/v1",
        LEKTO_LLM_MODEL="m",
    )
    rows = {row.setting.name: row for row in side_by_side(api, worker).rows}
    assert (rows["api_port"].setting.role, rows["api_port"].differs) == ("api", False)
    for name in ("llm_base_url", "llm_model"):
        row = rows[name]
        assert (row.setting.role, row.differs) == ("worker", False)
        assert row.worker is not None and row.worker.source == "environment"


class _Refusing:
    async def record(self) -> None:
        raise RuntimeError("no database yet")


async def test_the_worker_runs_on_without_keeping_its_configuration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    services: Any = type("Services", (), {"configuration": _Refusing()})()
    with caplog.at_level(logging.WARNING):
        await record_configuration(services)
    assert "the worker's configuration could not be kept" in caplog.text
