# Adding documents

A document comes in through the web UI, the share menu of a phone or computer, a mailbox, a
folder, or the API. Wherever it comes from, it lands in the personal space of whoever brought it, and Lekto
processes it ([How a document is processed](processing.md)); the rules of the space file it on.

Lekto takes files of the [types below](#file-types), each up to `LEKTO_API_MAX_UPLOAD_SIZE`
(100 MiB). Every file exists once: a file that lies in Lekto already is a **Duplicate**, and the
upload names **The document already there**, or says that it lies in a space you cannot see.

## File types

| File type | Media type |
| --- | --- |
| PDF | `application/pdf` |
| JPEG | `image/jpeg` |
| PNG | `image/png` |
| TIFF | `image/tiff` |
| Mail saved as `.eml` | `message/rfc822` |

Lekto recognises the type from the content, not from the file name.

## Upload

**Upload** in the web UI takes files and whole folders: **Choose files**, or drop them onto the
page. The result names what was uploaded, the duplicates, and what was skipped (**Too large**,
**Hidden**, or not a PDF, an image or a mail).

## Share

Behind HTTPS, the web UI installs as an app (**Install the app**,
[Reverse proxy](../start/reverse-proxy.md#the-web-ui-as-an-app)). Installed on a phone, it stands
in the share menu: share a PDF or a photo from any app with Lekto, then choose **Upload** or
**Discard**. Until then the files stay on the phone, for an hour at most, and the inbox says that
they wait; signing out removes them. On iPhone, iPad and Mac the shortcut does the same from the
share menu and from Finder: [Shortcut](shortcut.md).

## Separator sheets

A scanned stack of several documents can come in as one file: put a separator sheet, a page with
a code of `LEKTO_PDF_SEPARATOR_CODES`, between them. **Separation** splits the stack there and drops
the sheets: the first part stays the document, each further part becomes a document of its own,
in the same space. A stack of separator sheets alone stays as it is and waits in the inbox.

## Mail

Lekto fetches mailboxes over IMAP and makes documents of their mails: an admin, or a user whose
[role](spaces.md#roles) gives **Intake**, sets them up under **System › Intake channels › Mail**
with **New mailbox**, and decides what a mail brings in with mail rules under **Rules › Mails**.
Whoever has **Intake** decides where all mail goes, also to themselves, and a mailbox they test
or add reaches any server Lekto's network reaches: give the role only to people you trust.

- **Test connection** signs in and lists the folders; change the server, port, encryption, user
  or password and the result goes, so test again.
- Lekto fetches every few minutes, as the mailbox says, and **Fetch now** at once. It takes the
  mails since the mailbox was set up, from a day on (it begins in Lekto's time zone, `TZ`, not in
  the mail server's), or the unread ones, and never a mail twice.
- The first mail rule of the mailbox that matches decides: what to **Take**
  (**Attachments and text**, attachments only, text only, or nothing), **For** whom and into
  which space, the type of the mail's text, and what happens to the mail on the server
  afterwards (**Mail afterwards**: mark as read, set a flag or a keyword, move it to a folder or
  to the trash). A mail no rule takes goes by the mailbox's fallback: nothing, or everything for
  one person. If that person is deactivated or deleted, the fallback becomes nothing and the
  mailbox says why. A rule stays with its mailbox: for another one, add a new rule.
- A rule's conditions look at the **Sender**, the **Recipient (To/Cc)**, the **Subject**, the
  **Folder**, the **Attachments**, the **Keywords**, the **Flag** and the **Importance**. Before
  you switch a rule on, Lekto shows what it would do with the mails it fetched last.
- The readable attachments become documents, then the mail itself as a PDF with its head
  (sender, recipients, date, subject, the attachments). A forwarded mail is unwrapped. The
  documents of one mail are related to each other, and each names where it came from: the
  mailbox, the rule, the sender and the subject.
- An attachment Lekto has already is related to the mail instead of uploaded twice.
- Deleting a mailbox in Lekto deletes its rules and its log with it; the mails on the server and
  the documents made of them stay.

The mail server's certificate, a server of your own and the time limits:
[Network](../run/network.md#mailboxes).

## Folder

Lekto reads files from folders in the container and makes documents of them: an admin sets them
up under **System › Intake channels › Folders** with **New folder**, and decides what a file brings
in with folder rules under **Rules › Folders**. A user whose [role](spaces.md#roles) gives
**Intake** keeps them and their rules as well, for anyone, but not where a folder is and whether
Lekto deletes or moves a file it took, which an admin alone sets. A scanner that saves to a share,
or a folder another program fills, brings its files in so.

- The folder is a **Path in the container**, such as `/inbox`: mount it into the container
  ([The container](../run/container.md#intake-folders)). **Check folder** shows whether the
  path and its targets are there and whether Lekto may read and write in them; change the
  path or a target and the result goes, so check again.
- Lekto looks for new files every minute, or as often as the folder says, and **Read now** at
  once; with **Read subfolders too** it reads the folders below it as well. A file counts once it
  has stood still for two looks and at least 30 seconds, so a scan still being written is not
  taken half. Hidden and temporary files, such as `.*`, `~*`, `*.tmp` and `*.part`, do not count.
- It takes the same [file types](#file-types) as an upload; an `.eml` is read as a mail.
- The first folder rule of the folder that matches decides **For** whom and into which space. A
  rule's conditions look at the **Subfolder**, the **File name** and the **File type**. The
  subfolder and the file name can be compared with **matches the path pattern**: `*` stands for
  one folder or part of a name, `**` for any number of folders, `?` for one character, without
  case; `**/post` matches `post` and `2026/post`. A folder or name in a pattern holds at most
  four `*`; a pattern that takes too long, as a regular expression can, matches nothing. Before
  you switch a rule on, Lekto shows what it would do with the files it read last and those
  still waiting.
- A file no rule takes goes by the folder's fallback: nothing (it stays and is taken once a rule
  matches), or everything for one person. If that person is deactivated or deleted, the
  fallback becomes nothing and the folder says why. A rule stays with its folder: for another
  one, add a new rule.
- **Once taken**, Lekto deletes the file, or moves it to the **Target**, by default `done/`. A
  file Lekto cannot take goes to `failed/` and shows at the folder, with a notification. A
  relative target lies in the folder and is not read; an absolute one lies elsewhere in the
  container. A file Lekto has already counts as taken and goes the same way. A file Lekto
  cannot delete or move, in a folder mounted read-only for one, stays and is tried again at
  each run; the folder shows it, with one notification, not one at each run.
- The folder's page shows, for each file, what Lekto took in, by which rule, and where the file
  went. The documents name where they came from: the folder, the rule, the subfolder and the
  file name.
- Deleting a folder in Lekto deletes its rules and its log with it; the files in it and the
  documents made of them stay.

## Through the API

Scripts and services upload with `POST /api/v1/documents` and an API token, which can be limited
to uploading (**Upload only**): [REST API](../connect/rest-api.md#uploads).
