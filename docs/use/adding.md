# Adding documents

A document comes in through the web UI, the share menu of a phone or computer, a mailbox, or the
API. Wherever it comes from, it lands in the personal space of whoever brought it, and Lekto
processes it ([How a document is processed](processing.md)); the rules of the space file it on.

Lekto takes PDF, JPEG, PNG, TIFF and mails saved as `.eml`, each file up to
`LEKTO_API_MAX_UPLOAD_SIZE` (100 MiB). Every file exists once: a file that lies in Lekto already is a
**Duplicate**, and the upload names **The document already there**, or says that it lies in a
space you cannot see.

## Upload

**Upload** in the web UI takes files and whole folders: **Choose files**, or drop them onto the
page. The result names what was uploaded, the duplicates, and what was skipped (**Too large**,
**Hidden**, or not a PDF, an image or a mail).

## Share

Behind HTTPS, the web UI installs as an app (**Install the app**,
[Reverse proxy](../start/reverse-proxy.md#the-web-ui-as-an-app)). Installed on a phone, it stands
in the share menu: share a PDF or a photo from any app with Lekto. On iPhone, iPad and Mac the
shortcut does the same from the share menu and from Finder: [Shortcut](shortcut.md).

## Separator sheets

A scanned stack of several documents can come in as one file: put a separator sheet, a page with
a code of `LEKTO_PDF_SEPARATOR_CODES`, between them. **Separation** splits the stack there and drops
the sheets: the first part stays the document, each further part becomes a document of its own,
in the same space. A stack of separator sheets alone stays as it is and waits in the inbox.

## Mail

Lekto fetches mailboxes over IMAP and makes documents of their mails: an admin sets them up under
**System › Intake channels › Mail** with **New mailbox**, and decides what a mail brings in with
mail rules under **Rules › Mails**.

- Lekto fetches every few minutes, as the mailbox says, and **Fetch now** at once. It takes the
  mails since the mailbox was set up, from a day on, or the unread ones, and never a mail twice.
- The first mail rule of the mailbox that matches decides: what to **Take**
  (**Attachments and text**, attachments only, text only, or nothing), **For** whom and into
  which space, the type of the mail's text, and what happens to the mail on the server
  afterwards (**Mail afterwards**: mark as read, set a flag or a keyword, move it to a folder or
  to the trash). A mail no rule takes goes by the mailbox's fallback: nothing, or everything for
  one person.
- A rule's conditions look at the **Sender**, the **Recipient (To/Cc)**, the **Subject**, the
  **Folder**, the **Attachments**, the **Keywords**, the **Flag** and the **Importance**. Before
  you switch a rule on, Lekto shows what it would do with the mails it fetched last.
- The readable attachments become documents, then the mail itself as a PDF with its head
  (sender, recipients, date, subject, the attachments). A forwarded mail is unwrapped. The
  documents of one mail are related to each other, and each names where it came from: the
  mailbox, the rule, the sender and the subject.
- An attachment Lekto has already is related to the mail instead of uploaded twice.

The mail server's certificate, a server of your own and the time limits:
[Network](../run/network.md#mailboxes).

## Through the API

Scripts and services upload with `POST /api/v1/documents` and an API token, which can be limited
to uploading (**Upload only**): [REST API](../connect/rest-api.md#uploads).
