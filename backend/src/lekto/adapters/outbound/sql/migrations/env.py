"""Alembic environment. Migrations run through `lekto.adapters.outbound.sql.migrate`, which
passes an open connection; there is no URL or ini file. On SQLite no revision runs with foreign
keys on: some build tables anew, and dropping the old table takes the rows that refer to it."""

from alembic import context

from lekto.adapters.outbound.sql.tables import metadata

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("run migrations with lekto.adapters.outbound.sql.migrate")

context.configure(
    connection=connection,
    target_metadata=metadata,
    render_as_batch=connection.dialect.name == "sqlite",
    compare_type=True,
)
with context.begin_transaction():
    if (
        connection.dialect.name == "sqlite"
        and connection.exec_driver_sql("PRAGMA foreign_keys").scalar()
    ):
        raise RuntimeError(
            "migrations build tables anew on SQLite: run them with foreign keys off "
            "(as lekto.adapters.outbound.sql.migrate does), or the rows that refer to them go too"
        )
    context.run_migrations()
