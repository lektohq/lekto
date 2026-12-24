# Lekto in the devcontainer: development and the development instance

Why it is built so: `.knowledge/architecture/lekto-reasons-devcontainer.md`.

The devcontainer (`devcontainer.json`, `compose.yml`) is where Lekto is developed and tested, and
where the **development instance** runs: a Lekto with real documents, started from VS Code tasks,
sharing Postgres, Garage and Meilisearch with the tests but with its own database, bucket and
search index. Nothing here is reachable from outside the machine; Lekto speaks plain HTTP on
`localhost`.

| Service (`compose.yml`) | Purpose |
| --- | --- |
| `dev` | The workspace: target `dev` of the `Dockerfile` (the system packages and the Python of the runtime image, uv, Node.js with pnpm, Git, GitHub CLI, Claude Code; zsh with Oh My Zsh from the feature `common-utils`) |
| `postgres` | Databases `lekto_dev` (the development instance) and `lekto_test_*` (integration tests, created and dropped per test); `lekto` is only the server's first database |
| `garage` | S3 object store; `garage-init` (`docker/garage/init.sh`, the S3 example's too) creates the key and the buckets `lekto-dev` (the development instance) and `lekto` (tests, below `tests/`) at every start |
| `meilisearch` | Search; indexes `lekto-dev-documents` (the development instance) and `lekto-test-*` (tests) |
| `greenmail` | A mail server that keeps nothing (IMAP on 3143, its API on 8080): the tests make an account per test; `lekto` (password in `compose.yml`) is one to try a mailbox by hand |

The credentials of the services are fixed development values in `compose.yml`
(`x-test-environment`, also the environment of the `dev` container) and never leave the machine.
Ports 8000 (API), 5173 (Vite), 7700 (Meilisearch) and 3900 (Garage) are forwarded to the host.

`docker` in the container is the host's Docker: the feature `docker-outside-of-docker` mounts
the host's socket as `/var/run/docker-host.sock`, and `DOCKER_HOST` (`devcontainer.json`) names
it. At every start, `docker-group.sh` (the entrypoint in `compose.yml`) lets `vscode` join the
socket's group, whatever its GID: `root` under OrbStack, `docker` or another group of the
container on Linux. VS Code's terminals start afterwards and have the group.

## Two sets of data that never touch each other

| Use | Settings | Database | Bucket | Index |
| --- | --- | --- | --- | --- |
| Development instance (the tasks) | `dev.local.yaml` (not in the repository) | `lekto_dev` | `lekto-dev` | `lekto-dev-documents` |
| Tests (`uv run pytest -m integration`), CI | `x-test-environment` in `compose.yml`, the environment of the container; the tests derive their own names | `lekto_test_<random>` | `lekto`, prefix `tests/<random>/` | `lekto-test-<random>` |

The tests create and remove their databases, prefixes and indexes themselves. Running
`pytest -m integration` while the development instance is up changes nothing in `lekto_dev`,
`lekto-dev` or `lekto-dev-documents`. The volumes (`postgres-data-18`, `garage-meta`,
`garage-data`, `meilisearch-data`) outlive rebuilds of the devcontainer; `docker compose down -v`
in `.devcontainer/` deletes them all, including the development instance.

## Set the development instance up

Once, in the devcontainer (VS Code: Terminal → Run Task):

1. **Lekto: Set up dev instance** copies `dev.local.example.yaml` to `dev.local.yaml` with a
   fresh `secret_key` and creates the database `lekto_dev` (the bucket comes from
   `garage-init`, the index from Lekto). It never overwrites an existing `dev.local.yaml`. In a
   devcontainer that was started before the bucket `lekto-dev` existed, run `garage-init`
   once (`docker compose -f .devcontainer/compose.yml run --rm garage-init`, from the container
   or the host) or rebuild the container; `/api/v1/health` says `object_store: failed` until then.
2. Fill in `dev.local.yaml`: `admin.username` and `admin.password` for the first admin
   (use the user name you have in Paperless, so the migration maps the documents to you), the
   address of your Open WebUI (`https://<host>/api`) in `llm.base_url` and
   `embedding.base_url` and its API key in `llm.api_key` and
   `embedding.api_key` (or remove the sections `llm` and `embedding` to run without a language model: documents then stop yellow for the
   contact and the type, and the search works with words only). The other values fit the
   devcontainer. It is a configuration file of Lekto: a key is a variable's name without
   `LEKTO_`, sections joined with `_`. All settings and the file:
   [docs/reference/configuration.md](../docs/reference/configuration.md).
3. **Lekto: Start** (below).

Keep `secret_key` ([what it encrypts](../docs/reference/configuration.md#sign-in-and-sessions))
and the admin password in your password manager, not only in `dev.local.yaml`.

The container's environment holds the tests' `LEKTO_` variables, and a variable wins over the
file. So every task runs `lekto --env-file /dev/null --config ../.devcontainer/dev.local.yaml`:
the empty env file clears those variables first.

Never call the file `dev.env`: older commits, every tag up to v0.4 among them, track a
`.devcontainer/dev.env`.

## Start, stop, update

| Task | What it does |
| --- | --- |
| **Lekto: Start** | `Lekto: Migrate schema`, `Lekto: Build UI`, then `Lekto: API` and `Lekto: Worker` side by side, each in its own terminal |
| **Lekto: Stop** | Ends the API and worker tasks (SIGTERM; the worker finishes running jobs within `LEKTO_WORKER_SHUTDOWN_TIMEOUT`, 30 s) |
| Lekto: API, Lekto: Worker | One service alone (both run migration first; the API also builds the UI) |
| Lekto: Migrate schema | `lekto migrate` with `dev.local.yaml` |
| Lekto: Build UI | `pnpm build` in `web/`; the API serves `web/build` below `/ui` (`LEKTO_UI_DIR`) |
| Lekto: UI dev | Vite on <http://localhost:5173/ui/> with `/api` proxied to the API, for UI work with hot reload |
| Lekto: Rebuild search index | `reindex`: rebuild the search index from database and bucket (after a restore, a model change, or to add vectors) |
| Lekto: Render page images | `render-pages`: queue the page images of documents from before the pages node; the worker renders them |
| Lekto: Read facts | `read-facts`: queue reading the facts of every document again; the worker reads the codes on its pages and the identifiers its text shows, with their holders |
| Lekto: Relate | `relate`: queue finding the relations of every document not being processed (after the update, after marking a relation target); the worker relates them |
| Lekto: Paperless migration | A new terminal in `migration/` with the `LEKTO_MIGRATION_*` of the development instance (set in the task), showing `lekto-migration --help`; the commands are typed there (see below) |

After **Lekto: Start**, open <http://localhost:8000/ui/> and sign in as the admin from
`dev.local.yaml`; the API documentation is at <http://localhost:8000/api/v1/docs>. The tasks use the terminals of VS Code; the logs are
there (`LEKTO_LOG_FORMAT=console`).

**Update after `git pull`:** `uv sync` in `backend/` and `pnpm install` in `web/` when the lock
files changed (the devcontainer runs both after a rebuild), then **Lekto: Stop** and
**Lekto: Start**: the start migrates the schema (a new Alembic revision is applied before API
and worker come up) and builds the UI anew. A schema migration cannot be undone: take a backup first
when the pull brings a new revision (`git log --stat -- backend/src/lekto/adapters/outbound/sql/migrations/versions`).

**Rebuild of the devcontainer** ("Rebuild Container"): the volumes stay, `dev.local.yaml` stays
(it is a file in the workspace), the tasks work as before.

## The language model

`dev.local.example.yaml` points at Open WebUI (in front of Ollama) with `qwen3:8b-ctx8k`
(classification) and Qwen3-Embedding 4B (search vectors), the models evaluated in
`.knowledge/measurements/` (`2026-10-07-local-llm-qwen3.md`, `2026-10-21-embedding-models.md`). On a CPU a document takes 3 to 10 minutes in the model
(`llm.timeout: 600`); embeddings take about 4 s per section of 1500 characters on Ollama
with two vGPUs, a query about 0.5 s. Single uploads are fine at any time. Mass runs (the migration with
embeddings on, `reindex` after switching embeddings on, a reprocessing of many documents) load
the model's machine for a long time: run them in sections of at most 40 minutes, not after
23:00 CET, and let Ollama unload the model afterwards (`keep_alive=0`). The migration below is
planned without embeddings and gets its vectors from one `reindex` run.

Document content is sent to these endpoints; the start of API and worker warns about every
endpoint outside the local network.

## Memory

A job needs little memory (OCRmyPDF about 150 MB, the worker about 0.5 GB); the OCR is bound
by the CPU. `dev.local.example.yaml` sets `worker.concurrency: 3`; more jobs than the VM has
cores gain nothing (Docker Desktop or OrbStack: the cores of the VM, not of the Mac). See
[backend/README.md](../backend/README.md#worker).

## Migration from Paperless-ngx

[migration/README.md](../migration/README.md) describes the client. For the development
instance:

1. In Lekto (as the admin): Settings → API tokens → create a token with scope `read_write`;
   write it to `/tmp/lekto-token` (`LEKTO_MIGRATION_LEKTO_TOKEN_FILE` in the task, outside the
   repository). Write the Paperless API key to
   `LEKTO_MIGRATION_PAPERLESS_TOKEN_FILE` (`/tmp/paperless-token`). `/tmp` is emptied when the
   container restarts; recreate the files then.
2. **Lekto: Paperless migration** opens a terminal for the client; run the phases there:
   - `uv run lekto-migration plan` reads Paperless and Lekto and writes
     `migration/migration-plan.yaml`: what is taken over, and how. Change it as you like; run
     it again after changes in Paperless (it asks before it writes).
   - `uv run lekto-migration check` writes nothing; the report in
     `migration/migration-reports/` lists what `prepare` and `run` would do, document by
     document.
   - `uv run lekto-migration prepare` creates the users, contacts, types, tags, fields and
     spaces the plan needs. Set up rules in Lekto now if they should act on the documents as
     they come.
   - `uv run lekto-migration run` takes the documents over and aligns what was migrated
     before. Ctrl-C stops cleanly; running it again continues. The state is in
     `migration/migration-state.sqlite`.

Run the migration with the section `embedding` commented out in `dev.local.yaml` (restart API and
worker after changing it): the pipeline then does not call Ollama for every document. Afterwards
switch them on again, restart, and run **Lekto: Rebuild search index** once to get the vectors.
The rebuild runs in one go and cannot be split; over a reverse proxy it takes about 10 s per
document: check the model's machine first or plan the time. Switching embeddings
**off** again while the index exists makes every indexing job fail (`vector_embedding_error`:
the index keeps its `userProvided` embedder); delete the index in Meilisearch then (`curl -X
DELETE -H "Authorization: Bearer $LEKTO_MEILISEARCH_API_KEY" $LEKTO_MEILISEARCH_URL/indexes/lekto-dev-documents`),
the worker recreates it at its next reconcile.

## Backup and restore

What to back up: the database `lekto_dev` and the bucket `lekto-dev`. Not Meilisearch (the
index is derived; `reindex` rebuilds it). Database first, then the objects. Keep
`LEKTO_SECRET_KEY` in your password manager.

The backup uses the Postgres container and an `rclone` image. Run the commands **on the host**,
in the repository folder (the paths of `-v` are host paths); from inside the devcontainer they
work as well, since it talks to the host's Docker, but `BACKUP` must then be the host's path of
the workspace (for example `/Users/you/lekto/backup/...`, not `/workspaces/lekto/...`). The
folder `backup/` in the repository is ignored by Git.

```sh
BACKUP=$PWD/backup/$(date +%Y-%m-%d)
mkdir -p "$BACKUP"
docker exec lekto-dev-postgres-1 pg_dump -U lekto -Fc lekto_dev > "$BACKUP/lekto_dev.dump"
docker run --rm --network lekto-dev_default -v "$BACKUP:/backup" \
  -e RCLONE_CONFIG_GARAGE_TYPE=s3 -e RCLONE_CONFIG_GARAGE_PROVIDER=Other \
  -e RCLONE_CONFIG_GARAGE_ENDPOINT=http://garage:3900 -e RCLONE_CONFIG_GARAGE_REGION=garage \
  -e RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID=GKdeadbeefdeadbeefdeadbeef \
  -e RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  rclone/rclone sync garage:lekto-dev /backup/objects
```

Restore (into the same devcontainer; stop Lekto first with **Lekto: Stop**):

```sh
docker exec lekto-dev-postgres-1 dropdb -U lekto --if-exists lekto_dev
docker exec lekto-dev-postgres-1 createdb -U lekto lekto_dev
docker exec -i lekto-dev-postgres-1 pg_restore -U lekto -d lekto_dev --no-owner < "$BACKUP/lekto_dev.dump"
docker run --rm --network lekto-dev_default -v "$BACKUP:/backup:ro" \
  -e RCLONE_CONFIG_GARAGE_TYPE=s3 -e RCLONE_CONFIG_GARAGE_PROVIDER=Other \
  -e RCLONE_CONFIG_GARAGE_ENDPOINT=http://garage:3900 -e RCLONE_CONFIG_GARAGE_REGION=garage \
  -e RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID=GKdeadbeefdeadbeefdeadbeef \
  -e RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  rclone/rclone sync /backup/objects garage:lekto-dev
```

Then **Lekto: Start** and **Lekto: Rebuild search index**. `rclone sync` makes the target equal
to the source: a restore removes objects that are not in the backup. The Garage key above is the
fixed development key from `compose.yml`.

## Upgrading Postgres

Each major version of Postgres has a volume of its own (`postgres-data-18`): from version 18 the
image keeps its data below `/var/lib/postgresql/<major>/`, and a new major version cannot read
the files of the one before. Raising the major version in `compose.yml` (a new image and a new
volume name) therefore starts with an empty database; take the data along by a dump. With Lekto
stopped (**Lekto: Stop**), before the new version starts, from the devcontainer or the host:

```sh
NEW=<tag>   # the image's tag of the new version, as in compose.yml
mkdir -p data/postgres-upgrade && cd data/postgres-upgrade
docker run --rm --network lekto-dev_default -e PGPASSWORD=lekto postgres:$NEW \
  pg_dumpall -h postgres -U lekto --globals-only > globals.sql
for db in lekto_dev; do  # and any other database worth keeping
  docker run --rm --network lekto-dev_default -e PGPASSWORD=lekto postgres:$NEW \
    pg_dump -h postgres -U lekto -Fc $db > $db.dump
done
```

Then start the new version (rebuild the devcontainer, or `docker compose -p lekto-dev -f
compose.yml up -d --no-deps postgres` in `.devcontainer/`) and load the dump:

```sh
docker exec -i lekto-dev-postgres-1 psql -U lekto -d postgres -q < globals.sql  # "lekto exists" is fine
docker exec lekto-dev-postgres-1 createdb -U lekto -O lekto lekto_dev
docker exec -i lekto-dev-postgres-1 pg_restore -U lekto -d lekto_dev --no-owner --role=lekto < lekto_dev.dump
```

`uv run lekto --env-file /dev/null --config ../.devcontainer/dev.local.yaml check-schema` in `backend/` confirms the
schema. The old volume (`lekto-dev_postgres-data` up to Postgres 17) stays as it was until you
remove it (`docker volume rm lekto-dev_postgres-data`). The databases of the tests
(`lekto_test_*`) need no copy. The folder `data/` is ignored by Git.

## pylekto, the Home Assistant integration, the presets and the vault

Five repositories sit side by side, independent of each other: `lekto`, `pylekto`,
`lekto-homeassistant`, the presets `lekto-presets` and the knowledge vault `lekto-knowledge`
(private). Before every start of the container, `siblings.sh` (the `initializeCommand`, on the
host) clones what is missing next to this repository (the vault with the host's Git credentials; a
clone that failed is tried again at the next start), moves a vault still checked out at
`lekto/.knowledge` next to it once, and links `.knowledge` in each of the four projects to it
(`../lekto-knowledge`, ignored by lekto's `.gitignore` and the siblings' `.git/info/exclude`):
one checkout of the vault for all of them. `compose.yml` mounts them at `/workspaces/pylekto`,
`/workspaces/lekto-homeassistant`, `/workspaces/lekto-presets` and `/workspaces/lekto-knowledge`.
They keep their own pull requests, `CLAUDE.md` and checks; File › Open Workspace from File ›
`lekto.code-workspace` shows all five side by side. Claude Code may work in them (`.claude/settings.json`). The links are symbolic
links: on Windows, run the container from WSL.

Each uv project gets an environment of its own: the container's `uv` (`.devcontainer/uv`, the real
binary in `/usr/local/lib/uv`) picks it by the project, the backend's `/home/vscode/.venv`, that
of every other uv project below `/workspaces` in `/home/vscode/.venvs/<its path, - for />`
(`lekto-migration`, `pylekto`, `lekto-homeassistant`).
`post-create.sh` sets them all up when the container is created; the siblings use their own
Python (`.python-version`), which uv fetches. It installs Chromium for the web UI's end-to-end tests
too, with the system libraries it needs (`playwright install --with-deps chromium`, as CI does), so
that Playwright runs in the container.

## Without VS Code

Every task is a shell command (`.vscode/tasks.json`). Lekto's commands are `lekto` (`lekto --help`
lists them); `--env-file /dev/null --config ../.devcontainer/dev.local.yaml` gives them the
settings of the development instance instead of the test settings the container's environment
holds, for example

```sh
cd backend
uv run lekto --env-file /dev/null --config ../.devcontainer/dev.local.yaml api      # and `worker` in a second terminal
uv run lekto --env-file /dev/null --config ../.devcontainer/dev.local.yaml reindex
```

Without `--env-file /dev/null`, the container's variables win over the file; without either,
`lekto` works on the tests' database, bucket and index.

## Audit

`.devcontainer/audit.sh` (the task "Lekto: Audit") checks what CI does not: the security of the
GitHub workflows (zizmor, offline) and known vulnerabilities in the locked runtime dependencies
of the backend and the migration client (pip-audit) and in those of the web UI (pnpm audit). It
needs the network and fetches the tools with `uvx` at the versions it names, which Renovate
raises; nothing of it enters a project. Run it by hand, for example before a release; it exits
with 1 if a tool found something.
