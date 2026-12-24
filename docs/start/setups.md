# Choose a setup

Every setup runs the same image; what changes is where the data lives and how many containers
share the work. The Compose examples in
[`docker/`](https://github.com/lektohq/lekto/tree/main/docker) combine as files: start with
`compose.yml` or `compose.postgres.yml` and add extensions with `-f`.

| File | What |
| --- | --- |
| `compose.yml` | one container (`LEKTO_ROLE=all`), SQLite and the files on the volume `lekto-data` |
| `compose.postgres.yml` | Postgres; API and worker in containers of their own; the files on `lekto-data` |
| `compose.workers.yml` | with `compose.postgres.yml`: three workers |
| `compose.s3.yml` | with `compose.postgres.yml`: the files in Garage (S3), for several servers |
| `compose.ollama.yml` | a local Ollama for the language model and the embeddings |
| `compose.caddy.yml`, `compose.traefik.yml`, `compose.nginx.yml` | a TLS proxy in front ([Reverse proxy](reverse-proxy.md)) |
| `compose.migration.yml` | the migration from Paperless-ngx ([Move from Paperless-ngx](../migration/index.md)) |

```sh
docker compose -f compose.postgres.yml -f compose.workers.yml up -d
```

Use the same `-f` files for every later command of that stack (`ps`, `logs`, `exec`, `pull`).
On Kubernetes the Helm chart in `docker/helm/lekto` takes the place of the Compose files
([Kubernetes](kubernetes.md)).

## Database

SQLite keeps everything in one file on the volume: enough for a household, and the simplest to
back up. It needs a local disk, never a network share. Postgres suits several containers and
larger archives.

A Postgres on another host is reached over TLS with `LEKTO_DB_SSL_MODE=verify-full` (and
`LEKTO_DB_SSL_ROOT_CERT` for a certificate of your own authority). Unset, the connection is
encrypted if the server offers it, but no certificate is checked, and anyone on the way can force
plain text. In the Compose examples Postgres runs in the same network as Lekto.

Connect Lekto to Postgres directly or through a pooler in session pooling. Lekto waits for work
on notifications of Postgres (`LISTEN`), which never arrive through transaction pooling
(PgBouncer, PgCat): jobs and events would then start only at a look once a minute.

## Files

The originals and what Lekto makes of them (archive PDF, text, previews, page images) lie on the
volume `/data` or in an S3 bucket (`LEKTO_STORAGE_TYPE`). The file system suits one server; S3 is
for several servers sharing the files. The example `compose.s3.yml` runs Garage; it needs the
folder `garage/` beside it.

## Roles

`LEKTO_ROLE` decides what a container runs. Separate containers run the same image with the same
environment, one with `LEKTO_ROLE=api`, others with `worker`.

| Role | Runs | Migrates the database | Healthy when |
| --- | --- | --- | --- |
| `all` (default) | API and worker | yes | the API answers and the worker is up |
| `api` | API | yes | the API answers |
| `worker` | worker | never | the worker is up |

Run a single API container: its event streams assume it. Run as many workers as you like. A
worker waits for the API container to migrate the database and reports unhealthy meanwhile; a
database migrated by a newer image is refused with a message every ten seconds.

## Search

Meilisearch holds the search index, beside Lekto in every example. The index is derived: Lekto
rebuilds it from the database at any time (`lekto reindex`, [Commands](../run/commands.md)), so
it needs no backup.
