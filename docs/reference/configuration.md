# Configuration

Lekto is configured with environment variables and, below them, an optional configuration
file. Every variable starts with `LEKTO_`; in the file a setting goes by the same name without
it. This page lists them all, with their defaults, the values they take and what they do.

- [How the variables are read](#how-the-variables-are-read) ·
  [The configuration file](#the-configuration-file)
- [The least a production setup sets](#the-least-a-production-setup-sets)
- Lekto: [Services and logs](#services-and-logs) · [Database](#database) ·
  [Object store](#object-store) · [API and web UI](#api-and-web-ui) ·
  [Sign-in and sessions](#sign-in-and-sessions) · [OpenID Connect](#openid-connect) ·
  [Webhooks](#webhooks) · [MCP](#mcp) · [Worker](#worker) · [OCR and mail](#ocr-and-mail) ·
  [Search](#search) · [Language model](#language-model) · [Embeddings](#embeddings) ·
  [Vision model](#vision-model) · [Classification](#classification) ·
  [Notifications](#notifications) · [Logos](#logos) ·
  [Rules and templates](#rules-and-templates) · [Locale](#locale)
- [The image](#the-image) · [The migration client](#the-migration-client) ·
  [Renamed variables](#renamed-variables)

## How the variables are read

- Invalid or contradictory values stop the start with a message that names every variable
  concerned; with a configuration file, a contradiction names the key in the file too
  (`LEKTO_API_FORWARDED_ALLOW_IPS (api.forwarded_allow_ips in the file)`). `lekto check` (in the
  image: `lekto-run lekto check`) prints the effective configuration, secrets masked. A `LEKTO_`
  variable that matches no setting is logged as a warning (usually a typo); a variable that was
  renamed or split is an error that names the new ones (`LEKTO_CLASSIFIER_THRESHOLD` became one
  per field).
- A secret (*secret* below) can also come from a file: `LEKTO_<NAME>_FILE=/run/secrets/…`
  (Docker secrets). The file's content, without one trailing newline, is the value. Setting both
  `LEKTO_<NAME>` and `LEKTO_<NAME>_FILE` is an error. In the image the files must be readable by
  `PUID`:`PGID`.
- Surrounding whitespace is removed, a blank value counts as not set, and
  choices ignore case (`LEKTO_DB_TYPE=Postgres` works).
- Variables of the other variant (`LEKTO_DB_HOST` with `LEKTO_DB_TYPE=sqlite`) are not
  required, but must still be well-formed if set.
- `lekto --env-file FILE …` takes the `LEKTO_` variables of
  a file of `KEY=value` lines in place of the environment's; `--env-file /dev/null` clears them,
  so that only the configuration file counts (the development instance in the devcontainer, see [.devcontainer/README.md](https://github.com/lektohq/lekto/blob/main/.devcontainer/README.md)).

The column Role says which service reads a variable: `API`, `Worker` or `both`. A container with
`LEKTO_ROLE=all` (the default) needs them all; separate API and worker containers need only
theirs, the connection and storage settings in both. Separate containers set a variable of both
alike, `TZ` too: System › Configuration marks where the worker's value is not the API's.

The column Values names what a variable takes:

| Values | Means |
| --- | --- |
| `a`, `b` | one of these words |
| `true`, `false` | a switch (`1`/`0`, `yes`/`no`, `on`/`off` work too) |
| `1–64` | a number in this range, both ends included |
| more than 0, at most 1 | a number above 0 and up to 1 |
| duration | seconds (`30`, `1.5`) or ISO 8601 (`PT1H`, `P7D`); always more than 0 |
| size | bytes (`1048576`) or with a unit (`50MB`, `100MiB`, `1GiB`) |
| URL | `http://` or `https://`, e.g. `http://ollama:11434/v1`; a user and password in it are masked in logs, messages and the web UI |
| path | a path in the file system of the container |
| text | any text |
| *secret* | also as `LEKTO_<NAME>_FILE` (in the file `<name>_file`); never shown in logs or by `lekto check` |

## The configuration file

`LEKTO_CONFIG_FILE=/etc/lekto/lekto.yaml` or `lekto --config FILE` names a file in YAML
(`.yaml`, `.yml`), TOML (`.toml`) or JSON (`.json`). It sets what the environment does not: a
variable that is set wins over the file, the file over the default.

A key is a variable's name without `LEKTO_`, in any case. Sections are joined with `_`, so both
of these set `LEKTO_DB_PORT`, `LEKTO_OCR_LANGUAGES` and
`LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED`:

```yaml
db:
  port: 5433
ocr:
  languages: [deu, eng]
master_data:
  contact:
    logo_fetch_enabled: true
```

```toml
db_port = 5433
ocr_languages = ["deu", "eng"]

[master_data.contact]
logo_fetch_enabled = true
```

The web UI names each setting so, its sections and its name joined with dots: `db.port`,
`ocr.languages`, `master_data.contact.logo_fetch_enabled`. A section has subsections where its
settings come in variants or kinds: `db.sqlite`, `storage.s3`, `llm.anthropic`,
`vision.anthropic` and `master_data.contact`. A file
may nest a setting otherwise (`storage: {s3_bucket: …}`, or flat as `storage_s3_bucket`); it is
the same setting.

- A value is read as the variable's text would be, by the rules above. YAML resolves no types:
  `no` is the text `no` (a switch that is off), `3.10` stays `3.10`. A number or switch of TOML
  or JSON counts as written. An empty value or `null` counts as not set, a section with all its entries
  commented out too.
- The settings of several values take a list as well: `ocr_languages` and `search_locales`
  (joined with `+`), `pdf_separator_codes`, `master_data_contact_free_mail_domains` and
  `api_forwarded_allow_ips` (with `,`),
  `oidc_scopes` (with a space).
- A secret stands in the file, or `<name>_file: /run/secrets/…` names a file of its own, read as
  `LEKTO_<NAME>_FILE` is; both is an error. A file that holds a secret and that every user of
  the machine can read is warned about: let only Lekto's user read it (`chmod 600`), or name
  files of the secrets.
- A setting named twice stops the start, in YAML and JSON as in TOML: two blocks `db:`, or
  `db: {host: …}` beside `db_host`.
- A key that is no setting stops the start and names the likeliest one meant; where that is
  `role`, which only the environment sets, it names `LEKTO_ROLE` too. A renamed one names its
  new name ([Renamed variables](#renamed-variables)). A setting a later version removes is only
  warned about.
- `role` is no key of the file: the role is set as `LEKTO_ROLE` only, and a file that names it
  stops the start.
- A relative path is taken from the working directory, as in a variable.
- `lekto check` logs the file and which settings came from it and which from the environment.
  Admins see the same in the web UI, under System › Configuration, for the API and the worker
  side by side ([The system page](../use/system.md#configuration)).

In the image, mount the file read-only and name it in `LEKTO_CONFIG_FILE`; it must be readable
by `PUID`:`PGID`. The image sets `LEKTO_DB_SQLITE_PATH`, `LEKTO_STORAGE_PATH` and `LEKTO_UI_DIR`
as variables, so the file does not change them: set those in the environment.
[docker/lekto.example.yaml](https://github.com/lektohq/lekto/blob/main/docker/lekto.example.yaml)
is a start; [docker/compose.yml](https://github.com/lektohq/lekto/blob/main/docker/compose.yml)
and, for the API and the worker alike,
[docker/compose.postgres.yml](https://github.com/lektohq/lekto/blob/main/docker/compose.postgres.yml)
have the lines to uncomment.

## The least a production setup sets

```sh
LEKTO_SECRET_KEY_FILE=/run/secrets/lekto_secret_key    # openssl rand -base64 32
LEKTO_ADMIN_USERNAME=admin
LEKTO_ADMIN_PASSWORD_FILE=/run/secrets/lekto_admin_password
LEKTO_API_FORWARDED_ALLOW_IPS=172.18.0.10                  # the reverse proxy in front of Lekto
LEKTO_PUBLIC_URL=https://lekto.example.org
LEKTO_MEILISEARCH_URL=http://meilisearch:7700
LEKTO_MEILISEARCH_API_KEY_FILE=/run/secrets/meili_master_key
LEKTO_LLM_BASE_URL=http://ollama:11434/v1
LEKTO_LLM_MODEL=qwen3:8b
LEKTO_EMBEDDING_BASE_URL=http://ollama:11434/v1
LEKTO_EMBEDDING_MODEL=snowflake-arctic-embed2
LEKTO_EMBEDDING_DIMENSIONS=1024
```

Without Meilisearch there is no search; without a language model documents wait yellow for a
person; without embeddings the search finds words only. The Compose examples show complete
setups ([Install](../start/install.md), [Choose a setup](../start/setups.md)).

## Services and logs

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_ROLE` | both | `all` | `all`, `api`, `worker` | Which services run in this container (the image's s6 scripts read it); see [Roles](../start/setups.md#roles). Only as a variable: the configuration file cannot set it |
| `LEKTO_LOG_FORMAT` | both | `json` | `json`, `console` | `console` for people, `json` for log collectors |
| `LEKTO_LOG_LEVEL` | both | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` | The least important messages logged |

## Database

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_DB_TYPE` | both | `sqlite` | `sqlite`, `postgres` | SQLite for one container, Postgres for several or for size |
| `LEKTO_DB_SQLITE_PATH` | both | `data/lekto.db`; image: `/data/lekto.db` | path | SQLite only; on a local volume (WAL), never a network share |
| `LEKTO_DB_HOST` | both | – | text | Postgres only, required |
| `LEKTO_DB_PORT` | both | `5432` | 1–65,535 | Postgres only |
| `LEKTO_DB_NAME` | both | – | text | Postgres only, required |
| `LEKTO_DB_USER` | both | – | text | Postgres only, required |
| `LEKTO_DB_PASSWORD` | both | – | text, *secret* | Postgres only, required |
| `LEKTO_DB_SSL_MODE` | both | – | `disable`, `allow`, `prefer`, `require`, `verify-ca`, `verify-full` | Postgres only: TLS to the database, as libpq's `sslmode`. Unset, the driver's default holds (`prefer`, or `PGSSLMODE`): encrypted if the server offers it, unchecked. For a database on another host, `verify-full` |
| `LEKTO_DB_SSL_ROOT_CERT` | both | – | path | Postgres only, with `verify-ca` or `verify-full`: the root certificate that signed the server's; unset, the system's trusted ones |

## Object store

Originals, archive PDFs, page images and the classifier's models.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_STORAGE_TYPE` | both | `filesystem` | `filesystem`, `s3` | A directory or an S3 bucket |
| `LEKTO_STORAGE_PATH` | both | `data/objects`; image: `/data/objects` | path | File system only |
| `LEKTO_STORAGE_S3_ENDPOINT_URL` | both | – | URL | S3 only, required, e.g. `http://garage:3900` |
| `LEKTO_STORAGE_S3_REGION` | both | `us-east-1` | text | S3 only |
| `LEKTO_STORAGE_S3_BUCKET` | both | – | text | S3 only, required |
| `LEKTO_STORAGE_S3_ACCESS_KEY_ID` | both | – | text, *secret* | S3 only, required |
| `LEKTO_STORAGE_S3_SECRET_ACCESS_KEY` | both | – | text, *secret* | S3 only, required |
| `LEKTO_STORAGE_S3_PATH_STYLE` | both | `true` | `true`, `false` | Path-style addressing (Garage needs it) |

## API and web UI

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_API_HOST` | API | `0.0.0.0` | text | Where the API listens |
| `LEKTO_API_PORT` | API | `8000` | 0–65,535 | `0`: the operating system picks a free port, which the log line `api started` names (for tests; the image's health check needs a fixed port) |
| `LEKTO_API_MAX_UPLOAD_SIZE` | both | `100MiB` | size | Largest upload, and largest attachment of a fetched mail and file of an intake folder; a reverse proxy's body limit must allow it |
| `LEKTO_API_MAX_REQUEST_SIZE` | API | `1MiB` | size | Largest body of every other request (JSON); larger ones get `413` |
| `LEKTO_UI_DIR` | API | –; image: `/opt/lekto/ui` | path | The built web UI (`web/build`), served below `/ui`; `/` leads there. Must contain `index.html`; unset serves the API only |
| `LEKTO_API_FORWARDED_ALLOW_IPS` | API | –; required with `LEKTO_SESSION_COOKIE_SECURE=true` | text | Reverse proxies whose `X-Forwarded-For` is trusted, comma-separated. Secure cookies mean a TLS-terminating proxy in front of Lekto: name its address, or the per-source throttle of sign-ins sees only the proxy. `*` only if the proxy sets the header itself, replacing what clients send |
| `LEKTO_UI_SHORTCUT_URL` | API | – | text | The iCloud link of the shortcut "An Lekto senden" for iPhone, iPad and Mac ([shortcut.md](../use/shortcut.md)): the web UI offers to set it up there. `https://` only. Unset, the web UI shows nothing of the shortcut. The Compose examples' `.env.example` carries the current link |

## Sign-in and sessions

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_SECRET_KEY` | both | required | text, *secret* | 32 bytes, base64 (`openssl rand -base64 32`). Encrypts TOTP secrets, webhook secrets and header values, the passwords of mailboxes, their client secrets and their access at the provider, and the values and conditions that addresses name by reference (`?conditions=`, `POST /identifiers/refs`); for a while also the request of a [task](../connect/tasks.md) and a sign-in at the identity provider or at a mailbox's provider that is under way. The links to the files of a task are signed with it. The worker decrypts what it needs to send and fetch. Sessions do not depend on it. Keep it: if it is changed or lost, none of this can be read any more, links and bookmarks with such a reference no longer open, and whoever is signed in stays signed in. The development key from the repository is refused with secure cookies |
| `LEKTO_ADMIN_USERNAME` | API | – | text | The first admin, created at API start while there is no active admin; set together with the password |
| `LEKTO_ADMIN_PASSWORD` | API | – | text, *secret* | See `LEKTO_ADMIN_USERNAME` |
| `LEKTO_SESSION_IDLE_TIMEOUT` | both | `P1D` | duration | A session ends when unused this long; the worker's cleanup removes such sessions |
| `LEKTO_SESSION_MAX_AGE` | API | `P30D` | duration | A session ends this long after sign-in; not shorter than the idle timeout |
| `LEKTO_SESSION_COOKIE_SECURE` | API | `true` | `true`, `false` | `false` only for development over plain HTTP: the session cookie loses `Secure` |
| `LEKTO_PUBLIC_URL` | both | – | URL | Where browsers and webhook consumers reach Lekto (`https://lekto.example.org`); required with OpenID Connect, to [sign in a mailbox at its provider](../use/adding.md#sign-in-through-the-provider), with a rule step that asks a webhook and with a webhook that serves a model call (their consumers answer there); without it, webhook templates have no `link` |

## OpenID Connect

One provider, Authorization Code Flow with PKCE. Set issuer, client id and client secret together
or none, and register `<LEKTO_PUBLIC_URL>/api/v1/auth/oidc/callback` as redirect URI.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_OIDC_ISSUER` | API | – | text | An `https` URL without query, compared exactly |
| `LEKTO_OIDC_CLIENT_ID` | API | – | text | The client at the provider |
| `LEKTO_OIDC_CLIENT_SECRET` | API | – | text, *secret* | Its secret |
| `LEKTO_OIDC_SCOPES` | API | `openid profile email` | text | Scopes, separated by spaces; must contain `openid` |
| `LEKTO_OIDC_DISPLAY_NAME` | API | `Single sign-on` | text | The provider's name on the sign-in page |
| `LEKTO_OIDC_AUTO_CREATE` | API | `false` | `true`, `false` | Create a user at the first sign-in of an unknown provider account |
| `LEKTO_OIDC_USERNAME_CLAIM` | API | `preferred_username` | text | The ID token claim that names such a user |
| `LEKTO_OIDC_GROUPS_CLAIM` | API | – | text | The ID token claim that lists a user's groups. Set: at every sign-in through the provider, a linked user gets the [roles](../use/spaces.md#roles) named like their groups (regardless of case), and their roles change only there; a token without the claim names no groups, an overage or a claim without names leaves them as they are ([Single sign-on](../start/sign-in.md#single-sign-on)) |
| `LEKTO_OIDC_ADMIN_GROUP` | API | – | text | With `LEKTO_OIDC_GROUPS_CLAIM`: the group whose members are admins; the others are users. The last active admin stays one |

## Webhooks

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_WEBHOOK_MAX_PER_USER` | API | `20` | 1–1,000 | Webhooks a user may have |
| `LEKTO_WEBHOOK_SECRET_GRACE` | API | `P1D` | duration | How long the old secret still signs after renewing; the cleanup drops it afterwards |
| `LEKTO_WEBHOOK_TIMEOUT` | both | `10` | duration, 1–120 s | Time per delivery attempt (worker: the deliveries; API: the test send) |
| `LEKTO_WEBHOOK_MAX_ATTEMPTS` | Worker | `10` | 1–50 | Attempts per delivery |
| `LEKTO_WEBHOOK_RETRY_DELAY` | Worker | `30` | duration | Before the second attempt, doubling after, at most an hour |
| `LEKTO_WEBHOOK_DISABLE_AFTER` | Worker | `20` | 1–10,000 | Deliveries given up in a row until a webhook is paused |
| `LEKTO_WEBHOOK_CONCURRENCY` | Worker | `4` | 1–64 | Deliveries at the same time |
| `LEKTO_WEBHOOK_PRIVATE_TARGETS` | both | `admins` | `all`, `admins`, `none` | Whose webhooks may reach addresses that are not public: the own network, the machine itself. `admins`: only those of admins and of users whose [role](../use/spaces.md#roles) gives `manage:private_webhooks`; others reach public addresses. The API refuses such an address when a webhook is saved, the worker when it sends (after resolving the name); a refused delivery is dropped |

## MCP

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_MCP_ENABLED` | API | `true` | `true`, `false` | Serve the MCP server at `/api/v1/mcp` (tools for AI clients, API tokens as bearer) |
| `LEKTO_API_MAX_TEXT` | API | `20000` | 1,000–1,000,000 | Characters one `documents_text` call and one piece of `GET /documents/{id}/text` return at most |

## Worker

Background jobs, the delivery of events and the cleanup.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_WORKER_CONCURRENCY` | Worker | `2` | 1–64 | Jobs at the same time; OCR shares the CPU cores among them |
| `LEKTO_WORKER_POLL_INTERVAL` | Worker | `1` | duration | How often the worker looks for due jobs while no signal reaches it |
| `LEKTO_WORKER_SHUTDOWN_TIMEOUT` | Worker | `30` | duration | Time running jobs get to finish on SIGTERM; raise the image's grace times with it ([Stopping](../run/container.md#stopping)) |
| `LEKTO_PIPELINE_MAX_ATTEMPTS` | Worker | `3` | 1–20 | Attempts of a processing step that fails |
| `LEKTO_PIPELINE_RETRY_DELAY` | Worker | `30` | duration | Before its second attempt, doubling after |
| `LEKTO_EVENT_POLL_INTERVAL` | both | `1` | duration | How often the outbox is dispatched while no signal comes |
| `LEKTO_EVENT_MAX_ATTEMPTS` | both | `10` | 1–100 | Delivery attempts of an event per subscriber |
| `LEKTO_CLEANUP_INTERVAL` | Worker | `3600` | duration | Time between cleanups |
| `LEKTO_CLEANUP_RETENTION` | both | `P7D` | duration | Age from which finished jobs, delivered events and webhook log rows are removed (worker: the cleanup; API: the "kept since" in the summaries of jobs and of webhook deliveries) |
| `LEKTO_TRASH_DAYS` | both | `30` | 0–3,650 | Days a deleted document lies in the [trash](../use/trash.md) before the cleanup deletes it for good; `0`: two hours |

## OCR and mail

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_OCR_LANGUAGES` | Worker | `deu+eng` | text | Tesseract languages, joined by `+`; the image has German and English |
| `LEKTO_OCR_TIMEOUT` | Worker | `600` | duration | Time per document for OCR (OCRmyPDF) |
| `LEKTO_PDF_SEPARATOR_CODES` | Worker | `PATCHT` | text | Codes of separator sheets, comma-separated: a page with a bar or QR code whose whole text is one of them (in any case) splits a stack that comes in there, and is left out; empty: stacks are never split. Not for the migration, new versions or reprocessing |
| `LEKTO_MAIL_RENDER_TIMEOUT` | Worker | `120` | duration | Time per mail for setting it as a PDF (WeasyPrint, in a child process); a mail that needs longer fails its step |
| `LEKTO_PDF_TIMEOUT` | both | `600` | duration | Time for each step that reads the pages of a PDF with PDFium, in a child process: codes, the text layer before OCR, page images, the text as it is set, the places of quotes; in the API the pages of a file added while editing a document. About 0.1 to 0.2 s a page; a PDF that needs longer fails its step |
| `LEKTO_WORKER_MAX_CHILD_MEMORY` | both | `2GiB` | size | Address space each program Lekto starts may take: OCRmyPDF with Ghostscript and Tesseract, the mail renderer, PDFium (in the API too). A document that needs more fails its step instead of the worker; documents need less than 1 GiB |
| `LEKTO_MAIL_TIMEOUT` | both | `30` | duration | Time for connecting to a mail server (IMAP) and for each of its answers; the API tests connections, the worker fetches |

## Search

Meilisearch holds the index of words and vectors. Without `LEKTO_MEILISEARCH_URL` there is no
search; the API searches, the worker indexes.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_MEILISEARCH_URL` | both | – | URL | Meilisearch, e.g. `http://meilisearch:7700` |
| `LEKTO_MEILISEARCH_API_KEY` | both | – | text, *secret* | The master key or a key with access to the index; without it Lekto warns at start: a Meilisearch without a master key hands every document's text to anyone who reaches it |
| `LEKTO_MEILISEARCH_INDEX` | both | `lekto-documents` | text | The active index (letters, digits, `-`, `_`); a rebuild fills `<name>-rebuild` and swaps it in |
| `LEKTO_MEILISEARCH_TIMEOUT` | both | `30` | duration | Time per request |
| `LEKTO_MEILISEARCH_TASK_TIMEOUT` | Worker | `120` | duration | How long a write waits for its task |
| `LEKTO_SEARCH_LOCALES` | both | `deu+eng` | text | Languages of the documents, ISO 639-3 codes joined by `+` (for splitting words) |
| `LEKTO_SEARCH_SEMANTIC_RATIO` | API | `0.5` | 0–1 | Weight of the meaning against the words (0: words only, 1: meaning only) when a request does not say |
| `LEKTO_SEARCH_EMBED_TIMEOUT` | API | `5` | duration | How long a search waits for the embedding of its query, then it finds words only |
| `LEKTO_SEARCH_MIN_MEANING_SCORE` | API | – | 0–1 | A document found by the meaning alone, not by a word, is left out below this score. It depends on the model; `lekto evaluate-search` measures it |
| `LEKTO_SEARCH_MAX_TEXT` | Worker | `200000` | 1,000–10,000,000 | Characters of text per document in the index |
| `LEKTO_SEARCH_CHUNK_SIZE` | Worker | `1500` | 100–100,000 | Characters per section with a vector |
| `LEKTO_SEARCH_MAX_CHUNKS` | Worker | `8` | 1–100 | Sections with a vector per document |
| `LEKTO_SEARCH_RECONCILE_INTERVAL` | Worker | `21600` | duration | Time between comparisons of index and database |
| `LEKTO_SEARCH_REBUILD_TIMEOUT` | Worker | `21600` | duration | Time a rebuild of the index may take |

## Language model

An OpenAI-compatible endpoint (Ollama, LiteLLM, a cloud provider) or Anthropic's Messages API,
directly or through a gateway, that proposes contact, type, tags, date, title and fields
([Language model](../start/language-model.md)). Set base URL and model together or neither;
without them documents wait yellow for a person.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_LLM_TYPE` | Worker | `openai-compatible` | `openai-compatible`, `anthropic` | The endpoint's API: OpenAI's chat completions, or Anthropic's Messages API (`/messages`, an answer of at most 16,000 tokens, thinking included) |
| `LEKTO_LLM_BASE_URL` | Worker | – | URL | With the version path: `http://ollama:11434/v1`, `https://api.anthropic.com/v1` |
| `LEKTO_LLM_MODEL` | Worker | – | text | The model's name at the endpoint |
| `LEKTO_LLM_API_KEY` | Worker | – | text, *secret* | Sent as bearer token, if set |
| `LEKTO_LLM_TEMPERATURE` | Worker | `0` | 0–2 or `none` | 0 for repeatable answers; `none` sends none (for models that reject one, such as Claude Sonnet 5.5). OpenAI-compatible only; ignored with a warning for `anthropic` |
| `LEKTO_LLM_SEED` | Worker | – | integer | Passed to the endpoint, if set. OpenAI-compatible only; ignored with a warning for `anthropic` |
| `LEKTO_LLM_TIMEOUT` | Worker | `300` | duration | Time per request (`600` on a CPU), of which connecting may take 5 seconds |
| `LEKTO_LLM_RESPONSE_FORMAT` | Worker | `json_schema` | `json_schema`, `json_object` | `json_object` for providers without JSON Schema support; the schema then goes as a message after the task. The answer is checked either way. OpenAI-compatible only; ignored with a warning for `anthropic`, which always gets the schema as a message |
| `LEKTO_LLM_ANTHROPIC_EFFORT` | Worker | – | `low`, `medium`, `high`, `xhigh`, `max` | With `anthropic`: how much the model thinks and writes (`output_config.effort`); unset sends none and leaves it to the model. Not every model takes every level, and older ones take none: the endpoint then answers each request with an error. Ignored with a warning for `openai-compatible` |
| `LEKTO_LLM_MAX_TEXT` | Worker | `12000` | 1,000–1,000,000 | Characters of document text per request (a run of spaces counts once); longer documents are shortened |
| `LEKTO_LLM_MAX_TAGS` | Worker | `200` | 1–10,000 | Tags listed per request; with more, those named in the text come first |
| `LEKTO_LLM_PAGE_IMAGES` | Worker | `0` | 0–10 | Images of the document's first pages that go with its text to the model (the proposal, the facts, the fields), each at most 1.15 megapixels and 1568 pixels on its long side; `0` sends none. The model has to take images; should the endpoint refuse them, or find the request with them too large (HTTP 413), Lekto asks again without them and the log says so. What only an image shows (a sender's logo, a checked box) helps, but makes nothing green alone |

## Embeddings

An OpenAI-compatible endpoint that turns sections of documents and search queries into vectors,
for search by meaning and for similar documents. Set base URL and model together or neither.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_EMBEDDING_BASE_URL` | both | – | URL | The worker embeds sections, the API embeds queries |
| `LEKTO_EMBEDDING_MODEL` | both | – | text | The model's name at the endpoint |
| `LEKTO_EMBEDDING_API_KEY` | both | – | text, *secret* | Sent as bearer token, if set |
| `LEKTO_EMBEDDING_TIMEOUT` | both | `60` | duration | Time per request, of which connecting may take 5 seconds |
| `LEKTO_EMBEDDING_DIMENSIONS` | both | – | 1–65,535 | Length of the vectors (Qwen3-Embedding 4B: 2560; `snowflake-arctic-embed2`, `bge-m3`: 1024); required with Meilisearch and an embedding endpoint. Another model needs a rebuild of the index |
| `LEKTO_EMBEDDING_QUERY_PREFIX` | API | – | text | Put before queries, for models that ask for it (`query:`; Qwen3-Embedding an instruction and `Query:`); `\n` stands for a line break |
| `LEKTO_EMBEDDING_DOCUMENT_PREFIX` | Worker | – | text | Put before document sections, for models that ask for it; `\n` stands for a line break |

## Vision model

An OpenAI-compatible endpoint or Anthropic's Messages API whose model takes images and reads a
document's pages when a person asks for it (`POST /documents/{id}/vision`), or by itself
(`LEKTO_VISION_READ`); the page images go there. Set base URL and model together or neither; off
without them.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_VISION_TYPE` | Worker | `openai-compatible` | `openai-compatible`, `anthropic` | The endpoint's API, as `LEKTO_LLM_TYPE` |
| `LEKTO_VISION_BASE_URL` | both | – | URL | The API names model and endpoint in `GET /pipeline` |
| `LEKTO_VISION_MODEL` | both | – | text | A model that gives each line's box in pixels (measured with Claude Sonnet 5.5) |
| `LEKTO_VISION_API_KEY` | Worker | – | text, *secret* | Sent as bearer token, if set |
| `LEKTO_VISION_TIMEOUT` | Worker | `1800` | duration | Time for reading a whole document (one page at most 300 s); that job's lease grows with it |
| `LEKTO_VISION_ANTHROPIC_EFFORT` | Worker | – | `low`, `medium`, `high`, `xhigh`, `max` | With `anthropic`: as `LEKTO_LLM_ANTHROPIC_EFFORT`, for reading pages. Ignored with a warning for `openai-compatible` |
| `LEKTO_VISION_READ` | both | `request` | `request`, `fallback`, `primary` | When the model reads without being asked: `request` never; `fallback` where Tesseract read a page poorly (`LEKTO_OCR_POOR_READING_THRESHOLD`) or found no text; `primary` wherever OCR reads (a scan, a photo, the pages of a PDF without text of their own), Tesseract only to check it. Never a digital PDF's text or a mail, never in a migration (a later reprocessing follows the setting, of many documents too). Tesseract reads first: where the two read a number differently, it counts as unsure; if the model fails, Tesseract's text stays. `fallback` and `primary` need the model |

## Classification

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD` | Worker | `0.9` | more than 0, at most 1 | How well a name must match: the sender the model reads names an existing contact (a recipient's name a user) from this similarity on. A lower value matches names more loosely, not more values green. Also the lowest confidence shown for a value taken |
| `LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD` | both | `0.75` | more than 0, at most 1 | An existing contact is suggested from this similarity on; not above `LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD` |
| `LEKTO_MASTER_DATA_CONTACT_FREE_MAIL_DOMAINS` | both | – | text | Domains of mail providers, comma-separated (`mail.example.org, post.example.net`), beside the common ones Lekto knows: anyone can have an address there, so such a domain is no identifier of a contact and never tells whose a document is |
| `LEKTO_OCR_POOR_READING_THRESHOLD` | both | `0.08` | more than 0, at most 1 | Share of unsure words around a value from which its place counts as poorly read, and the value is only suggested. The default lies between good scans (up to 7 %) and broken ones (from 9 %) |
| `LEKTO_CLASSIFIER_TYPE` | both | `scikit-learn` | `scikit-learn`, `none` | The classifier trained from confirmed documents; `none` turns it off |
| `LEKTO_CLASSIFIER_MIN_EXAMPLES` | both | `20` | 2–1,000,000 | Confirmed documents before the first model is trained |
| `LEKTO_CLASSIFIER_RETRAIN_AFTER` | both | `25` | 1–1,000,000 | Documents confirmed since the last model before it is trained again |
| `LEKTO_CLASSIFIER_CONTACT_THRESHOLD` | both | `0.65` | more than 0, at most 1 | A prediction this sure names its contact. `lekto calibrate` measures each threshold on the confirmed documents and suggests one |
| `LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD` | both | `0.65` | more than 0, at most 1 | A prediction this sure names its document type |
| `LEKTO_CLASSIFIER_TOPIC_THRESHOLD` | both | `0.65` | more than 0, at most 1 | A prediction this sure names its topic |
| `LEKTO_CLASSIFIER_SPACE_THRESHOLD` | both | `0.8` | more than 0, at most 1 | A prediction this sure names its space. Higher than the others: a space the classifier names can move a document where fewer people see it |
| `LEKTO_CLASSIFIER_TAG_THRESHOLD` | both | `0.8` | more than 0, at most 1 | A tag the classifier gives this probability is named |
| `LEKTO_NEIGHBOURS_COUNT` | Worker | `5` | 0–20 | Similar confirmed documents that vote on a new one's contact, topic, tags and space (needs the search index with embeddings); `0` turns them off. They name no document type |
| `LEKTO_NEIGHBOURS_MIN_SIMILARITY` | Worker | `0.85` | 0–1 | Only similar documents at least this similar vote; `0`: all. Those less similar still count as having had the chance to name a value. `lekto calibrate` suggests a value |

## Notifications

Web push: notifications on the devices of people who switched them on (the installed app on
iPhone and iPad, browsers elsewhere). Lekto encrypts each message for the device and sends it to
the device's push service (Apple, Google, Mozilla, Microsoft): an outgoing connection, as for
logos. Set both variables or neither; without them Lekto sends no notification.

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_PUSH_VAPID_PRIVATE_KEY` | both | – | text, *secret* | Lekto's key for the push services, 32 bytes base64url: `lekto vapid-key` prints a new one. Keep it: with another key, every device has to switch notifications on again |
| `LEKTO_PUSH_SUBJECT` | both | – | text | How a push service reaches the operator: `mailto:admin@example.org` or an `https://` address |

## Logos

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` | both | `false` | `true`, `false` | Fetch the logos of contacts from their own websites (the worker fetches, the API offers the button): HTTPS to public addresses only. Off, Lekto never asks the websites of contacts; uploads work either way |
| `LEKTO_UPDATE_CHECK_ENABLED` | both | `true` | `true`, `false` | Look for a newer Lekto: the worker asks GitHub every hour for the releases of `lektohq/lekto` (GitHub sees the address and the user agent `Lekto/<version>`, nothing else); `GET /api/v1/version` and the page System tell what it found. A beta hears of newer betas and stable releases, a stable release of stable ones. Off, Lekto never asks; a development state never asks either |

## Presets

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_PRESETS_ENABLED` | API | `true` | `true`, `false` | List the presets of `lektohq/lekto-presets` in the import dialog: the API reads the archive of its branch `main` from GitHub when the dialog opens and holds it an hour (GitHub sees the address and the user agent `Lekto/<version>`, nothing else). Off, Lekto never asks; a pasted preset imports either way |

## Rules and templates

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_RULE_PATTERN_TIMEOUT` | both | `0.2` | duration | Time a regular expression of a rule may run per text or value (worker: rules; API: previews) |
| `LEKTO_RULE_MAX_TEXT` | both | `200000` | 1,000–10,000,000 | Characters of document text that rules look at |
| `LEKTO_RULE_MAX_APPLY_DOCUMENTS` | both | `1000` | 1–100,000 | Documents per retroactive application of a rule; a request of `LEKTO_API_MAX_REQUEST_SIZE` (1 MiB) holds about 26,000 of their ids |
| `LEKTO_RULE_DATE_TIME` | both | `07:00` | time of day as `HH:MM` | When the rules with the trigger **When a date is reached** run each day, in the time zone of `TZ` ([rules.md](../use/rules.md)) (worker: the run; API: the time the rule editor names) |

## Locale

| Variable | Role | Default | Values | Meaning |
| --- | --- | --- | --- | --- |
| `LEKTO_LOCALE_CODE` | both | `de` | text | Locale in which templates write dates and amounts (Babel's names: `de`, `en_US`); the head of a mail set as a PDF speaks its language too (German, else English), and the language model names a new document type in its language while no type exists (else in that of the types), whatever language the document is in. See [templates.md](templates.md) |
| `LEKTO_LOCALE_CURRENCY` | both | `EUR` | text | ISO 4217 code: the currency of an amount in a document that shows none, of the `currency` filter in templates, and the one a new amount starts with in the web UI |

## The image

Variables of the image `ghcr.io/lektohq/lekto` that are not settings of Lekto itself.

| Variable | Default | Meaning |
| --- | --- | --- |
| `TZ` | – (UTC) | The time zone Lekto counts days and times of day in, an IANA name such as `Europe/Berlin`, also an older one such as `US/Eastern`; Docker passes it to the container as any variable. A name that is no known time zone stops the start. The API and the worker both read it (worker: the daily run of the rules by date, their application, the day a mailbox takes mails from, and today for the dates it reads from a document, none of which may lie more than 366 days ahead; API: their dry run, the zone the rule editor names, and today for the resubmission and the retention date: when one is due or expired, the first day a resubmission may take, the outlook of a period, whether a series is overdue or soon in a stream, and where a lens of a relative period such as **This year** starts over MCP; and for the birth date in a profile, which may not lie in the future; both: the day a document came in, where templates (`added`) and webhooks write it, where it decides how a two-digit year is read, and where it stands in for a missing document date: in the order of a stream, for the documents an identifier stands in and for which of two related documents is the older); separate containers set it alike. System › Configuration shows the worker's zone and the API's where it differs. The rules with the trigger **When a date is reached** run at `LEKTO_RULE_DATE_TIME` in this zone. Expected documents and automation (`?tz=`) count in the caller's zone instead. A name the core knows but the browser does not (an older browser lacks a newer zone, and `localtime` is none to it) gives the browser's own zone in the web UI, where it counts today |
| `PUID`, `PGID` | `1000` | User and group of the Lekto processes; `0` is refused. The volume and the secret files must be readable by them, the volume writable |
| `LEKTO_VERSION` | the release's | Set by the release build from its tag; Lekto reports it. Not to be set |
| `S6_SERVICES_GRACETIME` | `40000` | Milliseconds s6 waits for the services on `docker stop`; at least `LEKTO_WORKER_SHUTDOWN_TIMEOUT` plus 10 s ([Stopping](../run/container.md#stopping)) |
| `S6_KILL_GRACETIME`, `S6_BEHAVIOUR_IF_STAGE2_FAILS` | `1000`, `2` | Further settings of s6-overlay; keep them |

## The migration client

`lekto-migration` (image `ghcr.io/lektohq/lekto-migration`) reads its own variables, all with the
prefix `LEKTO_MIGRATION_`; Lekto ignores them. See [Move from Paperless-ngx](../migration/index.md).

| Variable | Default | Meaning |
| --- | --- | --- |
| `LEKTO_MIGRATION_PAPERLESS_URL` | – | The source system's address; required (or `--paperless-url`) |
| `LEKTO_MIGRATION_PAPERLESS_TOKEN` | – | *secret*; its API token, required |
| `LEKTO_MIGRATION_LEKTO_URL` | – | Lekto's address (or `--lekto-url`) |
| `LEKTO_MIGRATION_LEKTO_TOKEN` | – | *secret*; an admin's API token with the preset `read_write` ([API tokens](../connect/api-tokens.md)) |

## Renamed variables

The names follow one scheme: the area first (`LEKTO_DB_`, `LEKTO_LLM_`, `LEKTO_MASTER_DATA_CONTACT_`),
limits as `_MAX_` or `_MIN_` right after it, thresholds ending in `_THRESHOLD`, and switches that
turn something on ending in `_ENABLED`. Names of earlier versions stop the start with a message
that names the new one, also as `_FILE`:

| Earlier | Now |
| --- | --- |
| `LEKTO_STEP_MAX_ATTEMPTS` | `LEKTO_PIPELINE_MAX_ATTEMPTS` |
| `LEKTO_STEP_RETRY_DELAY` | `LEKTO_PIPELINE_RETRY_DELAY` |
| `LEKTO_DB_SSLMODE` | `LEKTO_DB_SSL_MODE` |
| `LEKTO_DB_SSLROOTCERT` | `LEKTO_DB_SSL_ROOT_CERT` |
| `LEKTO_S3_ENDPOINT_URL` | `LEKTO_STORAGE_S3_ENDPOINT_URL` |
| `LEKTO_S3_REGION` | `LEKTO_STORAGE_S3_REGION` |
| `LEKTO_S3_BUCKET` | `LEKTO_STORAGE_S3_BUCKET` |
| `LEKTO_S3_ACCESS_KEY_ID` | `LEKTO_STORAGE_S3_ACCESS_KEY_ID` |
| `LEKTO_S3_SECRET_ACCESS_KEY` | `LEKTO_STORAGE_S3_SECRET_ACCESS_KEY` |
| `LEKTO_S3_PATH_STYLE` | `LEKTO_STORAGE_S3_PATH_STYLE` |
| `LEKTO_UPLOAD_MAX_SIZE` | `LEKTO_API_MAX_UPLOAD_SIZE` |
| `LEKTO_REQUEST_MAX_SIZE` | `LEKTO_API_MAX_REQUEST_SIZE` |
| `LEKTO_FORWARDED_ALLOW_IPS` | `LEKTO_API_FORWARDED_ALLOW_IPS` |
| `LEKTO_MCP_TEXT_MAX` | `LEKTO_API_MAX_TEXT` |
| `LEKTO_SHORTCUT_URL` | `LEKTO_UI_SHORTCUT_URL` |
| `LEKTO_COOKIE_SECURE` | `LEKTO_SESSION_COOKIE_SECURE` |
| `LEKTO_WEBHOOKS_PER_USER` | `LEKTO_WEBHOOK_MAX_PER_USER` |
| `LEKTO_CHILD_MAX_MEMORY` | `LEKTO_WORKER_MAX_CHILD_MEMORY` |
| `LEKTO_NODE_MAX_ATTEMPTS` | `LEKTO_PIPELINE_MAX_ATTEMPTS` |
| `LEKTO_NODE_RETRY_DELAY` | `LEKTO_PIPELINE_RETRY_DELAY` |
| `LEKTO_EVENTS_POLL_INTERVAL` | `LEKTO_EVENT_POLL_INTERVAL` |
| `LEKTO_EVENTS_MAX_ATTEMPTS` | `LEKTO_EVENT_MAX_ATTEMPTS` |
| `LEKTO_RETENTION` | `LEKTO_CLEANUP_RETENTION` |
| `LEKTO_POOR_READING_THRESHOLD` | `LEKTO_OCR_POOR_READING_THRESHOLD` |
| `LEKTO_SEPARATOR_CODES` | `LEKTO_PDF_SEPARATOR_CODES` |
| `LEKTO_SEARCH_MEANING_MIN_SCORE` | `LEKTO_SEARCH_MIN_MEANING_SCORE` |
| `LEKTO_LLM_INPUT_BUDGET` | `LEKTO_LLM_MAX_TEXT` |
| `LEKTO_VLM_BASE_URL` | `LEKTO_VISION_BASE_URL` |
| `LEKTO_VLM_MODEL` | `LEKTO_VISION_MODEL` |
| `LEKTO_VLM_API_KEY` | `LEKTO_VISION_API_KEY` |
| `LEKTO_VLM_TIMEOUT` | `LEKTO_VISION_TIMEOUT` |
| `LEKTO_VLM_READ` | `LEKTO_VISION_READ` |
| `LEKTO_CONFIDENCE_THRESHOLD` | `LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD` |
| `LEKTO_CONTACT_SUGGEST_THRESHOLD` | `LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD` |
| `LEKTO_CLASSIFIER` | `LEKTO_CLASSIFIER_TYPE` |
| `LEKTO_CLASSIFIER_THRESHOLD_CONTACT` | `LEKTO_CLASSIFIER_CONTACT_THRESHOLD` |
| `LEKTO_CLASSIFIER_THRESHOLD_TYPE` | `LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD` |
| `LEKTO_CLASSIFIER_THRESHOLD_TOPIC` | `LEKTO_CLASSIFIER_TOPIC_THRESHOLD` |
| `LEKTO_CLASSIFIER_THRESHOLD_SPACE` | `LEKTO_CLASSIFIER_SPACE_THRESHOLD` |
| `LEKTO_CLASSIFIER_THRESHOLD_TAGS` | `LEKTO_CLASSIFIER_TAG_THRESHOLD` |
| `LEKTO_NEIGHBOURS` | `LEKTO_NEIGHBOURS_COUNT` |
| `LEKTO_LOGO_FETCH` | `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` |
| `LEKTO_UPDATE_CHECK` | `LEKTO_UPDATE_CHECK_ENABLED` |
| `LEKTO_RULES_PATTERN_TIMEOUT` | `LEKTO_RULE_PATTERN_TIMEOUT` |
| `LEKTO_RULES_MAX_TEXT` | `LEKTO_RULE_MAX_TEXT` |
| `LEKTO_RULES_APPLY_MAX_DOCUMENTS` | `LEKTO_RULE_MAX_APPLY_DOCUMENTS` |
| `LEKTO_TEMPLATE_LOCALE` | `LEKTO_LOCALE_CODE` |
| `LEKTO_DEFAULT_CURRENCY` | `LEKTO_LOCALE_CURRENCY` |

`LEKTO_CLASSIFIER_THRESHOLD` became one threshold per field: `LEKTO_CLASSIFIER_CONTACT_THRESHOLD`,
`LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD`, `LEKTO_CLASSIFIER_TOPIC_THRESHOLD`,
`LEKTO_CLASSIFIER_SPACE_THRESHOLD` and `LEKTO_CLASSIFIER_TAG_THRESHOLD`.
