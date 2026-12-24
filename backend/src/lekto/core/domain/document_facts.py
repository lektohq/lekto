"""Facts as values of a document (`.knowledge/decisions/2026-10-25-facts.md`): what a
document shows that marks something or points to something, numbers and references, each with its
kind, its value (normalised, as Lekto compares it), where it stands and where it comes from.

A fact stands in the document and is not configured: it holds for every type, and Lekto
compares it across documents. The kinds are the identifiers' (`IdentifierKind`), fixed in the
code; what a fact does follows from its kind's capabilities (`identifiers.Capability`). A fact
has no role: the invoice number on the invoice and on its reminder is one value both share
(`.knowledge/decisions/2026-12-10-lekto-recognises.md`).

An IBAN, an e-mail domain or a customer number in a booking also has its holder (`Holder`,
`HOLDER_KINDS`): whose it is where it stands, the sender's, the recipient's or another party's.
A bank statement names the payees' IBANs beside its own.

A document keeps one fact per kind and value. The facts the sources find (patterns in the text,
codes on the pages, the language model) are replaced when either signal stores them again; a
person's decision (`FactState`) outlasts it.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-facts.md`.
"""

import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.evidence import contains, normalise
from lekto.core.domain.facts import identifier_spans
from lekto.core.domain.identifiers import (
    CONTACT_KINDS,
    DATING_KINDS,
    HOLDER_KINDS,
    PERSON_ONLY_KINDS,
    TYPES,
    IdentifierKind,
    Key,
    kind_named,
    normalise_identifier,
    of_person,
    type_of,
)
from lekto.core.domain.reasons import Reason, ReasonCode, because


class FactOrigin(StrEnum):
    """Where a fact comes from; one fact may come from several sources."""

    PATTERN = "pattern"  # the patterns of its kind in the text
    CODE = "code"  # a code on the pages (the IBAN of a GiroCode)
    MODEL = "model"  # the language model
    PERSON = "person"  # a person added or corrected it


class FactState(StrEnum):
    """Whether a source found the fact as it is, or a person decided it."""

    FOUND = "found"  # as a source found it; replaced with each run of the facts signal
    ADDED = "added"  # a person added it
    CORRECTED = "corrected"  # a person corrected its value
    REJECTED = "rejected"  # a person rejected it: it is no fact of the document

    @property
    def by_person(self) -> bool:
        return self is not FactState.FOUND

    @property
    def counts(self) -> bool:
        """Whether it is a fact of the document: a person did not reject it."""
        return self is not FactState.REJECTED


MAX_WRITTEN = 200
"""Characters of a fact as written (and of its holder's name) that are kept."""


class HolderKind(StrEnum):
    """Whose a number is where it stands (`domain.holders`)."""

    SENDER = "sender"  # the document's sender: the contact it comes from, if the name fits
    RECIPIENT = "recipient"  # a person it is addressed to: their own account
    THIRD_PARTY = "third_party"  # another party: a payee in a booking, a party of a list
    UNCLEAR = "unclear"  # not to tell


class HolderSource(StrEnum):
    """Who told the holder."""

    RULE = "rule"  # the fixed rule on the text and the pages (`domain.holders`)
    MODEL = "model"  # the language model


@dataclass(frozen=True)
class Holder:
    """Whose a fact's number is: its `kind`, the `name` the document gives the holder, as
    written (None where it gives none), and who told it. A sender that names someone other
    than the document's contact (neither its name nor an alias) is a third party."""

    kind: HolderKind
    source: HolderSource
    name: str | None = None

    def __post_init__(self) -> None:
        if self.name is not None:
            object.__setattr__(self, "name", " ".join(self.name.split())[:MAX_WRITTEN] or None)


NUMBER_KINDS = frozenset(
    kind for kind in IdentifierKind if kind not in CONTACT_KINDS and kind not in PERSON_ONLY_KINDS
)
"""The kinds of the numbers the facts report lists as the document's: no contact's identifiers
and no person's alone (invoice number, file reference, IBAN, licence plate, ...)."""


def person_only(kind: IdentifierKind) -> bool:
    """A kind of a person's and no contact's (the IBAN is both): only admins and that person
    see such a fact, only admins decide or find documents by it."""
    return kind in PERSON_ONLY_KINDS


def private(fact: DocumentFact) -> bool:
    """Whether a fact is a person's: of a person's kind alone (`person_only`), or of a kind
    persons have too that is the recipient's (an IBAN in a user's profile: `holders` makes it
    theirs). Only admins and that person see it; templates do not."""
    return person_only(fact.kind) or (
        TYPES[fact.kind].for_persons
        and fact.holder is not None
        and fact.holder.kind is HolderKind.RECIPIENT
    )


