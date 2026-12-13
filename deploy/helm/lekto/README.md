# Lekto on Kubernetes

This chart runs the official Lekto image with the API, worker and web UI in one
pod. Its defaults match the single-container Compose setup with SQLite,
filesystem storage and a bundled Meilisearch. Both deployments use one replica
and a Recreate strategy because each uses a writable volume.

## Install

Create an existing Secret in the release namespace. The value of `secret-key`
must be 32 random bytes encoded as base64. Keep that key alongside your backups.
Set a strong first-sign-in password for the native `admin` account and a separate
random Meilisearch master key. The commands below use Bash.

```bash
kubectl create namespace lekto
read -r -s -p 'Initial Lekto admin password: ' admin_password
printf '\n'
umask 077
secret_dir="$(mktemp -d)"
trap 'rm -rf -- "$secret_dir"' EXIT
printf '%s' "$admin_password" > "$secret_dir/admin-password"
unset admin_password
openssl rand -base64 32 | tr -d '\n' > "$secret_dir/secret-key"
openssl rand -hex 32 | tr -d '\n' > "$secret_dir/meili-master-key"
kubectl -n lekto create secret generic lekto --from-file="$secret_dir"
rm -rf -- "$secret_dir"
trap - EXIT

helm upgrade --install lekto ./deploy/helm/lekto -n lekto --wait --timeout 10m
kubectl -n lekto port-forward svc/lekto 8080:80
```

Open [the web UI](http://localhost:8080/) and sign in as `admin`. The app
health endpoint is `/api/v1/health`. The official image starts its supervisor as
root, prepares the data directory, then runs Lekto as its unprivileged user.
Make sure your namespace admission policy allows the image's startup behavior.

## HTTPS

Point the hostname at your ingress controller. The example uses an existing
cert-manager `ClusterIssuer`; use `cert-manager.io/issuer` for a namespaced
Issuer or omit the annotation and supply an existing TLS Secret. Replace the
hostname, class, issuer and proxy CIDR with the ones for your cluster.

```yaml
ingress:
  enabled: true
  className: nginx
  host: lekto.example.org
  annotations:
    cert-manager.io/cluster-issuer: example-issuer
  tls:
    enabled: true
    secretName: lekto-tls
  forwardedAllowIPs: "192.0.2.0/24"
```

Pass the file to `helm upgrade --install` with `-f`. With TLS enabled, the chart
sets the browser URL and enables secure session cookies. For external TLS
termination set `publicURL` to the HTTPS URL and `secureCookies: true`, and
configure `ingress.forwardedAllowIPs` even if the chart Ingress is disabled.
Trust only your proxies. Route the hostname at `/` and configure your ingress
for uploads and streaming endpoints as described in the
[reverse proxy guide](https://docs.lekto.dev/start/reverse-proxy/).

## Storage, search and models

| Value | Use |
| --- | --- |
| `persistence`, `meilisearch.persistence` | Select a storage class, set a size or supply an existing PVC. |
| `auth.existingSecret`, `meilisearch.existingSecret` | Select existing credentials. If using the bundled search, the same search key is passed to Meilisearch and Lekto. |
| `meilisearch.enabled: false`, `meilisearch.url` | Use an external Meilisearch with an API key from the configured Secret. Leave the URL empty to run without search. |
| `env`, `envFrom` | Configure Lekto with non-secret environment values and existing Secrets. For PostgreSQL, set `LEKTO_DB_TYPE=postgres` plus the host, user and database, and add `LEKTO_DB_PASSWORD` through a Secret. |
| `resources`, `meilisearch.resources` | Set per-pod resource requests and limits. |

Configure optional model and embedding endpoints with the corresponding
`LEKTO_LLM_*` and `LEKTO_EMBEDDING_*` settings. Keep API keys in a Secret.
Without a language model, imported documents wait for manual review.
See the [configuration reference](https://docs.lekto.dev/reference/configuration/).

Back up the application volume and credentials before upgrading. If Helm
creates the persistent claims, uninstalling the release deletes those claims.
Use existing claims if they must have a separate lifecycle.
