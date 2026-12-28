# Spaces and rights

Every document lies in exactly one space, and what someone may do with it depends on their role
in that space alone. A document has no owner: **Uploaded by** only tells who brought it.

## Spaces

- Every user has one personal space, shown to them as **Personal** and to others by the user's
  name. What they upload lands there. They always edit it and choose its members alone; it
  cannot be deleted.
- Anyone can make further spaces under **Spaces** with **New space**, a household or a project
  for example, and edits each one they make.
- A space's **Description** tells the language model what belongs in it, such as "flat,
  utilities, providers, children". Lekto suggests the space of a document with it
  ([How Lekto decides](deciding.md)).
- A shared space keeps at least one member who edits. Only an empty space can be deleted, with
  none of its documents in the [trash](trash.md); its rules go with it, and other rules that file
  into it are paused. Every member can leave a space (**Leave**).

## Roles in a space

| Role | Sees | May |
| --- | --- | --- |
| **Read** | the space's green documents, with their files, text and fields | read them |
| **Edit** | every document of the space, in every lane | change, review and confirm them, process them again, move and delete them; keep the space's rules, members and description |

Readers keep no rules: through a rule they would change what they may not change by hand.

A deactivated member keeps their place in the list of members but sees nothing, and the texts that
name who sees a document leave them out.

## Lanes

Every document stands in a lane:

| Lane | In the web UI | Means |
| --- | --- | --- |
| green | **Done** | Lekto filed it without doubt, or a person confirmed it |
| yellow | **Review** | Lekto is unsure about something and asks a person ([Inbox](inbox.md)) |
| red | **Action needed** | a step failed, or something is missing that Lekto cannot decide |
| – | **Running** | it is being processed |

Only the editors of its space see a document before it is green.

## Moving and handing over

**Move** puts a document into another space: from a space you edit into another one you edit.
**Hand over to …** puts it into another user's personal space, whether you are a member there
or not: afterwards you see it only if you are a member of that space, and the other user finds it
as new in their inbox, unless they could see it before.

Lekto suggests where a document belongs, and a space's rules can move it on.
A step that would let more people see a document never happens quietly: unless a person
confirmed what it rests on, the document turns yellow with the suggestion and names who would
see it ("Suggested: Household (visible to Jane)"), and a click confirms and moves it.

## Admins

Admins manage users, roles, master data and the system, and their rights reach into every space.
They still work as a user with their own spaces: with **Include all users** in the user menu, the
documents, inbox, rules and counts of all users show, not only those of their spaces.

## Roles

A role lets users do part of what admins do, without reaching into spaces that are not theirs.
Admins make roles under **Users › Roles**, choose what each gives and who has it; a user
can have several roles and gets what any of them gives. A change counts at once, for the web UI
and for [API tokens](../connect/api-tokens.md) alike.

| In the role | Right | Lets its users |
| --- | --- | --- |
| **Contacts**: **Create** | `manage:contacts_create` | create contacts and contact groups |
| **Contacts**: **Maintain** | `manage:contacts` | also change and delete them, with the identifiers, logos and topics of contacts |
| **Document types**: **Create** | `manage:document_types_create` | create document types and type groups |
| **Document types**: **Maintain** | `manage:document_types` | also change and delete them, with their title patterns and retention |
| **Tags and topics**: **Create** | `manage:tags_create` | create tags and topics |
| **Tags and topics**: **Maintain** | `manage:tags` | also change and delete them, with their retention |
| **Fields**: **Create** | `manage:fields_create` | create fields |
| **Fields**: **Maintain** | `manage:fields` | also change and delete them, recompute a template field, and choose the fields of a template |
| **Intake** | `manage:intake` | keep [mailboxes and intake folders](adding.md#mail) with their rules, for anyone, and fetch them; adding a folder, where it is and what becomes of its files stay an admin's |
| **System** | `manage:system` | run steps over all documents, check and rebuild the search index, train, try failed [jobs](system.md#jobs) again and see their errors, and see the [configuration](system.md#configuration) |
| **Private webhook targets** | `manage:private_webhooks` | send [webhooks](../connect/webhooks.md) to addresses that are not public, where [`LEKTO_WEBHOOK_PRIVATE_TARGETS`](../reference/configuration.md) is `admins`, the default |

**Maintain** includes **Create**. Who has the role **Intake** or **System** gets the
[notifications](notifications.md) of failed mailboxes, folders or jobs, as admins do.

**Intake** is a right of trust: whoever has it decides where all incoming mail and files go, also
to themselves, and so can get documents meant for others. To choose where a rule files, they see
the name of every space and who edits it, no more of a space that is not theirs. Testing or
adding a mailbox reaches any server Lekto's network reaches, also in your own network. Give it
only to people you trust.

Admins alone manage users and roles, global rules, the migration and the private data of
persons, see the open identifiers and the counts of all users, and reach every space.

### Roles from the identity provider

With [`LEKTO_OIDC_GROUPS_CLAIM`](../reference/configuration.md), a user linked to the
[identity provider](../start/sign-in.md) gets, at every sign-in, the roles named like their
groups there, regardless of case. Their roles are then changed at the provider alone; Lekto shows
them without letting them change. With `LEKTO_OIDC_ADMIN_GROUP`, the members of that group are
admins and the others users, and Lekto offers no change of that either. A token without the
claim names no groups; one whose groups Lekto cannot read leaves the roles as they are; the last
active admin stays one.
