#!/usr/bin/env bash
# Entrypoint of the dev container (compose.yml): vscode joins the group of the host's Docker
# socket, whatever its GID, then the container's command runs. The group is the one with the
# socket's GID in the container: root (0, as under OrbStack), any other group that has it, or
# else docker, which takes the GID. At every start, before VS Code starts its server with
# `docker exec`: the server and its terminals have the group. DOCKER_HOST (devcontainer.json)
# names the socket. Without the socket (the CI's job devcontainer) only the command runs.
set -uo pipefail

socket=/var/run/docker-host.sock

join() {
  local gid group
  gid=$(stat -c %g "$socket") || return
  [[ " $(id -G vscode) " == *" $gid "* ]] && return
  group=$(getent group "$gid" | cut -d: -f1)
  if [ -z "$group" ]; then
    group=docker
    sudo groupmod --gid "$gid" "$group" || return
  fi
  sudo usermod --append --groups "$group" vscode
}

if [ -S "$socket" ] && ! join; then
  echo "docker-group.sh: vscode could not join the group of $socket" >&2
fi
exec "$@"
