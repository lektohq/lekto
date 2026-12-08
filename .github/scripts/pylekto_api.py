"""Whether a release's migration client speaks the release's API (`.github/workflows/release.yml`).

    python3 .github/scripts/pylekto_api.py

pylekto X.Y.Z speaks Lekto's API X.Y and is released before the Lekto release whose API it
speaks, with Lekto's description of each API in its repository (`apis/<API>.json`, at its tag
`vX.Y.Z`). Prints a warning for GitHub Actions (`::warning::`) when the pylekto in
`migration/uv.lock` speaks another API than `API_VERSION`, when its description of the API has
another shape than this release's `web/openapi.json` (the fingerprint of
`backend/tests/api_shape.py`, as `FINGERPRINT`), or when that description cannot be read; the
release goes on.

Why it is built so: `.knowledge/architecture/lekto-reasons-ci-release.md`.
"""

import functools
import importlib.util
import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
VERSION_MODULE = ROOT / "backend/src/lekto/adapters/inbound/rest/version.py"
MIGRATION_LOCK = ROOT / "migration/uv.lock"
OPENAPI = ROOT / "web/openapi.json"
API_SHAPE = ROOT / "backend/tests/api_shape.py"
# pylekto's description of an API, at the tag of a pylekto release.
PYLEKTO_API = "https://raw.githubusercontent.com/lektohq/pylekto/v{pylekto}/apis/{api}.json"

_API_VERSION = re.compile(r'^API_VERSION = "(?P<version>[^"]+)"$', re.MULTILINE)


def api_version(module: str) -> str:
    """The `API_VERSION` of the REST adapter's `version.py`."""
    found = _API_VERSION.search(module)
    if found is None:
        raise ValueError("no API_VERSION in version.py")
    return found["version"]


def pylekto_version(lock: str) -> str:
    """The version of pylekto locked in a `uv.lock`."""
    for package in tomllib.loads(lock).get("package", []):
        if package.get("name") == "pylekto":
            return str(package["version"])
    raise ValueError("no pylekto in uv.lock")


def mismatch(api: str, pylekto: str) -> str | None:
    """Why the pylekto `pylekto` does not speak the API `api`; None if it does."""
    spoken = ".".join(pylekto.split(".")[:2])
    if spoken == api:
        return None
    return (
        f"lekto-migration brings pylekto {pylekto} (API {spoken}), this release speaks the API "
        f"{api}: release the pylekto of the API {api} first, then raise its pin"
    )


@functools.cache
def _fingerprint() -> Callable[[dict[str, Any]], str]:
    """`fingerprint` of `backend/tests/api_shape.py`, loaded once."""
    spec = importlib.util.spec_from_file_location("api_shape", API_SHAPE)
    if spec is None or spec.loader is None:
        raise ImportError(API_SHAPE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fingerprint: Callable[[dict[str, Any]], str] = module.fingerprint
    return fingerprint


def fingerprint(document: dict[str, Any]) -> str:
    """The fingerprint of an OpenAPI document: that of `backend/tests/api_shape.py`."""
    return _fingerprint()(document)


def other_shape(
    api: str, pylekto: str, served: dict[str, Any], described: dict[str, Any] | None
) -> str | None:
    """Why the pylekto `pylekto`, whose description of the API `api` is `described` (None: it has
    none), does not speak the API this release serves (`served`); None if it does."""
    if described is None:
        why = f" without a description of the API {api} (apis/{api}.json)"
    elif fingerprint(described) != fingerprint(served):
        why = f", whose API {api} (apis/{api}.json) has another shape than this release's"
    else:
        return None
    return (
        f"lekto-migration brings pylekto {pylekto}{why}: release pylekto with this release's "
        "web/openapi.json first, then raise its pin"
    )


def pylekto_api(pylekto: str, api: str) -> dict[str, Any] | None:
    """pylekto's description of the API `api` at the tag of its release `pylekto`; None if it has
    none. Raises `OSError` or `ValueError` when it cannot be read."""
    address = PYLEKTO_API.format(pylekto=pylekto, api=api)
    try:
        with urllib.request.urlopen(address, timeout=60) as answer:
            described: dict[str, Any] = json.load(answer)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    return described


def main() -> int:
    api = api_version(VERSION_MODULE.read_text(encoding="utf-8"))
    pylekto = pylekto_version(MIGRATION_LOCK.read_text(encoding="utf-8"))
    why = mismatch(api, pylekto)
    if why is None:
        try:
            described = pylekto_api(pylekto, api)
        except (OSError, ValueError) as error:
            why = (
                f"the description of the API {api} of pylekto {pylekto} could not be read "
                f"({error}): its shape is unchecked"
            )
        else:
            served = json.loads(OPENAPI.read_text(encoding="utf-8"))
            why = other_shape(api, pylekto, served, described)
    print(f"::warning::{why}" if why else "pylekto speaks this release's API")
    return 0


if __name__ == "__main__":
    sys.exit(main())
