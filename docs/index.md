# Lekto DMS documentation

Lekto DMS is a self-hosted, headless document management system. It reads every document,
files it and finds it again, and it shows why it decided what it did. The project site is
[lekto.dev](https://lekto.dev/), the code is on [GitHub](https://github.com/lektohq/lekto).

On [docs.lekto.dev](https://docs.lekto.dev/) these pages describe the latest release; in the
repository they follow `main`.

> Lekto is in beta. Breaking changes can come with any release: in the REST API, the configuration, the
> database and the stored data. Read the release notes before you update, and keep a backup. Use
> it in non-production environments only, not yet for documents you cannot afford to lose.

| Section | Pages |
| --- | --- |
| Get started | [Install](start/install.md) Lekto with Docker Compose, [choose a setup](start/setups.md) or run it on [Kubernetes](start/kubernetes.md), connect a [language model](start/language-model.md), put it behind a [reverse proxy](start/reverse-proxy.md), set up [users and sign-in](start/sign-in.md) |
| Run Lekto | [The container](run/container.md), what it reaches on the [network](run/network.md), [backup and restore](run/backup.md), [updating](run/updating.md), the [commands](run/commands.md) |
| Move from Paperless-ngx | The [migration](migration/index.md), [its plan](migration/plan.md) and [what comes after](migration/after.md) |
| Use Lekto | [Spaces and rights](use/spaces.md), [working with documents](use/documents.md) and the [trash](use/trash.md), [adding them](use/adding.md), [how a document is processed](use/processing.md) and [how Lekto decides](use/deciding.md), the [inbox](use/inbox.md); [contacts, types, fields, tags and topics](use/master-data.md), [relations and expected documents](use/relations.md), [rules](use/rules.md), [search](use/search.md), [keyboard shortcuts](use/keyboard.md), [notifications](use/notifications.md), [the system page](use/system.md); the [shortcut](use/shortcut.md) that sends shared files from iPhone, iPad and Mac |
| Connect | The [REST API](connect/rest-api.md) and its [API tokens](connect/api-tokens.md), [webhooks](connect/webhooks.md), [tasks and model calls](connect/tasks.md), the [MCP server](connect/mcp.md) for AI assistants, the [clients](connect/clients.md) pylekto and Home Assistant |
| Reference | Every variable of the [configuration](reference/configuration.md); the [templates](reference/templates.md) for titles, rules and webhook bodies |
