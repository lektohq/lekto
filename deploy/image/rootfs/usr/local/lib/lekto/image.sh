# What the scripts of the image share: `. /usr/local/lib/lekto/image.sh`.
# shellcheck shell=sh

# The settings the scripts go by, as Lekto reads them: `NAME=value` lines init-lekto writes.
SETTINGS=/run/lekto/image.env
# svc-worker writes it once the worker proper starts; the healthcheck reads it.
# shellcheck disable=SC2034
WORKER_READY=/run/lekto-worker-ready

# setting NAME: the value of a setting; fails before init-lekto has written them.
setting() { sed -n "s/^$1=//p" "$SETTINGS"; }

# runs_api ROLE, runs_worker ROLE: whether a container with this LEKTO_ROLE runs the service.
runs_api() { case "$1" in all | api) ;; *) return 1 ;; esac; }
runs_worker() { case "$1" in all | worker) ;; *) return 1 ;; esac; }
