#!/usr/bin/env bash
# Prepare the development instance in the devcontainer, once; safe to run again:
#   - .devcontainer/dev.local.yaml from dev.local.example.yaml, with a fresh secret_key
#   - the database lekto_dev (the bucket lekto-dev is created by garage-init at every start,
#     the search index by Lekto itself)
# Run from the repository root (the VS Code task "Lekto: Set up dev instance" does).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
config_file=$here/dev.local.yaml

if [ -e "$config_file" ]; then
  echo "dev.local.yaml exists; keeping it"
else
  key=$(openssl rand -base64 32)
  sed "s|^secret_key: \"\"$|secret_key: \"$key\"|" "$here/dev.local.example.yaml" >"$config_file"
  chmod 600 "$config_file"
  echo "dev.local.yaml written with a new secret_key; fill in admin, the Open WebUI address and its API keys"
fi

cd "$here/../backend"
DEV_CONFIG_FILE=$config_file uv run python - <<'PY'
import asyncio
import os
from pathlib import Path

import asyncpg

from lekto.composition.env_file import apply_env_file
from lekto.composition.settings import load_settings

# The instance's settings as Lekto reads them: the file alone, as with the tasks' `--env-file
# /dev/null` (the container's LEKTO_ variables are the tests'). Read as the worker: the API asks
# for the built web UI, which a new checkout has not yet.
apply_env_file(Path(os.devnull))
os.environ["LEKTO_CONFIG_FILE"] = os.environ["DEV_CONFIG_FILE"]
os.environ["LEKTO_ROLE"] = "worker"
settings = load_settings()


async def main() -> None:
    name = settings.db_name
    assert settings.db_password is not None  # the settings ask for it with Postgres
    connection = await asyncpg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        database="postgres",
    )
    try:
        exists = await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if exists:
            print(f"database {name} exists")
        else:
            await connection.execute(f'CREATE DATABASE "{name}"')
            print(f"database {name} created")
    finally:
        await connection.close()


if settings.db_type == "postgres":
    asyncio.run(main())
else:
    print("the database is SQLite; Lekto creates its file")
PY
echo "Done. Next: the task 'Lekto: Start'."
