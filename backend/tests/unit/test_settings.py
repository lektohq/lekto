"""The settings from the `LEKTO_` variables, and their page in the documentation.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import re
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

import annotated_types
import pytest
from pydantic import AnyHttpUrl, ByteSize, SecretStr, TypeAdapter
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from lekto.adapters.outbound.webpush.sender import new_private_key
from lekto.composition.container import webhook_policy_of
from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import (
    DEVELOPMENT_SECRET_KEY,
    ENV_PREFIX,
    REMOVED,
    RENAMED,
    SPLIT,
    Settings,
    find_unknown_variables,
    load_settings,
    secret_fields,
)
from lekto.core.domain.identity import ProviderGroups
from lekto.core.domain.jobs import RetryPolicy
from lekto.core.domain.webhooks import PrivateTargets
from tests.builders import settings_of
from tests.integration.e2e import POLL, TUNING

POSTGRES = {
    "LEKTO_DB_TYPE": "postgres",
    "LEKTO_DB_HOST": "db",
    "LEKTO_DB_NAME": "lekto",
    "LEKTO_DB_USER": "lekto",
    "LEKTO_DB_PASSWORD": "pw",
}
S3 = {
    "LEKTO_STORAGE_TYPE": "s3",
    "LEKTO_STORAGE_S3_ENDPOINT_URL": "http://garage:3900",
    "LEKTO_STORAGE_S3_BUCKET": "lekto",
    "LEKTO_STORAGE_S3_ACCESS_KEY_ID": "key",
    "LEKTO_STORAGE_S3_SECRET_ACCESS_KEY": "secret",
}


def set_env(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def error_message(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> str:
    set_env(monkeypatch, values)
    with pytest.raises(ConfigurationError) as info:
        load_settings()
    return str(info.value)


def test_defaults() -> None:
    settings = load_settings()
    assert settings.role == "all"
    assert settings.log_format == "json"
    assert settings.log_level == "INFO"
    assert settings.db_type == "sqlite"
    assert settings.storage_type == "filesystem"
    assert settings.meilisearch_url is None
    assert settings.llm_base_url is None
    assert settings.embedding_base_url is None


def test_without_tz_lekto_counts_in_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TZ", raising=False)
    settings = load_settings()
    assert settings.time_zone is None
    assert settings.zone.key == "UTC"


@pytest.mark.parametrize("value", ["", "  "])
def test_a_blank_tz_counts_as_unset(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("TZ", value)
    assert load_settings().time_zone is None


def test_tz_names_the_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", " Europe/Berlin ")
    settings = load_settings()
    assert settings.time_zone == "Europe/Berlin"
    assert settings.zone.key == "Europe/Berlin"


@pytest.mark.parametrize("value", ["Europe/Berln", "CET-1CEST", "../etc/passwd"])
def test_an_unknown_time_zone_stops_the_start(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    message = error_message(monkeypatch, {"TZ": value})
    assert f"TZ is {value!r}, which is no known time zone" in message
    assert "Europe/Berlin" in message


@pytest.mark.parametrize(("value", "expected"), [("07:00", time(7)), (" 6:45 ", time(6, 45))])
def test_the_rules_by_date_run_at_a_time_of_day(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: time
) -> None:
    monkeypatch.setenv("LEKTO_RULE_DATE_TIME", value)
    assert load_settings().rule_date_time == expected


@pytest.mark.parametrize("value", ["24:00", "7", "07:60", "07:00:00", "7am"])
def test_a_time_of_day_takes_hours_and_minutes(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    message = error_message(monkeypatch, {"LEKTO_RULE_DATE_TIME": value})
    assert "a time of day as HH:MM" in message


def test_valid_postgres_and_s3(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, POSTGRES | S3 | {"LEKTO_DB_PORT": "6543", "LEKTO_ROLE": "worker"})
    settings = load_settings()
    assert settings.db_type == "postgres"
    assert settings.db_port == 6543
    assert settings.db_password is not None
    assert settings.db_password.get_secret_value() == "pw"
    assert settings.storage_type == "s3"
    assert str(settings.storage_s3_endpoint_url) == "http://garage:3900/"
    assert settings.role == "worker"


def test_llm_and_embedding_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        {
            "LEKTO_LLM_BASE_URL": "http://host.docker.internal:11434/v1",
            "LEKTO_LLM_MODEL": "qwen3",
            "LEKTO_EMBEDDING_BASE_URL": "http://localhost:11434/v1",
            "LEKTO_EMBEDDING_MODEL": "bge-m3",
        },
    )
    settings = load_settings()
    assert settings.llm_model == "qwen3"
    assert settings.embedding_model == "bge-m3"


def test_classification_defaults() -> None:
    settings = load_settings()
    assert settings.llm_temperature == 0
    assert settings.llm_seed is None
    assert settings.llm_timeout == timedelta(minutes=5)
    assert settings.llm_response_format == "json_schema"
    assert settings.llm_max_text == 12_000
    assert settings.llm_max_tags == 200
    assert settings.embedding_timeout == timedelta(minutes=1)
    assert settings.master_data_contact_match_threshold == 0.9
    assert settings.master_data_contact_suggest_threshold == 0.75


def test_classification_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        {
            "LEKTO_LLM_TEMPERATURE": "0.2",
            "LEKTO_LLM_SEED": "42",
            "LEKTO_LLM_TIMEOUT": "PT10M",
            "LEKTO_LLM_RESPONSE_FORMAT": "JSON_Object",
            "LEKTO_LLM_MAX_TEXT": "20000",
            "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD": "0.8",
            "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD": "0.8",
        },
    )
    settings = load_settings()
    assert settings.llm_temperature == 0.2
    assert settings.llm_seed == 42
    assert settings.llm_timeout == timedelta(minutes=10)
    assert settings.llm_response_format == "json_object"
    assert settings.llm_max_text == 20_000
    assert (
        settings.master_data_contact_match_threshold
        == settings.master_data_contact_suggest_threshold
        == 0.8
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LEKTO_LLM_TEMPERATURE", "-1"),
        ("LEKTO_LLM_TEMPERATURE", "warm"),
        ("LEKTO_LLM_RESPONSE_FORMAT", "text"),
        ("LEKTO_LLM_MAX_TEXT", "10"),
        ("LEKTO_LLM_TIMEOUT", "0"),
        ("LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD", "0"),
        ("LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD", "1.5"),
    ],
)
def test_invalid_classification_settings(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    assert name in error_message(monkeypatch, {name: value})


def test_the_model_api_and_anthropic_s_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings()
    assert (settings.llm_type, settings.vision_type) == ("openai-compatible", "openai-compatible")
    assert settings.llm_anthropic_effort is None and settings.vision_anthropic_effort is None
    set_env(
        monkeypatch,
        {
            "LEKTO_LLM_TYPE": "Anthropic",
            "LEKTO_LLM_ANTHROPIC_EFFORT": "medium",
            "LEKTO_VISION_TYPE": "anthropic",
            "LEKTO_VISION_ANTHROPIC_EFFORT": "",  # blank: not set, the model's own
        },
    )
    settings = load_settings()
    assert (settings.llm_type, settings.llm_anthropic_effort) == ("anthropic", "medium")
    assert (settings.vision_type, settings.vision_anthropic_effort) == ("anthropic", None)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LEKTO_LLM_TYPE", "claude"),
        ("LEKTO_VISION_TYPE", "anthropic-messages"),
        ("LEKTO_LLM_ANTHROPIC_EFFORT", "extreme"),
        ("LEKTO_VISION_ANTHROPIC_EFFORT", "none"),
    ],
)
def test_an_unknown_model_api_or_effort_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    assert name in error_message(monkeypatch, {name: value})


@pytest.mark.parametrize(
    ("values", "ignored"),
    [
        # Left at their defaults, nothing is ignored.
        ({"LEKTO_LLM_TYPE": "anthropic"}, ()),
        (
            {
                "LEKTO_LLM_TYPE": "anthropic",
                "LEKTO_LLM_TEMPERATURE": "0",  # given, even as the default
                "LEKTO_LLM_SEED": "7",
                "LEKTO_LLM_RESPONSE_FORMAT": "json_object",
            },
            ("llm_temperature", "llm_seed", "llm_response_format"),
        ),
        ({"LEKTO_LLM_TYPE": "anthropic", "LEKTO_LLM_TEMPERATURE": "none"}, ("llm_temperature",)),
        # The OpenAI-compatible adapter uses them.
        ({"LEKTO_LLM_TEMPERATURE": "0.2", "LEKTO_LLM_SEED": "7"}, ()),
        # Anthropic's effort, for the language and the vision language model each.
        (
            {"LEKTO_LLM_ANTHROPIC_EFFORT": "medium", "LEKTO_VISION_ANTHROPIC_EFFORT": "low"},
            ("llm_anthropic_effort", "vision_anthropic_effort"),
        ),
        (
            {
                "LEKTO_LLM_TYPE": "anthropic",
                "LEKTO_LLM_ANTHROPIC_EFFORT": "medium",
                "LEKTO_VISION_ANTHROPIC_EFFORT": "low",
            },
            ("vision_anthropic_effort",),
        ),
        (
            {
                "LEKTO_VISION_TYPE": "anthropic",
                "LEKTO_VISION_ANTHROPIC_EFFORT": "low",
                "LEKTO_LLM_TEMPERATURE": "0.2",
            },
            (),
        ),
    ],
)
def test_the_settings_the_chosen_api_does_not_use_are_ignored_where_they_are_given(
    monkeypatch: pytest.MonkeyPatch, values: dict[str, str], ignored: tuple[str, ...]
) -> None:
    set_env(monkeypatch, values)
    assert load_settings().ignored == ignored


def test_the_suggestion_threshold_is_not_above_acceptance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = error_message(
        monkeypatch,
        {
            "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD": "0.7",
            "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD": "0.75",
        },
    )
    assert (
        "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD must not be above "
        "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD" in message
    )


def test_none_leaves_the_temperature_to_the_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_LLM_TEMPERATURE": "None"})
    assert load_settings().llm_temperature is None


def test_log_level_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_LOG_LEVEL": "debug"})
    assert load_settings().log_level == "DEBUG"


def test_empty_variable_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_DB_TYPE": ""})
    assert load_settings().db_type == "sqlite"


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LEKTO_ROLE", "everything"),
        ("LEKTO_DB_TYPE", "mysql"),
        ("LEKTO_STORAGE_TYPE", "ftp"),
        ("LEKTO_LOG_FORMAT", "xml"),
        ("LEKTO_LOG_LEVEL", "LOUD"),
        ("LEKTO_DB_PORT", "0"),
        ("LEKTO_DB_PORT", "abc"),
        ("LEKTO_MEILISEARCH_URL", "not a url"),
    ],
)
def test_invalid_value_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    message = error_message(monkeypatch, {variable: value})
    assert f"{variable}:" in message
    assert value in message


@pytest.mark.parametrize("value", ["xx_YY", "de DE"])
def test_an_unknown_template_locale_is_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    message = error_message(monkeypatch, {"LEKTO_LOCALE_CODE": value})
    assert "LEKTO_LOCALE_CODE:" in message and f"unknown locale {value!r}" in message


def test_a_template_locale_whose_language_has_no_name_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The prompts name the language of the template locale."""
    message = error_message(monkeypatch, {"LEKTO_LOCALE_CODE": "skr"})
    assert "LEKTO_LOCALE_CODE:" in message and "no English name" in message


