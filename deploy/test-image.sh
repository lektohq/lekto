#!/usr/bin/env bash
# Test a built Lekto image with the docker CLI only (CI and local):
#
#   docker build --target runtime -t lekto:local .
#   deploy/test-image.sh lekto:local
#
# Starts the image with SQLite and the filesystem and checks: no setuid program and nothing of
# Lekto writable for others, configuration from secret files, migration, health, the user of the
# Lekto processes (PUID/PGID, never root), the web UI below
# /ui (files, page fallback, cache headers, the API's paths untouched), LEKTO_ROLE, a PDF
# through OCR and parsing up to its lane (no language model: classification is uncertain, so
# the lane is yellow), a mail set as PDF (WeasyPrint) and parsed, the secrets nowhere in the
# container's configuration, the modes of what Lekto writes to /data, a `docker stop` in the
# middle of the processing (the document goes on after the start and ends as if never stopped),
# health `degraded` without the search, an older time zone name in TZ (the container starts and
# the rules by date name the zone), a configuration file (read as PUID:PGID, its port and a
# secret's file, where each setting comes from), invalid configuration (also an earlier name, a
# file Lekto cannot read, the role in the file), a clean `docker stop` and no anonymous volume
# left behind. The containers start side by side early on, their waits (migration, health)
# overlapping; the checks follow one after another. Needs docker, curl and python3 on the host;
# takes one to two minutes. No language model, no other service.
#
# Why it is built so: `.knowledge/architecture/lekto-reasons-image.md`.
set -euo pipefail

image=${1:?usage: test-image.sh IMAGE}
here=$(cd "$(dirname "$0")" && pwd)
sample=$here/../backend/tests/samples/text.pdf
scan=$here/../backend/tests/samples/scan.pdf
mail=$here/../backend/tests/samples/mail.eml
prefix=lekto-test-$$
work=$(mktemp -d)
chmod 755 "$work"
uid=1234
gid=4321
failures=0

# The anonymous volumes of the run's own containers (the image declares `VOLUME /data`), noted
# before a container goes: the run fails if one of them is still there at the end.
own_volumes=$work/own-volumes
: >"$own_volumes"
note_volumes() { # note_volumes CONTAINER...
  docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}}{{"\n"}}{{end}}{{end}}' \
    "$@" 2>/dev/null | grep -E '^[0-9a-f]{64}$' >>"$own_volumes" || true
}

# The containers of the run with their anonymous volumes, and its named volumes.
remove_all() {
  local containers
  containers=$(docker ps -aq --filter "name=^${prefix}-")
  if [ -n "$containers" ]; then
    # shellcheck disable=SC2086
    note_volumes $containers
    # shellcheck disable=SC2086
    docker rm -fv $containers >/dev/null 2>&1 || true
  fi
  docker volume rm $(docker volume ls -q --filter "name=^${prefix}-") >/dev/null 2>&1 || true
}
cleanup() {
  remove_all
  rm -rf "$work"
}
trap cleanup EXIT

step() { printf '\n== %s\n' "$*"; }
ok() { printf '   ok: %s\n' "$*"; }
fail() {
  printf '   FAILED: %s\n' "$*" >&2
  failures=$((failures + 1))
}
check() { # check DESCRIPTION COMMAND...
  local description=$1
  shift
  if "$@" >/dev/null 2>&1; then ok "$description"; else fail "$description"; fi
}
die() {
  printf '\nFATAL: %s\n' "$*" >&2
  exit 1
}

# Secrets as files, like Docker secrets: generated here, never part of the repository.
openssl rand -base64 32 >"$work/secret_key"
openssl rand -hex 16 >"$work/admin_password"
chmod 644 "$work"/secret_key "$work"/admin_password

# start NAME [ENV=VALUE...]: a container with SQLite on its own volume (VOLUME=name to share one).
start() {
  local name=$prefix-$1 volume=${VOLUME:-$prefix-$1}
  shift
  local args=()
  for variable in "$@"; do args+=(-e "$variable"); done
  docker run -d --name "$name" \
    -e PUID=$uid -e PGID=$gid \
    -e LEKTO_SECRET_KEY_FILE=/run/secrets/secret_key \
    -e LEKTO_ADMIN_USERNAME=admin -e LEKTO_ADMIN_PASSWORD_FILE=/run/secrets/admin_password \
    -e LEKTO_SESSION_COOKIE_SECURE=false \
    -v "$work/secret_key:/run/secrets/secret_key:ro" \
    -v "$work/admin_password:/run/secrets/admin_password:ro" \
    -v "$volume:/data" \
    -p 127.0.0.1::8000 \
    ${args[@]+"${args[@]}"} "$image" >/dev/null
}

