"""Meter number (Zählernummer, Zählpunkt): a fact of the document, no contact's
identifier; points to the meter a utility's bills refer to.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-identifiers.md`.
"""

from lekto.core.domain.identifiers.base import COMPOUND, Capability, IdentifierKind, LabelledNumber


class MeterNumber(LabelledNumber):
    kind = IdentifierKind.METER_NUMBER
    capabilities = frozenset({Capability.NAMES_TARGET})
    described = "a meter number or metering point (Zählernummer, Zählpunkt)"
    for_contacts = True
    names_user = True
    shortest = 6
    fewest_digits = 4
    longest = 40
    compounds = COMPOUND
    labels = (
        r"zähler[-\s]*(?:nummer|nr)|zählpunkt(?:[-\s]*(?:nummer|bezeichnung))?"
        r"|meter[-\s]*(?:no|number)"
    )
