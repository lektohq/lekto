"""What a filter of documents takes beyond the values it names: the kinds a document may lack
(`Without`). The repository's `DocumentFilter` and a lens's `LensFilter` both hold them.
"""

from enum import StrEnum


class Without(StrEnum):
    """A kind a filter also takes documents without (`DocumentFilter.without`)."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    TAGS = "tags"
