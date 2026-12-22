"""The helper for revisions that build a table anew on SQLite (`migrations/rebuild.py`), on a
table of its own."""

from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from alembic import op
from alembic.migration import MigrationContext
from alembic.operations import Operations

from lekto.adapters.outbound.sql.migrations.rebuild import rebuild


@pytest.fixture
def connection() -> Iterator[sa.Connection]:
    """A database with three parcels, one of them with a label that refers to it, on which `op`
    works as in a revision."""
    engine = sa.create_engine("sqlite://")
    with engine.connect() as connection:
        for statement in (
            "CREATE TABLE parcels (id INTEGER PRIMARY KEY, name TEXT, any INTEGER NOT NULL)",
            "CREATE INDEX ix_parcels_name ON parcels (name)",
            "CREATE TABLE labels (parcel_id INTEGER REFERENCES parcels (id) ON DELETE CASCADE)",
            "INSERT INTO parcels VALUES (1, 'first', 5), (2, NULL, 6), (3, 'first', 7)",
            "INSERT INTO labels VALUES (1)",
        ):
            connection.exec_driver_sql(statement)
        with Operations.context(MigrationContext.configure(connection)):
            yield connection
    engine.dispose()


def _rows(connection: sa.Connection, query: str) -> list[tuple[object, ...]]:
    return [tuple(row) for row in connection.exec_driver_sql(query)]


def test_a_table_is_built_anew_with_its_rows(connection: sa.Connection) -> None:
    def create() -> None:
        op.create_table(
            "parcels",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.Text(), nullable=False),
            sa.Column("weight", sa.Integer(), nullable=False),
            sa.Column("any", sa.Integer(), nullable=True),
        )
        op.create_index("ix_parcels_name", "parcels", ["name", "weight"])

    rebuild(
        "parcels",
        create,
        {"id": "id", "name": "coalesce(name, 'none')", "weight": '"any" * 2', "any": '"any"'},
    )

    assert _rows(connection, "SELECT id, name, weight, any FROM parcels ORDER BY id") == [
        (1, "first", 10, 5),
        (2, "none", 12, 6),
        (3, "first", 14, 7),
    ]
    inspector = sa.inspect(connection)
    nullable = {column["name"]: column["nullable"] for column in inspector.get_columns("parcels")}
    assert (nullable["name"], nullable["any"]) == (False, True)
    (index,) = inspector.get_indexes("parcels")
    assert (index["name"], index["column_names"]) == ("ix_parcels_name", ["name", "weight"])
    assert _rows(connection, "SELECT parcel_id FROM labels") == [(1,)]
    assert _rows(connection, "PRAGMA foreign_key_check") == []
    assert _rows(connection, "SELECT name FROM sqlite_temp_master") == []  # the copy is gone


def test_a_row_that_does_not_come_back_stops_the_revision(connection: sa.Connection) -> None:
    def create() -> None:
        op.create_table(
            "parcels",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.Text(), unique=True, sqlite_on_conflict_unique="IGNORE"),
        )

    with pytest.raises(RuntimeError, match="parcels was built anew with 2 of its 3 rows"):
        rebuild("parcels", create, {"id": "id", "name": "name"})
