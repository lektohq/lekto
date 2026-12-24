# CLAUDE.md

Lekto DMS (`lekto`) is a self-hosted, headless document management system: a Python backend
(ports and adapters) and a SvelteKit web UI below `/ui`; the REST API is the only way in.

## Knowledge

The knowledge lives in the private vault `lektohq/lekto-knowledge`, checked out beside this
repository at `../lekto-knowledge` and linked as `.knowledge/` (`.devcontainer/siblings.sh`
clones and links it). Read `.knowledge/INDEX.md` first, then the notes the task needs and the
`process/` notes it touches. `.knowledge/architecture/` is binding. Commit and push every change
to the vault straight to its `main`.

Each piece of knowledge has one home (`.knowledge/process/one-home-per-knowledge.md`):

| Where | For | Content |
| --- | --- | --- |
| `README.md` | visitors | the project page |
| `docs/` (docs.lekto.dev) | users, operators, integrators | what Lekto does; how to use, run and connect it |
| other READMEs, `web/DESIGN.md` | developers | how the code is built and tested; its rules |
| docstrings, comments | developers | what the code does, briefly; `.knowledge/<folder>/<name>.md` |
| `.knowledge/` | the maintainer and Claude | why, who and when: decisions, plans, open points, process, history |

Why, who and when stand in the vault only, nowhere in this repository.

## Rules

- Plan first and wait for approval, then build in the chat; ask when a decision is missing
  (`.knowledge/process/plan-first.md`, `.knowledge/process/build-in-chat.md`). Earlier
  principles are context, not a reason to rule out an option
  (`.knowledge/process/principles-are-revisable.md`).
- Push, open a pull request or merge only when asked; merge with green CI
  (`.knowledge/process/push-and-merge.md`). A pull request fills `## Release notes`, `## API`
  and `## Docs` and carries one label (`.knowledge/process/labels.md`,
  `.knowledge/process/release-notes.md`).
- A change a user notices changes its page in `docs/` in the same pull request.
- This repository is public: no real data, only the placeholders
  (`.knowledge/process/public-repo-hygiene.md`).
- No mass job on the development or a production instance without being asked; production is
  read-only (`.knowledge/process/no-mass-jobs-without-asking.md`).
- New dependencies need agreement (`.knowledge/process/dependencies.md`).
- Back up the git-ignored `.devcontainer/*.env` and `.devcontainer/*.local.yaml` before moving HEAD
  (`.knowledge/ops/ignored-files-checkout.md`).
- Chat in German; code, commits, pull requests and `docs/` in English
  (`.knowledge/process/language.md`).
- Small, separate commits; few pull requests by area (`.knowledge/process/bundle-prs.md`). Keep
  answers short.

## Checks

Before every commit, for what changed; a change without code needs fewer
(`.knowledge/process/no-tests-without-code-change.md`):

```sh
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest -n auto
cd web && pnpm lint && pnpm format:check && pnpm check && pnpm test && pnpm build
cd migration && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run --project backend yamllint .                # YAML files, in the root
uv run --project backend zensical build --strict   # docs/, docs-site/, zensical.toml, in the root
cd backend && uv run pytest tests/unit/test_docs.py    # docs/: bold labels, links
python3 -m unittest discover -s .github/scripts    # .github/, Docker files, versions, in the root
```

A failing test names what to do (`web/openapi.json` out of date, `API_VERSION`, `web/api-history`).

## Layout

| Path | Content |
| --- | --- |
| `backend/` | the Python package `lekto` ([backend/README.md](backend/README.md)) |
| `web/` | the web UI ([web/README.md](web/README.md), [web/DESIGN.md](web/DESIGN.md)) |
| `migration/` | the migration client from Paperless-ngx, a uv project of its own |
| `docs/`, `docs-site/`, `zensical.toml` | the documentation and its site docs.lekto.dev |
| `deploy/`, `Dockerfile` | the image ([deploy/README.md](deploy/README.md)) |
| `docker/` | Compose examples and the Helm chart with the published images |
| `examples/` | example documents and evaluations, each with its README |
| `.devcontainer/` | the devcontainer and the development instance; pylekto, lekto-homeassistant and lekto-presets beside it in `/workspaces/` |
