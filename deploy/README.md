# lekto deploy

Lekto ships as a single Docker image. s6-overlay runs as PID 1 and supervises the Lekto
processes inside it:

| Service | Type | Purpose |
| --- | --- | --- |
| `init-lekto` | oneshot | check `PUID`/`PGID`, validate the configuration, prepare the volume |
| `init-migrations` | oneshot | `LEKTO_ROLE` `all`/`api`: migrate the database; `worker`: nothing |
| `svc-api` | longrun | Uvicorn with FastAPI: REST, MCP, SSE, and the web UI below `/ui` |
| `svc-worker` | longrun | waits for the schema (role `worker`), then pipeline jobs, outbox dispatch, webhook delivery |

Outside the Lekto container: Postgres (if used), Garage (if S3 is used), Meilisearch, the
language model, an identity provider. With SQLite and the file system, the database and the files
live on one volume of the Lekto container.

Image: Debian slim, Python 3.14, OCRmyPDF with Tesseract (German, English), s6-overlay 3.2.3.2,
the built web UI in `/opt/lekto/ui` (static files; no Node.js in the image). For `amd64` and
`arm64`. About 1.4 GB (`docker image inspect`; with Docling, before 0.2, it was 4.6 GB). Nothing secret is part of the image.

```sh
docker build --target runtime -t lekto:local .     # in the repository root
deploy/test-image.sh lekto:local                   # a few minutes: starts, migrates, health, user, web UI, roles, stop
```

The `Dockerfile` has the stages `base`, `deps`, `app`, `s6`, `web` (the UI build), `dev` (the
devcontainer) and `runtime` (the production image); `migration/Dockerfile` builds
`lekto-migration`.

Each release publishes the image on ghcr.io (`.github/workflows/release.yml`), for `amd64` and
`arm64`, together with the migration client:

| Image | Content |
| --- | --- |
| `ghcr.io/lektohq/lekto` | Lekto with API and worker (`LEKTO_ROLE`) |
| `ghcr.io/lektohq/lekto-migration` | the migration client from Paperless-ngx ([migration/README.md](../migration/README.md)) |

Up to 0.15.4 they were `ghcr.io/tb1337/lekto` and `ghcr.io/tb1337/lekto-migration`: those stay, but
get no new version since the repository moved to `lektohq/lekto` (12.11.2026).

Tags: every release its version (`0.6.0`); `beta` the newest beta (a version below 1.0, or with a
pre-release such as `1.2.0-beta.1`), `stable` the newest stable release, `latest` the newest stable
release and, while there is none, the newest beta. The image knows its version (`LEKTO_VERSION`,
set from the tag): the API description, the MCP server and the processing log name it. Building
it yourself (above) is for development.

Releases build one after the other, and GitHub keeps only one waiting: a release published while
one builds and another waits replaces the waiting one, which ends as cancelled and leaves its
release without an image. Run the workflow `Release` by hand (Actions, Run workflow) with that
release's tag; an older release built again takes no channel tag from a newer one.

Last, a published release whose image got `latest` tells the homelab its version: the job
`homelab` checks the version (`0.7.0`, `1.2.0-beta.1`, no leading `v`) and starts the homelab's
workflow `lekto-release.yml` on `main` (`workflow_dispatch` with the input `version`). The homelab
then enters the version and deploys it. A release of an older line, a release built again by hand
and a release in a fork send nothing. The job needs two secrets: `HOMELAB_DISPATCH_REPO`, the
homelab repository as `owner/name`, and `HOMELAB_DISPATCH_TOKEN` (fine-grained, only that
repository, Actions: Read and write and nothing else; not Contents: write, which would let it push
code there); a failed call does not mark the release red.

The repository carries the version `0.0.0.dev0`; a release's build takes its version from the
tag. `.github/workflows/site.yml` asks lekto.dev to rebuild (`repository_dispatch`
`lekto-release`, organization secret `LEKTO_DEV_DISPATCH_TOKEN`), and `.github/workflows/docs.yml`
deploys the documentation of the release ([docs-site/README.md](../docs-site/README.md)).