def test_postgres_requires_connection_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(monkeypatch, {"LEKTO_DB_TYPE": "postgres"})
    for name in ("HOST", "NAME", "USER", "PASSWORD"):
        assert f"LEKTO_DB_{name} is required when LEKTO_DB_TYPE=postgres" in message


def test_s3_requires_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(monkeypatch, {"LEKTO_STORAGE_TYPE": "s3"})
    for name in ("ENDPOINT_URL", "BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
        assert f"LEKTO_STORAGE_S3_{name} is required when LEKTO_STORAGE_TYPE=s3" in message


def test_the_tls_mode_of_postgres(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "root.crt"
    root.write_text("a certificate")
    set_env(
        monkeypatch,
        POSTGRES | {"LEKTO_DB_SSL_MODE": "Verify-Full", "LEKTO_DB_SSL_ROOT_CERT": str(root)},
    )
    settings = load_settings()
    assert (settings.db_ssl_mode, settings.db_ssl_root_cert) == ("verify-full", root)


def test_a_root_certificate_needs_a_checking_mode_and_a_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "root.crt"
    values = POSTGRES | {"LEKTO_DB_SSL_MODE": "require", "LEKTO_DB_SSL_ROOT_CERT": str(missing)}
    message = error_message(monkeypatch, values)
    assert "LEKTO_DB_SSL_ROOT_CERT needs LEKTO_DB_SSL_MODE=verify-ca or verify-full" in message
    assert f"LEKTO_DB_SSL_ROOT_CERT: no file at {missing}" in message


def test_an_unknown_tls_mode_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "LEKTO_DB_SSL_MODE" in error_message(monkeypatch, POSTGRES | {"LEKTO_DB_SSL_MODE": "on"})


def test_sqlite_ignores_postgres_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_DB_HOST": "db"})
    assert load_settings().db_type == "sqlite"


@pytest.mark.parametrize("prefix", ["LLM", "EMBEDDING", "VISION"])
def test_endpoint_and_model_must_be_set_together(
    monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    message = error_message(monkeypatch, {f"LEKTO_{prefix}_MODEL": "m"})
    assert f"LEKTO_{prefix}_BASE_URL and LEKTO_{prefix}_MODEL must be set together" in message


@pytest.mark.parametrize("read", ["fallback", "primary"])
def test_the_vision_model_reads_by_itself_only_where_there_is_one(
    monkeypatch: pytest.MonkeyPatch, read: str
) -> None:
    message = error_message(monkeypatch, {"LEKTO_VISION_READ": read})
    assert f"LEKTO_VISION_READ={read} needs a vision language model" in message
    set_env(
        monkeypatch,
        {
            "LEKTO_VISION_READ": read.upper(),
            "LEKTO_VISION_BASE_URL": "https://chat.example/v1",
            "LEKTO_VISION_MODEL": "m",
        },
    )
    assert load_settings().vision_read == read
    monkeypatch.delenv("LEKTO_VISION_READ")
    assert load_settings().vision_read == "request"


def test_all_problems_are_reported_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(monkeypatch, {"LEKTO_ROLE": "x", "LEKTO_DB_PORT": "0"})
    assert "LEKTO_ROLE" in message
    assert "LEKTO_DB_PORT" in message


def test_secret_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, POSTGRES | {"LEKTO_DB_PASSWORD": "s3cr3t-value"})
    settings = load_settings()
    assert "s3cr3t-value" not in repr(settings)
    assert settings.describe()["db_password"] == "**********"


def test_url_credentials_are_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_MEILISEARCH_URL": "http://admin:hunter2@meili:7700"})
    description = load_settings().describe()
    assert description["meilisearch_url"] == "http://***@meili:7700/"
    assert "hunter2" not in str(description)

    message = error_message(monkeypatch, {"LEKTO_LLM_BASE_URL": "http://admin:hunter2@ollama:::1"})
    assert "LEKTO_LLM_BASE_URL" in message
    assert "hunter2" not in message


def test_choices_ignore_case_and_whitespace(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        {
            "LEKTO_ROLE": "API",
            "LEKTO_LOG_FORMAT": " Console ",
            "LEKTO_DB_TYPE": "SQLite",
            "LEKTO_CLASSIFIER_TYPE": "NONE",
        },
    )
    settings = load_settings()
    assert (settings.role, settings.log_format, settings.db_type) == ("api", "console", "sqlite")
    assert settings.classifier_type == "none"


def test_blank_values_count_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, POSTGRES | {"LEKTO_DB_HOST": "  ", "LEKTO_DB_PASSWORD": " "})
    message = error_message(monkeypatch, {})
    assert "LEKTO_DB_HOST is required" in message
    assert "LEKTO_DB_PASSWORD is required" in message


def test_values_are_stripped(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, POSTGRES | {"LEKTO_DB_HOST": " db \n"})
    assert load_settings().db_host == "db"


def test_variable_names_are_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"lekto_role": "worker"})
    assert load_settings().role == "worker"


