# Backup and restore

Back up the *database* and the *files* (the originals and what Lekto made of them). Not the
search index: it is derived, and `lekto reindex` rebuilds it after a restore. Keep the secrets,
`LEKTO_SECRET_KEY` above all, in your password manager, not only in the backup.

Back up the database first, then the files. The originals never change (their name is the SHA-256
of their content), so files that came in after the database copy are only unused; the other order
could leave documents without a file. What Lekto made of an original (archive PDF, text, preview,
page images) is written again when the document is processed again, so a copy of an older state
is still usable.

The database also holds the id of the instance (`instance_id`): a restore keeps it, so Home
Assistant finds the same instance again. A copy of the database on a second instance has the same
id, and Home Assistant takes both for one.

Test a restore before you need it.

## SQLite and file system

Do not copy `lekto.db` while Lekto runs: the newest changes may still be in `lekto.db-wal`. Use
SQLite's backup, which the image's Python provides. In `docker/`, with `compose.yml`:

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

Restore into an empty or existing stack (the database and the files in the volume are replaced):

```sh
docker compose down                                          # keeps the volumes
docker run --rm -v lekto_lekto-data:/data -v "$PWD/backup:/backup:ro" alpine:3.24.2 sh -c '
  rm -rf /data/lekto.db /data/lekto.db-wal /data/lekto.db-shm /data/objects &&
  cp /backup/lekto.db /data/lekto.db && cp -a /backup/objects /data/objects &&
  chown -R 1000:1000 /data'                                  # PUID:PGID
docker compose up -d
docker compose exec lekto lekto-run lekto reindex            # rebuild the search index
```

## Postgres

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

## S3 (Garage)

With `compose.s3.yml` the files are in Garage's two volumes. Copy them with Garage stopped (a
consistent copy of its metadata), and restore them into a stack with the same `.env` (Garage's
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

Another S3 server or an external Postgres: use their own tools (`pg_dump`, `rclone sync`); the
order stays the same.
