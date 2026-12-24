# lekto deploy

How the image is built, what runs in it and how a release publishes it. Installing and running
Lekto is on [docs.lekto.dev](https://docs.lekto.dev/) ([docs/start/](../docs/start/),
[docs/run/](../docs/run/)); the Compose examples and the Helm chart are in [docker/](../docker/).

## The image

s6-overlay runs as PID 1 and supervises the Lekto processes:

| Service | Type | Purpose |
| --- | --- | --- |
| `init-lekto` | oneshot | check `PUID`/`PGID`, validate the configuration, prepare the volume |
| `init-migrations` | oneshot | `LEKTO_ROLE` `all`/`api`: migrate the database; `worker`: nothing |
| `svc-api` | longrun | Uvicorn with FastAPI: REST, MCP, SSE, and the web UI below `/ui` |
| `svc-worker` | longrun | waits for the schema (role `worker`), then pipeline jobs, outbox dispatch, webhook delivery |

The scripts are in [image/rootfs](image/rootfs). Outside the container: Postgres (if used),
Garage (if S3 is used), Meilisearch, the language model, an identity provider.

The image is Debian slim with the Python of the `Dockerfile`'s base image, OCRmyPDF with Tesseract
(German, English), s6-overlay and the built web UI in `/opt/lekto/ui` (static files; no Node.js),
for `amd64` and `arm64`. Nothing secret is part of the image or its build arguments.

```sh
docker build --target runtime -t lekto:local .     # in the repository root
deploy/test-image.sh lekto:local                   # a few minutes: starts, migrates, health, user, web UI, roles, stop
```

The stages of the `Dockerfile` are listed at its top; `migration/Dockerfile` builds
`lekto-migration`.

## Inside the container

- Roles: before the services start, `stage2-hook` (`S6_STAGE2_HOOK`) leaves the service the role
  does not run out of the bundle `user`; it is never started and stays down (`s6-svstat` shows
  it). The scripts go by the settings as Lekto reads them (`lekto check --environment`:
  whitespace removed, a blank value as not set, any case, the configuration file):
  `init-lekto` writes them to `/run/lekto/image.env`, where the services and the health check
  read them (`/usr/local/lib/lekto/image.sh`, which also says which role runs which service); the
  container's environment stays as it was given, so Lekto tells a setting set
  there from its default and from the file. `stage2-hook`, which runs before it, reads the role
  alike, from `LEKTO_ROLE` only: the configuration file cannot set the role, Lekto refuses a
  file that names it.
- The worker of the role `worker` waits for the API container's migration: `svc-worker` runs
  `lekto check-schema --wait 600`, then looks again; `docker stop` ends the wait at once.
- `init-lekto` makes `PUID`:`PGID` the owner of `/data` and of the paths in
  `LEKTO_DB_SQLITE_PATH` and `LEKTO_STORAGE_PATH`: recursively only if the folder itself belongs
  to someone else, otherwise only the database files. The image sets
  `LEKTO_DB_SQLITE_PATH=/data/lekto.db` and `LEKTO_STORAGE_PATH=/data/objects`. The caches of
  the libraries go to a `HOME` (`/run/lekto-home`) that disappears with the container.
- Every Lekto process starts through `lekto-run`, which runs it as `PUID`:`PGID`. `lekto` as
  root warns and stops; with `PUID=0`, root is meant.
- The health check asks the API through `GET /api/v1/health`, on loopback when it listens on
  every address (`0.0.0.0`, `::`, the default), else on the address set; the worker through its
  s6 service (up for at least ten seconds and past its wait for the schema). The worker has no
  endpoint of its own. s6's own messages (`s6-rc: info: …`) are in the log as well.
- Worker and API do not poll the database for work. A commit that queues a job or events wakes
  them: on Postgres through `LISTEN`/`NOTIFY`, on SQLite within the same process. A loop that has
  nothing to do waits until the next job is due, or for a signal, and looks at the queue once a
  minute in any case. Where no signal reaches a loop it polls instead, starting at
  `LEKTO_WORKER_POLL_INTERVAL` (jobs) or `LEKTO_EVENT_POLL_INTERVAL` (events) and waiting longer
  after every idle round, up to 5 s.
- `docker stop` sends SIGTERM to s6, which stops the services together; the grace times are in
  [docs/run/container.md](../docs/run/container.md#stopping).

## Releases

Each release publishes the images on ghcr.io (`.github/workflows/release.yml`), for `amd64` and
`arm64`:

| Image | Content |
| --- | --- |
| `ghcr.io/lektohq/lekto` | Lekto with API and worker (`LEKTO_ROLE`) |
| `ghcr.io/lektohq/lekto-migration` | the migration client from Paperless-ngx ([migration/](../migration/)) |

`.github/scripts/image_tags.py` gives each image its tags: the version, `beta` or `stable`, and
`latest` ([docs/run/container.md](../docs/run/container.md#tags)). The image knows its version
(`LEKTO_VERSION`, set from the tag): the API description, the MCP server and the processing log
name it. The repository carries the version `0.0.0.dev0`.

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
repository, Actions: Read and write and nothing else); a failed call does not mark the release
red.

`.github/workflows/site.yml` asks lekto.dev to rebuild (`repository_dispatch` `lekto-release`,
organization secret `LEKTO_DEV_DISPATCH_TOKEN`), and `.github/workflows/docs.yml` deploys the
documentation of the release ([docs-site/README.md](../docs-site/README.md)).

A release whose API changed since the previous one (`API_VERSION`) needs the pylekto of that API
first, for its `lekto-migration`: release pylekto from the `openapi.json` of `main` with the
version of the release draft, raise `pylekto==` in `migration/` and in the backend's dev group,
then publish Lekto. `release.yml` warns when the pylekto of `migration/uv.lock` speaks another
API, or when its description of the API (`apis/<API>.json` at its tag) has another shape than the
release's `web/openapi.json` (`.github/scripts/pylekto_api.py`).

The scripts in `.github/scripts` have their tests beside them
(`python3 -m unittest discover -s .github/scripts`). Two of the tests fail on a tag alone: every
action in a workflow is pinned to its commit with the version in a comment
(`uses: actions/checkout@<sha> # v6.1.0`), and the base images of both Dockerfiles stand with tag
and digest (`python:3.15.2-slim-trixie@sha256:…`); Renovate updates both.
A third holds the services around Lekto together: an image the devcontainer and an example under
`docker/` both name has the same tag in every file.
