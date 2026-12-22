# Updating

Read the release notes first: during the beta a release can change the REST API, the
configuration, the database and the stored data. **System** tells when a newer version is out
([Network](network.md#updates)).

```sh
docker compose pull
docker compose up -d
```

Use the same `-f` files as for the stack. The API container migrates the database before it
starts. A migration cannot be undone: back up first ([Backup and restore](backup.md)). With
separate containers, update the API container first: a worker that starts waits for the newer
schema, and a database migrated by a newer image is refused by an older one.

To stay on a version, name its tag in place of `latest` ([Tags](container.md#tags)).

## The Compose examples

With the examples of `docker/`, take the files of the release you update to in place of your
copies (`git pull`, keeping your own changes) before `docker compose up -d`. They pass the values
of `.env` on under the names of that release: a value `.env` keeps under an earlier name is not
passed on, and nothing says so. Rename such variables in `.env` as `.env.example` names them
now. After 0.20.2 these three got new names:

| In `.env` now | Without it |
| --- | --- |
| `LEKTO_UI_SHORTCUT_URL` | the web UI offers no shortcut |
| `LEKTO_STORAGE_S3_ACCESS_KEY_ID` | `compose.s3.yml` stops: "set … in .env" |
| `LEKTO_STORAGE_S3_SECRET_ACCESS_KEY` | `compose.s3.yml` stops: "set … in .env" |

Their earlier names are in [Renamed variables](../reference/configuration.md#renamed-variables).

## After an update

A release whose update needs more says so in its release notes, for example:

- a changed search index: `lekto reindex`;
- the documents from before to be read again: `lekto read-facts`, then `lekto relate`;
- a new training of the classifier: `lekto train`, or **Train now** in
  **System › Classifier**.

What each command does and how long it takes: [Commands](commands.md).

A renamed or split variable stops the start with a message that names the new ones
([Renamed variables](../reference/configuration.md#renamed-variables)).

## Meilisearch

A newer Meilisearch does not start on the data an older one wrote. The Compose examples and the
Helm chart set `MEILI_UPGRADE_DB=true`, so that it upgrades its data in place when its version
changes. If that ever fails, or for a Meilisearch without the setting: stop it, remove its volume
(`meilisearch-data`) and start it again. Lekto sets the index up anew, and `lekto reindex` fills it
from the database; the index holds nothing Lekto does not have.
