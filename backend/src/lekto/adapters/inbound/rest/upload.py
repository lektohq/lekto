"""Streaming multipart upload: each file part goes to a temporary file in chunks and is hashed
on the way; an upload is never held in memory. The size limit is enforced while receiving:
early by `Content-Length`, otherwise as soon as the file parts, or the whole body, grow beyond
it (the body may exceed the file limit by `_OVERHEAD` for framing and small fields, and by the
limits of larger ones).

Expected form: file parts of one name with a filename (`read_upload`: one part `file`;
`read_uploads`: up to a number of parts of a name of the caller's), and the text fields of the
caller's `FormFields`, which refuse any other, a text or a file; `form_body` describes it.

Why it is built so: `.knowledge/architecture/lekto-reasons-rest.md`.
"""

import asyncio
import hashlib
import os
import tempfile
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, cast

from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import ValidationError
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.requests import Request
from starlette.routing import BaseRoute

from lekto.adapters.inbound.problems import MAX_INPUT_ERRORS
from lekto.adapters.inbound.rest.schemas.common import SENT_AS_FILE, FormFields, NoFields
from lekto.core.domain.documents import Sha256
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.validation import clean_filename
from lekto.core.services.pipeline import IncomingFile

if TYPE_CHECKING:
    from python_multipart.multipart import MultipartCallbacks

FILE_FIELD = "file"
MULTIPART = "multipart/form-data"
_FIELD_LIMIT = 1024
"""Bytes of a text field."""
_OVERHEAD = 64 * 1024
"""Bytes of multipart framing and small text fields beyond the files."""


class UploadTooLargeError(Exception):
    def __init__(self, limit: int) -> None:
        self.reason = because(ReasonCode.UPLOAD_TOO_LARGE, max=limit)
        super().__init__(self.reason.text)
        self.limit = limit


class MalformedUploadError(Exception):
    """The request is not the expected multipart form."""


async def remove_files(paths: Collection[Path]) -> None:
    """Remove temporary files, shielded as a whole: a request cancelled while it waits leaves
    none of them behind."""

    def remove() -> None:
        for path in paths:
            path.unlink(missing_ok=True)

    await asyncio.shield(asyncio.to_thread(remove))


@dataclass
class Upload[F: FormFields]:
    file: IncomingFile
    filename: str
    fields: F

    async def remove(self) -> None:
        """Remove the temporary file."""
        await remove_files([self.file.path])


@dataclass(frozen=True)
class ReceivedFile:
    file: IncomingFile
    filename: str


@dataclass
class Uploads[F: FormFields]:
    files: list[ReceivedFile]
    fields: F

    async def remove(self) -> None:
        """Remove the temporary files."""
        await remove_files([item.file.path for item in self.files])


async def read_upload[F: FormFields](
    request: Request, fields: type[F], *, max_size: int
) -> Upload[F]:
    """Read the multipart body of `request` with one file part `file` and the text `fields`
    (`read_uploads`). The caller removes `upload.file.path` when done; on error nothing is left
    behind."""
    uploads = await read_uploads(
        request, fields, max_size=max_size, file_field=FILE_FIELD, min_files=1, max_files=1
    )
    (received,) = uploads.files
    return Upload(file=received.file, filename=received.filename, fields=uploads.fields)


