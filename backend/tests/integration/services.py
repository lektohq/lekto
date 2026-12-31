"""The services of the integration tests, made from the settings: Postgres databases, S3 stores
and Meilisearch indexes of their own, and what removes them again; OCR, the layout parser, the
page renderer, the text locator and the filesystem store as the composition builds them. The
conftests hold only fixtures."""

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aioboto3
import httpx2
from sqlalchemy import text

from lekto.adapters.outbound.filesystem import FilesystemObjectStore
from lekto.adapters.outbound.meilisearch import MeilisearchIndex
from lekto.adapters.outbound.ocrmypdf import OcrmypdfEngine
from lekto.adapters.outbound.pdfium import LayoutParser, PdfiumPageRenderer, PdfiumTextLocator
from lekto.adapters.outbound.s3 import S3ObjectStore
from lekto.adapters.outbound.sql import Database, migrate
from lekto.adapters.outbound.weasyprint import WeasyPrintMailRenderer
from lekto.composition.container import (
    filesystem_store,
    layout_parser,
    mail_renderer,
    meilisearch_index,
    ocrmypdf_engine,
    page_renderer,
    text_locator,
)
from lekto.composition.settings import Settings
from tests.builders import DEFAULT_SETTINGS, settings_of
from tests.contracts.search_index import DIMENSIONS
from tests.vision_stub import VisionStub

# --- Postgres -----------------------------------------------------------------------------------


def postgres(settings: Settings, name: str | None = None, **options: Any) -> Database:
    """The configured server's database, or the one called `name`; `options` as
    `Database.postgres` takes them."""
    assert settings.db_host and settings.db_name and settings.db_user and settings.db_password
    return Database.postgres(
        host=settings.db_host,
        port=settings.db_port,
        name=name or settings.db_name,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        **options,
    )


def new_database_name(settings: Settings) -> str:
    """The name of a database that does not exist yet."""
    return f"{settings.db_name}_test_{secrets.token_hex(4)}"


async def create_database(settings: Settings, name: str, *, migrated: bool = False) -> None:
    """An empty database, or one with the real migrations run (`migrated`)."""
    await _on_the_server(settings, f'CREATE DATABASE "{name}"')
    if migrated:
        database = postgres(settings, name)
        try:
            await migrate(database)
        finally:
            await database.dispose()


