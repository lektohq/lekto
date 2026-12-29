# Contacts, types, fields, tags and topics

The master data say what a document can carry: its contact, its document type, its fields, its tags
and its topic. Admins, and users whose [role](spaces.md#roles) gives it, keep them under
**Master data**, in the tabs **Contacts**, **Document types**, **Tags**, **Fields**, for admins
**Identifiers**, and for who may create a kind **Proposals**. A role may create a kind or also
maintain it: change and delete. Who may only create a kind opens its entries to view them; their
dialog says who may change them. A new entry from them comes without what maintaining covers,
which their dialog leaves out: the topics and identifiers of a contact, the title pattern and
retention of a document type, the retention of a tag, a template field. Everyone else chooses from
them when they review or edit a document.

Each entry shows how many documents carry it, as a link to the list of those documents. Lists
sort by **Name A–Z** or **Most documents**. For who may create the kind, a search in a choice at
a document offers **Create “…” …** when nothing of that kind is found: the full dialog opens with
the name filled in. Who may only edit the document gets **Propose “…” …** instead
([Proposals](#proposals)). An entry can be deleted in its dialog (**Delete “…”**), only while
nothing uses it, rules aside: those that name a deleted contact, document type or field are
paused ([Rules](rules.md#versions)). A tag, a topic or a group a rule names cannot be deleted.

## Contacts

A contact is who writes to you or whom a document is about: an insurer, an employer, a doctor.
Its dialog has the tabs **General** and **Identifiers**.

- **Name** and **Also written as**: further names of the contact, one per spelling, such as
  "Muster Krankenversicherung AG" for "Muster Versicherungsgruppe". Names and spellings are
  unique across all contacts. When someone chooses an existing contact in the review, the name
  the language model read becomes one of its spellings if it is close to the contact's name.
- **Groups**: the contact groups it belongs to; its documents belong to them too.
- **Topics**: what documents of this contact can be about ([Topics](#topics)).
- **Logo**: shown at the contact's documents, else its initials ([Logos](#logos)).

### Identifiers

An identifier is a number or domain that marks a contact. Found in a document, it is hard
evidence for that contact ([How Lekto decides](deciding.md#the-judgement)).

| Kind | Learned by training |
| --- | --- |
| **Customer number** | yes |
| **Contract number** | yes, also for policy, membership and loan numbers |
| **Personnel number** | yes; it marks the employer |
| **Domain (e-mail, web)** | no: a person enters it; it also finds the contact's logo, where Lekto fetches [logos](#logos) |

The domain of a mail provider where anyone can have an address (`gmail.com`, `gmx.de`, `orange.fr`)
is no identifier. Lekto knows the common ones; an instance adds others with
[`LEKTO_MASTER_DATA_CONTACT_FREE_MAIL_DOMAINS`](../reference/configuration.md#classification).

Every identifier is unique across all contacts and users. One can point to a topic of its
contact (**Topic of the identifier**: a personnel number to "Work"), and then backs the contact
and the topic together. A number can also name the user it belongs to (**Belongs to**): the
contract is theirs, and it backs them as a person the document names.

Training learns an identifier that stands in at least two confirmed documents, all of one
contact ([Training](deciding.md#training)). A learned identifier works at once and shows
**learned**; **Keep** takes it over as if entered by hand, **Reject** takes it out, and Lekto
does not learn it again until **Allow again**. It shows only to the members of the spaces its
documents lie in, and a number found only in documents that surely belong to one user becomes
theirs.

Other numbers a document shows, an IBAN or a meter number among them, are facts of the document, not
identifiers of a contact ([Facts and persons](deciding.md#facts-and-persons)). Who maintains the
contacts can attach an identifier a document shows to a contact from the document's facts.

### Open identifiers

The tab **Identifiers** (admins) lists what may need a look:

- **Learned**: identifiers training found at a contact. They work already; look at them when
  one is assigned to the wrong contact.
- **Suggestions**: a domain that fits the name of the contact of its confirmed documents, while
  the contact has none; an IBAN that confirmed documents show as a user's own account, for their
  profile.

**Take over** enters one at its contact or in the profile, **Reject** takes it out or notes it
as not theirs. Lekto marks some as **Recommended**; **Confirm recommended (…)** takes all of
them over at once. A tile on the **Overview** shows the suggestions while there are any.

## Document types

A document type says what a document is: an invoice, a pay slip, a policy.

- **Description**: what belongs to the type, such as other names for it. The language model
  reads it when it classifies.
- **Groups**: the type groups it belongs to; its documents belong to them too.
- **Icon**: shown at its documents and in lists.
- **Title pattern**: the title of the type's documents, a template of their values and fields
  ([The title](deciding.md#the-title), [Templates](../reference/templates.md)). Lekto keeps it
  as a rule; **See the rule of the title pattern** opens it.
- **Relation target**: for contracts, policies and the like. Documents with the same contract,
  customer, meter or personnel number or licence plate refer to documents of this type
  ([Relations](relations.md#how-lekto-finds-relations)).
- **Fields**: the fields of the type, each **Required** or optional. Fields for all types stand
  below. Only who maintains the fields assigns them; to anyone else the tab only shows them.
- **Retention**: how long its documents are kept ([Retention](#retention)).

## Retention

**Retention** in the dialog of a document type, a type group and a document tag (for who maintains
them) says how long their documents are kept: **No period**, a **Period** or **For good**.

- A **Period** counts from the **Document date**, the day a document was **Received**, or a date field
  (of a period field its start or end), on the day itself or shifted, then to the end of a month,
  quarter or year, as the date of a rule ([Rules](rules.md#when-a-rule-runs)). Below it the
  period stands in words. A document without the date it counts from gets no date from it.
- **For good** keeps the documents without an end, over every period.
- A tag or a type group with **No period** takes the period of the tag above it.

Of every period that reaches a document, through its type, its type groups and its tags, the
latest day holds, **for good** above all; the document shows each and where its date comes from
([Resubmission and retention](documents.md#resubmission-and-retention)). A date set by hand at a
document holds over all of them. A document gets its date once it is done; a changed period counts
the dates of its documents anew.

A changed period of a type or tag that exists says before saving what it would mean today (in the
server's time zone, `TZ`): for how many documents it holds, and how many of them would be expired at
once. Only admins see these numbers, since they count every user's documents; the dialog tells
everyone else so. A changed period sets off no rule: a rule with the trigger
**When a date is reached** on **Retain until** decides what happens to expired documents, and its
dry run lists them. Lists of types and tags show a period as **Kept: …**.

## Fields

A field is a value a document carries beside contact and type: an amount, a due date, a
period. The step **Fields** reads them ([Fields](deciding.md#fields)).

| Setting | What it does |
| --- | --- |
| **Name** | the name in the web UI |
| **Data type** | **Text**, **Number**, **Amount**, **Date**, **Yes/No**, **Choice**, **Link** or **Period**; it cannot be changed later. An amount carries its currency with each value |
| **Options** | the values of a choice, one per line; one a document has cannot be taken out, and rules that name one taken out or renamed are paused |
| **Value** | **Read**: the model reads it from the document. **By hand**: Lekto never asks the model for it; a person or a rule sets it, and a required one keeps the document in the inbox until someone does. **From a template**: Lekto computes it |
| **Description for the model** | with **Read**: what belongs in the field and how documents call it, up to 300 characters: field names are often internal ones no document shows. With **By hand** it is called **Description** and is shown below the field in the document's form |
| **Template** | with **From a template**: what Lekto computes the field from, up to 4,000 characters; below it what it gives with the newest document of the field's types |
| **Template key** | how templates of rules and title patterns write the field |
| **Order** | where the field stands in the document view and every choice; smaller numbers first, the same number by name |
| **Applies to** | **All document types** (then **Required in every document** or not), or **Certain document types**, each with required or optional |

A required field must be found and pass its check, or the document waits in the inbox. An
optional one may stay empty, but a value that does not pass makes the document wait too.

A field of any data type can instead be computed from a template (**From a template**): a due date
14 days after the document date, a net amount from the gross, a sum running over a series. Lekto
then computes it on every document and keeps it current; no person, rule or model sets it
([Template fields](../reference/templates.md#template-fields)). The template editor shows besides
the document's values the **Series** (the document before it) and the **Related documents** by type.
Saving a field that has values with a template, or with a new one, first says in how many documents:
all of them, also those you may not read and those in the trash. For those you may read it counts
how many values would change, become empty, or came from a person. **Switch** then replaces them all;
in the trash, once the document is restored. Switched back to **Read** or **By hand**, the values
stay. **Recompute all** (for who maintains the fields) computes the field anew on every document of
its types; Lekto does this itself whenever something a template reads changes. Deleting a template
field deletes its values, and says in how many documents, counted the same way.

The tab lists the fields in their order. Each row starts with the icon of its data type, in that
type's colour, and shows what belongs in the field. Beside it stand the document types it applies
to, those with the most documents first: filled where the field is required, outlined where it
is optional, and whether it is set **by hand** or computed **from a template**. The bar above
the list shows the fields of one data type.

The editor of a field has a tab **Values** once people decided on values Lekto read for it in
the last 90 days. It counts what they did: **taken over**, **suggestion accepted**,
**corrected** or **added by hand** where Lekto read nothing. Below, **Read lately** lists the latest
values on documents you see: what Lekto read, what it was changed to, the passage the language
model quoted, and the document. When a description reads the wrong value (a subtotal instead of
the total), this is where it shows; sharpen the **Description for the model** then. Values are
kept from the update that brought the tab on; earlier decisions only count.

A field from a template has the tab **Values** from the start: how many documents have a value,
how many of its types are empty, and when Lekto last computed one. **Last computed** lists the
latest values on documents you see, each with when and why Lekto computed it (at intake, the
document date changed, a related document changed, the template changed), and for an empty one
what its template misses.

## Tags

**Tags** holds four kinds of tag, each with its own tree:

| Kind | What it is | At documents, by default |
| --- | --- | --- |
| **Document tag** | a trait of a document, such as "Tax 2026" or "to pay" | shown, round |
| **Contact group** | groups contacts, such as "Insurance" or "Employer"; a document inherits it from its contact | hidden, outlined |
| **Type group** | groups document types, such as "Invoice"; a document inherits it from its type | hidden, outlined |
| **Topic** | what a contact is about, such as "Health insurance" ([Topics](#topics)) | shown, square |

The **Kind** is chosen when a tag is made and cannot be changed later. Names are unique within a
kind.

- **Parent tag**: tags nest under a tag of the same kind, up to five levels. Filters and rules
  that name a tag find the tags below it too. Setting a tag and its parent on a document keeps
  only the one below. Moving a tag under another parent tidies the documents the same way.
- **By hand only**: Lekto proposes and sets an automatic tag; one set by hand only is set by a
  person or a rule, such as a status like "to pay". Groups are always set by hand.
- **Show at documents**: hidden, the nearest shown tag above it stands there instead. Filters,
  search, rules and templates see it either way.
- **Closed**: for projects and years that are over. The tag stays on its documents, in the
  search and in rules, but Lekto no longer suggests it, nobody can choose it, and it shows only
  in the document view and the master data. The tags below it count as closed too.
- **Icon** and **Colour** ([Icons and colours](#icons-and-colours)).
- **Retention**, for a document tag and a type group ([Retention](#retention)).

A tag can be deleted only without tags below it and while no document, contact, type or rule
uses it.

## Topics

A group says who writes; a topic says what a document is about. The pay slip of the insurer you
work for lies in the contact group "Insurance" and carries the topic "Work".

- Topics are one catalogue for all contacts. Who maintains the contacts enables them at a contact
  under **Topics**, or by giving a document of the contact a topic it does not have yet.
- A document carries one topic at most, one its contact enables. The field shows only when the
  contact has topics. Another contact keeps the topic only if it enables it too.
- A topic stays enabled at a contact while documents of the contact carry it.
- An identifier can point to a topic of its contact
  ([Identifiers](#identifiers)).

## Proposals

Who edits a document but may not create a contact, a document type or a document tag proposes
its name instead. Where the review names a contact or type that does not exist yet, it offers
**Propose “…” …**, and so does a search in a choice at the document when nothing is found. The
dialog has the name filled in, to be changed. The same name proposed for other documents, by
you or by others, joins the one proposal, regardless of case; a name that exists already is
refused.

The document then shows the name as **proposed**, with who proposed it and when. **Confirm**
need not wait: once the name is created, Lekto sets it in the document where the field is still
empty, confirmed documents too; a tag it adds. With a document type it also reads the fields of
the type.

Who may create the kind finds the open proposals under **Master data › Proposals**, by kind,
with who proposed them, the first of their documents they may read and how many more. A tile on
the **Overview** counts them, and a notification tells of a new one
([Notifications](notifications.md#when)).

- **Create …** opens the dialog of the kind with the name. Once it is created, Lekto sets it in
  the documents of the proposal as a change by who proposed it: where the field is empty, not in
  a document in the trash or one they may no longer edit, and the document whose review it was
  created from is left to its reviewer. Creating the name any other way, in a review, in a
  choice at a document or by a [preset import](#import), does the same. A document nobody
  confirmed yet stays unconfirmed, its review open. Where such a document waits for a review
  and gets a created document type, Lekto reads the fields of the type in it, and the review
  shows them as suggestions ([Fields](deciding.md#fields)). In a finished document it reads them
  in the background
  ([Another type for a finished document](deciding.md#another-type-for-a-finished-document)).
- **Reject** takes a note of up to 500 characters, or none. Who proposed it sees **rejected** at
  their documents, with who rejected it, when, and the note. Proposing the name again opens it
  anew, with its documents.

A name created from a proposal and gone since, renamed or deleted, can be proposed again: the
proposal then begins anew with that document alone.

Only creating the name settles a proposal. A name that comes to exist another way, as a
contact's alias or by renaming one to it, leaves it open: the proposal then says
**Exists as “…”**, offers no **Create …** and leaves it to **Reject**, whose note starts by
naming what it is (`exists` in the API). An open proposal whose documents were all deleted for
good goes with them.

Clients propose with `POST /api/v1/proposals` and decide with `GET /api/v1/proposals`,
`POST /api/v1/proposals/{id}/reject` and `from_proposal_id` when creating; over MCP,
`documents_propose` and `proposals_list` ([MCP](../connect/mcp.md)).

## Logos

A contact shows its logo, else its initials. **Upload logo** takes a PNG, JPEG or WebP image of at
most 1 MB; Lekto keeps it at up to 128 pixels. An uploaded logo is never replaced.

With `LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED=true`, Lekto fetches the logo from the contact's own website, by the
domain entered among its identifiers: when a domain is entered, with **Fetch from website**, and
for all contacts without a logo with `lekto fetch-logos` ([Commands](../run/commands.md)). It
asks no logo service of a third party, which would learn whom you deal with. What it reaches:
[Network](../run/network.md#logos-of-contacts).

## Icons and colours

Tags and document types carry an icon from Lucide, chosen by area of life
(**Money and banking**, **Health**, **Home and house** …) or by search. Tags carry one of twelve
colours, tuned for light and dark, or an own one (**More colours**, as `#rrggbb`).

## Presets

A preset is setup to share as YAML: document types with their groups, title pattern and
retention, fields, tags of every kind, rules, lenses and webhook templates. The public repository
[lektohq/lekto-presets](https://github.com/lektohq/lekto-presets) holds presets in English and
German for anyone to take (CC0) and takes new ones by pull request; `lekto presets check` reads
them as an import does ([Commands](../run/commands.md)). An import is a copy: Lekto keeps no
origin and brings no updates.

### Import

**Import** under **Master data** takes every kind the user may create; replacing one that exists
needs the right to maintain it. **New lens**, **New webhook** and **New rule** offer
**From lekto-presets …** and **Paste YAML …** beside **Create empty**, for their own kind
([Lenses](documents.md#lenses), [Webhooks](../connect/webhooks.md#from-a-preset),
[Rules](rules.md#from-a-preset)).

1. Choose: **From lekto-presets** lists the presets of one language, yours to begin with, by
   kind, each with what it brings along and what it needs assigned; **already here** marks one
   whose things exist. **Paste YAML** takes a preset pasted or a file dragged in, at most 1 MiB
   and 500 things.
2. **On to the preview** shows what the import would do: Lekto tries it out and saves nothing. The
   footer counts what it creates, overwrites, assigns and does not take.
    - What the things name that the preset does not hold comes first, under **Assign first**.
      Contacts, spaces, users, mailboxes and intake folders are placeholders by name: an import
      never creates them, and a thing whose placeholder is not assigned **waits for an
      assignment** and is not taken; a rule's switch stays off until then.
    - Then each thing is a row with its state and a line of what happens to it. Open a row to
      change its target: **Existing** (one of its name is here), **Create**, **Assign** (to
      another of the same kind, which is only referred to, never changed) or **Leave out**.
      **Apply** waits while an **Assign** has no target yet. What you may not create can still be
      assigned or left out.
    - One here with other settings keeps them (**Keep**) unless you choose **Overwrite**. The
      differences stand **Here** beside **From the file**, each value in the words of its dialog;
      an overwrite takes each setting that stays ticked. Nothing is overwritten silently. One you
      may not change stays as it is: Lekto says so and offers no **Overwrite**.
    - **Edit** opens the full dialog of a type, tag or field the import creates, filled in from
      the preset; **To the preview** takes what you changed. Its name stays the preset's.
    - A setting Lekto does not know, cannot read or would not save (a description that is too
      long, a colour outside the palette, a title pattern that writes a field the type does not
      have after the import) is **not taken**, with its line and why; the rest of the thing is
      taken.
    - A thing Lekto could not save as a whole (a choice field without choices, a rule that sets
      an amount to a word, a webhook whose URL is none) is **not taken** either, with its line
      and why, and nothing that needs it. A type, tag or field can be mended with **Edit**, a
      webhook with another URL. One here that it would overwrite stays as it is.
    - Two presets that hold the same thing bring it once. Its types, groups, choices and
      headers are joined, so a field that several type presets bring is one of all their
      types; where the two differ in another setting, the first is taken and a note says so.
3. **Apply** imports what the preview takes, in one step.

An overwrite works as a change by hand: a new retention period works out the expiry of the
documents again ([Retention](#retention)), a title pattern becomes the type's rule for new
documents, and a field's new template works out its values again.

Who may create master data imports it, admins global rules, the editors of a space its rules,
everyone their own lenses and webhooks; a token needs the write right of each area
([API tokens](../connect/api-tokens.md)). With `LEKTO_PRESETS_ENABLED=false` Lekto never asks
GitHub, and pasting still works ([Configuration](../reference/configuration.md#presets),
[Network](../run/network.md#presets)).

### Export

**Export**, the icon in the head of the dialog of a type, tag, field or lens and on the page of a
rule or a webhook, shows the saved thing as YAML with what it needs: a type's groups and, with
**Take this type’s fields along**, its fields. **Download** saves it as a file, **Copy** copies it.
It never holds ids, documents, URLs or secrets; contacts, spaces, users, mailboxes and intake
folders stand by name, as placeholders. Read it before you share it: descriptions and templates
are your own text.

Over the API: `GET /api/v1/presets` lists the presets, `POST /api/v1/presets/preview` and
`POST /api/v1/presets/import` take the YAML or the paths with the decisions of the preview, and
`GET /api/v1/{kind}/{id}/export` exports one thing ([REST API](../connect/rest-api.md)).
