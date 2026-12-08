# The history of Lekto's API

The OpenAPI document of every released version of the REST API from 0.16 on, as that release
served it: `<API version>.json` (for example `0.16.json`). pylekto speaks every one of them, with
a variant of a model where a version changed it; this directory is where it reads them.

- `releases.json`: the Lekto release that first served each API version (`{"0.16": "0.19.1"}`).
  When several releases served one API, it names the first; the file may come from a later one
  of them (the last, when `API_VERSION` is raised after it): its texts and examples may differ
  from the first's, its shape not.
- `breaks.json`: for each API version, the changes that break a client of the version before it,
  each with why (`{"0.17": {"field removed: Document.title": "…"}}`). During the beta a break is
  allowed at any time; the list makes sure it is a known one.

When the first change of the API after a release raises `API_VERSION`
(`backend/src/lekto/adapters/inbound/rest/version.py`), the API of that release goes here first,
named by the version it served (`info.version` of its `openapi.json`) and the release's tag; API
0.17, first served by a release 0.20.0, for example:

```sh
git show v0.20.0:web/openapi.json > web/api-history/0.17.json   # the tag of the release
```

and `releases.json` gets `"0.17": "0.20.0"`. The tests in `tests/unit/test_api_history.py` fail
while the history has a gap, while `API_VERSION` was raised past the newest file here without
keeping it, while a released API changed without raising `API_VERSION`, until `breaks.json`
names each break of the API being worked on against the newest file here, under the new
`API_VERSION`, while it names under a released version other breaks than there are between its
file and the one before, and while a file has another shape than `web/openapi.json` at the tag
of the release `releases.json` names for it.

Whether `API_VERSION` was raised since the last release, the last release's tag tells: the
highest tag `vX.Y.Z` (no pre-release). While its `web/openapi.json` names the current
`API_VERSION` (`info.version`), a test wants the API in that release's shape: the first change
after a release fails until it raises `API_VERSION`, also before the released API is kept here.
The tests that read a tag do so with git; the CI checks out every tag, a clone without them
skips them (`git fetch --tags` brings them).
