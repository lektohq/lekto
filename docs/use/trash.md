# Trash

Deleting a document puts it in the trash. It stays there with its files for `LEKTO_TRASH_DAYS`
days, 30 by default; then Lekto deletes it for good. Until then it can be restored as it was.

## What the trash does

- A document in the trash is out of the list, the search, the counts, the inbox and the
  expected documents; rules and webhooks leave it alone.
- Whoever may read it sees it in the trash, and whoever may edit it restores it
  ([Spaces and rights](spaces.md)).
- Only admins delete a document there for good before its time. There is no other way to delete
  a document for good.
- At `0` days the trash keeps a document for two hours
  ([Configuration](../reference/configuration.md#worker)).

## Putting a document in the trash

**Move to trash** in a document's **More actions** (key `#`) or in the bar of the selected
documents puts them there at once, without asking. The message "… lies in the trash." offers
**Trash**, which opens it, and **Undo**, which brings them back. Where some of the selected
documents could not be put there, the message says how many were skipped, **Undo** brings back
the others, and the bar keeps the **Details** of the skipped ones. All hits of a search or the
filters go after asking with their number, without **Undo**.

**Move to trash** is also in the menu of a row of the document list. A rule's step
**Move to trash** puts a document there too, for example once its retention date is reached
([Rules](rules.md), [Resubmission and retention](documents.md#resubmission-and-retention)).

An AI assistant puts a document in the trash and restores it with the person's token as well
([MCP](../connect/mcp.md)); deleting for good stays in the web UI.

## Opening the trash

**Trash** among the lenses of the document list, right after **All documents**, opens it, with
the number of documents there.

The trash lists each document with its space, why it lies there (deleted by someone, **By a rule**,
merged into another document, split into others), when it was put there and when it goes for good. It names
the documents it went into that you may read. Its title shows it. **Restore** brings one back. **Select** selects several, with **Restore** and, for
admins, **Delete for good**, which asks first; **Restore** works on the chosen documents you may
edit; the others are skipped, and **Details** in the message and in the bar names them with the
reason. Whoever may only read the documents there is not offered **Select**. With **Include all
users** admins see the trash of every user.

A document opened from the trash is read only. The banner above it says when it goes for good,
with **Restore** and, for admins, **Delete for good**. Its relations show it in other documents
with the icon dimmed, marked as in the trash. They stay as they are while it lies there, also
when Lekto looks for the relations of the other documents again, and come back with it.

## Merging and splitting

Merging puts the other documents in the trash ([Merging](documents.md#merging)), and so does
splitting a document none of whose parts became its new version
([Editing the PDF](documents.md#editing-the-pdf)).

- Restoring a merged document takes its versions back from the target, with their old numbers;
  the target keeps its pages and its current version. Where the target was merged on into a
  third document, the versions come back from that one.
- Restoring it so takes editing the document that holds the versions too; the refusal names that
  document only to whoever may read it.
- A target restored so leaves the versions of the documents merged into it where they lie; those
  documents name the one that holds them from then on.
- While the document that holds the versions lies in the trash for another reason, restore it
  first. When it goes for good, the documents merged into it go with it.
- A split document comes back beside its parts.

## A file that lies in the trash

A file that lies in the trash and comes in again, uploaded, by mail or from a folder, comes in
red, before any model reads it. The inbox offers:

- **Take in anyway**: Lekto processes the new document; the old one stays in the trash until its
  time.
- **Restore the old one**: the old one comes back, and the new one goes at once, for good.
- **Discard**: the new one goes at once, for good, with its origin and its details; Lekto asks
  first, because this cannot be undone.

[Uploading a new version](documents.md#versions) of the new document, or
[editing its PDF](documents.md#editing-the-pdf), takes it in as well.

Restoring a document is refused while its file lies in Lekto again: every file exists once.

## Spaces and users

A space cannot be deleted while documents of it lie in the trash. Deleting a user moves their
documents in the trash along with the others.