def test_secret_from_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    secret = tmp_path / "db"
    secret.write_text("from-file\n")
    set_env(monkeypatch, POSTGRES)
    monkeypatch.delenv("LEKTO_DB_PASSWORD")
    monkeypatch.setenv("LEKTO_DB_PASSWORD_FILE", str(secret))
    settings = load_settings()
    assert settings.db_password is not None
    assert settings.db_password.get_secret_value() == "from-file"


def test_only_one_trailing_newline_is_removed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "key"
    secret.write_text(" spaced \n\n")
    monkeypatch.setenv("LEKTO_MEILISEARCH_API_KEY_FILE", str(secret))
    settings = load_settings()
    assert settings.meilisearch_api_key is not None
    assert settings.meilisearch_api_key.get_secret_value() == " spaced \n"


def test_variable_and_file_together_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    secret = tmp_path / "db"
    secret.write_text("from-file")
    message = error_message(
        monkeypatch,
        {"LEKTO_DB_PASSWORD": "pw", "LEKTO_DB_PASSWORD_FILE": str(secret)},
    )
    assert message == (
        "LEKTO_DB_PASSWORD and LEKTO_DB_PASSWORD_FILE are both set; use only one of them"
    )


def test_missing_secret_file_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    missing = tmp_path / "nope"
    message = error_message(monkeypatch, {"LEKTO_LLM_API_KEY_FILE": str(missing)})
    assert "LEKTO_LLM_API_KEY_FILE" in message
    assert str(missing) in message


@pytest.mark.parametrize("content", ["", "\n", "  \n"])
def test_blank_secret_file_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: str
) -> None:
    secret = tmp_path / "blank"
    secret.write_text(content)
    message = error_message(monkeypatch, {"LEKTO_LLM_API_KEY_FILE": str(secret)})
    assert "is empty" in message


def test_unreadable_secret_files_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binary = tmp_path / "binary"
    binary.write_bytes(b"\xff\xfe\x00")
    assert "not valid UTF-8" in error_message(monkeypatch, {"LEKTO_LLM_API_KEY_FILE": str(binary)})
    assert "LEKTO_LLM_API_KEY_FILE" in error_message(
        monkeypatch, {"LEKTO_LLM_API_KEY_FILE": str(tmp_path)}
    )


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_a_blank_variable_beside_its_file_still_names_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, blank: str | None
) -> None:
    secret = tmp_path / "llm_api_key"
    secret.write_text("file-key\n")
    set_env(monkeypatch, {"LEKTO_LLM_API_KEY_FILE": str(secret)})
    if blank is not None:
        monkeypatch.setenv("LEKTO_LLM_API_KEY", blank)
    settings = load_settings()
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "file-key"
    assert settings.sources["llm_api_key"] == "environment"
    assert settings.secret_files == {"llm_api_key": str(secret)}


def test_s3_secrets_from_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    key_id, key = tmp_path / "id", tmp_path / "key"
    key_id.write_text("file-id\n")
    key.write_text("file-key\n")
    set_env(monkeypatch, S3)
    monkeypatch.delenv("LEKTO_STORAGE_S3_ACCESS_KEY_ID")
    monkeypatch.delenv("LEKTO_STORAGE_S3_SECRET_ACCESS_KEY")
    monkeypatch.setenv("LEKTO_STORAGE_S3_ACCESS_KEY_ID_FILE", str(key_id))
    monkeypatch.setenv("LEKTO_STORAGE_S3_SECRET_ACCESS_KEY_FILE", str(key))
    settings = load_settings()
    assert settings.storage_s3_access_key_id is not None
    assert settings.storage_s3_secret_access_key is not None
    assert settings.storage_s3_access_key_id.get_secret_value() == "file-id"
    assert settings.storage_s3_secret_access_key.get_secret_value() == "file-key"


def test_file_variant_exists_only_for_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    role = tmp_path / "role"
    role.write_text("api")
    set_env(monkeypatch, {"LEKTO_ROLE_FILE": str(role)})
    assert Settings().role == "all"
    assert find_unknown_variables() == ["LEKTO_ROLE_FILE"]


def test_unknown_variables_are_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, {"LEKTO_DB_TYPO": "x", "LEKTO_ROLE": "all", "UNRELATED": "y"})
    assert find_unknown_variables() == ["LEKTO_DB_TYPO"]


def test_variables_of_the_migration_client_are_not_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """The `LEKTO_MIGRATION_` variables of `lekto-migration` are not unknown to Lekto."""
    set_env(
        monkeypatch,
        {"LEKTO_MIGRATION_PAPERLESS_URL": "http://paperless:8000", "LEKTO_MIGRATION_TYPO": "x"},
    )
    assert find_unknown_variables() == []


