"""The settings of this process as `ConfigurationView`: each value as text, secrets only as set
or not and the file they came from, where each came from, its default, its name with dots
(`key_of`), section and role."""

import socket
from typing import Any

from pydantic_core import to_jsonable_python

from lekto import __version__
from lekto.composition.settings import Settings, key_of, role_of, secret_fields, section_of
from lekto.core.domain.configuration import ConfigurationView, Setting, SettingValue


def configuration_view(settings: Settings) -> ConfigurationView:
    secrets = set(secret_fields(Settings))
    values = settings.describe()  # credentials in URLs masked
    return ConfigurationView(
        host=socket.gethostname(),
        version=__version__,
        config_file=None if settings.config_file is None else str(settings.config_file),
        time_zone=settings.time_zone,
        settings=tuple(
            Setting(
                name=name,
                key=key_of(name),
                section=section_of(name),
                role=role_of(name),
                secret=name in secrets,
                default=_text(to_jsonable_python(field.get_default(call_default_factory=True))),
                current=SettingValue(
                    value=None if name in secrets else _text(values[name]),
                    is_set=getattr(settings, name) is not None,
                    source=settings.sources.get(name, "default"),
                    secret_file=settings.secret_files.get(name),
                ),
            )
            for name, field in Settings.model_fields.items()
        ),
    )


def _text(value: Any) -> str | None:
    """A value as the variable would be written: `true`, `PT30S`, `104857600`."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