status() { docker inspect --format '{{.State.Health.Status}}' "$prefix-$1"; }

wait_for() { # wait_for SECONDS DESCRIPTION COMMAND...
  local seconds=$1 description=$2
  shift 2
  for _ in $(seq "$seconds"); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  fail "$description (waited ${seconds}s)"
  return 1
}

healthy() { [ "$(status "$1")" = healthy ]; }
# orderly_stop NAME SECONDS STATE: `docker stop` ends the container within SECONDS (in STATE,
# such as "while processing") with exit code 0, not 137: nothing had to be killed.
orderly_stop() {
  local name=$prefix-$1 started=$SECONDS elapsed
  docker stop "$name" >/dev/null
  elapsed=$((SECONDS - started))
  check "exit code 0 (not 137)" test "$(docker inspect --format '{{.State.ExitCode}}' "$name")" -eq 0
  check "stopped in ${elapsed}s (under $2 s $3)" test "$elapsed" -lt "$2"
}
exited() { [ "$(docker inspect --format '{{.State.Status}}' "$prefix-$1")" = exited ]; }
logs() { docker logs "$prefix-$1" 2>&1; }
origin() { echo "http://$(docker port "$prefix-$1" 8000/tcp | head -1)"; }
url() { echo "$(origin "$1")/api/v1"; }
# header NAME URL: the value of a response header (HEAD request), without the line end.
header() { curl -fsSI "$2" | tr -d '\r' | awk -v name="$1" 'tolower($1) == tolower(name) ":" { $1 = ""; sub(/^ /, ""); print }'; }

# Uid:gid and command line of every process whose command line contains $2; fails, printing
# nothing, when `docker exec` does.
processes() { # processes NAME PATTERN
  local found
  found=$(docker exec "$prefix-$1" sh -c '
    for p in /proc/[0-9]*; do
      cmd=$(tr "\0" " " <"$p/cmdline" 2>/dev/null) || continue
      case "$cmd" in *"$1"*) echo "$(awk "/^Uid/ {print \$2}" "$p/status"):$(awk "/^Gid/ {print \$2}" "$p/status") $cmd" ;; esac
    done' sh "$2") || return 1
  grep -aE '^[0-9]+:[0-9]+ ' <<<"$found" | grep -av 'sh -c' || true
}
count() { # count NAME PATTERN: how many processes; nothing when `docker exec` fails
  local found
  found=$(processes "$@") || return 1
  if [ -z "$found" ]; then echo 0; else wc -l <<<"$found" | tr -d ' '; fi
}
# none DESCRIPTION NAME FIND-ARGUMENTS...: `find` in the container runs and finds nothing.
none() {
  local description=$1 name=$prefix-$2 found
  shift 2
  if found=$(docker exec "$name" find "$@" 2>&1) && [ -z "$found" ]; then
    ok "$description"
  else
    fail "$description: ${found:-docker exec failed}"
  fi
}

step "image: no secret in the build"
if docker image inspect --format '{{json .Config.Env}}' "$image" | grep -Eqi 'secret|password|token'; then
  fail "the image environment contains a secret-looking variable"
else
  ok "the image environment has no secret"
fi
check "the image runs s6-overlay as PID 1" \
  test "$(docker image inspect --format '{{json .Config.Entrypoint}}' "$image")" = '["/init"]'
# What the image holds, without starting it; `end` tells an empty finding from a failed run.
# Through `-d`, `wait` and `logs`, not `docker run --rm` alone; named with the prefix, and removed
# with its anonymous volume (the image declares `VOLUME /data`).
inside() {
  local name=$prefix-inside
  docker run -d --name "$name" --entrypoint sh "$image" -c "$1; echo end" >/dev/null
  docker wait "$name" >/dev/null
  docker logs "$name" 2>/dev/null
  note_volumes "$name"
  docker rm -v "$name" >/dev/null
}
check "no setuid or setgid program but s6-overlay-suexec" \
  test "$(inside 'find / -xdev -perm /6000 -type f ! -name s6-overlay-suexec')" = end
