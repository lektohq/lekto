# Inbox

The inbox holds what waits for you: the documents of the spaces you edit that are being
processed, that Lekto asks you about, or that are new to you. A space you only read never fills
your inbox. Nothing leaves with time: a document leaves when a person confirms it or when you
have seen it.

## Tabs

| Tab | Holds |
| --- | --- |
| **All** | everything open |
| **New** | green documents you have not opened yet |
| **Review** | yellow documents, where Lekto is unsure about something, and documents a rule put up for review |
| **Action needed** | red documents: a step failed, or something is missing |
| **Processing** | documents being processed |
| **Done** | what left your inbox in the last 14 days, and how: confirmed by whom, or seen by whom |

The badge in the navigation counts what is open, in the colour of the worst lane.

`1` to `6` switch the tabs, `J` and `K` move through the list and `M` marks a new document as
seen ([Keyboard shortcuts](keyboard.md#lists)).

## Reviewing a document

A yellow or red document opens with **Some entries need your review** and the number of details
to check, grouped by what they are about: **Check the contact**, **Check the document type**,
**Check the fields** and so on. Hover a field, or tap its page on a phone, to see where Lekto
read it in the document; **Quoted** shows the words it rests on.

Take a suggestion (**Take …**), choose another value or enter one, then **Confirm**. Lekto
continues the processing from there up to filing, with the rules. A field Lekto could not decide
stays open until you do: **These fields still need a decision: …** names them. With **Then open
the next document**, the next document of the inbox opens after confirming.

If you change the document type, Lekto first reads the fields of the new type from the document.
Fields only the old type has go; a value you entered yourself for a field of the new type stays and
needs no second confirmation. Of a document taken over from another system Lekto reads no fields:
enter those of the new type yourself.

A contact or document type Lekto does not know yet stands among the suggestions as new. Who may
create it gets **Create “…” …**, which opens its dialog with the name filled in and takes what it
creates into the field; who may not gets **Propose “…” …**
([Proposals](master-data.md#proposals)).

A red document whose step failed can also be run again: **Repeat failed step** or **Process
again** ([How a document is processed](processing.md#when-a-step-fails)). A page read poorly
suggests **Read with VLM**.

Many at once: **Select** beside the tabs, under **Review** and **Action needed**, lets you tap
documents, with **Select the loaded ones** or **Select all … under “Review”** for all of them.
**Process again …** in the bar then runs the step you choose and those after it, as in the list of
documents ([Many documents at once](documents.md#many-documents-at-once)). It helps after a
change, such as another language model or the first confirmed documents: where Lekto is sure this
time, the document turns green and leaves **Review**. A red document whose failed step lies before
the one you chose is skipped, and **Details** names it.

What you confirm teaches Lekto: the classifier learns from confirmed documents, and the similar
documents of later ones are confirmed ones ([How Lekto decides](deciding.md)).

## A review by a rule

A rule with **Ask for a review** that acts after a change or on a date, or that is applied to
documents already there, puts a document up for review without making it yellow
([Rules](rules.md#when-rules-disagree)). The document stays green, and whoever only reads its
space keeps seeing it. Its editors find it under **Review**, in the group **Put up for review by a
rule**, with the reason of each rule that asked, and are notified as for a yellow document. The
document names each reason with its rule and since when. Seeing it does not end the review:
**Confirm** does, without anything to decide, for everyone, and processing does not run again. Confirming a yellow or red document ends a rule's review as well.

While the resubmission is due (from its day in the server's time zone, `TZ`), a review a rule on
the **Resubmission** asked shows the clock and the day the resubmission was set, also when that rule
has been switched off since or no longer reaches the document's space. **Confirm** ends the
resubmission with the review, and **Later** puts it off instead: a new day, the note kept and
changeable; it ends only the reviews of the rules on the resubmission and confirms nothing
([Resubmission and retention](documents.md#resubmission-and-retention)). **Later** stands only
beside such a review; without one, **Confirm** still ends a due resubmission.

## New and seen

A document is new when its processing ended green without a person deciding in it: the first
run, or a later one that changed its contact, type, topic, tags, date or fields. Opening it marks
it as seen, for you alone. **Mark as seen** and **Mark as new** change that by hand, **Mark all as
seen** for everything new. Reading a document through the API or an assistant marks nothing.

A document moved or handed over into a space is new there for the editors who could not read it
before; for the others, moving is no seeing.
