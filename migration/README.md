# lekto migration

The command-line client `lekto-migration` that takes a Paperless-ngx archive over into Lekto:
what it does, how to run it with its image and how the migration plan works is on
[docs.lekto.dev](https://docs.lekto.dev/migration/) ([docs/migration/](../docs/migration/)).

It reads Paperless through its REST API and writes into Lekto through the Lekto API with
[pylekto](https://github.com/lektohq/pylekto), with an admin's API token. It uses no back doors,
so a complete migration also proves the API is complete. It is a uv project of its own
(`lekto_migration`, Python 3.14 or newer; dependencies `pylekto`, `httpx2` and `ruamel.yaml`),
not part of the Lekto image; `Dockerfile` builds its image `lekto-migration`.

The client speaks the APIs of its pylekto (`pylekto.APIS`) and compares them with the
`api_version` of `GET /auth/me` before it reads or writes anything; a request the connected Lekto
does not take yet stops the command before it is sent. Each Lekto release brings the client of
its own API: the pylekto that speaks it is released first ([deploy/README.md](../deploy/README.md#releases)).

## From source

```sh
cd migration && uv sync
export LEKTO_MIGRATION_PAPERLESS_URL=http://paperless:8000
export LEKTO_MIGRATION_PAPERLESS_TOKEN=...     # or ..._TOKEN_FILE=/path
export LEKTO_MIGRATION_LEKTO_URL=http://lekto:8000
export LEKTO_MIGRATION_LEKTO_TOKEN=...         # an admin's API token, preset read_write

uv run lekto-migration plan       # then check, prepare, run
```

In the devcontainer, `--env-file ../.devcontainer/dev.local.env` (before or after the command)
takes the `LEKTO_MIGRATION_*` settings of the development instance from that file of
`KEY=value` lines instead of the environment.

## Checks

```sh
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

The tests run the client against stand-ins for both APIs (`lekto_migration/fake_paperless.py`,
`tests/fake_lekto.py`). The tests against the real API (in memory) are in the backend:
`backend/tests/unit/adapters/rest/test_migration_flow.py`.
