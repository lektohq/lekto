"""The API's settings beside the worker's (`domain.configuration`)."""

from datetime import UTC, datetime

from lekto.core.domain.configuration import (
    ConfigurationView,
    Setting,
    SettingValue,
    side_by_side,
)


def setting(
    name: str, value: str | None, *, secret: bool = False, file: str | None = None
) -> Setting:
    return Setting(
        name=name,
        section=name.split("_")[0],
        role="both",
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
