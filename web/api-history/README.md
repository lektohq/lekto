# The history of Lekto's API

The OpenAPI document of every released version of the REST API from 0.16 on, as that release
served it: `<API version>.json` (for example `0.16.json`). pylekto speaks every one of them, with
a variant of a model where a version changed it; this directory is where it reads them.

- `releases.json`: the Lekto release that first served each API version (`{"0.16": "0.20.0"}`).
- `breaks.json`: for each API version, the changes that break a client of the version before it,
  each with why (`{"0.17": {"field removed: Document.title": "…"}}`). During the beta a break is
  allowed at any time; the list makes sure it is a known one.

When the first change of the API after a release raises `API_VERSION`
(`backend/src/lekto/adapters/inbound/rest/version.py`), the API of that release goes here first:

```sh
git show v0.20.0:web/openapi.json > web/api-history/0.16.json   # the tag of the release
```

and `releases.json` gets `"0.16": "0.20.0"`. The test `tests/unit/test_api_history.py` compares
the API being worked on with the newest file here and fails until `breaks.json` names each break
under the new `API_VERSION`.
