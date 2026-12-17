# Language model

Lekto reads every document itself (OCR) and asks models what it is:

- a *language model* proposes the contact, the document type, the title, the date, the tags and
  the fields;
- an *embedding model* turns documents and queries into vectors: the search by meaning and the
  similar documents need them;
- a *vision language model*, if you set one up, reads pages as images where OCR read them
  poorly.

Each is reached through an OpenAI-compatible endpoint, local (Ollama) or in the cloud; the
language model and the vision language model also through Anthropic's API. Without a language
model every document waits in the inbox for a person; without an embedding model the search finds
words only.

## Ollama on the host

The Compose examples point at Ollama on the host and name two models in `.env`:

```sh
LEKTO_LLM_BASE_URL=http://host.docker.internal:11434/v1
LEKTO_LLM_MODEL=qwen3:8b
LEKTO_EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1
LEKTO_EMBEDDING_MODEL=snowflake-arctic-embed2
```

`compose.ollama.yml` runs Ollama beside Lekto instead; then both addresses are
`http://ollama:11434/v1`. The address ends with the version path `/v1`.

Start Ollama with `OLLAMA_CONTEXT_LENGTH=8192` or more (the extension does): Ollama takes no
context size over this API and cuts longer prompts silently. On a CPU a document takes minutes;
`LEKTO_LLM_TIMEOUT` is the time per request (the examples set 600 seconds).

## Another endpoint

A cloud endpoint takes its key in `LEKTO_LLM_API_KEY` and `LEKTO_EMBEDDING_API_KEY`. Some
providers need more:

- `LEKTO_LLM_RESPONSE_FORMAT=json_object` for one without JSON Schema;
- `LEKTO_LLM_TEMPERATURE=none` for a model that refuses a temperature.

Another embedding model needs the length of its vectors (`LEKTO_EMBEDDING_DIMENSIONS`) and the
prefixes its model card asks for (`LEKTO_EMBEDDING_QUERY_PREFIX`,
`LEKTO_EMBEDDING_DOCUMENT_PREFIX`). After changing the embedding model, rebuild the search
index: `lekto reindex` ([Commands](../run/commands.md)).

## Anthropic's API

The language model and the vision language model also speak Anthropic's Messages API, directly
or through a gateway that serves it:

```sh
LEKTO_LLM_TYPE=anthropic
LEKTO_LLM_BASE_URL=https://api.anthropic.com/v1
LEKTO_LLM_MODEL=claude-sonnet-5-5
LEKTO_LLM_API_KEY=your-api-key
```

The address ends with the version path `/v1`; Lekto adds `/messages` and sends the key as a
bearer token, which Anthropic and the gateways take. The embedding model stays OpenAI-compatible:
Anthropic has none.

Lekto marks the end of the document for Anthropic's cache, so that the calls about one document,
the proposal and the facts, read system prompt and document from it, for five minutes. Below a
minimum length Anthropic caches nothing, and says nothing about it: 512 tokens with the current
models, 1,024, 2,048 or 4,096 with older ones (4,096 with Claude Haiku 4.5, above most
documents). The processing log shows it: nothing written to the cache, nothing read from it.

`LEKTO_LLM_ANTHROPIC_EFFORT` sets how much the model thinks and writes, from `low` to `max`;
unset, the model's own default holds. Measured with Claude Sonnet 5.5 on Lekto's evaluation set,
`medium` kept the quality of the default, at about 5 % less cost, and `low` did not quite (one run
per level). That holds for this model and for the language model only; measure another with
`lekto evaluate`. Older models take no effort: Claude Haiku 4.5 answers every request that sets
it with "This model does not support the effort parameter."

`LEKTO_LLM_TEMPERATURE`, `LEKTO_LLM_SEED` and `LEKTO_LLM_RESPONSE_FORMAT` do not apply. Set,
Lekto warns of them at start and sends none of them; the schema of the answer goes as a message
after the task.

The vision language model takes `LEKTO_VISION_TYPE=anthropic` and `LEKTO_VISION_ANTHROPIC_EFFORT`
the same way. Its system prompt carries the mark: every further page reads it from the cache. No
level of effort is recommended for it, as the measurement found none to set.

## Page images

With `LEKTO_LLM_PAGE_IMAGES` the language model also gets images of a document's first pages
(`0`, the default, sends none). What only an image shows, a sender's logo or a checked box, then
helps. The model has to take images; should the endpoint refuse them, Lekto asks again without
them.

## Vision language model

A vision language model (`LEKTO_VISION_BASE_URL`, `LEKTO_VISION_MODEL`) reads a document's pages when a
person asks for it in the web UI (**Read with VLM**); every page goes there as an image. It has
to take images and give the box of each line in pixels. `LEKTO_VISION_READ` lets it read by itself:

| `LEKTO_VISION_READ` | The model reads |
| --- | --- |
| `request` (default) | only when a person asks |
| `fallback` | also the pages Tesseract read poorly or found no text on |
| `primary` | every scan and photo; Tesseract only checks it |

It never reads the text of a digital PDF, a mail or a migrated document by itself.

## What leaves the system

The language model gets the document's text, shortened to `LEKTO_LLM_MAX_TEXT` characters;
the names and descriptions of the document types, tags and fields; and the names of the contacts
the text names. With page images, the images of the first pages go too. The file itself, other
contacts and the users do not; of a person's profile, only the display name.

The embedding model gets sections of the text and the search queries; the vision language model
gets the page images it reads.

At start, Lekto warns of every model endpoint outside the local network, because document content
leaves the system there. Every entry of the processing log names the endpoint and the model that
answered, with its tokens: the input and, where the endpoint says, those read from its cache and
written to it; the output and those of thinking.
