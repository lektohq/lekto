# Install

Lekto runs as one Docker image, `ghcr.io/lektohq/lekto`, for `amd64` and `arm64`. The quickest
start is Docker Compose with the examples in the repository's
[`docker/`](https://github.com/lektohq/lekto/tree/main/docker) folder: one container with SQLite
and the files on a volume, Meilisearch beside it.

## What you need

- Docker with Compose 2.24 or newer.
- A language model and an embedding model behind an OpenAI-compatible endpoint, for example
  Ollama, the language model also behind Anthropic's API ([Language model](language-model.md)).
  Without them documents wait in the inbox for a person, and the search finds words only.

## Start

```sh
git clone https://github.com/lektohq/lekto.git   # or copy the folder docker/
cd lekto/docker
cp .env.example .env
```

Fill in `.env`; every example needs three values:

| Variable | Value |
| --- | --- |
| `LEKTO_SECRET_KEY` | `openssl rand -base64 32` |
| `LEKTO_ADMIN_PASSWORD` | the password of the first admin, `admin` |
| `MEILI_MASTER_KEY` | `openssl rand -hex 32` |

```sh
docker compose up -d
docker compose ps        # wait for "healthy"
```

Open <http://localhost:8000/> (another port: `HTTP_PORT` in `.env`) and sign in as `admin` with
`LEKTO_ADMIN_PASSWORD`. Lekto creates this admin at the first start, while there is no admin;
afterwards the two variables are ignored and never change the account.

Without a proxy the example publishes its port on `127.0.0.1` only and runs over plain HTTP
(`LEKTO_SESSION_COOKIE_SECURE=false`). Put a TLS proxy in front before anyone else uses it
([Reverse proxy](reverse-proxy.md)).

## The secret key

`LEKTO_SECRET_KEY` is required by every container. It encrypts, among other things, the second
factors, the secrets and headers of webhooks and the passwords and accesses of mailboxes
([what it protects](../reference/configuration.md#sign-in-and-sessions)). Losing it means losing
them all, so keep it in your password manager, not only in a backup. Never copy a key from an
example or from the devcontainer: the devcontainer's is public, and Lekto refuses it with secure
cookies.

## Configuration

Lekto reads environment variables with the prefix `LEKTO_`, and below them an optional
[configuration file](../reference/configuration.md#the-configuration-file) in YAML, TOML or JSON.
The Compose files pass on what they name from `.env`. Every variable, with its default, values
and meaning: [Configuration](../reference/configuration.md).

An invalid or contradictory value stops the start with a message that names every variable
concerned: see it with `docker compose up` without `-d`, or with `docker compose logs lekto`. A
running container prints its effective configuration, secrets masked:

```sh
docker compose exec lekto lekto-run lekto check
```

## Secrets as files

The examples pass the secrets as variables from `.env`. That is simple, but such a value is also
stored, readable by every process, in `/run/s6/container_environment` inside the container, and
shows in `docker inspect`. Where others can inspect your containers, pass the secrets as files
(Docker secrets): `LEKTO_<NAME>_FILE=/run/secrets/…`. The file's content, without one trailing
newline, is the value; setting both `LEKTO_<NAME>` and `LEKTO_<NAME>_FILE` is an error. The files
must be readable by `PUID`:`PGID` ([The container](../run/container.md)). Meilisearch has no such
variable: its key is always an environment variable of its container.

## Next

- [Choose a setup](setups.md): Postgres, S3, more workers.
- [Kubernetes](kubernetes.md): the Helm chart in place of Compose.
- [Language model](language-model.md): the models and what they are sent.
- [Reverse proxy](reverse-proxy.md): HTTPS in front of Lekto.
- [Users and sign-in](sign-in.md): accounts, the second factor, single sign-on.
- [Move from Paperless-ngx](../migration/index.md): take an existing archive over.
