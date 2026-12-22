"""The S3 adapter's limits, without a store (the store itself in the integration tests).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-adapters.md`."""

import asyncio
from datetime import timedelta

import pytest
from botocore.retries.standard import ExponentialBackoff

from lekto.adapters.outbound.http_client import CONNECT_TIMEOUT
from lekto.adapters.outbound.s3.object_store import ATTEMPTS, READ_TIMEOUT, S3ObjectStore
from lekto.core.domain.jobs import WORK_LEASE_MARGIN


def store_at(endpoint: str) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint_url=endpoint,
        region="garage",
        bucket="lekto",
        access_key_id="id",
        secret_access_key="secret",
        path_style=True,
    )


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
    asked = 0

    async def fail(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal asked
        await reader.readuntil(b"\r\n\r\n")
        asked += 1
        writer.write(
            b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(fail, "127.0.0.1", 0) as server:
        store = store_at(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        try:
            with pytest.raises(Exception, match="503"):
                await store.check()
        finally:
            await store.aclose()
    assert asked == ATTEMPTS == 3
