"""What a series is, as REST and MCP describe it."""

from lekto.adapters.inbound.limits import in_words
from lekto.core.domain.series import MIN_DAYS_DOCUMENTS, MIN_DOCUMENTS

SERIES = (
    "one contact and type, and one contract or customer number where they show one, at least "
    f"{in_words(MIN_DOCUMENTS)} at a steady interval "
    f"({in_words(MIN_DAYS_DOCUMENTS)} where it is no calendar step)"
)
"""What the documents of a series share, and how many make one."""
MISSED = "two dates missed"
"""When a series has ended (`SeriesState.ENDED`)."""
