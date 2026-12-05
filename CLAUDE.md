# CLAUDE.md

Lekto DMS (technical name `lekto`) is a self-hosted, headless document management system.
Python backend, hexagonal (ports and adapters); the REST API is the only way in.

## Layout

| Path | Content |
| --- | --- |
| `backend/` | Python package `lekto`: `core` (domain, ports, services), `adapters` (inbound, outbound), `composition` |
| `web/` | Web UI: SvelteKit single-page app below `/ui`, client generated from `web/openapi.json` (see `web/README.md`); design system in `web/DESIGN.md` (binding); `web/api-history`: every released API from 0.16 on, with its breaks |
| `migration/` | Paperless-ngx migration client: separate uv project `lekto_migration` (`plan`, `check`, `prepare`, `run`; see `migration/README.md`) |
| `docs/` | User documentation: `configuration.md` (every `LEKTO_` variable), `templates.md` (Liquid templates), `shortcut.md` (the Apple shortcut), `api-tokens.md` (rights of API tokens); plain GitHub Markdown, published as docs.lekto.dev |
| `docs-site/` | The documentation site docs.lekto.dev: Zensical's theme (`theme/`), the Cloudflare Worker (`wrangler.jsonc`), `README.md`; the site's config is `zensical.toml` in the root |
| `deploy/` | Runtime image files (s6-overlay services, `image/rootfs`), `test-image.sh`, `README.md` (operation, backup) |
| `examples/` | `model-calls/`: an example consumer of model calls through a webhook (Python, standard library only, Ollama) and a Compose extension to try it; `documents/`: 325 synthetic documents of one household in every quality stage, `manifest.json` with what Lekto should find, search queries for `evaluate-search` (`search/`), their generator (`generate.py`, see its `README.md`); `mcp-eval/`: questions about those documents asked through Claude Code with Lekto's MCP server, hits and tokens (`seed.py`, `tasks.py`, `run.py`, see its `README.md`); `page-images/`: what the page images in the model's requests bring, measured on those documents per variant (`run.py`, `report.py`, see its `README.md`) |
| `docker/` | Compose examples with the published images (`ghcr.io/lektohq/lekto:latest`): SQLite, Postgres, extensions (workers, S3, Ollama, Caddy, Traefik, nginx), migration; settings in `.env` (`.env.example`) |
| `.devcontainer/` | Devcontainer: Compose services (Postgres, Garage, Meilisearch, GreenMail), the fixed credentials for tests and CI (in `compose.yml`), the development instance (`README.md`, `dev.local.env.example`, `dev-setup.sh`); pylekto, lekto-homeassistant and the vault beside it at `/workspaces/pylekto`, `/workspaces/lekto-homeassistant` and `/workspaces/lekto-knowledge` (`siblings.sh` clones them and links `.knowledge` in each project; own repositories, own pull requests), `uv` with an environment of its own per project |
| `.vscode/tasks.json` | VS Code tasks that run the development instance from the devcontainer (start, stop, migrate, UI, reindex, render-pages, read-facts, relate, migration) and the audit (`.devcontainer/audit.sh`: zizmor, pip-audit, pnpm audit; by hand, not in CI) |
| `Dockerfile` | Stages `base`, `deps`, `app`, `s6`, `web` (UI build), `dev` (devcontainer) and `runtime` (production image); `migration/Dockerfile` builds `lekto-migration` |
| `.knowledge/` | The knowledge in German as small notes with frontmatter: `architecture/` (binding), `decisions/`, `open/` (what is open), `closed/` (answered), `process/`, `ops/`, `history/` and more; read `INDEX.md` first, `INDEX-archive.md` holds what is done and the history, `README.md` the rules. A link to the private repository `lektohq/lekto-knowledge`, checked out next to this one at `../lekto-knowledge` (`/workspaces/lekto-knowledge`), shared with pylekto and lekto-homeassistant; ignored by this one (see "Working style") |

## Commands

Run in `backend/` (inside the devcontainer, where all services are available):

