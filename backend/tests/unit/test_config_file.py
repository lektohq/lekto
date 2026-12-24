"""The configuration file: YAML, TOML or JSON read as text, below the environment.

Why it is built so: `.knowledge/decisions/2026-12-07-config-file-and-names.md`."""

import json
import os
import re
from pathlib import Path

import pytest
import yaml

from lekto.composition import settings as settings_module
from lekto.composition.config_file import read_config_file
from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import (
    CONFIG_FILE_VARIABLE,
    LIST_SEPARATORS,
    Settings,
    find_unknown_variables,
    load_settings,
    read_settings_file,
)

EXAMPLE = Path(__file__).parents[3] / "docker" / "lekto.example.yaml"
DEV_EXAMPLE = Path(__file__).parents[3] / ".devcontainer" / "dev.local.example.yaml"

# The same settings in each format.
SAME = {
    "yaml": "log_level: debug\ndb:\n  port: 5433\nocr:\n  languages: [deu, fra]\n",
    "yml": "log_level: debug\ndb:\n  port: 5433\nocr:\n  languages: [deu, fra]\n",
    "toml": 'log_level = "debug"\n[db]\nport = 5433\n[ocr]\nlanguages = ["deu", "fra"]\n',
    "json": '{"log_level": "debug", "db": {"port": 5433}, "ocr": {"languages": ["deu", "fra"]}}',
}


def write(tmp_path: Path, name: str, text: str, mode: int = 0o600) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def with_file(monkeypatch: pytest.MonkeyPatch, path: Path) -> Settings:
    monkeypatch.setenv(CONFIG_FILE_VARIABLE, str(path))
    return load_settings()


def refused(monkeypatch: pytest.MonkeyPatch, path: Path) -> str:
    monkeypatch.setenv(CONFIG_FILE_VARIABLE, str(path))
    with pytest.raises(ConfigurationError) as info:
        load_settings()
    return str(info.value)


@pytest.mark.parametrize("suffix", sorted(SAME))
def test_each_format_gives_the_same_settings(tmp_path: Path, suffix: str) -> None:
    path = write(tmp_path, f"lekto.{suffix}", SAME[suffix])
    assert read_config_file(path) == {
        "log_level": "debug",
        "db_port": "5433",
        "ocr_languages": ["deu", "fra"],
    }


def test_yaml_resolves_no_types(tmp_path: Path) -> None:
    """`no` is no switch, `3.10` no number, a date no date: each is the text written, as an
    environment variable holds it."""
    path = write(tmp_path, "lekto.yaml", "a: no\nb: 3.10\nc: 2026-12-07\nd: 0o17\ne: '007'\n")
    assert read_config_file(path) == {
        "a": "no",
        "b": "3.10",
        "c": "2026-12-07",
        "d": "0o17",
        "e": "007",
    }


def test_toml_and_json_values_become_text(tmp_path: Path) -> None:
    toml = write(tmp_path, "lekto.toml", "a = true\nb = 1.5\nc = 2026-12-07\nd = false\n")
    assert read_config_file(toml) == {"a": "true", "b": "1.5", "c": "2026-12-07", "d": "false"}
    path = write(tmp_path, "lekto.json", '{"a": true, "b": 30, "c": null}')
    assert read_config_file(path) == {"a": "true", "b": "30", "c": None}


def test_sections_are_joined_and_names_lower_cased(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "lekto.yaml",
        "Master_Data:\n  contact:\n    SUGGEST_THRESHOLD: 0.7\nstorage:\n  s3:\n    bucket: b\n",
    )
    assert read_config_file(path) == {
        "master_data_contact_suggest_threshold": "0.7",
        "storage_s3_bucket": "b",
    }


