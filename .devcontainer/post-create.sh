#!/usr/bin/env bash
# After the devcontainer is created: the environments of the backend, the migration client and
# the web UI, and of the repositories next to Lekto that siblings.sh cloned (each uv project in
# an environment of its own, .devcontainer/uv). A sibling that is missing or fails to sync is
# reported and skipped: Lekto's own setup does not wait for it.
set -euo pipefail

uv sync --project backend
uv sync --project migration
(cd web && pnpm install)
for name in pylekto lekto-homeassistant; do
  if [ -f "/workspaces/$name/pyproject.toml" ]; then
    (cd "/workspaces/$name" && uv sync) || echo "could not set up $name" >&2
  else
    echo "$name is not checked out (siblings.sh tries to clone it again at the next start)" >&2
  fi
done
