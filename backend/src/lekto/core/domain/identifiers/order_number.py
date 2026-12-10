"""Order number (Bestell-, Auftragsnummer): marks the order, or the confirmation of it."""

from lekto.core.domain.identifiers.base import COMPOUND, Capability, IdentifierKind, LabelledNumber


class OrderNumber(LabelledNumber):
    kind = IdentifierKind.ORDER_NUMBER
    capabilities = frozenset({Capability.LINKS_DOCUMENTS})
    described = "the number of an order or a job"
    compounds = COMPOUND
    labels = r"bestell[-\s]*(?:nummer|nr)|auftrags[-\s]*(?:nummer|nr)|order[-\s]*(?:no|number|#)"