def test_the_version_of_the_image_is_not_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """The image sets `LEKTO_VERSION` from the tag of its release; it is no setting."""
    set_env(monkeypatch, {"LEKTO_VERSION": "0.6.0"})
    assert find_unknown_variables() == []


def test_variables_of_the_image_are_not_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """`PUID`, `PGID` and the `S6_` variables belong to the container, not to Lekto."""
    set_env(
        monkeypatch,
        {"PUID": "1000", "PGID": "1000", "S6_SERVICES_GRACETIME": "40000", "TZ": "Europe/Berlin"},
    )
    assert find_unknown_variables() == []


def test_the_web_ui_is_off_by_default() -> None:
    assert load_settings().ui_dir is None


def test_the_web_ui_directory_needs_its_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    message = error_message(monkeypatch, {"LEKTO_UI_DIR": str(tmp_path)})
    assert f"LEKTO_UI_DIR: no index.html in {tmp_path}" in message
    set_env(monkeypatch, {"LEKTO_ROLE": "worker"})
    assert load_settings().ui_dir == tmp_path  # the worker serves nothing
    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    set_env(monkeypatch, {"LEKTO_ROLE": "all"})
    assert load_settings().ui_dir == tmp_path


def test_webhook_defaults() -> None:
    settings = load_settings()
    assert settings.webhook_max_per_user == 20
    assert settings.webhook_secret_grace == timedelta(hours=24)
    assert settings.webhook_timeout == timedelta(seconds=10)
    assert settings.webhook_max_attempts == 10
    assert settings.webhook_retry_delay == timedelta(seconds=30)
    assert settings.webhook_disable_after == 20
    assert settings.webhook_concurrency == 4


def test_mcp_defaults() -> None:
    settings = load_settings()
    assert settings.mcp_enabled is True
    assert settings.api_max_text == 20_000


def test_worker_and_processing_defaults() -> None:
    settings = load_settings()
    assert settings.worker_concurrency == 2
    assert settings.pipeline_max_attempts == 3
    assert settings.pipeline_retry_delay == timedelta(seconds=30)
    assert settings.ocr_languages == "deu+eng"
    assert settings.ocr_timeout == timedelta(minutes=10)
    assert settings.mail_render_timeout == timedelta(minutes=2)
    assert settings.mail_timeout == timedelta(seconds=30)
    assert settings.cleanup_retention == timedelta(days=7)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("30", timedelta(seconds=30)), ("1.5", timedelta(seconds=1.5)), ("PT1H", timedelta(hours=1))],
)
def test_durations_are_seconds_or_iso_8601(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: timedelta
) -> None:
    monkeypatch.setenv("LEKTO_OCR_TIMEOUT", value)
    assert load_settings().ocr_timeout == expected


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LEKTO_OCR_TIMEOUT", "0"),
        ("LEKTO_OCR_TIMEOUT", "ten"),
        ("LEKTO_WORKER_CONCURRENCY", "0"),
        ("LEKTO_OCR_LANGUAGES", "deu,eng"),
        ("LEKTO_OCR_LANGUAGES", "deu+"),
    ],
)
def test_invalid_worker_settings_name_the_variable(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    assert name in error_message(monkeypatch, {name: value})


def test_every_role_needs_a_valid_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    # The worker decrypts webhook secrets to sign requests.
    monkeypatch.delenv("LEKTO_SECRET_KEY")
    for role in ("all", "api", "worker"):
        message = error_message(monkeypatch, {"LEKTO_ROLE": role})
        assert "LEKTO_SECRET_KEY is required" in message
    message = error_message(monkeypatch, {"LEKTO_SECRET_KEY": "too-short"})
    assert "LEKTO_SECRET_KEY" in message and "openssl rand -base64 32" in message
    assert "too-short" not in message


def test_identity_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    password = tmp_path / "admin"
    password.write_text("a long admin password\n")
    set_env(
        monkeypatch,
        {
            "LEKTO_ADMIN_USERNAME": "root",
            "LEKTO_ADMIN_PASSWORD_FILE": str(password),
            "LEKTO_SESSION_IDLE_TIMEOUT": "PT8H",
            "LEKTO_SESSION_MAX_AGE": "P7D",
            "LEKTO_SESSION_COOKIE_SECURE": "false",
            "LEKTO_API_FORWARDED_ALLOW_IPS": "172.18.0.2",
        },
    )
    settings = load_settings()
    assert settings.admin_password is not None
    assert settings.admin_password.get_secret_value() == "a long admin password"
    assert settings.session_idle_timeout == timedelta(hours=8)
    assert settings.session_max_age == timedelta(days=7)
    assert settings.session_cookie_secure is False
    assert settings.api_forwarded_allow_ips == "172.18.0.2"
    described = settings.describe()
    assert described["admin_password"] == "**********"
    assert described["secret_key"] == "**********"


def test_identity_defaults() -> None:
    settings = load_settings()
    assert settings.session_idle_timeout == timedelta(days=1)
    assert settings.session_max_age == timedelta(days=30)
    assert settings.session_cookie_secure is True
    assert settings.admin_username is None


def test_inconsistent_identity_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(
        monkeypatch,
        {
            "LEKTO_ADMIN_USERNAME": "root",
            "LEKTO_SESSION_IDLE_TIMEOUT": "P2D",
            "LEKTO_SESSION_MAX_AGE": "P1D",
        },
    )
    assert "LEKTO_ADMIN_USERNAME and LEKTO_ADMIN_PASSWORD must be set together" in message
    assert "LEKTO_SESSION_MAX_AGE must not be shorter than LEKTO_SESSION_IDLE_TIMEOUT" in message


OIDC = {
    "LEKTO_OIDC_ISSUER": "https://idp.example/realms/home",
    "LEKTO_OIDC_CLIENT_ID": "lekto",
    "LEKTO_OIDC_CLIENT_SECRET": "client-secret",
    "LEKTO_PUBLIC_URL": "https://lekto.example",
}


def test_oidc_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not load_settings().oidc_enabled
    set_env(monkeypatch, OIDC | {"LEKTO_OIDC_AUTO_CREATE": "true"})
    settings = load_settings()
    assert settings.oidc_enabled
    assert settings.oidc_issuer == "https://idp.example/realms/home"  # exactly as given
    assert settings.oidc_scopes == "openid profile email"
    assert settings.oidc_display_name == "Single sign-on"
    assert settings.oidc_auto_create is True
    assert settings.describe()["oidc_client_secret"] == "**********"


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            {"LEKTO_OIDC_ISSUER": "https://idp.example"},
            "LEKTO_OIDC_ISSUER, LEKTO_OIDC_CLIENT_ID, LEKTO_OIDC_CLIENT_SECRET must be set "
            "together",
        ),
        (OIDC | {"LEKTO_OIDC_ISSUER": "http://idp.example"}, "LEKTO_OIDC_ISSUER: must be an https"),
        (OIDC | {"LEKTO_OIDC_SCOPES": "profile email"}, "LEKTO_OIDC_SCOPES: must contain 'openid'"),
        (
            {key: value for key, value in OIDC.items() if key != "LEKTO_PUBLIC_URL"},
            "LEKTO_PUBLIC_URL is required with OIDC",
        ),
    ],
)
def test_inconsistent_oidc_settings(
    monkeypatch: pytest.MonkeyPatch, values: dict[str, str], expected: str
) -> None:
    message = error_message(monkeypatch, values)
    assert expected in message
    assert "client-secret" not in message


