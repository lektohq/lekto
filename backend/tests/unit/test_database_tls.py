"""`LEKTO_DB_SSL_MODE` and `LEKTO_DB_SSL_ROOT_CERT` become asyncpg's `ssl` as libpq's modes mean."""

import ssl
from pathlib import Path

import pytest

from lekto.composition.database import tls_of
from tests.certificates import authority


def test_unset_leaves_the_drivers_default() -> None:
    assert tls_of(None, None) is None


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("disable", False), ("allow", "allow"), ("prefer", "prefer"), ("require", "require")],
)
def test_the_modes_that_check_no_certificate(mode: str, expected: object) -> None:
    assert tls_of(mode, None) == expected


def test_verify_full_checks_the_certificate_and_the_host() -> None:
    context = tls_of("verify-full", None)
    assert isinstance(context, ssl.SSLContext)
    assert (context.verify_mode, context.check_hostname) == (ssl.CERT_REQUIRED, True)


def test_verify_ca_checks_the_certificate_only(tmp_path: Path) -> None:
    context = tls_of("verify-ca", authority(tmp_path / "root.crt"))
    assert isinstance(context, ssl.SSLContext)
    assert (context.verify_mode, context.check_hostname) == (ssl.CERT_REQUIRED, False)
    assert [entry["subject"] for entry in context.get_ca_certs()] == [
        ((("commonName", "Example Root"),),)
    ]