def test_anthropic_s_effort_is_a_subsection_of_its_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = (
        "llm:\n  type: anthropic\n  anthropic:\n    effort: medium\n"
        "vision:\n  type: anthropic\n  anthropic:\n    effort: low\n"
    )
    settings = with_file(monkeypatch, write(tmp_path, "lekto.yaml", text))
    assert (settings.llm_type, settings.llm_anthropic_effort) == ("anthropic", "medium")
    assert (settings.vision_type, settings.vision_anthropic_effort) == ("anthropic", "low")
    assert settings.sources["llm_anthropic_effort"] == "file"


@pytest.mark.parametrize(
    ("name", "text"),
    [
        # Two blocks of the same section: the first one's keys would vanish.
        ("lekto.yaml", "db:\n  host: postgres\ndb:\n  port: 5433\n"),
        ("lekto.yaml", "db_host: first\ndb_host: second\n"),
        ("lekto.yaml", "db:\n  host: first\n  host: second\n"),
        ("lekto.json", '{"db_host": "first", "db_host": "second"}'),
        ("lekto.json", '{"db": {"host": "postgres"}, "db": {"port": 5433}}'),
        ("lekto.toml", 'db_host = "first"\ndb = {host = "second"}\n'),
    ],
)
def test_a_name_given_twice_is_refused(tmp_path: Path, name: str, text: str) -> None:
    with pytest.raises(ConfigurationError, match="twice"):
        read_config_file(write(tmp_path, name, text))


SECRET = "Pa55-word-example"


@pytest.mark.parametrize(
    "text",
    [
        f"db:\n  password: {SECRET}: x\n",  # `: ` in an unquoted value
        f'db:\n  password: "{SECRET}\n  host: postgres\n',  # an unclosed quote
        f"admin_password: @{SECRET}\n",  # a character that cannot start a value
        f"secret_key: *{SECRET}\n",  # starts with `*`: an alias, quoted as undefined
        f"secret_key: !{SECRET}!x\n",  # starts with `!`: a tag handle, quoted as undefined
        f"admin:\n  password: *{SECRET}\n",  # the same in a section
        f"db:\n  password: &{SECRET} a\n  user: &{SECRET} b\n",  # an anchor twice, quoted
    ],
)
def test_a_yaml_error_names_the_place_and_does_not_quote_a_secret(
    tmp_path: Path, text: str
) -> None:
    with pytest.raises(ConfigurationError) as info:
        read_config_file(write(tmp_path, "lekto.yaml", text))
    message = str(info.value)
    assert "not valid YAML" in message
    assert re.search(r"at line \d+, column \d+", message)
    assert SECRET not in message


@pytest.mark.parametrize(
    ("text", "readable"),
    [
        ("a: 1\nb\n", "could not find expected ':'"),
        ("\tx: 1\n", "found character '\\t' that cannot start any token"),
        ("a: [[x] y]\n", "expected ',' or ']', but got '<scalar>'"),
        ("a: [1\nb: 2\n", "expected ',' or ']', but got ':'"),
        (" a: 1\nb: 2\n", "expected '<document start>', but found '<block mapping start>'"),
    ],
)
def test_a_yaml_error_keeps_the_words_of_pyyaml_itself(
    tmp_path: Path, text: str, readable: str
) -> None:
    """A token name, a single character that is no letter or digit and an escape stay."""
    with pytest.raises(ConfigurationError) as info:
        read_config_file(write(tmp_path, "lekto.yaml", text))
    assert readable in str(info.value)


@pytest.mark.parametrize("text", ["a:\nb: ''\nc: ~\nd: null\n", ""])
def test_empty_values_and_files_set_nothing(tmp_path: Path, text: str) -> None:
    values = read_config_file(write(tmp_path, "lekto.yaml", text))
    assert all(value is None for value in values.values())


@pytest.mark.parametrize(
    "text",
    [
        "llm:\n#  base_url: http://ollama:11434/v1\n#  model: qwen3:8b\nlog:\n  level: debug\n",
        "master_data:\n  contact:\n#    logo_fetch_enabled: true\nlog:\n  level: debug\n",
        # A section whose name is a renamed setting too.
        "update_check:\nlog:\n  level: debug\n",
        'llm = {}\nlog_level = "debug"\n',
    ],
)
def test_an_empty_section_sets_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str
) -> None:
    suffix = "toml" if "=" in text else "yaml"
    settings = with_file(monkeypatch, write(tmp_path, f"lekto.{suffix}", text))
    assert settings.log_level == "DEBUG"
    assert settings.llm_base_url is None


