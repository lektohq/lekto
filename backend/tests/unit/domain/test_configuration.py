"""The API's settings beside the worker's (`domain.configuration`)."""

from datetime import UTC, datetime

from lekto.core.domain.configuration import (
    ConfigurationView,
    Role,
    Setting,
    SettingValue,
    side_by_side,
)


def setting(
    name: str,
    value: str | None,
    *,
    secret: bool = False,
    file: str | None = None,
    role: Role = "both",
) -> Setting:
    return Setting(
        name=name,
        key=name.replace("_", ".", 1),
        section=name.split("_")[0],
        role=role,
        secret=secret,
        default=None,
        current=SettingValue(
            value=None if secret else value,
            is_set=value is not None,
            source="environment" if value is not None else "default",
            secret_file=file,
        ),
    )


def view(*settings: Setting) -> ConfigurationView:
    return ConfigurationView(
        host="lekto",
        version="0.21.0",
        config_file=None,
        settings=settings,
        recorded_at=datetime(2026, 12, 7, 21, tzinfo=UTC),
    )


def test_without_a_worker_nothing_differs() -> None:
    overview = side_by_side(view(setting("log_level", "DEBUG")), None)
    assert overview.worker is None
    assert [(row.setting.name, row.worker, row.differs) for row in overview.rows] == [
        ("log_level", None, False)
    ]


def test_values_set_and_files_are_compared() -> None:
    api = view(
        setting("log_level", "DEBUG"),
        setting("db_host", "db"),
        setting("llm_api_key", "a", secret=True),
        setting("vision_api_key", "a", secret=True, file="/run/secrets/a"),
        setting("embedding_api_key", None, secret=True),
        setting("ui_dir", "/ui"),
    )
    worker = view(
        setting("log_level", "INFO"),
        setting("db_host", "db"),
        setting("llm_api_key", "b", secret=True),  # another value is not seen
        setting("vision_api_key", "a", secret=True, file="/run/secrets/b"),
        setting("embedding_api_key", "c", secret=True),
    )
    differs = {row.setting.name: row.differs for row in side_by_side(api, worker).rows}
    assert differs == {
        "log_level": True,
        "db_host": False,
        "llm_api_key": False,
        "vision_api_key": True,
        "embedding_api_key": True,
        "ui_dir": True,  # the worker does not know it: another version
    }


def test_the_rows_follow_the_api() -> None:
    worker = view(setting("b", "1"), setting("a", "1"), setting("c", "1"))
    rows = side_by_side(view(setting("a", "1"), setting("b", "1")), worker).rows
    assert [row.setting.name for row in rows] == ["a", "b"]
    assert rows[0].worker == worker.settings[1].current


def test_the_role_and_what_only_the_api_reads_never_differ() -> None:
    """Each service has its own role, and the worker does not read what only the API does."""
    api = view(
        setting("role", "api"),
        setting("api_port", "9000", role="api"),
        setting("ui_dir", "/ui", role="api"),
    )
    worker = view(setting("role", "worker"), setting("api_port", None, role="api"))
    differs = {row.setting.name: row.differs for row in side_by_side(api, worker).rows}
    assert differs == {"role": False, "api_port": False, "ui_dir": False}


def test_what_only_the_worker_reads_differs_only_where_the_api_sets_it_too() -> None:
    api = view(
        setting("llm_base_url", None, role="worker"),
        setting("llm_model", "a", role="worker"),
        setting("llm_seed", "1", role="worker"),
        setting("llm_api_key", None, secret=True, role="worker"),
        setting("ocr_languages", "deu", role="worker"),
    )
    worker = view(
        setting("llm_base_url", "http://ollama:11434/v1", role="worker"),  # the worker's alone
        setting("llm_model", "b", role="worker"),
        setting("llm_seed", None, role="worker"),
        setting("llm_api_key", "k", secret=True, role="worker"),
    )
    differs = {row.setting.name: row.differs for row in side_by_side(api, worker).rows}
    assert differs == {
        "llm_base_url": False,
        "llm_model": True,
        "llm_seed": True,  # the API sets it, the worker does not
        "llm_api_key": False,
        "ocr_languages": True,  # the worker does not know it: another version
    }
