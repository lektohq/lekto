# lekto backend

Python package `lekto`, structured as ports and adapters. Why it is built so:
`.knowledge/architecture/lekto-reasons-backend-readme.md`.

```
src/lekto/
  core/            domain core, framework-free
    domain/        entities and value objects (document, space, contact, ...)
    ports/         interfaces the core needs (Python protocols)
    services/      use cases: ingest pipeline, rules, permissions
  adapters/
    inbound/       call the core: REST API, MCP server, worker, evaluation
    outbound/      implement ports: database, object store, search, LLM, OCR, parser
  composition/     composition root: reads configuration, wires adapters to ports, the
                   command line `lekto` (`python -m lekto.composition`)
```

Dependency rules, enforced by `uv run lint-imports`:

- `core` imports nothing from `adapters` or `composition`.
- `core.domain` imports nothing from `core.ports` or `core.services`.
- Inbound and outbound adapters never import each other, and neither do the inbound adapters
  (REST, MCP, worker, evaluation) among themselves: what more than one of them needs lives
  directly in `adapters/inbound`.
- Only `composition` knows which adapter implements which port.

Rules for the code:

- `core` is plain Python: no framework imports (no FastAPI, SQLAlchemy, Pydantic settings,
  structlog, S3 or HTTP clients). It logs through the standard library `logging`.
- Ports are Python protocols in `core/ports`. An adapter names its port among its bases
  (`class S3ObjectStore(ObjectStore)`); a port declares plain attributes, not properties, for
  what an adapter sets in `__init__`. [`adapters/outbound/README.md`](src/lekto/adapters/outbound/README.md)
  lists every port with its adapters; a test builds the table from the classes.
- Every port gets an in-memory adapter for core tests and a contract test suite in
  `tests/contracts` that every real adapter passes. Two adapters need no service and serve the
  memory container as well: the pattern matcher (`regex`, a search with a time limit) and the
  template renderer (`liquid`).
- Configuration is environment variables with the prefix `LEKTO_`, below them a configuration
  file (`composition/config_file.py`: YAML, TOML or JSON, every value read as text); a secret
  also as `LEKTO_<NAME>_FILE` or `<name>_file`, both set is an error (`composition/settings.py`).
  Every variable has a row in `docs/reference/configuration.md`; a test checks names, roles,
  values and secrets.
