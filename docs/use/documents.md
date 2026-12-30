# Working with documents

**Documents** lists what you may see: the green documents of every space you are a member of,
and the others of the spaces you edit ([Spaces and rights](spaces.md)). The same view lists,
filters and searches.

## The list

- Words in **Search documents** search the documents ([Search](search.md)), and the list sorts
  by **Relevance**. Without words it sorts by the document date, newest first. **Sort** also
  offers **Received** and **Title**; the browser keeps the choice, one for the list and one for
  a search.
- **View**: **Grid** shows the first page of each document, **List** a row each, **Stream** the
  documents along their relations ([The stream](#the-stream)). The browser keeps the choice.
- A card shows the contact, the first page, the title, the document type, the date, the tags and
  whether the document waits in your inbox. Sorted by date, the documents stand under their
  months, 50 to a page.
- A card and a row mark the [resubmission and retention](#resubmission-and-retention): the clock
  with the day of the resubmission (yellow once it is due), **expired** and **hidden**; a hidden
  document's preview stands dimmed, its text as it is. In **List**, a row of a document you edit
  has a menu with **Open**, **Resubmit …**, **Hide** or **Show again**, and **Move to trash**.
- The keyboard moves through the list, opens and selects documents
  ([Keyboard shortcuts](keyboard.md#lists)).

## Filters

The filters stand in a sidebar, on a phone in a sheet: **Period**, then a row each for
**Contact**, **Document type**, **Topic**, **Tags**, **Space** (with more than one space),
**Status** and **Conditions**. Each row shows what is chosen as chips; › opens every value of
the row. Each value shows how many documents of the current choice carry it; a value without any
stays folded away. **Search filters** finds a value in all of them.

- **Period** offers **This year**, **12 months** and **Last year**, the years and the months of a
  year as bars, or a span with **From** and **To**. Years far from the others share a bar:
  **Earlier** stands before the years, **Later** after them (often a date read wrong). A quick
  choice moves with the day, in a lens and a bookmark too.
- A tap on a value chooses it, a second leaves it out (marked ⊘), a third lets it go. Of the
  chosen values of a row one must match (of the tags all of them), none of those left out.
- **Without contact**, **Without document type**, **Without topic** and **Without tags** take the
  documents that have none, alone or beside the chosen values.
- **Contact** and **Document type** show their groups first, then their values: those chosen
  when the list opens first, then the rest, each the most frequent first.
- **Status** has **In the inbox** (open in your inbox), **Resubmission set** (a resubmission, which
  only editors see), **Expired** (kept until today or before, in the server's time zone, `TZ`) and
  **Hidden**; each is chosen, left out or neither, as any value. **Hidden** stands left out by
  default, so the row reads **All but the hidden ones**: hidden documents are missing from the list,
  the search, the counts and the sums until you choose **Hidden** (only them) or let it go (**hidden
  ones too**).
- **Conditions** are those of the [rules](rules.md#conditions) on what no row has:
  **Resubmission** and **Retain until** (kept for good **is set** and **is after** every date,
  never **is before** one), a field, a fact, a relation, the channel, the mail or the folder a
  document came with, and a lens
  (**is in**, **is not in**). Groups combine them as in a rule. A condition applies once it is
  complete. There is no condition on the text: the search finds it. Conditions too long for a
  link, with hundreds of documents to relate to, are refused.
- The chosen filters stand as chips above the list; **Reset filters** clears them.
- Outside a lens, the browser keeps the filters and whether the sidebar is open. A link with
  filters, a search or a lens goes first. The values of conditions never stand in a link: it
  carries a reference that only you can open. For anyone else the filter says **Conditions not
  readable**, and new conditions replace them.

While words search, the values show no counts.

## Lenses

A lens is a view you keep: filters, words, sort and view under a name. **Lenses** stand at the
top of the sidebar, on a phone as chips, each with the number of its documents; **All documents**
is the list without one, and the [**Trash**](trash.md) follows it. More than five lenses scroll in
the sidebar on their own, the open one in view, so the filters stay close below. **New lens**
makes one from the current filters; it comes last. **Order lenses** (beside **New lens**, on a
phone the **Order** chip) puts them in the order you want: drag them or move them with the
arrows. Your lenses are yours alone. **New lens** also offers **From lekto-presets …** and
**Paste YAML …**, and **Export** in the head of **Edit lens** writes a lens as YAML
([Presets](master-data.md#presets)).

**Edit lens** sets the **Name**, the **Sort**, a **Deadline**, **Group by**, the **Layout** and up
to three **Fields on the card**, with a **Preview** of the card.

- **Deadline** is a date field: a document turns yellow 7 days before it and red once it has
  passed.
- **Group by** **Month**, **Due** (**Overdue**, **In the next 7 days**, **Later**,
  **No deadline**), **Document type** or **Contact**.
- Change the filters, words or sort of an open lens, and it offers **Save in “…”**,
  **Save as a new lens** or **Discard**.
- A lens keeps every filter, the status and the conditions too. Another lens can be a condition
  (**is in**, **is not in**); a lens with words cannot. A change to a lens is refused where a
  lens that contains it would then go too deep or hold too many conditions; the message names
  that lens.
- Amount and number fields on the card are added up: the head names the sum over all documents
  of the lens, each group title over the documents of the group shown, and the selection bar
  over the documents selected. Amounts in different currencies are added up
  apart (`2,931.40 € + 89.00 CHF`). While words search, the head shows no sum.

## Selection by link

A link `/ui/documents?ids=…` shows exactly the documents it names, by their short ids (the last
8 characters of an id) or whole ones, comma-separated, up to 100. An assistant hands over its
documents that way ([MCP](../connect/mcp.md)). The chip **Selection · …** stands first above the
list; removing it ends the selection. Filters narrow it further; words search all documents and
end it.

## Many documents at once

**Select** beside the sort switches to selecting: each card gets its box, and a tap selects it.
The bar above the list names how many are selected, with **Select this page**,
**Select all … hits**, **Select none** and **End selection mode**, and the actions:

| Action | What it does |
| --- | --- |
| **Tags** | adds and removes tags |
| **Contact** | sets the contact |
| **Type** | sets the document type; its fields are not read ([Another type for a finished document](deciding.md#another-type-for-a-finished-document)) |
| **More** › **Set topic …** | sets the topic |
| **More** › **Set field …** | sets the value of a field, or removes it when left empty; documents whose type lacks the field are skipped, and the dialog says beforehand for how many it fits (not with all hits of a word search); not a field computed from a template |
| **More** › **Move to a space …** | moves the documents, or hands them over to a user |
| **More** › **Merge …** | merges the documents into one ([Merging](#merging)) |
| **More** › **Confirm** | confirms what Lekto decided |
| **More** › **Resubmit …** | sets the day and note of a [resubmission](#resubmission-and-retention), replacing the one a document has |
| **More** › **Hide**, **Show again** | hides the documents or shows them again ([Resubmission and retention](#resubmission-and-retention)). All hits of a search or the filters go after asking with their number |
| **More** › **Process again …** | processes them again from the step chosen; from a step that asks the language model on, with more than 15 documents, it names the number of calls |
| **More** › **Move to trash** | puts them in the [trash](trash.md); **Undo** in the message brings them back. All hits of a search or the filters go after asking with their number, without **Undo** |

Each document is changed as by hand: with your rights, the rules that run on a change, and
training. What you may not edit is skipped, and **Details** names it with the reason. A document
that is so already stays untouched, and one being processed is skipped, unless it is deleted.
What you select while an action runs stays selected when it ends.
Selected one by one, up to 500 documents go at once; all hits of filters up to 10,000, of a search
with words up to 1,000. A search that counts **Hits: at least …** ([Search](search.md#the-hits))
offers no **Select all … hits**: narrow it first.

The inbox selects documents the same way to process them again
([Reviewing a document](inbox.md#reviewing-a-document)).

## The document view

The head shows the title, the lane and the file, with **Download** (**Download original**,
**Download archive PDF**), **Move**, **Resubmit** and **More actions**: **Repeat failed step**,
**Process again**, **Edit PDF**, **Upload a new version**, **Read with VLM**, **Hide** or
**Show again** ([Resubmission and retention](#resubmission-and-retention)) and **Move to trash**
([Trash](trash.md)).
**Show in stream** shows the stream of its contact. **Previous document** and **Next document**
go through the list or the inbox it was opened from. `J` and `K` do the same, `Esc` goes back
([Keyboard shortcuts](keyboard.md#a-document)).

### Document

On the left the **Pages** or the **Text**, on the right the **Details** or the **Facts**. The
pages show the archive, side by side as **1 page**, **2 pages** or an **Overview**; zoom with
Ctrl or ⌘ and the mouse wheel, by pinching, or with a double click. While Lekto still reads the
text, they show the file as it came in (**Preview until the archive PDF is ready**); the archive
then takes its place where you are reading. What the right side holds is marked on the pages: the
quote of a field, where a fact stands. On a phone one part shows at a time, chosen in a bar below
the head.

The details hold the contact, document type, topic, tags, date, title and fields. A field
computed from a template ([Template fields](../reference/templates.md#template-fields)) is
marked **computed** and cannot be changed; Lekto keeps it current. A click on it shows its
template, the values it read, and when and why Lekto last computed it.
With another document type Lekto reads its fields in the background
([Another type for a finished document](deciding.md#another-type-for-a-finished-document)).
**Review changes** shows **What this change does** before you **Save**: the rules that run and
who will see the document, also when that is no longer you. When the processing, a rule or another
person changes the document while you edit it, the fields you have not touched follow; one you
changed keeps your value and names the new one, **Changed meanwhile: …**. Below the fields, **Filing** shows where the document lies and who
sees it, who uploaded it, and whether a person decided the space; it is yellow at the top when
Lekto asks where the document belongs ([Spaces and rights](spaces.md#moving-and-handing-over)).

The tab **Facts** shows the document's facts in one card, each saying what it belongs to: it backs
the contact, belongs to another contact, or to no contact yet (who maintains the contacts attaches
it to one). The document's own numbers and those a person added follow, the IBANs of third parties
(in the bookings of a statement) folded away at the end. Below stand the persons the document names
and the codes on the pages ([How Lekto decides](deciding.md#facts-and-persons)).

### Properties

**Resubmission and retention** first ([Resubmission and retention](#resubmission-and-retention)),
then the life of the file: its **Milestones** (when it came in, with **Change when it came in**; when
it was archived and reviewed), the **Original** as it arrived, the **Archive** with its format,
size, fingerprint and the tools that made it, the **Versions** and the **Metadata of the file**.

### Processing

Every run and each step in it: [The processing log](processing.md#the-processing-log).

## Resubmission and retention

A resubmission is the day the editors of a document want to look at it again, with a note.
Only who edits the document sees it; a reader never does, and a change of it leaves the time
the document was last changed as it was. Today is the day in the server's time
zone (`TZ`, [Configuration](../reference/configuration.md#the-image)), whatever your browser's:
from it a resubmission is due and a retention date expired, and the quick picks and the first day
**Date …** may take count from it.

- **Resubmit** in the head of a document, in the menu of a row and for many documents under
  **More** asks **When**: **Tomorrow**, **In 1 week**, **In 1 month** or **Date …** (today or
  later), and a **Note** of up to 500 characters. It shows the day with its weekday and the time
  of the daily run of the rules.
- A resubmission does nothing by itself: a switched-on rule with the trigger
  **When a date is reached** on **Resubmission** says what happens on the day
  ([Rules](rules.md#when-a-rule-runs)), most often **Ask for a review** with the note as its
  reason. Without such a rule reaching the document, the dialog and the document say so, with
  **Create rule**: it opens the rule editor filled in for that, and saves nothing until you do.
- Under **Properties**, **Resubmission** shows the day, **due** from that day on, the note and who
  set it, with **Change** and **Remove**.
- In the inbox, while the resubmission is due, the review such a rule asked shows the clock and
  the day the resubmission was set, also once the rule is paused. **Confirm** ends it and
  the resubmission that is due; a later one stays. **Later**, only beside such a review, asks the
  day anew, with the note kept and changeable, ends only the reviews of the rules on the
  resubmission, and confirms nothing ([Inbox](inbox.md#a-review-by-a-rule)).

**Retain until** is the day a document is kept until. It comes from a period at its document
type, a type group or a tag ([Master data](master-data.md)), or you set it by hand.

- Under **Properties** it shows the day or **for good**, where it comes from, and **expired** once
  it is today or before. **Where from: the latest holds** lists every period that reaches the
  document, each with its day, and marks the one that **holds**: the latest day wins, **for good**
  above all.
- **Change** sets a **Date** or **For good** by hand; it holds over every period, a shorter one
  too. **Reset** counts it from the periods again.
- A document still being processed or waiting in the inbox shows **Once decided**: once it is
  done, its date comes from what holds then. Until then it keeps the date it has, also from a
  type, type group or tag deleted since, which it names **(deleted)**.
- Expiring does nothing by itself either: a rule with the trigger **When a date is reached** on
  **Retain until** hides the document or moves it to the [trash](trash.md) ([Rules](rules.md)).

A **hidden** document is missing from the list, the search, the lenses, the counts, the sums, the
overview, the stream and the inbox's **New** until you choose **Hidden** in the row **Status** of
the [filters](#filters). Opened by its link, it says **Hidden since …**, by whom or by which rule,
with **Show again** for its editors. A relation with a hidden document shows its icon dimmed,
marked **hidden**. Rules keep running on it. **Hide** and **Show again** stand in the document's
menu, in the menu of a row and for many documents under **More**.

## Versions

Lekto never overwrites an original: a document keeps every version of its file, each with who,
when and why. **Upload a new version** replaces the file; the document is processed again, what
you confirmed stays, and it waits in the inbox for a review. **Properties** › **Versions** lists
them all; the earlier ones can be downloaded. A file that is a version of a document counts as a
duplicate too, and deleting the document for good deletes all its versions. A mail takes no new
version, and no document does while it is processed.

## Editing the PDF

**Edit PDF** shows the pages as a stack. Select pages, then **Turn left** or **Turn right**,
**Move**, **Delete** or **Split off** them; or drag a page to where it belongs, and click the gap
between two pages to split there. **Add** › **File from this device …** or
**Document from Lekto …** puts more pages on the stack. Nothing is saved until **Apply**.

**Next** shows the parts: each becomes a **New version** of the document or a **New document**,
at most one of them a new version. A part has at most 1,000 pages, as Lekto reads no longer
document; one that is longer already can be edited as long as no part gets longer than it was.
**Apply** asks with **What this change does**: what each part becomes, how many pages are left
out, and what goes to the trash. Pages left out stay in the previous version. A document none of
whose parts becomes its new version goes to the [trash](trash.md) once the new ones exist. If the
document got another file meanwhile, such as a new version, Lekto changes nothing and says so: open
**Edit PDF** again.

Afterwards every part is processed again and waits in the inbox for a review, even when Lekto is
sure. What a person decided stays: contact, type, title, tags, confirmed fields, space and
relations; the review shows what was read anew. Pages are copied as they are; an image becomes a
PDF.

## Merging

Select documents in the list and **More** › **Merge …**, or in **Edit PDF** **Add** ›
**Document from Lekto …**. The stack holds the pages of all of them, each document with its
letter. One of them is the target (**New version of**): it keeps its data, and exactly one part
becomes its new version. The others go to the [trash](trash.md#merging-and-splitting), and no
original is lost: their versions become versions of the target, and their relations point to it.
Then the target is processed again and waits in the inbox, as after editing.

You edit every space involved, or you are an admin; no document may be being processed, and a
mail cannot be merged.

## The stream

**Stream** lays the documents out along their relations. A series, such as the monthly
statements of an account, runs on a track of its own, with the document it refers to at its
start and the one expected next at its end; documents that refer to the series branch off it,
and documents that refer only to each other form a chain. The rest stands under **Single**.

On a wide screen the months run from left to right, opened at the newest end; on a phone each
track runs from top to bottom, newest first. The stream shows the newest 500 documents of the
filters at most, **Status** among them, and folds tracks beyond 24 away (**… more tracks**).
A search with words shows a list.