def test_the_admin_group_needs_the_groups_claim(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(monkeypatch, OIDC | {"LEKTO_OIDC_ADMIN_GROUP": "lekto-admins"})
    assert "LEKTO_OIDC_ADMIN_GROUP needs LEKTO_OIDC_GROUPS_CLAIM" in message
    set_env(
        monkeypatch,
        OIDC | {"LEKTO_OIDC_ADMIN_GROUP": "lekto-admins", "LEKTO_OIDC_GROUPS_CLAIM": "groups"},
    )
    assert load_settings().provider_groups == ProviderGroups("groups", "lekto-admins")


def test_the_provider_gives_groups_only_with_oidc_and_a_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert load_settings().provider_groups is None
    set_env(monkeypatch, OIDC)
    assert load_settings().provider_groups is None  # no claim
    set_env(monkeypatch, {"LEKTO_OIDC_GROUPS_CLAIM": "groups"})
    assert load_settings().provider_groups == ProviderGroups("groups", None)
    for name in OIDC:
        if name != "LEKTO_PUBLIC_URL":
            monkeypatch.delenv(name)
    settings = load_settings()
    assert not settings.oidc_enabled
    assert settings.oidc_groups_claim == "groups"
    assert settings.provider_groups is None  # a claim alone gives no roles


def test_secure_cookies_need_the_trusted_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    """With `Secure` cookies (default), `LEKTO_API_FORWARDED_ALLOW_IPS` is required."""
    monkeypatch.delenv("LEKTO_API_FORWARDED_ALLOW_IPS")
    message = error_message(monkeypatch, {})
    assert (
        "LEKTO_API_FORWARDED_ALLOW_IPS is required with LEKTO_SESSION_COOKIE_SECURE=true" in message
    )
    with pytest.raises(ConfigurationError, match="FORWARDED_ALLOW_IPS"):
        Settings(session_cookie_secure=True, api_forwarded_allow_ips=None)
    set_env(monkeypatch, {"LEKTO_SESSION_COOKIE_SECURE": "false"})
    assert load_settings().api_forwarded_allow_ips is None  # development over plain HTTP
    set_env(monkeypatch, {"LEKTO_SESSION_COOKIE_SECURE": "true", "LEKTO_ROLE": "worker"})
    assert load_settings().api_forwarded_allow_ips is None  # no cookies in the worker


def test_request_bodies_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_settings().api_max_request_size == 1024 * 1024
    set_env(monkeypatch, {"LEKTO_API_MAX_REQUEST_SIZE": "64KiB"})
    assert load_settings().api_max_request_size == 64 * 1024


def test_the_development_key_is_refused_with_secure_cookies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The devcontainer's key is refused with secure cookies."""
    compose = Path(__file__).parents[3] / ".devcontainer" / "compose.yml"
    lines = [line.strip() for line in compose.read_text().splitlines()]
    assert f"LEKTO_SECRET_KEY: {DEVELOPMENT_SECRET_KEY}" in lines
    message = error_message(monkeypatch, {"LEKTO_SECRET_KEY": DEVELOPMENT_SECRET_KEY})
    assert "LEKTO_SECRET_KEY is the development key" in message
    assert DEVELOPMENT_SECRET_KEY not in message
    urlsafe = DEVELOPMENT_SECRET_KEY.replace("+", "-").replace("/", "_").rstrip("=")
    assert "development key" in error_message(monkeypatch, {"LEKTO_SECRET_KEY": urlsafe})
    set_env(monkeypatch, {"LEKTO_SESSION_COOKIE_SECURE": "false"})
    assert load_settings().secret_key is not None  # fine for development


def test_search_defaults() -> None:
    settings = load_settings()
    assert settings.meilisearch_index == "lekto-documents"
    assert settings.meilisearch_timeout == timedelta(seconds=30)
    assert settings.meilisearch_task_timeout == timedelta(minutes=2)
    assert settings.search_locales == "deu+eng"
    assert settings.embedding_dimensions is None
    assert settings.search_semantic_ratio == 0.5
    assert settings.search_embed_timeout == timedelta(seconds=5)
    assert settings.search_min_meaning_score is None
    assert (settings.search_max_text, settings.search_chunk_size, settings.search_max_chunks) == (
        200_000,
        1500,
        8,
    )
    assert settings.search_reconcile_interval == timedelta(hours=6)
    assert settings.search_rebuild_timeout == timedelta(hours=6)
    assert settings.embedding_query_prefix is None
    assert settings.embedding_document_prefix is None


def test_indexing_and_query_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        {
            "LEKTO_SEARCH_SEMANTIC_RATIO": "0.8",
            "LEKTO_SEARCH_EMBED_TIMEOUT": "2",
            "LEKTO_SEARCH_MIN_MEANING_SCORE": "0.7",
            "LEKTO_SEARCH_MAX_TEXT": "50000",
            "LEKTO_SEARCH_CHUNK_SIZE": "800",
            "LEKTO_SEARCH_MAX_CHUNKS": "4",
            "LEKTO_SEARCH_RECONCILE_INTERVAL": "PT1H",
            "LEKTO_SEARCH_REBUILD_TIMEOUT": "PT12H",
            "LEKTO_EMBEDDING_QUERY_PREFIX": "query:",
            "LEKTO_EMBEDDING_DOCUMENT_PREFIX": "passage:",
        },
    )
    settings = load_settings()
    assert settings.search_semantic_ratio == 0.8
    assert settings.search_embed_timeout == timedelta(seconds=2)
    assert settings.search_min_meaning_score == 0.7
    assert (settings.search_max_text, settings.search_chunk_size, settings.search_max_chunks) == (
        50_000,
        800,
        4,
    )
    assert settings.search_reconcile_interval == timedelta(hours=1)
    assert settings.search_rebuild_timeout == timedelta(hours=12)
    assert (settings.embedding_query_prefix, settings.embedding_document_prefix) == (
        "query:",
        "passage:",
    )


def test_a_prefix_writes_a_line_break_as_backslash_n(monkeypatch: pytest.MonkeyPatch) -> None:
    """`\\n` in a prefix becomes a line break."""
    set_env(monkeypatch, {"LEKTO_EMBEDDING_QUERY_PREFIX": "Instruct: find the documents\\nQuery:"})
    assert load_settings().embedding_query_prefix == "Instruct: find the documents\nQuery:"


