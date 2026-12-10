"""Invoice number (Rechnungsnummer), also a credit note's (Gutschriftsnummer)."""

from lekto.core.domain.identifiers.base import COMPOUND, Capability, IdentifierKind, LabelledNumber


class InvoiceNumber(LabelledNumber):
    kind = IdentifierKind.INVOICE_NUMBER
    capabilities = frozenset({Capability.LINKS_DOCUMENTS})
    described = "the number of an invoice or a credit note"
    compounds = COMPOUND
    labels = (
        r"rechnungs[-\s]*(?:nummer|nr)|rechnung[-\s]*(?:nummer|nr)|rg[-.\s]*nr"
        r"|invoice[-\s]*(?:no|number|#)"
        r"|gutschrifts?[-\s]*(?:nummer|nr)|credit[-\s]*note[-\s]*(?:no|number)"
    )
