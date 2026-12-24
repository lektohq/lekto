"""File types Lekto accepts, recognised by their content, not by name or declared type.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-pipeline.md`.
"""

import re
from dataclasses import dataclass

from lekto.core.domain.errors import UnsupportedMediaTypeError, ValidationError
from lekto.core.domain.reasons import ReasonCode, because

PDF = "application/pdf"
JPEG = "image/jpeg"
PNG = "image/png"
TIFF = "image/tiff"
WEBP = "image/webp"
ICO = "image/x-icon"
TEXT = "text/plain; charset=utf-8"
JSON = "application/json"
EML = "message/rfc822"

DOCUMENT_IMAGES: tuple[str, ...] = (JPEG, PNG, TIFF)
"""Images Lekto takes as documents."""
SUPPORTED: tuple[str, ...] = (PDF, *DOCUMENT_IMAGES, EML)
"""PDFs, photos or scans as images, and mails (`.eml`). Office files are not supported."""

SNIFF_SIZE = 1024
"""Bytes from the start of a file that `detect` needs."""

_SIGNATURES = (
    (b"\xff\xd8\xff", JPEG),
    (b"\x89PNG\r\n\x1a\n", PNG),
    (b"II*\x00", TIFF),
    (b"MM\x00*", TIFF),
)


LOGO_UPLOADS: tuple[str, ...] = (PNG, JPEG, WEBP)
"""Images an admin uploads as a contact's logo; SVG is none of them."""
LOGO_IMAGES: tuple[str, ...] = (*LOGO_UPLOADS, ICO)
"""Images a logo is made from: the uploads and the icons of websites (`favicon.ico`)."""


def detect_image(head: bytes) -> str | None:
    """The media type of a raster image a logo is made from (`LOGO_IMAGES`) starting with
    `head` (at least its first 12 bytes), or None."""
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return WEBP
    if head.startswith(b"\x00\x00\x01\x00"):
        return ICO
    found = detect(head)
    return found if found in (PNG, JPEG) else None


@dataclass(frozen=True)
class IconEntry:
    """A picture an ICO's directory names: its sides as given there and where it lies."""

    width: int
    height: int
    size: int  # bytes
    offset: int


def icon_entries(data: bytes, limit: int) -> list[IconEntry] | None:
    """The pictures the directory of the ICO `data` names (a side of 0 there is 256); None if
    it names none or more than `limit`, or is cut short."""
    count = int.from_bytes(data[4:6], "little")
    if not 0 < count <= limit or len(data) < 6 + 16 * count:
        return None
    entries = []
    for index in range(count):
        entry = data[6 + 16 * index : 6 + 16 * (index + 1)]
        entries.append(
            IconEntry(
                width=entry[0] or 256,
                height=entry[1] or 256,
                size=int.from_bytes(entry[8:12], "little"),
                offset=int.from_bytes(entry[12:16], "little"),
            )
        )
    return entries


_HEADER = re.compile(rb"([!-9;-~]+):")
_CONTINUED = (b" ", b"\t")
_MAIL_HEADERS = frozenset(
    {
        b"from",
        b"to",
        b"cc",
        b"date",
        b"subject",
        b"message-id",
        b"mime-version",
        b"received",
        b"return-path",
        b"delivered-to",
        b"reply-to",
        b"content-type",
        b"dkim-signature",
        b"arc-seal",
        b"authentication-results",
        b"x-mailer",
    }
)


def _is_mail(head: bytes) -> bool:
    """Whether `head` starts like a mail: header lines (or their continuations) only, as far
    as it goes, two of them names a mail has, and the first one a header."""
    lines = head.replace(b"\r\n", b"\n").split(b"\n")
    if len(lines) > 1:
        lines = lines[:-1]
    names: set[bytes] = set()
    for number, line in enumerate(lines):
        if line == b"":
            break  # the end of the header
        if line.startswith(_CONTINUED) and number > 0:
            continue
        match = _HEADER.match(line)
        if match is None:
            return False
        names.add(match[1].lower())
    return len(names & _MAIL_HEADERS) >= 2


def detect(head: bytes) -> str | None:
    """The supported media type of a file starting with `head` (its first `SNIFF_SIZE`
    bytes), or None. A PDF is recognised by its `%PDF-` header anywhere in the first kilobyte,
    a mail by its header lines."""
    for signature, media_type in _SIGNATURES:
        if head.startswith(signature):
            return media_type
    if b"%PDF-" in head[:SNIFF_SIZE]:
        return PDF
    if _is_mail(head[:SNIFF_SIZE]):
        return EML
    return None


def of_upload(head: bytes, accepted: tuple[str, ...] = SUPPORTED) -> str:
    """The media type of an uploaded file starting with `head` (`detect`); ValidationError for
    an empty file, UnsupportedMediaTypeError for one of a type outside `accepted`."""
    if not head:
        raise ValidationError(because(ReasonCode.FILE_EMPTY))
    media_type = detect(head)
    if media_type is None or media_type not in accepted:
        raise UnsupportedMediaTypeError(
            because(ReasonCode.FILE_TYPE_UNSUPPORTED, types=list(accepted))
        )
    return media_type
