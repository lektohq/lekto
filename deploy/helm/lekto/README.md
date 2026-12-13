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
| `env`, `envFrom` | Add non-secret configuration and reference existing Secrets for credentials. For an existing PostgreSQL server set `LEKTO_DB_TYPE=postgres`, plus `LEKTO_DB_HOST`, `LEKTO_DB_NAME` and `LEKTO_DB_USER`. Supply `LEKTO_DB_PASSWORD` through a Secret. |
| `resources`, `meilisearch.resources` | Size CPU and memory for OCR and search separately. Set scheduling options where storage or nodes require them. |

The [source repository](https://github.com/lektohq/lekto) contains the chart.
The official [Lekto image](https://github.com/lektohq/lekto/pkgs/container/lekto)
is distributed separately through GHCR.

For optional models set the corresponding `LEKTO_LLM_*` and
`LEKTO_EMBEDDING_*` settings and put API keys in a Secret. Without a language
model, imported documents wait for manual review. See the
[configuration reference](https://docs.lekto.dev/reference/configuration/).

The chart runs one replica per component and recreates pods on upgrades to
avoid concurrent writes to the same volume. Back up the application volume and
credentials before upgrades. Helm removes its claims on uninstall. Use existing
claims to manage their lifecycle independently of the release.
