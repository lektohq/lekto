# How a document is processed

Every document goes through the same steps when it comes in. Steps that do not need each other
run side by side, so text recognition and the page images, or the four signals, work at the same
time. The document view shows the progress ("Running: Text recognition · step 3 of 14"), and its
tab **Processing** what each step did; the details are for the editors of its space and admins.

## The steps

| Step | | What it does |
| --- | --- | --- |
| **Receive** | `receive` | takes the file in |
| **Separation** | `separate` | splits a scanned stack at its separator sheets, pages with a code of `LEKTO_PDF_SEPARATOR_CODES`: the first part stays the document, each further one becomes a new document |
| **Text recognition** | `ocr` | makes the archive, a PDF/A with a text layer to search and copy from |
| **Pages** | `pages` | renders the images of the pages and the preview |
| **Reading** | `parse` | reads the text as it is set on the pages: every line as printed, columns kept, so a label keeps its amount |
| **Language model** | `signal_llm` | asks the language model for contact, document type, topic, tags, date, title, space and fields |
| **Classifier** | `signal_classifier` | asks the model Lekto trained on the confirmed documents |
| **Similar documents** | `signal_neighbours` | looks at the confirmed documents most like this one |
| **Facts in the text** | `signal_facts` | finds the names, aliases and identifiers of contacts, the persons named, and the codes on the pages |
| **Judgement** | `judge` | decides contact, document type, topic, tags, date and space from the four signals |
| **Fields** | `fields` | reads the fields of the decided type and makes the title |
| **Find relations** | `relate` | finds the documents this one refers to, and those that refer to it |
| **Rules** | `apply_rules` | runs the rules of the space and the global ones |
| **Filing** | `file` | files the document: it turns green, or waits in the inbox |

How the signals and the judgement decide: [How Lekto decides](deciding.md).

A step that is unsure stops the document before filing: it turns yellow and waits in the inbox of
its space's editors. Confirming it there lets processing go on up to filing ([Inbox](inbox.md)).

## Text recognition

Lekto recognises the text with OCRmyPDF and Tesseract, in the languages of `LEKTO_OCR_LANGUAGES`,
and makes the archive from it; the original never changes.

- Pages that carry text of their own keep it. A PDF with the invisible text of another program (a
  scanner, an older archive) is read again, since that text may be poor. A PDF whose text cannot
  be read is recognised from the images of its pages. So is one with a font without a character
  map, unless a line in that font reads the same on the page: then its text is right and stays.
- Ligatures such as tt, ff and ffi keep all their letters. Where a PDF sets letters without
  saying which ones (Word, for one, writes some ligatures so), Lekto reads them with Tesseract
  from the image of their word. It takes them only if the rest of the word fits and they are as
  wide as the gap. Letters it cannot read stand as �, as do those left when three quarters of
  `LEKTO_PDF_TIMEOUT` are over; the log names both, with their pages.
- Pages are straightened and turned upright. An image without a plausible size is scaled to A4;
  every page of a TIFF is kept.
- A digitally signed PDF keeps its signature in the original; the archive has none, and the log
  says so.
- A file that cannot become PDF/A without changing its content is archived as a plain PDF, and
  the document waits yellow until an editor confirms it.
- A page that was read poorly turns the document yellow or red, with the advice to read it with
  the vision language model.

## Reading with the vision language model

**Read with VLM** in the document view has the vision language model read every page as an image
(editors and admins, with a model set up: [Language model](../start/language-model.md)). Its text
replaces the text recognition in the archive, and classification, fields and rules run again.
Lekto marks it **recommended** when text recognition found no text, when Lekto recognised nothing
in the text, or when a page was read poorly. With `LEKTO_VISION_READ`, the model also reads scans
without being asked.

## Codes

**Facts in the text** reads the codes on every page: QR, Data Matrix, Aztec, PDF417, Code 128 and
39, EAN and ITF. A GiroCode is read as a credit transfer, with payee, IBAN, BIC, amount and
purpose. Codes are read on the server; nothing is sent out.

## When a step fails

A step that fails is tried again, up to `LEKTO_PIPELINE_MAX_ATTEMPTS` times; after the last attempt
the document turns red. A damaged or encrypted file, a PDF too complex to render within
`LEKTO_PDF_TIMEOUT`, or a mail that cannot be set within `LEKTO_MAIL_RENDER_TIMEOUT` or
`LEKTO_WORKER_MAX_CHILD_MEMORY`, turns it red at once.

- **Repeat failed step** runs the failed steps again and goes on from there.
- **Process again** runs the document again from the step chosen under **Start at step**: what
  that step and every step after it made is discarded and made anew. A document the vision
  language model read asks whether to read it with the model again.

## The processing log

The tab **Processing** shows every run of the document and each step in it: its **State**, its
**Result**, the **Reason** and the **Duration**, and who decided where a person did. For the steps
that ask a model, editors and admins see what Lekto sent and what came back. The step **Fields**
also lists each time Lekto computed [template fields](../reference/templates.md#template-fields):
the values, why one is empty, and why it computed them; and each time it read the fields of
[another type](deciding.md#another-type-for-a-finished-document). The step **Rules** also lists
each time rules acted outside processing: after a change, who made it; on a date, the date each
rule reached; and whom a rule's notification went to or skipped because they may not read the
document. A notification on arrival waits for the filing: **Rules** says so, and the step
**Filing** names whom it went to or skipped. The tab **Properties** shows the files: the
**Original**, the **Archive**, every version with its pages, and the **Metadata of the file**.

## Deleting

Deleting a document puts it in the [trash](trash.md). When it goes for good, its files go too,
unless another document has the same file. Every file exists once in Lekto: uploading a file that
lies in Lekto already is refused, and one that lies in the trash comes in red
([A file that lies in the trash](trash.md#a-file-that-lies-in-the-trash)).