check "nothing of Lekto is writable for others" \
  test "$(inside 'find /opt/lekto ! -type l -perm /022')" = end

# Every container whose checks follow starts now; each one migrates or fails on its own.
start all
# Written as a person might: the image goes by the settings as Lekto reads them.
start api "LEKTO_ROLE= API " "LEKTO_API_PORT= 8000"
start waiter LEKTO_ROLE=worker
VOLUME=$prefix-shared start worker LEKTO_ROLE=worker
# A search index nobody answers for: the API works without it, its health says `degraded`.
start degraded LEKTO_ROLE=api LEKTO_MEILISEARCH_URL=http://127.0.0.1:9 LEKTO_MEILISEARCH_TIMEOUT=2
# An older name of a time zone (Debian keeps it in tzdata-legacy): the container starts with it.
start zone TZ=US/Eastern
# invalid NAME DOCKER-RUN-ARGUMENTS...: a container whose configuration is refused.
invalid() {
  local name=$prefix-$1
  shift
  docker run -d --name "$name" "$@" "$image" >/dev/null
}
secret=(-e LEKTO_SECRET_KEY_FILE=/run/secrets/secret_key -v "$work/secret_key:/run/secrets/secret_key:ro")
invalid nokey -e PUID=$uid -e PGID=$gid
invalid root -e PUID=0 "${secret[@]}"
# Valid but for the path: init-lekto runs Lekto's own check of the settings before its guard of
# the folders.
valid=("${secret[@]}" -e LEKTO_SESSION_COOKIE_SECURE=false)
invalid path -e LEKTO_DB_SQLITE_PATH=/lekto.db "${valid[@]}"
invalid dots -e LEKTO_STORAGE_PATH=/data/../etc/objects "${valid[@]}"
invalid system -e LEKTO_STORAGE_PATH=/command/objects "${valid[@]}"
invalid role -e LEKTO_ROLE=proxy "${secret[@]}"

step "role worker: waits for the schema, starts when the API container has migrated"
wait_for 180 "a worker waits for the schema" bash -c "docker logs $prefix-waiter 2>&1 | grep -q 'waiting for the database schema'" || true
orderly_stop waiter 20 "while it waits for the schema"
wait_for 180 "the worker waits for the schema" bash -c "docker logs $prefix-worker 2>&1 | grep -q 'waiting for the database schema'" || true
check "no migration by the worker" test "$(logs worker | grep -c 'database migrated')" -eq 0
check "not healthy yet" bash -c "[ \"\$(docker inspect --format '{{.State.Health.Status}}' $prefix-worker)\" != healthy ]"
# Its health is checked after the other roles.
VOLUME=$prefix-shared start migrator LEKTO_ROLE=api

# The containers with a configuration file start after the workers' wait for the schema; their
# checks follow with the others. The files are on a volume of their own as root wrote them,
# mounted read-only: unreadable.yaml for root alone, the others for PUID:PGID alone.
mkdir "$work/config"
printf 'api:\n  port: 8001\nsecret_key_file: /run/secrets/secret_key\n' >"$work/config/lekto.yaml"
cp "$work/config/lekto.yaml" "$work/config/unreadable.yaml"
printf 'cookie_secure: false\n' >"$work/config/renamed.yaml"
printf 'role: api\n' >"$work/config/role.yaml"
docker run -d --name "$prefix-config" -v "$work/config:/source:ro" -v "$prefix-config:/config" \
  --entrypoint sh "$image" -c "cp /source/*.yaml /config/ && chmod 600 /config/*.yaml &&
    chown $uid:$gid /config/lekto.yaml /config/renamed.yaml /config/role.yaml" >/dev/null
[ "$(docker wait "$prefix-config")" = 0 ] || die "the configuration files could not be written"
note_volumes "$prefix-config"
docker rm -v "$prefix-config" >/dev/null
config=(-v "$prefix-config:/config:ro")

