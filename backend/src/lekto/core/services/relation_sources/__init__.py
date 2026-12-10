"""The sources of relations, each a module of its own that enters itself here
(`.knowledge/architecture/fact-kinds-and-relation-sources.md`). `relating` asks them all; what
holds for all of them (set or suggest, what a person decided, events, the log) stays there."""

from lekto.core.services.relation_sources.base import Found, Seen, Source
from lekto.core.services.relation_sources.dates import Dates
from lekto.core.services.relation_sources.mail import Mail
from lekto.core.services.relation_sources.periods import Periods
from lekto.core.services.relation_sources.same_value import SameValue
from lekto.core.services.relation_sources.targets import Targets

SOURCES: tuple[Source, ...] = (SameValue(), Targets(), Periods(), Dates(), Mail())
"""The sources in the order they are asked; a sure find wins over a suggestion of another."""

__all__ = ["SOURCES", "Found", "Seen", "Source"]
