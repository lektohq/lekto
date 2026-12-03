#!/usr/bin/env bash
# After the devcontainer is created: the environments of the backend, the migration client and
# the web UI, and of each uv project among the repositories that compose.yml mounts beside Lekto
# (siblings.sh clones them; each uv project in an environment of its own, .devcontainer/uv). A
# sibling that is missing or fails to sync is reported and skipped: Lekto's own setup does not
# wait for it.
set -euo pipefail

uv sync --project backend
uv sync --project migration
(cd web && pnpm install)
for project in /workspaces/*/; do
  project=${project%/}
  name=${project##*/}
  [ "$project" -ef . ] && continue # Lekto itself
  if [ ! -e "$project/.git" ]; then
    echo "$name is not checked out (siblings.sh tries to clone it again at the next start)" >&2
  elif [ -f "$project/pyproject.toml" ]; then
    (cd "$project" && uv sync) || echo "could not set up $name" >&2
  fi
done