@dataclass(frozen=True, kw_only=True)
class DocumentFact:
    """A fact of a document. `value`: normalised, as Lekto compares it (`normalise_identifier`);
    `written`: as the text writes it where it stands first (a person's value the text does not
    show: as they wrote it; None where only a code holds it);
    `position`: the first character there, which orders the facts as the text reads (None:
    only in a code); `holder`: whose it is (`HOLDER_KINDS` only; None while none told)."""

    kind: IdentifierKind
    value: str
    origins: frozenset[FactOrigin]
    written: str | None = None
    position: int | None = None
    state: FactState = FactState.FOUND
    holder: Holder | None = None

    def __post_init__(self) -> None:
        if not self.value:
            raise ValidationError("a fact needs a value")
        if not self.origins:
            raise ValidationError("a fact comes from somewhere")
        if self.position is not None and self.position < 0:
            raise ValidationError("a fact's position is a character of the text")
        if self.holder is not None and self.kind not in HOLDER_KINDS:
            raise ValidationError("only an IBAN, a domain or a customer number has a holder")
        if self.written is not None:
            object.__setattr__(self, "written", self.written[:MAX_WRITTEN])

    @property
    def key(self) -> Key:
        return self.kind, self.value

    @property
    def counts(self) -> bool:
        return self.state.counts

    @property
    def shown(self) -> str:
        """As the text writes it, on one line: a soft hyphen gone, line breaks and other space
        one blank (`RE-2026/⏎0042` → `RE-2026/ 0042`); the value where only a code holds it."""
        return " ".join((self.written or self.value).replace("\u00ad", "").split()) or self.value


def public(facts: Iterable[DocumentFact]) -> list[DocumentFact]:
    """What everyone who reads the document sees of its facts: those that count, without a
    person's (`private`)."""
    return [fact for fact in facts if fact.counts and not private(fact)]


def standing(
    text: str, in_text: Iterable[Key], places: Mapping[Key, int] | None = None
) -> dict[Key, tuple[int, int] | None]:
    """Where each identifier in `text` (`in_text`) stands first: where its reader took it
    (`places`: in the normalised text, `places_in`), else where its value stands first; None
    if it stands nowhere as its kind writes it. A search of the whole text for each
    (`kept_facts.TextFacts` keeps the result)."""
    normalised = normalise(text) if places else ""
    return {
        key: _first(text, normalised, *key, None if places is None else places.get(key))
        for key in in_text
    }


def facts_at(
    text: str,
    standing: Mapping[Key, tuple[int, int] | None],
    in_codes: Iterable[Key] = (),
) -> tuple[DocumentFact, ...]:
    """The facts a document shows: the identifiers in its text, with where each stands
    (`standing`), and those in the codes on its pages (`code_identifiers`), each once, as the text
    reads (those only in a code last)."""
    codes = set(in_codes)
    facts = []
    for kind, value in standing.keys() | codes:
        origins = {FactOrigin.PATTERN} if (kind, value) in standing else set()
        if (kind, value) in codes:
            origins.add(FactOrigin.CODE)
        where = standing.get((kind, value))
        facts.append(
            DocumentFact(
                kind=kind,
                value=value,
                origins=frozenset(origins),
                written=None if where is None else text[where[0] : where[1]],
                position=None if where is None else where[0],
            )
        )
    return tuple(sorted(facts, key=reading_order))


def reading_order(fact: DocumentFact) -> tuple[int, int, str, str]:
    """As the text reads: by position, those without one last, then by kind and value."""
    return (
        0 if fact.position is not None else 1,
        fact.position or 0,
        fact.kind.value,
        fact.value,
    )


def _first(
    text: str, normalised: str, kind: IdentifierKind, value: str, at: int | None
) -> tuple[int, int] | None:
    """Where `value` stands in `text` as its kind may write it: the occurrence its reader took
    (the one at `at` in the `normalised` text: as many come before it there as here), else
    the first."""
    spans = identifier_spans(text, kind, value)
    if not spans:
        return None
    if at is None:
        return spans[0].start, spans[0].end
    pattern = type_of(kind).written(value)
    before = sum(
        1 for found in re.finditer(pattern, normalised, re.IGNORECASE) if found.start() < at
    )
    span = spans[min(before, len(spans) - 1)]
    return span.start, span.end


