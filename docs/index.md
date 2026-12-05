# Lekto DMS documentation

Lekto DMS is a self-hosted, headless document management system. It reads every document,
files it and finds it again, and it shows why it decided what it did. The project site is
[lekto.dev](https://lekto.dev/), the code is on [GitHub](https://github.com/lektohq/lekto).

On [docs.lekto.dev](https://docs.lekto.dev/) these pages describe the latest release; in the
repository they follow `main`.

> Lekto is in beta. Breaking changes can come with any release: in the REST API, the configuration, the
> database and the stored data. Read the release notes before you update, and keep a backup. Use
> it in non-production environments only, not yet for documents you cannot afford to lose.

| Page | Content |
| --- | --- |
| [Configuration](reference/configuration.md) | Every `LEKTO_` variable: default, values, meaning |
| [Templates](reference/templates.md) | Templates for titles, rules and webhook bodies |
| [API tokens](connect/api-tokens.md) | API tokens: presets, the rights of each area, admin rights |
| [Shortcut](use/shortcut.md) | The shortcut that sends shared files from iPhone, iPad and Mac |

More in the repository: the image, its roles, volumes, reverse proxy, backup and updating in
[deploy/README.md](https://github.com/lektohq/lekto/blob/main/deploy/README.md); Compose examples
in [docker/](https://github.com/lektohq/lekto/tree/main/docker); the migration from Paperless-ngx
in [migration/README.md](https://github.com/lektohq/lekto/blob/main/migration/README.md).
