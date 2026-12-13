"""The instance's id in its table of one row (`tables.instance`, revision 0083), the last look
at the releases, the worker's configuration and the last run of the dates."""

import uuid
from typing import Any, get_args
from uuid import UUID

from sqlalchemy import select, update

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.transaction import Transaction
from lekto.core.domain.configuration import (
    ConfigurationView,
    Role,
    Setting,
    SettingValue,
    Source,
)
from lekto.core.domain.date_trigger import DateRun
from lekto.core.domain.releases import Release, UpdateCheck
from lekto.core.ports.instance import InstanceRepository

_KEY = 1


class SqlInstanceRepository(InstanceRepository):
    def __init__(self, transaction: Transaction) -> None:
        self._tx = transaction

    async def id(self) -> UUID:
        found = await self._read()
        if found is not None:
            return found
        # Missing (removed by hand): made now; one made meanwhile by another unit wins.
        statement = self._tx.database.insert(t.instance).values(key=_KEY, id=uuid.uuid4())
        await self._tx.write(statement.on_conflict_do_nothing(index_elements=[t.instance.c.key]))
        made = await self._read()
        assert made is not None
        return made

    async def _read(self) -> UUID | None:
        row = (await self._tx.read(select(t.instance.c.id).where(t.instance.c.key == _KEY))).first()
        return None if row is None else UUID(str(row.id))

    async def update_check(self) -> UpdateCheck | None:
        table = t.instance
        row = (await self._tx.read(select(table).where(table.c.key == _KEY))).first()
        if row is None or row.update_checked_at is None:
            return None
        latest = None
        if row.latest_version is not None:
            latest = Release(
                version=row.latest_version,
                published_at=row.latest_published_at,
                url=row.latest_url,
            )
        return UpdateCheck(checked_at=row.update_checked_at, latest=latest)

    async def record_update_check(self, check: UpdateCheck) -> None:
        await self.id()  # the row, made if it is missing
        latest = check.latest
        await self._tx.write(
            update(t.instance)
            .where(t.instance.c.key == _KEY)
            .values(
                update_checked_at=check.checked_at,
                latest_version=None if latest is None else latest.version,
                latest_published_at=None if latest is None else latest.published_at,
                latest_url=None if latest is None else latest.url,
            )
        )

    async def worker_configuration(self) -> ConfigurationView | None:
        table = t.instance
        row = (
            await self._tx.read(
                select(table.c.worker_configuration, table.c.worker_configuration_at).where(
                    table.c.key == _KEY
                )
            )
        ).first()
        if row is None or row.worker_configuration is None:
            return None
        return _view(row.worker_configuration, row.worker_configuration_at)

    async def record_worker_configuration(self, view: ConfigurationView) -> None:
        await self.id()  # the row, made if it is missing
        await self._tx.write(
            update(t.instance)
            .where(t.instance.c.key == _KEY)
            .values(worker_configuration=_json(view), worker_configuration_at=view.recorded_at)
        )

    async def date_run(self) -> DateRun | None:
        table = t.instance
        row = (
            await self._tx.read(
                select(table.c.rule_date_day, table.c.rule_date_at).where(table.c.key == _KEY)
            )
        ).first()
        if row is None or row.rule_date_day is None or row.rule_date_at is None:
            return None
        return DateRun(day=row.rule_date_day, at=row.rule_date_at)

    async def record_date_run(self, run: DateRun) -> None:
        await self.id()  # the row, made if it is missing
        await self._tx.write(
            update(t.instance)
            .where(t.instance.c.key == _KEY)
            .values(rule_date_day=run.day, rule_date_at=run.at)
        )


def _json(view: ConfigurationView) -> dict[str, Any]:
    return {
        "host": view.host,
        "version": view.version,
        "config_file": view.config_file,
        "time_zone": view.time_zone,
        "settings": [
            {
                "name": setting.name,
                "key": setting.key,
                "section": setting.section,
                "role": setting.role,
                "secret": setting.secret,
                "default": setting.default,
                "value": setting.current.value,
                "is_set": setting.current.is_set,
                "source": setting.current.source,
                "secret_file": setting.current.secret_file,
            }
            for setting in view.settings
        ],
    }


class _OtherShapeError(Exception):
    """The kept view is not of the shape `_json` writes."""


_ROLES = frozenset(get_args(Role.__value__))
_SOURCES = frozenset(get_args(Source.__value__))
_TEXT = (str,)
_TEXT_OR_NONE = (str, type(None))


def _view(data: Any, recorded_at: Any) -> ConfigurationView | None:
    """The kept view; None where it has another shape (a key missing, a value of another type,
    no JSON object), as one another version of the worker kept: it counts as none."""
    try:
        return ConfigurationView(
            host=_get(data, "host", _TEXT),
            version=_get(data, "version", _TEXT),
            config_file=_get(data, "config_file", _TEXT_OR_NONE),
            # Kept by a worker before the time zone: it counted in UTC.
            time_zone=_get(data, "time_zone", _TEXT_OR_NONE) if "time_zone" in data else None,
            recorded_at=recorded_at,
            settings=tuple(_setting(item) for item in _get(data, "settings", (list,))),
        )
    except _OtherShapeError:
        return None


def _setting(item: Any) -> Setting:
    return Setting(
        name=_get(item, "name", _TEXT),
        key=_get(item, "key", _TEXT),
        section=_get(item, "section", _TEXT_OR_NONE),
        role=_choice(item, "role", _ROLES),
        secret=_get(item, "secret", (bool,)),
        default=_get(item, "default", _TEXT_OR_NONE),
        current=SettingValue(
            value=_get(item, "value", _TEXT_OR_NONE),
            is_set=_get(item, "is_set", (bool,)),
            source=_choice(item, "source", _SOURCES),
            secret_file=_get(item, "secret_file", _TEXT_OR_NONE),
        ),
    )


def _get(data: Any, key: str, types: tuple[type, ...]) -> Any:
    """`data[key]`, which must be one of `types`; _OtherShapeError otherwise."""
    if not isinstance(data, dict) or key not in data or not isinstance(data[key], types):
        raise _OtherShapeError(key)
    return data[key]


def _choice(data: Any, key: str, choices: frozenset[str]) -> Any:
    value = _get(data, key, _TEXT)
    if value not in choices:
        raise _OtherShapeError(key)
    return value