- Async throughout: FastAPI, SQLAlchemy async, async HTTP clients.
- A state change, its domain events and follow-up jobs go through one `UnitOfWork` and one commit.
- A schema change edits `adapters/outbound/sql/tables.py` and adds an Alembic revision (see
  [Persistence](#persistence)).

## Core

- `core/domain`: users, spaces with their members, master data (contacts, document types, tags with
  their scopes and trees, `tag_tree.py`), field definitions and values, the document aggregate with the pipeline state machine and
  lanes, domain events, jobs and the permission rules. IDs are UUIDv7, timestamps are UTC.
- `core/ports`: repositories, processing log, outbox and job queue share one `UnitOfWork`, so
  a state change, its events and follow-up jobs are committed together (transactional outbox).
  `EventBus` delivers committed events at least once. The identity repositories (credentials,
  sessions, API tokens, external identities, failed sign-ins) are part of the unit of work too.
  Further ports: `ObjectStore`, `Clock`, `Ocr`, `DocumentParser`, `PageRenderer`,
  `PasswordHasher`, `SecretCipher`, `Totp`, `OidcProvider`, `MailOAuthProvider`, `LanguageModel`,
  `Embeddings`, `SearchIndex`, `PatternMatcher`, `WebhookSender`.
  Each is imported from its module (`lekto.core.ports.repository`, ...); the package
  re-exports nothing.
- `core/services`: use cases (users, spaces, master data, documents, pipeline, inbox,
  classification, rules, indexing, search, webhooks, maintenance). Each runs in one unit of work and checks the caller's rights.

`lekto.composition.container.build_memory_container()` wires all designed ports to their
in-memory adapters (fakes for OCR, parser and previews); `build_services()` creates the use
cases on top.

## Identity

What users see and set: [docs/start/sign-in.md](../docs/start/sign-in.md).
`core/domain/identity.py` and `core/services/auth.py`; `User` itself only knows its role,
whether it is active and its display name. A deactivated user has no rights and cannot
authenticate.

- Profiles (`core/domain/profiles.py`, `core/services/profiles.py`): the display name is public
  (`UserOut.display_name`, shown instead of the username where set); the rest is private to the user
  and admins: aliases (a maiden name), birth date, e-mail and the person's own identifiers (`iban`,
  `tax_id`, `social_security_number`, `health_insurance_number`, `email_address`, each checked: the
  tax ID's and the social security number's check digits, the health insurance number's). A display
  name is unique across users regardless of case and never another user's username, nor a new
  username another user's display name (`409`; checked under a lock); choices of a user (members,
  hand-overs, whose number) show the username beside a display name that differs. Aliases are
  private and need not be unique. An identifier may belong to several users (a joint account), never
  to a user and a contact: one a contact entered by hand is `409`, a learned one gives way, and
  training never learns a person's identifier as a contact's, nor a customer or personnel number
  that is one of a person's values or stands in one, nor a person's e-mail domain. A contact's
  customer or personnel number may name the user it belongs to (`IdentifierOut.user_id`); such a
  number is private like the profile (`.knowledge/decisions/2026-10-24-private-identifiers.md`): the
  user keeps their numbers at contacts in it (`ProfileOut.numbers`; `numbers` in the `PATCH`
  replaces those entered by hand, a learned one given is taken over, `declined_numbers` rejects
  learned ones that are not theirs), and only they and admins see them, here and at the contact. Who
  sees a contact's identifier (`identifiers.seen_by`, also in `GET /contacts`): admins all; anyone
  else the ones entered by hand that name nobody, their own numbers, and the learned ones of the
  spaces they are a member of; rejected ones only admins. A conflict names another contact only to
  whoever sees the identifier there, others get `identifier_taken`. An identity provider's `name`
  and `email` fill a new account's display name and e-mail, once, if free and valid. A profile needs
  a session: the own one at `/auth/me/profile`, anyone's for admins at `/users/{id}/profile`; an
  admin's API token (a migration) reads and sets only the display name and the e-mail address, a
  user's own token nothing. Nothing of a profile goes to the language model or the search index; the
  display name labels the user's personal space in the prompt.

- Passwords: Argon2id (`adapters/outbound/crypto`, RFC 9106 low-memory profile: 3 passes,
  64 MiB, 4 lanes), at most four hashes at a time, in a worker thread. Normalised to Unicode
  NFKC; 12 to 256 characters, not the username, no rules on character classes. Hashes with
  older parameters are replaced at the next sign-in.
- Sign-in: unknown and deactivated users are checked against a dummy hash; all failures take
  the same time and read the same. Failures are counted per account (also for unknown names;
  from the sixth on, the account backs off from 1 second, doubling up to 15 minutes; no hard
  lock) and per source address (30 within 15 minutes block it for 15 minutes; IPv6 addresses
  count per /64 network); the counts are
  in the database. Every attempt is counted atomically before it is checked (an upsert),
  blocking as if it fails, and taken back if it does not fail; attempts that arrive
  together cannot pass the throttle at once. A blocked account refuses every attempt (`429`),
  also a correct password. A blocked source refuses only wrong sign-ins (`429` instead of
  `401`, not counted for the source again); a correct sign-in from there succeeds.
- Known devices (OWASP's [device cookies](https://owasp.org/www-community/Slow_Down_Online_Guessing_Attacks_with_Device_Cookies)):
  a sign-in with the password makes the browser a known device of the user (a
  random token in the cookie `__Secure-lekto_device`, only its SHA-256 hash in
  `known_devices`); its later attempts as that user count under the device, by the same rule,
  not under the account. Guesses from elsewhere block the account but not its owner's
  browsers; the second factor is asked all the same. A browser stays known for a year after its
  last sign-in and for at most five users (the oldest go first); an admin's password reset and
  deleting the user end all their devices. Success clears the count of the account, or of the
  device the attempt counted under.
- TOTP (RFC 6238, pyotp), optional per user: set up with a new secret, which takes effect when a
  code confirms it; then ten recovery codes (80 bits each) are shown once and stored as SHA-256
  hashes. Codes of the previous and next 30-second step are accepted, each step only once. The
  secret is encrypted with AES-256-GCM (`LEKTO_SECRET_KEY`), bound to the user id; one
  that does not open with the key any more answers a code with 409 `totp_secret_unreadable` and a
  line in the log, a recovery code still counts. Turning TOTP off needs a code or a recovery
  code, or an admin.
- Sessions: random 256-bit tokens, stored as SHA-256. They end after `LEKTO_SESSION_IDLE_TIMEOUT`
  without use, after `LEKTO_SESSION_MAX_AGE`, at sign-out, at deactivation and when the password
  changes or is reset (the caller's own session is renewed). Every sign-in starts a new session.
  Last use is written at most once a minute. The CSRF token of a session is derived from its
  token (HMAC) and not stored.
- API tokens: `lekto_` plus 256 random bits, stored as SHA-256; their rights by area and the admin
  rights one by one, chosen or from a preset `read`, `read_write` or `upload` (only
  `POST /documents`); each operation names the right it needs (`x-right`), `authenticate` checks it, the
  core the admin rights ([docs/connect/api-tokens.md](../docs/connect/api-tokens.md)); a name,
  optional expiry, last use. Revoking one deletes the webhooks created through it. Shown once. They
  survive a password change unless the caller (or the admin resetting it) asks to revoke them, and
  are refused while the account is deactivated.
- Accounts: admins create users (optionally with a password), change roles, reset passwords,
  deactivate, turn TOTP off and remove links to identity providers. Deleting a user settles the
  spaces they leave behind in the same request (`GET /users/{id}/removal` names them; one left
  open: `409` with `blocking_spaces`): the documents of their personal space move into another
  space (`move_to`); a shared space they alone edit goes along if empty (`remove`), moves its
  documents and goes (`move_to`), or gets another editor and stays (`editor`). Documents move as
  an admin moves them by hand; all or nothing. It removes their personal space with its rules,
  their memberships and their sign-in data, and the documents they uploaded keep no uploader.
  The last active admin cannot be demoted, deactivated or deleted.
- The first admin: `LEKTO_ADMIN_USERNAME` and `LEKTO_ADMIN_PASSWORD[_FILE]` create an admin at
  API start while there is no admin at all. Afterwards they are ignored; they never change an
  existing account. A name taken by another user stops the start.
- OpenID Connect (optional, one provider; `core/services/oidc.py`, `adapters/outbound/oidc`):
  Authorization Code Flow with PKCE (S256) through Authlib over httpx2. State, nonce, verifier
  and the target path are sealed (AES-GCM, `LEKTO_SECRET_KEY`) into a value for a short-lived
  cookie, which binds the flow to the browser that began it; it expires after ten minutes. The
  ID token is checked with joserfc: signature with an asymmetric algorithm the provider
  announces, issuer, audience (`azp` with several), expiry and issue time (one minute of
  leeway), nonce. Endpoints and keys come from the discovery document, whose issuer must equal
  `LEKTO_OIDC_ISSUER`; keys are fetched again once for an unknown key id. Accounts are linked by
  issuer and subject, never by e-mail; a signed-in user links their account through the same
  flow. Unknown accounts are refused unless `LEKTO_OIDC_AUTO_CREATE` creates a user named by
  `LEKTO_OIDC_USERNAME_CLAIM` (a taken name is refused). No local TOTP is asked for.
  Unlinking needs a local password. The redirect after the callback goes only to a path on
  this site.
- The cleanup job also removes ended sessions and failure counts past their window.

## Persistence

`adapters/outbound/sql` implements the unit of work (all repositories, processing log, outbox,
job queue) and the event bus on SQLite or Postgres, selected by `LEKTO_DB_TYPE`. It uses
SQLAlchemy 2 Core (async; aiosqlite, asyncpg); the domain classes are not ORM-mapped,
`tables.py` defines the tables and the repositories convert explicitly.

- Isolation is read committed with optimistic locking (`version` column) on both databases;
  the records of fetched mails and the origins of documents, only ever inserted, have none.
  On SQLite, reads run in autocommit mode and a unit takes the write lock with
  `BEGIN IMMEDIATE` before its first write; writers are serialized. A task that opens a
  second writing unit while its first one is still open gets a `RuntimeError` at once.
- Uniqueness is enforced by the database. Case-insensitive names are stored with a
  `name_key` column (Unicode case folding) under a unique index.
- Timestamps are UTC (`timestamptz`; on SQLite fixed-width UTC text), decimals exact (`numeric`;
  on SQLite text).
- Outbox events are written at commit. On Postgres, an advisory lock makes transactions with
  events commit one at a time: `outbox.seq` follows commit order, and a subscriber's position
  never skips a late commit. The event bus is polled (`dispatch`); handlers run outside of
  transactions; failed deliveries are kept per subscriber in `event_retries` and repeated with
  growing delay (`RetryPolicy`) until they are given up. `purge` removes events every
  subscription has handled; `JobQueue.purge` removes finished jobs; `JobQueue.release` gives a
  job back unfinished without counting the attempt (`Job.tries`).
- Claiming jobs uses `FOR UPDATE SKIP LOCKED` on Postgres and the write lock on SQLite.

Migrations are one Alembic chain for both databases (batch mode on SQLite), in
`adapters/outbound/sql/migrations`. Apply them with `lekto migrate`; it
creates a missing SQLite file. `lekto check-schema [--wait SECONDS]` only
looks (exit 0 if the schema is at the newest revision of this version; a database migrated by a
newer version fails at once); the image's worker waits with it for the API container's migration.
A schema change needs both an edit of `tables.py` and a new
revision; a test compares the migrated schema with the table definitions. On SQLite the
migrations refuse to run with foreign keys on, which `lekto migrate` switches off; a revision
that has to build a table anew there uses `rebuild` (`migrations/rebuild.py`).
A revision that adds or drops a column of a table there is also gets its row in `_ADDED` or
`_GONE` of `tests/sql_suite.py`, from which the tests take a table as it was before a revision.

## Object store

`LEKTO_STORAGE_TYPE` selects `adapters/outbound/filesystem` or `adapters/outbound/s3`; both pass
the same contract suite. Keys are relative paths (`originals/<sha256>`, `documents/<id>/...`)
checked by `core.ports.object_store.check_key`. `put`/`get` hold an object in memory and suit
small objects; files of any size go through `upload`/`download`, which work on local files.

- Filesystem: one file per key below `LEKTO_STORAGE_PATH`. Writes go to a hidden temporary file
  next to the target, are flushed to disk and renamed over it, so readers never see a partial
  object.
- S3 (aioboto3): files above 8 MiB are transferred in parts. Checksums are only sent where S3
  requires them. Path-style addressing is the
  default (`LEKTO_STORAGE_S3_PATH_STYLE`).

`Container.aclose()` closes the database engine and the S3 client.

## Processing

What users see of it: [docs/use/processing.md](../docs/use/processing.md).

A document goes through a graph of nodes (`core/domain/pipeline.py`, `GRAPH`; `GET /pipeline` lists
it), each node a job (`pipeline.node`): receive → OCR and pages side by side; OCR → parse → the four
signals side by side → judge → fields → apply rules → file; filing waits for the pages too. Nodes
that do not need each other run as soon as their needs are met, so two workers may process one
document at once. `processing.nodes` of a document holds the state of every node of the current run
(`waiting`, `running`, `done` with its outcome, `skipped`) with start and end; the events
`document.node_started`, `document.node_deferred` (an attempt raised; the node waits for the next
one) and `document.node_completed` follow it. A node that fails stops the document (red): nodes
still running finish, nothing new starts. A retry repeats the failed nodes, a reprocessing from node
X repeats X and every node after it (from the judge also the signals that ask no model); both start
a new run, so jobs of the old run are recognised as stale. A judge that recognised nothing
(`nothing_recognised`) leaves its checks open for a person to decide and confirm, as an uncertain
one does. A document keeps the lane its first run ended in (`first_lane`: green went through without
a review, yellow needed one, red failed); neither a confirmation nor a later run changes it. For the
page "System", Lekto keeps more as it happens (`core/domain/first_runs.py`, port `ProcessingFacts`):
the first run (when receiving began, when the run first stopped, how long each node worked;
`first_runs`), and per field the verdict at a person's first decision on it (`field_verdicts`:
`taken`, `accepted`, `corrected`, `added`, or `early` before the first run stopped), with whether
each signal named the person's value. Confirming in the inbox decides every field, a confirming
change the fields it sets and those the automation had set, a move the space; a field keeps its
first verdict. A decision through an API token (a script, an assistant over MCP) carries the token
beside the person (`ViaToken`: its id and a copy of its name; columns `via_token_id`,
`via_token_name`, revision 0054; `.knowledge/decisions/2026-11-01-mcp.md`, decision 11) in the
verdicts, the confirmation and seen marks of the inbox (`GET /inbox` names it under done,
`via_token`), relations, bulk operations and rule applications (which pass it on to each document),
and the log entries of a person (`via_token` beside `actor` or `confirmed_by`). The web UI writes
"John über Token „Claude“" there. The statistics over both are counted live. `GET /automation` shows
them on the page "System" to every user (`AutomationService`): the documents by the lane of their
first run, what became of them, the history by month, the times (median and 90th percentile, per
step too) and the verdicts per field; `GET /automation/signals` the hits of each signal per field.
Both take the channels (`channel`, by default `web`, `api` and `mail`), the period (`period`: `30d`,
`12m`, `all`; the history by month of all time reaches back five years at most) and the time zone
the months begin in (`tz`); a report is kept for a minute per API process (`services/_kept.py`).

| Node | Input | Derivatives (object store) | Outcome |
| --- | --- | --- | --- |
| OCR (`OcrNode`) | `originals/<sha256>` | `documents/<id>/archive.pdf` (PDF/A with text layer); `documents/<id>/reading.json` (each word Tesseract read: text, confidence, box, line size; gone when Tesseract recognised no page); in the log, how well each recognised page was read (`readings`: words and unsure words below 60 % of Tesseract's confidence, and the same of the content words) | uncertain if the archive is not PDF/A, with the reason; OK with a note if the original's digital signature is not in the archive |
| Pages (`PagesNode`) | `originals/<sha256>` | `documents/<id>/pages/<n>.webp` (every page, 1200 px wide; an image narrower than that keeps its size, each frame of a TIFF is a page), `documents/<id>/preview.webp` (first page, 400 px wide); sets `page_count` | failed if the file cannot be read |
| Parse (`ParseNode`) | the archive PDF | `documents/<id>/content.txt` (the text as it is set), `documents/<id>/content.json` (its lines and words with boxes) | failed if no text was recognised |
| Signals (`signal_llm`, `signal_classifier`, `signal_neighbours`, `signal_facts`) | `content.txt`, master data, the classifier's model, the search index; `signal_facts` also the archive PDF | proposals in the log; `signal_facts` also `documents/<id>/codes.json` (the codes on the pages) | OK, also when abstaining (`abstained` names why); only `signal_llm` fails, after two unfit answers |
| Judge (`JudgeNode`) | the signals' entries in the log, `content.txt` | contact, document type, tags, document date (applied if green) | see Understanding |
| Fields (`FieldsNode`) | `content.txt`, the fields of the type and the global ones | field values and the title (applied if checked) | see Understanding |
| Apply rules (`ApplyRulesNode`) | `content.txt` (only if a rule looks at the text), the rules | space, contact, type, title, tags, fields | uncertain on conflicts, refused actions and forced reviews; see Rules |
| File (`FileNode`) | the space | - | - (rights hang on the space; filing always succeeds) |

- A node that raises is retried (`LEKTO_PIPELINE_MAX_ATTEMPTS`, delay `LEKTO_PIPELINE_RETRY_DELAY`,
  doubling); it waits meanwhile (`document.node_deferred`); after the last attempt the
  document goes red. A damaged or encrypted file
  (`UnprocessableDocumentError`) fails at once. The processing log records input, output,
  engine version, reason and duration of every run.
- OCRmyPDF (`adapters/outbound/ocrmypdf`) runs as a child process per document with a time
  limit (`LEKTO_OCR_TIMEOUT`); on timeout or cancellation the process group is killed. So does
  WeasyPrint (`adapters/outbound/weasyprint`), which sets a mail as a PDF
  (`LEKTO_MAIL_RENDER_TIMEOUT`); a mail that needs more memory or time fails its step at once
  (`mail_too_complex`). So does PDFium wherever it
  reads the pages of a PDF (`adapters/outbound/pdfium/child.py`, `LEKTO_PDF_TIMEOUT`); a PDF
  that needs more memory (`LEKTO_WORKER_MAX_CHILD_MEMORY`) or time
  fails its step at once (`pdf_too_complex`). The job
  lease is the longest limit of a node (OCR, the setting of a mail, or four times
  `LEKTO_LLM_TIMEOUT`, five with `LEKTO_LLM_PAGE_IMAGES`) and `LEKTO_PDF_TIMEOUT` plus two
  minutes; if a node overruns it (e.g. a slow S3 transfer), another worker takes
  the job over and the late result is discarded. The OCR of a document a person has read with
  the vision model extends its claim to `LEKTO_VISION_TIMEOUT` plus two minutes when it starts
  (`JobQueue.extend`). A node interrupted by a stopping worker is
  released at once (`JobQueue.release`); that does not count against
  `LEKTO_PIPELINE_MAX_ATTEMPTS`.
- OCRmyPDF: `--skip-text` (pages with text are not recognised again), `--deskew`,
  `--rotate-pages`, `--output-type pdfa`, languages `LEKTO_OCR_LANGUAGES`. A PDF with invisible
  text (the layer of another OCR: a scanner's, an older archive's) gets `--redo-ocr` instead
  (that layer is replaced, visible text kept, no deskewing), and the log says `read_again`. A
  PDF whose text cannot be read (at least 30 % of a page's characters map to nothing) gets
  `--force-ocr`: every page is recognised from its image, the archive holds the pages as images
  (larger), and the log says why. Images whose stated resolution gives an implausible page
  size (none, or 72 dpi from a phone) are scaled to the long edge of A4; transparency is put on
  white, CMYK is converted, all pages of a TIFF are kept. OCRmyPDF shares the CPU cores among
  `LEKTO_WORKER_CONCURRENCY` jobs.
- A vision language model (`LEKTO_VISION_*`, off without) reads a document only when a person asks for
  it (`POST /documents/{id}/vision`, editors and admins); nothing asks on its own. Without
  `LEKTO_VISION_BASE_URL` and `LEKTO_VISION_MODEL` the request answers `409` ("no vision language model is
  configured"), and a run that asked before the model was taken away fails at `ocr` ("a person asked
  for the vision language model, but none is configured"). The document is processed again from OCR,
  and OCRmyPDF runs with `--force-ocr --deskew` and the plugin `ocrmypdf/plugin.py` as OCR engine:
  Tesseract still tells orientation and skew, every page image goes to the model at no more than
  1.15 megapixels, and the model answers with each line and its box in pixels of that image (prompt
  `read-1`, JSON schema; once more after an answer that does not fit). The endpoint speaks
  OpenAI's chat completions or, with `LEKTO_VISION_TYPE=anthropic`, Anthropic's Messages API
  (the schema in `output_config.format`, the system prompt marked `ephemeral` for the cache,
  `LEKTO_VISION_ANTHROPIC_EFFORT` where set). The words of a line share its
  box by their length; OCRmyPDF writes the text layer from the lines. The archive holds the pages as
  images under the model's text, and that text counts as OCR: the checks are the usual ones, words
  the model marks `[unreadable]` count as unsure (`LEKTO_OCR_POOR_READING_THRESHOLD`). The run keeps the
  request (`processing.vision`, revision 0021), so a retry asks the model again; reprocessing from
  `parse` and `reparse` keep the model's text, reprocessing from `ocr` reads with Tesseract (the web
  UI asks first whether the model shall read again, and then calls `POST /documents/{id}/vision`).
  The archive's metadata names the reader: `/Creator` and `xmp:CreatorTool` say
  `Lekto, vision language model <model> (read-1)`. A page the model cannot read fails the node like the language
  model (`LanguageModelError`: retried, then red). The plugin gets its configuration in the
  environment of OCRmyPDF's process (the key apart, never logged) and leaves a record per page in a
  folder of ours. The log names model, endpoint and prompt (`output.vision`) and the tokens per call
  (`output.tokens`); the calls are kept like those of the language model (`exchanges/ocr.json`, the
  image as a placeholder). `GET /documents/{id}/reading` gives each recognised page and the advice
  to read with the model: `no_text` (red, the parse found no text), `nothing_recognised` (red, the
  judge recognised nothing in the text read) or `poor_page` (yellow or red, with a poorly read
  page); none once the model has read it.
- Three kinds of file get a further OCRmyPDF run. A digitally signed PDF is processed with
  `--invalidate-digital-signatures`: the original keeps its signature (originals never change),
  the archive has none, and the OCR entry of the log says so (outcome OK, `note`). A file with
  a colour space PDF/A cannot hold (exit code 1 `ColorConversionNeededError`, or exit code 10
  with a colour space as the issue) is run again with `--pdfa-backend ghostscript
  --color-conversion-strategy RGB`: the archive becomes PDF/A with its colours converted to
  RGB, and the log says so (outcome OK, `note`); only if that fails too is it a plain PDF. A file
  whose PDF/A conversion fails outright for another reason (OCRmyPDF exit code 1) is
  written as a plain PDF (`--output-type pdf`); the node is uncertain with the reason. When
  Ghostscript itself refuses a construct of the file (overprint mode, a font with CID 0; exit
  code 10), the archive is a plain PDF as well and the reason comes from Ghostscript's
  messages. Such a document is yellow until an editor of its space confirms it.
- The text is read from the archive's text layer as it is set (`adapters/outbound/pdfium/
  layout.py`, in a child, milliseconds per page): every line as printed, its words in columns
  on the page's grid, so a label keeps its amount and columns of figures line up; a printout
  in a fixed-pitch font keeps its exact columns; a page whose text runs across it (a table
  printed sideways, a scan OCR read sideways) is read that way, text up the margin along its
  direction. Words end at the gaps between the characters, not at spaces.
  Pages are separated by a form feed on a line of its own. Headers and footers stay in the
  text. The structure is Lekto's own JSON:
  the pages with their size and how far each is turned to read upright, the lines and words with
  boxes in fractions of the page as shown (a page read across too).
  Docling is not used (`.knowledge/decisions/2026-10-14-layout-text-not-docling.md`).
- Previews: PDFium (pypdfium2) renders, in a child, Pillow encodes WebP. All use of
  PDFium in a process shares one lock.
- Codes: `CodeReader` (`adapters/outbound/zxing`) renders, in a child, each page of the archive in grey at
  300 dpi (an edge of at most 5000 px, at most 50 pages) and reads every format zxing-cpp knows
  (QR, Data Matrix, Aztec, PDF417, Code 128/39, EAN, ITF): format, text and box in fractions of
  the page; invalid and empty results are dropped, the same code on a page counts once. About
  0.1 to 0.3 s per page. A GiroCode (EPC069-12) is read as a credit transfer: payee, IBAN, BIC,
  amount, purpose (`core/domain/codes.py`).
- File metadata: `MetadataReader` (`adapters/outbound/pikepdf`) reads, on request, a PDF's
  version, PDF/A level, pages, document information and XMP packet (pikepdf), an image's
  format, size, resolution and EXIF without how its pixels are stored (Pillow); a damaged or
  encrypted file has none (`GET /documents/{id}/files`).
- Quotes on the page: the judge and the fields node look up every quote of the model in
  the text layer of the archive (`TextLocator`, PDFium): case, spacing, line breaks, hyphens at
  line ends and the marks of Markdown do not matter. Each field check keeps up to five places
  (page and one box per line, fractions of the page as shown, its rotation applied) and whether
  the quote shows the value itself or only leads to it (`quote_shows_value`); `/review`
  returns both.
- What the model nodes (`signal_llm`, `fields`, and `ocr` when the vision model read) send is
  kept beside the document, one file per node with every run
  (`documents/{id}/exchanges/<node>.json`: what each call sent – the system prompt, the
  document, the task and, after an unfit answer, the note to answer again; one `user` message for
  a page the VLM read, a webhook's context and calls before `propose-6` – the raw answer and the
  endpoint's whole usage report); editors and admins read it through
  `GET /documents/{id}/exchanges/{node}`. The files go with the document's other derivatives.
- Deleting a document puts it in the trash (`domain.trash`, `services/trash.py`): its rows and
  files stay, `documents.trashed_at` and the other `trash_` columns say since when and why, and
  `document_versions.trashed` marks its versions. The repositories leave it out of every
  lookup, list and count unless the call asks for the trash (`find_with_trash`,
  `query_trash`, ...); the unique indexes on `sha256` hold among the documents in use only
  (partial), so a file in the trash may come in again (`receive` fails then with
  `file_in_trash`: red, no node runs until a person takes it in, restores the old one or
  discards it). Reads of a document (details, files, text, log) reach the trash; every change
  answers `in_trash`. Merging and splitting put their sources in the trash too; restoring a
  merged one moves its versions back from the target (detail `moved`).
- Deleting a document for good (an admin in the trash, the cleanup when its time is up, the
  documents merged into it with it) queues `documents.remove_files` in the same transaction:
  the worker removes its derivatives and its original, unless a document in any space, also
  one in the trash, still has the same file (failures are repeated up to five times, from one minute, doubling). The removal and an
  upload of the same file lock the original's key (`UnitOfWork.lock`: a Postgres advisory lock,
  on SQLite the write lock); under that lock the upload stores the original again if it is
  gone, so no document is left without its original.
- A document with an uncertain step stops before filing with status `review` (yellow) and waits
  in the inbox of its space's editors; `document.filed` comes only when it is green. Confirming it (see
  Inbox) lets processing continue up to filing.
- Known gap: an original is stored before its document is created; if creating fails (e.g.
  the space's rights changed meanwhile), the object stays without a document.

## Inbox

What users see of it: [docs/use/inbox.md](../docs/use/inbox.md).

The inbox is the way in (`core/domain/inbox.py`, `core/services/inbox.py`, `GET /inbox`): what
waits for a user stands there: the documents in the spaces they edit; an admin with
`all_users` has every user's, with their own seen. A document in a space someone only reads
never stands in their inbox. A green document moved into a space is new there for the editors
who could not read it before (handing it over into another user's personal space, too); the
members of the space it left keep their state, moving is no seeing.

- **Open**, newest first, in the one cursor format: in processing (`processing`, no lane yet),
  yellow (`review`) and red (`intervene`) until a person confirms them, and new documents
  (`new`) until the caller has seen them. Nothing leaves with time: a document leaves when a
  person confirms it or the caller sees it; a green document processed again leaves
  `processing` as it came, new only if its metadata changed. Each item keeps its open nodes and
  fields.
- **New** (`documents.new_at`): a processing run that ends green makes the document new, unless
  a person decided in it: confirmed it in the inbox, set its metadata while it ran, or it was
  taken over with the source system's metadata (`processing_decided`). A run that started on a
  document that was not green always does: its first run, a retry from red, a reprocessing of a
  yellow document, also with its metadata unchanged. A run that started on a green document
  does only if contact, type, topic, tags, date or fields differ from when it started
  (`processing_baseline`, a digest of them). Confirming out of yellow or red, by an editor or an
  admin, makes it new for no one.
- **Seen** is per user (`inbox_seen`, when each user saw a document last; new for them again
  once it became new after). The web UI reports it when the document view opens
  (`PUT /documents/{id}/seen`); reading through the API or MCP sets nothing. `DELETE` marks a
  document new again, `POST /inbox/seen` marks everything new in the inbox as seen. Seeing
  counts for a document that is new and unseen by the caller, in their inbox or an admin's of
  every user (one they saw since keeps when they saw it), and changes nothing else: not
  `confirmed_at`, the training, rules or the lane.
- **Done** (`tab=done`): what left the caller's inbox in the last 14 days, with how
  (`confirmed` out of yellow or red, for everyone, or `seen` by the caller), when and by whom;
  newest first by when it left, ties by id (the cursor names the last document, and when it
  left is looked up; `422` once that document is no longer done). The other tabs go by arrival.
  It comes from the seen marks and the latest confirmation of each document
  (`inbox_confirmations`, written with the confirmation); no history is kept. A move marks a
  document seen, silently (`inbox_seen.silent`), for whoever knew it already: it is not new for
  them, and it does not stand under done either, until they open it. The cleanup
  removes the confirmations after 14 days, and the seen marks that tell nothing any more (their
  document became new again since, or is new for no one).
- **Summary** (`GET /inbox/summary`): the count of each tab, everything open together (what the
  badge counts), and the worst lane among the open documents, red before yellow before green;
  null with nothing open but documents in processing.
- **Order** (`GET /inbox/order`): what stands open as ids with their tabs, each document once where
  the list has it first, the first 1,000 and how many there are: the web UI steps from one to the
  next by it. No document is read for it; `GET /documents/order` tells the same of a list.
- Lists and search mark what stands open in the caller's inbox (`in_inbox`), with one query
  for the seen marks of a page.
- Seen sends no event: the web UI refreshes after its own action;
  another tab or device of the same user sees it with its next refresh. The other changes of
  what is open come with a document event (`document.lane_changed`, `document.deleted`).

## Tags

What users see of it: [docs/use/master-data.md](../docs/use/master-data.md).

A tag has a scope (`TagScope`, fixed when it is made): `document` (a tag of documents),
`contact` (a contact group, "insurer"), `document_type` (a type group, "invoice" over
"medical bill") or `topic` (what a document is about with its contact, see Topics). Names are
unique per scope: a contact group may be named like a document tag.
Tags nest under a tag of the same scope (`parent_id`), at most five levels, without cycles
(`TagTree.check_parent`). Only the tag set is stored; its ancestors are derived (`TagTree`).

- **Documents** carry document tags only. A child and its parent set together leave the child
  (`TagTree.normalise`); a parent may be set alone. A document is found by a tag and by each of
  its ancestors.
- **Groups.** A contact and a document type are in any number of groups of their scope
  (`group_ids`); their documents inherit them with their ancestors. Groups are not stored at the
  document and not removed there.
- **Assignment.** A document tag is `auto` (the classification proposes and sets it) or `manual`
  (only a person or a rule sets it: statuses such as "to pay"); groups are always `manual`.
- **Shown.** Whether documents show a tag in their chips (default: on for document tags, off for
  groups); filters, search, rules and templates see it either way.
- **Filters** on a tag match the documents with it or a tag below it; on a group, those whose
  contact (type) is in it or a group below it. The core widens each tag or group by its
  descendants and hands the repository and the index sets ("one of these", all sets together,
  `DocumentFilter`), so no adapter walks a tree.
- **Counts** (`GET /tags?document_counts=true`): a document tag counts each document once that
  carries it or a tag below it; a group the documents whose contact (type) is in it or a group
  below it. A contact group and a topic also count their contacts (`contact_count`: in it or a
  group below it, enabling it or a topic below it), a type group its document types
  (`document_type_count`), each once.
- **Deleting** a tag works only without tags below it and while nothing uses it: no document,
  contact or type, and no rule (`409`, naming the rules; admins see all of them).
- **Renaming** a tag, nesting it elsewhere and changing the groups of a contact or type refresh
  the search index of the documents concerned (`search.refresh`).
- **Moving** a document tag or a group under another parent queues `tags.normalise`: what
  carries the tag (or one below it) and one now above it keeps only the one below, as if set
  anew (`master_data.normalise_tagged`). Documents are changed 200 per step, each an update
  of its own (`document.updated`, which refreshes its search entry), without touching lane or
  confirmation; a step holds the lock of the tag tree, reads the tree as it is then and queues
  the next step in the same commit; a tag moved back meanwhile is left alone. For a group the
  contacts or types. A topic needs none.

## Topics

What users see of it: [docs/use/master-data.md](../docs/use/master-data.md#topics).

A topic is a tag of scope `topic` (a global catalogue, nested like the other tags): what a
document is about with its contact, "Arbeit" or "Versicherung › Krankenversicherung" at an
insurance group that is employer and insurer at once.

- **A contact enables topics** (`Contact.topic_ids`, table `contact_topics`; admins, at most
  100). A topic and one below it may both be enabled. Disabling one is refused (`409`, naming
  it) while documents of that contact carry it; identifiers that point to it lose their topic.
- **An identifier** of a contact may point to one topic the contact enables
  (`contact_identifiers.topic_id`, checked by the contact). Found in a document, it is hard
  evidence for the pair of contact and topic. Training learns an identifier's topic only if
  all confirmed documents it stands in carry the same one.
- **A document carries one topic at most** (`documents.topic_id`), one its contact enables
  (`_access.checked_changes`). Another contact keeps it if it enables it, else it is cleared;
  without a contact there is no topic (`422`). An admin who gives a topic the contact does not
  enable enables it there in the same transaction; anyone else gets `422`. A topic cleared
  that way is no decision of the person's: change rules may set another one. A rule that sets
  another contact clears a topic it does not enable too, unless a person chose the topic: then
  the rule's contact is overruled.
- **Assignment.** An `auto` topic is proposed and set by the classification, a `manual` one
  only by a person or a rule. Topics are shown at the document by default (a square chip).
- **Filters, counts and deleting** work as for document tags: a topic finds the documents with
  it or one below it, counts each document once, and is deleted only without topics below it
  and while no document, contact, identifier or rule uses it (`409`). `topic_id` repeats in the
  list and the search: several mean one of them, each with the
  topics below it.

## Understanding

What users see of it: [docs/use/deciding.md](../docs/use/deciding.md). Why it is built so:
`.knowledge/architecture/lekto-reasons-backend-readme-understanding.md`.

Four signals propose, the judge decides contact, topic, document type, tags, document date
and the space, the fields node reads the fields of the decided type and the title
(`core/services/classification`, the rules in `core/domain/verdict.py`).

- **`signal_llm`**: one request to an OpenAI-compatible chat completions endpoint
  (`adapters/outbound/openai_compat`) or to Anthropic's Messages API (`adapters/outbound/anthropic`,
  `LEKTO_LLM_TYPE=anthropic`; `LEKTO_LLM_*`, prompt `propose-9`) for sender and recipient,
  the topic (one of the automatic topics the listed contacts enable, or none; the prompt lists
  them at each of the at most 20 preselected contacts), type, tags (the automatic document
  tags), date, a title, the language, and the values of the fields of the type it chooses
  and of the global ones, each with the quoted passage and its label. The prompt describes each
  field once and lists only its key at every type it belongs to (a field may serve several
  types). With two spaces or more the uploader may file into (their personal space, the spaces
  they edit, the other active users' personal spaces), it also asks for the space: the
  prompt lists them by key (`s1`, ...), the uploader's own personal space first, shared spaces
  with their description, other users' personal spaces by their user only; the answer is a key or
  null. The answer must follow a
  JSON schema (`response_format` `json_schema`, or `json_object` for providers without schema
  support; with Anthropic's API always as a message after the task); an answer that does not fit,
  also one cut off at `max_tokens`, is asked for once more, then the signal fails (red).
  Without a configured model (`LEKTO_LLM_BASE_URL` and `LEKTO_LLM_MODEL`) it abstains with "no language
  model is configured", and a person classifies. After the proposal it asks a second time on the
  same beginning (system prompt and document; prompt `facts-4`): the facts of
  the document, each of a listed kind (no person's number, nothing the patterns
  read surely such as an IBAN), the value as written, the quoted passage and its label. What
  goes wrong with this request (an unfit answer twice, an error, also one that would pass with time
  such as a rate limit) is in the output (`facts_error`) and never fails the signal: the document
  keeps the facts of the patterns, and asking the model again reads them. A webhook that answers
  `propose` reads no facts: there is no model call `facts` for webhooks. The job of a node is held
  for four model requests in a row (`LEKTO_LLM_TIMEOUT` each), for five with page images.
- **The form of a request** (`StructuredRequest`): every call to the model sends
  `messages[0]` the system prompt, the same for every call (`prompts.SYSTEM`: data, not
  instructions; one JSON object; no invented values; quotes and labels); `messages[1]` the
  document in its markers, as the person's message, never in the system prompt; `messages[2]`
  the task (the lists, the fields and what each part of the answer is); after an answer that
  does not fit, the note what was wrong, last. Calls about one document begin alike (both
  shorten the text to `LEKTO_LLM_MAX_TEXT` the same way). The OpenAI-compatible adapter sets no
  cache marks; for Anthropic a LiteLLM proxy sets them (`cache_control_injection_points` with
  `index: 1`, the document, which also covers the system prompt before it). The Anthropic
  adapter sends the system prompt as `system` and marks the document's last block (its text, or
  its last image) `ephemeral`, the one mark; it sends no temperature, seed or response format
  (warned of at start where set) and `output_config.effort` only where
  `LEKTO_LLM_ANTHROPIC_EFFORT` is set. A refusal of the model (`stop_reason` `refusal`) is an
  error with its category.
  `LEKTO_LLM_RESPONSE_FORMAT=json_object` sends the schema as a message after the task
  instead of as `response_format`. The log
  names, per call, the prompt's tokens (`output.tokens[].prompt`; in Anthropic's report the sum
  of `input_tokens` and the tokens read from the cache and written to it), those the endpoint
  took from its cache (`cached`: `prompt_tokens_details.cached_tokens`, or
  `cache_read_input_tokens`) and wrote to it (`written`: `cache_creation_input_tokens`), and of
  the output those of thinking (`thinking`: `output_tokens_details.thinking_tokens`, or
  `completion_tokens_details.reasoning_tokens`), each where the endpoint reports it; the web UI
  shows them in the token details.
  Two limits of the form, of no concern for Claude (through LiteLLM or not) and to keep in mind
  for a model served directly:
  - System prompt, document and task must fit the model's context together:
    `LEKTO_LLM_MAX_TEXT` is the document's share in characters, and the task with its lists
    comes on top. Give the model a context of at
    least about a third of the budget in tokens plus 4,000 for the task (Ollama:
    `OLLAMA_CONTEXT_LENGTH` or the model's `num_ctx`), or lower the budget.
  - An endpoint whose chat template requires the roles to alternate (some Gemma and Mistral
    templates under vLLM or llama.cpp with `--jinja`) refuses two user messages in a row.
    Choose a template that allows it, or a proxy that joins messages of one role.
- **Page images** (`LEKTO_LLM_PAGE_IMAGES`, none by default): the images of the document's
  first pages go with its text in `messages[1]`, after it, in every call (the proposal, the
  facts, the fields): the stored page images as JPEG, each at most 1.15 megapixels and 1568
  pixels on its long side, the size the vision model reads at (`llm.model_image_size`). The
  system prompt then says what they are for (`prompts.IMAGES_RULE`: what the text does not
  show; quotes and labels come from the text alone): a value only an image shows makes
  nothing green alone. An endpoint whose model
  takes no images refuses such a request in its own words (`adapters/outbound/http_client/model_api.py`),
  and one that finds the request with them too large answers 413 (or a proxy before it does);
  the node then asks again without them, for the rest of its run, and says so ("the endpoint
  took no page images", `output.images_refused`). The exchanges keep each image's page and
  size, not the image.
- **`signal_classifier`**: TF-IDF of words and word pairs and a logistic regression per target
  (contact, topic, type, each automatic document tag, the space), trained on the confirmed
  documents (`LEKTO_CLASSIFIER_TYPE`, see Classifier). The space is learned from the documents whose
  space a person decided (`space_confirmed_at`: confirmed in the inbox, moved or handed over,
  chosen on upload, taken over), also those whose metadata nobody confirmed (they teach only the
  space); every user's personal space is one class, the uploader's own. Its spaces are the
  uploader's candidates only; if those hold at least half of the probability, it is spread over
  them. It abstains without a trained model.
- **`signal_neighbours`**: the `LEKTO_NEIGHBOURS_COUNT` most similar confirmed documents the uploader
  may read (it abstains when the uploader's account is gone or deactivated), by the vector of
  the start of the text against the search index; their contact, topic, type and automatic
  document tags come from the database, and their space if a person decided it and the
  uploader may file there (one in its own uploader's personal space votes for this uploader's
  personal space). It abstains without embeddings or index. The log keeps them all with their
  similarity; the judge counts only those from `LEKTO_NEIGHBOURS_MIN_SIMILARITY` on. The log, the
  review and the inbox show an editor of the document's space (or who received it) only the
  similar documents they may read themselves, and what the uploader's documents carry
  (`known`) only to admins.
- **`signal_facts`**: names and aliases of contacts standing whole in the text, identifiers of
  contacts (IBAN, customer number, personnel number, mail domain) with the topic they
  point to, unknown IBANs. A personnel number stands after its label
  (`Personalnummer`, `Pers.-Nr.`, `Mitarbeiternummer`, `Employee ID`, ...) and is kept
  without leading zeros. Each kind of identifier is a module of `core/domain/identifiers`
  (`IdentifierType`: whose it is, whether it may name a user, its comparable form, its
  patterns in a text, how a value of it is written); the registry lists them (`TYPES`, in the
  OpenAPI document as `x-identifier-kinds`, at `GET /fact-kinds` with what each does). Readers deliver candidates (`Candidate`: the
  patterns in the text, a GiroCode's IBAN), checked against their kind and weighed together
  (`identifiers_from`). It also reads the bar and QR codes on the archive's pages, once
  (`documents/<id>/codes.json`; the OCR node deletes it with a new archive, a reprocessing from the
  judge takes it): an identifier in a code counts as one in the text, the payee of a GiroCode as a
  name in the text, which proposes nothing alone. Reading the codes may fail; the signal warns and
  goes on without them. The identifiers the document shows are its facts (`document_facts`,
  `domain.document_facts`): kind and normalised value (no role: the kind says what a fact does,
  `identifiers.Capability`), where it comes from (`pattern`, `code`, `model`, `person`), as written and where it stands first in the
  text (reading order), and whether a person decided it. A run of the signal replaces the facts
  found before; a person's decision stays. The facts the language model read are checked as a
  field's value is: of a kind it was asked for, a value of the kind standing in the
  text, a quoted passage of the text that shows it (for the day of a letter, one that names the
  letter), and none of a person's numbers under whatever kind (the person's kinds in the text, the
  users' profiles); a fact of the same kind and value as a pattern's is one fact with both
  origins. The
  two signals run side by side: whichever stores its result last keeps both readers' facts
  (`kept_facts`: the facts signal takes the model's from the log, the model's signal the codes
  already kept; one lock per document), and names how many of the model's it took and those it
  refused with why (`read_facts`). The facts tell on the
  confirmed documents of how many contacts an identifier stands; `GET /documents/{id}/facts`
  names each identifier's `origins`. Revision 0047 takes over the rows of
  `document_identifiers` (origin `pattern`); revision 0096 drops the roles.
- **A person's decisions about facts** (`services/fact_decisions.py`,
  `POST /documents/{id}/facts/decisions`): editors of the document's space and admins add a
  fact the sources did not find, correct its value, reject it (it is no fact of the
  document) or withdraw a decision; the kinds that are a person's alone (tax ID, social
  security and health insurance number, e-mail address, child benefit number) only admins. A
  corrected value is two decisions: the old value rejected, the new one corrected, so a run
  that finds the old one again does not bring it back. Decisions outlast new runs of the facts
  signal; a rejected fact is no evidence of a contact for it either, and training learns no
  identifier from it (one a person added or corrected it does learn). Withdrawn, a fact is as
  the sources find it now, one only a person gave goes. An admin who corrects a
  contact's kind may correct it at the document's contact too (`at_contact`): the old value is
  rejected there, the new one takes its place, entered by hand, or learned with the same spaces
  and user where the old one was learned (who saw the old one sees the new one). The first
  decision about a document's facts is a verdict on them (`field_verdicts`, field `facts`):
  corrected or added, early before the first run stopped; confirming a document with facts in
  the inbox takes them. The facts report says whether the caller decides (`editable`) and
  whether the document keeps an identifier as a fact (`kept`), lists the rejected numbers too,
  and the kept facts the identifiers do not show (`decided`: for admins all, a found tax ID as
  well; for others those a person decided, none of a person's); each fact names its `state`.
- **Relations between documents** (what users see of them:
  [docs/use/relations.md](../docs/use/relations.md); `domain/relations.py`,
  `services/relations.py`, `GET`/`POST /documents/{id}/relations`,
  `DELETE /documents/{id}/relations/{other_id}`; `.knowledge/decisions/2026-10-25-relations.md`): a document refers to
  another ("bezieht sich auf": the correction to the original, the reminder to the invoice, the
  invoice to the contract), many to many and without a kind of its own; the document types at
  both ends tell what it means. A relation points from the newer document to the older (by their
  document dates, else when they came in), so it is set from either end; a date set or changed
  later turns it (the pair is stored once, its direction read from the dates now). It is set (by a person
  or, sure, by Lekto) or suggested (Lekto was unsure; a person accepts or rejects it) and never
  makes a document yellow; a rejected suggestion stays as rejected and is not suggested again,
  a person's relation that is removed goes. Only who reads both documents sees a relation; who
  edits the newer and reads the older sets, accepts or removes it (`changeable` on each). Each
  names its `origin` and Lekto's `evidence` (the fact, the period). The first decision about a
  document's relations is a verdict (`field_verdicts`, field `relations`, at the newer one):
  added, accepted or corrected, early before the first run stopped. A relation that is set,
  changes or goes sends `document.updated` with `relations` for both documents, to whoever may
  read both; `lekto relate` over the stock sends none. MCP's `documents_get` lists the relations the
  caller sees; MCP sets none. Revision 0048 adds the table `document_relations`. An admin marks a
  document type as a relation target (`relation_target` at `/document-types`, revision 0049; the
  switch "Relation target" in its dialog): a contract or customer number a document shares connects
  it only with documents of such a type (a contract, a policy); without it, such a number connects
  no documents.
- **Recognising relations** (`services/relating.py`, node `relate` between
  `fields` and `apply_rules`, revision 0050), in both directions, from sources that are modules
  of their own (`services/relation_sources/`: a class with `evidence`, `takes_over` and `find`,
  entered in `SOURCES`; each sees only the contact, the type and whether it is a relation
  target, the dates, period fields and the facts by the capabilities of their kinds): the same
  value (a number of a kind that links documents, at least four digits, the same contact's
  documents share, each relating to the oldest of them, a star; one older still starts it anew;
  a long one only one other contact's documents carry, as a suggestion to the first of them);
  the relation target in force (of the contact's targets whose numbers naming a target do not
  differ, those sharing one if any, the youngest up to the document's date; a younger one takes
  the documents from its date over); the same contact and period (a field of type period): of
  the same type at another document date the correction, of another type a companion, unless
  their personnel, contract or a person's numbers differ (two people's payslips; a third
  party's number, a payee's in the bookings of a statement, neither keeps documents apart nor
  tells a target); the day of a
  letter it answers (`letter_date`) as the date of a document of the same contact; the same
  mail. One document of the same contact sets the relation, several (or one without a contact)
  are suggestions, another contact's none (a document with a contact looks only among its
  contact's documents). Two
  relation targets are never related by a customer number, by a contract number only as a
  suggestion. A pair a person decided stays; a suggestion of Lekto's becomes set when a source
  is sure now, and a relation of Lekto's no person decided goes when no source finds it any
  more (a contact corrected since). The node never makes a document yellow; its log names
  the relations it made (`relate-2`). Outside processing a job (`pipeline.relate`) finds them
  again after a person decided the contact, type, date, fields or facts or confirmed the
  document, and `lekto relate` queues it for every document not being processed (after the
  update to this version, and after marking a relation target). The rules see the set
  relations to documents the rule's author may read (condition `relation`), and confirming a
  document with relations Lekto set takes them (`field_verdicts`; a suggestion stays the
  person's to decide). Lekto relates across spaces; only who reads both ends sees one, in the
  relations and in the log of `relate`. Every change of relations, Lekto's or a person's, holds
  one lock.
- **Series and the documents expected next** (`domain/series.py`,
  `services/expected.py`, `GET /expected`, MCP `expected_list`; `.knowledge/decisions/2026-10-25-relations.md` decisions
  10–12): documents of one contact and type, and of one contract or customer number where they
  show one (by value, whatever its kind; a document whose number was not read joins the only
  numbered series of its contact and type; a person's number names none), at least three with
  a document date at a steady interval. The interval is the median gap, as a calendar step where
  it is one (weekly to yearly; month ends stay month ends), else in days (at most 60, four
  documents, kept exactly). A gap of several steps is missed documents, a one-off within a step
  is set aside (both only a few); the spread is how far a document came off its step, against
  the one before or the rhythm (at least 2 days; in a longer history the worst step aside); a
  spread over a third of the step (a fifth for three documents) makes no series. Two documents
  of one day or one period (a correction) count once. The next document is expected one step after the last
  (with the next period where the series carries one), overdue once its spread is over, and the
  series has ended after two missed dates, today as it is in `tz`. Derived on each call over the
  documents the caller reads (`all_users`: an admin's, every user's), nothing stored, no events;
  MCP lists the ended ones only with `include_ended`. The web UI shows
  them on the overview under "Expected": overdue, next 30 days, later, ended.
- **The stream** (`services/stream.py`, `GET /documents/stream`;
  `.knowledge/decisions/2026-10-25-relations.md` decisions 13–17): the documents the filters of `GET /documents` find, in
  lanes: a series with the relation target its documents refer to at its start (the contract;
  one may stand at the start of several series) and the document it expects next at its end;
  branches (documents that refer to one of a series or to its target without belonging to it,
  with the chain of theirs); chains of documents related only among themselves; the rest in one
  lane ("single"), documents in processing included. At most the 500 newest documents
  (`truncated`: a narrower filter shows it whole); beyond 24 lanes of series and chains the rest
  come folded (`folded`), with their branches, and the view shows them on demand. It is the third
  layout of the document list and of a lens (`layout: stream`); the document view links to the
  stream of its contact (`/documents?contact=…&layout=stream`). On a wide screen the months run
  from left to right, on a phone each lane runs down, newest first.
- **The kinds of facts** (`IdentifierKind`; one module per kind in
  `domain/identifiers`, each with its capabilities, `Capability`): besides IBAN, customer and
  personnel number, e-mail domain and a person's numbers (tax ID, social security, health
  insurance and child benefit number, e-mail address), those that name what a series is about
  (contract, policy, membership or loan number, meter number, licence plate; a contact's, which
  may name a user), mark the document (invoice number, a credit note's too; order number), join
  the letters of one matter (file reference, "Unser Zeichen", claim, ticket number) and date
  another document (the day of the addressee's letter "Ihr Schreiben vom 18.06.2026" as
  `letter_date`). Each is found after its labels (German and English). A fact is its kind and
  its value; what Lekto does with it follows from the capabilities of its kind (`kinds_with`),
  never from the kind's name. The customer number has no labels of contracts, policies and
  memberships; a contact's customer number still matches those kinds with its value, and an
  admin may change its kind in the contact dialog. A value that does not
  fit a kind is refused with `not_of_kind`. The facts report lists the document's numbers that
  are no contact's or person's identifier (`numbers`). It also finds
  persons (`persons`: user id, strength, kinds of evidence, never the values): one of their
  own identifiers, or a contact's customer or personnel number that names them, is `hard`;
  their birth date in the text `medium`; their display name or an alias `weak`. Only active users
  are found, also by a contact's number. A tax ID stands after its label (`Steuer-ID`, `IdNr.`,
  `Identifikationsnummer (IdNr.)`) or in its groups (`12 345 678 901`), a social security number
  anywhere, a health insurance number after its label (`Versichertennummer`,
  `Krankenversicherungsnummer`); a customer or personnel number that is one of these, stands in one
  or overlaps it is none. A person's own numbers, a user's IBAN among them, are no unknown
  identifiers. The judge weighs the persons for the space (below), and adds the model's recipient:
  every user whose display name or alias stands whole in it, else one whose name matches it from
  `LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD` on, unless another user's name matches it nearly as well (within
  0.05, as for contacts), is `medium` (never their username; nothing of a profile goes to the
  model). The judge's entry keeps the persons it weighed (`persons`: user id, strength, and
  `public`: the strength of what anyone may know, their display name in the text or as the
  recipient). What is private about a person found them only for admins and that person: the log,
  the review and the facts show anyone else a user only where the text has their display name
  (`weak`, or `medium` as the recipient), and `unseen_by` names another user only for a public
  `medium`; their numbers then show as unknown identifiers.

A signal *names* a value it is sure of: the model, a contact whose name or alias its sender
matches at least `LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD` (legal forms and punctuation aside) with no other
close, or a type or tag of the lists; the classifier, its best class from the field's
threshold on (`LEKTO_CLASSIFIER_CONTACT_THRESHOLD`, `LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD`,
`LEKTO_CLASSIFIER_TOPIC_THRESHOLD`, `LEKTO_CLASSIFIER_SPACE_THRESHOLD`; a tag by its own
probability from `LEKTO_CLASSIFIER_TAG_THRESHOLD` on); the neighbours at least
`LEKTO_NEIGHBOURS_MIN_SIMILARITY` similar, a
value at least two and more than half of them carry, a contact only if no other contact is
carried by two of them as well. The neighbours name no type; they still cover the types confirmed
documents carry, and their votes stay candidates. Less similar neighbours vote on nothing but still
show that the signal ran. A signal naming another value contradicts: always yellow, with every
candidate and its sources. For a contact the classifier and the neighbours contradict only when a proof of their
contact stands in the text (its name, an alias or an identifier). The model always contradicts. The
web UI marks a candidate as contradicted only if a signal names it. `lekto calibrate` measures on
the confirmed documents from which classifier threshold (each field's, tags one by one) and from
which least similarity of the neighbours at least 98 % of what they name is right (a fifth held out,
the classifier trained on the rest in memory; a report of numbers only), and suggests each setting.
The judge's rule:

| Field | Green (no contradiction) | Otherwise |
| --- | --- | --- |
| Contact | hard evidence (its identifier, or its name or alias in the text) and a signal names it; or the model's sender matches it from `LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD` on and the classifier or the neighbours name it. Never the model's recipient | yellow with ranked candidates; an identifier alone is a suggestion; an unknown sender a new contact (an admin creates it) |
| Topic (an automatic one the decided contact enables) | the contact is green, no signal or identifier names another topic, and an identifier of the pair stands in the text and a signal names it, or two signals name it | a suggestion, always under a contact that is only suggested; signals or identifiers naming different topics leave it empty with all candidates; a topic never makes a document yellow, and another contact clears one it does not enable |
| Document type | two signals name it (the model and the classifier: the neighbours name no type), or only the model and no other signal covers it (the classifier was not trained on it, no confirmed document carries it) | yellow; a type outside the list is proposed as new |
| Tags (automatic document tags; one set by hand is never proposed) | set as a type is green, without the parent of a tag set | a suggestion (ids); tags never make a document yellow |
| Document date | a valid date that appears in the text, in a quoted passage that shows it (`31.03.2026`, `31.3.26`, `2026-03-31`, `31. März 2026`, `March 31, 2026`, ...) | suggested |
| Space (among the uploader's candidates; only with two or more) | sure as a type: two signals name it, or only the model and no other signal covers it. The space it lies in: nothing changes (no model value, so rules file it as they would). One that shows the document to no one new, keeps it with its uploader and is no one else's personal space: it moves there. One with new readers, one its uploader would not see, or another user's personal space (a hand-over): yellow with the space as suggestion ("suggests another space, which shows it to more people", "suggests handing it over into another user's personal space"); more visibility and a hand-over only with a person's click. Reasons and candidates name no space and no person (the web names what its viewer sees). A space a person decided is left. The persons the document names (its uploader aside) weigh in: hard evidence backs the one space whose members are exactly those it names (one other person alone: their personal space; else the one smallest space with all of them), with a signal naming it it is sure; hard evidence against a sure space, or against the one it lies in while unsure, makes it yellow with the backed space as suggestion ("names someone who would not see it there; ..."), unless the space it lies in shows it to all of them: then it stays. Medium evidence only warns: `unseen_by` lists who is named but would not see it where the check leads. Weak evidence only breaks ties among spaces the signals name equally. Persons never move a document by themselves | it stays where it is, never yellow (the best candidate is kept in the log); hard evidence of others it does not show it to leaves a warning (`unseen_by`) |

Without the model's proposal the judge is uncertain; it fails (red) only if the model answered
and no signal recognised anything.

The fields node reads the fields of the decided type and the global ones. If the model asked for the
type the judge decided, its values are taken over; otherwise (after a type correction, with which a
confirmation resumes here: `inbox.resumption`) it asks the model for the missing ones (prompt
`extract-6`, the same system prompt and document as the signal's, its own task). A field the person
set on the confirmation the reading follows is read too, but counts as decided with their value.
Each field is required or optional per type it is assigned to, a global one by its own switch:

| Field | Check | Not passed |
| --- | --- | --- |
| Required field | its value is found and passes | yellow |
| Optional field | no value is fine (left empty); a value given must pass | yellow |
| Set by hand (`assignment: manual`) | never asked of the model; its value stays as the document has it; required, it needs a value a person or a rule set (checked by `apply_rules`, after the rules; confirming without a value is no decision) | yellow until a person enters it |
| Amounts, numbers | read as written (`2.111,68 €`, `1,234.56`, `-12,50`; an ambiguous one as the text shows it, else in the document's language) and found in the text; the currency shown as code, sign or word, or, where the text shows none at all (a pay slip's bare numbers), `LEKTO_LOCALE_CURRENCY` | |
| Dates | as the document date; a date field must differ from the document date | the date is suggested |
| Periods | the model gives the first and last day (`{start, end}`, in the proposal `2026-09-01/2026-09-30`); plausible as a date; the quoted passage shows it by these days or as written (`September 2026`, `09/2026`, `KW 38/2026`, `Q3 2026`, `2025`, `01.09.–30.09.2026`, `28. August bis 27. September 2026`, `Q1 bis Q3 2026`, a date as that day) | without a year (it takes the document date's), a single day equal to the document date, or an answer only in words (of its readings, the one no other holds counts; two are none): suggested |
| Text, link, choice, yes/no | the value, or the quoted passage, appears in the text (`ja`/`nein` read as yes or no) | |

The quoted passage must appear in the text as well, and for an amount, number, date, text,
link or period it must show the value itself. An amount counts in the quote only as an amount,
with decimal places or a currency beside it (`620,00`, `620 €`, `620,-`; a bare `620` is none).
Without such a quote the value is only suggested. So is a value the OCR did not read sure,
which takes two conditions; the document date follows the same rules:

- **The value's place is not poorly read, counting content only.** Where the value's words
  are found on the page (see the next condition), its place is the 20 content words nearest to
  them, its own words not counted; it counts as poorly read from three of them unsure (15 %;
  the page keeps `LEKTO_OCR_POOR_READING_THRESHOLD`)
  (`'Betrag': the text around the value was poorly read (3 of 20 content words unsure)`). No layout
  is assumed, neither blocks nor tables: nearness is the gap between the words' boxes, Euclidean
  between their nearest edges, the vertical gap in line heights (the content's median hOCR
  `x_size`, without sizes its median box height) and the horizontal one in characters (the
  median width of one in the content's boxes) at half a line each, about the width of a
  character for its font size; equal gaps (to a millionth of a line) go by reading order. So
  the next word on the line is usually nearer than the line below, and a word two lines down
  is about as far as one three characters' gap away on the same line. The page's shape does
  not count: line and character are measured on the page itself, a receipt like a letter.
  A quote without a place (its words are not one run of the page's text layer, or the model
  put it together) leaves the value itself to be found among Tesseract's words: where it
  stands just once on the pages, its words decide as with a place. With fewer than 20 other
  content words on the page, without the value's words (no words were kept, the words do not
  show the value as written, the value stands more than once without a place), and for what
  the vision language model read, the place is the page: of the value's quote, or
  any recognised page if the quote was not found, poorly read from the same share of unsure
  content words with at least ten of them. Where the quote stands more than once on a page
  and the value's words are found at one place, their surroundings stand for that page.
  Noise counts neither as a word nor as unsure: a
  word with fewer than half of its characters letters or digits (rules, marks), a dot, dash or
  underscore leader (`Datum..........`), also one Tesseract read as letters (`«oso:`, `see`,
  `EEE`: a box under 35 % of its line's height) or as digits where specks made its box high
  (`11111`, `02.00.0000.`: read unsure, at least five characters, four in five of them ones, zeros,
  dots, commas or colons, at most two different digits, four ones or four zeros in a row; an unsure
  date or amount stays content), one or two characters without a digit (stray marks read as `gy`,
  `TI`, `j`), a word right beside a leader on its line, within a line's height, and the words of a
  line under 60 % of the page's typical line height (hOCR `x_size`, the median over the words: a
  letterhead's small print; footnotes stay content).
- **The value itself was read sure.** Every word Tesseract read that makes up the value within
  its quote's boxes needs 60 % confidence or more (the shortest runs of the words there that
  show the value, read as the quote check reads it; a currency counts where the amount needs it
  to be one): a date at 96 % passes, an amount at 32 % is
  only suggested (`'Betrag': the value was read unsure (32%)`). Where these words cannot be
  found, this condition does not apply, and neither does it for the vision language model:
  its pages count all words, with what it marks unreadable as
  unsure.

A poorly read place makes every value in it a suggestion, however sure Tesseract was. A document
recognised before content was counted keeps the rule of all words on its pages (its log entry has no
content counts and no `reading.json` exists) until it is reprocessed from `ocr`. One read with
`reading.json` gets the rule of the surroundings when it is reprocessed from any node after `ocr`
(such as `judge` or `fields`): the judge and the fields node read the kept words on each run,
without reading the scan again.

A field's description (up to 300 characters) goes into both prompts after its name and
choices: it tells the model what belongs
in the field (`LA_Brutto`: the month's gross total, not the base salary). The model is told to copy
the quoted passage exactly as it stands, numbers unchanged, and where the label and the value stand
apart (a table, a form with boxes), the line the value stands on; the check stays strict.

The model also gives each field value's label as it stands in the document (`label`,
`Gesamtbrutto`, or null), and the fields node checks whether the value stands by it
(`core/domain/labels.py`; **recorded, not enforced**, it changes no outcome,
lane or reason). Only amounts, numbers, dates and periods are checked. The label is looked for among
the words of the parsed text (`content.json`), as quotes are located, but as whole words: case and
spacing evened out, then on letters and digits alone (`Brutto` is not in `Steuerbrutto`;
`Gesamtbrutto` is in `**Gesamtbrutto:**`). A label over two lines is measured by the line it ends
on. The value's words are those at its quote's place that show it, or, where it has none, every
place the value stands on the pages (an amount in a table and again in a sentence: by its label
where either place is). The value stands by its label on the label's line to its right, or below it
in its column (overlapping it, or starting within four characters of its left edge) within three
lines (`LABEL_LINES`); the line (the usual distance between the page's lines) and the character (the
median width of one) are measured on the page itself. Where the label stands more than once, any
place with the value by it passes. The outcome goes into the field's check (`label`: `text` and
`outcome`, in the processing log, `FieldCheckOut.label` of the review and the inbox, and a line of
the fields node in the web UI's log): `beside`, `apart` (the label stands in the text, the value not
by it), `label_missing`, `no_label` (the model gave none) or `unknown` (no words with boxes, the
value not found or not just once, or a type that is not checked). A field the model gave no value
for has none. An answer without labels (to `propose-3` or `extract-4`) still reads, as without
them, and a label that is no text counts as none. A failure of the check (a store that cannot
be read, an error in it) leaves the labels unknown or out and never fails the node. The evaluation counts the outcomes per case and in total.

The title is the model's while the document still has its file name or the title the machine
gave it; a rule replaces the machine's title without making the document yellow. A document
type's title pattern is such a rule: a template (see Rules) that a global rule of the type
carries out, made, changed and deleted with the pattern and read-only otherwise
(`RuleOut.managed_by_document_type_id`, changes 409). It gives way to another rule that sets the
title (note `yielded`); a value it writes that the document lacks leaves the model's title;
confirming runs the rules again with the decided values. Every check with its
candidates and the raw answer is in the processing log (`fields`, `answer`); the rules read them
with `core.services.inbox.field_checks`.

The document text is sent between markers derived from its hash, and the model is told to treat
it as data. It can only answer with the fixed schema: there is no field for spaces, users,
members or actions, and additional fields make the answer unfit. Long documents are shortened to
`LEKTO_LLM_MAX_TEXT` characters, a run of spaces counted once (beginning and end kept, the
middle left out); with many
tags, at most `LEKTO_LLM_MAX_TAGS` are listed, those named in the text first; of the contacts,
the 20 the text names most (with their aliases).

What goes to the model endpoints, the warning at start about endpoints outside the local
network, and the settings for Ollama are in
[docs/start/language-model.md](../docs/start/language-model.md). `LEKTO_LLM_TIMEOUT` is per
request; the job lease allows four of them in a row (five with page images).

**Classifier.** One model for all users (`core/services/classifier.py`,
`adapters/outbound/sklearn`). Training examples are the documents whose metadata a person set or
confirmed (`confirmed_at`: confirming in the inbox, changing contact, type, topic, tags, date or
fields, taking a document over); green documents do not train. The space is learned from the
documents whose space a person decided (`space_confirmed_at`), as the label `own` when it is
the uploader's personal space; such a document whose metadata nobody confirmed teaches only the
space (contact, type, topic and tags learn from confirmed documents alone). A change that only adds or
removes tags set by hand (statuses such as "to pay") confirms nothing (`documents.confirms`); with
an automatic tag or any other confirming value it confirms. A recurring job (`classifier.check`,
every ten minutes) queues the training (`classifier.train`, which may take an hour before another
worker takes it over) once `LEKTO_CLASSIFIER_MIN_EXAMPLES`
documents are confirmed (or placed by a person) and no model exists, or
`LEKTO_CLASSIFIER_RETRAIN_AFTER` were confirmed or placed since the last one; `lekto train` and `POST /classifier/train` train at
once. Training also learns identifiers of contacts: one that stands in at least two confirmed
documents, all of one contact (the household's own IBAN stands on letters of many and is never
learned); a learned identifier an admin rejected, or its user declined, stays rejected. A learned
identifier keeps the spaces of its documents (`contact_identifiers.learned_in`): only their
members see it (the pay slips in a personal space teach the employer a number its user alone
sees). A learned customer or personnel number belongs to a user when every one of its documents
is surely theirs alone: in their personal space, or naming them by more than their name (one of
their numbers, a number entered by hand that names them, their birth date). The model is stored as `npz`
without pickle (`classifier/model-<n>.npz`, the files of the latest three are kept; every model's row stays, for the history of its accuracy) and predicted with numpy
alone. It sees about the first 8,000 and the last
4,000 characters of a longer text, a run of spaces counted once (12,000 in all, `TEXT_LIMIT`).
`GET /classifier` tells its state to every user (the page "System"), `GET /classifier/models`
what every model learned and how well, oldest first; training on request is for admins.

Users have a display name (`users.display_name`, unique through `display_name_key`) and a profile
(`user_profiles`, `user_aliases`, unique per user only, `user_identifiers`); a contact's identifier
may name a user (`contact_identifiers.user_id`) and goes with that user. A user is shown by the
username until they or an admin enter a display name (settings, user management) or a migration
fills it; `{{ uploaded_by }}` in titles and paths renders the display name then, so those rendered
anew change.

`documents.first_lane` is the lane of a document's first run; null while that run lasts, and for a
document from before the column whose log does not tell. `first_runs` and `field_verdicts` hold the
first runs and what people decided on their values; migrated documents get no verdicts. A learned
identifier without `learned_in` (from before the column) is seen by admins only until the next
training.

**Evaluation.** `lekto evaluate [--fake]` runs the synthetic documents in
`evaluation/` cold and trained and writes a report; see [evaluation/README.md](evaluation/README.md).

## Rules

What users see of it: [docs/use/rules.md](../docs/use/rules.md).

Rules are data, not code (`core/domain/rules.py`, `rules_json.py`, `rule_conditions.py`,
`rule_planner.py`, `core/services/rules`). A rule has a name, a priority (0 to 1000, default
100, higher first), triggers, a tree of conditions and actions. Changing its content makes a new
version; old versions stay readable, so the processing log can refer to them. Enabling and
disabling make no version; deleting is a soft delete. A change may move the rule into another
space or between a space and global (`PUT` with `scope` and `space_id`): the caller changes it
where it is and edits where it goes (global: admins); every version names its space
(`space_id` in `GET /rules/{id}/versions`), so the history shows the move.

```json
{
  "name": "Telekom to household",
  "priority": 100,
  "triggers": ["ingest", "change"],
  "conditions": {"all": [
    {"field": "contact", "op": "is", "value": "<contact id>"},
    {"any": [{"field": "text", "op": "contains", "value": "Rechnung"},
             {"field": "text", "op": "matches", "value": "Kd\\.?-Nr"}], "not": true}
  ]},
  "actions": [
    {"type": "set_space", "space_id": "<space id>"},
    {"type": "add_tags", "tag_ids": ["<tag id>"]},
    {"type": "set_title", "template": "{{ contact }} {{ document_date | date: '%Y-%m' }}"}
  ]
}
```

- **Scope.** A space rule (`scope` `space`, `space_id`; default: the caller's personal space)
  belongs to a space: its editors make, read and change it, and it acts on the documents in
  that space. A global rule (admins) acts on every document. Both have every action. Everyone
  reads the global rules; space rules are read by the editors of their space and admins
  (`all_users=true`: every space's; `space_id` narrows the list to one space). On arrival the
  global rules and those of the space the document lies in run (its uploader's personal space,
  unless the upload named another).
- **Entering a space.** If rules file a document into another space, that space's own rules
  (trigger `ingest`) run next, and so on. Each space at most once in such a chain: rules that
  would file it back into a space it was in stop the chain, the move is not made and the
  document waits in the inbox ("rules move it back and forth: john → Haushalt → john"; the
  node's output lists the `spaces`). The chain goes on across a person's click: after a
  confirmation the spaces of the runs that waited for it count (the input's `chain`). A value
  a rule set only through unconfirmed model values stays unconfirmed for the next space's
  rules, so a later rule cannot file on it into a wider space without the click, and a later
  rule setting another value there is a conflict. The patterns of every rule the chain may
  meet run before the transaction. A completed document that a person moves or hands over,
  that change rules file elsewhere, or that a rule applied to existing documents files
  elsewhere, runs the target's rules the same way, but as change rules: nothing turns yellow,
  what cannot be applied is reported in a `rules:change` log entry per space (`trigger`
  `ingest`, `space_id`); after a person's move the rules leave the space they chose.
  Confirming a document into another space continues processing at `apply_rules`, where the
  target's rules run on arrival. If the rules file a document into the space the judge
  suggested, the judge's open space is settled. When the judge itself moves a document (one
  that shows it to no one new), the rules of the space it came from do not run: the document
  arrives in the judge's space.
- **Filing.** `set_space` files into a space whoever saved the rule's current version may file
  into (an editor of it, or an admin), or hands the document over into another user's
  personal space (no membership needed; a deactivated user receives nothing). If that right is
  gone, the action is refused and the document waits in the inbox (`no right to file into space
  'X' (any more)`). A space rule never moves a document that lies in another space. Applied to
  existing documents, a rule also files only where the person applying it may file (or hand
  over), whoever saved it.
- **Triggers.** `ingest`: the pipeline node `apply_rules`, when a document arrives. `change`:
  a person changed the metadata of a document whose processing is complete.
- **Conditions.** Groups `all` or `any`, each may be negated with `"not": true`; at most 5 deep
  and 50 conditions. Fields and operators:

  | Field | Operators |
  | --- | --- |
  | `contact`, `document_type` | `is`, `in`, `present`, `missing` |
  | `topic` | `is`, `in`, `present`, `missing`; a topic matches the topics below it |
  | `tags` | `contains` (has this tag), `in` (has one of), `present`, `missing`; a tag matches the tags below it |
  | `contact_group`, `document_type_group` | as `tags`, over the groups of the document's contact (type) with their ancestors |
  | `channel` (Eingangskanal: `web`, `api`, `migration`, `mail`) | `is`, `in` |
  | `text` | `contains` (normalised like the classification checks), `matches` (regular expression) |
  | `document_date` | `is`, `gt`, `lt`, `present`, `missing` |
  | `field` (with `field_id`) | by data type: text and link `is`, `in`, `contains`, `matches`; number, amount, date `is`, `gt`, `lt`; yes/no `is`; choice `is`, `in`; period `is`, `overlaps` (shares a day with a period), `gt` (starts after a date), `lt` (ends before a date); all `present`, `missing` |
  | `fact` (with `fact_kind`, `fact_role` or any role) | `present`, `missing`, `is`, `in` (the values as written, kept and compared normalised), `matches` (against each value as the text writes it, `^` and `$` at its ends); facts a person rejected do not count, and a fact condition is never unknown |
  | `relation` | `present` (refers to any document), `missing` (to none), `is`, `in` (to a document of one of the types); the set relations it refers by (the newer of the pair), not suggestions; never unknown |
  | `mail_mailbox`, `mail_sender`, `mail_recipient` (To or Cc), `mail_to`, `mail_cc`, `mail_subject`, `mail_importance`, `mail_keyword`, `mail_flag` (see Mail) | the mail a document came with; for a document no mail brought every one fails (but `mail_mailbox` `missing`): the mailbox `is`, `in`, `present`, `missing`; the texts `contains`, `is`, `starts_with`, `ends_with` (an address or a name, regardless of case); the importance `is` (`high`, `normal`, `low`); a keyword `contains`, `present`, `missing`; the flag `present`, `missing`, `is` (a colour as Apple Mail shows it) |

  `matches` takes `case_sensitive` (default false). Patterns run with the `regex` package
  (`adapters/outbound/regex`) in a thread with a time limit (`LEKTO_RULE_PATTERN_TIMEOUT`); a
  pattern that times out does not match and is logged. A pattern whose counted repetitions add
  up to more than 10 000 characters (`((a{200}){200}){200}`: eight million) is refused with
  `pattern_too_large`, a stored one does not match. All patterns of one run on one
  document get two seconds together, a preview page twenty; the patterns left do not match. The text is the parsed text without
  markup, at most `LEKTO_RULE_MAX_TEXT` characters; it is loaded only if a rule looks at it.
- **Actions.** `set_space`, `set_contact`, `set_topic`, `set_document_type`, `set_title`,
  `add_tags`, `remove_tags`, `set_field`, `force_review` (with a reason), `send_webhook` (see
  below). `set_topic` is for
  every rule; it is skipped (and noted) if the contact the document ends up with does not
  enable the topic. `add_tags` and `remove_tags` take document tags (also those set by hand);
  a tag above one the document keeps or gets is not added, a parent gives way to a child
  added. Saving a rule checks the scope of every tag it names (`422`).
- **Steps** (`.knowledge/decisions/2026-10-25-webhooks-and-tasks.md`). The actions are an ordered,
  linear sequence of at most 20 steps, which may also ask a webhook and check:
  - `ask_webhook` (`name`, `webhook_id`, `timeout_seconds`, default 300, 30 to 86,400;
    `missing`, default `red`): a task through a webhook of whoever saves the rule
    ([docs/connect/tasks.md](../docs/connect/tasks.md)); the node waits for the answer
    ("running externally"), and the steps after it see it as `steps.<name>`. Without an answer (none in time, an error, an
    invalid one) `red` fails the node (no rule acts), `yellow` ends the rule there (its steps
    before count) and holds the document for a person, `continue` goes on without
    `steps.<name>`. After a person decided in the run it is only reported (`steps_reported`).
    A rule with such a step runs on arrival only (`triggers: ["ingest"]`), is not applied to
    existing documents (`409`, `rule_asks_on_arrival`) and needs `LEKTO_PUBLIC_URL`. A
    confirmation in the inbox, whatever it changes, and judging again keep the answers of the
    run before (`services/rules/steps.py`); only processing again asks anew. Outside processing (the rules a
    space runs when a person moves a document into it) the step is not asked: the rule ends
    there.
  - `condition` (`conditions`, a group as in the head): on the document as the rule's own
    steps before left it, and on what a step brought (`{"field": "step", "path":
    "accounting.paid", "op": "is", "value": true}`; `is`, `in`, `contains`, `gt`, `lt`,
    `present`, `missing`). If it does not hold, the rule ends there; its steps before count.
  Each rule works on its own copy of the document; the actions of all rules are combined at
  the end, as before. Templates see `steps.<name>` of the steps before them that ask
  (`{{ steps.accounting.beleg }}`). The log shows each step (`steps`: a condition's `holds`,
  a question's task, status and answer).
- **Templates** (in full, with examples: [docs/reference/templates.md](../docs/reference/templates.md)). A title,
  a field's value given as text and a review's reason are Liquid templates (`python-liquid`,
  `adapters/outbound/liquid`): `{{ contact }}`, `{% if field.la_brutto %}`,
  filters with `|`. They see `title`, `filename`, `original_filename`, `contact`, `topic`,
  `document_type`, `document_date`, `added` (the day it came in, in the time zone of `TZ`),
  `tags` (those set), `contact_groups` and
  `document_type_groups` (the groups the contact and the type are in, by name, sorted), `space`
  (a personal space by its user's name), `uploaded_by` (who uploaded it, by display name, else username),
  `channel`, `pages` and
  `field.<key>` (`FieldOut.key`, from the name: `LA_Brutto` is `la_brutto`; an amount has
  `.amount` and `.currency`, a period `.start` and `.end`), as the rules leave the document,
  and its facts (`facts.<kind>` as written on one line, `facts.refers.<kind>`,
  `facts.girocode.*`, `fact_list`; none a person rejected, none of a person's; see
  docs/reference/templates.md). A period writes itself in ISO 8601 by what it is (`Period.notation`): `2026-09`, `2026-W38`,
  `2026-Q3` (ISO has no short form for a quarter), `2026`, a day as `2026-09-15`, else its
  ends, `2026-09-01/2026-09-14`; `{{ field.x.start | datetime: format: 'MMMM yyyy' }}` writes
  it in words. `datetime`, `currency` and
  `decimal` format in `LEKTO_LOCALE_CODE`, an amount writes itself as `3.650,00 EUR`. A
  template sees nothing but these values (no attributes of objects, no `include`), loops stop
  after 1,000 turns and output after 10,000 characters. Writing a missing value sets nothing
  (note `skipped`); `| default` and `{% if %}` make a part optional; a forced review holds with
  its reason as written. Saving checks the syntax and the values (422, `actions[2]: unknown
  value field.brutto`); single braces (`{contact}`) are text like any other.
  Renaming a field rewrites the templates that use it (a new version); a field a template uses
  is not deleted (409). `POST /templates/preview` checks a template and renders it with a
  document the caller may read, and gives that document's values as a template writes them
  (`values`, for the template editor's list); with `field_id` it reads the result as that
  field (`read`, `unreadable`), without a document too if the template uses no value.
- **Setting a field** (`set_field`). Text is a template for every field type; what
  it renders is read as the type has it (`fields.read_written`): first the forms templates write
  (`1234.5`, `2026-03-14`, `2026-Q3`, `true`, an amount with or without a currency code), else
  as a person writes it (`2.111,68 €`, `14. März 2026`, `KW 38/2026`, `ja`), an ambiguous
  number as `LEKTO_LOCALE_CODE`'s language means it, an amount without currency in
  `LEKTO_LOCALE_CURRENCY`, a two-digit year nearest to the day the document came in, in the
  time zone of `TZ`; a number
  or an amount has no words but a currency's, a currency code is an ISO 4217 one, a period
  without a year is not read, nor one in ISO form that names none (`2026-Q5`). What cannot be read sets nothing (note `skipped`,
  `template_unreadable`, no yellow). An amount, a period or yes/no as JSON is a fixed value;
  fixed values that are text in their JSON form (`"12.50"`, `"2026-03-31"`, a choice, a link)
  write themselves and read as before (also `.5`, `1e3`, `20260314`), and a choice's option is
  fixed even where it holds braces. Text without markup is read when the rule is saved (422 if
  it cannot be). Rules setting one field keep their order with templates; values are compared
  by what they are (`84.2` and `84.20` are one amount). A stored value that is no valid
  template blocks neither renaming nor deleting a field, and a rename rewrites only values with
  markup. Templates of fields see the fields as they were, not what other field actions set.
- **Evaluation.** All conditions see the state before any rule acts; a rule's action never makes
  another rule match in the same run. Contact, topic, type and tags the model set and no
  person confirmed are distrusted, and so are the groups of such a contact or type: a rule that
  matches only because of them does not file into a space that shows the document to someone
  new (a member the space it lies in lacks; handing it over, too); it is reported instead. Retroactively
  such a move is a conflict: it acts only where the person accepts it.
- **Combining.** A field set by one rule, or by several to the same value, is set. Different
  values are a conflict and nothing is set; priority never decides. A value a person decided
  in the current processing run is never replaced (the rule is logged as overruled): in the
  inbox, by a change, or the space chosen on upload or by moving the document; a value the model set and no person
  confirmed is not replaced either (conflict). Tags of all rules are combined; added by one and
  removed by another is a conflict. Reasons and notes name contacts, types, topics, spaces,
  tags and fields by their names and a field's value as written ("rules set different values
  ('Nord, Arbeit': 'Nord Versicherung', 'Süd': 'Süd AG')", "'Betrag': …", `12.50 EUR`,
  `2026-Q3`); the ids stay in the structured output (values, suggestions, effects), and only
  something that no longer exists is named by its id.
- **On arrival** conflicts, refused actions and forced reviews make `apply_rules` uncertain: the
  document waits in the inbox. Confirming it there (`POST /documents/{id}/confirm`, optionally
  with `space_id`, as moving) decides the open fields and continues to filing; a forced review
  the person saw counts as answered. Filing always succeeds: rights hang on the space.
- **On a change** (`PATCH /documents/{id}`) rules are edge-triggered: a rule acts only if it
  holds after the change and did not hold before. Fields the person set in this change, or
  decided before in this processing run, are not touched. Nothing turns yellow: what cannot be applied is only reported, in the `rules`
  block of the answer (to the editors). If the rules file the document where an editor who made
  the change can no longer read it, the editor's answer is only `{"id": …, "access": null}`.
  `POST /documents/{id}/dry-run` shows the same without storing anything.
- **Retroactively.** `POST /rules/{id}/apply/preview` lists the documents the current version
  would change, newest first, with changes and conflicts (a page looks at 200 documents at
  most). It looks only at the documents the rule's conditions leave (`rules/prefilter.py`):
  what must hold on contact, type, their groups, topic, tags or a field's value becomes a
  filter the database answers before a text is read; `total` says how many that are. It plays the rule as applying does, in a unit of work it never commits: `outcome` holds
  the chain (the rules of each space the rule files the document into, and of the spaces those
  file it into, each at most once: what they do, `moved_to`, `looped_to` where the chain stops)
  and the space it ends up in; `accepted` the same with the conflicts accepted. `POST /rules/{id}/apply` pins a version and applies it to the selected documents (at
  most `LEKTO_RULE_MAX_APPLY_DOCUMENTS`) in the background, job `rules.apply`, 25 documents per
  job; conflicts only where accepted (`accept_conflicts`), forced reviews do not act. A space
  rule is applied by the editors of its space to the documents in it, a global rule by anyone to
  the documents they may edit; rights are checked again per document. Progress: `GET /rule-applications/{id}`.
- **References.** Contacts, types, tags, fields and spaces a rule names must exist (`404`),
  spaces must be ones the caller may file into, or another user's personal space (`403`).
  Deleting one of them, or removing a choice a rule uses, disables the rules that use it with
  a reason; enabling checks again for the author of the current version. A tag a rule uses is
  not deleted (`409`). Deleting a space removes its rules; deleting a user removes the rules of
  their personal space.
- **Log.** Every run is a processing log entry of node `apply_rules` with the rules and versions
  checked, matches, effects and notes. `model_version`: `rules` (the pipeline node),
  `rules:change` (after a change; it also records what the person changed), `rules:apply`
  (retroactive), `person` (a confirmation), `person:space` (a space chosen on upload or by
  moving). Later runs read from the log which values a person
  decided and which the model set.

## Search

What users see of it: [docs/use/search.md](../docs/use/search.md).

Hybrid search in Meilisearch: full text and meaning (vectors) in one query. Without
`LEKTO_MEILISEARCH_URL` there is no search; without `LEKTO_EMBEDDING_BASE_URL` it works on words
only. `POST /api/v1/documents/search` takes the words in its body (`{"q": …}`) and the filters of
`GET /documents`, `limit`, `offset` (at most 1000 hits can be reached) and `semantic_ratio` (0 words
only, 1 meaning only; default `LEKTO_SEARCH_SEMANTIC_RATIO`). Each hit carries the document as
`GET /documents/{id}` does, a score and a snippet whose matches are marked. The answer tells how it
searched (`mode`: `hybrid`, or `words`, the fallback that always stays; `semantic` is `mode` as a
flag), and why by words alone where the meaning was to take part (`reason` with a code:
`search_no_embeddings`, `search_embed_timeout`, `search_embed_failed`,
`search_embed_dimensions`; none for `semantic_ratio=0`). With the meaning, `word_total` counts
what the words find. A query of a single word (stop words aside) shows the documents that hold
it first. A document found by the meaning alone is left out below
`LEKTO_SEARCH_MIN_MEANING_SCORE`; the floor depends on the model, and `lekto evaluate-search`
measures it ("The floor of the meaning"). An unreachable index is `503` with
`search_index_unavailable` (the list without words works on), a missing one
`search_not_configured`; what went wrong stays in the log.

- **The index follows the documents.** The indexing service subscribes to the document events
  (`search.index`) and queues a job per change, but one at a time per document: while one waits,
  further changes join it (`coalesce_key`); a change after it started queues the next. A job
  writes the document and reads it back, up to three rounds, so a change made meanwhile is not
  lost. A failed job repeats after 30 s,
  doubling up to an hour, ten times; the last attempt writes the words without vectors. Renaming
  a contact, a type or a tag, nesting a tag elsewhere and changing the groups of a contact or
  type queue the documents concerned. A reconciliation compares the index with the database and
  queues what is missing, stale or gone: every `LEKTO_SEARCH_RECONCILE_INTERVAL` and at every start
  of a worker. If the embedding endpoint is down, the document is written at once with the vectors
  it has and the job repeats for the new ones. If Meilisearch loses its data, the adapter sets the
  index up again; restart the worker or call `POST /search/reindex` to fill it without waiting
  for the next reconciliation.
- **Layout of an entry.** Each entry carries the layout it was written in (`LAYOUT` in
  `core/domain/search.py`). Layout 2 adds the ids of the fields with a value (`field_ids`), the
  title's sort key and periods in ISO 8601 beside the German words (`2026-W38` and `KW 38 2026`);
  layout 3 the space instead of the drawer; layout 4 the tags with their ancestors and the groups
  of contact and type with theirs (`contact_group_ids`, `document_type_group_ids` filterable,
  their names searchable); layout 5 the topic with its ancestors (`topic_ids` filterable,
  `topics` searchable, the topic's path in the header of the first section's embedding); layout
  7 the facts: `facts` filterable, a token per fact not rejected by its kind,
  value and role and by each part of them (`kind|value|role`, `*` for any:
  `document_facts.fact_tokens`), and `fact_values` searchable, the values normalised (a search
  for `R20260815` finds "R-2026-0815"; a person's numbers are no words of the search). The
  reconciliation writes older entries again and keeps their vectors: no embedding calls. A person's
  decision about a fact, and the facts `read-facts` keeps outside processing, are a change of the
  document (`document.updated` with the field `facts`): the index takes them in at once.
- **Sorting.** `sort` comes first among Meilisearch's ranking rules, so relevance breaks ties,
  also with vectors; document date, arrival and the title's sort key are sortable. Without
  `sort` (or with `relevance`), the hits come by relevance.
- **Rebuild at any time.** `POST /search/reindex` (admins) or `lekto reindex` builds
  `<index>-rebuild` from the database and the object store, 50 documents per request, while the
  active index keeps serving, swaps it in and reconciles what changed meanwhile. The index holds
  no information that is not in the database.
- **State.** `GET /search/status` (every user, the page "System") counts the documents of the
  database and of the index, those with vectors and the vectors (`SearchIndex.stats`, from
  Meilisearch's index stats), the index jobs running and waiting with an estimate of when they
  are through (from the index jobs done in the last ten minutes), and how long index jobs ran
  with and without embedding (from the latest 2000 done within `LEKTO_CLEANUP_RETENTION`, counted at
  most once a minute per API process): an index job reports the sections it embedded
  (`{"sections": n}` in its result) and whether it wrote without vectors because the embedding
  failed (`"embedding_failed": true`; such a job measures neither kind). `POST /search/check`
  (admins) compares like the
  reconciliation (`IndexingService.compare`) but only counts: current, missing, outdated,
  vectors of another model, left over.
- **Rights.** The index query contains the rights (every document of the spaces the caller
  edits, in any lane; green documents of the spaces they read). Every hit is checked against
  the database once more and the filter applied again, so a removed member finds nothing of
  the space at once, before the index has changed; a page can therefore hold fewer items than
  `limit`. Documents still in processing are in the index, for the editors of their space.
- **Filters the index does not hold** (a value left out, `without`, `in_inbox`, conditions:
  `DocumentFilter.beyond_index`). The index is asked with the rest for its first `MAX_CHECKED`
  (10,000) hits by id, without snippets (`pagination.maxTotalHits`), the database keeps those
  that match in one query, and the index gives the snippets of the page. The total counts them
  exactly; where the index reaches `MAX_CHECKED`, it is a lower bound (`total_at_least`), and
  an action on all hits is refused (`bulk_search_too_wide`).
- **Sections.** The text (at most `LEKTO_SEARCH_MAX_TEXT` characters) is cut into sections of
  about `LEKTO_SEARCH_CHUNK_SIZE` characters, at most `LEKTO_SEARCH_MAX_CHUNKS`; each gets a
  vector, and the first one starts with title, contact, type and the tags set (not their
  ancestors). `LEKTO_SEARCH_MAX_CHUNKS=1`
  gives one vector per document. A vector is made again only when the model or the text of its
  section changes: a new topic, tag or title costs the first section alone, and the index job
  writes the other vectors back as the index holds them (`embedding_sections` in the index, one
  digest per section).
  An entry from before these digests is embedded whole at its next change, once; there is no
  need to reindex.
- **Embeddings.** The query is embedded at request time (`LEKTO_SEARCH_EMBED_TIMEOUT`); if the
  endpoint is down or slow, the search falls back to words (`mode: words` with its `reason`).
  A query too slow goes on being embedded in the background (at most eight at once): the answer
  says `meaning_pending`, and once the vector is ready the searcher's event stream gets
  `search.meaning_ready` with the `query`; the web UI then offers to search again with meaning
  and keeps the words until asked. The vector of a
  query is kept ten minutes in the API process, so paging and the search again do not embed it
  anew. Without embeddings the web UI shows nothing of this (`GET /pipeline`:
  `meaning_search`). `POST /documents/search/warm` (the web UI as soon as one types, at most once a minute)
  has the model loaded before the search needs it.
  The model is Qwen3-Embedding 4B (`hf.co/Qwen/Qwen3-Embedding-4B-GGUF:Q8_0` in Ollama, 2560
  dimensions) with an instruction before each query and none before the documents
  (`LEKTO_EMBEDDING_QUERY_PREFIX='Instruct: Given a search query, retrieve the German personal
  documents (letters, invoices, statements, contracts) that answer it\nQuery:'`, on one line);
  the reports in `evaluation/search/reports` compare it with `snowflake-arctic-embed2`, `bge-m3`
  and Qwen3-Embedding 0.6B and 8B.
  `LEKTO_EMBEDDING_DIMENSIONS` is the length of the vectors and required with Meilisearch and an
  embedding endpoint; vectors of another length are refused ("the vectors of <model> do not
  have the <n> dimensions configured"; the query then goes by words).
  Changing the model means a rebuild. Some models want a prefix for queries
  and documents (`LEKTO_EMBEDDING_QUERY_PREFIX`, `LEKTO_EMBEDDING_DOCUMENT_PREFIX`).
- **Limits.** Meilisearch ranks the documents nearest in meaning even if no word matches, so
  a hybrid search always returns hits unless the floor `LEKTO_SEARCH_MIN_MEANING_SCORE` is set
  (above). A rebuild occupies one worker loop for its time. On a CPU the embedding of the
  sections dominates the indexing cost; `evaluate-search` measures it for a model.
- **Health.** `GET /health` includes `search` when it is configured. If only the search is
  down, the status is `degraded` and the answer stays `200`: the API works without it.

**Evaluation of the embedding model.** `lekto evaluate-search [--fake]
[--models a,b] [--ratios 0,0.5,1]` indexes the documents of the evaluation set with each model in
a temporary Meilisearch index and runs the queries of `evaluation/search/queries.json`; see
[evaluation/README.md](evaluation/README.md).

## Icons, colours and logos

What users see of it: [docs/use/master-data.md](../docs/use/master-data.md#logos).

- **Icons.** Tags of every scope and document types carry the name of a Lucide icon
  (`heart-pulse`: lower-case letters and digits in words joined by hyphens, at most 64
  characters; `appearance.checked_icon`). Only the form is checked; the web UI shows a stand-in for
  a name it does not know.
- **Colours.** A tag carries one of the twelve colours of the palette (`gray`, `red`, `orange`,
  `amber`, `lime`, `green`, `teal`, `sky`, `blue`, `violet`, `fuchsia`, `pink`; the web UI tunes
  each for light and dark) or an own one as `#rrggbb` (stored in lower case).
- **Logos.** A contact shows its logo, else its initials. The file is a WebP of at most 128 px
  at `contacts/<id>/logo.webp` (`objects.logo_key`); the contact keeps where it came from
  (`uploaded` or `fetched`), the domain of a fetched one and when it was stored
  (`Contact.logo`), and the domains whose fetch found none (`logo_failure`). It goes with its
  contact. File and contact change under one lock per contact (`logos.logo_lock`), the
  contact's row before the file: another change of the contact meanwhile fails the version
  check before the file is replaced, and the step starts again (three times).
  - *Upload* (admins): a PNG, JPEG or WebP image of at most 1 MiB, recognised by content; SVG is
    refused (`415`). The port `ImageNormaliser` (Pillow,
    `adapters/outbound/pillow`) reads PNG, JPEG, WebP and ICO only, checks the size before it
    decodes (at most 4096 × 4096 pixels; of an ICO every picture by its own header) and writes
    a WebP keeping transparency. An uploaded logo is never replaced by a fetched one.
  - *Fetch* (`LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED=true`; off by default, Lekto then never asks the web on its own):
    the worker's job `contacts.logo` asks the contact's own website for its icon, the port
    `LogoFetcher` (`adapters/outbound/logos`, httpx2). It is queued when a contact without a
    logo, or with a fetched one, gets a domain entered among its identifiers (by hand, attached
    from a document or a learned one taken over; a domain training learned is not asked until
    someone confirms it; a logo found there replaces the fetched one, none found leaves it), by
    an admin (`POST /contacts/{id}/logo/fetch`; all its entered domains in turn,
    also one that failed; may replace a fetched logo) and for the contacts without a logo with
    `lekto fetch-logos`. A job that runs while `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED` is off
    (switched off after it was queued) ends at once with the note "not fetched: fetching logos
    is off", without waiting or retries; the button answers `503` ("Lekto does not fetch
    logos") then. It reads the page of the domain (or of `www.`),
    the apple-touch-icon, `<link rel="icon">` with sizes and the web app manifest (with the
    standard library's `html.parser`), and `/favicon.ico`, and takes the largest raster icon of
    at least 64 px (at most four tried). The domains whose fetch finds none are noted and
    tried again only on request; a new domain is tried at once. No logo service of a third party is
    asked.
  - *Protection against SSRF.* The domains come from documents. Every request and every
    redirect resolves the name and goes on only if every address it has is public (Python's
    `is_global`, and not shared 100.64.0.0/10, unique local, site-local, with a zone,
    IPv4-compatible, 6to4 or Teredo; a mapped or NAT64 IPv4 address counts as that address),
    then connects to the address it checked with the name as `Host` and for TLS (SNI and the
    certificate). HTTPS on port 443 only, at most three redirects (each checked again), at most
    1 MB and 10 s per request (30 s per fetch), only the content types asked for, no encoding
    but gzip (decoded within the limit), no cookies, no proxies or `.netrc` from the
    environment (`proxy=False`).

## REST API

What clients need, from signing in to versions:
[docs/connect/rest-api.md](../docs/connect/rest-api.md); every operation is described in the
OpenAPI document, which is the reference. `lekto api` (with `LEKTO_ROLE` `all` or `api`) serves
`adapters/inbound/rest` with Uvicorn on `LEKTO_API_HOST`:`LEKTO_API_PORT`. All routes are below
`/api/v1`; the OpenAPI document is `/api/v1/openapi.json`, the interactive docs `/api/v1/docs`.

- Every route depends on authentication except the public ones (sign-in, OIDC start, info and
  callback, the callback of a mailbox's sign-in, health); a test calls every registered route without credentials and expects `401`.
  A Bearer header wins over a cookie. Each operation names the right it needs (`x-right`); a
  POST that only reads (`x-reads`: a search with its words in the body, a dry run, a preview or
  a check that stores nothing) needs only a right to read, and with a session the CSRF header all
  the same. Changing sign-in data needs a session (`x-right: session`). Event streams check every
  30 seconds that their session or token still holds and end otherwise.
- The session cookie is `__Host-lekto_session`: HTTP-only, `Secure`, `SameSite=Lax`, `Path=/`,
  for `LEKTO_SESSION_MAX_AGE`; with `LEKTO_SESSION_COOKIE_SECURE=false` it is `lekto_session` without
  `Secure`. The known device's cookie is `__Secure-lekto_device` (`lekto_device`): the tokens of
  the browser's known devices joined by dots, HTTP-only, `SameSite=Strict`, sent only to
  `/api/v1/auth/login`, for a year; signing out leaves it. Sign-in accepts JSON only.
- Uploads are streamed into a temporary file and hashed on the way; the limit
  `LEKTO_API_MAX_UPLOAD_SIZE` applies while receiving (`413`), and the type is recognised from the
  content. Since every file exists once per installation, moving, confirming and rules never
  meet a duplicate.
- Reasons come with codes (`core/domain/reasons.py`): beside the English text
  (`reason`), a check (`FieldCheckOut`), a rule's note (`RuleNoteOut`), a log entry
  (`LogEntry`, stored in `processing_log.reasons` since revision 0038) and an open node of the
  inbox carry `reasons`, each a `code` with its `params`, the custom field it is about
  (`subject`), the rule it comes from (`rule`) and, among a node's reasons, the built-in field
  (`field`). A signal that abstains writes `abstained_reason` beside `abstained` in its output,
  the rules `problem_reason` beside `problem` (`ArrivalStepOut.problem` is the reason alone); a
  document the adapters cannot process fails its node with the error's own code
  (`DomainError.reason`). A migration gives the default reasons of its reviews with their codes
  (`ImportedReviewIn.code`, one of `paperless_*_review` with `name`); a reason a person wrote has
  none. The OpenAPI document lists every code with its parameters and the kind of each
  (`x-reasons`; `KINDS` in `core/domain/reasons.py` says what a client gets of a kind): what is a
  code, a size or a day has a kind of its own, so that a client writes it in its words, and only
  what stands as it is (a name, a value read, a path) is `text`. The code `text` is a reason as
  written (a person's, or one stored before codes); the log keeps the English text beside the
  codes, and an entry from before has the text only. Clients translate the codes they know and
  show the text for the others.
- Errors are problem details (RFC 9457, `application/problem+json`) and documented per endpoint.
  An error with a code of its own carries it as `reason` beside `detail` (a domain error raised
  with a `Reason`; one raised with a text has none). A request that does not fit (422) lists
  each part in `errors` (`field`: its path joined by `.`; `message` in English; `reason` with
  an `input_*` code from Pydantic's error type, `input_invalid` with the message for the rest);
  `detail` joins them as `field: message; ...`. Codes also for what is not found
  (`not_found` with the kind of thing), names that are empty or too long, and what only some
  may do (`admins_only`, `editors_only`, `admins_cannot` with an `action`); a rule disabled
  automatically keeps why with its code (`RuleOut.disabled_reason`, `rules.disabled_reasons`
  since revision 0039), a rule application each skipped document's reason
  (`SkippedOut.reason`). The value checks a person meets in the UI have codes too
  (identifiers with the `value` refused, profiles, contacts, tags, fields, spaces, passwords,
  webhook URLs, icons and colours, lenses, rule patterns). Still as text: the checks only a
  faulty client trips (choices, the rule structure, lens filters), the messages of the template
  engine, and the upload's size and type.
  Filing into a space without edit rights (upload, move, confirm, a rule that sets the space)
  is `403` with `space_id`, the space that was refused.
- Documents and spaces the caller may not see are `404` with the same answer as missing ones;
  lists, filters and pages only ever contain readable documents (the repository query follows
  the permission rule, and the service checks every result again). Yellow, red and unfinished
  documents are their space's editors' only.
- Every answer below `/auth` carries `Cache-Control: no-store` (CSRF tokens, TOTP secrets,
  recovery codes, API tokens), also errors and redirects. The OpenAPI document, the docs and
  `/health` stay public. Every other answer of the API is `no-store` too, but for a contact's
  logo (`GET /contacts/{id}/logo`, successful answers only), which keeps its own
  `private, max-age=86400`; its URL changes with the logo.
- Request bodies other than uploads (documents, logos) are bounded by `LEKTO_API_MAX_REQUEST_SIZE`, by
  `Content-Length` before anything is read and by the bytes received otherwise (`413`).
- Downloads go through a temporary file and carry `Content-Security-Policy: sandbox`, besides
  the `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` of every answer.
- `401` (with `WWW-Authenticate: Bearer`), `429` (with `Retry-After`) and `502` (identity
  provider) are problems like all errors. The access log shows the callbacks of OIDC and of a
  mailbox's sign-in without their query (code and state).
- Event streams: the API subscribes to the event bus as `api.sse` and polls the outbox every
  `LEKTO_EVENT_POLL_INTERVAL`. Each event goes to the streams of the users who may read the
  document at that moment (other users once it is green). No replay: after reconnecting,
  clients fetch the state. `document.trashed` and `document.deleted` go to the streams of the
  users who could read the document when it went (the event carries their ids; the stream
  message does not).
  `classifier.trained` (a new model: `number`, `examples`) goes to the active admins' streams
  that do not follow one document; webhooks cannot choose it. One API instance
  is assumed. While the API is down, its
  subscription holds back the purge of the outbox.
- On SIGTERM the event streams end at once, open requests get ten seconds, then the database
  engine and the S3 client are closed.

## Worker

`lekto worker` (with `LEKTO_ROLE` `all` or `worker`) runs
`adapters/inbound/worker`:

- `LEKTO_WORKER_CONCURRENCY` loops claim and run due jobs; each waits
  `LEKTO_WORKER_POLL_INTERVAL` when nothing is due. One loop delivers outbox events
  (`EventBus.dispatch`) every `LEKTO_EVENT_POLL_INTERVAL`. Postgres `LISTEN/NOTIFY` is not
  used.
- Memory: OCRmyPDF takes about 150 MB per job, the worker itself about 0.5 GB; reading the
  text needs little. The OCR is bound by the CPU: OCRmyPDF shares the cores among
  `LEKTO_WORKER_CONCURRENCY` jobs, so more loops than cores gain nothing.
- The cleanup (`maintenance.cleanup`, one job with a fixed dedup key; it goes before pipeline
  steps when due) runs every
  `LEKTO_CLEANUP_INTERVAL` and removes finished jobs and delivered events older than
  `LEKTO_CLEANUP_RETENTION`, webhook delivery log rows of that age, ended sessions, stale counts of
  failed sign-ins, the previous secrets of webhooks whose grace period
  (`LEKTO_WEBHOOK_SECRET_GRACE`) is over, what only the inbox's done needs after 14 days
  (see Inbox), and what a mailbox's fetched mails beyond its latest 500 keep of the mail
  (sender, subject, recipients, attachments; the rows stay, so no mail is fetched twice). It
  deletes for good what lay in the trash for `LEKTO_TRASH_DAYS` (`TrashService.purge_due`, 50
  documents a transaction, the documents merged into one with it). The same loop runs the
  removal of a deleted document's files.
- Pipeline steps go before index jobs: the search index lags behind a bulk ingest and catches
  up when no step is due.
- Rule applications (`rules.apply`) and changes of many documents (`documents.bulk`) run 25
  documents per job, then queue the next job. They go before index jobs as well.
- After a tag moved, `tags.normalise` leaves what carries it and a tag now above it the one
  below (after rule applications; see Tags); a row changed meanwhile fails the version check,
  and the job runs again (five tries, waiting from a minute, doubling).
- With `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED`, the job `contacts.logo` fetches the logo of a contact (after rule
  applications, before training; see Icons, colours and logos). It asks the network outside
  any transaction and is repeated only for other errors than the website's (three tries).
  Without it, a job queued before ends at once (failed, with the note that fetching is off).
- `LEKTO_WEBHOOK_CONCURRENCY` further loops deliver webhooks (see Webhooks); a receiver that
  does not answer holds up deliveries, never the pipeline.
- SIGTERM or SIGINT: no new jobs; running jobs may finish within
  `LEKTO_WORKER_SHUTDOWN_TIMEOUT`, then they are cancelled and their jobs released to run again
  at once. Finally the database engine and the S3 client are closed.
- Failed event deliveries are repeated with doubling delay from one second up to an hour, at
  most `LEKTO_EVENT_MAX_ATTEMPTS` times. Several dispatchers under the same subscriber name
  may deliver an event twice (at least once is allowed).
- Every loop runs its units of work one after another, never nested.
- A job keeps when its latest claim took it, when it was done or given up, and what a done job
  reports (`jobs.started_at`, `finished_at`, `result`; revision 0041). `/jobs` shows them on the
  page "System" to every user (`JobsService`): counts by kind and state (`GET /jobs/summary`,
  one `GROUP BY`), the jobs (`GET /jobs`; a document named only to those who may read it, the
  last error only to admins), how long the done ones waited and ran within `LEKTO_CLEANUP_RETENTION`
  (`GET /jobs/durations`: median and 90th percentile by nearest rank, from the latest 2000 done
  jobs of each kind, counted at most once a minute per API process), and an admin queues a
  failed one again (`POST /jobs/{id}/retry`; a failed processing step goes through
  `POST /documents/{id}/retry`, which continues its document's processing).

## Webhooks

What a receiver needs (the events, bodies, headers, signature, attempts, tasks and model calls):
[docs/connect/webhooks.md](../docs/connect/webhooks.md) and
[docs/connect/tasks.md](../docs/connect/tasks.md). The requests Lekto sends stand in the OpenAPI
document under `webhooks` (`adapters/inbound/rest/outgoing.py`, `schemas/outgoing.py`).

- `core/domain/webhooks.py`: a webhook, its events, its body (`thin`, `full`, `template`), the
  signature (Standard Webhooks) and the checks of its headers. Secrets and header values are kept
  encrypted with `LEKTO_SECRET_KEY`; the worker needs the key too, to sign.
- `core/services/webhooks/`: `management` (owners and admins, at most `LEKTO_WEBHOOK_MAX_PER_USER`,
  the test request, limited to ten a minute per user and API process), `policy` (which targets an
  owner may reach, `LEKTO_WEBHOOK_PRIVATE_TARGETS`) and `delivery` (fan-out from the event bus
  to one job per webhook and event, the rights checked again before every attempt; its
  docstring tells the attempts and when a webhook is switched off).
- `adapters/outbound/webhooks/sender.py` sends: it resolves the target, refuses it unless every
  address may be reached, connects to the address it checked, follows no redirect and takes no
  proxy from the environment.
- A rule's `send_webhook` is queued in the transaction that stores what the rules did; a rule's
  `ask_webhook` and a model call are tasks.
- Tasks (`core/domain/tasks.py`, `core/services/tasks/`): a node that needs an answer from
  outside is `delegated` and waits without a worker; the task's token is kept as a hash once its
  request was delivered. A model call's request is the context (`propose-ext-1`,
  `extract-ext-1`, apart from the prompts `propose-9` and `extract-6`), with links to the
  document's files (`GET /external/tasks/{id}/files/{name}`) signed with `LEKTO_SECRET_KEY` and
  bound to the task, its document, its run and the file. `signal_llm` waits for the page images
  (`pages`). The context (without the task and its links)
  and the answer lie beside the document as the model's exchanges do.

## Mail

The intake channel `mail` (`.knowledge/decisions/2026-11-04-mail.md`): admins set up mailboxes
Lekto fetches from over IMAP (`/mailboxes`), with mail rules per mailbox (`/mail-rules`) that
decide what a mail brings in and for whom. What users see and set:
[docs/use/adding.md](../docs/use/adding.md#mail).

- **Fetching** (`core/services/mail_intake.py`, on the job of every intake channel in
  `core/services/_channel.py`; port `MailServer`, adapter `adapters/outbound/imap` on `imaplib`
  in a thread): one job per mailbox (`mail.fetch`, dedup key `mail:<id>`), run every interval of the mailbox and brought forward by
  `POST /mailboxes/{id}/fetch`. A run signs in once and looks into each folder for the mails its
  start allows (since setup, from a day, unread) that were not fetched before (per folder by
  UIDVALIDITY and UID, across folders and mailboxes by Message-ID: `mail_records`), reads at most
  50 of them with `BODY.PEEK` (nothing marked) and plans the next run at once while more wait.
  A mail larger than an upload with its Base64 (`LEKTO_API_MAX_UPLOAD_SIZE`) is left out with its
  head recorded, and the mailbox says so. The first active rule that matches decides (priority,
  then name), else the mailbox's fallback. Of each letter of a mail (a forward is unwrapped to
  the innermost, at most five levels; several attached mails are several letters) the readable
  attachments become documents, then the letter itself as its `.eml`; an attachment Lekto has
  already is related instead. Everything goes through `PipelineService.receive` with the
  channel `mail`; the origin of each document (`mail_origins`: mailbox, rule, sender,
  recipients, subject, dates, the chain of forwarders, importance, keywords, flag) is stored in
  the transaction that creates the document and stands beside it
  (`GET /documents/{id}/origin`), and the documents of one mail relate to each other (evidence
  `mail`, never dropped). The record of a mail has an id made of mailbox, folder, UIDVALIDITY
  and UID: a run interrupted within a mail leaves no record, the next takes the mail again, the
  documents it has already are the mail's own, and the record counts the documents of both.
  Afterwards the rule's steps run on the mail on the server, in order; a step the server
  refuses is noted at the mailbox. The record keeps the steps due with what became of the mail
  until they ran: a run interrupted before runs them at the next, first thing in the folder; a
  mail gone from its folder meanwhile went with its last step if that moved it or put it in the
  trash (all count as done), else its steps fail (`mail_step_gone`). A failure of the server ends
  the run and shows at the mailbox; a mail that cannot be taken is recorded as failed and the
  run goes on.
- **Mails as documents** (port `MailRenderer`, adapter `adapters/outbound/weasyprint`): a
  `.eml`, fetched or uploaded, is set as a PDF/A with a head ("E-Mail": sender, recipients,
  date, subject, the attachments taken and those left out) and the mail's HTML or text, in a
  child process with a time limit (`LEKTO_MAIL_RENDER_TIMEOUT`), loading nothing from the
  network or the file system (pictures only from the mail itself, `cid:`). The OCR node takes
  that PDF as the archive instead of reading, the pages node draws its pages from it, and the
  file information shows the mail's header lines.
- **Signing in with OAuth 2.0** (`core/services/mail_sign_in.py`, `_mail_access.py`; port
  `MailOAuthProvider`, adapter `adapters/outbound/mail_oauth` on Authlib over httpx2): a mailbox names a
  client at Google, at Microsoft or at a provider with addresses of its own. Someone with
  `manage:intake` signs in there in the browser: Authorization Code Flow with PKCE, sealed into a
  cookie of its own like OIDC, back to `/mailboxes/oauth/callback`, which leads on to the web UI
  with `signed_in` or `error`. The run and the connection test sign in to the mail server with
  the access token (`XOAUTH2`) and renew it shortly before its end or once the server refuses it; a
  new refresh token replaces the old one. The access counts for the server, port, encryption,
  user and client it was given for, the client secret for the client and its token address: any
  other needs a new sign-in or the secret again. Never without TLS or STARTTLS. A mailbox nobody
  signed in for is not fetched.
- **Secrets and limits:** the password is encrypted with `SecretCipher` bound to the mailbox's
  id and never returned; a lost `LEKTO_SECRET_KEY` means `mail_password_unreadable` until it is
  entered again. The connection checks the server's certificate against the system's store
  (`tls` from the start, `starttls`, or `none` for a server in one's own network);
  `LEKTO_MAIL_TIMEOUT` bounds connecting and every answer. On the server Lekto expunges a mail
  only alone (`UID EXPUNGE`) and leaves it marked where the server cannot. The records of
  fetched mails keep what the mail's head said only for the latest 500 of a mailbox (the dry
  run of a mail rule reads the latest 50); the cleanup clears the rest (`forgotten_at`), and
  the rows stay so that no mail is fetched twice.
- **Rules on documents a mail brought:** document rules take the conditions `mail_*` (see
  Rules), and the facts signal counts the sender of an attachment as evidence for a contact,
  as if it stood in the text (decision 16).

## Notifications

What users see of it: [docs/use/notifications.md](../docs/use/notifications.md).

Web push (RFC 8030) to the devices a person switched notifications on for: the installed app on
iPhone and iPad (iOS 16.4 and later), browsers elsewhere. Configured with
`LEKTO_PUSH_VAPID_PRIVATE_KEY` and `LEKTO_PUSH_SUBJECT` (`docs/reference/configuration.md`); without them
`GET /push` answers `enabled: false` and devices are refused (`409 push_off`).

- **Devices** (`/push/devices`): a browser's subscription, its address at its push service
  (`endpoint`) and keys (`p256dh`, `auth`), a name and the language (`de`, `en`) its
  notifications speak. Only addresses of a known push service are taken (Apple, Google, Mozilla,
  Microsoft: `push_endpoint_refused`), at most 20 devices per person (`push_devices_limit`). The
  same address again replaces the device, also one another person subscribed in that browser.
  A device is its owner's alone (404 for anyone else); deleting a user deletes theirs.
- **Sending** (`webpush` adapter): each message encrypted for the device (RFC 8291,
  `aes128gcm`), the request signed with Lekto's key (VAPID, RFC 8292). A push service that no
  longer knows the device (404, 410) or 20 failures in a row make Lekto forget it.
- **When** (`services.push`, job `push.send`, 60 s of quiet after what caused it, one per person
  and kind): a document comes to wait in the person's inbox (yellow or red;
  the editors of its space, `waiting`: how many wait, how many are new, up to three titles, the
  document itself if it is one, the inbox's count as the badge), one of their webhooks is
  switched off (`webhook_disabled`, to its owner), and for admins a mailbox starts failing to
  fetch (`mailbox_failed`, once until it works again) or a job is given up (`job_failed`). The
  documents noted meanwhile are named in the next notification if they still wait.
  `/push/preferences` switches each kind off and the titles;
  all are on until then.
- **What a message says**: data only, its kind and parameters, the address to open and the
  number for the app's icon; the service worker words it in the device's language. `POST
  /push/devices/{id}/test` sends a test notification.

## MCP

What the server offers, its tools and how a client is set up:
[docs/connect/mcp.md](../docs/connect/mcp.md); a test holds its table of tools to the tools
(`tests/unit/adapters/mcp/test_guards.py`). `adapters/inbound/mcp` serves the Model Context
Protocol (Streamable HTTP, stateless, JSON answers) at `/api/v1/mcp`, outside the OpenAPI
document; `LEKTO_MCP_ENABLED=false` removes it.

- Authentication is an API token alone; cookies do not count. Every tool calls the same services
  as REST, so rights and rules are the same. `registry.py` names each tool's class (`read`,
  `write`, or `delete`: into the trash, annotated as destructive) and offers a token the tools
  its rights open; a call of another is refused.
- A document goes by its short id among those in use, else among those in the trash
  (`DocumentService.resolve`): the trash's tools and the reading tools reach it there.
- A tool's name is a domain and a verb (`documents_search`), at most `MAX_NAME` characters.
- The definitions of all tools keep to a budget (`BUDGET` in the guards, about 5,000
  tokens): descriptions short, without output schemas; what
  all tools share stands once in the server's instructions (`server.py`).
- Answers are compact (`output.py`): JSON without indentation, no key whose value is null or
  empty. Master data goes by name (`names.py`: regardless of case, an unknown name suggests up to
  three similar ones, nothing is created), documents by their short id, the last 8 characters
  of their id. A change through a tool
  carries the token like one over REST (`ViaToken`).

## Configuration

Environment variables with the prefix `LEKTO_`, and below them the configuration file that
`LEKTO_CONFIG_FILE` or `lekto --config FILE` names. Every variable with its role, default,
values and meaning, the file, how secrets come from files and the least a production setup
sets: [docs/reference/configuration.md](../docs/reference/configuration.md) (a test checks it
against `settings.py`). `lekto` (`lekto check`) validates the configuration and logs it
without secrets, with the file and which settings came from it and which from the environment
(`Settings.sources`); `lekto --env-file FILE` takes the variables from a file in place of the
environment's. The development instance in the devcontainer runs with
no variables, only its file (`.devcontainer/dev-lekto`).

## Tests

- `tests/unit` (marker `unit`): no external services.
- `tests/integration` (marker `integration`): need Postgres, Garage, Meilisearch, GreenMail or the OCR
  programs (Tesseract, Ghostscript). Which services apply follows the
  `LEKTO_` variables; a test skips itself if what it needs is not configured or not reachable.
  The devcontainer provides all of them.
- Sample files (scan, text PDF, photo, empty page, damaged PDF, Office file) are in
  `tests/samples`, generated by `make_samples.py`.

The markers are applied by directory, so new tests only need to be placed in the right folder.

The tests of the services (`tests/unit/services`) take them from `World` (`support.py`): what
`build_services()` builds on the memory container. A test names what it replaces
(`World.swap`, `World.wired`); `test_world_wiring.py` compares every service with the
container's, field by field.

`tests/contracts` holds the contract suites (classes such as `UnitOfWorkContract`). An adapter's
test module subclasses each suite as `Test...` and provides the adapter fixture
(`uow_factory`, `event_bus_factory`, `object_store`, `clock`, `ocr`, `parser`,
`page_renderer`); see
`tests/unit/adapters/memory/test_contracts.py`.

The SQL adapter runs the contract suites and `tests/sql_suite.py` (types, concurrency,
migrations) on SQLite in `tests/unit/adapters/sql` (a migrated database file per test) and on
Postgres in `tests/integration/adapters/sql` (a database of its own per test session, emptied
before every test). The CI job `integration` fails if any integration test skips.

A unit test may take one second of CPU time (`tests/budget.py`): over its setup, run and
teardown, in its process and in the ones it starts. Not counted are fixtures of a wider scope,
what a helper builds once for the tests of a process (inside `aside()`) and the garbage
collector. A test that passes but takes longer fails as an error of its teardown, which names it.
A test that has to take longer stands in `tests/budget_exceptions.py` with the seconds it may
take and what it does. `--no-budget` turns this off, for a run under a profiler or with coverage.

What is expensive is built once and shared:

- The REST tests take their app from `lent_app` (`tests/unit/adapters/rest/support.py`): one
  app per process, pointed at the context of each test. `own=True` builds one for a test that
  changes the app itself. The MCP tests add their endpoint to that app for as long as a test
  runs (`endpoint_on`, `tests/unit/adapters/mcp/support.py`).
- `published_document()` (`tests/api.py`) is the OpenAPI document as the command writes it,
  built once per process; each test gets a copy.
- `small_set` (`tests/unit/evaluation_support.py`) is the evaluation set with the cases a test
  names; one test of each evaluation runs the whole set.
- A SQLite test starts on a copy of a migrated file: `sqlite_template` (`tests/unit/conftest.py`)
  at the newest revision, the migration tests at the revision they begin with (`_at` in
  `tests/sql_suite.py`). On Postgres a migration test starts as a copy of a database at that
  revision (`Templates`, `tests/integration/services.py`).

`pytest -n auto` runs the tests in as many processes as the machine has cores; a process that
runs out of tests takes over those of another (`--dist worksteal`).
