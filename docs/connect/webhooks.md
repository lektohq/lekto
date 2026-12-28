# Webhooks

A webhook has Lekto send a `POST` to an address when something happens to a document: to n8n,
Home Assistant, Node-RED or any service. Create webhooks under **Webhooks** in the web UI or
with `POST /api/v1/webhooks`.

A webhook belongs to the user who created it and only hears of documents that user may read. The
right is checked when the event happens and again before every attempt; a user who lost access
in between gets nothing. A user has at most `LEKTO_WEBHOOK_MAX_PER_USER` (20) webhooks. Admins may
read, change, test and delete every webhook, and read its log.

## Events

A webhook chooses the events it hears of, or `*` for all, also those that come later.

| Event | When |
| --- | --- |
| `document.received` | a document came in |
| `document.node_started` | a step of its processing started |
| `document.node_deferred` | a step failed and waits to run again |
| `document.node_delegated` | a step waits for the answers to its [tasks](tasks.md) |
| `document.node_completed` | a step ended |
| `document.lane_changed` | its lane changed: green, yellow, red, or being processed |
| `document.review_required` | it waits in the inbox for a person: yellow, red, or green when a rule put it up for review; the green one only for who may edit it, not for who only reads it |
| `document.confirmed` | a person confirmed it in the inbox; out of a rule's review of a green one only for who may edit it |
| `document.date_reached` | one of its dates reached its day: the document date, its resubmission (only to who may edit it), its retention date, a date field, or the start or end of a period field; once a day at `LEKTO_RULE_DATE_TIME` (07:00), in the time zone of `TZ`, and once per document, date and day. The body says which (`date`: `document_date`, `resubmission`, `retention`, `field.<key>`, `field.<key>.start`, `field.<key>.end`) and `day`: today; the day of the run before, for a date set to it after that run; or, after days the run missed, each of those days the next time it runs |
| `document.filed` | it was filed; not while it is still being processed |
| `document.moved` | it lies in another space now |
| `document.updated` | it changed, also when a relation to another document was set, changed or removed; its resubmission only for who may edit it |
| `document.trashed` | it was put in the [trash](../use/trash.md); sent to whoever could read it then |
| `document.restored` | it came back out of the trash |
| `document.hidden` | it was hidden, by a person or a rule: out of lists, searches and counts unless asked for |
| `document.unhidden` | it is shown again |
| `document.deleted` | it was deleted for good: by an admin in the trash, or when its time in the trash was up; sent to whoever could read it then |

