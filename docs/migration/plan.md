# The migration plan

`plan` writes the migration plan, `migration-plan.yaml`, with a default for everything
(below); edit it, then run `check` to see what it does. Every Paperless object has an entry under
its name (names compare without case): one target, a list of targets, or `drop`.

```yaml
source: http://paperless:8000
target: http://lekto:8000

settings:
  currency: EUR                  # for amounts without a currency
  fallback_owner:                # Lekto user who uploads documents without an owner; empty: you
  deactivate_inactive_users: true
  take_over_added: true          # when it came in at Paperless becomes its receipt
  space_name: "Shared: {members}"   # {members}: every member of the space with their role
  text_threshold: 0.8            # check lists documents Lekto read fewer words of

documents:                       # which documents
  include: {added: {from: 2018-01-01}}
  exclude: {tags: [Private]}

users:
  johndoe: {to: user, name: john}
  jane: [{to: user, name: jane, create: true}, {to: tag, name: Jane, create: true}]

correspondents:
  Muster Telecom: {to: contact, name: Muster Telecom GmbH}
  Other: {review: Resolve the contact in Lekto}

tags:
  Invoice: {to: document_type, name: Invoice, override: true}
  paid: {to: field, name: Paid, value: true, type: boolean, create: true}
  Health insurance:
    - {to: topic, name: Health insurance, create: true}
    - {to: tag, name: Health, parent: Private matters, create: true}
  Inbox: drop

custom_fields:
  Amount: {to: field, name: Amount}
  Invoice date: {to: document_date, override: true}
  Category:
    values:
      Car: {to: tag, name: Car}
      House: {to: topic, name: Housing}
  Insurer: {to: contact, by_value: true, create: true}

storage_paths:
  Taxes: {to: tag, name: Taxes}

asn: {to: field, name: ASN}
```

## Targets

`to` names the target: `user` (only for users; a user always has one), `contact`,
`document_type`, `topic`, `tag`, `contact_group`, `type_group`, `field`, `space` or
`document_date`. Any Paperless object can go to any target, and to several.

| Key | Meaning |
| --- | --- |
| `name` | the Lekto object. Without `create: true`, a missing one is an error, so a typing error creates nothing. |
| `create: true` | `prepare` creates the object if Lekto lacks it. |
| `value` | what a field, or the document date, gets from an object without a value of its own, a tag for example. A custom field brings its value, converted to the type of the Lekto field. |
| `type` | the data type of a field `prepare` creates. |
| `values` | for a custom field, a target per value. |
| `by_value: true` | the value of a custom field is the name of the contact, type, tag, topic or group. |
| `parent` | the tag above (tags, topics and groups nest); the first plan takes Paperless'. |
| `override: true` | the target sets its value even where another one set it already (Conflicts, below). |
| `review` | `true`, or a reason: every document with the object waits for review in Lekto, with the reason and the field it is about open. With `drop`, that field stays empty for a person to decide. |

A document left without a contact, document type or date (Paperless has none, or the plan drops
it) waits for review as well, with that field open: Lekto decides so, as for every document,
whatever the plan says.

A space target names a shared space; names are unique among them. Every uploader of its documents
edits it, so they see their own documents: `prepare` creates it with them, or adds those missing
to an existing one (it never removes a member or lowers a role); its other members see the
documents, too. `check` and `prepare` say who gains access, and who sees documents there that
Paperless kept from them ("jane and john see each other's documents in 'Taxes'"); `check` lists
such documents apart. Personal spaces are not named in the plan (`Personal` and `Persönlich` are
refused as names): a document without further permissions and without a space goes to its
uploader's.

A group target puts the document's contact (or type) in it. A topic is set after Lekto processed
the document, and enabled at the contact. A field bound to document types only takes values of
documents of those types. A field Lekto computes from its template takes none: the migration
leaves it to Lekto and notes it.

## Conflicts

A document has at most one contact, type, topic, date, space and value per field. The natural
target sets it: a correspondent's contact, Paperless' date, the space the permissions need. A
further target only fills what is empty, unless it has `override: true`; several competing on
equal terms leave it as it would be without them. `check` shows each conflict.

## Selection

`documents` selects the documents: `include` needs every criterion, `exclude` one.

| Criterion | Form |
| --- | --- |
| `id`, `asn` | a list, or `{from, to}` |
| `title`, `original_file_name` | a text, `{contains}` or `{matches: <regex>}` |
| `mime_type`, `correspondent`, `document_type`, `storage_path`, `owner`, `shared_with` | a name or a list; `null` for none |
| `tags` | a list, `{any}`, `{all}` or `{none}` |
| `created`, `added`, `modified` | `{from, to}` |
| `has_notes` | `true` or `false` |
| `custom_fields` | `{<name>: true \| false \| <value> \| [<values>] \| {from, to}}` |

A criterion in another form (a key mistyped, a regular expression that does not compile, a day
that is none) is a problem of the plan, as is a bound of a custom field that does not fit its type
(a day for a date field, else a number).

## The defaults of the first plan

| Paperless-ngx | Lekto |
| --- | --- |
| users | users by username (below) |
| correspondents, document types, tags | contacts, document types and tags by name; tags below the tag above them |
| custom fields | global fields: string and longtext become text, url a link, date a date, boolean yes/no, integer and float a number, monetary an amount, select a choice; `documentlink` is dropped |
| ASN | the field `ASN` (a number) |
| storage paths | dropped |
| document date, date added | the document date; the receipt, where the history of the document starts |
| owner, permissions | uploaded by the owner (without one, or a deleted one: `fallback_owner`, else you) into the uploader's personal space; with permissions, into a shared space (below) |
| file | the original, not Paperless' archive PDF |

### Users

Missing users are created without a password, with the role User, Paperless' first and last
name as display name and its e-mail in their profile. An existing user without a display name
gets them too, once; nothing Lekto has is overwritten. A display name another user has already,
or an e-mail address Lekto refuses, is left out with a note.

Users inactive in Paperless are deactivated at the end of a run (with
`deactivate_inactive_users`). They keep their place in the spaces, so they get back what Paperless
allowed them if they are let in again. While `prepare` makes such a user a member, or `run`
uploads in their name, they are active, and deactivated afterwards. Users inactive in Lekto
before the migration neither upload nor become members. A user the migration created and an
admin deleted since stays deleted: Lekto refuses to activate them, and from then on they count as
inactive in Lekto. `prepare` leaves them out of the spaces it makes, and the other documents go
on; a `run` that meets them first fails their documents of that run, and the next one has
`fallback_owner` (else you) upload them. Until `prepare` or `run` meets them, `check` cannot tell
them from a user the migration deactivated.

The same holds for a document already migrated into a shared space with such a user: the plan now
leaves them out, so it names another space for it, and `check` lists the space as a difference to
update. The next `run` moves the document there, into the uploader's personal space if nobody else
is left; the old shared space stays, empty. For a user the migration created and an admin deleted
since, this holds only once a `prepare` or `run` has had to wake them (for a new document of theirs
or shared with them) and Lekto refused; until then `check` says nothing and the document stays in
its shared space. A document a person has moved in Lekto since stays where they put it (`check`
lists the space as kept).

### Shared spaces

A document with permissions goes into a shared space for its combination of members: the uploader
and the writers edit, the readers read; groups are resolved to their users. `space_name` names
it and must name the members (`{members}`). Such a space gets these members when `prepare` first
makes or completes it; later runs add only missing uploaders, so a member an editor took out
stays out.
