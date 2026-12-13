# Lekto on Kubernetes

The chart runs Lekto with its web UI, API and worker in one pod. It uses
SQLite and filesystem storage by default, with a bundled Meilisearch for search.

## Quick install

From the repository root, create the namespace and credentials, then install
the chart. The example uses Bash, OpenSSL and a default StorageClass.

```bash
kubectl create namespace lekto
read -rsp 'Initial Lekto admin password: ' admin_password; printf '\n'
kubectl -n lekto create secret generic lekto \
  --from-literal=admin-password="$admin_password" \
  --from-literal=secret-key="$(openssl rand -base64 32)" \
  --from-literal=meili-master-key="$(openssl rand -hex 32)"
unset admin_password

helm upgrade --install lekto ./deploy/helm/lekto -n lekto --wait --timeout 10m
kubectl -n lekto port-forward svc/lekto 8080:80
```

Open [the web UI](http://localhost:8080/) and sign in as `admin`. Keep the
Secret with your backups. The image's supervisor starts as root and runs Lekto
as an unprivileged user after preparing the volume.

## HTTPS

Choose an Ingress controller or an existing Gateway API Gateway. Point DNS at
the chosen controller and pass your overrides to Helm with `-f values-custom.yaml`.

### Ingress and cert-manager

```yaml
forwardedAllowIPs: "192.0.2.0/24"
ingress:
  enabled: true
  className: nginx
  host: lekto.example.org
  annotations:
    cert-manager.io/cluster-issuer: example-issuer
  tls:
    enabled: true
    secretName: lekto-tls
```

Replace the example proxy CIDR with the addresses of your controller. Use
`cert-manager.io/issuer` for a namespaced Issuer. For an existing certificate,
omit the issuer annotation and name its TLS Secret in the Lekto namespace.

### Gateway API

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

The chart creates a Gateway API v1 `HTTPRoute`. The chosen listener must cover
the hostname and allow routes from the Lekto namespace. Configure TLS on the
Gateway listener with a certificate for that hostname, or use
[cert-manager's Gateway integration](https://cert-manager.io/docs/usage/gateway/).
Set `gateway.tls.enabled: false` for a plain HTTP listener. This setting controls
Lekto's public URL and cookies. The Gateway's listener controls TLS termination.

For your own HTTPS proxy, enable `secureCookies`, set the HTTPS `publicURL`, and
set `forwardedAllowIPs` to your proxy addresses. See the
[reverse proxy guide](https://docs.lekto.dev/start/reverse-proxy/) for upload
limits and the streaming endpoints.

## Single sign-on

Register a confidential client in your OpenID Connect provider with the redirect
URI `https://lekto.example.org/api/v1/auth/oidc/callback`. Use the same hostname as
the Ingress or HTTPRoute, or set `publicURL` if you manage the proxy separately.
Store the provider's client secret in a Kubernetes Secret in the release namespace.

```yaml
oidc:
  enabled: true
  issuer: https://sso.example.org/application/o/lekto/
  clientId: lekto
  clientSecret:
    name: lekto-oidc
    key: client-secret
  displayName: Sign in with SSO
```

By default, users link their existing accounts under **Settings › Sign-in**.
Set `oidc.autoCreate: true` only if users admitted by your provider should
receive new Lekto accounts on first sign-in. See the
[Lekto sign-in guide](https://docs.lekto.dev/start/sign-in/#single-sign-on).

If your provider uses a private CA, put the CA certificates in PEM format in a
ConfigMap and set `trustedCA.existingConfigMap`. The chart reads the `ca.crt`
key by default and adds those certificates to the image's existing trust
bundle. Restart the pod after changing the ConfigMap to load the updated CA.

## Choose values for your setup

| Setting | When to use it |
| --- | --- |
| `image.registry`, `image.repository`, `image.tag` | Select a container registry, image path and version independently. For a mirror, change the registry and, if its path differs, the repository. An empty registry lets you provide a fully qualified repository. The same fields are available under `meilisearch.image`. |
| `imagePullSecrets` | Pull images from a private registry using image pull Secrets that already exist in the release namespace. |
| `auth.existingSecret`, `meilisearch.existingSecret` | Reuse existing credentials. By default the release uses a single Secret named after the chart's generated full name. |
| `persistence`, `meilisearch.persistence` | Choose storage class and size, or supply existing claims that have their own lifecycle. For SQLite use local or block-backed storage with reliable file locking. |
| `meilisearch.enabled: false`, `meilisearch.url` | Connect to an existing Meilisearch. Reference a suitable API key through the search Secret. Leave the URL empty to run without search. |
| `env`, `envFrom` | Override the listed runtime settings or import configuration and credentials from existing ConfigMaps and Secrets. |
| `extraVolumes`, `extraVolumeMounts` | Mount configuration, credential files, CA bundles or document intake directories. |
| `role`, `api`, `service` | Choose which Lekto processes run and configure the internal HTTP address and ports. |
| `resources`, `meilisearch.resources` | Size CPU and memory for OCR and search separately. Set scheduling options where storage or nodes require them. |

The [source repository](https://github.com/lektohq/lekto) contains the chart.
The official [Lekto image](https://github.com/lektohq/lekto/pkgs/container/lekto)
is distributed separately through GHCR.

`values.yaml` lists the runtime settings supported by the pinned Lekto
release. Set an entry under `env` to a scalar or a Kubernetes value source.
`null` leaves it unset so Lekto can use its default or a mounted configuration
file. For example, an external PostgreSQL connection can read its password from
a Secret.

```yaml
env:
  LEKTO_DB_TYPE: postgres
  LEKTO_DB_HOST: postgres.database.svc
  LEKTO_DB_NAME: lekto
  LEKTO_DB_USER: lekto
  LEKTO_DB_PASSWORD:
    secretKeyRef:
      name: lekto-database
      key: password
```

For file-based settings, mount the files with `extraVolumes` and
`extraVolumeMounts`, then set the relevant `LEKTO_*_FILE` variable or
`LEKTO_CONFIG_FILE`. Settings such as OIDC, model endpoints and listener
ports also have dedicated chart values. Existing `env` and `envFrom`
configuration for models works when the corresponding `ai` values are unset.
The [configuration reference](https://docs.lekto.dev/reference/configuration/)
describes accepted values and dependencies between settings.

Use the default `role: all` for one deployment. To run `role: api` and
`role: worker` as separate releases, share one PostgreSQL database and one
search endpoint, use shared file storage or S3, and reference the same Lekto
encryption key in both releases. Put the Ingress or HTTPRoute on the API
release.

## AI models

Set `ai.llm` for classification and extraction, `ai.embeddings` for semantic
search, and `ai.vision` for reading page images. Each model can have its own
OpenAI-compatible endpoint and optional API key. Endpoints include the API
version path, usually `/v1`.

This example uses an existing Ollama Service for the language and embedding
models, and a separate authenticated endpoint for vision.

```yaml
ai:
  llm:
    baseURL: http://ollama.models.svc:11434/v1
    model: qwen3:8b
    timeout: 600
  embeddings:
    baseURL: http://ollama.models.svc:11434/v1
    model: snowflake-arctic-embed2
    dimensions: 1024
    queryPrefix: "query:"
  vision:
    baseURL: https://models.example.org/v1
    model: vision-model
    apiKeySecretRef:
      name: lekto-model-credentials
      key: vision-api-key
    read: request
```

Create a referenced API-key Secret in the release namespace. Leave the key
reference unset for endpoints that accept anonymous requests. Embeddings need
the model's vector dimensions when search is configured. Rebuild the index
after changing the embedding model. Vision can run on request, as a fallback
for poor OCR, or as the primary model for scans.
[Lekto model configuration](https://docs.lekto.dev/start/language-model/)

The chart runs one replica per component and recreates pods on upgrades to
avoid concurrent writes to the same volume. Back up the application volume and
credentials before upgrades. Helm removes its claims on uninstall. Use existing
claims to manage their lifecycle independently of the release.