# The configuration file gives the API's port and the secret key's file; the role is the default.
docker run -d --name "$prefix-file" \
  -e PUID=$uid -e PGID=$gid -e LEKTO_CONFIG_FILE=/config/lekto.yaml \
  -e LEKTO_ADMIN_USERNAME=admin -e LEKTO_ADMIN_PASSWORD_FILE=/run/secrets/admin_password \
  -e LEKTO_SESSION_COOKIE_SECURE=false \
  -v "$work/secret_key:/run/secrets/secret_key:ro" \
  -v "$work/admin_password:/run/secrets/admin_password:ro" \
  -v "$prefix-file:/data" "${config[@]}" -p 127.0.0.1::8001 "$image" >/dev/null
# Valid but for the file or the name: an earlier name of LEKTO_SESSION_COOKIE_SECURE, as a
# variable (in lower case: Lekto reads any case) and as a key of the file; a file PUID:PGID
# cannot read; the role in the file.
invalid renamed -e lekto_cookie_secure=false "${secret[@]}"
invalid renamed-file -e PUID=$uid -e PGID=$gid -e LEKTO_CONFIG_FILE=/config/renamed.yaml \
  "${config[@]}" "${secret[@]}"
invalid unreadable -e PUID=$uid -e PGID=$gid -e LEKTO_CONFIG_FILE=/config/unreadable.yaml \
  "${config[@]}" "${valid[@]}"
invalid role-file -e PUID=$uid -e PGID=$gid -e LEKTO_CONFIG_FILE=/config/role.yaml \
  "${config[@]}" "${valid[@]}"

step "role all: SQLite, configuration from secret files, PUID=$uid PGID=$gid"
wait_for 180 "the container becomes healthy" healthy all || {
  logs all
  die "the container did not become healthy"
}
ok "healthy"
check "init-migrations migrated the schema" grep -q 'database migrated' <(logs all)
check "the API answers /health with ok" \
  bash -c "curl -fsS $(url all)/health | grep -q '\"status\":\"ok\"'"
check "API and worker run (two processes)" test "$(count all venv/bin/lekto)" -eq 2
# The uid:gid of the Lekto processes, each once; nothing when `docker exec` fails.
ids=$(processes all venv/bin/lekto | cut -d ' ' -f 1 | sort -u) || ids=
check "every Lekto process runs as $uid:$gid" test "$ids" = "$uid:$gid"
check "no Lekto process runs as root" bash -c '[ -n "$1" ] && ! grep -q "^0:" <<<"$1"' _ "$ids"
check "/data belongs to $uid:$gid" \
  docker exec "$prefix-all" sh -c "test \"\$(stat -c %u:%g /data /data/lekto.db /data/objects | sort -u)\" = $uid:$gid"
check "the secret key does not show in the logs" \
  test "$(logs all | grep -cF -f "$work/secret_key")" -eq 0
check "the admin password does not show in the logs" \
  test "$(logs all | grep -cF -f "$work/admin_password")" -eq 0
# A secret from a file stays in the file: not in what Docker keeps of the container, nor in the
# environment s6-overlay hands its services (init-lekto resolves the settings, it must not
# write them there).
inspected=$(docker inspect "$prefix-all")
environment=$(docker exec "$prefix-all" sh -c 'cat /run/s6/container_environment/*')
check "both name the secret's file" \
  bash -c "grep -q LEKTO_SECRET_KEY_FILE <<<\"\$1\" && grep -q /run/secrets/secret_key <<<\"\$2\"" _ "$inspected" "$environment"
for name in secret_key admin_password; do
  check "the $name is not in \`docker inspect\`" bash -c "! grep -qF -f $work/$name <<<\"\$1\"" _ "$inspected"
  check "the $name is not in /run/s6/container_environment" \
    bash -c "! grep -qF -f $work/$name <<<\"\$1\"" _ "$environment"
done
check "\`lekto-run lekto\` runs the commands of the composition root as the same user" \
  docker exec "$prefix-all" lekto-run lekto check-schema
# As root: `docker exec` without `lekto-run`.
root_stops() { ! out=$(docker exec "$prefix-all" lekto check-schema 2>&1) && grep -q 'lekto-run lekto' <<<"$out"; }
check "\`lekto\` as root warns and stops" root_stops

