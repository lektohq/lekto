"""Tests of `pylekto_api.py`: `python3 -m unittest discover .github/scripts`."""

import io
import json
import re
import unittest
import urllib.error
from copy import deepcopy
from typing import Any
from unittest import mock

from pylekto_api import (
    MIGRATION_LOCK,
    OPENAPI,
    PYLEKTO_API,
    VERSION_MODULE,
    api_version,
    fingerprint,
    main,
    mismatch,
    other_shape,
    pylekto_api,
    pylekto_version,
)

LOCK = """\
version = 1

[[package]]
name = "pydantic"
version = "2.14.3"

[[package]]
name = "pylekto"
version = "0.9.1"
"""

SERVED: dict[str, Any] = {
    "info": {"version": "0.9"},
    "paths": {"/items": {"get": {"summary": "The items", "responses": {}}}},
    "components": {
        "schemas": {"Item": {"properties": {"id": {"type": "string", "description": "Its id"}}}}
    },
}


class PylektoApiTest(unittest.TestCase):
    def test_reads_the_api_version(self) -> None:
        module = '"""The version."""\n\nAPI_VERSION = "0.10"\nFINGERPRINT = "abc"\n'
        self.assertEqual(api_version(module), "0.10")

    def test_reads_the_locked_pylekto(self) -> None:
        self.assertEqual(pylekto_version(LOCK), "0.9.1")

    def test_a_lock_without_pylekto_fails(self) -> None:
        with self.assertRaises(ValueError):
            pylekto_version('version = 1\n\n[[package]]\nname = "pydantic"\nversion = "2.14.3"\n')

    def test_a_pylekto_of_the_api_fits(self) -> None:
        self.assertIsNone(mismatch("0.9", "0.9.0"))
        self.assertIsNone(mismatch("0.9", "0.9.12"))

    def test_a_pylekto_of_another_api_is_named(self) -> None:
        why = mismatch("0.10", "0.9.0")
        self.assertIsNotNone(why)
        assert why is not None
        self.assertIn("pylekto 0.9.0 (API 0.9)", why)
        self.assertIn("the API 0.10", why)
        # 0.1 is no prefix match of 0.10.
        self.assertIsNotNone(mismatch("0.10", "0.1.3"))

    def test_a_description_of_the_same_shape_fits(self) -> None:
        reworded = deepcopy(SERVED)
        reworded["paths"]["/items"]["get"]["summary"] = "Every item"
        self.assertIsNone(other_shape("0.9", "0.9.1", SERVED, reworded))

    def test_a_description_of_another_shape_is_named(self) -> None:
        earlier = deepcopy(SERVED)
        del earlier["paths"]["/items"]
        why = other_shape("0.9", "0.9.1", SERVED, earlier)
        assert why is not None
        self.assertIn("pylekto 0.9.1, whose API 0.9 (apis/0.9.json) has another shape", why)
        self.assertIn("release pylekto with this release's web/openapi.json first", why)

    def test_a_pylekto_without_the_description_is_named(self) -> None:
        why = other_shape("0.9", "0.9.1", SERVED, None)
        assert why is not None
        self.assertIn("pylekto 0.9.1 without a description of the API 0.9", why)

    def test_reads_the_description_at_pylektos_tag(self) -> None:
        answer = io.BytesIO(json.dumps(SERVED).encode())
        with mock.patch("urllib.request.urlopen", return_value=answer) as opened:
            self.assertEqual(pylekto_api("0.9.1", "0.9"), SERVED)
        self.assertEqual(
            opened.call_args.args[0],
            "https://raw.githubusercontent.com/lektohq/pylekto/v0.9.1/apis/0.9.json",
        )
        missing = urllib.error.HTTPError(PYLEKTO_API, 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=missing):
            self.assertIsNone(pylekto_api("0.9.1", "0.9"))
        failed = urllib.error.HTTPError(PYLEKTO_API, 503, "Unavailable", {}, None)
        with (
            mock.patch("urllib.request.urlopen", side_effect=failed),
            self.assertRaises(urllib.error.HTTPError),
        ):
            pylekto_api("0.9.1", "0.9")

    def test_warns_unless_pylekto_has_the_api_in_its_shape(self) -> None:
        served = json.loads(OPENAPI.read_text(encoding="utf-8"))
        earlier = deepcopy(served)
        earlier["paths"].popitem()
        unreachable = urllib.error.URLError("no route")
        for pylekto, described, warning in (
            ("0.9.1", served, None),
            ("0.9.1", earlier, "pylekto 0.9.1, whose API 0.9 (apis/0.9.json) has another shape"),
            ("0.9.1", None, "pylekto 0.9.1 without a description of the API 0.9"),
            ("0.9.1", unreachable, "could not be read (<urlopen error no route>)"),
            ("0.8.2", served, "pylekto 0.8.2 (API 0.8), this release speaks the API 0.9"),
        ):
            printed = io.StringIO()
            fetched = (
                {"side_effect": described}
                if isinstance(described, Exception)
                else {"return_value": described}
            )
            with (
                mock.patch("pylekto_api.api_version", return_value="0.9"),
                mock.patch("pylekto_api.pylekto_version", return_value=pylekto),
                mock.patch("pylekto_api.pylekto_api", **fetched),
                mock.patch("sys.stdout", printed),
            ):
                self.assertEqual(main(), 0, pylekto)
            if warning is None:
                self.assertEqual(printed.getvalue(), "pylekto speaks this release's API\n")
            else:
                self.assertTrue(printed.getvalue().startswith("::warning::"), printed.getvalue())
                self.assertIn(warning, printed.getvalue())

    def test_the_repository_reads(self) -> None:
        module = VERSION_MODULE.read_text(encoding="utf-8")
        api_version(module)
        pylekto_version(MIGRATION_LOCK.read_text(encoding="utf-8"))
        # The fingerprint is Lekto's own: that of FINGERPRINT.
        recorded = re.search(r'^FINGERPRINT = "(?P<value>[0-9a-f]+)"$', module, re.MULTILINE)
        assert recorded is not None
        served = json.loads(OPENAPI.read_text(encoding="utf-8"))
        self.assertEqual(fingerprint(served), recorded["value"])


if __name__ == "__main__":
    unittest.main()