def test_an_empty_name_that_is_no_section_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert "lmm is no setting" in refused(monkeypatch, write(tmp_path, "lekto.yaml", "lmm:\n"))
    assert "renamed" in refused(monkeypatch, write(tmp_path, "lekto.yaml", "s3_bucket:\n"))


def test_a_list_keeps_its_values(tmp_path: Path) -> None:
    path = write(tmp_path, "lekto.yaml", "a: [x, '', 2]\nb: []\n")
    assert read_config_file(path) == {"a": ["x", "2"], "b": []}


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("lekto.ini", "a=1", "ends in .yaml, .yml, .toml or .json"),
        ("lekto.yaml", "a: [1\n", "not valid YAML"),
        ("lekto.toml", "a = \n", "not valid TOML"),
        ("lekto.json", "{a: 1}", "not valid JSON"),
        ("lekto.yaml", "- a\n", "holds no settings, only a list"),
        ("lekto.yaml", "db:\n  host: a\ndb_host: b\n", "db_host is set twice"),
        ("lekto.yaml", "a: [[1]]\n", "a: a list holds single values only"),
        ("lekto.yaml", "a: [{b: 1}]\n", "a: a list holds single values only"),
        ("lekto.json", '{"": 1}', "is no name of a setting"),
    ],
)
def test_a_file_that_cannot_be_read_is_refused(
    tmp_path: Path, name: str, text: str, message: str
) -> None:
    path = write(tmp_path, name, text)
    with pytest.raises(ConfigurationError, match=message) as info:
        read_config_file(path)
    assert str(path) in str(info.value)


def test_a_missing_or_unreadable_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="no such configuration file"):
        read_config_file(tmp_path / "missing.yaml")
    binary = tmp_path / "lekto.yaml"
    binary.write_bytes(b"\xff")
    with pytest.raises(ConfigurationError, match="not valid UTF-8"):
        read_config_file(binary)
    folder = tmp_path / "folder.yaml"
    folder.mkdir()
    with pytest.raises(ConfigurationError, match="cannot read it"):
        read_config_file(folder)


def test_the_file_sets_what_the_environment_does_not(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write(tmp_path, "lekto.yaml", "log_level: debug\ndb:\n  port: 5433\n")
    monkeypatch.setenv("LEKTO_DB_PORT", "5434")
    settings = with_file(monkeypatch, path)
    assert settings.log_level == "DEBUG"
    assert settings.db_port == 5434
    assert settings.config_file == path
    assert settings.sources["log_level"] == "file"
    assert settings.sources["db_port"] == "environment"
    assert settings.sources["log_format"] == "default"
    assert set(settings.sources) == set(Settings.model_fields)


def test_without_a_file_there_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CONFIG_FILE_VARIABLE, "  ")
    settings = load_settings()
    assert settings.config_file is None
    assert "file" not in settings.sources.values()
    assert settings.config_warnings == ()