async def drop_database(settings: Settings, name: str) -> None:
    await _on_the_server(settings, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


async def _on_the_server(settings: Settings, statement: str) -> None:
    """Run what Postgres takes outside a transaction only."""
    admin = postgres(settings)
    try:
        async with admin.engine.connect() as connection:
            autocommit = await connection.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit.exec_driver_sql(statement)
    finally:
        await admin.dispose()


class Templates:
    """Postgres databases this process brought to a revision, by revision: a database of a
    migration test starts as a copy of one (`CREATE DATABASE ... TEMPLATE`)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._names: dict[str, str] = {}

    async def copy(self, database: Database, revision: str) -> None:
        """Bring `database`, which holds nothing yet, to `revision`: replace it by a copy of the
        one at that revision."""
        async with database.reading() as connection:
            used = await connection.scalar(
                text("SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace")
            )
        assert not used, "the copy would replace what the database holds"
        template = await self._at(revision)
        name = database.engine.url.database
        assert name is not None
        await database.dispose()
        await drop_database(self._settings, name)
        await _on_the_server(self._settings, f'CREATE DATABASE "{name}" TEMPLATE "{template}"')

    async def _at(self, revision: str) -> str:
        """The name of the database at `revision`: a copy of the nearest one below it that
        there is, migrated on from there."""
        if revision not in self._names:
            name = new_database_name(self._settings)
            below = max((known for known in self._names if known < revision), default=None)
            source = f' TEMPLATE "{self._names[below]}"' if below is not None else ""
            await _on_the_server(self._settings, f'CREATE DATABASE "{name}"{source}')
            database = postgres(self._settings, name)
            try:
                await migrate(database, revision)
            except BaseException:
                await database.dispose()
                await drop_database(self._settings, name)
                raise
            await database.dispose()  # a template with a connection cannot be copied
            self._names[revision] = name
        return self._names[revision]

    async def drop(self) -> None:
        """Drop them all."""
        while self._names:
            _, name = self._names.popitem()
            await drop_database(self._settings, name)


@asynccontextmanager
async def new_database(settings: Settings, *, migrated: bool = False) -> AsyncIterator[Database]:
    """A database of its own, as `create_database` makes it, dropped afterwards."""
    name = new_database_name(settings)
    try:
        await create_database(settings, name, migrated=migrated)
        database = postgres(settings, name)
        try:
            yield database
        finally:
            await database.dispose()
    finally:
        await drop_database(settings, name)


# --- Filesystem ---------------------------------------------------------------------------------


def folder_store(root: Path) -> FilesystemObjectStore:
    return filesystem_store(settings_of(storage_path=root)).adapter


# --- S3 -----------------------------------------------------------------------------------------


def s3_store(settings: Settings, prefix: str) -> S3ObjectStore:
    assert (
        settings.storage_s3_bucket
        and settings.storage_s3_access_key_id
        and settings.storage_s3_secret_access_key
    )
    return S3ObjectStore(
        endpoint_url=str(settings.storage_s3_endpoint_url),
        region=settings.storage_s3_region,
        bucket=settings.storage_s3_bucket,
        access_key_id=settings.storage_s3_access_key_id.get_secret_value(),
        secret_access_key=settings.storage_s3_secret_access_key.get_secret_value(),
        path_style=settings.storage_s3_path_style,
        prefix=prefix,
    )


@asynccontextmanager
async def s3_client(settings: Settings) -> AsyncIterator[Any]:
    """A client of the S3 service, beside the stores."""
    assert settings.storage_s3_access_key_id and settings.storage_s3_secret_access_key
    session = aioboto3.Session(
        aws_access_key_id=settings.storage_s3_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.storage_s3_secret_access_key.get_secret_value(),
        region_name=settings.storage_s3_region,
    )
    async with session.client("s3", endpoint_url=str(settings.storage_s3_endpoint_url)) as s3:
        yield s3


async def remove_prefix(settings: Settings, prefix: str) -> None:
    async with s3_client(settings) as s3:
        listing = await s3.list_objects_v2(Bucket=settings.storage_s3_bucket, Prefix=prefix)
        for item in listing.get("Contents", []):
            await s3.delete_object(Bucket=settings.storage_s3_bucket, Key=item["Key"])


@asynccontextmanager
async def s3_test_store(
    settings: Settings, prefix: str | None = None
) -> AsyncIterator[S3ObjectStore]:
    """A store below a key prefix of its own (`prefix`, or a new one), removed afterwards."""
    prefix = prefix or f"tests/{secrets.token_hex(8)}/"
    store = s3_store(settings, prefix)
    try:
        yield store
    finally:
        await store.aclose()
        await remove_prefix(settings, prefix)


# --- Meilisearch --------------------------------------------------------------------------------


def new_index(
    settings: Settings, name: str, *, dimensions: int | None = DIMENSIONS
) -> MeilisearchIndex:
    """The index `name` of the configured service, with vectors of `dimensions` (None: none),
    else with the shipped defaults."""
    configured = settings_of(
        meilisearch_url=settings.meilisearch_url,
        meilisearch_api_key=settings.meilisearch_api_key,
    )
    return meilisearch_index(configured, index=name, dimensions=dimensions)


def meilisearch_client(settings: Settings) -> httpx2.AsyncClient:
    """A client of the configured Meilisearch, beside the indexes."""
    assert settings.meilisearch_url is not None
    key = settings.meilisearch_api_key
    headers = {} if key is None else {"Authorization": f"Bearer {key.get_secret_value()}"}
    return httpx2.AsyncClient(base_url=str(settings.meilisearch_url), headers=headers)


async def drop(settings: Settings, *names: str) -> None:
    """Delete test indexes, whatever state they are in."""
    async with meilisearch_client(settings) as client:
        for name in names:
            await client.delete(f"/indexes/{name}")


# --- OCR and the layout parser ------------------------------------------------------------------


def ocr_engine(vision: VisionStub | None = None, **values: Any) -> OcrmypdfEngine:
    """OCRmyPDF as the composition builds it from the shipped defaults with `values`, reading
    with `vision` if given. One job per document: as many jobs run at a time as there are
    cores."""
    if vision is not None:
        values |= {
            "vision_base_url": vision.url,
            "vision_model": vision.model,
            "vision_api_key": "stub-key",
        }
    return ocrmypdf_engine(settings_of(worker_concurrency=os.cpu_count() or 1, **values))


def default_parser() -> LayoutParser:
    """The layout parser as the composition builds it from the shipped defaults."""
    return layout_parser(DEFAULT_SETTINGS)


def default_mail_renderer(locale: str, **values: object) -> WeasyPrintMailRenderer:
    """The mail renderer as the composition builds it from the shipped defaults with `values`,
    in the language of `locale`."""
    return mail_renderer(settings_of(locale_code=locale, **values))


# --- PDFium -------------------------------------------------------------------------------------


def default_renderer() -> PdfiumPageRenderer:
    """The page renderer as the composition builds it from the shipped defaults."""
    return page_renderer(DEFAULT_SETTINGS)


def default_locator() -> PdfiumTextLocator:
    """The text locator as the composition builds it from the shipped defaults."""
    return text_locator(DEFAULT_SETTINGS)
