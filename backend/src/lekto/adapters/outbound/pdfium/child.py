"""PDFium in a process of its own (`system.child`): a PDF that needs more memory or time than the
child has (`LEKTO_PDF_TIMEOUT`) is `pdf_too_complex`, one PDFium crashes on cannot be read.

Why it is built so: `.knowledge/architecture/lekto-reasons-outbound-pdf.md`.
"""

from collections.abc import Sequence
from datetime import timedelta

from lekto.adapters.outbound.system import child
from lekto.core.domain.json_value import JsonValue
from lekto.core.domain.reasons import ReasonCode, because

DEFAULT_TIMEOUT = timedelta(minutes=10)
"""The time a child may take (`LEKTO_PDF_TIMEOUT`)."""

ENDS = child.Ends(
    too_complex=because(ReasonCode.PDF_TOO_COMPLEX),
    crashed=lambda ended: because(
        ReasonCode.PDF_UNREADABLE_DETAIL, detail=f"PDFium ended with {ended.name}"
    ),
)
"""What a PDF is that a child cannot finish."""


async def run_child(
    module: str,
    task: str,
    args: Sequence[str],
    *,
    timeout: timedelta,
    memory: int | None,
    input: JsonValue = None,
) -> JsonValue:
    """The answer of `task` with `args` in a child running `module` (`system.child.run_child`),
    with the ends of a PDF."""
    return await child.run_child(
        module, task, args, timeout=timeout, memory=memory, ends=ENDS, input=input
    )