def merged(kept: Iterable[DocumentFact], found: Iterable[DocumentFact]) -> list[DocumentFact]:
    """The facts of a document after a source found `found` again: what a person decided
    (`kept` with a state by a person) stays, and a fact found of the same kind and value does
    not replace it; the other facts found before go."""
    decided = {fact.key: fact for fact in kept if fact.state.by_person}
    new = [fact for fact in found if fact.key not in decided]
    return sorted([*decided.values(), *new], key=reading_order)


def check_found(facts: Collection[DocumentFact]) -> None:
    """Facts as sources found them, each kind and value once; ValidationError otherwise."""
    keys = [fact.key for fact in facts if fact.state is FactState.FOUND]
    if len(keys) != len(list(facts)) or len(set(keys)) != len(keys):
        raise ValidationError("found facts are found, each kind and value once")


def check_decided(fact: DocumentFact) -> None:
    """A fact a person decided; ValidationError for one as found."""
    if not fact.state.by_person:
        raise ValidationError("a decision is a person's: added, corrected or rejected")


# --- facts a reader gives: the language model ------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ReadFact:
    """A fact as a reader that is no pattern gives it (the language model), unchecked: its kind
    as named, the value as written, the passage that shows it and its label."""

    kind: str
    value: str
    evidence: str | None = None
    label: str | None = None


def checked_read(
    text: str,
    read: ReadFact,
    *,
    kinds: Collection[IdentifierKind],
    personal: Collection[Key] = (),
    normalised: str | None = None,
) -> DocumentFact | Reason:
    """The fact `read` gives, checked as a field's value is: one of the `kinds` the reader was
    asked for, a value of the kind, standing in the text, and a passage of the text that shows
    it (`QUOTE_*`); for the day of a letter, the passage names the letter ("Ihr Schreiben vom").
    A value that is one of a person's (`personal`: their numbers in the text and in the users'
    profiles, `of_person`), under whatever kind, is none. Why not, otherwise. `normalised` is
    `normalise(text)`, if known."""
    kind = kind_named(read.kind)
    if kind is None:
        return because(ReasonCode.FACT_KIND_UNKNOWN, kind=read.kind)
    if kind not in kinds:
        return because(ReasonCode.FACT_NOT_ASKED, kind=read.kind)
    try:
        value = normalise_identifier(kind, read.value)
    except ValidationError as error:
        return error.reason
    if of_person((kind, value), personal) or any(
        theirs[1] == value for theirs in personal if TYPES[theirs[0]].for_persons
    ):
        return because(ReasonCode.FACT_OF_A_PERSON)
    where = _first(text, "", kind, value, None)
    if where is None:
        return because(ReasonCode.FACT_NOT_IN_TEXT, value=read.value)
    quoted = identifier_quote_reason(
        normalise(text) if normalised is None else normalised, read.evidence, kind, value
    )
    if quoted is not None:
        return quoted
    evidence = (read.evidence or "").strip()
    # A day is any date: only its label makes it one (`DATES_DOCUMENT`).
    if kind in DATING_KINDS and not any(type_of(kind).find(normalise(evidence))):
        return because(ReasonCode.QUOTE_WITHOUT_VALUE)
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.MODEL}),
        written=text[where[0] : where[1]],
        position=where[0],
    )


def quote_reason(
    evidence: str | None, in_text: Callable[[str], bool], shows: Callable[[str], bool]
) -> Reason | None:
    """Why the passage a reader quotes for a value (`evidence`) does not show it in the text:
    none given, not in the text (`in_text`), or without the value (`shows`), in this order
    (`QUOTE_*`); None if it shows it. Whatever the language model read is checked by it."""
    quote = (evidence or "").strip()
    if not quote:
        return because(ReasonCode.QUOTE_MISSING)
    if not in_text(quote):
        return because(ReasonCode.QUOTE_NOT_IN_TEXT)
    return None if shows(quote) else because(ReasonCode.QUOTE_WITHOUT_VALUE)


def identifier_quote_reason(
    normalised: str, evidence: str | None, kind: IdentifierKind, value: str
) -> Reason | None:
    """`quote_reason` for the value of an identifier, as its kind writes it, of a fact and of a
    holder alike. `normalised`: the document's text, normalised once by the caller."""
    return quote_reason(
        evidence,
        lambda quote: contains(normalised, quote),
        lambda quote: re.search(type_of(kind).written(value), quote, re.IGNORECASE) is not None,
    )


def with_read(found: Iterable[DocumentFact], read: Iterable[DocumentFact]) -> list[DocumentFact]:
    """The facts the patterns and codes found, with what a reader gave (checked): a fact of the
    same kind and value is one fact with both origins; a fact only the reader gave comes in."""
    facts = {fact.key: fact for fact in found}
    for fact in read:
        known = facts.get(fact.key)
        facts[fact.key] = (
            fact if known is None else replace(known, origins=known.origins | fact.origins)
        )
    return sorted(facts.values(), key=reading_order)


