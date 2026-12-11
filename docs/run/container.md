# The container

Lekto is one image, `ghcr.io/lektohq/lekto`, that runs the API, the worker or both
([Roles](../start/setups.md#roles)). The migration client is an image of its own,
`ghcr.io/lektohq/lekto-migration` ([Move from Paperless-ngx](../migration/index.md)).

## Tags

| Tag | Points to |
| --- | --- |
| a version (`0.20.0`) | that release |
| `beta` | the newest beta: a version below 1.0, or one with a pre-release such as `1.2.0-beta.1` |
| `stable` | the newest stable release |
| `latest` | the newest stable release; while there is none, the newest beta |

The examples use `latest`. To stay on a version, name its tag instead. Releases up to 0.15.4
were published as `ghcr.io/tb1337/lekto` and `ghcr.io/tb1337/lekto-migration`; those names get no
new version.

## User and volume

The container starts as root, but every Lekto process (the check of the configuration, the
migration, API, worker and the OCR they start) runs as `PUID`:`PGID`, by default `1000:1000`;
`0` is refused. At start the container makes that user the owner of `/data` (and of the paths
in `LEKTO_DB_SQLITE_PATH` and `LEKTO_STORAGE_PATH`).

- `/data` is Lekto's volume: the SQLite database `/data/lekto.db` and the files
  `/data/objects`. With Postgres and S3 it stays empty.
- SQLite needs a local disk, never a network share. A share that does not allow `chown` stops
  the start with that message: set the owner on the share instead.
- Files restored into the volume as root belong to `PUID`:`PGID` again only once you give them
  to that user ([Backup and restore](backup.md) does).

Commands of Lekto run in the container through `lekto-run`, as `PUID`:`PGID` like the services
([Commands](commands.md)):

```sh
docker compose exec lekto lekto-run lekto check
```

## Intake folders

An intake folder ([Adding documents](../use/adding.md#folder)) is a folder in the container: mount
it as a volume of its own, such as at `/inbox`, into the API (it checks the path) and into every
worker (they read it). `PUID`:`PGID` needs to read and write in it, to delete or move the files
it took.

```yaml
volumes:
  - lekto-data:/data
  - /srv/scans:/inbox
```

A folder and its targets keep out of Lekto's own data: Lekto refuses one that lies in the stored
files (`LEKTO_STORAGE_PATH`), the SQLite database (`LEKTO_DB_SQLITE_PATH`), the configuration
file or a file of a secret, or holds one of them, such as `/data` in the image.

A share on the network, SMB or NFS, the host mounts, and Lekto sees it as a folder; Lekto itself
speaks neither. With Docker the share can also be a volume of its own, mounted as `scans:/inbox`:

```yaml
volumes:
  scans:
    driver: local
    driver_opts:
      type: cifs
      device: //nas.example/scans
      o: username=scanner,password=${SCANS_PASSWORD},uid=1000,gid=1000
```

A scanner that writes to a share often writes the file in pieces: Lekto takes a file only once it
has stood still for two looks and at least 30 seconds.

Lekto follows no link inside an intake folder or its targets: it leaves out links when it reads,
and does not move a file where a link stands in place of `done/`, `failed/` or a folder below
them; the file stays and the folder names the link. The folder's path and an absolute target
may be links, as you set them up.

An absolute target on another mount gets a copy of the file, and the file is then deleted. Lekto
copies only a file it may delete, and leaves no copy behind where that fails: a folder it may
only read keeps its files, and the target gets none, however often Lekto tries again.

## Health

The image has a Docker health check, every 30 seconds, with 120 seconds to start:

- The API is healthy while `GET /api/v1/health` answers `ok` or `degraded`; `unavailable` (a
  database or object store it cannot reach) is not.
- The worker is healthy while its service has been up for ten seconds and no longer waits for the
  database's schema. A worker that hangs but still runs is not detected.

Compose's `depends_on` can wait for it with `condition: service_healthy`. The check asks the API
where `LEKTO_API_HOST` and `LEKTO_API_PORT` put it.

## Logs

Every service writes to the container's output (`docker compose logs lekto`), as JSON by default
(`LEKTO_LOG_FORMAT=console` for reading it yourself); the health check's requests are left out.
If the start fails (an invalid configuration, a failed migration), the container stops with exit
code 1, and the reason is the last line of the log.

## Waiting for work

Lekto does not poll for work. On Postgres a job starts within about 100 ms of its commit; on
SQLite, where API and worker are separate processes, a job the API queues starts within five
seconds, at once while the worker is busy. An idle installation costs Postgres about six trivial
statements a minute.

## Stopping

`docker stop` stops API and worker together. The API ends its event streams and gives requests
10 seconds; the worker takes no new jobs and gives running ones `LEKTO_WORKER_SHUTDOWN_TIMEOUT`
before it hands them back to run again later. Three values fit together:

| | Default | Rule |
| --- | --- | --- |
| `LEKTO_WORKER_SHUTDOWN_TIMEOUT` | 30 s | |
| `S6_SERVICES_GRACETIME` | 40000 ms | at least the worker's timeout plus 10 s, else the service is killed |
| `stop_grace_period` (Compose), `docker stop -t` | 60 s | above `S6_SERVICES_GRACETIME`, else Docker kills the container |

Raise all three together. An idle container stops in about two seconds with exit code 0. A
migration of the database cannot be interrupted: `docker stop` waits for it up to
`stop_grace_period`, then kills it, and the migration, one transaction, is rolled back.
