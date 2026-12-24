"""A PDF opened with pikepdf, and why it cannot be read."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pikepdf

from lekto.core.domain.errors import UnprocessableDocumentError
from lekto.core.domain.reasons import ReasonCode, because

# What qpdf raises for a damaged file: on opening, and on reading an object later (it reads
# them as they are used), as `RuntimeError` too ("/Count is wrong after flattening pages tree").
_DAMAGED = (pikepdf.PdfError, RuntimeError)


@contextmanager
def opened_pdf(path: Path) -> Iterator[pikepdf.Pdf]:
    """The PDF at `path`, open for the `with` block; UnprocessableDocumentError if it is
    encrypted, or damaged, found on opening or when the block reads it (its objects, its pages,
    saving its pages)."""
    try:
        pdf = pikepdf.open(path)
    except pikepdf.PasswordError:
        raise UnprocessableDocumentError(because(ReasonCode.PDF_ENCRYPTED)) from None
    except _DAMAGED:
        raise UnprocessableDocumentError(because(ReasonCode.PDF_UNREADABLE)) from None
    with pdf:
        try:
            yield pdf
        except _DAMAGED:
            raise UnprocessableDocumentError(because(ReasonCode.PDF_UNREADABLE)) from None
