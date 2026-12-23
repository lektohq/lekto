"""The S3 adapter's limits, without a store (the store itself in the integration tests).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import asyncio
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from botocore.exceptions import SSLError
from botocore.retries.standard import ExponentialBackoff

from lekto.adapters.outbound.http_client import CONNECT_TIMEOUT
from lekto.adapters.outbound.s3.object_store import ATTEMPTS, READ_TIMEOUT, S3ObjectStore
from lekto.core.domain.jobs import WORK_LEASE_MARGIN
from tests.certificates import authority


def store_at(endpoint: str) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint_url=endpoint,
        region="garage",
        bucket="lekto",
        access_key_id="id",
        secret_access_key="secret",
        path_style=True,
    )


@asynccontextmanager
async def answering(
    status: str, *, tls: ssl.SSLContext | None = None
) -> AsyncIterator[tuple[int, list[bytes]]]:
    """A server that answers every request with `status` and nothing else: its port, and what it
    was asked."""
    asked: list[bytes] = []

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        asked.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(answer, "127.0.0.1", 0, ssl=tls) as server:
        yield server.sockets[0].getsockname()[1], asked


def test_a_store_that_does_not_answer_ends_within_the_margin_of_a_lease() -> None:
    """Its own limits, not botocore's 60 s each, three times over."""
    config = store_at("http://127.128.129.23:3900")._config
    assert (config.connect_timeout, config.read_timeout) == (CONNECT_TIMEOUT, READ_TIMEOUT)
    assert timedelta(seconds=ATTEMPTS * (CONNECT_TIMEOUT + READ_TIMEOUT)) < WORK_LEASE_MARGIN


async def test_a_call_that_fails_is_tried_three_times_in_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ExponentialBackoff, "delay_amount", lambda *_: 0)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    async with answering("503 Service Unavailable") as (port, asked):
        store = store_at(f"http://127.0.0.1:{port}")
        try:
            with pytest.raises(Exception, match="503"):
                await store.check()
        finally:
            await store.aclose()
    assert len(asked) == ATTEMPTS == 3


OWN, OTHER = "own.crt", "other.crt"


@pytest.mark.parametrize(
    ("variables", "trusted"),
    [
        ({}, False),
        ({"SSL_CERT_FILE": OWN}, True),
        ({"SSL_CERT_FILE": OTHER}, False),
        ({"AWS_CA_BUNDLE": OWN, "SSL_CERT_FILE": OTHER}, True),
        ({"AWS_CA_BUNDLE": OTHER, "SSL_CERT_FILE": OWN}, False),
        ({"REQUESTS_CA_BUNDLE": OWN, "SSL_CERT_FILE": OTHER}, True),
        ({"AWS_CA_BUNDLE": OWN, "REQUESTS_CA_BUNDLE": OTHER}, True),
        # Set to nothing is not set; the library would check no certificate.
        ({"AWS_CA_BUNDLE": "", "SSL_CERT_FILE": OWN}, True),
        ({"AWS_CA_BUNDLE": ""}, False),
        ({"REQUESTS_CA_BUNDLE": ""}, False),
    ],
)
async def test_a_store_is_trusted_by_the_certificates_of_the_environment(
    variables: dict[str, str], trusted: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(ExponentialBackoff, "delay_amount", lambda *_: 0)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    authority(tmp_path / OWN, key_path=tmp_path / "own.key")
    authority(tmp_path / OTHER)
    for name in ("AWS_CA_BUNDLE", "REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
        monkeypatch.delenv(name, raising=False)
    for name, file in variables.items():
        monkeypatch.setenv(name, file and str(tmp_path / file))
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(tmp_path / OWN, tmp_path / "own.key")

    async with answering("200 OK", tls=tls) as (port, asked):
        store = store_at(f"https://127.0.0.1:{port}")
        try:
            if trusted:
                await store.check()
            else:
                with pytest.raises(SSLError, match="CERTIFICATE_VERIFY_FAILED"):
                    await store.check()
        finally:
            await store.aclose()
    assert bool(asked) is trusted