def test_a_value_in_the_file_is_read_as_its_variable_would_be(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write(
        tmp_path,
        "lekto.yaml",
        "log_format: ' Console '\nsession:\n  cookie_secure: no\nwebhook_timeout: 20\n"
        "meilisearch_index: ''\n",
    )
    settings = with_file(monkeypatch, path)
    assert settings.log_format == "console"
    assert settings.session_cookie_secure is False
    assert settings.webhook_timeout.total_seconds() == 20
    assert settings.meilisearch_index == "lekto-documents"
    assert settings.sources["meilisearch_index"] == "default"


@pytest.mark.parametrize("name", sorted(LIST_SEPARATORS))
def test_a_setting_of_several_values_takes_a_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    values = {
        "api_forwarded_allow_ips": ["10.0.0.1", "10.0.0.2"],
        "oidc_scopes": ["openid", "email"],
        "ocr_languages": ["deu", "fra"],
        "pdf_separator_codes": ["PATCHT", "NEXT"],
        "search_locales": ["deu", "fra"],
    }[name]
    path = write(tmp_path, "lekto.json", json.dumps({name: values}))
    monkeypatch.delenv(f"LEKTO_{name.upper()}", raising=False)
    assert getattr(with_file(monkeypatch, path), name) == LIST_SEPARATORS[name].join(values)


def test_a_setting_of_one_value_takes_no_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    message = refused(monkeypatch, write(tmp_path, "lekto.yaml", "log_level: [debug]\n"))
    assert message.startswith(f"Invalid configuration file {tmp_path / 'lekto.yaml'}:")
    assert "log_level: one value, not a list" in message


def test_an_invalid_value_names_its_key_and_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write(tmp_path, "lekto.toml", "[db]\nport = 99999\n")
    monkeypatch.setenv("LEKTO_WEBHOOK_TIMEOUT", "0.5")
    message = refused(monkeypatch, path)
    assert f"db_port in {path}: Input should be less than or equal to 65535" in message
    assert "LEKTO_WEBHOOK_TIMEOUT: Input should be" in message


def test_a_secret_stands_in_the_file_or_in_a_file_it_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = write(tmp_path, "key", "from-the-file\n")
    path = write(
        tmp_path, "lekto.yaml", f"meilisearch:\n  api_key_file: {secret}\nllm_api_key: inline\n"
    )
    settings = with_file(monkeypatch, path)
    assert settings.meilisearch_api_key is not None
    assert settings.meilisearch_api_key.get_secret_value() == "from-the-file"
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "inline"
    assert settings.sources["meilisearch_api_key"] == settings.sources["llm_api_key"] == "file"


def test_a_secret_set_twice_or_unreadable_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = write(tmp_path, "key", "k")
    path = write(
        tmp_path,
        "lekto.yaml",
        f"llm_api_key: inline\nllm_api_key_file: {secret}\n"
        f"vision_api_key_file: {tmp_path / 'missing'}\nembedding_api_key_file: [a]\n",
    )
    message = refused(monkeypatch, path)
    assert "llm_api_key and llm_api_key_file are both set; use only one of them" in message
    assert f"vision_api_key_file: cannot read '{tmp_path / 'missing'}'" in message
    assert "embedding_api_key_file: one path, not a list" in message


def test_a_blank_variable_leaves_the_value_of_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write(
        tmp_path,
        "lekto.yaml",
        "llm:\n  model: from-file\n  base_url: http://ollama:11434/v1\n",
    )
    monkeypatch.setenv("LEKTO_LLM_MODEL", "   ")
    settings = with_file(monkeypatch, path)
    assert settings.llm_model == "from-file"
    assert settings.sources["llm_model"] == "file"


def test_the_environment_wins_over_a_secret_in_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = write(tmp_path, "key", "from-a-file")
    monkeypatch.setenv("LEKTO_LLM_API_KEY_FILE", str(secret))
    settings = with_file(monkeypatch, write(tmp_path, "lekto.yaml", "llm_api_key: inline\n"))
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "from-a-file"
    assert settings.sources["llm_api_key"] == "environment"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("db_prot: 5\n", "db_prot is no setting; did you mean db_port?"),
        ("colour: blue\n", "colour is no setting"),
        (
            "role_file: x\n",
            "role_file is no setting; did you mean role? It is set in the environment as "
            "LEKTO_ROLE",
        ),
        ("rol: api\n", "did you mean role? It is set in the environment as LEKTO_ROLE"),
        ("neighbours: 3\n", "neighbours was renamed to neighbours_count"),
        ("s3:\n  bucket: b\n", "s3_bucket was renamed to storage_s3_bucket"),
        ("vlm_api_key_file: x\n", "vlm_api_key_file was renamed to vision_api_key_file"),
        ("classifier_threshold: 0.5\n", "classifier_threshold was split into classifier_contact"),
        ("config_file: x\n", "config_file is set in the environment or with `lekto --config"),
    ],
)
def test_a_name_that_is_no_setting_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, message: str
) -> None:
    assert message in refused(monkeypatch, write(tmp_path, "lekto.yaml", text))


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("lekto.yaml", "role: api\n"),
        ("lekto.toml", 'role = "api"\n'),
        ("lekto.json", '{"role": "api"}'),
    ],
)
@pytest.mark.parametrize("variable", [None, "api"])
def test_the_role_is_set_in_the_environment_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, text: str, variable: str | None
) -> None:
    """Only LEKTO_ROLE sets the role: a file that names it stops the start, also beside the
    variable."""
    if variable is not None:
        monkeypatch.setenv("LEKTO_ROLE", variable)
    message = refused(monkeypatch, write(tmp_path, name, text))
    assert "role is set in the environment as LEKTO_ROLE, not in the file" in message