```sh
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run pytest                    # all tests; integration tests skip if a service is unreachable
uv run pytest -m unit            # no external services
uv run pytest -m integration     # needs Postgres, Garage, Meilisearch, GreenMail, OCR programs
uv run pytest -n auto            # in parallel (pytest-xdist); CI uses -n logical
uv run lekto                     # validate LEKTO_ configuration (= python -m lekto.composition)
uv run lekto migrate             # bring the configured database to the newest schema
uv run lekto check-schema        # exit 0 if the schema is at the newest revision
uv run lekto api                 # serve the REST API until SIGTERM
uv run lekto worker              # run the worker until SIGTERM
uv run lekto --env-file ../.devcontainer/dev.local.env reindex   # a command on the dev instance
```

YAML files (workflows, Compose files, GitHub settings), in the repository root, with the rules of
`.yamllint` (CI runs it in the job `yaml`):

```sh
uv run --project backend yamllint .
```

The documentation site, in the repository root (`docs-site/README.md`; CI builds it in the job
`docs`, a dead link fails):

```sh
uv run --project backend zensical serve -a localhost:8001   # http://localhost:8001
uv run --project backend zensical build --strict  # into site/
```

Web UI, in `web/` (`web/README.md`):

```sh
pnpm install
pnpm lint && pnpm format:check && pnpm check && pnpm test && pnpm build
pnpm dev                         # Vite on :5173 below /ui, /api proxied to the API on :8000
```

After an API change: `uv run python -m lekto.composition.openapi ../web/openapi.json` in `backend/`,
then `pnpm gen:api` in `web/` (a backend test fails while `web/openapi.json` is out of date).

Image (in the repository root; s6-overlay, `LEKTO_ROLE`, `PUID`/`PGID`; see `deploy/README.md`):

```sh
docker build --target runtime -t lekto:local .
deploy/test-image.sh lekto:local     # starts it with SQLite: migration, health, user, roles, a PDF, stop
docker build -t lekto-migration:local migration
```

Publishing a release on GitHub runs `.github/workflows/release.yml`: it builds `lekto` and
`lekto-migration` (amd64, arm64) with the version from the tag and pushes them to ghcr.io;
`lekto-migration` only when `migration/` changed since the previous release (else that release's
image gets the tags); the tags (version, `beta`/`stable`, `latest`) come from
`.github/scripts/image_tags.py`
(`python3 -m unittest discover -s .github/scripts`). For a release that got `latest`, a last job
tells the homelab its version (`workflow_dispatch` of its `lekto-release.yml`, secrets
`HOMELAB_DISPATCH_REPO` and `HOMELAB_DISPATCH_TOKEN`; see `deploy/README.md`).
`.github/workflows/site.yml` asks lekto.dev to rebuild (`repository_dispatch` `lekto-release`,
organization secret `LEKTO_DEV_DISPATCH_TOKEN`), which then shows the new version.
`.github/workflows/docs.yml` builds the documentation of the latest release and deploys it to
docs.lekto.dev (secrets `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` in the environment `docs`;
`docs-site/README.md`).
The repository carries the version `0.0.0.dev0`.

A release whose API changed since the previous one (`API_VERSION`) needs the pylekto of that API
first, so `lekto-migration` brings the client of its own API: release pylekto from the
`openapi.json` of `main` with the version of the release draft (see pylekto's `CLAUDE.md`), raise
`pylekto==` in `migration/` and in the backend's dev group in a pull request (label
`dependencies`, no other merge before the release), then publish Lekto. `release.yml` warns when
the pylekto of `migration/uv.lock` speaks another API (`.github/scripts/pylekto_api.py`).

Every action in a workflow is pinned to its commit with the version in a comment
(`uses: actions/checkout@<sha> # v6.1.0`, which Renovate updates); a test in `.github/scripts`
fails on a tag.
The base images of both Dockerfiles stand with tag and digest (`python:3.15.2-slim-trixie@sha256:…`;
Renovate updates both); a test there fails on a tag alone.

Migration client, in `migration/` (`migration/README.md`):

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Run all five checks before every commit; with changes in `web/` also the web UI's checks, with
changes in `migration/` its checks, with changes to YAML files yamllint, with changes in `docs/`,
`docs-site/` or `zensical.toml` the strict build of the documentation site.