# --- a person's decisions ---------------------------------------------------------------------


def person_fact(text: str, kind: IdentifierKind, raw: str, state: FactState) -> DocumentFact:
    """The fact a person gives: of `kind`, the value `raw` as they wrote it (ValidationError,
    with the kind's reason, if it is none of the kind); where it stands in `text`, if it does,
    else written as they wrote it."""
    value = normalise_identifier(kind, raw)
    where = _first(text, "", kind, value, None)
    return DocumentFact(
        kind=kind,
        value=value,
        origins=frozenset({FactOrigin.PERSON}),
        written=raw.strip() if where is None else text[where[0] : where[1]],
        position=None if where is None else where[0],
        state=state,
    )


def added(given: DocumentFact, known: DocumentFact | None) -> DocumentFact:
    """A person adds `given` (`person_fact`); one of its kind and value a source found (or a
    person rejected) is that fact, added."""
    if known is None:
        return replace(given, state=FactState.ADDED)
    return replace(known, origins=known.origins | {FactOrigin.PERSON}, state=FactState.ADDED)


def corrected(fact: DocumentFact, new: DocumentFact) -> list[DocumentFact]:
    """A person corrects the value of `fact` (`new`, as `person_fact` gives it): the fact
    rejected and the new one corrected. Nothing for the same value."""
    if new.key == fact.key:
        return []
    return [rejected(fact), replace(new, state=FactState.CORRECTED)]


def rejected(fact: DocumentFact) -> DocumentFact:
    """A person rejects `fact`: it is no fact of the document (a person decided it)."""
    return replace(fact, origins=fact.origins | {FactOrigin.PERSON}, state=FactState.REJECTED)


def withdrawn(fact: DocumentFact) -> DocumentFact | None:
    """A person's decision about `fact` no longer stands: a fact some source found is as found
    again (without the person's origin), one only a person gave goes (None)."""
    sources = fact.origins - {FactOrigin.PERSON}
    if not sources:
        return None
    return replace(fact, origins=sources, state=FactState.FOUND)


# --- finding documents by their facts ---------------------------------------------------------


@dataclass(frozen=True)
class FactCriterion:
    """Documents with a fact (none a person rejected) of `kind`, with `value` (normalised, as
    `normalise_identifier` gives it; None: any)."""

    kind: IdentifierKind
    value: str | None = None

    @classmethod
    def written(cls, kind: IdentifierKind | None, value: str | None) -> FactCriterion:
        """A criterion with the value as a person writes it (ValidationError, with the kind's
        reason, if it is none of the kind; FACT_CRITERION_EMPTY without a kind)."""
        if kind is None:
            raise ValidationError(because(ReasonCode.FACT_CRITERION_EMPTY))
        normalised = None
        if value is not None and value.strip():
            normalised = normalise_identifier(kind, value)
        return cls(kind, normalised)

    @property
    def token(self) -> str:
        """The token of the criterion among a document's `fact_tokens`."""
        return _token(self.kind, self.value)


def _token(kind: IdentifierKind, value: str | None) -> str:
    # Its last part held a role once; tokens keep their form, so an index stays as it is.
    return "|".join((kind.value, "*" if value is None else value, "*"))


def fact_tokens(facts: Iterable[DocumentFact]) -> frozenset[str]:
    """What a filter by facts looks for in a document (`FactCriterion.token`): each fact not
    rejected by its kind and value, and by its kind alone."""
    tokens: set[str] = set()
    for fact in facts:
        if fact.counts:
            tokens |= {_token(fact.kind, fact.value), _token(fact.kind, None)}
    return frozenset(tokens)


FOUND_IN_TEXT = frozenset({FactOrigin.PATTERN, FactOrigin.CODE})
"""Where the facts signal finds an identifier itself."""


def read_identifiers(kept: Iterable[DocumentFact]) -> dict[Key, DocumentFact]:
    """The identifiers of contacts' kinds among a document's kept facts that the facts signal
    does not find itself (`FOUND_IN_TEXT`): the language model read them (checked: the value
    stands in the text, its quote shows it) or a person added or corrected them; none a person
    rejected (`.knowledge/decisions/2026-12-02-model-read-identifiers.md`)."""
    return {
        fact.key: fact
        for fact in kept
        if fact.kind in CONTACT_KINDS and fact.counts and not fact.origins & FOUND_IN_TEXT
    }
