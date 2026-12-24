"""The domain of a contact's e-mail and web addresses (not one of free mail, `FREE_MAIL`); found
in the addresses of a text; it also stands for its subdomains (`service.stadtwerke.de` for
`stadtwerke.de`).

Why it is built so: `.knowledge/architecture/lekto-reasons-core-identifiers.md`.
"""

import re
from collections.abc import Iterator

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers.base import (
    Candidate,
    Capability,
    HolderRule,
    IdentifierKind,
    IdentifierType,
)
from lekto.core.domain.identifiers.email_address import EMAIL
from lekto.core.domain.identifiers.free_mail import DOMAIN, FREE_MAIL
from lekto.core.domain.reasons import ReasonCode, because

_WEB = re.compile(r"(?<![a-z0-9@.-])(?:https?://(?:www\.)?|www\.)((?:[a-z0-9-]+\.)+[a-z]{2,63})")


class EmailDomain(IdentifierType):
    kind = IdentifierKind.EMAIL_DOMAIN
    capabilities = frozenset({Capability.IDENTIFIES_CONTACT})
    website = True
    holder = HolderRule.NAME
    for_contacts = True

    def normalise(self, raw: str) -> str:
        """In lower case, from an e-mail or web address too (without `mailto:`, the part before
        `@`, `http(s)://`, `www.` and a path); not one of free mail (`FREE_MAIL`)."""
        value = raw.strip().lower().removeprefix("mailto:").rpartition("@")[2]
        value = re.sub(r"^(?:https?://)?(?:www\.)?", "", value).split("/")[0].rstrip(".")
        if not DOMAIN.fullmatch(value):
            raise ValidationError(because(ReasonCode.NOT_DOMAIN, value=raw))
        if value in FREE_MAIL:
            raise ValidationError(because(ReasonCode.FREE_MAIL_DOMAIN, value=value))
        return value

    def find(self, text: str) -> Iterator[Candidate]:
        for pattern in (EMAIL, _WEB):
            for match in pattern.finditer(text):
                yield Candidate(self.kind, match.group(1), match.span(1))

    def written(self, value: str) -> str:
        """As it is, not within a longer name."""
        return rf"(?<![\w-]){re.escape(value)}(?![\w-])"

    def matches(self, value: str, found: str) -> bool:
        """The domain or one of its subdomains."""
        return found == value or found.endswith("." + value)
