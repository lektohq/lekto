# The system page

**System** shows how Lekto is doing: whether its workers keep up, how much it files by itself,
what the classifier has learned and the state of the search index. Every user sees it; a
document shows there by its title only to those who may read it. Acting on it is for admins:
trying a job again, **Maintenance**, **Train now**, checking and rebuilding the search index, and
the tabs **Intake channels** and **Configuration**. Admins also see when a newer Lekto is out
([Updating](../run/updating.md)).

## Jobs

Workers do Lekto's work in jobs: every step of the processing, indexing, training, fetching
mails. The tab shows whether a worker takes jobs (**Worker active**, or
**No worker is taking jobs** when jobs are due and none has started for two minutes), the jobs
by state (**Running**, **Due**, **Planned**, **Failed**, **Done**), and the **Open**, **Failed**
or **Done** jobs, of one **Kind of job** or all, with how long they **Waited** and **Ran**. It
updates every 5 seconds.

- A job has failed once all its attempts are used up. An admin can **Try again**; for a failed
  step of the processing, the step runs again at its document and the processing goes on.
- Done and failed jobs stay for `LEKTO_CLEANUP_RETENTION`, then Lekto removes them.

**Maintenance** (admins) catches up on the documents already there with what Lekto does by
itself for new ones: **Find relations again**, **Render missing page images**,
**Read facts again** and **Fetch logos**. Each asks first, then queues one job per document (per
contact for the logos), never twice. The same as commands: [Commands](../run/commands.md).

## Automation

How much Lekto filed by itself, for a **Channel** (**Web**, **API**, **E-mail**, **Migration**;
all but the migration at first) and a **Period** (**30 days**, **12 months**, **All time**):

| Part | Shows |
| --- | --- |
| **After the first run** | the documents by the lane their first run stopped in: green, filed without asking; yellow, a person had to review; red, a step failed |
| **What became of them** | from that lane to today's: what people made of the yellow and red ones, and whether green ones turned yellow later |
| **By month** | the documents of each month by the lane of their first run: whether more gets through without a review over time |
| **Throughput time** | from receiving a document to the first stop of its first run, the wait for a worker included; beside it the working time, the steps alone |
| **Time per step** | how long each step of the first run took per document: where the time goes |
| **Hit rate in operation** | per field, what a person's first decision did with the value of the first run: **taken over**, **suggestion accepted**, **corrected** or **added (the automation had none)** |

Green documents nobody touched are not counted as hits: not contradicted, but not confirmed
either. **Decided** tells decisions in the web UI (**In Lekto**) from those through an API
token (**Via token**), such as an assistant's.

Admins also see **Holders against your decisions**: the identifiers they confirmed or rejected
at a contact, against what the confirmed documents of that contact show.

## Classifier

- The model in use: when it was trained, from how many examples, what it knows (contacts,
  document types, topics, tags, spaces and learned identifiers), and how well it did on the
  examples held back at training. Beside it the thresholds from which it is sure enough to
  suggest.
- **Next training**: how many confirmations are still needed until Lekto trains by itself.
  **Train now** (admins) does not wait.
- **Accuracy over the models**: for contact and document type, tested at every training.
- **Hit rate per signal**: for each field, how often each signal suggested what a person then
  decided.

How the classifier learns: [How Lekto decides](deciding.md#training).

## Search index

How many documents are **In the index** and **With meaning**, their sections with a vector, the
embedding model and the size of the index; **Still open**: the index jobs running and waiting,
and when they will be through; **Time of an indexing**, with and without embedding.

- **Check thoroughly** (admins) compares every document with the index and counts what is
  current, missing, outdated, embedded by another model or left over. It changes nothing.
- **Rebuild** (admins) builds a new index beside the active one and swaps it in. Meanwhile the
  search finds words only; with many documents it takes hours.

The search itself: [Search](search.md).

## Intake channels

Admins only: the mailboxes Lekto fetches documents from ([Adding documents](adding.md#mail)).

## Configuration

Admins only: every setting as Lekto reads it, to check a setup without a shell in the
container. Nothing can be changed here: the settings come from the environment and the
configuration file ([Configuration](../reference/configuration.md)).

- At the top: the configuration file, if there is one, and where the API and the worker run,
  with their versions. The worker reports its settings each time it starts; until it has,
  only the API's column shows.
- Each setting stands under its section, with its variable (`LEKTO_…`), which service reads it,
  its value and where the value comes from: **Environment**, **File** or **Default**. A secret
  shows only whether it is set and the file it was read from, never its value. The last column
  is the default.
- The column **Worker** says "as the API", or shows the worker's own value, marked
  **Different**. A notice above the list counts the differences. They usually mean that the
  two containers have different environments, or that the worker has not restarted since a
  change.
- **All**, **Set** and **Different** narrow the list: **Set** keeps what does not come from the
  default. The search finds a setting by its name, its variable or a value.

