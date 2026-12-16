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
| `database`, `objectStorage`, `search`, `ocr`, `worker` and related sections | Configure Lekto's runtime features. The values file lists each setting and groups related options together. |
| `env`, `envFrom` | Set custom image environment variables or import settings from existing ConfigMaps and Secrets. |
| `extraVolumes`, `extraVolumeMounts` | Mount configuration, credential files, CA bundles or document intake directories. |
| `role`, `api`, `service` | Choose which Lekto processes run and configure the internal HTTP address and ports. |
| `resources`, `meilisearch.resources` | Size CPU and memory for OCR and search separately. Set scheduling options where storage or nodes require them. |

The [source repository](https://github.com/lektohq/lekto) contains the chart.
The official [Lekto image](https://github.com/lektohq/lekto/pkgs/container/lekto)
is distributed separately through GHCR.

`values.yaml` groups the runtime settings supported by the pinned Lekto
release into named sections and shows their defaults. The chart leaves built-in
defaults to Lekto so a mounted configuration file or `envFrom` can still
supply them. Empty connection fields and Secret references are filled only when
you need the corresponding integration. For example, an external PostgreSQL
connection can read its password from a Secret.

```yaml
database:
  type: postgres
  host: postgres.database.svc
  name: lekto
  user: lekto
  passwordSecretRef:
    name: lekto-database
    key: password
ocr:
  languages: deu+eng
worker:
  concurrency: 4
```

For file-based settings, mount the files with `extraVolumes` and
`extraVolumeMounts`, then set the relevant file option, such as
`database.passwordFile` or `runtime.configFile`. Existing `env` and `envFrom`
overrides remain available. Define any one setting through a single source.
The [configuration reference](https://docs.lekto.dev/reference/configuration/)
describes accepted values and dependencies between settings.

## Scale workers

The default `role: all` runs the API and a worker in one pod. To scale
background jobs, install one release with `role: api` and another with
`role: worker`. The worker-only release starts three replicas by default.
`worker.replicaCount` applies only to this role. `worker.concurrency` controls
parallel jobs per worker pod.

Both releases need the same PostgreSQL database, Lekto encryption key and
document storage. The API runs database migrations and serves the Ingress
or HTTPRoute. The workers wait for the API to migrate the database. When
using Meilisearch, point both releases at the same instance and index.
The worker release can set `meilisearch.enabled: false` and use
`meilisearch.url` to connect to the existing search service.
[Lekto roles and storage](https://github.com/lektohq/lekto/blob/v0.22.0/docs/start/setups.md#roles)

For filesystem storage, set `persistence.existingClaim` to the same claim in
both releases. Use a `ReadWriteMany` claim for pods on different nodes.
With PostgreSQL and a shared S3 bucket, you can set `worker.ephemeralData: true`
to give each worker its own temporary `/data` mount. Move any persistent
data out of the worker volume first. Switching to temporary storage removes
the worker data claim if Helm created it.

```yaml
role: worker
worker:
  replicaCount: 3
persistence:
  existingClaim: lekto-data-rwx
```

An existing worker release will scale to three pods when upgraded. Set
`worker.replicaCount: 1` before upgrading if you still need time to prepare
shared storage or capacity.

## AI models

Enable `ai.llm` for classification and extraction, `ai.embeddings` for semantic
search, or `ai.vision` for reading page images. Each module has its own `enable`
switch and starts disabled. Set it to `true` along with the model's name and
OpenAI-compatible endpoint, including the API version path, usually `/v1`.
Set a module's `enable` to `false` to omit the settings from that block.
When upgrading values from chart 0.5.0, add `enable: true` to each `ai` block
you already use. Settings imported through `env` or `envFrom` are independent
of these switches.

This example uses an existing Ollama Service for the language and embedding
models, and a separate authenticated endpoint for vision.

```yaml
ai:
  llm:
    enable: true
    baseURL: http://ollama.models.svc:11434/v1
    model: qwen3:8b
    timeout: 600
  embeddings:
    enable: true
    baseURL: http://ollama.models.svc:11434/v1
    model: snowflake-arctic-embed2
    dimensions: 1024
    queryPrefix: "query:"
  vision:
    enable: true
    baseURL: https://models.example.org/v1
    model: vision-model
    apiKeySecretRef:
      name: lekto-model-credentials
      key: vision-api-key
    read: request
```

Create a referenced API-key Secret in the release namespace or set
`apiKeyFile` to a mounted key. Leave both unset for endpoints that accept
anonymous requests. Embeddings need
the model's vector dimensions when search is configured. Rebuild the index
after changing the embedding model. Vision can run on request, as a fallback
for poor OCR, or as the primary model for scans.
[Lekto model configuration](https://docs.lekto.dev/start/language-model/)

The API and bundled Meilisearch each run one replica. The chart recreates
pods on upgrades. Back up the application volume and
credentials before upgrades. Helm removes its claims on uninstall. Use existing
claims to manage their lifecycle independently of the release.

## Values

An empty string or object leaves an installation-specific setting unset.
Durations accept seconds or a duration string supported by Lekto, such as
`PT5M`. A Secret reference is an object with the `name` and `key` of an
existing Kubernetes Secret.

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `nameOverride` | string | `""` | Override the chart name for labels and generated resource names. |
| `fullnameOverride` | string | `""` | Use a fixed resource name if another system refers to this release by name. |
| `image.registry` | string | `ghcr.io` | Registry hostname, with a port if needed. Set to a mirror when using one. |
| `image.repository` | string | `lektohq/lekto` | Image path inside that registry, such as an organization and image name. |
| `image.tag` | string | `""` | Leave empty to use the Lekto release in Chart.yaml. Pin a tag for upgrades. |
| `image.pullPolicy` | string | `IfNotPresent` | Pull policy used by the Lekto image and its CA init container. |
| `imagePullSecrets` | array | `[]` | Image pull Secrets in the release namespace. Set for private registries. Example: [{name: registry-credentials}] |
| `auth.existingSecret` | string | `""` | Reference credentials managed outside Helm. Defaults to the release's full name. |
| `auth.secretKey` | string | `secret-key` | Secret entry containing the persistent base64-encoded 32-byte encryption key. |
| `auth.bootstrapAdmin` | boolean | `true` | Disable when using a restored database with an existing admin account. |
| `auth.adminPasswordKey` | string | `admin-password` | Secret entry containing the password used to bootstrap the native admin. |
| `auth.adminUsername` | string | `admin` | Username of the first native administrator. |
| `role` | string | `all` | "all" runs both services. Use "api" or "worker" for separate releases with shared PostgreSQL, object storage and search. Worker-only releases have no HTTP Service. |
| `api.host` | string | `"0.0.0.0"` | Address the Service and ingress controller can reach inside the pod. |
| `api.port` | integer | `8000` | Fixed container port. The Service and image health check follow this value. |
| `api.maxUploadSize` | string | `"100MiB"` | Also adjust a stricter proxy upload limit. |
| `api.maxRequestSize` | string | `"1MiB"` | Body limit for other API requests. |
| `service.port` | integer | `80` | Internal Service port routed by Ingress or HTTPRoute. |
| `ingress.enabled` | boolean | `false` | Enable for an existing Kubernetes Ingress controller. |
| `ingress.className` | string | `""` | Set the controller's IngressClass, or leave empty to use the cluster default. |
| `ingress.host` | string | `""` | Hostname served by the Ingress. |
| `ingress.annotations` | object | `{}` | Set controller-specific options and, with TLS, an optional cert-manager issuer. |
| `ingress.tls.enabled` | boolean | `false` | Enable HTTPS for the Ingress hostname. |
| `ingress.tls.secretName` | string | `""` | Existing TLS Secret or the name cert-manager should populate. Defaults to <release-fullname>-tls. |
| `ingress.forwardedAllowIPs` | string | `""` | Older installs can keep this setting here. Prefer forwardedAllowIPs below. |
| `gateway.enabled` | boolean | `false` | Enable with a Gateway API v1 controller and an existing Gateway. |
| `gateway.hostname` | string | `""` | Hostname matched by the HTTPRoute. |
| `gateway.parentRefs` | array | `[]` | Set name, optional namespace, and sectionName for the listener. The listener must allow Routes from this chart's namespace. Example: [{name: shared, namespace: gateway-system, sectionName: https}] |
| `gateway.annotations` | object | `{}` | Additional metadata annotations on the HTTPRoute. |
| `gateway.tls.enabled` | boolean | `true` | Set false for a plain HTTP listener. Certificates are configured on the Gateway. |
| `forwardedAllowIPs` | string | `""` | Trust these comma-separated proxy IP addresses or CIDRs for forwarded headers. With secure cookies, this is required. Use "*" only if your proxy sanitizes headers and direct access to the application port is restricted. |
| `publicURL` | string | `""` | Override the browser-facing URL if an external proxy terminates TLS or uses a non-standard port. Normally derived from the enabled ingress or Gateway. |
| `secureCookies` | boolean / string | `auto` | Normally derived from the routing TLS setting. Set true when using your own external HTTPS proxy without either chart routing option. |
| `oidc.enabled` | boolean | `false` | Offer single sign-on through one OpenID Connect provider. |
| `oidc.issuer` | string | `""` | Exact HTTPS issuer URL returned by the provider's discovery document. |
| `oidc.clientId` | string | `""` | Client identifier from the provider. The client secret stays in Kubernetes. |
| `oidc.clientSecret.name` | string | `""` | Existing Secret name and key in the release namespace. |
| `oidc.clientSecret.key` | string | `client-secret` | Key inside the existing OIDC client Secret. |
| `oidc.scopes` | string | `"openid profile email"` | Space-separated scopes. Include openid. The default also asks for name and email. |
| `oidc.displayName` | string | `"Single sign-on"` | Provider name shown on the Lekto sign-in page. |
| `oidc.autoCreate` | boolean | `false` | Keep false to require users to link their existing Lekto accounts. |
| `oidc.usernameClaim` | string | `preferred_username` | Claim from which Lekto takes the username when autoCreate is enabled. |
| `trustedCA.existingConfigMap` | string | `""` | ConfigMap containing a private CA bundle to add to system roots. |
| `trustedCA.key` | string | `ca.crt` | ConfigMap key containing PEM-encoded CA certificates. |
| `ai.llm.enable` | boolean | `false` | Enable the language model for classification and extraction. |
| `ai.llm.baseURL` | string | `""` | OpenAI-compatible language model endpoint, including its API version path. |
| `ai.llm.model` | string | `""` | Language model identifier at the endpoint. |
| `ai.llm.apiKeySecretRef` | object | `{}` | Existing Secret reference with name and key for the language model API. |
| `ai.llm.apiKeyFile` | string | `""` | Path to a mounted API key as an alternative. |
| `ai.llm.timeout` | duration | `300` | Seconds or duration. The image defaults to 300 seconds. |
| `ai.llm.temperature` | number / string | `0` | 0-2, or "none" for a model that rejects temperature. |
| `ai.llm.seed` | integer | `""` | Optional request seed for providers that support it. |
| `ai.llm.responseFormat` | string | `json_schema` | json_schema (default) or json_object. |
| `ai.llm.maxText` | integer | `12000` | Character budget for document text. |
| `ai.llm.maxTags` | integer | `200` | Maximum number of tags included in a request. |
| `ai.llm.pageImages` | integer | `0` | 0-10 first-page images. Use a model that accepts images. |
| `ai.embeddings.enable` | boolean | `false` | Enable the embedding model for semantic search. |
| `ai.embeddings.baseURL` | string | `""` | OpenAI-compatible embedding endpoint, including its API version path. |
| `ai.embeddings.model` | string | `""` | Embedding model identifier at the endpoint. |
| `ai.embeddings.apiKeySecretRef` | object | `{}` | Existing Secret reference with name and key for the embedding API. |
| `ai.embeddings.apiKeyFile` | string | `""` | Path to a mounted API key as an alternative. |
| `ai.embeddings.timeout` | duration | `60` | Time allowed for an embedding request. |
| `ai.embeddings.dimensions` | integer | `""` | Required with search. Match the model's vector size. |
| `ai.embeddings.queryPrefix` | string | `""` | Model-specific prefix for queries. |
| `ai.embeddings.documentPrefix` | string | `""` | Model-specific prefix for indexed text. |
| `ai.vision.enable` | boolean | `false` | Enable the vision model for document pages. |
| `ai.vision.baseURL` | string | `""` | OpenAI-compatible vision endpoint, including its API version path. |
| `ai.vision.model` | string | `""` | Vision model identifier at the endpoint. |
| `ai.vision.apiKeySecretRef` | object | `{}` | Existing Secret reference with name and key for the vision API. |
| `ai.vision.apiKeyFile` | string | `""` | Path to a mounted API key as an alternative. |
| `ai.vision.timeout` | duration | `1800` | Time budget to read a document, in seconds or duration. |
| `ai.vision.read` | string | `request` | request (default), fallback when OCR struggles, or primary for scans. |
| `persistence.existingClaim` | string | `""` | Use an existing claim to keep its lifecycle independent of Helm. |
| `persistence.storageClass` | string | `""` | Leave empty for the default StorageClass. See the README for SQLite storage. |
| `persistence.accessMode` | string | `ReadWriteOnce` | Access mode of the PVC created for Lekto data. |
| `persistence.size` | string | `10Gi` | Persistent space for documents, derived files and the default SQLite database. |
| `meilisearch.enabled` | boolean | `true` | Keep enabled for a dedicated search instance managed by this release. |
| `meilisearch.image.registry` | string | `docker.io` | Registry hostname for the Meilisearch image. |
| `meilisearch.image.repository` | string | `getmeili/meilisearch` | Image path inside the Meilisearch registry. |
| `meilisearch.image.tag` | string | `v1.58.0` | Version of the bundled Meilisearch image. |
| `meilisearch.image.pullPolicy` | string | `IfNotPresent` | Pull policy for the Meilisearch image. |
| `meilisearch.url` | string | `""` | Set for an external search instance when enabled is false. Leave empty to run without search. |
| `meilisearch.existingSecret` | string | `""` | Use a separate Secret for search credentials, or reuse the Lekto Secret. |
| `meilisearch.apiKey` | string | `meili-master-key` | Secret entry containing the bundled server's master key or an external key with the permissions Lekto needs to manage its indexes. An empty key is supported for an external instance configured without authentication. |
| `meilisearch.index` | string | `lekto-documents` | Search index name. |
| `meilisearch.timeout` | duration | `30` | Time allowed for a request. |
| `meilisearch.taskTimeout` | duration | `120` | Time allowed for an indexing task. |
| `meilisearch.persistence.existingClaim` | string | `""` | Set an existing claim for an independently managed persistent index. |
| `meilisearch.persistence.storageClass` | string | `""` | StorageClass for the bundled search index PVC. An empty value uses the cluster default. |
| `meilisearch.persistence.accessMode` | string | `ReadWriteOnce` | Access mode of the PVC created for the search index. |
| `meilisearch.persistence.size` | string | `5Gi` | Capacity requested for the search index PVC. |
| `meilisearch.resources` | object | `{}` | Size this for the document index and Meilisearch indexing workload. |
| `meilisearch.nodeSelector` | object | `{}` | Node labels required by bundled search pods. |
| `meilisearch.tolerations` | array | `[]` | Tolerations for bundled search pods. |
| `meilisearch.affinity` | object | `{}` | Affinity rules for bundled search pods. |
| `runtime.userId` | integer | `1000` | Filesystem UID for the Lekto processes. Default 1000. |
| `runtime.groupId` | integer | `1000` | Filesystem GID for the Lekto processes. Default 1000. |
| `runtime.configFile` | string | `""` | Absolute path to a mounted Lekto YAML configuration. |
| `runtime.s6.servicesGraceTime` | integer | `40000` | Service shutdown budget in milliseconds. |
| `runtime.s6.killGraceTime` | integer | `1000` | Final grace period in milliseconds. |
| `runtime.s6.behaviourIfStage2Fails` | integer | `2` | Defaults to 2, which stops a failed startup. |
| `logging.format` | string | `json` | json or console. |
| `logging.level` | string | `INFO` | DEBUG, INFO, WARNING, ERROR or CRITICAL. |
| `database.type` | string | `sqlite` | sqlite by default, or postgres for an external database. |
| `database.sqlitePath` | string | `"/data/lekto.db"` | Absolute path on a writable mounted volume. |
| `database.host` | string | `""` | Hostname of the external PostgreSQL server. |
| `database.port` | integer | `5432` | Port of the PostgreSQL server. |
| `database.name` | string | `""` | Database name on the PostgreSQL server. |
| `database.user` | string | `""` | Role used to connect to PostgreSQL. |
| `database.passwordSecretRef` | object | `{}` | Reference a Secret in the release namespace. |
| `database.passwordFile` | string | `""` | Path to a mounted password file as an alternative. |
| `database.sslMode` | string | `""` | PostgreSQL TLS mode, such as verify-full. |
| `database.sslRootCert` | string | `""` | Path to a mounted PostgreSQL CA file. |
| `objectStorage.type` | string | `filesystem` | filesystem by default, or s3 for an external bucket. |
| `objectStorage.path` | string | `"/data/objects"` | Absolute object path on writable filesystem storage. |
| `objectStorage.s3.endpointURL` | string | `""` | URL of the S3-compatible service. |
| `objectStorage.s3.region` | string | `us-east-1` | Region used to sign S3 requests. |
| `objectStorage.s3.bucket` | string | `""` | Bucket used for document objects and derived data. |
| `objectStorage.s3.accessKeyIdSecretRef` | object | `{}` | Reference a Secret in the release namespace. |
| `objectStorage.s3.accessKeyIdFile` | string | `""` | Path to a mounted access key ID file as an alternative. |
| `objectStorage.s3.secretAccessKeySecretRef` | object | `{}` | Reference a Secret in the release namespace. |
| `objectStorage.s3.secretAccessKeyFile` | string | `""` | Path to a mounted access key file as an alternative. |
| `objectStorage.s3.pathStyle` | boolean | `true` | Use path-style URLs for compatible stores such as Garage. |
| `ui.directory` | string | `"/opt/lekto/ui"` | Directory containing an alternate built web UI. |
| `ui.shortcutURL` | string | `""` | Optional iCloud Shortcut link offered by the UI. |
| `sessions.idleTimeout` | duration | `P1D` | Idle time after which a session expires. |
| `sessions.maxAge` | duration | `P30D` | Maximum lifetime of a session. |
| `mcp.enabled` | boolean | `true` | Expose the MCP endpoint for API-token clients. |
| `mcp.maxDocumentText` | integer | `20000` | Text per documents_text response. |
| `webhooks.maxPerUser` | integer | `20` | Maximum number of webhooks per user. |
| `webhooks.secretGrace` | duration | `P1D` | Time the previous signing secret remains valid after rotation. |
| `webhooks.timeout` | duration | `10` | Time allowed for one webhook delivery attempt. |
| `webhooks.maxAttempts` | integer | `10` | Maximum delivery attempts per webhook event. |
| `webhooks.retryDelay` | duration | `30` | Initial delay before retrying delivery. |
| `webhooks.disableAfter` | integer | `20` | Consecutive failed deliveries before a webhook is disabled. |
| `webhooks.concurrency` | integer | `4` | Number of webhook deliveries that can run in parallel. |
| `webhooks.privateTargets` | string | `admins` | admins, all or none. |
| `worker.concurrency` | integer | `2` | Number of document jobs the worker can run at once. |
| `worker.replicaCount` | integer | `3` | Replicas for worker-only releases. Set to 0 to pause them. |
| `worker.ephemeralData` | boolean | `false` | Use a temporary data volume for worker-only pods using PostgreSQL and S3. |
| `worker.pollInterval` | duration | `1` | Initial poll interval when no job notification arrives. |
| `worker.shutdownTimeout` | duration | `30` | Increase s6 and pod grace periods as needed. |
| `worker.maxChildMemory` | string | `"2GiB"` | Address space per helper process, for example 2GiB. |
| `pipeline.maxAttempts` | integer | `3` | Attempt limit for a failed processing step. |
| `pipeline.retryDelay` | duration | `30` | Initial delay before retrying a processing step. |
| `events.pollInterval` | duration | `1` | Initial poll interval when no outbox notification arrives. |
| `events.maxAttempts` | integer | `10` | Delivery attempt limit per event subscriber. |
| `cleanup.interval` | duration | `3600` | Time between cleanup runs. |
| `cleanup.retention` | duration | `P7D` | Age at which cleanup can remove completed operational records. |
| `trash.days` | integer | `30` | Days deleted documents stay in the trash. |
| `ocr.languages` | string | `"deu+eng"` | Installed Tesseract languages joined by +. |
| `ocr.timeout` | duration | `600` | Time allowed for OCR on one document. |
| `ocr.poorReadingThreshold` | number | `0.08` | Share of uncertain words indicating poor OCR. |
| `pdf.separatorCodes` | string | `PATCHT` | Comma-separated separator barcodes. |
| `pdf.timeout` | duration | `600` | Time allowed for each PDF processing step. |
| `mail.renderTimeout` | duration | `120` | Time allowed to render one mail message as a PDF. |
| `mail.timeout` | duration | `30` | Time allowed for IMAP connections and responses. |
| `search.locales` | string | `"deu+eng"` | ISO 639-3 codes joined by +. |
| `search.semanticRatio` | number | `0.5` | 0 for keyword search, 1 for semantic search. |
| `search.embedTimeout` | duration | `5` | Time allowed to embed a query before falling back to keyword search. |
| `search.minMeaningScore` | number | `""` | Minimum score for results found only by semantic matching. |
| `search.maxText` | integer | `200000` | Maximum characters indexed per document. |
| `search.chunkSize` | integer | `1500` | Target number of characters per embedding chunk. |
| `search.maxChunks` | integer | `8` | Maximum embedding chunks per document. |
| `search.reconcileInterval` | duration | `21600` | Time between index and database reconciliation runs. |
| `search.rebuildTimeout` | duration | `21600` | Time budget for rebuilding the search index. |
| `contacts.matchThreshold` | number | `0.9` | Similarity needed to accept an existing contact as a match. |
| `contacts.suggestThreshold` | number | `0.75` | Similarity needed to suggest an existing contact. |
| `contacts.fetchLogos` | boolean | `false` | Allow contact logo lookups on public HTTPS websites. |
| `classifier.type` | string | `scikit-learn` | scikit-learn or none. |
| `classifier.minExamples` | integer | `20` | Minimum confirmed documents before the first classifier training. |
| `classifier.retrainAfter` | integer | `25` | Number of newly confirmed documents that triggers retraining. |
| `classifier.contactThreshold` | number | `0.65` | Minimum confidence for contact predictions. |
| `classifier.documentTypeThreshold` | number | `0.65` | Minimum confidence for document-type predictions. |
| `classifier.topicThreshold` | number | `0.65` | Minimum confidence for topic predictions. |
| `classifier.spaceThreshold` | number | `0.8` | Minimum confidence for space predictions. |
| `classifier.tagThreshold` | number | `0.8` | Minimum confidence for tag predictions. |
| `neighbours.count` | integer | `5` | Maximum similar confirmed documents considered for classification. |
| `neighbours.minSimilarity` | number | `0.85` | Minimum similarity for a document to contribute to classification. |
| `notifications.vapidPrivateKeySecretRef` | object | `{}` | Reference a Secret in the release namespace. |
| `notifications.vapidPrivateKeyFile` | string | `""` | Path to a mounted private key file as an alternative. |
| `notifications.subject` | string | `""` | mailto: or HTTPS contact URI for web push. |
| `updates.enabled` | boolean | `true` | Let the worker check for newer Lekto releases. |
| `rules.patternTimeout` | duration | `0.2` | Execution time limit for a rule's regular expression. |
| `rules.maxText` | integer | `200000` | Maximum characters inspected by text rules. |
| `rules.maxApplyDocuments` | integer | `1000` | Maximum documents targeted in one retroactive rule run. |
| `locale.code` | string | `de` | For example de or en_US. |
| `locale.currency` | string | `EUR` | Three-letter ISO 4217 currency code. |
| `env` | object | `{}` | Escape hatch for custom image settings and existing environment overrides. |
| `envFrom` | array | `[]` | Load additional environment settings from existing Kubernetes Secrets or ConfigMaps. |
| `extraVolumes` | array | `[]` | Mount configuration, credential files, CA files or read-only intake folders. |
| `extraVolumeMounts` | array | `[]` | Additional volume mounts for the Lekto container. |
| `terminationGracePeriodSeconds` | integer | `60` | Keep above the s6 service grace period when jobs need longer to finish. |
| `resources` | object | `{}` | Set requests to reserve CPU and RAM for OCR depending on your document load. |
| `nodeSelector` | object | `{}` | Set standard scheduling options if Lekto needs specific nodes or storage locality. |
| `tolerations` | array | `[]` | Tolerations for Lekto pods. |
| `affinity` | object | `{}` | Affinity rules for Lekto pods. |
