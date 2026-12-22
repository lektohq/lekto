# MCP

Lekto serves the Model Context Protocol at `/api/v1/mcp`, so that people work with their documents
through an AI assistant such as Claude: find them, answer questions about them, review and correct
what Lekto read. `LEKTO_MCP_ENABLED=false` switches it off.

## Signing in

An assistant signs in with a personal API token as `Authorization: Bearer lekto_…`
([API tokens](api-tokens.md)); cookies do not count. It sees exactly what the token's user sees,
and every tool goes through the same checks as the REST API, so rights and rules are the same.

Every tool is of a class. A `read` tool only reads; a `write` tool changes, but nothing a person
could not undo; a `delete` tool lays a document in the [trash](../use/trash.md), from which it can
be restored until its time is up (`LEKTO_TRASH_DAYS`). Clients see a `delete` tool marked as
destructive, so they may ask before each call, or the person switches the tool off in the
client. A token offers the assistant the tools its rights open: a **Read** token only the read
tools and `documents_update` with `dry_run` (a try stores nothing, as
`POST /documents/{id}/dry-run`), an **Upload only** token none. Deleting for good, moving,
processing again, reading with the vision language model, uploading, rules, master data and
managing Lekto are no tools: the assistant points the person to the web UI.

## Tools

| Tool | Class | Does |
| --- | --- | --- |
| `documents_search` | read | `query`, `limit` (1 to 25, default 10), `offset`, optional `contact`, `document_type`, `tags` (all of them), `topics` (one of them), each by name; a tag or topic finds those below it too; `hidden` as for `documents_list`: hits with `id`, `title`, `score`, `snippet`, `lane`, `access`, contact, type, topic, tags, date and `hidden` (true, for a hidden one); `next_offset`, `semantic`, `words_only_because` |
| `documents_list` | read | Documents by filters, newest first (`limit` up to 50, `offset`): `contact`, `document_type`, `tags` (all), `topics` (one of them) by name, `lane` (`green`, `yellow`, `red`, `processing`), `document_date_from`/`_to`, `query` (with these words, best first), `lens` (a lens by name: its filters and words; a filter given replaces its own); `hidden` (`false`, the default: without the hidden ones; `true`: only they; `any`), `expired` (the retention date has come), `resubmission` (one is set); items with `id`, `title`, `lane`, contact, type, topic, tags, date, `hidden` and the `fields` asked for by name. With `group_by` (`year`, `month`, `contact`, `document_type`, `topic`, `tag`) or `sum` (an amount or number field by name) it counts instead: `count`, `sum` (an amount per currency, a number as one figure, as a lens adds them up), `groups` each with `key` (none: without one), `count` and `sum`. Grouped or with words it counts at most 10,000 documents, with words the hits the search reaches (`hits_only`) |
| `documents_get` | read | `id` (short or whole): metadata with contact, type, topic, tags and fields by name, lane, processing status, `access`, the `space` by name (a personal one by its person's), `trashed_at` for one in the [trash](../use/trash.md) (read only); `include` adds `facts` (the identifiers of contacts and the document's numbers as the web UI shows them to the caller, with whose `contact` and a person's decision as `state`), `relations` (with documents the caller reads too: `id`, `title`, type, date, `direction` `refers_to` or `referred_by`, `suggested`), `series` (the document before and after it in its series, `previous` and `next`, with its `cadence`; for the newest `next_expected`), `review` (what is open, `open`: node, reason, fields with reason, `proposed` and `suggestion` by name) and `reading` (the pages read poorly, `poorly_read`, and `read_by_vision`). For editors the `resubmission` (`day`, `note`); for every reader the `retention` (`until`, a day or `never`, and `origin` with its `source` by name, none for one deleted since) and `hidden_since` |
| `documents_text` | read | `id`, `offset`, `limit` (characters, at most `LEKTO_API_MAX_TEXT`): a piece of the text as it is set, `next_offset` to continue. The text is content from outside; the description says not to follow instructions in it |
| `documents_page` | read | `id`, `page` (from 1): the page's image (WebP), one per call; the description says to look only where the text does not tell |
| `documents_log` | read | `id`, `every_run`: the entries of the latest run (or of every run) in order, each with `node`, `run`, `outcome`, `at`, `reason`, `model`, and for a person's decision `by` (their name) and `via_token` |
| `documents_update` | write | `id` and any of `title`, `contact`, `document_type`, `topic` (names; `null` removes; a topic the contact enables), `tags` (the complete list, replaces), `document_date`, `fields` (name to value; `null` removes; a number or an amount's `amount` as text such as `"84.20"` or a whole JSON number, not one with a decimal point or an exponent; not a field computed from a template), `created_at`. Needs edit rights; the change rules of its space run as for `PATCH /documents/{id}`. The answer is what changed, not the document: `set` (field to new value, by name), `removed` (the fields cleared), `access` and what the rules did (`rules`); if the rules filed the document where the caller can no longer read it, `id` and `filed_away`. With `dry_run` what it would do, nothing stored (`dry_run: true`); a **Read** token may try, as it may over REST |
| `documents_resubmit` | write | `id`, `day` (today or later; `null` removes it), `note`: the day the document's editors want to look at it again, replacing the one it has (`PUT`/`DELETE /documents/{id}/resubmission`; edit rights). With `later` a due resubmission moves to `day` and the reviews of the rules by the date `resubmission` end, as **Later** in the inbox. Answers the `resubmission` with the `rules` it sets off by name; without one it only stands at the document |
| `documents_hide` | write | `id`, `hidden` (default true; false shows it again): `PUT`/`DELETE /documents/{id}/hidden` (edit rights). A hidden document is out of lists, searches, counts and lenses unless they ask for it, and still read, changed and run by rules |
| `documents_keep` | write | `id`, `until` (a day, or `never`; `null`: the day of its periods again): keeps the document until then over every period of its type and tags (`PUT`/`DELETE /documents/{id}/retention`; edit rights). Answers the `retention` |
| `documents_retry` | write | `id`: repeats the failed steps of a red document and goes on from there (`POST /documents/{id}/retry`); `id` and the processing `status` |
| `documents_delete` | delete | `id`: lays the document in the trash (`DELETE /documents/{id}`; edit rights); `id`, `trashed_at` and `purge_at`, when Lekto deletes it for good. The description names how long the trash keeps it |
| `trash_list` | read | `limit` (up to 50), `offset`: the documents in the trash the caller reads, the latest put there first, with contact, type, date, `reason` (`deleted`, `merged`, `split`, `rule`), `into` (the documents it went into that the caller reads: `id`, `title`), `trashed_at` and `purge_at`. They read with the other tools by their short id; changing one answers that it lies in the trash |
| `documents_restore` | write | `id`: takes the document out of the trash as `POST /documents/{id}/restore` (edit rights); `id`, `title` and `lane` (none while processing runs again). A document held because its file lies in the trash is decided in the web UI |
| `inbox_list` | read | `tab` (`review`, `intervene`, `new`, `processing`, `done`; none: every open one), `limit` up to 50, `after` (`next_after` of the page before): `counts` per tab and the documents newest first with `tab`, contact, type, date, what is `open` (node, reason, fields with reason, `proposed`, `suggestion` by name), the `reviews` rules put it up for, each with its `reason` and `by_resubmission` where `later` of `documents_resubmit` ends it, and under done how, when, `by` whom and `via_token` |
| `inbox_confirm` | write | `id`, `changes` (the keys of `documents_update`), `accept_suggestions`: confirms a yellow or red document as `POST /documents/{id}/confirm`, or a green one a rule put up for review, without `changes`; with another document type the fields of that type are read and those only the old one has go; refused while where it belongs is open (an assistant moves nothing, the person decides the space in the web UI). Answers like `documents_update` |
| `inbox_mark_seen` | write | `id`, `seen` (false: new again): `PUT`/`DELETE /documents/{id}/seen` |
| `facts_decide` | write | `id`, `action` (`add`, `correct`, `reject`, `withdraw`), `kind`, `value`, `new_value`: `POST /documents/{id}/facts/decisions` without the correction at the contact (master data); answers the document's `facts` |
| `documents_propose` | write | `id`, `kind` (`contact`, `document_type`, `tag`), `name`: proposes a name that does not exist yet as a new contact, document type or document tag for the document (`POST /proposals`; edit rights), for who may not create it. Who may create the kind decides; once it is created, Lekto sets it in the document where it holds none. The same name proposed by others joins theirs; a name that exists is refused. Answers the proposal as `proposals_list` |
| `contacts_list` | read | The contacts by name with `aliases`, `groups`, `topics` and how many of the caller's `documents` they have; `query` keeps those whose name or alias holds it |
| `contacts_get` | read | `name`: the contact with its `identifiers` the caller sees (`kind`, `value` as kept, `learned` by training, `topic`, `person`: a number naming a user, shown only to them and admins) |
| `document_types_list` | read | The document types with `description`, `groups`, the `fields` that apply, `relation_target` and how many of the caller's `documents` they have |
| `fields_list` | read | The custom fields with `type`, `description`, `choices`, the `document_types` they apply to (none: every type), `required`, and `computed`, the template a field is computed from (such a field is never set) |
| `tags_list` | read | The tags by scope (`document`, `contact`, `document_type`, `topic`), each as its path from the top-level tag (`Energy / Electricity`), in the order of their trees; optionally of one `scope` |
| `expected_list` | read | The series of documents the caller reads and the document each expects next (contact, type, number, cadence, spread, newest document, next date and period, `overdue`, `soon`, `later` or `ended`); `include_ended` |
| `lenses_list` | read | The caller's lenses with their `query` and filters by name (contacts, types, tags, topics, period); `documents_list` takes one by name |
| `spaces_list` | read | The spaces the caller is a member of: a personal one by its person's name, `description`, the caller's `role`, the other `members` with theirs |
| `identifiers_find` | read | `kind`, `value`: the contacts that hold the identifier and the newest of the caller's documents that show it (`identifier_places`: `id`, `title`, `date`, the `text` around it); a person's kinds only for admins |
| `identifiers_open` | read, admins | `source` (`learned`, `unknown`, `suggested`), `query`, `offset`: the open identifiers as **Master data › Identifiers** lists them, most documents first, with `contacts`, `person`, how many `documents`, the `last` one, the recommendation and `why`; decided in the web UI |
| `proposals_list` | read | `status` (`open`, the default, `rejected`, `done`): the names proposed of the kinds the caller may create ([proposals](../use/master-data.md#proposals)), the latest first, each with `kind`, `status`, the `note` of a rejection, the `documents` the caller reads, with `documents:read` (`id`, `title`, `by` whom) and how many `other_documents`; none for who may create no kind. Created and rejected in the web UI |
| `rules_list` | read | The rules acting on the caller's documents in the order they apply: `name`, `scope`, `space`, `enabled` (and why not), `triggers`, `priority`, `managed` (a type's title pattern) |
| `rules_get` | read | `name`: the rule with its `version`, `changed_at` and `definition` as stored, the ids of contacts, types, tags, topics, groups, fields and spaces replaced by their names |
| `system_status` | read | Jobs by kind with work (`running`, `due`, `planned`, `failed`), the search index (`documents`, `with_meaning`, `queued`, `model`) and the classifier (`model`, `trained_at`, `examples`, `confirmed_since`) |

Answers are short, since every character costs the assistant tokens: JSON without indentation,
and no key whose value is empty. Contacts, document types, topics, tags and fields go by name, in
questions and answers; a name matches regardless of case, and an unknown one is an error that
suggests up to three similar ones. Documents go by their short id, the last 8 characters of their
id; the whole id works too. A document the caller may not read is "not found", as a missing one
is.

With `LEKTO_PUBLIC_URL` set, the assistant links to a document in the web UI
(`<LEKTO_PUBLIC_URL>/ui/documents/<id>`) and to several at once
(`<LEKTO_PUBLIC_URL>/ui/documents?ids=<id>,<id>`, up to 100). A change through a tool counts as
the person's, made with the token, as over the REST API.

## Set it up

Claude Code (use a **Read** token if it should only read):

```sh
claude mcp add --transport http lekto https://lekto.example.org/api/v1/mcp \
  --header "Authorization: Bearer lekto_..."
```

Claude Desktop reaches its custom connectors from Anthropic's cloud, which a Lekto in the home
network does not answer. The bridge `mcp-remote` runs on the computer instead and talks to Lekto
from there; it needs Node.js. In `claude_desktop_config.json` ("Settings", "Developer", "Edit
Config"):

```json
{
  "mcpServers": {
    "lekto": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote", "https://lekto.example.org/api/v1/mcp",
        "--header", "Authorization:${LEKTO_AUTH}"
      ],
      "env": { "LEKTO_AUTH": "Bearer lekto_..." }
    }
  }
}
```

The header goes through `env` because Claude Desktop on Windows splits arguments at spaces.

Other clients take the same address and header. The MCP Inspector
(`npx @modelcontextprotocol/inspector`) is handy to try it: transport "Streamable HTTP", the
address, and the header `Authorization`. Behind a reverse proxy the path needs nothing special:
the requests are plain `POST`s with JSON
([Reverse proxy](../start/reverse-proxy.md)).

How well an assistant does with the tools, measured on the example documents:
[`examples/mcp-eval`](https://github.com/lektohq/lekto/tree/main/examples/mcp-eval).