A webhook that only rules use needs no events ([Rules that send](#rules-that-send)).

## The request

`POST <url>` with `Content-Type: application/json`, `User-Agent: Lekto/<version>`, the
webhook's own headers and the signature. The body is what the webhook's **Body** chooses:

- **Thin** (`thin`, the default) names the event only; the receiver fetches the rest through the
  API with a token of its own:

  ```json
  {"id": "01999d5e-...", "type": "document.filed", "occurred_at": "2026-10-08T12:00:00Z",
   "document_id": "01999d5e-..."}
  ```

- **Full** (`full`) adds `document`, as it is when the request goes (`null` once it is deleted):
  `id`, `title`, `original_filename`, `contact`, `document_type`, `topic` and `space` (each
  `{id, name}` or `null`), `tags` (`[{id, name}]`), `document_date`, `added` (the day it came
  in, in the time zone of `TZ`), `lane`, `channel`, `pages`, `fields` (the fields with a value,
  by key; an amount as `{amount, currency}`) and `link`
  (`<LEKTO_PUBLIC_URL>/ui/documents/<id>`, `null` without `LEKTO_PUBLIC_URL`).
- **Template** (`template`) sends what its template makes: Liquid that has to give JSON, up to
  10,000 characters ([Templates](../reference/templates.md)). It sees what a rule's template
  sees (`title`, `contact`, `document_date`, `field.<key>` …), and `event` (`type`, `id`,
  `occurred_at`; for `document.date_reached` also `date` and `day`), `document_id`, `lane` and
  `link`. The filter `json` writes a value as JSON,
  `| default: nil` a missing one as `null`. A notification for Home Assistant:

  ```liquid
  {"title": {{ document_type | default: "Document" | json }},
   "message": {{ title | json }}, "amount": {{ field.amount.amount | default: nil | json }},
   "url": {{ link | json }}}
  ```

  The template is checked when it is saved and when the webhook is activated. A request whose
  template gives no JSON, or writes a missing value without a default, is not sent; the log says
  why. An update that drops a kind of fact pauses each webhook whose template writes it,
  and says why; it goes on again with a template that no longer writes it.

`id` is the event's id, the same in
every attempt: a receiver recognises events it has handled by it. Delivery is at least once and
not in order: sort by `occurred_at`.

**Send test** sends `type: "webhook.test"` with `document_id: null` at once, at most ten times a
minute.

## Headers of its own

A webhook may set up to 20 headers that go with every request, for example
`Authorization: Bearer <token>` for a receiver that checks a token instead of the signature; Home
Assistant and Node-RED do not check signatures by themselves. Lekto sets `Content-Type`,
`Content-Length`, `Host`, `Connection`, `Transfer-Encoding` and every header beginning with
`webhook-` or `lekto-` itself, so those are refused. A `User-Agent` of its own replaces Lekto's.
The values are stored encrypted and never shown again; the API shows the names.

## Signature

Lekto signs as [Standard Webhooks](https://www.standardwebhooks.com) does, so ready-made
libraries check it. A signed request has three headers:

- `webhook-id`, the event's id;
- `webhook-timestamp`, the Unix seconds of this attempt;
- `webhook-signature`, `v1,<base64>`: the HMAC-SHA256 of `<webhook-id>.<webhook-timestamp>.<body>`
  with the secret. The secret is `whsec_` and 32 bytes in Base64; the key is the decoded part
  after the prefix.

Right after the secret was renewed, the header holds two signatures separated by a space, one per
secret: accept the request if one matches. A receiver should:

1. read the raw body, not JSON serialised again;
2. compute the signature and compare it in constant time;
3. refuse a `webhook-timestamp` older than five minutes (every attempt has a fresh one);
4. skip event ids it has handled already.

```python
import base64, hashlib, hmac, time


def verify(secret: str, headers: dict[str, str], body: bytes) -> bool:
    if abs(time.time() - int(headers["webhook-timestamp"])) > 300:
        return False
    key = base64.b64decode(secret.removeprefix("whsec_"))
    content = f"{headers['webhook-id']}.{headers['webhook-timestamp']}.".encode() + body
    expected = base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()
    signatures = [part.split(",", 1)[1] for part in headers["webhook-signature"].split()]
    return any(hmac.compare_digest(expected, signature) for signature in signatures)
```

The same on the command line, for a body saved as `body.json` without changes:

```sh
KEY=$(printf %s "${SECRET#whsec_}" | base64 -d | od -An -vtx1 | tr -d ' \n')
{ printf '%s.%s.' "$WEBHOOK_ID" "$WEBHOOK_TIMESTAMP"; cat body.json; } \
  | openssl dgst -sha256 -mac HMAC -macopt hexkey:"$KEY" -binary | base64
# compare the output with the part after "v1," in webhook-signature
```

A webhook without **Sign requests**, or whose secret was removed, sends `webhook-id` and
`webhook-timestamp` only; renewing the secret makes it sign again.

## Secrets

Lekto makes the secret and shows it once: when the webhook is created and when its secret is
renewed; closed before you copied it, Lekto asks first. After renewing, the old secret signs beside
the new one for `LEKTO_WEBHOOK_SECRET_GRACE` (24 hours), so the receiver can switch without a gap;
the webhook's page says until when. Renewing again ends that at once. Removing the secret ends
signing at once.

Secrets and header values are encrypted with `LEKTO_SECRET_KEY`. If the key changes, they cannot
be read any more and deliveries give up: renew the secret and enter the header values anew.

## Answers and attempts

- Any `2xx` answer counts as delivered.
- No answer (out of reach, no answer within `LEKTO_WEBHOOK_TIMEOUT`, a certificate refused),
  `5xx`, `408`, `425` and `429` are tried again: up to `LEKTO_WEBHOOK_MAX_ATTEMPTS` attempts,
  the wait doubling from `LEKTO_WEBHOOK_RETRY_DELAY` up to an hour (30 s, 1, 2, 4, 8, 16, 32,
  60, 60 minutes: about three hours in all).
- `3xx` and every other `4xx` are final. Redirects are never followed: the signature would not
  hold for another address.
- After `LEKTO_WEBHOOK_DISABLE_AFTER` (20) deliveries given up in a row, Lekto switches the
  webhook off and says why; switching it on again starts the count anew.

The log of a webhook has a row per attempt: when, the event, the outcome (delivered, trying
again, given up, dropped because its user may no longer read the document), the HTTP status, how
long it took, the error and when the next attempt is due. The receiver's answer is not kept. Rows
go after `LEKTO_CLEANUP_RETENTION`.

## From a preset

**New webhook** offers **From lekto-presets …** and **Paste YAML …** beside **Create empty**
([Presets](../use/master-data.md#presets)). A webhook in a preset is a template: its events, its
body and the names of its headers, never a URL, a header value or a secret. The preview asks for
its **Target URL** and the values of its headers; Lekto makes the secret and shows it once after
**Apply** ([Secrets](#secrets)). **Export** on a webhook's page writes such a template.

## Rules that send

A rule's action **Send webhook** sends a request through a webhook of whoever saves the rule.
Its type is `rule.send`, its body names the rule (`rule`: `id`, `name`) and follows the webhook's
**Body**. On arrival it goes once the document is filed: a green one at once, a yellow one after
a person confirmed it, a red one never, and none twice. After a change, a move or applying a rule
to documents already there, it goes once that is stored. Deleting a webhook pauses the rules that
use it.

A rule can also ask a webhook and wait for the answer: [Tasks and model calls](tasks.md).

## Targets

A webhook sends over `http` or `https` to any host and port; `https` certificates are always
checked. Only the webhooks of admins and of users whose [role](../use/spaces.md#roles) gives
**Private webhook targets** reach addresses that are not public, unless
`LEKTO_WEBHOOK_PRIVATE_TARGETS=all` ([Network](../run/network.md#webhooks)).

The OpenAPI document describes every request Lekto sends under `webhooks`: the events,
`rule.send`, `rule.ask`, `external.propose` and `external.extract`.
