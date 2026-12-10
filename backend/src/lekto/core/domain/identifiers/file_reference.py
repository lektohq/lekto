"""File reference (Aktenzeichen, Geschäftszeichen), the sender's reference ("Unser Zeichen"), a
claim, ticket or case number: joins the letters of one matter."""

from lekto.core.domain.identifiers.base import (
    COMPOUND,
    NUMBER_VALUE,
    REFERENCE_VALUE,
    Capability,
    IdentifierKind,
    LabelledNumber,
)


class FileReference(LabelledNumber):
    kind = IdentifierKind.FILE_REFERENCE
    capabilities = frozenset({Capability.LINKS_DOCUMENTS})
    described = (
        "the reference of a matter: a file reference (Aktenzeichen, Geschäftszeichen), the "
        'sender\'s reference ("Unser Zeichen"), a claim number, a ticket or case number'
    )
    value = REFERENCE_VALUE
    labels = (
        r"akten[-\s]*zeichen|az|geschäfts[-\s]*zeichen|gz|file[-\s]*reference|case[-\s]*reference"
        r"|unser(?:e)?[-\s]*(?:zeichen|referenz|az)|our[-\s]*ref(?:erence)?"
    )
    more = (
        (r"schadens?[-\s]*(?:nummer|nr)|claim[-\s]*(?:no|number)", NUMBER_VALUE, COMPOUND),
        (
            r"ticket[-\s]*(?:nummer|nr|no|number|id)|vorgangs[-\s]*(?:nummer|nr)"
            r"|case[-\s]*(?:no|number|id)",
            NUMBER_VALUE,
            "",
        ),
    )