step "web UI below /ui"
ui=$(origin all)/ui
page=$(curl -fsS "$ui/")
check "/ui/ serves the page" grep -q '<div' <<<"$page"
check "the page carries its content security policy" grep -q 'http-equiv="content-security-policy"' <<<"$page"
check "the page is revalidated (no-cache)" test "$(header cache-control "$ui/")" = no-cache
check "the headers forbid framing" test "$(header content-security-policy "$ui/")" = "frame-ancestors 'none'"
check "the headers forbid type sniffing" test "$(header x-content-type-options "$ui/")" = nosniff
asset=$(grep -oE '/ui/_app/immutable/[^"]+\.js' <<<"$page" | head -1)
if [ -n "$asset" ]; then
  check "hashed files are cached for good ($asset)" \
    test "$(header cache-control "$(origin all)$asset")" = 'public, max-age=31536000, immutable'
else
  fail "the page names no file below /ui/_app/immutable"
fi
check "page paths get the same page" test "$(curl -fsS "$ui/documents")" = "$page"
check "a missing file is 404" test "$(curl -s -o /dev/null -w '%{http_code}' "$ui/missing.js")" = 404
check "the API documentation loads Swagger UI from the web UI" \
  bash -c "curl -fsS $(url all)/docs | grep -q 'src=\"/ui/swagger/swagger-ui-bundle.js\"'"
check "the web UI ships Swagger UI" curl -fsS -o /dev/null "$ui/swagger/swagger-ui-bundle.js"
check "/ leads to /ui/" \
  test "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "$(origin all)/")" = "302 $ui/"
check "/api/v1/health still answers JSON" \
  bash -c "curl -fsS -o /dev/null -w '%{content_type}' $(url all)/health | grep -q '^application/json'"
check "an unknown API path is still a 404 problem" test \
  "$(curl -s -o /dev/null -w '%{http_code} %{content_type}' "$(url all)/does-not-exist")" = \
  "404 application/problem+json"

step "a PDF through OCR and parsing up to its lane"
jar=$work/cookies
token=$(curl -fsS -c "$jar" -H 'Content-Type: application/json' \
  -d "{\"username\": \"admin\", \"password\": \"$(cat "$work/admin_password")\"}" \
  "$(url all)/auth/login" | python3 -c 'import json, sys; print(json.load(sys.stdin)["csrf_token"])')
# upload FILE: the id of the document FILE becomes; `document` and what follows read that one ($id).
upload() {
  curl -fsS -b "$jar" -H "X-CSRF-Token: $token" -F "file=@$1" "$(url all)/documents" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin)["id"])'
}
document() { curl -fsS -b "$jar" "$(url all)/documents/$id"; }
lane() { document | python3 -c 'import json, sys; print(json.load(sys.stdin).get("lane") or "")'; }
has_lane() { [ -n "$(lane)" ]; }
# outcomes: the outcome of every node that has one, as JSON ({"ocr": "ok", …}).
outcomes() { document | python3 -c 'import json, sys; nodes = json.load(sys.stdin)["processing"]["nodes"]; print(json.dumps({n["node"]: n["outcome"] for n in nodes if n["outcome"]}))'; }
# succeeded NODE...: each NODE has the outcome `ok`.
succeeded() { outcomes | python3 -c 'import json, sys; outcomes = json.load(sys.stdin); sys.exit(0 if all(outcomes.get(node) == "ok" for node in sys.argv[1:]) else 1)' "$@"; }
id=$(upload "$sample")
if wait_for 300 "the document reaches a lane" has_lane; then
  echo "   lane: $(lane), outcomes: $(outcomes)"
  check "lane yellow (no language model: classification is uncertain)" test "$(lane)" = yellow
  check "OCR and parsing succeeded" succeeded ocr parse
fi

step "a mail set as PDF and parsed up to its lane"
id=$(upload "$mail")
if wait_for 300 "the mail reaches a lane" has_lane; then
  echo "   lane: $(lane), outcomes: $(outcomes)"
  check "set, its pages drawn and parsed" succeeded ocr pages parse
fi

step "what Lekto wrote to /data"
none "everything in /data belongs to $uid:$gid" all /data ! -user $uid -o ! -group $gid
none "nothing in /data is writable for others" all /data ! -type l -perm /002
none "the originals are files, not executable" all /data/objects -type f -perm /111

