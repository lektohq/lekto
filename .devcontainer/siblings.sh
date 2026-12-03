#!/usr/bin/env bash
# Runs on the host before the devcontainer starts (`initializeCommand`): clones the repositories
# that belong to Lekto next to this one, if they are not there yet, so that the container mounts
# them at /workspaces/<name> (compose.yml). They stay repositories of their own, with their own
# pull requests; an existing checkout is never touched. Public: no credentials needed.
set -euo pipefail

parent=$(cd "$(dirname "$0")/../.." && pwd)
for name in pylekto lekto-homeassistant; do
  if [ -e "$parent/$name" ]; then
    continue
  fi
  echo "cloning lektohq/$name into $parent/$name"
  git clone --quiet "https://github.com/lektohq/$name.git" "$parent/$name" ||
    echo "could not clone lektohq/$name; the container starts without it" >&2
done
