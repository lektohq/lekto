# Shortcut for iPhone, iPad and Mac

Safari cannot put a web app into the share menu. The shortcut "An Lekto senden" does it
instead: share a document from any app, and it uploads it to Lekto. On the Mac it also stands in
the share menu of every app and, in the Finder, under right-click › Quick Actions.

## Set it up

The operator names the shortcut's link in `LEKTO_UI_SHORTCUT_URL`
([Configuration](../reference/configuration.md); the Compose examples' `.env.example` carries
the current one). Without it, Lekto shows nothing of the
shortcut.

1. Open Lekto on the device (Safari, or the app on the Home Screen) and go to
   **Settings › API tokens**. On iPhone, iPad and Mac the card **Shortcut for iPhone, iPad and
   Mac** stands first.
2. Tap **Set up**. Lekto creates a token named "Shortcut · iPhone" (iPad, Mac) that may
   only upload documents, and shows it with Lekto's address. The token is shown only once.
3. Tap **Add to Shortcuts**. The Shortcuts app opens and asks two questions when you add
   the shortcut:
    - first the token: copy it in Lekto (**1 · Token, may only upload**) and paste it;
    - then the Lekto URL: copy it in Lekto (**2 · Lekto URL**) and paste it, without a `/` at the
      end.
4. Done. The card now says **Ready**.

Set up every device on its own, each with its own token: **Set up another device** creates the
next one.

## What it does

It takes PDFs, images and files (scans from the Files app, mails as `.eml`). A photo in HEIC, as the
iPhone takes them, it turns into a JPEG first, as HEIC is none of the
[file types](adding.md#file-types) Lekto takes. For every file, the
shortcut sends `POST <URL>/api/v1/documents` with the file in the form field `file` and the token
as `Authorization: Bearer`. Then:

- "An Lekto gesendet": the document is in Lekto; the shortcut opens it (in Safari: iOS opens
  links there, not in the app on the Home Screen, so you may have to sign in there).
- "Liegt schon in Lekto": the same file was uploaded before (`409`); it opens that document.
- An error: it shows Lekto's message, for example when the token was revoked.

Uploaded documents go into your personal space and through the inbox, like every upload.

## The token

A token of the preset **Upload only** (`upload`, [API tokens](../connect/api-tokens.md)) reaches
only `POST /api/v1/documents`. It reads nothing, not even what it uploaded; every other request
answers `403` (`upload_only_token`), and the MCP server refuses it. If a device is lost, revoke
its token in **Settings › API tokens**: the shortcut on that device stops working at once.

## Without the shortcut

- Send the document to a mailbox Lekto fetches (**System › Intake channels › Mail**).
- **Upload** in the inbox takes files, photos and the camera.
- On Android the installed app stands in the share menu itself; no shortcut needed.
