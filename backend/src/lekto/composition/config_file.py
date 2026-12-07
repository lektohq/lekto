"""The configuration file (`LEKTO_CONFIG_FILE`, `lekto --config FILE`): YAML, TOML or JSON by its
extension, read into the settings it names
(`.knowledge/decisions/2026-12-07-config-file-and-names.md`).

Its keys are the names of the settings without `LEKTO_`, in any case; sections are joined with
`_`, so `db: {host: postgres}` is `db_host` and `master_data: {contact: {suggest_threshold: …}}`
is `master_data_contact_suggest_threshold`. Every value is read as text, as an environment
variable would be: YAML through PyYAML's `BaseLoader`, which resolves no types (`no` stays `no`,
`3.10` stays `3.10`), a number or a switch of TOML and JSON as it is written. A list stays a
list of texts; an empty value or `null` means not set. Which names are settings, `settings`
decides.
"""

import json
import tomllib
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import yaml

from lekto.composition.errors import ConfigurationError

FORMATS = {".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".json": "JSON"}

type Value = str | list[str] | None
"""A setting's value as the file gives it: text, a list of texts, or None for not set."""

_UNSET = frozenset({"", "null", "~"})


def read_config_file(path: Path) -> dict[str, Value]:
    """The settings `path` names, by name in lower case, sections joined. ConfigurationError for
    a file that cannot be read or parsed, that holds no mapping, or that names a setting twice."""
    kind = FORMATS.get(path.suffix.lower())
    if kind is None:
        raise ConfigurationError(
            f"{path}: a configuration file ends in .yaml, .yml, .toml or .json"
        )
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigurationError(f"{path}: no such configuration file") from None
    except OSError as error:
        raise ConfigurationError(f"{path}: cannot read it: {error.strerror or error}") from None
    except UnicodeDecodeError:
        raise ConfigurationError(f"{path}: not valid UTF-8 text") from None
    try:
        data = _parse(kind, text)
    except (yaml.YAMLError, tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        raise ConfigurationError(f"{path}: not valid {kind}: {error}") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigurationError(f"{path}: holds no settings, only a {type(data).__name__}")
    values: dict[str, Value] = {}
    _flatten(data, "", values, path)
    return values


def _parse(kind: str, text: str) -> Any:
    match kind:
        case "YAML":
            return yaml.load(text, Loader=yaml.BaseLoader)  # resolves no tags: only text
        case "TOML":
            return tomllib.loads(text)
        case _:
            return json.loads(text)


def _flatten(data: dict[Any, Any], prefix: str, values: dict[str, Value], path: Path) -> None:
    for key, value in data.items():
        if not isinstance(key, str) or not key.strip():
            raise ConfigurationError(f"{path}: {key!r} is no name of a setting")
        name = f"{prefix}_{key.strip().lower()}" if prefix else key.strip().lower()
        if isinstance(value, dict):
            _flatten(value, name, values, path)
            continue
        if name in values:
            raise ConfigurationError(f"{path}: {name} is set twice")
        if isinstance(value, list):
            if any(isinstance(item, dict | list) for item in value):
                raise ConfigurationError(f"{path}: {name}: a list holds single values only")
            values[name] = [text for item in value if (text := _text(item)) is not None]
        else:
            values[name] = _text(value)


def _text(value: Any) -> str | None:
    """A single value as an environment variable would hold it; None for not set."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    text = str(value)
    return None if text.strip().lower() in _UNSET else text
