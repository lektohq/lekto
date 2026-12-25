# Relations and expected documents

Documents refer to each other: the correction to the original, the reminder to the invoice, the
invoice to the contract. Lekto finds these relations. From the documents that come at a steady
interval it also tells which one is due next.

## Relations

A relation has no kind of its own: the document types at both ends tell what it means. It
points from the newer document to the older one, by their document dates; one without a date
counts by the day it came in, in the time zone of `TZ`
([Configuration](../reference/configuration.md)).

The document view shows them beside the **Facts**, under **Relations**: what the document
**Refers to**, what it is **Referred to by**, and what is **Suggested**. Each relation tells
whether it was **set by a person** or **recognised by Lekto**, and why ("Lekto: Invoice number
12345").

- Lekto sets a relation it is sure of and suggests one it is not. **Accept** sets a
  suggestion; **Reject** drops it, and Lekto does not suggest it again.
- **Relate with a document …** sets a relation by hand; **Remove** takes one away, and both
  documents stay.
- Only who reads both documents sees a relation. Who edits the newer one and reads the older
  one sets, accepts and removes it. Lekto relates documents across spaces.
- A relation never makes a document yellow.
- Rules can look at the relations of a document ([Rules](rules.md)). An assistant over MCP
  reads them but sets none ([MCP](../connect/mcp.md)).

## How Lekto finds relations

The step **Find relations** looks both ways, from the new document to the others and back:

| What both show | For example |
| --- | --- |
| the same invoice or order number or file reference, at least four digits long; each document relates to the oldest | a reminder names "your invoice 12345", the invoice has the invoice number 12345; every letter of one claim refers to the first |
| the document of a type marked **Relation target** of the same contact in force on the document's date: the youngest up to it, of those that share a contract, customer, meter or personnel number or a licence plate where any does | the premium notice and the policy, the pay slip and the employment contract, from its date the amendment |
| the same contact and period: of the same type at another document date, or of another type | the correction of a pay slip for the same month; the pay slip and the time sheet of the month |
| the day of the letter it answers, as the date of a document of the same contact | "your letter of 01.06.2026" and the letter of that day |
| the same mail | the attachments of a mail and the mail itself |

- A document of the same contact is a relation; one without a contact, or several where only
  one fits, are suggestions. A document of another contact is none, unless the number is at
  least six characters long and only that one contact's documents carry it: then the first of
  them is a suggestion, as for a debt collector's letter and the invoice.
- Numbers that differ keep documents apart: two pay slips of the same month but with other
  personnel numbers belong to two people, and a contract with another contract number is not
  the one in force. A number of a third party, such as a payee's customer number in the
  bookings of a statement, keeps nothing apart and relates nothing.
- A relation target that comes later takes the documents from its date over: the pay slips
  from February refer to the amendment of February, those before to the contract. A shared
  number, or the only relation target of the contact, sets the relation; one of several without
  a shared number is a suggestion.
- Without a type marked **Relation target**, such a number relates no documents: it would
  relate every invoice of a contact to every other. Mark contracts, policies, employment
  contracts and the like ([Document types](master-data.md#document-types)).
- Lekto reads the fact's kind, not its name: which kinds join a matter, name a relation target
  or date another document is fixed for each kind (`GET /fact-kinds`).
- What a person decided stays. A suggestion becomes a relation once Lekto is sure of it, and a
  relation of Lekto's that nobody decided goes when Lekto no longer finds it, after the contact
  was corrected for example.

Lekto looks again when a person changes a document's contact, type, date, fields or facts, when
someone confirms it, and when rules change it. `lekto relate` looks again for every document
([Commands](../run/commands.md)).

## Series

A series is at least three documents of one contact and type, and of one contract or customer
number where they show one, whose document dates follow a steady interval: **weekly**,
**monthly**, **every two months**, **quarterly**, **half-yearly**, **yearly**, or
**every … days** up to 60 days.

- A few missed documents leave the series intact; a one-off between two dates is set aside.
- The spread is how far a document came off its date (**± … days**). One of more than a third
  of the interval makes no series.
- Two documents of one day, or of one period, count once: a correction and its original.

A series runs on a track of its own in the stream, from the document it refers to, such as the
contract, to the one expected next ([The stream](documents.md#the-stream)).

The document view shows, below the relations, the **Series** a document belongs to: its arrows
open the document before and after it in the Beam, and the newest says when the next is
expected, or that it is overdue or the series has ended.

## Expected

The **Overview** shows under **Expected** when the next document of each series is due:
**Overdue** and **Next 30 days**, and with **Show later and ended (…)** also **Later** and
**Ended**.

- The next document is expected one interval after the last, with the next period where the
  series carries one.
- It is overdue once its spread has passed, and the series has ended after two missed dates.
- Lekto works it out from the documents you read, each time; admins with **Include all users**
  see the series of everyone. Nothing is stored, and nothing is sent.
