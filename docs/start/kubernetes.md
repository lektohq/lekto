# Kubernetes

The Helm chart in
[`docker/helm/lekto`](https://github.com/lektohq/lekto/tree/main/docker/helm/lekto) runs Lekto on
Kubernetes. By default it starts one pod with API and worker (`LEKTO_ROLE=all`), SQLite and the
files on a volume, and Meilisearch beside it. Like the Compose examples it runs the image
`ghcr.io/lektohq/lekto:latest`. The chart is not published in a Helm repository: install it from
the folder.

## What you need

- Kubernetes 1.19 or newer, Helm 3 and a default StorageClass.
- A language model and an embedding model behind an OpenAI-compatible endpoint, the language
  model also behind Anthropic's API ([Language model](language-model.md)).

## Install

```sh
git clone https://github.com/lektohq/lekto.git
cd lekto
kubectl create namespace lekto
read -rsp 'Password of the first admin: ' admin_password; printf '\n'
kubectl -n lekto create secret generic lekto \
  --from-literal=admin-password="$admin_password" \
  --from-literal=secret-key="$(openssl rand -base64 32)" \
  --from-literal=meili-master-key="$(openssl rand -hex 32)"
unset admin_password
helm upgrade --install lekto ./docker/helm/lekto -n lekto --wait --timeout 10m
kubectl -n lekto port-forward svc/lekto 8080:80
```

Open <http://localhost:8080/> and sign in as `admin`. The Secret holds the secret key: keep it in
your password manager and with your backups ([The secret key](install.md#the-secret-key)).

## Settings

`values.yaml` lists the settings in sections, each value with a comment:
`helm show values ./docker/helm/lekto`. Put your own in a file and pass it with
`-f values-custom.yaml`. A value you leave empty keeps Lekto's default
([Configuration](../reference/configuration.md)).

| Values | For |
| --- | --- |
| `image`, `imagePullSecrets` | another registry or a mirror, a fixed version |
| `auth.existingSecret`, `meilisearch.existingSecret` | Secrets of another name |
| `persistence`, `meilisearch.persistence` | StorageClass, size, or an existing claim |
| `database`, `objectStorage`, `search`, `ocr`, `worker` | Lekto's settings by topic |
| `meilisearch.enabled: false`, `meilisearch.url` | a Meilisearch of your own |
| `env`, `envFrom` | settings the sections do not name, or from ConfigMaps and Secrets |
| `extraVolumes`, `extraVolumeMounts` | files: a configuration file, secrets as files, an intake folder |
| `resources`, `meilisearch.resources` | CPU and memory for OCR and search |

A password comes from a Secret, for example for Postgres:

```yaml
database:
  type: postgres
  host: postgres.database.svc
  name: lekto
  user: lekto
  passwordSecretRef:
    name: lekto-database
    key: password
```

Set each setting in one place only: a section, `env`, `envFrom` or the configuration file. SQLite
needs a disk with reliable file locks, never a network share ([Choose a setup](setups.md#database)).

## HTTPS

The chart creates an Ingress or a Gateway API `HTTPRoute`, not both. `forwardedAllowIPs` names the
addresses of the controller that forwards requests to Lekto.

```yaml
forwardedAllowIPs: "192.0.2.0/24"
ingress:
  enabled: true
  className: nginx
  host: lekto.example.org
  annotations:
    cert-manager.io/cluster-issuer: example-issuer
    nginx.ingress.kubernetes.io/proxy-body-size: 100m   # api.maxUploadSize
  tls:
    enabled: true
    secretName: lekto-tls
```

ingress-nginx takes 1 MiB per request unless told otherwise; another controller needs the same
room for uploads ([Reverse proxy](reverse-proxy.md)). Without cert-manager, leave out its annotation
and name an existing TLS Secret.

```yaml
forwardedAllowIPs: "192.0.2.0/24"
gateway:
  enabled: true
  hostname: lekto.example.org
  parentRefs:
    - name: shared
      namespace: gateway-system
      sectionName: https
```

The Gateway's listener holds the certificate and must allow routes from Lekto's namespace.
`gateway.tls.enabled: false` is for a listener with plain HTTP.

With a proxy of your own, set `publicURL` to its HTTPS address, `secureCookies: true` and
`forwardedAllowIPs` to its addresses. Upload limits and the event streams: [Reverse proxy](reverse-proxy.md).

## Single sign-on

Register Lekto with the provider as a confidential client, redirect URI
`https://lekto.example.org/api/v1/auth/oidc/callback`, and put the client secret in a Secret.

```yaml
oidc:
  enabled: true
  issuer: https://sso.example.org/application/o/lekto/
  clientId: lekto
  clientSecret:
    name: lekto-oidc
    key: client-secret
```

Accounts and how they link: [Users and sign-in](sign-in.md#single-sign-on). For a provider with a
certificate of your own authority, put the certificates (PEM) in a ConfigMap under the key
`ca.crt` and name it in `trustedCA.existingConfigMap`; restart the pod after changing it.

## Models

Each model has a switch, off by default:

```yaml
ai:
  llm:
    enable: true
    baseURL: http://ollama.models.svc:11434/v1
    model: qwen3:8b
  embeddings:
    enable: true
    baseURL: http://ollama.models.svc:11434/v1
    model: snowflake-arctic-embed2
    dimensions: 1024
```

`ai.vision` reads page images. An API key comes from a Secret (`apiKeySecretRef`) or a mounted file
(`apiKeyFile`). `ai.llm` and `ai.vision` speak Anthropic's API with `type: anthropic`, its effort
in `anthropicEffort`. Which models suit and what they are sent: [Language model](language-model.md).

## Several workers

Install two releases from the same chart: one with `role: api`, which migrates the database and
serves the web UI, and one with `role: worker`, three pods by default (`worker.replicaCount`). Run
one API only. Both need Postgres; the chart refuses separate releases on SQLite. The worker
release takes the API release's database, Secret, Meilisearch and files, here of a release
`lekto`:

```yaml
role: worker
publicURL: https://lekto.example.org
auth:
  existingSecret: lekto
database:
  type: postgres
  host: postgres.database.svc
  name: lekto
  user: lekto
  passwordSecretRef:
    name: lekto-database
    key: password
meilisearch:
  enabled: false
  url: http://lekto-meili:7700
persistence:
  existingClaim: lekto
```

The files on the file system need one claim for both releases: `persistence.accessMode:
ReadWriteMany` in the API release for pods on different nodes. With the files in S3
(`objectStorage.type: s3`) a worker needs no claim: `worker.ephemeralData: true` gives each pod a
`/data` of its own that is gone with it. Roles and what they run:
[Choose a setup](setups.md#roles).

## Updating

Back up first ([Backup and restore](../run/backup.md)). Take the chart of the release you update to
(`git pull`), then:

```sh
helm upgrade lekto ./docker/helm/lekto -n lekto -f values-custom.yaml
kubectl -n lekto rollout restart deployment/lekto
```

The pod pulls `latest` again at its start. With a worker release, restart the API first. To stay on
a version, set `image.tag`. What else an update can need: [Updating](../run/updating.md).

`helm uninstall` leaves the claim with Lekto's data; delete it with `kubectl` once you no longer
need it. Meilisearch's claim goes with the release: `lekto reindex` builds the index again
([Commands](../run/commands.md)).