step "docker stop in the middle of the processing, the document goes on after the start"
id=$(upload "$scan")
running() { document | python3 -c 'import json, sys; sys.exit(0 if any(n["outcome"] or n.get("started_at") for n in json.load(sys.stdin)["processing"]["nodes"]) else 1)'; }
# finished_after MOMENT: a node of the document finished after MOMENT (as `docker inspect` writes
# it, in nanoseconds; Python reads microseconds).
finished_after() {
  document | python3 -c '
import json, re, sys
from datetime import datetime, timezone
def moment(text):
    text = re.sub(r"\.([0-9]+)", lambda m: "." + (m[1] + "00000")[:6], text.replace("Z", "+00:00"))
    found = datetime.fromisoformat(text)
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)
stop = moment(sys.argv[1])
nodes = json.load(sys.stdin)["processing"]["nodes"]
sys.exit(0 if any(n["finished_at"] and moment(n["finished_at"]) > stop for n in nodes) else 1)' "$1"
}
wait_for 60 "the processing starts" running || true
orderly_stop all 30 "while processing"
docker start "$prefix-all" >/dev/null
# When the container started again: what happens to the document from then on, and what it logs.
restarted=$(docker inspect --format '{{.State.StartedAt}}' "$prefix-all")
wait_for 180 "healthy again" healthy all || logs all
if wait_for 300 "the interrupted document reaches a lane" has_lane; then
  echo "   lane: $(lane), outcomes: $(outcomes)"
  # A node that finished after the start proves the processing was not through at the stop.
  check "stopped in the middle of the processing: a node finished after the start" \
    finished_after "$restarted"
  check "lane yellow after the start (no language model: classification is uncertain)" \
    test "$(lane)" = yellow
  check "OCR and parsing of the interrupted document succeeded" succeeded ocr parse
fi

step "docker stop: orderly, no kill"
orderly_stop all 20 "when idle"
# Only what the container logged since its start.
check "the worker and Uvicorn logged their shutdown" \
  bash -c "docker logs --since $restarted $prefix-all 2>&1 | grep -q 'worker stopped' && docker logs --since $restarted $prefix-all 2>&1 | grep -q 'Finished server process'"

step "role api (written ' API '): no worker"
wait_for 180 "healthy" healthy api || logs api
check "the API runs" test "$(count api 'bin/lekto api')" -eq 1
check "no worker process" test "$(count api 'bin/lekto worker')" -eq 0
check "svc-worker stays down" bash -c "docker exec $prefix-api s6-svstat /run/service/svc-worker | grep -q '^down'"
check "svc-worker is left out of the bundle, never started" \
  bash -c "docker logs $prefix-api 2>&1 | grep -q 'svc-worker is not started with LEKTO_ROLE=api' && ! docker logs $prefix-api 2>&1 | grep -q 'svc-worker: not started'"
check "no s6-ftrigrd error in the log" bash -c "! docker logs $prefix-api 2>&1 | grep -q 's6-ftrigrd'"

step "without the search: health degraded, the container healthy"
wait_for 180 "healthy" healthy degraded || logs degraded
check "/health answers 200 with status degraded" \
  bash -c "curl -fsS $(url degraded)/health | grep -q '\"status\":\"degraded\"'"

step "an older time zone name in TZ: the container starts and the rules by date name the zone"
wait_for 180 "healthy with TZ=US/Eastern" healthy zone || logs zone
reported=$(curl -fsS -c "$work/zone-cookies" -H 'Content-Type: application/json' \
  -d "{\"username\": \"admin\", \"password\": \"$(cat "$work/admin_password")\"}" \
  "$(url zone)/auth/login" >/dev/null && curl -fsS -b "$work/zone-cookies" "$(url zone)/rules/dates" |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["time_zone"])') || reported=
check "GET /rules/dates names the zone TZ gave" test "$reported" = US/Eastern

step "a configuration file, read as $uid:$gid: the API's port and the secret key's file"
wait_for 180 "healthy, the API asked on the port of the file" healthy file || logs file
api=http://$(docker port "$prefix-file" 8001/tcp | head -1)/api/v1
check "the API answers on the port of the file (8001)" \
  bash -c "curl -fsS $api/health | grep -q '\"status\":\"ok\"'"
