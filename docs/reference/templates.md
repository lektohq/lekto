# Templates

Lekto writes some texts from the values of a document. These texts are templates in
[Liquid](https://shopify.github.io/liquid/):

- a document type's title pattern;
- the title a rule sets;
- the value of a field a rule sets, of any type (see [Setting a field](#setting-a-field));
- the value of a field Lekto computes (see [Template fields](#template-fields));
- the reason of a forced review;
- the body of a webhook with the body `template` (it has to make JSON; see
  [Webhook bodies](#webhook-bodies)).

The template editor writes them with you and shows the result on a document you choose.

```liquid
{{ contact }} – {{ document_type }} {{ document_date | date: '%Y-%m' }}
```

`{{ … }}` writes a value. `{% if … %}…{% endif %}` writes a part only under a condition.
`|` passes a value through a filter. Everything else is text as written, single braces
(`{contact}`) too.

The examples below were rendered with `LEKTO_LOCALE_CODE=de` and
`LEKTO_LOCALE_CURRENCY=EUR`.

## Values

A template sees the document as the rules leave it, and nothing else: no other documents (but a
template field's, see [Template fields](#template-fields)), no attributes of objects, no
`include` or `render`.

| Value | What it is | Written as |
| --- | --- | --- |
| `title` | the document's title | `Stromrechnung` |
| `filename` | the original's file name without extension | `scan_0042` |
| `original_filename` | the original's file name | `scan_0042.pdf` |
| `contact` | the contact's name | `Stadtwerke Musterstadt` |
| `document_type` | the type's name | `Rechnung` |
| `topic` | the topic's name, not its path | `Arbeit` |
| `document_date` | the document date | `2026-03-14` |
| `added` | the day the document arrived, in the time zone of `TZ` ([Configuration](configuration.md#the-image)) | `2026-03-16` |
| `tags` | the tags set on the document (not those above them), a list sorted by name | <code>{{ tags &#124; join: ', ' }}</code> → `Steuer, Wichtig` |
| `contact_groups` | the groups the contact is in, a list | as `tags` |
| `document_type_groups` | the groups the type is in, a list | as `tags` |
| `space` | the space's name; a personal space by its user's name | `Haushalt` |
| `uploaded_by` | who uploaded it, by display name (else username; no rights come with it) | `John Doe` |
| `channel` | how the document came: `web` (uploaded in the web UI), `api` (with an API token), `migration` (taken over from another system with its metadata), `mail` (fetched from a mailbox), `folder` (read from an intake folder) | `web` |
| `pages` | the number of pages | `2` |
| `resubmission`, `resubmission_note` | the day of the document's resubmission and its note, for its editors only: missing without one, in a webhook whose owner does not edit the document and in the preview of who only reads it; a [template field](#template-fields) cannot use them. A rule reads them as an editor does: if it writes them into a title, a field or a note, everyone who reads the document sees them there, as its author chose | `2027-01-15` |
| `retain_until` | the day the document is kept until; missing without one and when it is kept for good | `2036-12-31` |
| `hidden` | `true` while the document is hidden; missing otherwise | `true` |
| `field.<key>` | the value of a field, see below | |
| `trigger.date`, `trigger.day`, `trigger.reached` | in a rule by date ([Rules](../use/rules.md#when-a-rule-runs)): the date it counts from by name (a field's name, of a period field with `(start)` or `(end)`; `Document date`, `Received`, `Resubmission`, `Retain until`, in German with `LEKTO_LOCALE_CODE` `de`), that date, and the day reached; missing in other runs, and unknown in a rule without the trigger `date`. The template editor offers them once the rule has the trigger, with what the document you chose reaches, or says that it lacks the date | <code>{{ trigger.date }}: {{ trigger.day &#124; date: '%d.%m.%Y' }}</code> → `Cancellable by: 21.10.2026` |
| `steps.<name>` | in a rule's step: what a step before it that asks a webhook brought (its answer, JSON: objects with `.key`, lists with `.0`, …); missing without an answer | `{{ steps.accounting.beleg }}` → `B-4711` |

A list written without a filter runs its items together (`SteuerWichtig`); join it with
`| join: ', '`.

## Fields

`field.<key>` is the value of a field of the document. The key comes from the field's name:
lower case, umlauts as `ae`, `oe`, `ue` and `ß` as `ss`, other accents dropped, anything else
an underscore, and `f_` before a leading digit. So `LA_Brutto` is `la_brutto` and `Fällig am`
is `faellig_am`. The field management and the template editor show each field's key.

| Data type | `{{ field.x }}` writes | Parts |
| --- | --- | --- |
| Text, choice, link | the text as set | |
| Number | in the locale: `37,5` | |
| Amount | in the locale with its currency: `5.914,00 EUR` | `.amount` (`5914.00`), `.currency` (`EUR`) |
| Date | ISO 8601: `2026-03-14` | |
| Period | ISO 8601 by what it is: `2026-06` (a month), `2026-W38`, `2026-Q3`, `2026`, a day as `2026-09-15`, otherwise both ends as `2026-09-01/2026-09-14` | `.start`, `.end` (dates) |
| Yes or no | `true` or `false` | |

Renaming a field rewrites the templates that use it. A field that a template uses cannot be
deleted.

## Facts

The numbers and references a document shows (its facts: invoice number, customer number, file
reference, ...) are no fields, but a template sees them, so a rule can put
one into a field:

| Value | Writes |
| --- | --- |
| `facts.<kind>` | the first value of the kind as the text reads, as the text writes it: `{{ facts.invoice_number }}` |
| `facts.girocode.<part>` | the first GiroCode on the pages: `amount` (an amount), `iban`, `name`, `bic`, `purpose` |
| `fact_list` | every fact, each with `kind`, `value` (normalised, as Lekto compares it), `written` (as the text writes it) and `origin` (`person`, `model`, `pattern` or `code`): <code>{{ fact_list &#124; where: "kind", "iban" &#124; map: "value" &#124; join: ", " }}</code> |

The kinds are fixed in the code and English (`invoice_number`, `customer_number`,
`contract_number`, `letter_date`, ...); the template editor offers them with their names. A
fact a person rejected is missing, one they corrected gives their value as they wrote it; a
person's decision runs the change rules, so a field a rule fills from a fact follows it. A
person's numbers (tax ID, social security number, ..., and any a person marked as a person's)
are not among them. A value stands on one line, as written: a line break in it is a blank, a
soft hyphen is gone. Without the fact, writing it is a missing value: the action sets nothing
(noted, not yellow). Saving checks the paths: `facts.invoice_numbr` or `facts.tax_id` is an
unknown value.

## Filters

All of [Liquid's standard filters](https://shopify.github.io/liquid/filters/) work, among them:

| Template | Result |
| --- | --- |
| <code>{{ document_date &#124; date: '%Y-%m' }}</code> | `2026-03` |
| <code>{{ contact &#124; upcase }}</code> | `STADTWERKE MUSTERSTADT` |
| <code>{{ title &#124; truncate: 10 }}</code> | `Stromre...` |
| <code>{{ tags &#124; join: ', ' }}</code> | `Steuer, Wichtig` |
| <code>{{ field.nummer &#124; default: 'ohne Nummer' }}</code> | `ohne Nummer` where the field has no value |
| <code>{{ title &#124; replace: 'Rechnung', 'RE' }}</code> | `Strom-RE` for `Strom-Rechnung` |

Three more filters write in `LEKTO_LOCALE_CODE`:

| Filter | Template | Result |
| --- | --- | --- |
| `datetime` | <code>{{ document_date &#124; datetime: format: 'MMMM yyyy' }}</code> | `März 2026` |
| | <code>{{ document_date &#124; datetime: format: 'dd.MM.yyyy' }}</code> | `14.03.2026` |
| | <code>{{ field.zeitraum.start &#124; datetime: format: 'MMMM yyyy' }}</code> | `Juni 2026` |
| `decimal` | <code>{{ field.stunden &#124; decimal }}</code> | `37,5` |
| `currency` | <code>{{ field.la_brutto.amount &#124; currency }}</code> | `5.914,00 €` |

Two more reckon with dates, a date's value or a day written as `2026-03-14`:

| Filter | Template | Result |
| --- | --- | --- |
| `shift` | <code>{{ document_date &#124; shift: '14 days' }}</code> | `2026-03-28` |
| | <code>{{ document_date &#124; shift: '-3 months' }}</code> | `2025-12-14` |
| `end_of` | <code>{{ document_date &#124; end_of: 'quarter' }}</code> | `2026-03-31` |
| | <code>{{ document_date &#124; shift: '+10 years' &#124; end_of: 'year' }}</code> | `2036-12-31` |

`shift` takes a whole number and `days`, `weeks`, `months` or `years` (`1 day` too), before or
back with a sign. A month or a year later is the same day there, or the last day of the month
where it has fewer days (`2026-01-31` plus `1 month` is `2026-02-28`); the last day of a month
stays the last day (`2026-02-28` plus `1 month` is `2026-03-31`). `end_of` takes `month`,
`quarter` or `year`. Saving checks a written argument: `shift: '14 tage'` is refused.

The `datetime` format uses the
[Unicode date patterns](https://unicode.org/reports/tr35/tr35-dates.html#Date_Field_Symbol_Table):
`d` is the day, `MM` the month as a number, `MMMM` the month's name, `yyyy` the year, and
`QQQ` the quarter (`Q1`). `currency` always writes `LEKTO_LOCALE_CURRENCY`. For an amount in
another currency, write the amount itself (`{{ field.betrag }}`), which keeps its currency.

`json` writes a value as JSON, as the API writes it, for the body of a webhook: text in quotes
with what needs escaping escaped, a number as its exact decimal text (`"37.5"`), an amount as
`{"amount": "5914.00", "currency": "EUR"}`, a date as `"2026-03-14"`, a period as
`{"start": …, "end": …}`, yes/no as `true` or `false`, a list as a list.

## Missing values

A value the document does not have (no contact yet, an empty field) is left out. Writing it
anyway (`{{ field.nummer }}` without a number) sets nothing: the rule's action is skipped,
with the note "field.nummer has no value", and the title stays as it was. Two ways make a part
optional:

```liquid
{{ contact }}{% if field.rechnungsnummer %} – {{ field.rechnungsnummer }}{% endif %}
{{ contact }} {{ field.rechnungsnummer | default: 'ohne Nummer' }}
```

A value that is missing tests as false in `{% if %}`, and `default` takes its place. It stays
missing through every filter: `{{ field.brutto | times: 2 }}` without a gross sets nothing, and
`{{ field.brutto | times: 2 | default: 0 }}` writes `0`.

Comparing a missing value can set nothing too: `{% if field.stunden > 40 %}` without hours stops
the template with the note "field.stunden has no value". Ask for
the value first, then it is only compared where there is one:

```liquid
{% if field.stunden and field.stunden > 40 %}Überstunden{% endif %}
```

When a template is saved, Lekto checks it: Liquid syntax, known filters, and known values
(`unknown value field.brutto` if no field has that key). A `{{` or `{%` that is never closed is no
error but text: `Lohn {{ contact` writes just that. The preview shows it.

## Setting a field

A rule sets a field of any type with a template. What the template writes is read as the
field's type has it, the way Lekto reads a value a document shows:

1. First the forms templates write themselves: a number as its decimal text (`1234.5`, `.5`;
   `1.234` is one point two three four), a day in ISO 8601 (`2026-03-14`), a period as above
   (`2026-Q3`, `2026-W38`, `2026-09-01/2026-09-14`; `2026-Q5` is none), yes or no as `true` or
   `false`, an amount as a number with a currency code (ISO 4217) before or after it, or without
   one.
2. Otherwise as a person writes it: `2.111,68 €`, `3.650,00 EUR`, `14. März 2026`, `14.03.26`,
   `KW 38/2026`, `September 2026`, `28. August bis 27. September 2026`, `Q1 bis Q3 2026`,
   `ja`, `nein`. A number that reads two ways (`1.234`) counts as the language of
   `LEKTO_LOCALE_CODE` means it; an amount without a currency is in `LEKTO_LOCALE_CURRENCY`;
   a two-digit year is the reading nearest to the day the document came in, in the time zone
   of `TZ`. A span whose start has no year takes the year of its end, or the year before
   where it would start after it ends: `01.12.-31.01.2027` starts in 2026.

| Type | Template | The field gets |
| --- | --- | --- |
| Amount | `{{ field.la_brutto }}` | `5914.00 EUR` |
| Amount | `{{ steps.accounting.total }} {{ steps.accounting.currency }}` | `84.20 EUR` |
| Date | `{{ document_date }}` | `2026-03-14` |
| Number | <code>{{ field.stunden &#124; times: 2 }}</code> (37,5 hours) | `75.0` |
| Yes/no | `{% if tags contains 'Bezahlt' %}ja{% else %}nein{% endif %}` | yes |
| Choice | `{{ steps.crm.status }}` | `offen`, if it is one of the options |
| Period | `{{ field.leistungszeitraum }}` | `2026-06` |

What cannot be read sets nothing, like a missing value: the action is skipped with the note
"'later' cannot be read as a date", and the document does not wait for a person because of it.
A number or an amount is only the value, without words but a currency's: `7 Stück` is no
number, `Fällig in 14 Tagen` no amount (`{{ x | remove: ' Stück' }}` takes the word out). A
period without a year (`September`) is not read: a rule does not guess the year. A choice
must be one of the field's options as written; an option is a fixed value even where it holds
braces. Text without `{{` or `{%` writes itself and is
read when the rule is saved: `12,50 €` is a fixed amount, `zwölf` is refused. The template
editor shows what the field gets from the document you chose. In the rule builder a field
that is not text has a fixed value or a template; an amount, a period or yes/no given as JSON
over the API stays a fixed value.

## Template fields

A field whose value Lekto computes from its template (**From a template** in its editor,
`assignment` `template` over the API) gets what the template writes, read as in
[Setting a field](#setting-a-field).
Nothing else sets it: not a person, a rule, many documents at once, the API, MCP or the
migration. Its template sees the values above, without `steps`, `resubmission` and
`resubmission_note`: everyone who reads the document reads the field, and only its editors see a
resubmission. Of other documents it sees:

| Value | What it is |
| --- | --- |
| `series.previous` | the document before it in its series (same contact and type, and number where the documents show one), by document date |
| `related.<type>` | the newest document related to it of the type whose key is `<type>` |
| `related_list.<type>` | every related document of that type, the newest first, a list |

Each of these other documents has the values of the table above (`series.previous.field.betrag`,
`related.rechnung.document_date`), without its facts and its resubmission. `<type>` is the
type's key, made from its name as a field's key is: `Rechnung` is `rechnung`. Relations count
either way, only those set (not those Lekto suggests). Another document counts only where
everyone who reads this one may read it as well; otherwise it is missing, as if it were not
there. Renaming a type rewrites the templates; a type a template reads cannot be deleted.

| Field (type) | Template |
| --- | --- |
| Zahlbar bis (date) | <code>{{ document_date &#124; shift: '14 days' }}</code> |
| Kündbar bis (date) | <code>{{ field.laufzeit.end &#124; shift: '-3 months' &#124; end_of: 'month' }}</code> |
| Netto (amount) | <code>{{ field.brutto.amount &#124; divided_by: 1.19 &#124; round: 2 }}</code> |
| Änderung (amount) | <code>{{ field.abschlag.amount &#124; minus: series.previous.field.abschlag.amount }}</code> |
| Offen (amount) | `{{ related.rechnung.field.betrag }}` |
| Summe (number) | <code>{{ series.previous.field.summe &#124; default: 0 &#124; plus: field.betrag }}</code> |

Lekto computes it while processing a document, before its rules and again after them, so a rule
sees the value and what a rule changes counts. When a person changes the document, it is computed
before the change rules. Afterwards it follows by itself: whenever the document or a document it
reads changes (a value, the date, contact or type, a relation, the trash, the members of a space),
in the background, in the order of what they read. A value that changed sends
`document.updated`; no rule runs for it. Template fields may read each other; one that reads
itself, through other fields or related documents, is refused when saved, while
`series.previous` on its own field is no cycle (a running sum, as `Summe` above).

What misses a value, fails or writes what the field cannot read leaves the field empty. A
required template field computed empty while a document is processed keeps it in the inbox with
the missing value named; once it is through, it never waits for a template field again.

Switching a field to a template is refused while a rule sets it. Then a job computes it on every
document it applies to and replaces their values, by empty too; saving says before how many
documents have a value, and how many of them would change, become empty, or had their value from a
person. Switched back, the values stay as they are. Who maintains fields computes one anew with
**Recompute all**. Deleting a template field deletes its values; a field a template field reads
cannot be deleted. The step **Fields** of a document's processing log lists each computation, and
the field's tab **Values** the latest values ([Fields](../use/master-data.md#fields)).

## Examples

A pay slip, from its period and gross pay:

```liquid
Entgeltbescheinigung {{ field.leistungszeitraum.start | datetime: format: 'MMMM yyyy' }} – {{ field.la_brutto }}
```

→ `Entgeltbescheinigung Juni 2026 – 5.914,00 EUR`

An invoice, with contact, number and date, the number only where there is one:

```liquid
{{ contact }} Rechnung{% if field.rechnungsnummer %} {{ field.rechnungsnummer }}{% endif %} vom {{ document_date | datetime: format: 'dd.MM.yyyy' }}
```

→ `Stadtwerke Musterstadt Rechnung R-2026-0815 vom 14.03.2026`

A forced review's reason, naming the tags:

```liquid
Bitte prüfen: {{ document_type }} mit {{ tags | join: ', ' | default: 'keinen Tags' }}
```

→ `Bitte prüfen: Rechnung mit keinen Tags` where the document has no tags.

## Webhook bodies

A webhook with the body `template` sends what its template makes, which has to be JSON. Besides
the values above it sees:

| Value | Content |
| --- | --- |
| `event.type`, `event.id`, `event.occurred_at` | the event (`document.filed`, …, `rule.send` for a rule's request) |
| `document_id` | the document's ID |
| `lane` | `green`, `yellow` or `red`; missing while it is processed |
| `link` | the document in the web UI (`LEKTO_PUBLIC_URL/ui/documents/<id>`); missing without `LEKTO_PUBLIC_URL` |
| `rule.id`, `rule.name` | the rule that sends or asks; missing for an event |
| `task.id`, `task.callback`, `task.token`, `task.deadline` | a task's request (it expects an answer): where and with which token to answer, and by when; missing otherwise |
| `steps.<name>` | in a task of a rule's step: what the rule's steps before brought; missing otherwise |

Write every value with `json`, and a value that may be missing with `| default: nil | json`
(`null` then). A Home Assistant notification:

```liquid
{"title": {{ document_type | default: "Dokument" | json }},
 "message": {{ title | json }},
 "amount": {{ field.betrag.amount | default: nil | json }},
 "url": {{ link | default: nil | json }}}
```

→ `{"title": "Rechnung", "message": "Strom März", "amount": "120.50", "url": "https://…"}`

The template is rendered as written, whitespace kept. A request whose template does not make
JSON, or writes a missing value, is not sent; the webhook's log says why.

## Limits

- A loop stops after 1,000 turns.
- The output stops after 10,000 characters.
- So does the result of each filter: a text of more than 10,000 characters, a list of more than
  10,000 entries or a number of more than 10,000 digits stops the template, also where it is not
  written out (`size`, `contains`).
- A title is at most 500 characters, a webhook's body template 10,000.

`POST /api/v1/templates/preview` checks a template and renders it with a document the caller may
read. It also gives that document's values as a template writes them, which is what the template
editor shows. With `purpose: webhook` it checks a webhook's body template: with the values above,
as written, and whether it makes JSON. With `purpose: field` it checks a template field's: with
what the field sees of other documents. With a rule's trigger `date` it gives `trigger.*` as the
rule would for the document, counted in the zone of `TZ`; `undated` says that the document lacks
the date the trigger counts from. Without the trigger, or with a part of `trigger` other than
`date`, `day` and `reached`, `trigger` is an unknown value (`error`), as when the rule is saved.
For who only reads the document, its resubmission is missing, as it is for a document without
one: `resubmission`, `resubmission_note` and the `trigger` of a rule by the resubmission.
