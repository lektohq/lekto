# Network

Lekto asks nothing on the internet by itself, apart from what this page names. Everything else it
reaches is what you set up: the models ([Language model](../start/language-model.md)), the
identity provider, S3, the mailboxes and the webhooks of the users.

## Updates

With `LEKTO_UPDATE_CHECK_ENABLED` (on by default) the worker asks GitHub every hour for the releases of
Lekto; GitHub sees the address and the user agent `Lekto/<version>`, nothing else. **System**
shows a newer version (**Release notes** lead to it). A beta hears of newer betas and stable
releases, a stable release of stable ones. Off, Lekto never asks.

## Presets

With `LEKTO_PRESETS_ENABLED` (on by default) the API reads the presets of the public repository
`lektohq/lekto-presets` when someone asks for the list (`GET /api/v1/presets`) or imports from
it: one download of the archive of its branch `main` from `codeload.github.com`, held an hour.
GitHub sees the address and the user agent `Lekto/<version>`, nothing else. The archive is read
in memory, at most 10 MB in 10 seconds; only its YAML files are kept. Off, Lekto never asks; a
pasted preset imports either way.

## Logos of contacts

With `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED=true` (off by default) the worker fetches the
logos of contacts from their own websites: the domains entered among their identifiers (a domain
learned from documents only once someone takes it over). It goes over HTTPS to public addresses
only, also after a redirect (at most three), and reads at most 1 MB in 10 seconds per request; a
website learns that this Lekto fetched its icon. No logo service of a third party is asked, and no
proxy of the environment is used. Switched off again, fetches still queued end without asking. Logos
uploaded by hand need no setting.

## Notifications

With `LEKTO_PUSH_VAPID_PRIVATE_KEY` and `LEKTO_PUSH_SUBJECT` set, Lekto sends notifications to the
devices people switched them on for: over HTTPS to the push services of the browsers only (Apple,
Google, Mozilla, Microsoft). Each message is encrypted for its device: the push service sees when
and to which device, not what. `lekto vapid-key` prints a new key ([Commands](commands.md)).
Without the two variables Lekto sends none.

## Mailboxes

Lekto fetches mailboxes (**System › Intake channels › Mail**) over IMAP and checks the server's
certificate against the system's store, or against
[your own authority's](#certificates-of-your-own-authority). The encryption `none` is for a server
in your own network only. `LEKTO_MAIL_TIMEOUT` (30 seconds) bounds connecting and every answer.

A mailbox that [signs in through its provider](../use/adding.md#sign-in-through-the-provider) needs
the provider's address for tokens as well, from the API and the worker: `oauth2.googleapis.com` for
Google, `login.microsoftonline.com` for Microsoft, or the one entered for a provider of your own.

## Webhooks

The worker delivers webhooks, so it needs network access to their targets, also in your own
network. A webhook could make the worker send to anything it reaches, and some services answer
without a password (Ollama, a router's page). So only the webhooks of admins and of users whose
[role](../use/spaces.md#roles) gives **Private webhook targets** reach addresses that are not
public (`LEKTO_WEBHOOK_PRIVATE_TARGETS=admins`, the default): the worker resolves the target's
name, refuses it unless every address is public, and connects to the address it checked. Set up
the connections to the services of your home as an admin or with such a role, or set `all` if
every user may reach them.

Lekto follows no redirects of a webhook and ignores the proxy variables of the environment
(`HTTP_PROXY` and the like): the targets must be reachable directly from the worker. A target that
does not answer holds up deliveries for up to `LEKTO_WEBHOOK_TIMEOUT` each, at most
`LEKTO_WEBHOOK_CONCURRENCY` at a time; processing documents is not affected.

## Outgoing proxy

With `HTTP_PROXY`, `HTTPS_PROXY` or `ALL_PROXY` in the environment of the API and the worker, some
connections go through that proxy. Webhooks and logos ignore it: they always connect directly, to
the address Lekto checked, so what they reach must be reachable without a proxy.

| Connection | With a proxy in the environment | Time to connect, at most |
| --- | --- | --- |
| Language model and embeddings | through the proxy | 5 seconds |
| Vision model | through the proxy | the time a page may take (300 seconds, or `LEKTO_VISION_TIMEOUT` if that is less) |
| Search index (Meilisearch) | through the proxy | `LEKTO_MEILISEARCH_TIMEOUT` |
| Identity provider (OpenID Connect) | through the proxy | 10 seconds |
| Provider a mailbox signs in at (OAuth 2.0) | through the proxy | 10 seconds |
| Notifications (push services) | through the proxy | 5 seconds |
| GitHub (updates and presets) | through the proxy | 5 seconds |
| Webhooks | directly | 5 seconds |
| Logos of contacts | directly | 5 seconds |

Name in `NO_PROXY` what Lekto reaches in your own network, above all Meilisearch and local models;
without that, Lekto asks the proxy for them too. An entry is a host name, which also covers the
names below it, an address or a range of addresses, each without a port:

```sh
HTTPS_PROXY=http://proxy.example.org:3128
HTTP_PROXY=http://proxy.example.org:3128
NO_PROXY=meilisearch,ollama,192.168.0.0/16
```

An S3 object store follows `HTTP_PROXY`, `HTTPS_PROXY` and `NO_PROXY`, but not `ALL_PROXY`.

## Certificates of your own authority

For services with a certificate of your own authority, mount that certificate and point
`SSL_CERT_FILE` at a bundle that holds it together with the system's
(`/etc/ssl/certs/ca-certificates.crt`): the file replaces the system's certificates. It counts for
every connection in the table above, for the [mailboxes](#mailboxes) and for an S3 object store,
which takes its bundle from `AWS_CA_BUNDLE` or `REQUESTS_CA_BUNDLE` first, where one is set. The
Helm chart builds such a bundle and sets `SSL_CERT_FILE` ([Kubernetes](../start/kubernetes.md)).

If the file is missing or holds no certificate, the connections in the table fail, and the error
says that the certificates cannot be read. With a search index, a language model or embeddings set
up, Lekto then does not start.