# setting=source of each setting, as GET /configuration names them for the API.
sources=$(curl -fsS -c "$work/file-cookies" -H 'Content-Type: application/json' \
  -d "{\"username\": \"admin\", \"password\": \"$(cat "$work/admin_password")\"}" \
  "$api/auth/login" >/dev/null && curl -fsS -b "$work/file-cookies" "$api/configuration" |
  python3 -c 'import json, sys; print("\n".join(s["name"] + "=" + s["api"]["source"] for s in json.load(sys.stdin)["settings"]))') ||
  sources=
for expected in api_port=file secret_key=file role=default db_type=default api_host=default \
  session_cookie_secure=environment db_sqlite_path=environment; do
  check "${expected%=*} comes from the ${expected#*=}" grep -qx "$expected" <<<"$sources"
done

step "role worker: the API container has migrated, the worker starts"
wait_for 180 "the worker container becomes healthy" healthy worker || logs worker
check "the worker runs" test "$(count worker 'bin/lekto worker')" -eq 1
check "the worker is ready for the healthcheck" docker exec "$prefix-worker" test -e /run/lekto-worker-ready
check "no API process in the worker container" test "$(count worker 'bin/lekto api')" -eq 0
check "svc-api stays down, left out of the bundle" \
  bash -c "docker exec $prefix-worker s6-svstat /run/service/svc-api | grep -q '^down' && docker logs $prefix-worker 2>&1 | grep -q 'svc-api is not started with LEKTO_ROLE=worker'"

step "invalid configuration stops the container with a reason"
wait_for 60 "the container stops" exited nokey || true
check "exit code is not 0" test "$(docker inspect --format '{{.State.ExitCode}}' "$prefix-nokey")" -ne 0
check "the log names LEKTO_SECRET_KEY" grep -q 'LEKTO_SECRET_KEY is required' <(logs nokey)
wait_for 60 "the container with PUID=0 stops" exited root || true
check "PUID=0 is refused" grep -q 'must not be 0' <(logs root)
wait_for 60 "the container with a database in / stops" exited path || true
check "a database path in the root folder is refused" grep -q 'is the root folder' <(logs path)
wait_for 60 "the container with '..' in a path stops" exited dots || true
check "a path with '..' is refused" grep -q "must not contain" <(logs dots)
check "the refused folder was not made" bash -c "! docker diff $prefix-dots | grep -q '/etc/objects'"
wait_for 60 "the container with a folder of s6-overlay stops" exited system || true
check "a folder of s6-overlay is refused" grep -q "is a system folder" <(logs system)
wait_for 60 "the container with an invalid role stops" exited role || true
check "an invalid LEKTO_ROLE is refused" grep -q 'LEKTO_ROLE' <(logs role)
wait_for 60 "the container with an earlier variable stops" exited renamed || true
check "an earlier variable is refused with its name now" \
  grep -q 'was renamed to LEKTO_SESSION_COOKIE_SECURE' <(logs renamed)
wait_for 60 "the container with an earlier key in its file stops" exited renamed-file || true
check "an earlier key of the file is refused with its name now" \
  grep -q 'cookie_secure was renamed to session_cookie_secure' <(logs renamed-file)
wait_for 60 "the container with a file it cannot read stops" exited unreadable || true
check "a configuration file $uid:$gid cannot read is refused" \
  grep -q '/config/unreadable.yaml: cannot read it' <(logs unreadable)
wait_for 60 "the container with the role in its file stops" exited role-file || true
check "the role in the file is refused" \
  grep -q 'role is set in the environment as LEKTO_ROLE, not in the file' <(logs role-file)

step "the run leaves no anonymous volume behind"
remove_all
left=$(docker volume ls -q | grep -Fx -f "$own_volumes" || true)
if [ -z "$left" ]; then
  ok "no anonymous volume left"
else
  fail "anonymous volumes left: $(tr '\n' ' ' <<<"$left")"
fi

printf '\n'
if [ "$failures" -gt 0 ]; then
  echo "$failures check(s) failed" >&2
  exit 1
fi
echo "All checks passed."
