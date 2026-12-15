# Search

Search from the field at the top of the web UI or in the document list (**Search documents**).
Lekto looks for your words and for what they mean together, and shows the hits in the list, with
the same filters, lenses and actions ([Working with documents](documents.md)). Hidden documents
are left out unless the row **Status** of the filters asks for them; **Resubmission set** and
**Expired** narrow the hits as in the list
([Resubmission and retention](documents.md#resubmission-and-retention)).

## Words

The words are looked for in the text of a document, its title, contact, document type, tags and
topic, the groups of its contact and type, its fields, its facts and its file name.

- A number is found however it is written: `R20260815` finds "R-2026-0815". A person's own
  numbers, such as a tax ID, are not searched.
- Filler words ("the", "of", "for") decide nothing; a search of filler words alone finds nothing.
- If no document holds all the words, the most frequent words drop out first, so the rare word
  that matters stays.
- German words come with a list of synonyms: "Krankmeldung" also finds "AU".

The languages the words are split in: `LEKTO_SEARCH_LOCALES`
([Configuration](../reference/configuration.md)).

## Meaning

With an embedding model ([Language model](../start/language-model.md)), Lekto also finds the
documents that mean what you ask without holding the words: "car insurance" finds the policy of
your car. Words and meaning count together, weighed by `LEKTO_SEARCH_SEMANTIC_RATIO`.

- A search of a single word shows the documents that hold it first, then the similar ones
  (**Hits: about …, and similar ones by meaning**). Where no document holds the words, the list
  says **No hits for the words, similar ones by meaning**.
- The meaning always finds a nearest document. `LEKTO_SEARCH_MIN_MEANING_SCORE` leaves out what
  only the meaning found below a score; the right score depends on the model.
- A search waits `LEKTO_SEARCH_EMBED_TIMEOUT` for the meaning of its words, then it shows what
  the words find: **The search by meaning is taking longer right now …**. Once the meaning is
  ready, **Search again with meaning** brings it in; until then the list stays as it is.
- When the search found by words only, it says why above the hits: no embedding model, the
  meaning was not ready in time, or the model did not answer.

Without an embedding model the search finds words, and the web UI says nothing about meaning.

## The hits

- With words, the hits are sorted by **Relevance**. Another sort under **Sort** goes first, and
  relevance decides among equals.
- A click on a hit shows it in the **Beam**, with the places of the words marked
  (**Place … of …**); one the meaning found says
  **Found by its meaning: the words are not in its text.** A double click, or a long press on a
  phone, opens the document.
- The filters narrow the hits as they narrow the list ([Filters](documents.md#filters)); in a
  lens the field says **Search in “…” …** and searches the lens's documents. While words
  search, the filters show no counts.
- The words never stand in the address of the page: a link you pass on does not carry them, but
  going back in the browser brings them back.
- Paging reaches the first 1,000 hits.
- A filter the search index does not hold (a value left out, **Without contact** and the like,
  **Status**, **Conditions**) is checked against the first 10,000 hits of the words; the number
  of hits counts those it keeps, and so does the number of those that hold the words beside the
  similar ones. Where the words find more, it says **Hits: at least …**.

The search shows what the list shows: what you may read, and to the editors of a space its
documents in every lane, also while they are being processed.

## The search index

Meilisearch holds the index, beside Lekto ([Choose a setup](../start/setups.md#search)). It
follows the documents by itself: every change, and renaming a contact, type or tag, reaches it
in the background. When it cannot be reached, the search stops, but the list and its filters
work on without it.

The index holds nothing that is not in the database: it can be rebuilt at any time, under
**System › Search index › Rebuild** or with `lekto reindex` ([Commands](../run/commands.md)).
Rebuild it after changing the embedding model. What the index holds and what is still open:
[The system page](system.md#search-index).
