# What the page images bring

`LEKTO_LLM_PAGE_IMAGES` sends the images of a document's first pages with its text to the
language model. This measures what that changes, as an ablation: the same documents in one
fresh instance per variant, without images and with them, and compares the model's proposals
with the manifest of `examples/documents` (`.knowledge/decisions/2026-12-04-vlm-read-and-page-images.md`,
decision 15). It costs what the calls cost, so it runs by hand, not in CI, with at most 15
documents per run.

Standard library only; it reuses `Api` and `master_data` of `examples/mcp-eval/seed.py`.

| File          | What it does                                                                                             |
| ------------- | -------------------------------------------------------------------------------------------------------- |
| `run.py`      | Uploads the chosen documents as a person does, waits for their processing, writes `results/<label>.json` |
| `report.py`   | Puts the variants side by side as Markdown: hits, refused images, tokens, time                           |
| `test_run.py` | The checks of both on made-up answers: `python -m unittest discover -s examples/page-images`             |

The default choice is the four documents whose hint only a picture shows (`pictured` in the
manifest: a sender only its logo names, a ticked box), and eleven across the quality stages
(eight of the eleven: none of `printout`, `scan-office` and `scanner-ocr`): whether the images
change what the text alone gets right, and what they cost.

## One instance per variant

Never point it at an instance with real documents. A container with SQLite per variant (from
the repository root; build the image from the branch to try), with the model in an env file of
its own so that no key lands in the shell's history:

```sh
docker build --target runtime -t lekto:local .
openssl rand -base64 32 > /tmp/lekto-images-key
cat > /tmp/lekto-images-llm.env <<'EOF'
LEKTO_LLM_BASE_URL=http://ollama:11434/v1
LEKTO_LLM_MODEL=...
LEKTO_LLM_API_KEY=...
EOF
for images in 0 2; do
  docker run -d --name lekto-images-$images -p 127.0.0.1:802$images:8000 \
    --env-file /tmp/lekto-images-llm.env -e LEKTO_LLM_PAGE_IMAGES=$images \
    -e LEKTO_SECRET_KEY_FILE=/run/secrets/key -v /tmp/lekto-images-key:/run/secrets/key:ro \
    -e LEKTO_ADMIN_USERNAME=admin -e LEKTO_ADMIN_PASSWORD=eval-only-password \
    -e LEKTO_COOKIE_SECURE=false -e LEKTO_PUBLIC_URL=http://localhost:802$images \
    -v lekto-images-$images:/data lekto:local
done
```

Sign in at each instance's `/ui` as `admin` and create an API token with scope `read_write`
(Konto, API-Tokens). Both use the same model; only the images differ. A variant that sends
the images to some calls only (the proposal, not the facts or the fields) needs an image of
its own built with that change.

## Run

```sh
cd examples/page-images
python run.py --url http://localhost:8020 --token lekto_... --label images-0
python run.py --url http://localhost:8022 --token lekto_... --label images-2
python report.py images-0 images-2
```

`run.py` creates the manifest's contacts, types and fields, but not the contacts only a logo
names: the model is to read those from the picture, not pick them from the list. It checks
the proposal of the last `signal_llm` run (contact, type, date, and for `pictured` the sender
or the ticked word in the title or the type), the fields as the checks read the proposal
(`GET /documents/{id}/review`: set, or suggested where unsure) and the facts the model read; a
contact counts without legal form and case, one name within the other, a date as `YYYY-MM-DD`
or as the document writes it, and where the manifest names no contact, type or date, naming
none is the hit. The facts call asks only for what the patterns do not find (an IBAN, a VAT
ID), so its hits stay below the manifest's facts in every variant: compare the variants, not
the share. The tokens and the time are those of the nodes that ask the model (`signal_llm`,
`fields`); the wall time counts in steps of 5 s. `--again` checks the documents of an instance
anew after a change of the checks, without uploading or asking the model. Remove the instances
with
`docker rm -f lekto-images-0 lekto-images-2 && docker volume rm lekto-images-0 lekto-images-2`.
