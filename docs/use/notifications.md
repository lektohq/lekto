# Notifications

Lekto tells you on your phone or computer when documents wait for you: as a notification of the
browser, or of the web UI installed as an app.

## Switching them on

Under **Settings › Notifications**, **Switch notifications on** for **This device** and allow
them when the browser asks; **Send a test** shows how one looks. Every device you switched on
stands under **Devices**, with when it last got one; **Remove** takes it off. Signing out takes
off the device of that browser too: after signing in again, switch them on again.

- Notifications need the web UI behind HTTPS
  ([The web UI as an app](../start/reverse-proxy.md#the-web-ui-as-an-app)) and a key on the
  server ([Network](../run/network.md#notifications)). Without it the page says
  **Notifications are not set up on this server.**
- On iPhone and iPad (iOS 16.4 or later) only the app on the Home Screen gets them: in Safari,
  tap "Share", choose "Add to Home Screen", open Lekto there, sign in and switch them on.
- If the browser blocks them for Lekto, the page says where to allow them again.

## When

Under **When** you choose what you are notified about; everything is on until you switch it off.

| Notification | For | When |
| --- | --- | --- |
| **Documents wait for you** | the editors of the space | a document comes to wait in your inbox, yellow, red, or put up for review by a rule: how many wait, how many are new since the last notification, up to three titles |
| **A rule notifies you** | the persons the rule names, or the editors of the space | a rule with **Notify** holds for a document: one document with the rule's title and text, several of the same rule as the rule's name with how many and the titles of the three newest ([Rules](rules.md#notifications)) |
| **A webhook was paused** | its owner | Lekto paused one of your webhooks because it failed too often ([Webhooks](../connect/webhooks.md)) |
| **A mailbox reports an error** | admins, and who has the role right **Intake** | Lekto cannot fetch the mails of a mailbox; once, until it works again |
| **A folder reports an error** | admins, and who has the role right **Intake** | Lekto cannot read an intake folder, once until it works again; could not take one of its files; or could not delete or move one, once for that file |
| **A job gave up** | admins, and who has the role right **System** | a job failed after its last attempt; **System › Jobs** shows which ([The system page](system.md#jobs)) |
| **Someone proposes a name for master data** | admins, and who may create its kind | someone who may not create a contact, document type or document tag proposed its name: the name, who proposed it and for how many documents; again only once the proposal was decided and proposed anew ([Proposals](master-data.md#proposals)) |

Lekto waits a minute of quiet after what caused a notification, then sends one for all of it,
for a rule one for each rule. A document that no longer waits by then causes none, and the
documents of a migration cause none at all. A rule's notification you switched off within that
minute is dropped, not sent when you switch it on again. Tapping a notification opens the document, the
inbox, the list of a rule's documents, or **Master data › Proposals**, and the number on the app's icon is the count of your
inbox.

A notification may show on a locked screen: under **Locked screen**, switch off
**Show the documents' titles**, and it names only how many; a rule's notification then names
neither the rule nor its words, and one of a proposal its kind only, neither the name nor who
proposed it.
