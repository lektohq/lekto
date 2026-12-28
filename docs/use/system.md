# The system page

**System** shows how Lekto is doing: whether its workers keep up, how much it files by itself, what
the classifier has learned and the state of the search index. Every user sees it; a document shows
there by its title only to those who may read it. Acting on it is for admins and the users whose
[role](spaces.md#roles) gives **System**: trying a job again and seeing why it failed,
**Maintenance**, **Train now**, checking and rebuilding the search index, and the tab
**Configuration**. The tab **Intake channels** is for who has **Intake**. Admins alone see when a
newer Lekto is out ([Updating](../run/updating.md)) and the holders against their decisions.

## Jobs

Workers do Lekto's work in jobs: every step of the processing, indexing, training, fetching
mails. The tab shows whether a worker takes jobs (**Worker active**, or
**No worker is taking jobs** when jobs are due and none has started for two minutes), the jobs
by state (**Running**, **Due**, **Planned**, **Failed**, **Done**), and the **Open**, **Failed**
or **Done** jobs, of one **Kind of job** or all, with how long they **Waited** and **Ran**. It
updates every 5 seconds.

- A job has failed once all its attempts are used up. Who has **System** sees why and can
  **Try again**; for a failed step of the processing, the step runs again at its document and the
  processing goes on.
- Done and failed jobs stay for `LEKTO_CLEANUP_RETENTION`, then Lekto removes them.

**Maintenance** (**System**) catches up on the documents already there with what Lekto does by
itself for new ones: **Read facts again**, **Find relations again**, **Render missing page
images** and **Fetch logos**. Each asks first, then queues one job per document (per
contact for the logos), never twice. The same as commands: [Commands](../run/commands.md).

## Automation

How much Lekto filed by itself, for a **Channel** (**Web**, **API**, **E-mail**, **Folder**, **Migration**;
all but the migration at first) and a **Period** (**30 days**, **12 months**, **All time**):

| Part | Shows |
| --- | --- |
| **After the first run** | the documents by the lane their first run stopped in: green, filed without asking; yellow, a person had to review; red, a step failed |
| **What became of them** | from that lane to today's: what people made of the yellow and red ones, and whether green ones turned yellow later |
| **By month** | the documents of each month by the lane of their first run: whether more gets through without a review over time; **As a table** below the chart has the numbers |
| **Throughput time** | from receiving a document to the first stop of its first run, the wait for a worker included; beside it the working time, the steps alone |
| **Time per step** | how long each step of the first run took per document: where the time goes |
| **Hit rate in operation** | per field, what a person's first decision did with the value of the first run: **taken over**, **suggestion accepted**, **corrected** or **added by hand** where Lekto read nothing |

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
  **Train now** (**System**) does not wait.
- **Accuracy over the models**: for contact and document type, tested at every training;
  **As a table** below the chart has the numbers.
- **Hit rate per signal**: for each field, how often each signal suggested what a person then
  decided.

How the classifier learns: [How Lekto decides](deciding.md#training).

## Search index

How many documents are **In the index** and **With meaning**, their sections with a vector, the
embedding model and the size of the index; **Still open**: the index jobs running and waiting,
and when they will be through; **Time of an indexing**, with and without embedding.

- **Check thoroughly** (**System**) compares every document with the index and counts what is
  current, missing, outdated, embedded by another model or left over. It changes nothing.
- **Rebuild** (**System**) builds a new index beside the active one and swaps it in. Meanwhile the
  search finds words only; with many documents it takes hours.

The search itself: [Search](search.md).

## Intake channels

For admins and who has **Intake**: the mailboxes and the folders Lekto takes documents from
([Mail](adding.md#mail), [Folder](adding.md#folder)).

## Configuration

For admins and who has **System**: every setting as Lekto reads it, to check a setup without a
shell in the container. Nothing can be changed here: the settings come from the environment and the
configuration file ([Configuration](../reference/configuration.md)).

- At the top: the configuration file, if there is one, and where the API and the worker run,
  with their versions. The worker reports its settings each time it starts; a report another
  version of Lekto made, in a form this one does not read, counts as none until the worker
  starts again.
- **Time zone**: the zone of `TZ` the worker counts days and times of day in, or
  **UTC · TZ not set**; where the API's is another, it follows in yellow, as a setting that
  differs. **Date reached**: when the rules that run on a date
  ([Rules](rules.md#when-a-rule-runs)) run next and last ran; until a worker has started, no
  run is queued.
- **Different in the worker** lists, side by side, the settings where the worker's value is not
  the API's. It shows only while there are any. They usually mean that the two containers have
  different environments, or that the worker has not restarted since a change. A secret that
  differs only by the file it is read from names the file of each service. The role, which
  each container has its own of, and the settings only the API reads are not compared.
- **Set**, the start, shows the settings that do not stand on their default, grouped by where
  they come from: the environment first, as it wins over the file, then the configuration file,
  each under a head with the coloured badge of its source. Beside a value stands its default,
  where it departs from one, after a badge **Default**. A secret shows `********` when
  it is set, and the file it was read from, never its value. In a URL, a user and password
  show as `***` (`https://***@proxy.example/v1`).
- **All** shows every setting under its section, with the service that reads it and where each
  value comes from, as a coloured badge: **Environment**, **File** or **Default**. A value on its
  default is greyed, so that what is set stands out; a setting whose default is empty and that
  nothing sets says **not set** and has no badge. The chips of the sections narrow the list to
  those chosen; a dot marks a section where the worker differs.
- A setting only the worker reads (the language model, OCR, …) shows the worker's value once
  the worker has reported, under **Set** and **All**; it counts as different only where the API
  sets it too. Until the worker reports, the API's value stands there.
- A setting is named as the configuration file nests it, with dots: `db.host`,
  `storage.s3.bucket`, `master_data.contact.logo_fetch_enabled`. As a variable, it is `LEKTO_`
  and its name in capitals, the dots as `_` (`LEKTO_STORAGE_S3_BUCKET`).
- The search finds a setting by its name, its variable (`LEKTO_…`) or a value, among all
  settings, also those on their default: while it holds text, the list shows its matches as
  **All** does; emptied, it shows the view chosen again.