def test_search_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        {
            "LEKTO_MEILISEARCH_URL": "http://meilisearch:7700",
            "LEKTO_MEILISEARCH_INDEX": "lekto-test",
            "LEKTO_MEILISEARCH_TIMEOUT": "5",
            "LEKTO_MEILISEARCH_TASK_TIMEOUT": "PT10M",
            "LEKTO_SEARCH_LOCALES": "deu",
            "LEKTO_EMBEDDING_BASE_URL": "http://ollama:11434/v1",
            "LEKTO_EMBEDDING_MODEL": "bge-m3",
            "LEKTO_EMBEDDING_DIMENSIONS": "1024",
        },
    )
    settings = load_settings()
    assert settings.meilisearch_index == "lekto-test"
    assert settings.meilisearch_timeout == timedelta(seconds=5)
    assert settings.meilisearch_task_timeout == timedelta(minutes=10)
    assert settings.search_locales == "deu"
    assert settings.embedding_dimensions == 1024


def test_the_search_index_needs_the_vector_length_with_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    embeddings = {
        "LEKTO_EMBEDDING_BASE_URL": "http://ollama:11434/v1",
        "LEKTO_EMBEDDING_MODEL": "bge-m3",
    }
    message = error_message(
        monkeypatch, {**embeddings, "LEKTO_MEILISEARCH_URL": "http://meilisearch:7700"}
    )
    assert "LEKTO_EMBEDDING_DIMENSIONS is required with LEKTO_MEILISEARCH_URL" in message


