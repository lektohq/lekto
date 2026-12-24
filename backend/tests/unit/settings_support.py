"""What the tests of the settings share: the environment, and what refuses the start."""

import pytest

from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import load_settings


def set_env(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def error_message(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> str:
    """What `load_settings` says as it refuses this environment."""
    set_env(monkeypatch, values)
    with pytest.raises(ConfigurationError) as info:
        load_settings()
    return str(info.value)
