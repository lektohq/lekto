# Move from Paperless-ngx

The migration client `lekto-migration` takes a Paperless-ngx archive over into Lekto. It reads
Paperless through its REST API and writes into Lekto through Lekto's; it needs no access to
either database. Run it as often as you like: a second run creates nothing twice and aligns what
changed in Paperless since.

A migration is an upload like any other: Lekto reads every original itself (a page's own text
layer stays, another program's invisible one is replaced, images are read), the migration plan
brings the classification, and Lekto's rules run as usual. What becomes of each user,
correspondent, document type, tag, custom field and storage path, you decide in the plan
([The migration plan](plan.md)).

Not taken over: Paperless' text (Lekto reads every document itself), notes (counted at each
document), history, share links, saved views, workflows, mail rules and accounts, matching
rules, documents in the trash and further versions of a file. Files Lekto does not take
(anything but PDF, JPEG, PNG, TIFF and mails stored as `.eml`) are listed with the reason.

## What you need

- Lekto running and reachable, set up as far as you like (rules, fields of types).
- An API token of a Paperless user who sees every document.
- An API token of a Lekto admin with **Read and write**, made in **Settings › API tokens**
  ([API tokens](../connect/api-tokens.md)).
- The image `ghcr.io/lektohq/lekto-migration` of the same version as Lekto (below).

## Run it

In `docker/`, next to the stack ([Install](../start/install.md)), `compose.migration.yml` adds
the client to it, so it reaches Lekto as `http://lekto:8000`. Put the addresses and the tokens in
`.env`:

```sh
LEKTO_MIGRATION_PAPERLESS_URL=http://host.docker.internal:8000   # as the container sees it
LEKTO_MIGRATION_PAPERLESS_TOKEN=...
LEKTO_MIGRATION_LEKTO_TOKEN=...
```

`host.docker.internal` is the host, also on Linux; a Paperless in another Compose stack is
reached by an address of that host or a shared network. The plan, the state and the reports stay
in `./migration`:

```sh
mkdir migration
M="-f compose.yml -f compose.migration.yml"   # with the files your stack runs from
docker compose $M run --rm migration plan      # write migration/migration-plan.yaml; edit it
docker compose $M run --rm migration check     # what would happen; nothing is written
docker compose $M run --rm migration prepare   # create the master data in Lekto
docker compose $M run --rm migration run       # take the documents over
```

The client runs as `1000:1000`; for another owner of `./migration`, set `user` of the service
`migration`. The tokens come from the environment only and are never written to the plan, the
state or the reports; the client's variables: [Configuration](../reference/configuration.md#the-migration-client).

## The phases

| Command | What it does |
| --- | --- |
| `plan` | reads Paperless and Lekto and writes the migration plan: what is taken over, and how. Run again, it adds what is new in Paperless and marks what is gone; what you wrote stays. |
| `check` | the cold run: writes nothing. Lists what `prepare` would create and, for every document, what it becomes and where each value comes from; for a migrated one, whether Lekto differs and what aligning would change. With `--download` it also downloads the originals and checks them: checksum, type by content, duplicates. |
| `prepare` | creates in Lekto what the plan needs: users, contacts, document types, tags with their hierarchy, contact and type groups, fields with their options, shared spaces with their members. Needed before `run`; in between, set Lekto up as you like. |
| `run` | takes the documents over and aligns the migrated ones ([After the migration](after.md)). It refuses while the plan lacks Paperless objects (run `plan`) or Lekto lacks what the plan names (run `prepare`). Ctrl-C stops cleanly; run it again to continue. |

`plan`, `prepare` and `run` show what they will do and ask first; without a terminal, `--yes`
answers for you.

Options of every command:

| Option | Default | Meaning |
| --- | --- | --- |
| `--plan FILE` | `migration-plan.yaml` | the migration plan |
| `--state FILE` | `migration-state.sqlite` | the state file |
| `--report-dir DIR` | `migration-reports` | where the reports go |
| `--limit N` | all | only the first N selected documents, for a try |
| `--concurrency N` | `4` | documents at a time |

`run` has two more: `--pipeline-timeout SECONDS` (3600) is how long it waits for Lekto to
process an upload before it counts the document as failed, and `--reupload` uploads documents
deleted in Lekto again.

## Which client for which Lekto

Each release of Lekto comes with the client of its version: use the same tag for both
([Tags](../run/container.md#tags)). With an older Lekto, or one whose API the client cannot read,
every command stops before it reads or writes anything and names the Lekto it needs. A newer
Lekto gets a warning and the command goes on; what that Lekto refuses is reported as usual, and
the client of its release is the safer choice.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | fine |
| `1` | problems or failed documents, or nothing written |
| `2` | cannot go on: a wrong token, a server out of reach, an older Lekto, a plan that cannot be used, a phase missing |
| `130` | stopped |
