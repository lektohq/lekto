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
they wait; signing out removes them. At most 50 files of 500 MB together wait there: a new share
takes what fits and says what it left out, and the oldest shares make room for it.

On iPhone, iPad and Mac the shortcut does the same from the share menu and from Finder:
[Shortcut](shortcut.md).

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

- **Sign-in** is a **Password** or goes through the provider ([OAuth 2.0](#sign-in-through-the-provider)).
  Many providers want an app password instead of the account's own, among them Gmail and iCloud.
- **Test connection** signs in and lists the folders; change the server, port, encryption, user
  or password and the result goes, so test again.
- Lekto fetches every few minutes, as the mailbox says, and **Fetch now** at once. It takes the
  mails since the mailbox was set up, from a day on (it begins in Lekto's time zone, `TZ`, not in
  the mail server's), all unread ones, or all of them, however old and also read ones; never a
  mail twice.
- The first mail rule of the mailbox that matches decides: what to **Take**
  (**Attachments and text**, attachments only, text only, or nothing), **For** whom and into
  which space, the type of the mail's text, and what happens to the mail on the server
  afterwards (**Mail afterwards**: mark as read, set a flag or a keyword, move it to a folder or
  to the trash). A mail no rule takes goes by the mailbox's fallback: nothing, or everything for
  one person. If that person is deactivated or deleted, the fallback becomes nothing and the
  mailbox says why. A rule stays with its mailbox: for another one, add a new rule.
- A mail no rule took waits for one: a rule activated later takes it at the next fetch. This
  holds for the latest 500 mails of a mailbox. While no rule is active and the fallback is
  nothing, Lekto therefore stops reading at 500 mails, says so at the mailbox, and reads on once
  a rule is active. So a new mailbox loses nothing while you write its first rule. One exception:
  a mailbox that takes the unread mails leaves out what you read elsewhere while it is stopped.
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

### Sign-in through the provider

Microsoft takes no password for mailboxes any more: Outlook.com and Microsoft 365 need this way.
Gmail works both ways; an [app password](https://support.google.com/accounts/answer/185833) is less
work. You register an app for Lekto at the provider once, enter its client ID and its secret at the
mailbox, and sign in at the provider in the browser. Lekto then renews the access itself.

Lekto needs `LEKTO_PUBLIC_URL` for it, with `https://`, so that the provider can send your browser
back; only the browser has to reach that address, not the provider.

1. Under **New mailbox**, choose Google, Microsoft or **Own provider (OAuth)** as
   **Sign-in**, and copy the **Redirect address**.
2. Register the app at the provider with that address (below).
3. Enter the mailbox's address as **User**, the **Client ID** and the **Client secret**, and save:
   the button leads on to the provider. Sign in there with an account that may read the mailbox.

The mailbox is fetched from then on and shows since when it is signed in. Until someone signed in,
it says **Not signed in yet** and fetches nothing.

#### Microsoft

For Outlook.com and Microsoft 365, in the
[Microsoft Entra admin center](https://entra.microsoft.com) under *App registrations*:

- *New registration*, with the account types your mailbox needs: personal accounts, those of your
  organisation, or both. Redirect URI: platform *Web*, with the address from Lekto.
- The *Application (client) ID* is the client ID. Under *Certificates & secrets* create a client
  secret and copy its value, not its ID.
- **Tenant** in Lekto: `common` for an app for any account, `consumers` for one for personal accounts
  only, the tenant's ID for one of your organisation only. An organisation may want an administrator
  to approve the app.
- Outlook.com has IMAP switched off at first: in its settings under *Mail › Forwarding and IMAP*.
- A shared mailbox: its address is the **User**, and you sign in with your own account.

#### Google

For Gmail and Google Workspace, in the
[Google Cloud console](https://console.cloud.google.com) under *Google Auth Platform*:

- Create a project and an OAuth client of the type *Web application*, with the address from Lekto
  as authorised redirect URI. Google takes only `https://` with a public domain ending there, no IP
  address and no name such as `lekto.lan`.
- The audience decides how long the access lasts: *Personal* is for the one account that creates
  the app, *Internal* for a Google Workspace. *External* in the status *Testing* ends every
  access after seven days.

#### Another provider

It needs its addresses for the sign-in and for tokens (`https://` only), the permissions Lekto
asks for (scopes), and the mail server, which must take `XOAUTH2`.

#### When the access ends

The provider withdraws it, for example after a new password or when it was not used for months. The
mailbox then says so, and whoever has **Intake** is notified as for every failing mailbox:
**Save and sign in again** leads to the provider. A client secret expires as well, at Microsoft after
24 months at the latest; entering the new one at the mailbox is enough.

Another server, user or client needs a new sign-in too: Lekto sends an access only where it was
given for.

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
