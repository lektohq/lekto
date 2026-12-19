# API tokens

An API token lets a script, a tool or a service such as Home Assistant use Lekto's REST API and
its MCP server without signing in. It belongs to one user and carries rights: what it may do,
area by area. It never may more than its user.

Create and revoke tokens in **Settings › API tokens**. A token is shown only once, when it is
created. Every request sends it as `Authorization: Bearer lekto_…`.

## Scopes

| Scope | Rights |
| --- | --- |
| **Read** (`read`) | reading in every area, and the numbers; also the rights of the user's roles, and for an admin every admin right |
| **Read and write** (`read_write`) | reading and changing in every area, uploading; also the rights of the user's roles, and for an admin every admin right |
| **Upload only** (`upload`) | only `POST /api/v1/documents`; it reads nothing, not even who it is ([shortcut](../use/shortcut.md)) |

Choose **Own rights** to pick the rights one by one.

## Rights of the areas

Each area has a right to read and one to change (`…:read`, `…:write`).

| Area | What it covers |
| --- | --- |
| `documents` | documents with their files, text, facts and relations; the inbox, search, expected documents, events (`GET /events`). Besides `documents:read` and `documents:write`: `documents:count`, the numbers alone (`GET /inbox/summary`, `GET /documents/count`), which reading includes; `documents:upload`, uploading |
| `master_data` | contacts, document types, tags, fields, identifiers |
| `rules` | rules, their applications, the preview of templates |
| `spaces` | spaces and their members, the list of users with their state (also deactivated and deleted ones, by name) |
| `webhooks` | your own webhooks and their deliveries |
| `lenses` | your saved views |
| `push` | the devices and settings of notifications |
| `system` | jobs, the search index, the classifier, processing; runs of them; mailboxes, intake folders and their rules; users and roles (much of it needs a right of a role or an admin right) |

Each operation of the REST API names the right it needs as `x-right` in the OpenAPI document
(`/api/v1/openapi.json`): a right, `any` (every token, such as `GET /auth/me`) or `session`
(signing in, the own profile, passwords, two-factor, tokens: never a token). A token without
the right gets `403` with the reason `token_lacks_right` and the right it lacks; a token of a
scope gets the reasons it always got (`read_only_token`, `upload_only_token`). The MCP server
shows a token the tools its rights open.

Importing a preset (`POST /presets/import`) is open to every token: each thing it
would make or change needs the write right of its area (`master_data:write` for types, tags and
fields, `rules:write`, `webhooks:write`, `lenses:write`). A thing the token lacks the right for
is left out with `token_lacks_right`, the rest is imported.

## Rights of roles

A [role](../use/spaces.md#roles) gives its users rights beyond their spaces (`manage:…`), each
together with the right of its area: changing a contact takes `manage:contacts` and
`master_data:write`. A token gets only those its user holds when it is created
(`token_right_not_held`), and they count only while the user still holds them: a right the user
lost since is refused with `right_missing`. An admin holds them all.

| Right | What it allows |
| --- | --- |
| `manage:contacts_create` | creating contacts and contact groups |
| `manage:contacts` | also changing and deleting them, with their identifiers, logos and topics |
| `manage:document_types_create` | creating document types and type groups |
| `manage:document_types` | also changing and deleting them, with their title patterns and retention |
| `manage:tags_create` | creating tags and topics |
| `manage:tags` | also changing and deleting them, with their retention |
| `manage:fields_create` | creating fields |
| `manage:fields` | also changing and deleting them, recomputing a template field, choosing the fields of a template |
| `manage:intake` | mailboxes, intake folders and their rules; fetching a mailbox now (`GET /mailboxes`, `POST /mailboxes/{id}/fetch`, with `system:read` and `system:write`). A new folder, a folder's paths and whether Lekto deletes or moves a taken file take `admin:manage`. It routes all incoming mail and files, also to its own user |
| `manage:system` | runs over all documents, rebuilding and checking the search index, training, the configuration, trying a failed job again and reading its error |
| `manage:private_webhooks` | saving a webhook at an address that is not public (`LEKTO_WEBHOOK_PRIVATE_TARGETS`) |

## Admin rights

What an admin may beyond a user is split into rights of its own, for an admin's token only. They
count only while the user is an active admin. An admin's token without them acts as a user with
the same spaces.

| Right | What it allows |
| --- | --- |
| `admin:count_all` | the numbers of every user's documents: `all_users` at `GET /inbox/summary`, `GET /documents/count`, `GET /documents/trash/count`, the facets and the counts of master data, and the outlook of a retention period (`POST /document-types/{id}/retention-outlook`, `POST /tags/{id}/retention-outlook`) |
| `admin:documents_all` | reaching every space: reading every document (changing it, with `documents:write`), `all_users` at lists, search and the sums of fields (`GET /documents/sums`), events of every document |
| `admin:manage` | everything else of an admin: users and roles, global rules, the open identifiers and the holders against decisions, the migration, the facts and profiles of persons, where intake folders are and what becomes of their files |

A token for Home Assistant that counts the whole household, reads its user's documents, uploads,
fetches the mailboxes and keeps its own webhook at Home Assistant's address takes:
`documents:read`, `documents:upload`, `webhooks:read`, `webhooks:write`, `system:read`,
`system:write`, `admin:count_all`, `manage:intake`, `manage:private_webhooks`.

## Revoking

Revoking a token in **Settings › API tokens** ends it at once, and deletes the webhooks created
through it. Changing the password may revoke every token as well. A deactivated user's tokens
are refused.

## Over the API

`POST /api/v1/auth/tokens` (with a session) takes a `name`, either a `scope` or
`rights` (a list), and optionally `expires_at`. The answer holds the token once, with its
`rights` and the scope they match (`scope`, `null` for rights chosen one by one).
`GET /api/v1/auth/me` with a token tells its `rights`.
