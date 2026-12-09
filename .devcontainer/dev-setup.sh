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
import yaml

db = yaml.safe_load(Path(os.environ["DEV_CONFIG_FILE"]).read_text(encoding="utf-8"))["db"]


async def main() -> None:
    name = db["name"]
    connection = await asyncpg.connect(
        host=db["host"],
        port=int(db.get("port", 5432)),
        user=db["user"],
        password=str(db["password"]),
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


asyncio.run(main())
PY
echo "Done. Next: the task 'Lekto: Start'."
