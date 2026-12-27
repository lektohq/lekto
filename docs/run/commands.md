# Commands

`lekto` is Lekto's command line. In the image, run it through `lekto-run`, which runs it as
`PUID`:`PGID` like the services; `lekto` itself stops when it runs as root. In `docker/`:

```sh
docker compose exec lekto lekto-run lekto check
docker compose exec lekto lekto-run lekto --help          # the commands
docker compose exec lekto lekto-run lekto train --help    # the options of one
```

With separate containers ([Roles](../start/setups.md#roles)), run them in any one: they all
have the same environment. Options follow their command. A command that fails exits with
status 1, with the message on stderr when the configuration does not let it work, otherwise in the
log.

## Configuration and database

| Command | What it does |
| --- | --- |
| `check` | validates the configuration and prints it without secrets; the default command. With `--environment` it also prints the values the image's scripts go by, as `NAME=value` lines. |
| `migrate` | brings the database to the newest schema. The container does it at every start (with the roles `all` and `api`). |
| `check-schema` | exits with 0 if the database is at the newest schema of this version, otherwise 1. With `--wait SECONDS` it keeps looking for that long. It never changes the database. |

## Catching up

Lekto does all of this by itself for new documents. These commands catch up on the documents
from before, mostly after an update whose release notes ask for it ([Updating](updating.md)).
Most of them only queue jobs and return; the worker does the jobs, and **System › Jobs** shows
how many wait. A document already queued is not queued twice.

| Command | What it does | In the web UI |
| --- | --- | --- |
| `reindex` | rebuilds the search index from the database and the files, in the foreground, with progress. The search keeps working meanwhile, by words only, and with many documents it takes hours. Needed after a change of the embedding model and after a restore; not while a rebuild from the web UI runs. Needs Meilisearch. | **System › Search index › Rebuild** |
| `render-pages` | queues the page images of every document from before Lekto rendered them. The preview needs them, and the vision language model reads them. | **System › Jobs › Maintenance › Render missing page images** |
| `read-facts` | queues reading the facts of every document with a text again: the codes on its pages, its identifiers, invoice and file numbers, and whose the IBANs are. | **System › Jobs › Maintenance › Read facts again** |
| `relate` | queues finding the relations of every document not being processed, both ways. Relations people set or rejected stay. Run it after `read-facts`. | **System › Jobs › Maintenance › Find relations again** |
| `fetch-logos` | queues fetching the logo of every contact without one that has a domain entered; a failed fetch is not tried again. Needs `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED=true` ([Network](network.md#logos-of-contacts)). | **System › Jobs › Maintenance › Fetch logos** |
| `reparse` | queues reading the text of every document again; the search index takes up the new texts. Train the classifier afterwards. | |
| `train` | trains the classifier from the confirmed documents now, in the foreground, and learns identifiers of contacts from them. The worker trains by itself once enough documents were confirmed. | **System › Classifier › Train now** |

## Others

| Command | What it does |
| --- | --- |
| `calibrate` | measures on the confirmed documents from which threshold the classifier, and from which least similarity the similar documents, name a contact, type, topic or space rightly in at least 98 % of the cases. It writes a report with numbers only, `calibration.md` or the file of `--output FILE`. It only reads: it trains a model in memory on four fifths of the documents and tests it on the rest. It takes as long as a training. |
| `presets` | `presets check DIR` checks the preset files below `DIR` as `lektohq/lekto-presets` holds them, `<kind>/<language>/<name>.yaml` (kind one of `document-types`, `fields`, `lenses`, `rules`, `tags`, `webhooks`; language `de` or `en`): that each can be read as an import reads it, has only settings it knows with values Lekto would save, and holds what it names (a type, tag, field, webhook or lens; contacts, spaces, users, mailboxes and intake folders stand by name), a field a type's title pattern writes being one of the type's; and, on trial in an empty Lekto in memory, that an import takes each of its things. Each problem is a line `file:line: problem`; it exits with 1 if there is one. It needs no configuration. |
| `vapid-key` | prints a new private key for notifications, the value of `LEKTO_PUSH_VAPID_PRIVATE_KEY` ([Network](network.md#notifications)). It needs no configuration. |

To read the report of `calibrate`, write it where the container can and copy it out:

```sh
docker compose exec lekto lekto-run lekto calibrate --output /tmp/calibration.md
docker compose cp lekto:/tmp/calibration.md .
```

`--config FILE` before or after the command names the configuration file in place of
`LEKTO_CONFIG_FILE` ([The configuration file](../reference/configuration.md#the-configuration-file)).
Outside the image, `--env-file FILE` before the command takes the settings from a file of
`KEY=value` lines instead of the environment.
