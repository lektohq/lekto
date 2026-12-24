"""Object store on an S3-compatible server (first server: Garage), with aioboto3.

One client per store, opened on first use and closed with `aclose`. Files are uploaded and
downloaded by aioboto3's transfer functions, in parts above 8 MiB. S3 replaces objects
atomically: readers never see a partial object; a download goes to a temporary file next to the
target that is renamed when complete.

Checksums are only sent and checked where S3 requires them. A store over HTTPS is trusted by the
certificates of `SSL_CERT_FILE`, as every other connection (`http_client`), unless the variables of
the library name others.

Why it is built so: `.knowledge/architecture/storage.md`.
"""

import asyncio
import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Literal

import aioboto3
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError

from lekto.adapters.outbound.http_client import CONNECT_TIMEOUT
from lekto.adapters.outbound.system.files import beside
from lekto.core.domain.errors import NotFoundError
from lekto.core.ports.object_store import ObjectStore, check_key, check_readable

ATTEMPTS = 3
"""How often a call is tried, the first time included."""
READ_TIMEOUT = 30.0
"""Seconds the store may take between two pieces of an answer. With `CONNECT_TIMEOUT` and
`ATTEMPTS`, a call to a store that does not answer ends after about 105 s, within
`WORK_LEASE_MARGIN`."""

_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}


def _certificates() -> str | Literal[True]:
    """The file of the certificates a store is trusted by; True: the library's own. Always given:
    the library takes a variable set to nothing for no check at all."""
    names = ("AWS_CA_BUNDLE", "REQUESTS_CA_BUNDLE", "SSL_CERT_FILE")
    return next(filter(None, map(os.environ.get, names)), True)


class S3ObjectStore(ObjectStore):
    def __init__(
        self,
        *,
        endpoint_url: str,
        region: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        path_style: bool,
        prefix: str = "",
    ) -> None:
        """`prefix` is put in front of every key, e.g. `tests/<id>/` to keep tests apart."""
        self._session = aioboto3.Session(
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
        )
        self._endpoint_url = endpoint_url
        self._config = AioConfig(
            s3={"addressing_style": "path" if path_style else "virtual"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            retries={"mode": "standard", "total_max_attempts": ATTEMPTS},
            connect_timeout=CONNECT_TIMEOUT,
            read_timeout=READ_TIMEOUT,
        )
        self._bucket = bucket
        self._prefix = prefix
        self._stack = AsyncExitStack()
        self._client: Any = None
        self._lock = asyncio.Lock()

    async def put(self, key: str, data: bytes, *, content_type: str) -> None:
        s3 = await self._s3()
        await s3.put_object(
            Bucket=self._bucket, Key=self._key(key), Body=data, ContentType=content_type
        )

    async def get(self, key: str) -> bytes:
        s3 = await self._s3()
        try:
            response = await s3.get_object(Bucket=self._bucket, Key=self._key(key))
        except ClientError as error:
            raise _translate(error, key) from None
        async with response["Body"] as body:
            data: bytes = await body.read()
        return data

    async def upload(self, key: str, source: Path, *, content_type: str) -> None:
        name = self._key(key)
        s3 = await self._s3()
        # Fail on a missing source before anything is sent.
        await asyncio.to_thread(check_readable, source)
        await s3.upload_file(
            str(source), self._bucket, name, ExtraArgs={"ContentType": content_type}
        )

    async def download(self, key: str, target: Path) -> None:
        name = self._key(key)
        s3 = await self._s3()
        temporary = beside(target)
        try:
            await s3.download_file(self._bucket, name, str(temporary))
            await asyncio.to_thread(temporary.replace, target)
        except ClientError as error:
            raise _translate(error, key) from None
        finally:
            await asyncio.to_thread(temporary.unlink, missing_ok=True)

    async def exists(self, key: str) -> bool:
        s3 = await self._s3()
        try:
            await s3.head_object(Bucket=self._bucket, Key=self._key(key))
        except ClientError as error:
            if _code(error) in _NOT_FOUND:
                return False
            raise
        return True

    async def delete(self, key: str) -> None:
        s3 = await self._s3()
        await s3.delete_object(Bucket=self._bucket, Key=self._key(key))

    async def check(self) -> None:
        """For health checks: raises unless the bucket exists and the credentials work."""
        s3 = await self._s3()
        await s3.head_bucket(Bucket=self._bucket)

    async def aclose(self) -> None:
        """Close the client; a later call opens a new one."""
        await self._stack.aclose()
        self._client = None

    async def _s3(self) -> Any:
        async with self._lock:
            if self._client is None:
                self._client = await self._stack.enter_async_context(
                    self._session.client(
                        "s3",
                        endpoint_url=self._endpoint_url,
                        config=self._config,
                        verify=_certificates(),
                    )
                )
            return self._client

    def _key(self, key: str) -> str:
        return self._prefix + check_key(key)


def _code(error: Exception) -> str:
    response = getattr(error, "response", None) or {}
    return str(response.get("Error", {}).get("Code", ""))


def _translate(error: Exception, key: str) -> Exception:
    if _code(error) in _NOT_FOUND:
        return NotFoundError("object", key)
    return error
