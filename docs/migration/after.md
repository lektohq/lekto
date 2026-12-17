# After the migration

## Running again

`run` can run again at any time, also long after the first: Paperless may stay in use while
Lekto is tried out. It takes over the documents that are new in Paperless and aligns the migrated
ones with Paperless and the plan. If Paperless got new users, correspondents, tags or the like,
`run` refuses until `plan` added them to the plan (what you wrote in it stays) and `prepare`
created what they need.

## Aligning

For every value of a migrated document, `run` compares three states: what the migration set last,
what Lekto has, and what the plan gives now. A value changes only where Lekto still has the
migration's; what a person or a rule changed since stays, and the report says so. Fields and tags
the migration never set stay as they are. The change confirms nothing and counts as no decision of
a person; Lekto's rules run. `check` shows what aligning would change, without changing it.

A document deleted in Lekto is reported; `run --reupload` uploads it again. A document
[hidden](../use/documents.md#resubmission-and-retention) in Lekto is not deleted: `check` and
`run` treat it like any other.

## Duplicates

Lekto keeps every file once. A Paperless document whose file lies in Lekto already, wherever, is
a duplicate: it stands for the Paperless document. The migration aligns it like its own only if it
is no other Paperless document's and lies in the planned space; otherwise it leaves it as it is
and says why. `check --download` finds the duplicates before the run.

## Reports

`plan`, `check`, `prepare` and `run` each write a report into `migration-reports`, as Markdown
(`.md`) and JSON (`.json`). They list every object and document with what became of it, or why
not.

## Errors and retries

Server errors (500, 502, 503, 504) and dropped connections of either side are repeated after 1, 3
and 10 seconds; "too many requests" (429) after the seconds the server names (at most 60, else
5). A document that still fails is marked failed in the state, and the next `run` tries it again.
So is a document Lekto did not finish processing within `--pipeline-timeout`.

## The state file

`migration-state.sqlite` maps every Paperless document to its Lekto document and records what
the migration set. An interrupted run continues where it stopped, and a second run creates
nothing twice. The plan and the state file belong to one Paperless and one Lekto: if Lekto is set
up anew, delete the state file, too. `check` without Lekto reads the state a run made; `plan`
keeps no state.