A release whose API changed since the previous one (`API_VERSION`) needs the pylekto of that API
first, so that `lekto-migration` brings the client of its own API: release pylekto from the
`openapi.json` of `main` with the version of the release draft, raise `pylekto==` in `migration/`
and in the backend's dev group, then publish Lekto. `release.yml` warns when the pylekto of
`migration/uv.lock` speaks another API (`.github/scripts/pylekto_api.py`).

The scripts in `.github/scripts` have their tests beside them
(`python3 -m unittest discover -s .github/scripts`). Two of the tests fail on a tag alone: every
action in a workflow is pinned to its commit with the version in a comment
(`uses: actions/checkout@<sha> # v6.1.0`), and the base images of both Dockerfiles stand with tag
and digest (`python:3.15.2-slim-trixie@sha256:…`); Renovate updates both.

## Start an example stack

The Compose examples are in [docker/](../docker/), all with `ghcr.io/lektohq/lekto:latest` and
Meilisearch; the language model is outside unless you add Ollama (see
[Language model](#language-model)). Settings and secrets come from one file `docker/.env`
(template `docker/.env.example`); the examples need Docker Compose 2.24 or newer.

| File | What |
| --- | --- |
| `compose.yml` | one container (`LEKTO_ROLE=all`), SQLite and the files on the volume `lekto-data` |
| `compose.postgres.yml` | Postgres; API and worker in containers of their own; the files on `lekto-data` |
| `compose.workers.yml` | with `compose.postgres.yml`: three workers |
| `compose.s3.yml` | with `compose.postgres.yml`: the files in Garage (S3), for several servers |
| `compose.ollama.yml` | a local Ollama for the language model and the embeddings |
| `compose.caddy.yml`, `compose.traefik.yml`, `compose.nginx.yml` | a TLS proxy in front (see [Reverse proxy](#reverse-proxy)) |
| `compose.migration.yml` | the migration from Paperless-ngx with `lekto-migration` |

```sh
cd docker
cp .env.example .env                                   # once; fill in the values
docker compose up -d                                   # or: -f compose.postgres.yml (and extensions)
docker compose ps                                      # wait for "healthy"
```

Open <http://localhost:8000/> (another port: `HTTP_PORT` in `.env`). Sign in as `admin` with
`LEKTO_ADMIN_PASSWORD`. Without a proxy the examples publish the port on `127.0.0.1` only and run
over plain HTTP (`LEKTO_COOKIE_SECURE=false`): put a TLS proxy in front before anyone else uses it.

## Configuration

Environment variables with the prefix `LEKTO_`, no configuration file; the Compose files show
the ones that matter. The start stops with a message naming every invalid variable (`docker compose
up` without `-d`, or `docker compose logs lekto`). A running container prints its effective
configuration, secrets masked, with `docker compose exec lekto lekto-run lekto check`. Every
variable, with its default, values and meaning, and the variables of the image (`PUID`, `PGID`,
`S6_*`): [docs/reference/configuration.md](../docs/reference/configuration.md).

**Secrets** come either as plain variables or as files. The examples in `docker/` pass them as
variables from `.env`: simple, but such a value is also stored, readable by every process, in
`/run/s6/container_environment` inside the container, and shows in `docker inspect`. Where others
can inspect your containers, pass them as files (Docker secrets): `LEKTO_<NAME>_FILE=/run/secrets/…`;
the file's content is the value, and setting both `LEKTO_<NAME>` and `LEKTO_<NAME>_FILE` is an
error. The files must be readable by `PUID`:`PGID`, because the services read them as that user.
Generate the values with `openssl`:

```sh
openssl rand -base64 32                              # LEKTO_SECRET_KEY: 32 random bytes, base64
```

`LEKTO_SECRET_KEY` is required by every service (it encrypts TOTP and webhook secrets and the
passwords of mailboxes). Losing it means losing them all. The key from `.devcontainer/compose.yml` is public and refused with secure cookies
(the default; the example stacks run with `LEKTO_COOKIE_SECURE=false` and would take it, so never
copy it). Meilisearch has no `*_FILE` variable: its key is always an environment variable of its
container (`MEILI_MASTER_KEY`).

### Language model

Lekto talks to any OpenAI-compatible endpoint; the examples point at Ollama on the host
(`host.docker.internal:11434`) and use `qwen3:8b` and `snowflake-arctic-embed2`. Change the address
with `LEKTO_LLM_BASE_URL`, `LEKTO_EMBEDDING_BASE_URL` and the models with `LEKTO_LLM_MODEL`,
`LEKTO_EMBEDDING_MODEL` in `docker/.env` (empty: none); `compose.ollama.yml` runs Ollama next to
Lekto. Start Ollama with `OLLAMA_CONTEXT_LENGTH=8192` or more (the extension does); it cuts longer
prompts silently. On a CPU a document takes minutes (`LEKTO_LLM_TIMEOUT`
is 600 in the examples). Document content is sent to these endpoints; at start, a warning names
every endpoint outside the local network.

A vision language model (`LEKTO_VLM_*`) reads a document's pages when a person asks for it in the
web UI ("Read with VLM"): every page goes there as an image. By default it reads nothing else;
with `LEKTO_VLM_READ=fallback` it also reads the scans Tesseract read poorly or found no text in,
with `primary` every scan and photo (never a digital PDF's text, a mail or a migration); those
pages go there too, also when a person reprocesses many documents at once. The model has to take images and give each line's
box in pixels (measured with Claude Sonnet 5.5 through Open WebUI).

### Outgoing requests

Besides the endpoints configured above (language model, embeddings, vision model, identity
provider, S3, webhooks of the users), Lekto asks nothing on the internet. Only with
`LEKTO_LOGO_FETCH=true` (off by default) does the worker fetch the logos of contacts from their
own websites: the domains entered among their identifiers (a domain training learned from
documents is asked only once someone takes it over).
It goes over HTTPS to public addresses only (no private, loopback, link-local or shared address,
checked again for every redirect, at most three) and reads at most 1 MB in 10 s per request,
with the user agent `Lekto/<version>`; a website learns that this Lekto fetched its icon. No
logo service of a third party is asked. A proxy from the environment is not used for it. Switched
off again, fetches still queued end without asking. Logos uploaded by an admin need no setting.

With `LEKTO_PUSH_VAPID_PRIVATE_KEY` and `LEKTO_PUSH_SUBJECT` set (`lekto vapid-key` prints a
key; in the image `docker compose exec lekto lekto-run lekto vapid-key`), Lekto sends
notifications to the devices people switched them on for: HTTPS to the push services of the
browsers only (Apple, Google, Mozilla, Microsoft; an address of another host is refused). Each
message is encrypted for the device: the push service sees when and to which device, not what.
Without the two variables Lekto sends none.

Mailboxes (System › Eingangskanäle) are fetched over IMAP; the connection checks the server's
certificate against the system's store. For a mail server with a certificate of your own
authority, mount that certificate and point `SSL_CERT_FILE` at a bundle that holds it together
with the system's (`/etc/ssl/certs/ca-certificates.crt`); `none` as the encryption is for a
server in your own network only. `LEKTO_MAIL_TIMEOUT` (30 seconds) bounds connecting and every
answer, `LEKTO_MAIL_RENDER_TIMEOUT` (two minutes) the setting of a mail as a PDF.

## Roles

`LEKTO_ROLE` decides which services s6 starts. Before they start, the hook `stage2-hook`
(`S6_STAGE2_HOOK`) leaves the service the role does not run out of the bundle `user`; it is never
started and stays down (`s6-svstat` shows it). The scripts of the image go by the settings as
Lekto reads them (`lekto check --environment`: whitespace removed, a blank value as not set, any
case): `init-lekto` writes them to the container's environment, where the services and the health
check take them from; `stage2-hook`, which runs before it, reads the role alike.

| Role | Starts | Migrates | Health |
| --- | --- | --- | --- |
| `all` (default) | API and worker | yes | API answers and worker is up |
| `api` | API | yes | API answers |
| `worker` | worker | never | worker is up |

Separate containers run the same image: for example two services in one Compose file, one with
`LEKTO_ROLE: api`, one with `worker`, otherwise the same environment. The worker waits for the API
container to migrate (`svc-worker` runs `check-schema --wait 600`, then looks again; the container
reports unhealthy meanwhile, and `docker stop` ends the wait at once). A database migrated by a
newer image is refused with a message every ten seconds. Run a single API instance: the event
streams assume it.

## User and volumes

s6 starts as root. Every Lekto process (configuration check, migration, API, worker and the OCR
processes they start) runs as `PUID`:`PGID` (default `1000:1000`), never as root;
`0` is refused. `init-lekto` makes that user the owner of `/data` (and of the paths you set with
`LEKTO_DB_SQLITE_PATH` and `LEKTO_STORAGE_PATH`): recursively only if the folder itself belongs to
someone else, otherwise only the database files, so a large object store is not walked at each start.
The caches of the libraries go to a `HOME` that disappears with the container.

- `/data` is the only volume. The image sets `LEKTO_DB_SQLITE_PATH=/data/lekto.db` and
  `LEKTO_STORAGE_PATH=/data/objects`. With Postgres and S3 it stays empty.
- SQLite needs a local disk in WAL mode, never a network share. A share that does not allow
  `chown` makes `init-lekto` fail with that message: set the owner on the share instead.
- After restoring files into the volume as root, give them to `PUID`:`PGID` again (the restore
  commands below do).
- Run commands of the application with `lekto`, the command line of Lekto, through `lekto-run`
  (as `PUID`:`PGID`, like the services): `docker compose exec lekto lekto-run lekto reindex`,
  `… lekto-run lekto check-schema`; `… lekto --help` lists the commands. `lekto` as root warns
  and stops, because what it wrote would belong to root; with `PUID=0`, root is meant.
- `lekto calibrate` only reads, but takes as long as a training and embeds the start of every
  fifth confirmed document: `docker compose exec lekto lekto-run lekto calibrate --output
  /tmp/calibration.md`, then `docker compose cp lekto:/tmp/calibration.md .`. The report holds
  numbers only.

## Health and logs

The image has a Docker `HEALTHCHECK` (every 30 s, 120 s to start): the API through
`GET /api/v1/health` (status `ok` or `degraded` is healthy; `unavailable`, a database or object
store that cannot be reached, is not) and the worker through its s6 service (up for at least ten
seconds, so a crash loop shows, and past its wait for the schema). The worker has no endpoint of
its own: a hung worker that is still a process is not detected. Compose `depends_on` can use `condition: service_healthy`.
The check asks the API where `LEKTO_API_HOST` and `LEKTO_API_PORT` put it: on loopback when it
listens on every address (`0.0.0.0`, `::`, the default), else on the address set.

All services write to stdout/stderr of the container (`docker compose logs lekto`), as JSON by
default; the health check's own requests are left out of the access log. s6's own messages (`s6-rc: info: …`) are there as well. If an init service fails (invalid
configuration, failed migration), the container stops with exit code 1 and the reason is the last
thing in the log.

## Idle

Worker and API do not poll the database for work. A commit that queues a job or events wakes
them: on Postgres through `LISTEN`/`NOTIFY` (a job starts within about 100 ms of its commit), on
SQLite within the same process. A loop that has nothing to do waits until the next job is due, or
for a signal, and looks at the queue once a minute in any case; an idle installation on Postgres
costs about six trivial statements a minute. Where no signal reaches a loop it polls instead,
starting at `LEKTO_WORKER_POLL_INTERVAL` (jobs) or `LEKTO_EVENTS_POLL_INTERVAL` (events) and
waiting longer after every idle round, up to 5 s: on SQLite the API and the worker are separate
processes, so a job queued by the API starts within 5 s there (at once while the worker is busy).

`LISTEN` needs a connection to Postgres itself. Through a connection pooler in transaction
pooling (PgBouncer, PgCat) the notifications never arrive, and jobs and events start only at the
once-a-minute look: connect Lekto directly or use session pooling.

A Postgres on another host is reached over TLS with `LEKTO_DB_SSLMODE=verify-full` (and
`LEKTO_DB_SSLROOTCERT` for a certificate of your own authority). Unset, the driver encrypts if
the server offers it but checks no certificate, and falls back to plain text, which anyone on
the way can force; in the Compose examples Postgres runs in the same network as Lekto.

## Stopping

`docker stop` sends SIGTERM to s6, which stops the services together: Uvicorn ends its streams and
gives requests 10 s; the worker takes no new jobs and gives running ones up to
`LEKTO_WORKER_SHUTDOWN_TIMEOUT` (30 s) before it hands them back to run again. The values fit
together:

| | Default | Rule |
| --- | --- | --- |
| `LEKTO_WORKER_SHUTDOWN_TIMEOUT` | 30 s | |
| `S6_SERVICES_GRACETIME` | 40000 ms | at least (worker timeout + 10 s) in ms, then s6 kills the service |
| `stop_grace_period` (Compose) / `docker stop -t` | 60 s | above the s6 value, or Docker kills the whole container |

Raise all three together if you raise the worker's timeout. An idle container stops in about two
seconds with exit code 0, a worker that waits for the schema as well. A migration that is running
cannot be interrupted: `docker stop` waits for it up to `stop_grace_period`, then kills it; the
migration is one transaction and is rolled back.

## Reverse proxy

Put a TLS proxy in front of the API and remove `LEKTO_COOKIE_SECURE: "false"` (default `true`: the
session cookie is `Secure`). Then name the proxy: `LEKTO_FORWARDED_ALLOW_IPS` takes its address
(comma-separated, `*` only if the proxy sets `X-Forwarded-For` itself and replaces what clients
send); Lekto counts failed sign-ins per client address from that header, and refuses to start
with secure cookies and without it. Set `LEKTO_PUBLIC_URL` for the API and the worker with OIDC,
with a rule that asks a webhook and with a webhook that serves a model call.

`docker/` has three ready extensions: `compose.caddy.yml` (certificate from Let's Encrypt by
itself), `compose.traefik.yml` (labels, Let's Encrypt) and `compose.nginx.yml` (a certificate you
bring). Each closes Lekto's own port, so that only the proxy reaches it, and then trusts every
address in front (`LEKTO_FORWARDED_ALLOW_IPS=*`): all three replace what clients send in
`X-Forwarded-For`. Each sets `LEKTO_PUBLIC_URL` to `https://DOMAIN` for the service `lekto`; the
worker of `compose.postgres.yml` is out of an extension's reach and takes it from `.env`.

The web UI is at `/ui/` (`/` leads there). Lekto sets its cache headers: files below
`/ui/_app/immutable/` carry a hash in their name and may be cached for a year, everything else
(`no-cache`) is revalidated on every load, so an update shows at once. A proxy cache keeps these
headers; it must not cache `/api/` (the API's answers are personal).

Behind HTTPS the web UI installs as an app (the browser's "Install" or "Add to Home Screen"): its
service worker (`/ui/service-worker.js`, revalidated like every other file) keeps the files of
the web UI for a start without a connection, never an answer of the API. Over plain HTTP the
browser offers no install and Lekto works as a website.

Lekto compresses the files of the web UI and the JSON of the API itself (gzip, for a client that
accepts it; not the sign-in, downloads or event streams), so the proxy need not.

Serve Lekto over HTTP/2, as the three extensions do (nginx: `http2 on;` beside
`listen 443 ssl;`). Over HTTP/1.1 a browser opens at most six connections to a host, and every
tab of Lekto that is in front holds one for its events; a tab that is hidden lets go of it
after a few seconds and takes it up again when it is shown.

Two paths must not be buffered or cut short by the proxy:

- `/api/v1/events`: server-sent events, minutes to hours.
- `/api/v1/mcp`: MCP (Streamable HTTP, stateless; plain `POST`s with JSON answers).

Uploads must not be cut short either: the proxy's body limit must allow `LEKTO_UPLOAD_MAX_SIZE`,
and its time to read a request must allow the slowest upload. Traefik v3 stops reading a request
after 60 seconds, the body included (`respondingTimeouts.readTimeout`); `compose.traefik.yml`
sets 15 minutes, which takes 100 MiB from 1 Mbit/s on.

While Lekto restarts (an update) the proxy answers for it. The web UI takes a 5xx without
Lekto's own JSON error body (502, 503, 504, a plain 500) for "the server cannot be reached": it
keeps the person signed in, shows its own page and asks again by itself until Lekto is back. A
404 it cannot tell from a page that does not exist, so the proxy must not answer that then.
Traefik does by default: it drops the router of a container that is not healthy.
`providers.docker.allowEmptyServices=true` keeps the router, and Traefik answers 5xx;
`compose.traefik.yml` sets it.

For nginx:

```nginx
client_max_body_size 100m;                 # LEKTO_UPLOAD_MAX_SIZE
location / {
    proxy_pass http://lekto:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location ~ ^/api/v1/(events|mcp) {
    proxy_pass http://lekto:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 1h;
}
```

## Webhooks

The worker delivers webhooks, so the worker container needs network access to their targets, also
in your own network. A webhook can make the worker POST to anything it reaches, and some services
answer without a password (Ollama, Node-RED without `adminAuth`, a router's page). So only an
admin's webhooks reach addresses that are not public (`LEKTO_WEBHOOK_PRIVATE_TARGETS=admins`, the
default): the worker resolves the target's name, refuses it unless every address is public, and
connects to the address it checked. Set up the connections to the services of your home as an
admin, or set `all` if every user may reach them. Lekto follows no redirects and ignores the proxy environment variables
(`HTTP_PROXY` and the like), so the targets must be reachable directly from the worker's network. A
target that does not answer holds up deliveries up to `LEKTO_WEBHOOK_TIMEOUT` each, at most
`LEKTO_WEBHOOK_CONCURRENCY` at a time; processing documents is not affected.

## MCP clients

The API serves MCP at `/api/v1/mcp`. Create a token (`POST /api/v1/auth/tokens`, see [backend/README.md](../backend/README.md#mcp)) and
add it, for example, to Claude Code:

```sh
claude mcp add --transport http lekto http://localhost:8000/api/v1/mcp \
  --header "Authorization: Bearer lekto_..."
```

## Backup and restore

What to back up: the **database** and the **object store** (the original files and their
derivatives). **Not** Meilisearch: the index is derived; after a restore `lekto reindex` rebuilds
it. Keep the secrets (`LEKTO_SECRET_KEY` above all) in your password manager, not only in the
backup. The database also holds the id of the instance (`instance_id` in
`GET /api/v1/auth/me`): a restore keeps it, so Home Assistant finds the same instance again; a
copy of the database on a second instance has the same id, and Home Assistant takes both for one. Back up the database first, then the objects: the originals never change (their key is the SHA-256
of the content), so objects that came in after the database copy are only unused files, while the
other order could leave documents without a file. The derivatives (archive PDF, text, preview,
page images) are written again when a document is processed again; a copy of an older state is
still usable, and reprocessing the document renews it.

### SQLite and file system

Do not copy `lekto.db` while Lekto runs: with WAL, the content is partly in `lekto.db-wal`. Use
SQLite's backup, which Python in the image provides (no `sqlite3` program needed):

In `docker/`, with `compose.yml`:

```sh
mkdir backup                       # a new, empty folder for each backup
# -u is your PUID:PGID: SQLite needs write access to the volume for its shared-memory file.
docker compose exec -u 1000:1000 lekto python -c "
import sqlite3
source = sqlite3.connect('/data/lekto.db')
target = sqlite3.connect('/tmp/lekto-backup.db')
source.backup(target)
target.close()"
docker compose cp lekto:/tmp/lekto-backup.db backup/lekto.db
docker compose exec lekto rm /tmp/lekto-backup.db
docker compose cp lekto:/data/objects backup/
```

Restore into an empty or existing stack (the database and the objects in the volume are replaced):

```sh
docker compose down                                          # keeps the volumes
docker run --rm -v lekto_lekto-data:/data -v "$PWD/backup:/backup:ro" alpine:3.24.2 sh -c '
  rm -rf /data/lekto.db /data/lekto.db-wal /data/lekto.db-shm /data/objects &&
  cp /backup/lekto.db /data/lekto.db && cp -a /backup/objects /data/objects &&
  chown -R 1000:1000 /data'                                  # PUID:PGID
docker compose up -d
docker compose exec lekto lekto-run lekto reindex            # rebuild the search index
```

### Postgres

In `docker/`, with `compose.postgres.yml` (`P` for short); the files lie on the volume
`lekto-data` as with SQLite:

```sh
P="-f compose.postgres.yml"
mkdir -p backup
docker compose $P exec -T postgres pg_dump -U lekto -Fc lekto > backup/lekto.dump
docker compose $P cp lekto:/data/objects backup/
```

Restore into a stack with the same `.env` (the Postgres password):

```sh
docker compose $P down
docker compose $P up -d postgres
docker compose $P exec -T postgres pg_restore -U lekto -d lekto \
  --clean --if-exists --no-owner < backup/lekto.dump
docker run --rm -v lekto_lekto-data:/data -v "$PWD/backup:/backup:ro" alpine:3.24.2 sh -c '
  rm -rf /data/objects && cp -a /backup/objects /data/objects && chown -R 1000:1000 /data'
docker compose $P up -d
docker compose $P exec lekto lekto-run lekto reindex
```

With `compose.s3.yml` the objects are in Garage's two volumes; copy them with Garage stopped
(a consistent copy of its metadata), and restore them into a stack with the same `.env` (Garage's
key):

```sh
P="-f compose.postgres.yml -f compose.s3.yml"
docker compose $P stop garage
docker run --rm -v lekto_garage-meta:/meta:ro -v lekto_garage-data:/data:ro \
  -v "$PWD/backup:/backup" alpine:3.24.2 tar -C / -czf /backup/garage.tar.gz meta data
docker compose $P start garage
# restore: with the stack down
docker run --rm -v lekto_garage-meta:/meta -v lekto_garage-data:/data \
  -v "$PWD/backup:/backup:ro" alpine:3.24.2 sh -c 'rm -rf /meta/* /data/* && tar -C / -xzf /backup/garage.tar.gz'
```

Another S3 server or an external Postgres: use its own tools (`pg_dump`, `rclone sync`); the order
stays the same. Test a restore before you need it.

## Updating

`docker compose pull` and `docker compose up -d` (with the same `-f` files): the API container
migrates the database before it starts. To stay on a version, use its tag instead of `latest`. A schema upgrade cannot be undone; back up first. With separate containers,
update the API container first: a worker that starts waits for the schema, and a database that a
newer image migrated is refused by an older one.

A newer Meilisearch refuses the data an older one wrote, and does not start. The Compose examples
set `MEILI_UPGRADE_DB=true`, so that it upgrades its data in place when its version changes. If
that ever fails, or with a Meilisearch without the setting: stop it, remove its volume
(`meilisearch-data`) and start it again; Lekto sets the index up anew, and `lekto reindex` fills
it from the database (the index holds nothing that Lekto does not have).

An update that changes what the search index holds says so in its release notes; run
`lekto reindex` after it (the update that renamed attributes to fields is one). The update
that made the pipeline a graph (0.2.0) added the page images: run `lekto render-pages` after
it, and the worker renders the pages of the documents from before (a document that is being
processed at that moment keeps its job; run the command again until it reports 0 queued).
The same update reads bar and QR codes: run `lekto read-facts` after it (and after a
`lekto reparse`), and the worker reads the codes of the documents from before and keeps the
identifiers each one shows; it reads locally, nothing is sent out. A document that is being
processed at that moment is skipped; run the command again once it is through.
The update that brought the relations between documents (#145) finds those of new documents;
run `lekto relate` after it (after `read-facts`), and again after marking a document type as a
relation target, and the worker relates the documents from before.
The update that tells whose an IBAN or a creditor ID is (0.8, revision 0051) does so for new
documents; run `lekto read-facts` after it, and the worker reads the facts of the documents
from before again.
The update that ends a value read for an identifier at the next column of a line (a customer
number no longer runs on into the amount beside it) reads new documents so; run `lekto
read-facts` after it, then `lekto relate`, and the worker reads the documents from before again.
The same update renamed `LEKTO_STEP_MAX_ATTEMPTS` and `LEKTO_STEP_RETRY_DELAY` to
`LEKTO_NODE_MAX_ATTEMPTS` and `LEKTO_NODE_RETRY_DELAY`; a container with an old name refuses
to start and says so.
The update that ends a value read for an identifier also at the end of its line (a mandate
reference no longer runs on into the date of the next booking) asks the same: `lekto
read-facts`, then `lekto relate`.
The update that ends a value before the next label (a customer number no longer takes the
`Tel.1` beside it) and takes no word of the text for one (a street under a table's header)
asks the same, and then `lekto train` (or "Train now" on the system page): the identifiers
training learned from the old readings stay at their contacts until the next training.
The update to 0.3.0 renamed drawers to spaces in the API (`/api/v1/spaces`, `space_id`), in
rules and in templates (`{{ space }}`); it needs no `reindex`. What to do after it is in
[backend/README.md](../backend/README.md) ("After the update to 0.3").

### Upgrading from Papiq

Release 0.5.0 renames the project from Papiq to Lekto. No old name is read any more; an existing
installation needs these steps once, with the containers stopped and a backup made:

- **Configuration.** Rename every `PAPIQ_` variable to `LEKTO_`, the `_FILE` variants too. A
  variable still called `PAPIQ_…` is ignored: with SQLite, a missing path starts an empty
  database.
- **Compose.** (The examples of 0.5.0; since 0.6.0 they are in `docker/`, project `lekto`, settings
  in `.env`.) The example stacks of 0.5.0 use the projects `lekto-sqlite` and `lekto-postgres`, the
  service `lekto`, the volume `lekto-data`, database, user and bucket `lekto`, the image
  `lekto:local` and the secret `secrets/lekto_secret_key` (`mv secrets/papiq_secret_key
  secrets/lekto_secret_key`). Compose names volumes after the project (`papiq-sqlite_papiq-data`):
  keep `name:` and the volume names of your file, or copy the volumes, or a new stack starts
  empty. With Postgres and Garage, keep `LEKTO_DB_NAME`, `LEKTO_DB_USER` and `LEKTO_S3_BUCKET` at
  their old values or rename database, role and bucket.
- **SQLite.** The image keeps the database in `/data/lekto.db`: move `papiq.db` (and
  `papiq.db-wal`, `papiq.db-shm`) there, or set `LEKTO_DB_SQLITE_PATH=/data/papiq.db`.
- **Search.** The index is now `lekto-documents`: set `LEKTO_MEILISEARCH_INDEX=papiq-documents`,
  or run `lekto reindex` (it computes every embedding again).
- **Classifier.** Stored models are in the old format and are not loaded; `lekto train` (or
  `POST /classifier/train`) trains a new one.
- **Commands.** In the container, `lekto` replaces `papiq`: `docker compose exec lekto lekto-run
  lekto reindex`.
- **Sign-in.** The cookies are now `__Host-lekto_session` and `__Host-lekto_oidc`: everyone signs
  in once more. API tokens that start with `papiq_` keep working; new ones start with `lekto_`.
  Authenticator apps keep the label Papiq for an existing second factor.
- **Clients.** Webhooks are sent with `User-Agent: Lekto/<version>`, the MCP server is called
  `lekto`, the loggers `lekto.*`. The migration client reads `LEKTO_MIGRATION_*` and
  `--lekto-url`; a state file of an earlier run cannot be continued.