A change that touches no code needs no tests, type check or build
(`.knowledge/process/no-tests-without-code-change.md`): Markdown alone (a README, `web/DESIGN.md`,
this file) needs no check, docstrings and comments alone only the linter and the formatter of their
project (`uv run ruff check . && uv run ruff format --check .`, `pnpm lint && pnpm format:check`).
The strict build of the documentation site stays for what it publishes.

## Architecture rules

- `core` is plain Python: no framework imports (no FastAPI, SQLAlchemy, Pydantic settings, structlog,
  S3 or HTTP clients). It logs through the standard library `logging`.
- Ports are Python protocols defined in `core/ports`; adapters implement them and name their port
  among their bases (`class S3ObjectStore(ObjectStore)`), so "Go to Implementations" finds them.
  A port declares plain attributes, not properties, for what an adapter sets in `__init__`.
  `adapters/outbound/README.md` lists every port with its adapters; a test builds the table
  from the classes and fails when it differs.
- Only `composition` knows which adapter implements which port. Inbound and outbound adapters never
  import each other, and neither do the inbound adapters (REST, MCP, worker, evaluation) among
  themselves: what more than one of them needs lives directly in `adapters/inbound`. `lint-imports`
  enforces this; keep it green.
- Every port gets an in-memory adapter and a contract test suite that every real adapter passes.
  The pattern matcher and the template renderer are the stated exceptions: the `regex` and
  `liquid` adapters need no service and serve the memory container too.
- Configuration is environment variables with prefix `LEKTO_` only, no config file. Secrets also work
  as `LEKTO_<NAME>_FILE`; both set is an error. See `backend/src/lekto/composition/settings.py`;
  every variable has a row in `docs/configuration.md` (a test checks names, roles, values, secrets).
- Async throughout (FastAPI, SQLAlchemy async, async HTTP clients).
- Tests: `tests/unit` (marker `unit`) needs no services, `tests/integration` (marker `integration`) does.
  Markers are applied by directory. Contract suites live in `tests/contracts`; adapters subclass them.
  The SQL adapter runs them on SQLite (unit) and Postgres (integration).
- Schema changes: change `adapters/outbound/sql/tables.py` and add an Alembic revision in
  `adapters/outbound/sql/migrations/versions`; a test fails if the two differ.
- State change, domain events and follow-up jobs go through one `UnitOfWork` and one commit.
- The web UI talks to the REST API only. Every text a user reads is in `web/messages/{en,de}.json`;
  a test fails on raw text in markup.
- The web UI follows [`web/DESIGN.md`](web/DESIGN.md), binding like `.knowledge/architecture/`:
  tokens, type scale, components, patterns, texts (German in the polite "Du" with a capital D). Read
  it before changing anything in `web/`. A change it does not cover, or a deviation, needs a
  decision and a change of `web/DESIGN.md` in the same pull request; never work around it in a
  component. A decided pattern gets a guard test (`.knowledge/process/design-rules-enforced.md`).

## Labels

