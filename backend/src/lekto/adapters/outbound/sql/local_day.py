"""The day of a stored moment in a time zone, as the core counts it (`periods.local_day`).

Both databases count with the zone's data of the core, never with their own: SQLite calls a
function of its connections (`add_function`), Postgres takes the moments at which the zone's
offset changes. A Postgres server need not know the zone by its name (`US/Eastern`,
`localtime`), and none counts another day than the core.

Why it is built so: `.knowledge/architecture/lekto-reasons-sql.md`."""

from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Date, DateTime, Integer, Text, bindparam
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.compiler import SQLCompiler
from sqlalchemy.sql.functions import FunctionElement

from lekto.core.domain.periods import local_day

_SQLITE_FUNCTION = "lekto_local_day"
_FIRST, _LAST = datetime(1970, 1, 1, tzinfo=UTC), datetime(2100, 1, 1, tzinfo=UTC)
"""Between these the changes of an offset are known to Postgres; before and after, the first and
the last one hold."""


class LocalDay(FunctionElement[date]):
    """The day of `moment` (a UTC timestamp, `types.UtcDateTime`) in `zone`. Not cached: the zone
    is bound as it compiles."""

    inherit_cache = False
    type = Date()
    name = "local_day"

    def __init__(self, moment: ColumnElement[Any], zone: ZoneInfo) -> None:
        super().__init__(moment)
        self.zone = zone


@compiles(LocalDay, "postgresql")
def _postgres(element: LocalDay, compiler: SQLCompiler, **kw: Any) -> str:
    moments, seconds = offset_changes(element.zone)
    changes = bindparam(None, list(moments), type_=ARRAY(DateTime(timezone=True)))
    offsets = bindparam(None, list(seconds), type_=ARRAY(Integer()))
    moment = compiler.process(element.clauses, **kw)
    # The number of changes up to the moment tells which offset holds; arrays count from 1.
    held = f"width_bucket({moment}, {compiler.process(changes, **kw)}) + 1"
    offset = f"make_interval(secs => ({compiler.process(offsets, **kw)})[{held}])"
    return f"CAST(({moment} AT TIME ZONE 'UTC') + {offset} AS DATE)"


@compiles(LocalDay)
def _sqlite(element: LocalDay, compiler: SQLCompiler, **kw: Any) -> str:
    zone = bindparam(None, element.zone.key, type_=Text())
    moment = compiler.process(element.clauses, **kw)
    return f"{_SQLITE_FUNCTION}({moment}, {compiler.process(zone, **kw)})"


@lru_cache(maxsize=8)
def offset_changes(zone: ZoneInfo) -> tuple[tuple[datetime, ...], tuple[int, ...]]:
    """The moments at which the offset of `zone` from UTC changes, and the offsets in seconds:
    the one before the first, then the one from each on."""

    def offset(at: datetime) -> int:
        shift = at.astimezone(zone).utcoffset()
        assert shift is not None  # an aware moment has one
        return int(shift.total_seconds())

    moments: list[datetime] = []
    offsets = [offset(_FIRST)]
    day = _FIRST
    while day < _LAST:
        next_day = day + timedelta(days=1)
        if offset(next_day) != offsets[-1]:
            before, after = day, next_day  # the change lies between: halve to the second
            while after - before > timedelta(seconds=1):
                middle = before + timedelta(seconds=(after - before) // timedelta(seconds=2))
                if offset(middle) == offsets[-1]:
                    before = middle
                else:
                    after = middle
            moments.append(after)
            offsets.append(offset(next_day))
        day = next_day
    return tuple(moments), tuple(offsets)


def add_function(dbapi_connection: Any) -> None:
    """Give a connection to SQLite the function `LocalDay` calls there."""
    dbapi_connection.create_function(_SQLITE_FUNCTION, 2, _day_of, deterministic=True)


def _day_of(moment: str, zone: str) -> str:
    """`moment` as SQLite stores it: UTC without offset."""
    at = datetime.fromisoformat(moment).replace(tzinfo=UTC)
    return local_day(at, ZoneInfo(zone)).isoformat()
