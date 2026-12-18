#!/usr/bin/env bash
# Runs on the host before the devcontainer starts (`initializeCommand`), every time; safe to run
# again. Five repositories sit side by side, independent of each other:
#
#   lekto/                 this one
#   pylekto/               the client           (public)
#   lekto-homeassistant/   the integration      (public)
#   lekto-presets/         the presets          (public)
#   lekto-knowledge/       the knowledge vault  (private: cloned with the host's Git credentials)
#
# It clones what is missing, moves a vault still checked out inside this repository
# (lekto/.knowledge, its old place) next to it once, and links `.knowledge` in each of the
# four projects to the vault (`../lekto-knowledge`, relative; compose.yml mounts all five below
# /workspaces). Nothing of it is committed: the
# link is ignored by lekto's .gitignore and by the siblings' .git/info/exclude. An existing
# checkout is never touched; what cannot be cloned is reported and left out, and tried again at
# the next start: Compose's bind mount leaves an empty directory where a clone failed, which
# counts as missing (anything else in the way is reported and left as it is).
#
# Why it is built so: `.knowledge/architecture/lekto-reasons-devcontainer.md`.
set -euo pipefail

parent=$(cd "$(dirname "$0")/../.." && pwd)
here=$(cd "$(dirname "$0")/.." && pwd)
# The repositories beside Lekto, the vault among them. compose.yml mounts each,
# lekto.code-workspace and .claude/settings.json name each (test_siblings.py compares them);
# post-create.sh and the uv wrapper take what is mounted.
siblings=(pylekto lekto-homeassistant lekto-presets lekto-knowledge)
vault=$parent/lekto-knowledge

checked_out() { [ -e "$1/.git" ]; } # checked_out DIR: a Git checkout (or worktree) is there

free() { # free DIR: nothing at DIR, or an empty directory there, which is removed
  if [ -d "$1" ] && [ ! -L "$1" ]; then
    rmdir "$1" 2>/dev/null
  else
    [ ! -e "$1" ] && [ ! -L "$1" ]
  fi
}

clone() { # clone NAME: lektohq/NAME next to this repository, unless it is checked out there
  local target=$parent/$1
  checked_out "$target" && return 0
  if ! free "$target"; then
    echo "$target is no Git checkout and not empty; leaving it as it is" >&2
    return 0
  fi
  echo "cloning lektohq/$1 into $target"
  # No prompt for credentials.
  GIT_TERMINAL_PROMPT=0 git clone --quiet "https://github.com/lektohq/$1.git" "$target" ||
    echo "could not clone lektohq/$1; the container starts without it" >&2
}

# The vault: moved out of this repository once, else cloned.
if [ -d "$here/.knowledge" ] && [ ! -L "$here/.knowledge" ]; then
  if checked_out "$vault" || ! free "$vault"; then
    echo "both $here/.knowledge and $vault exist; leaving both as they are" >&2
  else
    echo "moving the vault from $here/.knowledge to $vault"
    mv "$here/.knowledge" "$vault"
  fi
fi
for name in "${siblings[@]}"; do
  clone "$name"
done

# `.knowledge` in each project: a link to the vault, ignored where the project does not say so.
checked_out "$vault" || exit 0
for project in "$here" "${siblings[@]/#/$parent/}"; do
  [ "$project" != "$vault" ] && [ -d "$project/.git" ] || continue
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
