# Contacts, types, fields, tags and topics

The master data say what a document can carry: its contact, its document type, its fields, its
tags and its topic. Admins keep them under **Master data**, in the tabs **Contacts**,
**Document types**, **Tags**, **Fields** and **Identifiers**. Everyone else chooses from them
when they review or edit a document.

Each entry shows how many documents carry it, as a link to the list of those documents. Lists
sort by **Name A–Z** or **Most documents**. An admin's search in a choice at a document
offers **Create “…” …** when nothing of that kind is found: the full dialog opens with the name
filled in. An entry can be deleted in its dialog (**Delete “…”**), only while nothing uses it.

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
| **Domain (e-mail, web)** | no: a person enters it; it also finds the contact's logo |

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

Other numbers a document shows, an IBAN or a meter number among them, are facts of the document,
not identifiers of a contact ([Facts and persons](deciding.md#facts-and-persons)). An admin can
attach an identifier a document shows to a contact from the document's facts.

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
  below.

## Fields

A field is a value a document carries beside contact and type: an amount, a due date, a
period. The step **Fields** reads them ([Fields](deciding.md#fields)).

| Setting | What it does |
| --- | --- |
| **Name** | the name in the web UI |
| **Data type** | **Text**, **Number**, **Amount**, **Date**, **Yes/No**, **Choice**, **Link** or **Period**; it cannot be changed later. An amount carries its currency with each value |
| **Options** | the values of a choice, one per line |
| **Description for the model** | what belongs in the field and how documents call it, up to 300 characters: field names are often internal ones no document shows |
| **Set by hand only** | Lekto never asks the model for it; a person or a rule sets it. Required, the document waits in the inbox until someone does |
| **Template key** | how templates of rules and title patterns write the field |
| **Order** | where the field stands in the document view and every choice; smaller numbers first, the same number by name |
| **Applies to** | **All document types** (then **Required in every document** or not), or **Certain document types**, each with required or optional |

A required field must be found and pass its check, or the document waits in the inbox. An
optional one may stay empty, but a value that does not pass makes the document wait too.

The tab lists the fields in their order. Each row starts with the icon of its data type, in that
type's colour, and shows what belongs in the field. Beside it stand the document types it applies
to, those with the most documents first: filled where the field is required, outlined where it
is optional. The bar above the list shows the fields of one data type.

The editor of a field has a tab **Values** once people decided on values Lekto read for it in
the last 90 days. It counts what they did: **taken over**, **suggestion accepted**,
**corrected** or **added** where Lekto read nothing. Below, **Read lately** lists the latest
values on documents you see: what Lekto read, what it was changed to, the passage the language
model quoted, and the document. When a description reads the wrong value (a subtotal instead of
the total), this is where it shows; sharpen the **Description for the model** then. Values are
kept from the update that brought the tab on; earlier decisions only count.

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

A tag can be deleted only without tags below it and while no document, contact, type or rule
uses it.

## Topics

A group says who writes; a topic says what a document is about. The pay slip of the insurer you
work for lies in the contact group "Insurance" and carries the topic "Work".

- Topics are one catalogue for all contacts. An admin enables them at a contact under
  **Topics**, or by giving a document of the contact a topic it does not have yet.
- A document carries one topic at most, one its contact enables. The field shows only when the
  contact has topics. Another contact keeps the topic only if it enables it too.
- A topic stays enabled at a contact while documents of the contact carry it.
- An identifier can point to a topic of its contact
  ([Identifiers](#identifiers)).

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