The rules in `.knowledge/process/labels.md` and `.knowledge/process/release-notes.md`.
Every pull request carries exactly one category label from `.github/labels.yml` (`new-feature`,
`bugfix`, `enhancement`, `refactor`, `performance`, `maintenance`, `ci`, `documentation`,
`dependencies`, `dev-deps`, `breaking-change`); the Release Drafter builds the release notes from
them. Renovate (`renovate.json`, the hosted app) labels its own: `dependencies`, `dev-deps`
(development dependencies, the devcontainer), `ci` (actions); it suggests a version 10 days after
its release at the earliest, a fix of a known vulnerability (OSV, `[SECURITY]`) at once. The
non-major updates come as one collective pull request per label ("runtime dependencies",
"development dependencies", "GitHub Actions"), so each still carries one label; a major update
and a security fix come on their own, and so does bits-ui (its updates change how dialogs, menus
and tooltips behave). The branches of `dev-deps` and `ci` carry the prefix `dev-`
and `ci-`, so a package in files of two labels (Postgres, Node) gets one pull request per label.
The version bump follows the labels (`breaking-change` or `major`: major; `new-feature` or
`minor`: minor; else patch). Tobi publishes and tags the release from the draft.
A pull request a user notices fills the section `## Release notes` of its description with one
sentence on what changes for them; it stands under the title in the release notes. A pull request
that changes the REST API (`web/openapi.json`) fills `## API` with one line on what changes in it;
the release notes list it in the section "REST API" with that line.
Such a pull request also raises `API_VERSION` (`backend/src/lekto/adapters/inbound/rest/version.py`,
`MAJOR.MINOR`) once per release: the first change of the API after a release raises it, any further
one until the next release only sets the new `FINGERPRINT`. During the beta `0.MINOR`, MINOR for
any change; from the first release without beta, starting at 1.0, MAJOR for a change that breaks a
client (only with the label `breaking-change`), MINOR for one that adds. A test fails while the API
changed and the fingerprint did not (it names the new `FINGERPRINT`). The line under `## API` names
the new version.
Every released API from 0.16 on stays in `web/api-history` for pylekto, which speaks all of them:
before raising `API_VERSION`, save the released `openapi.json` there and name its release
(`web/api-history/README.md`). A test compares the API with the newest one there and fails until
`web/api-history/breaks.json` names each change that breaks a client of it, with why; during the
beta a break is allowed at any time, the list only makes it a known one.

## Language

Code, comments, commit messages and documentation (README, docstrings) are English. The notes in
`.knowledge/` are German (`.knowledge/process/language.md`). Titles and texts of pull requests,
commits and release notes name a UI element by its label in `web/messages/en.json`
(`.knowledge/process/english-ui-names.md`).

## Public repository

This repository is public. No real data goes into code, tests, comments, documentation, commit
messages or pull request texts: no names of persons or companies, no numbers, addresses, IP
addresses or host names from a real instance, not even when a test recreates a case from one. The
placeholders are fixed:

| What | Placeholder |
| --- | --- |
| A company | a name with "Muster" in it (`Muster Bäckerei`, `Muster Versicherung`) |
| A woman, a man | `Jane Doe`, `John Doe`; a second woman `Erika Mustermann` |
| A surname alone | `Mustermann` |
| A number | `12345` |
| An IP address | `127.128.129.23` |

Before every push, read the diff, the commit message and the pull request text for real values
(`.knowledge/process/public-repo-hygiene.md`).

## Working style

- Plan first (`.knowledge/process/plan-first.md`): read `.knowledge/INDEX.md` first
  (`INDEX-archive.md` holds what is done and the history), then the notes the task needs and the
  `process/` notes it touches, named with each rule here; propose a plan, wait for approval.
- Decisions, plans, open points, working rules and history live only in the private repository
  `lektohq/lekto-knowledge`, checked out next to this repository and linked as `.knowledge/` (the
  devcontainer's `siblings.sh` clones and links it before every start), as one note per piece of
  knowledge with YAML frontmatter (`.knowledge/README.md`, `.knowledge/process/knowledge-notes.md`;
  `uv run tools/index.py` lints it with yamllint, checks the notes and writes the indexes). What
  is open is the list of `.knowledge/open/`; an answered note moves to `closed/` once what it found
  out stands in a current note. Commit and push every change to them straight to its `main`;
  nothing stays only local, and none of it goes into this repository. Docstrings point at notes as
  `.knowledge/<folder>/<name>.md`.
- If something is unclear or a decision is missing, ask before implementing. Do not deviate from
  the decisions in `.knowledge/architecture/` and `.knowledge/decisions/` on your own.
- New dependencies need agreement first (`.knowledge/process/dependencies.md`).
- Push and open a pull request only when Tobi asks; merge after his look and with green CI
  (`.knowledge/process/push-and-merge.md`, `.knowledge/process/check-ci-before-merge.md`).
- No reindex, restart, training or other mass job on the development or a production instance
  without being asked (`.knowledge/process/no-mass-jobs-without-asking.md`).
- Small, thematically separate commits; many small findings in few pull requests by area
  (`.knowledge/process/bundle-prs.md`). Keep answers short and precise.