async def read_uploads[F: FormFields](
    request: Request,
    fields: type[F],
    *,
    max_size: int,
    file_field: str,
    min_files: int = 0,
    max_files: int,
) -> Uploads[F]:
    """Read the multipart body of `request`: `min_files` to `max_files` file parts named
    `file_field`, `max_size` bytes together, and the text `fields` (each up to 1 KiB, or its
    limit in `fields.LIMITS`). RequestValidationError for a field, text or file, neither names,
    for a text field sent as a file and a value `fields` refuses, as for a JSON body; without
    reading on at as many unknown ones as an answer names. The caller removes the files when done
    (`Uploads.remove`); on error nothing is left behind."""
    content_type, options = parse_options_header(request.headers.get("content-type"))
    boundary = options.get(b"boundary")
    if content_type != MULTIPART.encode() or not boundary:
        raise MalformedUploadError(f"expected {MULTIPART} with a boundary")
    limits = fields.LIMITS
    body_limit = max_size + _OVERHEAD + sum(limits.values())
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > body_limit:
        raise UploadTooLargeError(max_size)
    state = _State(file_field, max_files, max_size, frozenset(fields.model_fields), limits)
    try:
        parser = MultipartParser(boundary, cast("MultipartCallbacks", state.callbacks()))
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > body_limit:
                raise UploadTooLargeError(max_size)
            try:
                parser.write(chunk)
            except MultipartParseError as error:
                raise MalformedUploadError(f"invalid multipart body: {error}") from None
            state.check()
            if len(state.unknown) >= MAX_INPUT_ERRORS:
                _checked(NoFields, state.unknown)  # refuses them all
            await state.flush()
        if not state.finished:
            raise MalformedUploadError("the multipart body is incomplete")
        await state.flush()
        await state.close()
        # A file under a wrong name is named before the one that is missing.
        read = _checked(fields, {**state.fields, **state.as_files, **state.unknown})
        if len(state.files) < min_files:
            raise MalformedUploadError(f"the form has no file part '{file_field}'")
        return Uploads(
            files=[
                ReceivedFile(
                    file=IncomingFile(
                        path=cast(Path, item.path),
                        sha256=Sha256(item.digest.hexdigest()),
                        size=item.size,
                    ),
                    filename=item.filename,
                )
                for item in state.files
            ],
            fields=read,
        )
    except BaseException:
        await asyncio.shield(state.discard())
        raise


def _checked[F: FormFields](fields: type[F], sent: Mapping[str, object]) -> F:
    """What a form `sent` as `fields` reads it, the fields it does not know among it: it refuses
    these."""
    try:
        return fields.model_validate(sent)
    except ValidationError as error:
        raise as_body(error) from None


def as_body(error: ValidationError, *where: str) -> RequestValidationError:
    """A form's errors (at `where` in it) as those of a JSON body: the form is the body."""
    return RequestValidationError(
        [{**item, "loc": ("body", *where, *item["loc"])} for item in error.errors()]
    )


@dataclass
class _File:
    """A file part: its name, and the temporary file it goes to once data comes."""

    filename: str
    digest: Any = field(default_factory=hashlib.sha256)
    size: int = 0
    path: Path | None = None
    target: BinaryIO | None = None


