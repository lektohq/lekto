<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/release/banner-dark.svg">
  <img alt="Lekto" src=".github/release/banner-light.svg" width="100%">
</picture>

[![version](https://img.shields.io/github/v/release/lektohq/lekto?label=version&color=0d6b6b)](https://github.com/lektohq/lekto/releases)
[![ghcr.io](https://img.shields.io/badge/ghcr.io-lektohq%2Flekto-0d6b6b)](https://github.com/lektohq/lekto/pkgs/container/lekto)
[![license](https://img.shields.io/badge/license-GPL--3.0-0d6b6b)](LICENSE)
[![python](https://img.shields.io/badge/python-3.15-0d6b6b)](backend/README.md)

# Lekto DMS

> [!WARNING]
> Lekto is in beta. Breaking changes can come with any release: in the REST API, the
> configuration, the database and the stored data. Read the release notes before you update, and
> keep a backup ([Backup and restore](https://docs.lekto.dev/run/backup/)). Use it in non-production environments
> only, not yet for documents you cannot afford to lose.

**Lekto DMS** is a self-hosted, headless document management system. It reads every document,
files it and finds it again, and it shows why it decided what it did. The name comes from
*lector*, the reader; the owl in the logo reads with one eye and searches with the magnifier in
the other.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site-screenshots/inbox-desktop-dark.png">
  <img alt="The inbox of Lekto: a document being processed, one to review, one that needs action, and new ones filed by themselves" src="site-screenshots/inbox-desktop-light.png" width="100%">
</picture>

## What it does

- **Explainable intake.** Upload, mail or API → text recognition (OCRmyPDF, PDF/A) → a language
  model, a classifier, similar documents and the facts of the text propose → a judgement decides
  → green (done), yellow (review) or red (action needed). A value counts only if it stands in the
  text; every step is logged and can be repeated. A vision model rereads poorly read pages on
  request. [How a document is processed](https://docs.lekto.dev/use/processing/),
  [how Lekto decides](https://docs.lekto.dev/use/deciding/).
- **Facts and relations.** Customer, contract and personnel numbers tie a document to its
  contact; documents relate to each other, and recurring ones form series with the next one
  expected. [Master data](https://docs.lekto.dev/use/master-data/), [relations](https://docs.lekto.dev/use/relations/).
- **Mail.** IMAP mailboxes with rules per mailbox: attachments become documents, the mail's text
  a PDF of its own beside them. [Adding documents](https://docs.lekto.dev/use/adding/).
- **Rules.** Global and per space, built in the web UI from conditions and actions, versioned,
  with a dry run and retroactive application; titles from Liquid templates.
  [Rules](https://docs.lekto.dev/use/rules/).
- **Search.** Words and meaning in one query, always within the caller's rights; saved views as
  lenses. [Search](https://docs.lekto.dev/use/search/), [working with documents](https://docs.lekto.dev/use/documents/).
- **People and spaces.** Native sign-in with TOTP, OpenID Connect. Rights belong to spaces, never
  to single documents. [Spaces and rights](https://docs.lekto.dev/use/spaces/),
  [users and sign-in](https://docs.lekto.dev/start/sign-in/).
- **Integration.** A REST API, signed webhooks, server-sent events and an MCP server for Claude
  and other AI clients. [Connect](https://docs.lekto.dev/connect/rest-api/).

## Get started

Lekto runs as one container image with Docker Compose, beside its database, Meilisearch and an
OpenAI-compatible model endpoint, local with Ollama or in the cloud, or Anthropic's API:
[Install](https://docs.lekto.dev/start/install/). On Kubernetes with its Helm chart:
[Kubernetes](https://docs.lekto.dev/start/kubernetes/). Coming from Paperless-ngx: [the migration](https://docs.lekto.dev/migration/).

## Documentation

[docs.lekto.dev](https://docs.lekto.dev/) describes the latest release:

| Section | Pages |
| --- | --- |
| [Get started](https://docs.lekto.dev/start/install/) | install, choose a setup, the language model, a reverse proxy, users and sign-in |
| [Run Lekto](https://docs.lekto.dev/run/container/) | the container, the network, backup and restore, updating, the commands |
| [Move from Paperless-ngx](https://docs.lekto.dev/migration/) | the migration, its plan and what comes after |
| [Use Lekto](https://docs.lekto.dev/use/spaces/) | spaces, documents, adding, processing, deciding, the inbox, master data, relations, rules, search, notifications, the system page |
| [Connect](https://docs.lekto.dev/connect/rest-api/) | the REST API, API tokens, webhooks, tasks, the MCP server, the clients |
| [Reference](https://docs.lekto.dev/reference/configuration/) | the configuration and the templates |

## Development

Lekto is headless: the REST API is the only way in, and the web UI, the MCP server and the
migration client are its clients. How the code is built and tested:
[backend](backend/README.md), [web UI](web/README.md), [image](deploy/README.md),
[devcontainer](.devcontainer/README.md).

## License

[GPL-3.0](LICENSE)
