# REST API

Everything Lekto does goes through its REST API: the web UI, the MCP server and the migration
client are clients of it like any script. All routes are below `/api/v1`.

## The description

Every Lekto describes its API itself:

- `/api/v1/openapi.json`, the OpenAPI document: every operation with what it does, its
  parameters, answers and errors, and the right it needs (`x-right`);
- `/api/v1/docs`, the same as pages to read and try out.

The OpenAPI document of the latest release is also at
[docs.lekto.dev/openapi.json](https://docs.lekto.dev/openapi.json). It is the reference; this
page describes what holds for every operation.

## Signing in

A client sends a personal API token as `Authorization: Bearer lekto_…`
([API tokens](api-tokens.md)). Its rights decide what it may do, and never more than its user.
Signing in, the own profile, passwords, the second factor, sessions and tokens need a session of the
web UI: a leaked token cannot take an account over.

A session of the web UI is a cookie from signing in. With a session, every request that changes
something needs the header `X-CSRF-Token` (from the answer to signing in, or `GET /auth/me`). A
Bearer header wins over a cookie.

`GET /api/v1/auth/me` tells who calls and how: the user, the token's rights, Lekto's version and
the version of the API (`api_version`). `GET /api/v1/health` answers without signing in.
`GET /api/v1/fact-kinds` lists the kinds of facts Lekto reads, with what each does (it tells the
contact, names a contract or meter, links documents, …) and whose it is; a client offers the
kinds by it, with every token.

## Answers and errors

- Errors are problem details (RFC 9457, `application/problem+json`). Most carry a `reason`, a
  code with its parameters, beside the English `detail`; the OpenAPI document lists every code
  (`x-reasons`). A request that does not fit (`422`) lists each wrong part in `errors`; a key of a
  JSON body or a field of a form, text or file, that Lekto does not know is one
  (`input_unknown`), and a text field sent as a file is another (`input_not_text`; `curl -F`
  sends a file for `@`, the text in it for `<`).
- A document or space the caller may not see is `404`, the same as a missing one. Lists, filters
  and pages only ever hold what the caller may read.
- `401` comes with `WWW-Authenticate: Bearer`, `429` with `Retry-After`.
- Lists come in pages: `limit`, and `cursor` with the `next_cursor` of the page before; the
  search pages with `offset` and `next_offset`.
- A document's id is a UUID. Its last 8 characters are its short id, which the MCP server names
  and `GET /documents?ids=` takes.
- Answers are not cached (`Cache-Control: no-store`), except a contact's logo.
- Secrets Lekto shows once (a new API token, a webhook's signing secret, the TOTP secret) and a
  task's token are marked `format: password` in the OpenAPI document, as passwords are: a
  generated client can keep them out of its logs.

## Field values

A document's field takes its value in the JSON form of its data type, in `PATCH /documents/{id}`,
the metadata of an upload and the action `set_field` on many documents. A number is decimal text
(`"84.20"`) or a whole JSON number (`84`), an amount is `{"amount": "84.20", "currency": "EUR"}`
with the amount the same way, a date `YYYY-MM-DD`, a period `{"start", "end"}` of two dates. A
JSON number with a decimal point or an exponent (`84.2`, `1e2`) is refused (422): it would be read
as a binary fraction and a long number rounded, so send it as text.

## Filters

`GET /documents`, its count, sums and facets, the search, the stream and a lens take the same
filters. Several values of a kind are one of them, several tags all of them; `not_…` leaves
values out (a document without one of the kind stays), and `without` takes the documents that
lack a kind too.

- **Conditions** are those of the [rules](../use/rules.md#conditions) on what the filters have no
  parameter for: the resubmission (only where you edit, as `resubmission`) and the retention
  date, a field, a fact, the documents it refers to, the channel, the mail and the folder it
  came with; no pattern and not the text, which the search finds. A condition may be
  a lens of your own: its documents (`is`) or the others (`is_not`), lenses within lenses at
  most 3 deep. Groups combine them with `all`, `any` and `not`, up to 50 conditions together.
  Saving a lens checks the lenses that contain it too: a change that would make one fail is
  refused (`lens_condition_breaks`, naming it).
- A value you wrote never stands in an address: a fact goes by its reference
  (`POST /identifiers/refs`), conditions go by theirs (`POST /documents/conditions`, then
  `?conditions=`). Only you open a reference to conditions; Lekto stores nothing for it. A lens
  gives the reference to its conditions with them (`conditions_ref`). A reference has at most
  8,000 characters: conditions that would need more are refused (`conditions_too_long`).
- `in_inbox` keeps only the documents that stand open in your inbox, or those that do not; the
  list, its count, sums and facets, the search, the stream and an action on many take it. A
  lens keeps it too, as a condition of another lens as well. A green document a rule asked a
  review of counts as open until a person confirms it; its `reviews` name each rule and since
  when, for the editors of its space, and whether **Later**
  (`POST /documents/{id}/resubmission/later`) ends it (`by_resubmission`).
- `hidden` leaves the hidden documents out (`false`, the default), keeps only them (`true`) or
  takes both (`any`); the list, its count, sums and facets, the search, the stream, a lens and an
  action on many take it, the IDs of an action on many ignore it. `expired` keeps the documents
  whose retention date is today (in the server's time zone (`TZ`)) or earlier (`true`) or the others (`false`); `resubmission`
  those with a resubmission in a space you edit (`true`) or the others (`false`).

## Uploads

`POST /api/v1/documents` takes a file as `multipart/form-data` (`file`), and optionally the
`space_id` of a space the caller edits; without it the document goes to the uploader's personal
space. The answer, `202`, has the document's `id` and a `status_url`; Lekto processes it in the
background.

- The type is recognised from the content. A file of another type than
  [those Lekto takes](../use/adding.md#file-types) is `415` (`file_type_unsupported`, naming the
  types). An empty file is `422` (`file_empty`).
- An upload is at most `LEKTO_API_MAX_UPLOAD_SIZE` (100 MiB), every other request body at most
  `LEKTO_API_MAX_REQUEST_SIZE` (1 MiB); larger ones are `413` (`upload_too_large`,
  `body_too_large`).
- Every file exists once: a file that lies in Lekto already is `409`, with
  `existing_document_id` if the caller may read that document.

## Events

`GET /api/v1/events` is a stream of server-sent events about the documents the caller may read,
as they happen: a document came in, a step of its processing ran, its lane changed, it was filed,
changed, hidden, shown again or deleted. Of a green document a rule put up for review,
`document.review_required` and `document.confirmed` reach only who may edit it, and so do
`document.date_reached` of a resubmission and `document.updated` of a changed resubmission.
`?document_id=` follows one document. Who may create a kind of master data, and who proposed
it, also gets `proposal.changed` when a proposal of that kind is made, joined, rejected or
created ([Proposals](../use/master-data.md#proposals)). The events are thin: fetch the document
for its state.
There is no replay: after reconnecting, fetch the current state. The stream starts with the
comment `: ready`; every event after it arrives, and one from a moment before may still follow. A
stream whose token is revoked or whose session ends stops within 5 seconds. For a service that is
not connected all the time, [webhooks](webhooks.md) fit better.

## Versions

The API has a version of its own, `MAJOR.MINOR`, apart from Lekto's: `info.version` of the
OpenAPI document and `api_version` of `GET /auth/me`. A release whose API changed raises it, and
its release notes say what changed under "REST API".

During the beta the version is `0.x` and the path stays `/api/v1`. Any new MINOR may break a
client: read the release notes. From 1.0 on, MAJOR rises with a change that breaks a client and
MINOR with one that only adds.

[pylekto](clients.md#pylekto) speaks every version of the API from 0.16 on.