@dataclass
class _State:
    """Collects the parser's callbacks; the file data is written between parser calls."""

    file_field: str
    max_files: int
    max_size: int
    wanted: frozenset[str]
    limits: Mapping[str, int]
    size: int = 0  # of all files
    files: list[_File] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)
    as_files: dict[str, object] = field(default_factory=dict)
    """The text fields wanted that came as a file (`SENT_AS_FILE`)."""
    unknown: dict[str, str] = field(default_factory=dict)
    """The fields not wanted, texts and files, all empty; the first `MAX_INPUT_ERRORS`."""
    finished: bool = False
    _pending: list[tuple[_File, bytes]] = field(default_factory=list)
    _headers: dict[str, str] = field(default_factory=dict)
    _header_field: bytearray = field(default_factory=bytearray)
    _header_value: bytearray = field(default_factory=bytearray)
    _part: str | _File | None = None  # a file, the name of a text field, or None (not kept)
    _value: bytearray = field(default_factory=bytearray)
    _error: Exception | None = None

    def callbacks(self) -> dict[str, Callable[..., None]]:
        return {
            "on_part_begin": self._part_begin,
            "on_header_field": self._header_field_data,
            "on_header_value": self._header_value_data,
            "on_header_end": self._header_end,
            "on_headers_finished": self._headers_finished,
            "on_part_data": self._part_data,
            "on_part_end": self._part_end,
            "on_end": self._end,
        }

    def check(self) -> None:
        if self._error is not None:
            raise self._error

    async def flush(self) -> None:
        """Write what came, each file's to its temporary file (made for every file part, also
        one without data)."""
        for item in self.files:
            if item.target is None:
                descriptor, name = await asyncio.to_thread(tempfile.mkstemp, prefix="lekto-upload-")
                item.path = Path(name)
                item.target = os.fdopen(descriptor, "wb")
        pending, self._pending = self._pending, []
        for item, data in pending:
            assert item.target is not None
            await asyncio.to_thread(item.target.write, data)

    async def close(self) -> None:
        for item in self.files:
            if item.target is not None and not item.target.closed:
                await asyncio.to_thread(item.target.close)

    async def discard(self) -> None:
        await self.close()
        for item in self.files:
            if item.path is not None:
                await asyncio.to_thread(item.path.unlink, missing_ok=True)

    def _part_begin(self) -> None:
        self._headers = {}
        self._part = None
        self._value = bytearray()

    def _header_field_data(self, data: bytes, start: int, end: int) -> None:
        self._header_field += data[start:end]

    def _header_value_data(self, data: bytes, start: int, end: int) -> None:
        self._header_value += data[start:end]

    def _header_end(self) -> None:
        name = self._header_field.decode("latin-1").lower()
        # As latin-1 for `parse_options_header`; names and file names are decoded as UTF-8
        # afterwards.
        self._headers[name] = self._header_value.decode("latin-1")
        self._header_field, self._header_value = bytearray(), bytearray()

    def _headers_finished(self) -> None:
        disposition, options = parse_options_header(self._headers.get("content-disposition"))
        if disposition != b"form-data" or b"name" not in options:
            self._fail(MalformedUploadError("a part has no form-data name"))
            return
        name = options[b"name"].decode("utf-8", errors="replace")
        if name == self.file_field:
            if len(self.files) >= self.max_files:
                self._fail(
                    MalformedUploadError(
                        "only one file per upload"
                        if self.max_files == 1
                        else f"at most {self.max_files} files"
                    )
                )
                return
            raw = options.get(b"filename", b"").decode("utf-8", errors="replace")
            self.files.append(_File(clean_filename(raw) or "upload"))
            self._part = self.files[-1]
        elif name not in self.wanted:
            if len(self.unknown) < MAX_INPUT_ERRORS:
                self.unknown[name] = ""
        elif b"filename" in options:
            self.as_files[name] = SENT_AS_FILE
        else:
            self._part = name

    def _part_data(self, data: bytes, start: int, end: int) -> None:
        if self._part is None or self._error is not None:
            return
        chunk = data[start:end]
        if isinstance(self._part, _File):
            self.size += len(chunk)
            if self.size > self.max_size:
                self._fail(UploadTooLargeError(self.max_size))
                return
            self._part.size += len(chunk)
            self._part.digest.update(chunk)
            self._pending.append((self._part, chunk))
        else:
            self._value += chunk
            if len(self._value) > self.limits.get(self._part, _FIELD_LIMIT):
                self._fail(MalformedUploadError(f"the field '{self._part}' is too long"))

    def _part_end(self) -> None:
        if isinstance(self._part, str):
            self.fields[self._part] = self._value.decode("utf-8", errors="replace")

    def _end(self) -> None:
        self.finished = True

    def _fail(self, error: Exception) -> None:
        if self._error is None:
            self._error = error


def form_routes(routes: Sequence[BaseRoute]) -> Iterator[tuple[str, str]]:
    """Method and path of the operations that take a form (`form_body`): they read it
    themselves, up to a limit of their own."""
    for context in iter_route_contexts(routes):
        route = context.original_route
        if not isinstance(route, APIRoute):
            continue
        body = (route.openapi_extra or {}).get("requestBody", {})
        if MULTIPART in body.get("content", {}):
            for method in context.methods or ():
                yield method, str(context.path_format)


def upload_body(file: str, fields: type[FormFields]) -> dict[str, Any]:
    """The OpenAPI request body (`openapi_extra`) of an upload read with `read_upload`: the file
    part, described by `file`, and the text `fields`."""
    part = {"type": "string", "format": "binary", "description": file}
    return form_body(fields, {FILE_FIELD: part}, required=[FILE_FIELD])


def form_body(
    fields: type[FormFields], files: Mapping[str, object], *, required: Sequence[str] = ()
) -> dict[str, Any]:
    """The OpenAPI request body (`openapi_extra`) of a form read with `read_uploads`: its file
    parts `files` with their schemas (those `required`), its text `fields`, and nothing else."""
    needed = [name for name, item in fields.model_fields.items() if item.is_required()]
    return {
        "requestBody": {
            "required": True,
            "content": {
                MULTIPART: {
                    "schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [*required, *needed],
                        "properties": {**files, **fields.form_schema()},
                    }
                }
            },
        }
    }
