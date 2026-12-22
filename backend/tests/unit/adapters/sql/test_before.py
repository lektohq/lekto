"""`_before` of `tests/sql_suite.py` gives every table the columns it had before a revision, as
the migrations make them."""

from itertools import pairwise

import sqlalchemy as sa
from alembic.script import ScriptDirectory

from lekto.adapters.outbound.sql import Database, migrate
from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.migrations import alembic_config
from tests.sql_suite import _ADDED, _GONE, _before


def _columns(connection: sa.Connection) -> dict[str, set[str]]:
    """The columns of each table there is, by its name."""
    found = sa.inspect(connection).get_multi_columns()
    return {name: {column["name"] for column in columns} for (_, name), columns in found.items()}


async def test_a_table_before_a_revision_has_the_columns_the_migrations_gave_it(
    empty_database: Database,
) -> None:
    """Every table of today that was there, before every revision of the chain: a column missing
    from `_ADDED` or `_GONE`, or at another revision there, is named with the last revision
    before which it is wrong."""
    script = ScriptDirectory.from_config(alembic_config())
    chain = [revision.revision for revision in script.walk_revisions()][::-1]
    checked: set[str] = set()
    wrong: dict[str, str] = {}
    for before, revision in pairwise(chain):
        await migrate(empty_database, before)
        async with empty_database.reading() as connection:
            real = await connection.run_sync(_columns)
        for name in real.keys() & t.metadata.tables.keys():
            named = set(_before(revision, t.metadata.tables[name]).c.keys())
            for column in named ^ real[name]:
                wrong[f"{name}.{column}"] = revision
        checked.add(revision)
    assert wrong == {}
    assert checked >= {*_ADDED, *_GONE}  # each a revision of the chain