def test_either_embeddings_or_search_alone_needs_no_vector_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        {"LEKTO_EMBEDDING_BASE_URL": "http://ollama:11434/v1", "LEKTO_EMBEDDING_MODEL": "bge-m3"},
    )
    assert load_settings().embedding_dimensions is None
    monkeypatch.delenv("LEKTO_EMBEDDING_BASE_URL")
    monkeypatch.delenv("LEKTO_EMBEDDING_MODEL")
    set_env(monkeypatch, {"LEKTO_MEILISEARCH_URL": "http://meilisearch:7700"})
    assert load_settings().embedding_dimensions is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LEKTO_MEILISEARCH_INDEX", "with space"),
        ("LEKTO_MEILISEARCH_INDEX", ""),
        ("LEKTO_SEARCH_LOCALES", "de"),
        ("LEKTO_SEARCH_LOCALES", "deu+"),
        ("LEKTO_EMBEDDING_DIMENSIONS", "0"),
        ("LEKTO_SEARCH_SEMANTIC_RATIO", "1.5"),
        ("LEKTO_SEARCH_SEMANTIC_RATIO", "-0.1"),
        ("LEKTO_SEARCH_MIN_MEANING_SCORE", "1.5"),
        ("LEKTO_SEARCH_CHUNK_SIZE", "10"),
        ("LEKTO_SEARCH_MAX_CHUNKS", "0"),
        ("LEKTO_SEARCH_MAX_TEXT", "10"),
        ("LEKTO_SEARCH_EMBED_TIMEOUT", "0"),
    ],
)
def test_invalid_search_settings(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    set_env(monkeypatch, {name: value})
    if value == "":
        assert load_settings().meilisearch_index == "lekto-documents"  # blank means unset
        return
    with pytest.raises(ConfigurationError, match=name):
        load_settings()


REFERENCE = Path(__file__).parents[3] / "docs" / "reference" / "configuration.md"
_ROW = re.compile(r"^\| `(LEKTO_[A-Z0-9_]+)` \| (API|Worker|both) \| (.*) \|$", re.MULTILINE)


def _documented() -> dict[str, list[str]]:
    """The rows of docs/reference/configuration.md by variable: role, default, values, meaning."""
    rows = _ROW.findall(REFERENCE.read_text(encoding="utf-8"))
    names = [name for name, _, _ in rows]
    assert len(names) == len(set(names)), "a variable is documented twice"
    return {name: [role, *rest.split(" | ")] for name, role, rest in rows}


def test_every_setting_is_documented_with_its_role() -> None:
    """docs/reference/configuration.md is the one place for all `LEKTO_` variables: one row per
    setting with its role (API, Worker or both), default, values and meaning."""
    names = set(_documented())
    expected = {ENV_PREFIX + name.upper() for name in Settings.model_fields}
    assert names == expected, (
        f"missing in docs/reference/configuration.md: {sorted(expected - names)}; "
        f"unknown there: {sorted(names - expected)}"
    )
    assert all(len(cells) == 4 for cells in _documented().values()), "a row lacks a column"


DOCS = Path(__file__).parents[3] / "docs"
UNITS = {"second": "seconds", "minute": "minutes", "hour": "hours", "day": "days"}


def _written_default(name: str, text: str) -> object:
    """The value that `text` in a page of the documentation says a setting has (`100 MiB`, `a
    day`, `on by default`); None when it says something else."""
    text = text.removesuffix(" by default")
    field: dict[str, object] = {}
    kind = _walk(Settings.model_fields[name].annotation, field)
    if kind is bool:
        return {"on": True, "off": False}.get(text)
    if kind is timedelta:
        found = re.fullmatch(r"(an?|\d+) (second|minute|hour|day)s?", text)
        if found is None:
            return None
        number = int(found[1]) if found[1].isdigit() else 1
        return timedelta(**{UNITS[found[2]]: number})
    if kind is ByteSize:
        return TypeAdapter(ByteSize).validate_python(text) if text[:1].isdigit() else None
    if kind is time:
        return time.fromisoformat(text) if re.fullmatch(r"\d\d:\d\d", text) else None
    return int(text) if kind is int and text.isdigit() else None


def test_the_other_pages_name_the_same_defaults() -> None:
    """A default beside its variable, as `` `LEKTO_TRASH_DAYS` days, 30 by default `` or
    `` `LEKTO_MAIL_TIMEOUT` (30 seconds) ``."""
    default = settings_of()
    named = 0
    differ = []
    for page in sorted(DOCS.rglob("*.md")):
        written = re.findall(
            r"`LEKTO_([A-Z0-9_]+)`(?:\s+\(([^()]+)\)|\s+days,\s+(\d+ by default))",
            page.read_text(encoding="utf-8"),
        )
        for variable, *texts in written:
            name = variable.lower()
            text = " ".join("".join(texts).split())
            value = _written_default(name, text) if name in Settings.model_fields else None
            named += value is not None
            if value is not None and value != getattr(default, name):
                differ.append(f"{page.relative_to(DOCS)}: `LEKTO_{variable}` ({text})")
    assert differ == [] and named >= 15


def test_the_pages_name_what_follows_from_the_defaults() -> None:
    """The waits between the attempts of a webhook, the times to stop and the body limits of the
    proxies."""
    default = settings_of()

    def page(name: str) -> str:
        return " ".join((DOCS / name).read_text(encoding="utf-8").split())

    webhooks = webhook_policy_of(default)
    policy = RetryPolicy(
        max_attempts=webhooks.max_attempts,
        delay=webhooks.retry_delay,
        max_delay=webhooks.max_retry_delay,
    )
    at = datetime(2026, 1, 1, tzinfo=UTC)
    waits = [
        int((run - at).total_seconds())
        for attempts in range(1, policy.max_attempts)
        if (run := policy.next_run(attempts, at)) is not None
    ]
    assert waits[0] == 30 and all(wait % 60 == 0 for wait in waits[1:])
    minutes = ", ".join(str(wait // 60) for wait in waits[1:])
    assert f"(30 s, {minutes} minutes:" in page("connect/webhooks.md")

    stopping = page("run/container.md")
    worker = int(default.worker_shutdown_timeout.total_seconds())
    assert f"| `LEKTO_WORKER_SHUTDOWN_TIMEOUT` | {worker} s |" in stopping
    dockerfile = (DOCS.parent / "Dockerfile").read_text(encoding="utf-8")
    (s6,) = re.findall(r"^ +S6_SERVICES_GRACETIME=(\d+) ", dockerfile, re.MULTILINE)
    assert f"| `S6_SERVICES_GRACETIME` | {s6} ms |" in stopping

    size = default.api_max_upload_size // 1024**2
    assert f"client_max_body_size {size}m;" in page("start/reverse-proxy.md")
    assert f"proxy-body-size: {size}m" in page("start/kubernetes.md")


def _visit(items: Iterable[object], found: dict[str, object]) -> None:
    for item in items:
        if isinstance(item, FieldInfo):
            _visit(item.metadata, found)
        for bound in (annotated_types.Ge, annotated_types.Gt, annotated_types.Le):
            if isinstance(item, bound):
                found[bound.__name__.lower()] = getattr(item, bound.__name__.lower())


def _walk(annotation: object, found: dict[str, object]) -> object:
    """The type of a setting without `None` and `Annotated`; collects the bounds on the way."""
    if get_origin(annotation) is Annotated:
        _visit(annotation.__metadata__, found)  # type: ignore[attr-defined]
        return _walk(get_args(annotation)[0], found)
    if get_origin(annotation) in (Union, UnionType):
        kinds = [_walk(arg, found) for arg in get_args(annotation) if arg is not type(None)]
        return kinds[0]
    return annotation


# A range in the column Values joins its ends with an en dash: 1, the dash, 64.
DASH = "\u2013"


def _number(value: object) -> str:
    return f"{value:,}" if isinstance(value, int) else f"{value:g}"


def _expected_values(name: str) -> list[str]:
    """What the column Values must name for a setting, derived from its annotation: the
    choices, the bounds, `duration` or `size`, and *secret*."""
    field = Settings.model_fields[name]
    found: dict[str, object] = {}
    _visit(field.metadata, found)
    kind = _walk(field.annotation, found)
    if get_origin(kind) is Literal:
        return [f"`{choice}`" for choice in get_args(kind)]
    if kind is bool:
        return ["`true`", "`false`"]
    if kind is SecretStr:
        return ["*secret*"]
    if kind is ByteSize:
        return ["size"]
    if kind is timedelta:
        if "ge" in found and "le" in found:
            low, high = found["ge"], found["le"]
            assert isinstance(low, timedelta) and isinstance(high, timedelta)
            seconds = f"{_number(low.total_seconds())}{DASH}{_number(high.total_seconds())}"
            return [f"duration, {seconds} s"]
        return ["duration"]
    if "ge" in found and "le" in found:
        return [f"{_number(found['ge'])}{DASH}{_number(found['le'])}"]
    if "gt" in found and "le" in found:
        return [f"more than {_number(found['gt'])}, at most {_number(found['le'])}"]
    return []


@pytest.mark.parametrize("name", sorted(Settings.model_fields))
def test_the_values_column_names_what_a_setting_takes(name: str) -> None:
    """The column Values in docs/reference/configuration.md says what `settings.py` accepts: a
    changed choice, bound or secret fails here until the page says it too."""
    values = _documented()[ENV_PREFIX + name.upper()][2]
    for expected in _expected_values(name):
        assert expected in values, f"{ENV_PREFIX + name.upper()}: {expected!r} not in {values!r}"
    if "*secret*" not in _expected_values(name):
        assert "*secret*" not in values, f"{ENV_PREFIX + name.upper()} is no secret"


@pytest.mark.parametrize("name", sorted(Settings.model_fields))
def test_the_default_column_names_the_default(name: str) -> None:
    """The column Default in docs/reference/configuration.md: its first value, read as the
    variable would be, is the setting's default; a dash or *required* where there is none."""
    variable = ENV_PREFIX + name.upper()
    cell = _documented()[variable][1]
    field = Settings.model_fields[name]
    default = field.get_default(call_default_factory=True)
    if default is None or default is PydanticUndefined:
        assert cell.startswith((DASH, "required")), f"{variable} has no default: {cell!r}"
        return
    written = re.match(r"`([^`]*)`", cell)
    assert written is not None, f"{variable}: no default in {cell!r}"
    annotation = field.annotation
    assert annotation is not None, f"{variable}: no type"
    # A form typed at run time: what TypeAdapter takes (pydantic 2.14 types it as TypeForm).
    kind: Any = Annotated[annotation, *field.metadata] if field.metadata else annotation
    value: object = TypeAdapter(kind).validate_strings(written[1])
    assert value == default, f"{variable}: {cell!r} is not the default {default!r}"


def test_renamed_variables_are_refused_with_their_new_name(monkeypatch: pytest.MonkeyPatch) -> None:
    message = error_message(monkeypatch, {"LEKTO_STEP_MAX_ATTEMPTS": "5"})
    assert message == "LEKTO_STEP_MAX_ATTEMPTS was renamed to LEKTO_PIPELINE_MAX_ATTEMPTS"


def test_the_file_variant_of_a_renamed_variable_is_refused_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = error_message(monkeypatch, {"LEKTO_STEP_RETRY_DELAY_FILE": "/run/secrets/delay"})
    assert message == "LEKTO_STEP_RETRY_DELAY_FILE was renamed to LEKTO_PIPELINE_RETRY_DELAY"


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("lekto_s3_bucket", "LEKTO_S3_BUCKET was renamed to LEKTO_STORAGE_S3_BUCKET"),
        (
            "Lekto_Vlm_Api_Key_File",
            "LEKTO_VLM_API_KEY_FILE was renamed to LEKTO_VISION_API_KEY",
        ),
    ],
)
def test_a_renamed_variable_is_refused_in_any_case(
    monkeypatch: pytest.MonkeyPatch, name: str, message: str
) -> None:
    assert error_message(monkeypatch, {name: "x"}) == message


def test_every_new_name_is_a_setting_and_no_old_one_is() -> None:
    """The names of `RENAMED` and `SPLIT` lead to settings, and none of the old ones is one again
    (docs/reference/configuration.md, "Renamed variables")."""
    names = {ENV_PREFIX + name.upper() for name in Settings.model_fields}
    new = set(RENAMED.values()) | {name for names in SPLIT.values() for name in names}
    assert new <= names
    assert not (set(RENAMED) | set(SPLIT)) & names


def test_the_renamed_variables_are_documented() -> None:
    written = re.findall(
        r"^\| `(LEKTO_[A-Z0-9_]+)` \| `(LEKTO_[A-Z0-9_]+)` \|$", REFERENCE.read_text(), re.M
    )
    assert dict(written) == RENAMED


@pytest.mark.parametrize("suffix", ["", "_FILE"])
def test_a_split_variable_is_refused_with_its_new_names(
    monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    message = error_message(monkeypatch, {f"LEKTO_CLASSIFIER_THRESHOLD{suffix}": "0.8"})
    assert message == (
        f"LEKTO_CLASSIFIER_THRESHOLD{suffix} was split into LEKTO_CLASSIFIER_CONTACT_THRESHOLD, "
        "LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD, LEKTO_CLASSIFIER_TOPIC_THRESHOLD, "
        "LEKTO_CLASSIFIER_SPACE_THRESHOLD, LEKTO_CLASSIFIER_TAG_THRESHOLD"
    )


def test_push_needs_a_valid_key_and_a_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    key = new_private_key()
    assert "must be set together" in error_message(
        monkeypatch, {"LEKTO_PUSH_VAPID_PRIVATE_KEY": key}
    )
    monkeypatch.delenv("LEKTO_PUSH_VAPID_PRIVATE_KEY")
    message = error_message(
        monkeypatch,
        {"LEKTO_PUSH_VAPID_PRIVATE_KEY": "c2hvcnQ", "LEKTO_PUSH_SUBJECT": "mailto:a@example.org"},
    )
    assert "not a VAPID private key" in message and "c2hvcnQ" not in message
    set_env(monkeypatch, {"LEKTO_PUSH_VAPID_PRIVATE_KEY": key, "LEKTO_PUSH_SUBJECT": "admin"})
    with pytest.raises(ConfigurationError, match="LEKTO_PUSH_SUBJECT"):
        load_settings()
    monkeypatch.setenv("LEKTO_PUSH_SUBJECT", "https://lekto.example.org")
    settings = load_settings()
    assert settings.push_vapid_private_key is not None
    assert settings.push_vapid_private_key.get_secret_value() == key


def test_the_shortcut_link_is_https_and_has_no_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_settings().ui_shortcut_url is None
    with pytest.raises(ConfigurationError, match="LEKTO_UI_SHORTCUT_URL"):
        set_env(monkeypatch, {"LEKTO_UI_SHORTCUT_URL": "http://www.icloud.com/shortcuts/x"})
        load_settings()
    monkeypatch.setenv("LEKTO_UI_SHORTCUT_URL", "https://www.icloud.com/shortcuts/x")
    assert load_settings().ui_shortcut_url == "https://www.icloud.com/shortcuts/x"


def test_the_private_targets_are_the_domain_s() -> None:
    """The setting lists the values of `PrivateTargets` once more, as a Literal: both alike, and
    the same default."""
    field = Settings.model_fields["webhook_private_targets"]
    assert set(get_args(field.annotation)) == {target.value for target in PrivateTargets}
    assert field.default == PrivateTargets.ADMINS


def test_test_settings_are_made_as_the_settings_are() -> None:
    """`settings_of`: a value as its setting types it, and no name that is no setting."""
    made = settings_of(public_url="https://lekto.example.org", worker_concurrency=3)
    assert isinstance(made.public_url, AnyHttpUrl) and made.worker_concurrency == 3
    with pytest.raises(TypeError, match="events_poll_interval"):
        settings_of(events_poll_interval=timedelta(seconds=1))


def test_the_end_to_end_tests_poll_for_events_often() -> None:
    assert TUNING.event_poll_interval == POLL
    assert TUNING.event_poll_interval != Settings.model_fields["event_poll_interval"].default


ROOT = Path(__file__).parents[3]
REFERENCE_PAGE = "docs/reference/configuration.md"
FOREIGN = {
    "LEKTO_CONFIG_FILE": "names the configuration file, which is no setting",
    "LEKTO_VERSION": "the image's build argument, and the version the process reports",
    "LEKTO_OCR_VISION": "hands the vision model's settings to the OCR child process",
    "LEKTO_STORAGE_S3_EXTRA_BUCKETS": "buckets the development instance's Garage makes besides",
    "LEKTO_DEV_DISPATCH_TOKEN": "a secret of the site workflow in GitHub",
    "LEKTO_E2E_URL": "where the Playwright specs reach Lekto",
    "LEKTO_E2E_CHROMIUM": "the Chromium the Playwright specs run",
    "LEKTO_E2E_VISUAL": "runs the visual spec of the Playwright specs, in CI",
    "LEKTO_STYLEGUIDE": "the end of `VITE_LEKTO_STYLEGUIDE`, which builds the style guide in",
    "LEKTO_URL": "where the consumer of the model-calls example reaches Lekto",
    "LEKTO_AUTH": "a variable of an MCP client's own configuration, in the docs' example",
    "LEKTO_TOKEN": "a name of the migration client below its prefix LEKTO_MIGRATION_",
}
"""Names that begin with `LEKTO_` and are no setting, each with what it is."""
FOREIGN_PREFIXES = {"LEKTO_MIGRATION": "the variables of the migration client"}
NAMED_WRONGLY_ON_PURPOSE = (
    "backend/src/lekto/composition/settings.py",  # the old names themselves
    "backend/tests/",  # tests of how a wrong name is refused
    "migration/tests/",
    "web/api-history/",  # earlier versions of the API stay as released
)
VARIABLE = re.compile(r"LEKTO_[A-Z0-9]+(?:_[A-Z0-9]+)*(_?)")


def _named_variables() -> Iterable[tuple[str, str, bool]]:
    """Each `LEKTO_` name a tracked text names: the file, the name, and whether it is the head
    of a family (`LEKTO_LLM_*`). Reports of runs are left out."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True
    ).stdout.decode()
    for name in listed.split("\0"):
        path = ROOT / name
        if (
            not name
            or name.startswith(NAMED_WRONGLY_ON_PURPOSE)
            or "/reports/" in name
            or not path.is_file()
        ):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for found in VARIABLE.finditer(text):
            yield name, found[0].removesuffix("_"), found[1] == "_"


def test_every_variable_the_repository_names_is_one_of_lekto() -> None:
    """The examples, scripts and pages name settings, secrets' `_FILE`, a prefix of them or a
    foreign name listed above: no old, mistyped or invented name, which would stop the start."""
    fields = {ENV_PREFIX + name.upper() for name in Settings.model_fields}
    files = {ENV_PREFIX + name.upper() + "_FILE" for name in secret_fields(Settings)}
    refused = set(RENAMED) | set(SPLIT) | set(REMOVED)
    problems = set()
    for name, variable, family in _named_variables():
        if variable.removesuffix("_FILE") in refused and not family:
            if name == REFERENCE_PAGE:
                continue  # the page names them to say what became of them
            problems.add(f"{name}: {variable} is a name Lekto refuses")
        elif variable in fields | files | FOREIGN.keys() or variable.startswith(
            tuple(FOREIGN_PREFIXES)
        ):
            continue
        elif not any(field.startswith(variable + "_") for field in fields | files):
            problems.add(f"{name}: {variable} is no setting")
    assert not problems, "\n".join(sorted(problems))
