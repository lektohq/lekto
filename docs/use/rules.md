# Rules

A rule acts on documents by itself: it files them, tags them, sets their values, holds them for a
review, or tells another program about them. Rules for documents stand under
**Rules › Documents**; the rules for mails and folders decide what a mailbox or an intake folder
brings in ([Mail](adding.md#mail), [Folder](adding.md#folder)).

For example, a rule "Utilities": **When a document arrives**, if the **Contact** **is**
Muster Energie, **File into space** Household and **Add tags** utilities.

## A rule

**New rule** sets:

- the name and the **Priority**, from 0 to 1000: higher runs first;
- where it **Applies to**: a space, or **All documents (global)**;
- when it **Runs**: **When a document arrives**, **When someone changes a document**,
  **When a date is reached**, or on more than one of them;
- its **Conditions** and its **Actions**.

**Save and dry run** saves a new rule paused and shows what it would change on the documents
already there ([Dry run](#dry-run)). A rule is **Active** or **Paused**; a paused one never runs.

## From a preset

**New rule** offers **From lekto-presets …** and **Paste YAML …** beside **Create empty**
([Presets](master-data.md#presets)). A rule in a preset names contacts, spaces, users,
mailboxes and intake folders by name: the preview asks to assign each to one here, and a rule
with one left unassigned is not taken. An imported rule is **Active** unless its switch in the
preview is off; it acts from the import on, not on the documents already there (see
[Dry run](#dry-run)). A webhook it sends to is assigned, or created from the preset's template
([Webhooks](../connect/webhooks.md#from-a-preset)). **Export** on a rule's page writes it as
YAML, with those names as placeholders.

## Where a rule applies

| Rule | Made and changed by | Acts on |
| --- | --- | --- |
| a space's rule | the space's editors | the documents in the space, also those that arrive there |
| global | admins | every document |
| **Title pattern of …** | the document type's title pattern, changed there under **Master data** | the documents of the type; it only sets the title |

The editors of a space and admins see its rules; readers of the space keep no rules. Everyone
sees the global rules. **Applies to** also moves a rule into another space or between a space and
global: that takes editing both spaces, and global ones only admins. A space holds up to 200
rules. Deleting a space deletes its rules.

## When a rule runs

- **When a document arrives**: in the step **Rules** of the processing, after the judgement, the
  fields and the relations, so a rule sees what Lekto decided
  ([How a document is processed](processing.md)). The global rules run, and those of the space
  the document lies in.
- **When someone changes a document**: after a person changed a document whose processing is
  complete. Such a rule acts only if it holds after the change and did not before, and it never
  changes what the person just set. Before saving, **What this change does** names the
  **Rules that run**.
  After another document type, these rules look at the document once more when Lekto has read
  the fields of the type
  ([Another type for a finished document](deciding.md#another-type-for-a-finished-document)).
- **When a date is reached**: once a day at `LEKTO_RULE_DATE_TIME` (07:00) in the time zone of
  `TZ` ([Configuration](../reference/configuration.md)), on the documents whose date reaches the
  rule's day. The date is the document date, the day the document was added (in the same time
  zone, as `added` in a template), the document's resubmission or retention date, a date field,
  or the start or end of a period field; the day is that date, or a number of days, weeks, months or
  years before or after it, and if wanted the end of that day's month, quarter or year: "14 days
  before *Cancellable by*". A rule acts once per document and day; a date changed to another day
  sets it off again. It counts from the day it was saved with its date or activated: dates that
  passed before are not reached by the daily run, only by **Dry run**, which leaves out a document
  the rule already ran on for its day. A document still in processing or waiting in the inbox gets
  its turn once it is done; one in the trash never. As after a change, values a person set stay
  and nothing turns yellow. A worker that was down catches the days up. Its templates see the day
  as `trigger` ([Templates](../reference/templates.md#values)). The editor shows when the daily
  run comes and which of the documents you see (a space's rule: of its space; for the
  resubmission, of those you edit) reaches the rule's day next, counted as the daily run counts
  it; if none does, the one whose day passed last.
- When a rule files a document into another space, that space's rules run next, and so on, each
  space once. Rules that would move it back stop the chain, and the
  document waits in the inbox. A document a person moves or hands over meets the rules of its
  new space too.

An action never makes another rule match in the same run.

## Conditions

Conditions stand in groups: **All of these apply** or **At least one applies**, and
**Turn around (not)** turns a group around. **Add condition** and **Add group** build them, up to
5 groups deep and 50 conditions.

| Subject | Comparisons |
| --- | --- |
| **Contact**, **Document type** | **is**, **is one of**, **is set**, **is not set** |
| **Topic** | the same; a topic matches the topics below it |
| **Tags** | **include**, **include one of**, **exist**, **are missing**; a tag matches the tags below it |
| **Contact groups**, **Type groups** | as tags, over the groups of the contact or the type |
| **Channel** | **is**, **is one of**: **Web**, **API**, **Migration**, **E-mail**, **Folder** |
| **Text** | **contains**, **matches the pattern** (a regular expression; **Match case**) |
| **Document date** | **is on**, **is after**, **is before**, **is set**, **is not set** |
| **Resubmission**, **Retain until** | as the document date; kept for good **is set** and **is after** every date, never **is before** one |
| **Hidden** | **is**: yes or no |
| **Field** | by its type: text and link as the text, numbers, amounts and dates by their size, yes/no and choices by their value, a period **overlaps**, **starts after**, **ends before**; every field **is set**, **is not set** |
| **Fact** | a fact of a kind: **is set**, **is not set**, **is**, **is one of**, **matches the pattern**; a fact a person rejected does not count |
| **Relation** | **to a document**, **to none**, **to type**, **to one of the types**: the relations that are set, not the suggestions |
| **Mail** | the mail a document came with: its mailbox, sender, recipients, subject, importance, keyword and flag ([Adding documents](adding.md#mail)) |
| **Folder** | the intake folder a document came from: the folder, the subfolder and the file name, which can be compared with **matches the path pattern** ([Adding documents](adding.md#folder)) |

A pattern may run `LEKTO_RULE_PATTERN_TIMEOUT` per text; one that takes longer does not match.
Rules read the first `LEKTO_RULE_MAX_TEXT` characters of the text.

## Actions

| Action | | What it does |
| --- | --- | --- |
| **File into space** | `set_space` | files the document into a space, or hands it over to another user's personal space |
| **Set contact** | `set_contact` | sets the contact |
| **Set document type** | `set_document_type` | sets the document type |
| **Set topic** | `set_topic` | sets the topic, unless the document's contact does not enable it |
| **Set title** | `set_title` | sets the title from a template |
| **Add tags** | `add_tags` | adds tags; a tag above one the document has is not added |
| **Remove tags** | `remove_tags` | removes tags |
| **Set field** | `set_field` | sets a field to a fixed **Value** or a **Template** |
| **Ask for a review** | `force_review` | puts the document up for review in the inbox with a **Reason** |
| **Send webhook** | `send_webhook` | tells a webhook about the document ([Webhooks](../connect/webhooks.md#rules-that-send)) |
| **Notify** | `notify` | notifies the editors of the document's space, or chosen people, on their devices with a **Title** and a **Text** ([Notifications](#notifications)) |
| **Ask a webhook** | `ask_webhook` | gives a webhook a task and waits for its answer ([Tasks](../connect/tasks.md#rules-that-ask)) |
| **Set resubmission** | `set_resubmission` | sets the day the document's editors look at it again, counted from a date of the document or from the day the rule runs, with a note from a template; a day before today (in the server's time zone (`TZ`)) becomes today, and a resubmission a person set stays |
| **Hide** | `hide` | hides the document; on arrival once it is filed: a green one at once, a yellow one after it was confirmed, a red one never |
| **Move to trash** | `trash` | lays the document in the [trash](trash.md) with the reason **Rule**, after the rule's other steps; no step comes after it, and on arrival it waits until the document is filed, as **Hide**; the rules of a space it was filed into on the way no longer run on it |
| **Condition** | `condition` | ends the rule here unless its conditions hold |

**Set resubmission** asks for its day as the date of a rule does, with **Day of the run** as a
date too, and for a **Note** (a template). **Create rule** at a resubmission without a rule
([Resubmission and retention](documents.md#resubmission-and-retention)) opens a new rule filled in
for it, in the document's space: when the date **Resubmission** is reached, for every document that
has one, **Ask for a review** with the note as the reason. Nothing is saved until you save it.

**File into space** files only where whoever saved the rule last may file, an editor of the
space or an admin. If they lose that right, the action is refused and the document waits in the
inbox. A space's rule never moves a document that lies in another space.

A title, a field's value and a review's reason can be templates, such as
`{{ contact }} {{ document_type }} {{ document_date }}`: [Templates](../reference/templates.md).
**Set field** does not offer a field computed from its own template
([Template fields](../reference/templates.md#template-fields)); a line names those left out.
The **Template editor** shows what a template writes for a **Reference document**. In a rule
by date, the previews under the templates and the editor start with the document the date row
names; you can choose another one in the editor. What a
template writes into a field is read as the field's type has it; what cannot be read sets nothing
([Setting a field](../reference/templates.md#setting-a-field)).

## Steps

The actions are steps in order, up to 20; **Move up** and **Move down** order them. Each step sees
the document as the steps before it left it.

- **Ask a webhook** waits for the answer of a **Webhook** and keeps it under a
  **Name of the answer**; the steps after it read it as `steps.<name>`, in conditions
  (**Answer of a step**, with a **Path** such as `accounting.paid`) and templates. If no answer
  comes within the **Time to answer (minutes)**, **Without an answer** decides:
  **Red: the document waits, no rule acts**,
  **Yellow: the rule ends here, its steps before count**, or **Go on without the answer**.
  A number in the answer is compared as a number, a text as text without regard to case
  (`"007"` is not 7); **is greater than** and **is less than** also read a number the answer gives
  as text.
- A rule that asks runs on arrival only and cannot be applied to documents already there.
  Confirming the document in the inbox keeps the answers; **Process again** asks anew.
- **Condition** ends the rule unless its conditions hold; the steps before it count.

A rule sends and asks only through the webhooks of whoever saves it, a global rule through an
admin's. The webhook's owner must be able to read the document where the rule runs, on arrival
in the space the document comes into, before it is filed there; if not, the document waits in
the inbox, or after a change it is only reported.

## When rules disagree

All rules that match run, by priority, and their actions are combined:

- A value one rule sets, or several rules set alike, is set. Different values are a conflict, and
  nothing is set: the priority never decides.
- A value a person decided is never replaced. A value the language model set and no person
  confirmed is not replaced either: the rule's value is a conflict.
- The tags of all rules are combined; a tag one rule adds and another removes is a conflict.
- A rule that holds only through values the language model set and no person confirmed does not
  file the document where more people would see it: the document waits for a click.

On arrival, a conflict, a refused action or **Ask for a review** holds the document in the
inbox, yellow, until a person confirms it ([Inbox](inbox.md)). After a change, and when a rule is
applied to documents already there, nothing turns yellow: what could not be applied is only
reported, and **Ask for a review** puts the document up for review while it stays green
([A review by a rule](inbox.md#a-review-by-a-rule)).

## Notifications

**Notify** notifies the **Editors of the space** the document lies in, or up to 20 chosen
**People**, on their devices ([Notifications](notifications.md)); a space's rule chooses among
its members only. **Title** and **Text** are templates as a title is; a notification shows at
most 100 characters of the title and 300 of the text.

Only active people can be chosen. A person who is deactivated or deleted later stays in the list
by name until you take them off. A rule that still names one keeps running and skips them, but it
can be saved or activated again only once they are removed from it.

A notification goes when the rule acts: after a change or on a date at once, on arrival once the
document is filed (a yellow one after it was confirmed, a red one never). Only whoever may read
the document then gets it; the processing log names the others. The notifications of one rule to
one person within a minute come as one; tapping it opens the list of those documents, at most the
40 newest.

## Dry run

Rules change no document that is there already by themselves. **Dry run** shows what the rule's
current version would change on those documents, grouped by change, with the chain through other
spaces and where each document ends up (**Ends up in …**). It reads only the documents the
conditions can leave and goes on loading until all are checked, or **Stop**.

A rule with **When a date is reached** looks only at the documents whose day has come, today
included, names for each the day it was reached, and runs on them as on their day; the daily run
does not run it there again that day. A rule runs on a document only once for a day, even after
its actions changed: a document on which it already ran for that day is not listed again, and
applying does not run it there a second time.

Choose the documents (**Choose all without a conflict**), then **Apply**, or, while the rule is
paused, **Activate and apply**. A document marked **Conflict** gets the rule's value only with
**Take the rule's value anyway**. Applying runs in the background, up to
`LEKTO_RULE_MAX_APPLY_DOCUMENTS` documents at once; the page names the result.

A space's rule is applied by the editors of the space to its documents, a global rule by anyone
to the documents they edit.

## Versions

Every change of a rule's content makes a new version; pausing and activating make none.
**Versions** lists them, with when and by whom; an earlier version can be read, not restored. The
processing log names the rule and the version that acted.

Deleting a rule stops it for good; its versions stay readable. A rule whose contact, document
type, field, space or webhook is deleted is paused with the reason (**Paused: …**), as is one
that names an option taken out of a field. A tag a rule uses cannot be deleted, nor can a field a
rule counts a day from, as the date of its trigger or in its step **Set resubmission**, or reads
in a template; the message names the rules. An update that drops a kind of fact pauses the rules
whose conditions or templates name it; the rule of a title pattern is active again once the
type's pattern no longer names it. A version left without any condition, or with a condition step
left without any, reads **Conditions dropped by the update** in their place: it matches no
document, cannot be applied, and the rule cannot be activated until it is changed.
