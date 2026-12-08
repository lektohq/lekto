"""The version of the REST API (`.knowledge/closed/api-version-fas.md`): its own,
apart from Lekto's release.

`MAJOR.MINOR`, raised once per release: the first change of the API after a release raises it,
a further one before the next release only sets `FINGERPRINT`. During the
beta MAJOR is 0 and a change of the API raises MINOR, whether it breaks a client or only adds:
a client takes any other MINOR as possibly breaking. From the first release
without beta the version starts at 1.0; then MAJOR rises with a change that breaks a client (a
pull request with the label `breaking-change`), MINOR with one that only adds. The path stays
`/api/v1` during the beta.
`FINGERPRINT` is the SHA-256 of the OpenAPI document without its texts and examples
(`tests/unit/test_api_version.py`): a test fails while the API changed and the version did not,
and one while the API differs from the last release's (its tag) under the same version.

Every released API from 0.16 on stays in `web/api-history`
(`.knowledge/decisions/2026-12-03-client-compatibility.md`); raising the version
keeps the released one there first, and a test names each break against it
(`tests/unit/test_api_history.py`).
"""

API_VERSION = "0.19"
FINGERPRINT = "9fe067948f0b8e9a4ea4a33fb82cf42fc12039e7c2d50a2ec8b041325d86fc62"
