"""The configuration as a service sees it, for admins: each setting's value without secrets and
where it came from (`.knowledge/decisions/2026-12-07-settings-page.md`).

The API knows its own; the worker keeps its own in the database when it starts. Both are put
side by side, setting by setting.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from lekto.core.domain.date_trigger import DateRun

type Source = Literal["environment", "file", "default"]
"""Where a value came from: the environment wins over the configuration file, the file over
the default."""

type Role = Literal["api", "worker", "both"]
"""Which service reads a setting."""


@dataclass(frozen=True, kw_only=True)
class SettingValue:
    """One setting's value in one service. A secret's value is never kept: only whether it is
    set and the file it came from, if any."""

    value: str | None  # as text; None: not set, or a secret
    is_set: bool
    source: Source
    secret_file: str | None = None


@dataclass(frozen=True, kw_only=True)
class Setting:
    """A setting as the service describes it, and its value there."""

    name: str  # the variable without `LEKTO_`, in lower case
    key: str  # the name as the configuration file nests it, with dots: `storage.s3.bucket`
    section: str | None  # the first part of the name; None for those without (`role`)
    role: Role
    secret: bool
    default: str | None  # as text; None: none
    current: SettingValue


@dataclass(frozen=True, kw_only=True)
class ConfigurationView:
    """The configuration of one service: where it runs, its version, its configuration file,
    the time zone it counts days in (`TZ`; None: none set, UTC) and every setting, in the order
    of `settings.py`."""

    host: str
    version: str
    config_file: str | None
    settings: tuple[Setting, ...]
    time_zone: str | None = None
    recorded_at: datetime | None = None  # when the worker kept it; None for the API's own


@dataclass(frozen=True, kw_only=True)
class SettingRow:
    """A setting of the API beside the same of the worker."""

    setting: Setting
    worker: SettingValue | None  # None: no worker view, or a worker without the setting
    differs: bool


@dataclass(frozen=True, kw_only=True)
class ConfigurationOverview:
    """`dates_last`: the last run of the rules by date; `dates_next`: when the next is due (a
    time past: now), None while none is queued (no worker has started yet)."""

    api: ConfigurationView
    worker: ConfigurationView | None  # None while no worker has kept its view
    rows: tuple[SettingRow, ...]
    dates_last: DateRun | None = None
    dates_next: datetime | None = None


OWN_TO_EACH = frozenset({"role"})
"""Settings each service has its own value of: `role` names the services a container runs."""


def side_by_side(api: ConfigurationView, worker: ConfigurationView | None) -> ConfigurationOverview:
    """The API's settings, each with the worker's value. They differ when the worker has a view
    and a value, whether set, or the file of a secret is not the API's; a setting the worker does
    not know (another version) differs too. Secrets are compared only by whether they are set.

    Never compared: `OWN_TO_EACH` and the settings only the API reads. A setting only the
    worker reads is the worker's: it differs only where the API sets it too."""
    theirs = {} if worker is None else {s.name: s.current for s in worker.settings}
    rows = []
    for setting in api.settings:
        other = theirs.get(setting.name)
        differs = worker is not None and _differs(setting, other)
        rows.append(SettingRow(setting=setting, worker=other, differs=differs))
    return ConfigurationOverview(api=api, worker=worker, rows=tuple(rows))


def _differs(setting: Setting, other: SettingValue | None) -> bool:
    if setting.name in OWN_TO_EACH or setting.role == "api":
        return False
    if other is None:
        return True  # the worker does not know it: another version
    if setting.role == "worker" and setting.current.source == "default":
        return False  # the API does not set it, the worker's own counts
    return _compared(other) != _compared(setting.current)


def _compared(value: SettingValue) -> tuple[str | None, bool, str | None]:
    return value.value, value.is_set, value.secret_file