def test_with_a_file_a_contradiction_names_the_variable_and_the_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """While a file is read, a contradiction names each setting by its variable and its key in
    the file, wherever its value came from, and the one missing too."""
    monkeypatch.delenv("LEKTO_API_FORWARDED_ALLOW_IPS")
    monkeypatch.delenv("LEKTO_SECRET_KEY")
    monkeypatch.setenv("LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD", "0.95")
    text = "session:\n  cookie_secure: true\nvision:\n  read: fallback\ndb:\n  type: postgres\n"
    message = refused(monkeypatch, write(tmp_path, "lekto.yaml", text))
    for line in (
        "LEKTO_API_FORWARDED_ALLOW_IPS (api.forwarded_allow_ips in the file) is required with "
        "LEKTO_SESSION_COOKIE_SECURE=true (session.cookie_secure in the file): ",
        "set LEKTO_SESSION_COOKIE_SECURE=false (session.cookie_secure in the file)",
        "  - LEKTO_SECRET_KEY (secret_key in the file) is required\n",
        "LEKTO_DB_HOST (db.host in the file) is required when LEKTO_DB_TYPE=postgres "
        "(db.type in the file)",
        "LEKTO_VISION_READ=fallback (vision.read in the file) needs a vision language model "
        "(LEKTO_VISION_BASE_URL (vision.base_url in the file) and LEKTO_VISION_MODEL "
        "(vision.model in the file))",
        "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD "
        "(master_data.contact.suggest_threshold in the file) must not be above "
        "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD (master_data.contact.match_threshold in the "
        "file)",
    ):
        assert line in message


def test_without_a_file_a_contradiction_names_the_variable_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LEKTO_API_FORWARDED_ALLOW_IPS")
    monkeypatch.delenv("LEKTO_SECRET_KEY")
    monkeypatch.setenv("LEKTO_VISION_READ", "fallback")
    with pytest.raises(ConfigurationError) as info:
        load_settings()
    message = str(info.value)
    assert "LEKTO_API_FORWARDED_ALLOW_IPS is required with LEKTO_SESSION_COOKIE_SECURE=true: " in (
        message
    )
    assert "  - LEKTO_SECRET_KEY is required\n" in message
    assert (
        "LEKTO_VISION_READ=fallback needs a vision language model (LEKTO_VISION_BASE_URL and "
        "LEKTO_VISION_MODEL)"
    ) in message
    assert "in the file" not in message


def test_every_problem_of_the_file_is_reported_at_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    message = refused(monkeypatch, write(tmp_path, "lekto.yaml", "a: 1\nb: 2\nlog_level: [x]\n"))
    assert message.count("\n  - ") == 3


