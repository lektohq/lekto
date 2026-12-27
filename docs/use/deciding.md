# How Lekto decides

Lekto files a document green only when it is sure. Four signals propose, the judgement decides
from all of them, and a value that is not sure enough waits for a person, yellow, with what each
signal proposed. A person who confirms teaches Lekto for the next documents.

## The signals

| Signal | What it brings |
| --- | --- |
| **Language model** | reads the document and proposes the sender and the recipient, the document type, topic, tags, date, title, space, the fields and the facts, each value with the passage it quotes |
| **Classifier** | the model Lekto trained on the confirmed documents: contact, type, topic, tags and space, each with a probability |
| **Similar documents** | the confirmed documents most like this one that the uploader may read, and what they carry |
| **Facts in the text** | the names and aliases of contacts standing in the text, their identifiers (IBAN, customer and personnel numbers, mail domains), the codes on the pages, and the persons the document names |

A signal *names* a value when it is sure of it: the classifier from its threshold on, the similar
documents when at least two of them, and more than half, carry it. A signal that has nothing to
go on abstains; without a language model, a person classifies.

The tab **Processing** shows **What the signals propose** for every value: each candidate with
its sources, **selected** for the one taken, **contradicted** where a signal names another value,
and **not sure enough to count** for one below its threshold.

## The judgement

| Value | Green when | Otherwise |
| --- | --- | --- |
| Contact | hard evidence stands in the text (an identifier of the contact, or its name or alias) and a signal names it; or the name the model read matches the contact closely and the classifier or the similar documents name it | yellow with the candidates, best first; an unknown sender is proposed as a new contact |
| Document type | two signals name it, or only the language model and no other signal knows the type yet | yellow; a type Lekto lacks is proposed as new |
| Topic | the contact is green and enables the topic, and two signals or an identifier and a signal name it | suggested; a topic never makes a document yellow |
| Tags | as a type: two signals, or the model alone where nothing else knows the tag | suggested; tags never make a document yellow |
| Document date | a valid date that stands in the text, in the passage the model quotes | suggested |
| Space | as a type, among the spaces the uploader may file into | see below |

A signal that names another value than the one decided contradicts it: the document turns yellow
with every candidate. Without the model's proposal the judgement is unsure; it fails only when
nothing at all was recognised.

The space: a space that shows the document to no one new and keeps it with its uploader is taken.
One that would show it to more people, or hand it over to another user, is only suggested, and
the document turns yellow ([Spaces and rights](spaces.md#moving-and-handing-over)). The persons
the document names, by their name, numbers or birth date in their profile, back the suggestion;
nothing of a profile goes to the language model.

## Fields

The step **Fields** reads the fields of the decided document type and the global ones. Each value
needs a quote: the passage of the text it stands in, which must show the value itself. Without
such a quote, a value is only suggested, and so is a period the language model gave only in words
(`1. Halbjahr 2026`) instead of by its first and last day.

| Field | Passes when |
| --- | --- |
| required | its value is found and passes |
| optional | no value, or a value that passes |
| set by hand | never read from the document; a person or a rule sets it |
| amount, number | it stands in the text as written; the currency as shown, or `LEKTO_LOCALE_CURRENCY` |
| date | as the document date, and not the document date itself |
| period | as written (`September 2026`, `Q3 2026`, `28. August bis 27. September 2026` …) or its first and last day, with a year |
| text, link, choice, yes/no | the value or its quote stands in the text |

A value on a poorly read part of a page, or one the text recognition was unsure of, is only
suggested too: on a broken scan a number may be anything. In the review, hover a field to see the
places on the page it was read from.

### Another type for a finished document

Give a finished document another type, and Lekto reads the fields that come with it in the
background. The type stands at once, the values follow. An example: a contract turns out to be an
invoice. You change the type, and a little later the amount, the due date and the invoice number
are filled in.

- Only empty fields of the new type are read, those the old type had not. What you enter or empty
  meanwhile stays yours.
- Each value passes the checks above. If one does not, or a required field is not found, the
  document goes back to the inbox with that field open; the sure values stay. The rules then run
  once you confirm it, as after any review.
- Otherwise the document stays finished. The [change rules](rules.md) act on the values read, and a
  title made from the title pattern of the type is made anew; one set by hand or by a rule of
  yours stays.
- If the language model cannot be reached, Lekto tries again later. If it gives up, the fields
  stay empty, and the [processing log](processing.md#the-processing-log) says why.

The same happens when a type is created from a [proposal](master-data.md#proposals). Lekto reads
nothing without a language model, where a webhook answers for it, in a document taken over from
another system, and after the bulk action **Type**.

## The title

The title is the language model's, unless the document type has a title pattern: a template
from the document's values, such as `{{ contact }} {{ document_type }} {{ document_date }}`
([Templates](../reference/templates.md)). A rule that sets a title wins over the pattern.

## Facts and persons

What a document shows of its contacts are its facts: identifiers and numbers of a kind (a
customer number, an invoice number, an IBAN …), and the codes on its pages. The document view
shows them in its card **Facts**, each with what it belongs to and where it stands. Editors can add
a fact Lekto missed (its kind and value), correct its value, or reject it. The kinds are offered by
their names; an admin also sees the kinds that are a person's alone, below them.

The persons a document names are users whose display name, aliases, birth date or identifiers in
**Settings › Profile** stand in it ([Users and sign-in](../start/sign-in.md#profile)). They back
the suggestion of a space; what is private about a person shows only to that person and admins.

## Training

The classifier learns from the confirmed documents: those whose values a person confirmed or set.
Green documents nobody touched teach nothing. Lekto trains by itself once
`LEKTO_CLASSIFIER_MIN_EXAMPLES` documents are confirmed, and again after
`LEKTO_CLASSIFIER_RETRAIN_AFTER` more; **Train now** in **System › Classifier** does not wait
([The system page](system.md#classifier)).
Training also learns identifiers of contacts: one that stands on at least two confirmed documents,
all of the same contact.

The thresholds from which the classifier and the similar documents count can be measured on your
own documents: `lekto calibrate` ([Commands](../run/commands.md)).
