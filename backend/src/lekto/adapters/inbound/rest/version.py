"""The version of the REST API (Tobi, 19.11.2026, `.knowledge/closed/api-version-fas.md`): its own,
apart from Lekto's release, so that a client knows whether it still fits.

`MAJOR.MINOR`. During the beta MAJOR is 0 and every change of the API raises MINOR, whether it
breaks a client or only adds (Tobi, 19.11.2026): a client takes any other MINOR as possibly
breaking. From the first release without beta the version starts at 1.0; then MAJOR rises with a
change that breaks a client (a pull request with the label `breaking-change`), MINOR with one
that only adds. The path stays `/api/v1` during the beta.
`FINGERPRINT` is the SHA-256 of the OpenAPI document without its texts and examples
(`tests/unit/test_api_version.py`): a test fails while the API changed and the version did not.
"""

API_VERSION = "0.13"
FINGERPRINT = "dcad3179f813bc189b4e4e992f29360e2fedf8c55249a6673710124ee13eb694"