def test_a_removed_setting_only_warns(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(settings_module.REMOVED, "LEKTO_OLD_THING", "Lekto does it by itself")
    settings = with_file(monkeypatch, write(tmp_path, "lekto.yaml", "old_thing: 1\n"))
    assert settings.config_warnings == (
        "old_thing is no setting any more and is left alone: Lekto does it by itself",
    )


@pytest.mark.parametrize(
    ("text", "mode", "warns"),
    [
        ("llm_api_key: inline\n", 0o644, True),
        ("llm_api_key: inline\n", 0o640, False),
        ("log_level: debug\n", 0o644, False),
        ("llm_api_key_file: {secret}\n", 0o644, False),
    ],
)
def test_secrets_everyone_can_read_are_warned_about(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, mode: int, warns: bool
) -> None:
    secret = write(tmp_path, "key", "k")
    path = write(tmp_path, "lekto.yaml", text.format(secret=secret), mode)
    warnings = with_file(monkeypatch, path).config_warnings
    assert bool(warnings) == warns
    if warns:
        assert warnings[0].startswith(f"{path} holds secrets (llm_api_key) and every user")


def test_the_variable_of_the_file_is_no_unknown_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CONFIG_FILE_VARIABLE, "/etc/lekto.yaml")
    assert find_unknown_variables() == []


def test_the_example_of_the_compose_files_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    """docker/lekto.example.yaml: every key is a setting, every value valid, no secret in it."""
    file = read_settings_file(EXAMPLE)
    assert file.values
    assert file.warnings == ()
    settings = with_file(monkeypatch, EXAMPLE)
    assert {name for name, source in settings.sources.items() if source == "file"} == set(
        file.values
    )
    secrets = {name for name, field in Settings.model_fields.items() if "SecretStr" in str(field)}
    assert not set(file.values) & secrets


def test_the_example_of_the_development_instance_is_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """.devcontainer/dev.local.example.yaml, with the secret key `dev-setup.sh` fills in: every
    key is a setting, and the instance has its own database, bucket and index. The tasks clear
    the container's variables first (`--env-file /dev/null`); so does the test."""
    for name in [name for name in os.environ if name.startswith("LEKTO_")]:
        monkeypatch.delenv(name)
    text = DEV_EXAMPLE.read_text(encoding="utf-8")
    assert 'secret_key: ""\n' in text
    key = 'secret_key: "ZGV2LWtleS1kZXYta2V5LWRldi1rZXktZGV2LWtleS0="\n'
    path = write(tmp_path, "dev.local.yaml", text.replace('secret_key: ""\n', key))
    # The tasks run in backend/, beside the built web UI (`ui.dir: ../web/build`).
    (tmp_path / "web" / "build").mkdir(parents=True)
    (tmp_path / "web" / "build" / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "backend").mkdir()
    monkeypatch.chdir(tmp_path / "backend")
    file = read_settings_file(path)
    assert file.warnings == ()
    settings = with_file(monkeypatch, path)
    assert {name for name, source in settings.sources.items() if source == "file"} == set(
        file.values
    )
    assert (
        settings.db_name,
        settings.storage_s3_bucket,
        settings.meilisearch_index,
    ) == ("lekto_dev", "lekto-dev", "lekto-dev-documents")


def test_the_example_of_the_development_instance_reaches_the_services_as_the_tests_do() -> None:
    """The addresses and credentials in .devcontainer/dev.local.example.yaml are those of
    `x-test-environment` in .devcontainer/compose.yml; its database, bucket and index are its
    own."""
    compose = yaml.safe_load((DEV_EXAMPLE.parent / "compose.yml").read_text(encoding="utf-8"))
    services = re.compile(r"db_|storage_|meilisearch_")
    tests = {
        name.removeprefix("LEKTO_").lower(): str(value)
        for name, value in compose["x-test-environment"].items()
    }
    instance = read_config_file(DEV_EXAMPLE)
    of_the_tests = {name: value for name, value in tests.items() if services.match(name)}
    of_the_instance = {name: value for name, value in instance.items() if services.match(name)}
    own = {"db_name", "storage_s3_bucket", "meilisearch_index"}
    assert {name: of_the_instance[name] for name in of_the_tests if name not in own} == {
        name: value for name, value in of_the_tests.items() if name not in own
    }
    assert len(of_the_tests) >= 13
