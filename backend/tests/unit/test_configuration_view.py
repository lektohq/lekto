"""The settings of this process as the page of the settings shows them
(`composition.configuration`)."""

import logging
from pathlib import Path
from typing import Any

import pytest

from lekto.composition.configuration import configuration_view
from lekto.composition.settings import (
    API_ONLY,
    CONFIG_FILE_VARIABLE,
    WORKER_ONLY,
    Settings,
    load_settings,
    role_of,
    section_of,
)
from lekto.composition.worker import record_configuration
from lekto.core.domain.configuration import SettingValue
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
    monkeypatch.setenv("LEKTO_VISION_BASE_URL", "https://proxy.example/v1?api-key=abc123")
    monkeypatch.setenv("LEKTO_VISION_MODEL", "m")

    view = configuration_view(load_settings())
    settings = {setting.name: setting for setting in view.settings}

    assert view.config_file == str(config)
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
    assert settings["vision_base_url"].current.value == "https://proxy.example/v1?api-key=***"
    llm = settings["llm_timeout"]
    assert (llm.section, llm.role, llm.secret, llm.default) == ("llm", "worker", False, "PT5M")
    assert settings["api_max_upload_size"].default == "104857600"
    assert settings["session_cookie_secure"].default == "true"
    assert settings["db_host"].default is None


def test_settings_made_otherwise_come_from_defaults() -> None:
    view = configuration_view(Settings())
    assert view.config_file is None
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
