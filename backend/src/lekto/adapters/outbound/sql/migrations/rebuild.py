"""A table built anew, for revisions that change what SQLite cannot change in place (a key, a
constraint, whether a column may be NULL).

A revision that uses this module relies on what it does as it stands; it grows by new functions
and keeps what each does (`migrations/__init__.py`: revisions keep their own copies). The rows
that refer to the table stay, as `env.py` runs no revision on SQLite with foreign keys on.
"""

from collections.abc import Callable, Mapping

from alembic import op


def rebuild(table: str, create: Callable[[], None], select: Mapping[str, str]) -> None:
    """Build `table` anew on SQLite and keep its rows: copy them aside, drop the table (its
    indexes go with it), have `create` make the table and its indexes under the same name, and
    write the rows back.

    `select` gives each column to fill the SQL expression over the old row it takes: the name of
    the old column, or for example `coalesce(name, '')`. Raises unless every row is back."""
    connection = op.get_bind()
    aside = f"_{table}_aside"
    count = connection.exec_driver_sql(f'SELECT count(*) FROM "{table}"').scalar_one()
    connection.exec_driver_sql(f'CREATE TEMP TABLE "{aside}" AS SELECT * FROM "{table}"')
    op.drop_table(table)
    create()
    columns = ", ".join(f'"{column}"' for column in select)
    connection.exec_driver_sql(
        f'INSERT INTO "{table}" ({columns}) SELECT {", ".join(select.values())} FROM "{aside}"'
    )
    connection.exec_driver_sql(f'DROP TABLE "{aside}"')
    copied = connection.exec_driver_sql(f'SELECT count(*) FROM "{table}"').scalar_one()
    if copied != count:
        raise RuntimeError(f"{table} was built anew with {copied} of its {count} rows")
