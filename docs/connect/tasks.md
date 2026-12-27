# Tasks and model calls

Some requests through a [webhook](webhooks.md) expect an answer: a rule that asks, and a model
call that answers in place of the language model. Lekto sends such a request as a task. The
document's step waits for the answer without holding a worker; the web UI shows it as running
externally, with the time left.

## A task

A task's request goes like any other request of its webhook, with its body, headers and
signature, and carries four headers more:

| Header | Meaning |
| --- | --- |
| `lekto-task-id` | the task's id |
| `lekto-callback` | where to answer |
| `lekto-task-token` | a token for the answer, good once |
| `lekto-deadline` | until when the answer is taken |

Thin and full bodies hold the same as `task` (`id`, `callback`, `token`, `deadline`); a template
sees `task.*`. Lekto needs `LEKTO_PUBLIC_URL` to send tasks, so that the receiver knows where to
answer.

While the receiver is out of reach, the request is repeated until the deadline. A refused request,
or a template that makes no JSON, ends the task at once. A webhook takes at most
**Tasks at a time** tasks at once (4; 1 to 64); more wait in Lekto, and their time to answer
starts when they are sent. A webhook that takes tasks is never switched off for failing.

## The answer

The receiver may answer at once (any `2xx`) and send the result later:

```http
POST <lekto-callback>
Authorization: Bearer <lekto-task-token>
Content-Type: application/json

{"status": "ok", "answer": {...}, "producer": "my-service 1.2"}
```

`answer` is any JSON and required with `ok`; `producer` is optional, one line, and goes into the
processing log. A receiver that cannot answer sends `{"status": "error", "reason": "..."}` with
a `reason` text and no `answer`.

| Answer | Meaning |
| --- | --- |
| `204` | taken |
| `422` | not a valid envelope; the answer says why. Counts as no answer, the token is used up |
| `413` | larger than 1 MB; counts as no answer |
| `409` | answered already, or the document was processed again or deleted meanwhile |
| `401` | unknown task or token, or the deadline has passed |

The token goes in the header, never in the address. An `error` counts as no answer, and uses the
token up too. Deleting a webhook fails the tasks waiting to be sent through it; those already
sent run to their deadline.

## Rules that ask

A rule's step **Ask a webhook** sends a task (`rule.ask`) through a webhook of whoever saves the
rule and waits for the answer. The steps after it see the answer as `steps.<name>`, in conditions
and templates (`{{ steps.accounting.receipt }}`); a full body carries what the steps before
brought as `steps`. If no answer comes in time, the step's **Without an answer** decides: the
document turns red, waits for a person, or the rule goes on without the answer.

A JSON number with decimals is exact up to 15 digits: send a longer one as text (`"84.20"`), which
a condition compares digit for digit.

A rule that asks runs on arrival only and needs `LEKTO_PUBLIC_URL`.

## Model calls

An admin can let a webhook answer one of Lekto's two requests to the language model, for every
document, in place of the model of `LEKTO_LLM_*`:

- **Model call: proposal** (`external.propose`): contact, document type, topic, tags, date,
  title, space and fields, and the facts: the numbers and references the document shows, and
  whose its IBANs are.
- **Model call: fields** (`external.extract`): the fields the proposal did not give, when the
  document turned out to have another type or there was no proposal.

**Time to answer (minutes)** is the deadline, 5 minutes by default and a day at most. At most
one webhook answers each request; a webhook switched off or deleted, or whose owner is no admin
any more, answers no more, and the language model takes over again.

The request's body is always the context, whatever the webhook's **Body**: `contract`
(`propose-ext-1` or `extract-ext-1`), `task` (`id`, `kind`, `document_id`, `run`, `deadline`,
`callback`, `token`), `document` (file name, type, pages, the day it came in, counted in the time
zone of `TZ`, the whole text, and links to `content.json`, the words with their boxes, and the
page images), the master data the model would see, and `answer_schema`, the JSON Schema of the answer with Lekto's rules for the
model as descriptions. The links are signed and hold until the deadline. The OpenAPI document
describes both contracts under `webhooks`.

A field's `form` says how its value is written. In a proposal every value is text, a period by its
first and last day (`2026-08-28/2026-09-27`); one given in words is only suggested.

Lekto checks the answer as it checks the model's: an answer that does not fit the schema is
`422` and the document turns red; quotes must stand in the text, and a contact is green only with
a second signal or hard evidence. An `error`, an unfit answer or none by the deadline make the
document red; there is no second attempt. The processing log shows the context and the answer
where it otherwise shows the prompt. Documents taken over by a migration send no task.

An example consumer that answers both with a model on Ollama, Python with the standard library
alone, is in
[`examples/model-calls`](https://github.com/lektohq/lekto/tree/main/examples/model-calls).
