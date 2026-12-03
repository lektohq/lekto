#!/usr/bin/env bash
# Runs on the host before the devcontainer starts (`initializeCommand`), every time; safe to run
# again. Four repositories sit side by side, independent of each other:
#
#   lekto/                 this one
#   pylekto/               the client           (public)
#   lekto-homeassistant/   the integration      (public)
#   lekto-knowledge/       the knowledge vault  (private: cloned with the host's Git credentials)
#
# It clones what is missing, moves a vault still checked out inside this repository
# (lekto/.knowledge, as before 03.12.2026) next to it once, and links `.knowledge` in each of the
# three projects to the vault (`../lekto-knowledge`, relative: it holds on the host and in the
# container, where compose.yml mounts all four below /workspaces). Nothing of it is committed: the
# link is ignored by lekto's .gitignore and by the siblings' .git/info/exclude. An existing
# checkout is never touched; what cannot be cloned is reported and left out.
set -euo pipefail

parent=$(cd "$(dirname "$0")/../.." && pwd)
here=$(cd "$(dirname "$0")/.." && pwd)
vault=$parent/lekto-knowledge

clone() { # clone NAME: lektohq/NAME next to this repository, unless it is there
  local target=$parent/$1
  [ -e "$target" ] && return 0
  echo "cloning lektohq/$1 into $target"
  git clone --quiet "https://github.com/lektohq/$1.git" "$target" ||
    echo "could not clone lektohq/$1; the container starts without it" >&2
}

# The vault: moved out of this repository once, else cloned.
if [ -d "$here/.knowledge" ] && [ ! -L "$here/.knowledge" ]; then
  if [ -e "$vault" ]; then
    echo "both $here/.knowledge and $vault exist; leaving both as they are" >&2
  else
    echo "moving the vault from $here/.knowledge to $vault"
    mv "$here/.knowledge" "$vault"
  fi
fi
for name in pylekto lekto-homeassistant lekto-knowledge; do
  clone "$name"
done

# `.knowledge` in each project: a link to the vault, ignored where the project does not say so.
[ -d "$vault" ] || exit 0
for project in "$here" "$parent/pylekto" "$parent/lekto-homeassistant"; do
  [ -d "$project/.git" ] || continue
  link=$project/.knowledge
  if [ ! -e "$link" ] && [ ! -L "$link" ]; then
    ln -s ../lekto-knowledge "$link"
  fi
  if [ "$project" != "$here" ]; then
    exclude=$project/.git/info/exclude
    mkdir -p "$(dirname "$exclude")"
    grep -qx '/.knowledge' "$exclude" 2>/dev/null || echo '/.knowledge' >>"$exclude"
  fi
done
