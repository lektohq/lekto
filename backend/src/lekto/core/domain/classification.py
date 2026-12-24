"""Results of the judge and the fields node, field by field.

Each value the signals proposed is checked against facts; a `FieldCheck` records the proposal,
the candidates with their sources, the check and its outcome. Checks are stored in the
processing log (output of the judge and the fields node); the inbox and the rules read them from
there.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-judge.md`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Self
from uuid import UUID

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.ids import FieldId
from lekto.core.domain.json_value import (
    JsonObject,
    JsonValue,
    as_bool,
    as_int,
    as_list,
    as_number,
    as_text,
    as_texts,
)
from lekto.core.domain.labels import LabelCheck
from lekto.core.domain.locations import Location, locations_from_json, locations_to_json
from lekto.core.domain.pipeline import NodeResult, Outcome
from lekto.core.domain.reasons import (
    Reason,
    ReasonCode,
    reasons_from_json,
    reasons_to_json,
    text_of,
)


class CheckField(StrEnum):
    """The names of a document's fields in checks, decisions, rule reports and the log. A
    custom field is named `field:<id>` (`field_key`, `field_id_of`)."""

    CONTACT = "contact"
    DOCUMENT_TYPE = "document_type"
    TOPIC = "topic"
    TAGS = "tags"
    DOCUMENT_DATE = "document_date"
    TITLE = "title"
    SPACE = "space"  # judged from the signals (`verdict.judge_space`), set by rules and people
    REVIEW = "review"  # a review a rule forces; no field of the document


CONTACT = CheckField.CONTACT
DOCUMENT_TYPE = CheckField.DOCUMENT_TYPE
TOPIC = CheckField.TOPIC
TAGS = CheckField.TAGS
DOCUMENT_DATE = CheckField.DOCUMENT_DATE
TITLE = CheckField.TITLE
SPACE = CheckField.SPACE
REVIEW = CheckField.REVIEW

CHANGE_FIELDS: Mapping[str, str] = {
    TITLE: "title",
    CONTACT: "contact_id",
    DOCUMENT_TYPE: "document_type_id",
    TOPIC: "topic_id",
    TAGS: "tag_ids",
    DOCUMENT_DATE: "document_date",
}
"""The fields a person sets in one change, and the attribute of `Document` and
`DocumentChanges` that holds each; custom fields are `CUSTOM_FIELDS`."""
CUSTOM_FIELDS = "fields"
"""The attribute of `Document` and `DocumentChanges` that holds the custom field values."""
CHECKS = "fields"
"""Key of the field checks (`checks_to_json`) in the output of the judge, the fields node and
the rules node."""

# What the processing log hides from a reader (`_access.readable_log`), named once for the nodes
# that write it and the filter alike.
PERSONS = "persons"
"""The users the document names, in the output of the facts signal and of the judge."""
PERSON_USER = "user_id"
PERSON_STRENGTH = "strength"  # `facts.Strength`
PERSON_EVIDENCE = "evidence"
"""The facts signal's: what named the user (`facts.NAME`: their display name, which anyone may
know)."""
PERSON_PUBLIC = "public"
"""The judge's: the strength of the evidence anyone may know (display name, recipient)."""
UNSEEN_BY = "unseen_by"
"""A space check's: the users the document names who would not see it there."""
RELATED = "relations"
"""The relations `relate` made, each with the other document (`RELATED_DOCUMENT`)."""
RELATED_DROPPED = "dropped"
"""The relations `relate` removed, as `RELATED`."""
RELATED_DOCUMENT = "document_id"
IDENTIFIERS = "identifiers"
"""The identifiers of contacts the facts signal found, each as `IDENTIFIER_KIND` and
`IDENTIFIER_VALUE` with the contact (`IDENTIFIER_CONTACT`)."""
FOREIGN_IDENTIFIERS = "foreign_identifiers"
"""Those of them that are a person's or a third party's here, as `IDENTIFIERS`."""
UNKNOWN_IDENTIFIERS = "unknown_identifiers"
"""Those of no contact, as `IDENTIFIERS` without one."""
IDENTIFIER_CONTACT = "contact_id"
IDENTIFIER_KIND = "kind"
IDENTIFIER_VALUE = "value"
IN_CODE = "in_code"  # whether a code on a page holds it
NEIGHBOURS = "neighbours"
"""The similar documents the neighbours signal found, each with its id (`NEIGHBOUR_DOCUMENT`)."""
NEIGHBOUR_DOCUMENT = "document_id"
KNOWN = "known"
"""The values the confirmed documents of the uploader carry, in the output of the neighbours and
the classifier signal."""
SOURCE_SIGNAL = "signal"
SOURCE_DOCUMENTS = "documents"
"""Of a candidate's source (`CandidateSource`): the similar documents that carry it."""
CONFIRMING = frozenset(
    {CHANGE_FIELDS[name] for name in (CONTACT, DOCUMENT_TYPE, TOPIC, TAGS, DOCUMENT_DATE)}
    | {CUSTOM_FIELDS}
)
"""Metadata a person confirms by changing it (as `Document.apply_changes` names it); a title
or a space alone does not, nor do tags set by hand alone (`documents.confirms`)."""
CLASSIFIER_LABELS = frozenset(CHANGE_FIELDS[name] for name in (CONTACT, DOCUMENT_TYPE, TOPIC, TAGS))
"""What the classifier learns from confirmed documents: the pipeline deriving them anew ends
the confirmation."""

_FIELD_PREFIX = "field:"


def field_key(id: FieldId) -> str:
    return f"{_FIELD_PREFIX}{id}"


def field_id_of(field: str) -> FieldId | None:
    """The field a check name `field:<id>` is about; None for the other checks (and for a
    malformed id)."""
    if not field.startswith(_FIELD_PREFIX):
        return None
    try:
        return FieldId(UUID(field.removeprefix(_FIELD_PREFIX)))
    except ValueError:
        return None


@dataclass(frozen=True, kw_only=True)
class CandidateSource:
    """What one signal says about a candidate: `names` whether it is sure enough to name it
    (it counts for the judge's rule), `score` its match, probability or share of the similar
    documents, `threshold` the score from which it names a value, `votes` of `of` similar
    documents (`documents`) that carry it and the highest `similarity` among them, the `quote`
    the language model gave, the `identifiers` (kinds) of the contact found in the text,
    whether its name or an alias stands in the text (`named_in_text`), and, for a personal
    space the language model proposes, whether its recipient is that space's user by their
    display name (`recipient`)."""

    signal: str  # the node: signal_llm, signal_classifier, signal_neighbours, signal_facts
    names: bool = False
    score: float | None = None
    threshold: float | None = None
    similarity: float | None = None
    votes: int | None = None
    of: int | None = None
    quote: str | None = None
    identifiers: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    named_in_text: bool = False
    recipient: bool = False

    def to_json(self) -> JsonObject:
        data: JsonObject = {SOURCE_SIGNAL: self.signal, "names": self.names}
        for key, number in (
            ("score", self.score),
            ("threshold", self.threshold),
            ("similarity", self.similarity),
        ):
            if number is not None:
                data[key] = round(number, 4)
        for key, value in (("votes", self.votes), ("of", self.of), ("quote", self.quote)):
            if value is not None:
                data[key] = value
        if self.identifiers:
            data["identifiers"] = list(self.identifiers)
        if self.documents:
            data[SOURCE_DOCUMENTS] = list(self.documents)
        if self.named_in_text:
            data["named_in_text"] = True
        if self.recipient:
            data["recipient"] = True
        return data

    @classmethod
    def from_json(cls, data: JsonValue) -> Self:
        if not isinstance(data, dict) or not isinstance(data.get(SOURCE_SIGNAL), str):
            raise ValidationError(f"invalid candidate source {data!r}")
        return cls(
            signal=str(data[SOURCE_SIGNAL]),
            names=data.get("names") is True,
            score=as_number(data.get("score")),
            threshold=as_number(data.get("threshold")),
            similarity=as_number(data.get("similarity")),
            votes=as_int(data.get("votes")),
            of=as_int(data.get("of")),
            quote=as_text(data.get("quote")),
            identifiers=as_texts(data.get("identifiers")),
            documents=as_texts(data.get(SOURCE_DOCUMENTS)),
            named_in_text=data.get("named_in_text") is True,
            recipient=data.get("recipient") is True,
        )


@dataclass(frozen=True, kw_only=True)
class Candidate:
    """A value the signals proposed for a field, best first: `value` as the check's (a contact
    or type id, a tag id) or None for a name that does not exist yet (`label`), with what each
    signal said, and whether a signal named another value against it (`contradicted`)."""

    value: JsonValue
    label: str
    sources: tuple[CandidateSource, ...] = ()
    contradicted: bool = False

    def to_json(self) -> JsonObject:
        return {
            "value": self.value,
            "label": self.label,
            "sources": [source.to_json() for source in self.sources],
            "contradicted": self.contradicted,
        }

    @classmethod
    def from_json(cls, data: JsonValue) -> Self:
        if not isinstance(data, dict) or not isinstance(data.get("label"), str):
            raise ValidationError(f"invalid candidate {data!r}")
        sources = data.get("sources")
        return cls(
            value=data.get("value"),
            label=str(data["label"]),
            sources=tuple(CandidateSource.from_json(item) for item in as_list(sources)),
            contradicted=data.get("contradicted") is True,
        )


@dataclass(frozen=True, kw_only=True)
class FieldCheck:
    """One field of a model's proposal and its check.

    - `reasons`: why the field is uncertain (or a remark on an OK one), with their codes;
      `reason` gives them in English. Entries from before codes have one as written.
    - `proposed`: what the model answered for the field, unchanged.
    - `evidence`: the excerpt the model quoted, if any.
    - `value`: the checked value as JSON (contact, type or topic id, tag ids, ISO date,
      field value), set if the field is OK; it was applied to the document.
    - `suggestion`: for an uncertain field, a value a person may accept as it is (an existing
      contact, a date or field value that is valid but not shown in the text).
    - `new_name`: the name of a contact or type the model proposed that does not exist; only
      an admin can create it.
    - `quote_shows_value`: whether the quoted passage itself shows the proposed value (a
      contact's name, the date, the amount), or only leads to it (a customer number for the
      contact, a passage for a yes/no field); None without a quote.
    - `locations`: where the quote stands on the pages of the archive PDF; none if it was not
      found there (or before this was recorded).
    - `candidates`: the values the signals proposed, best first, with their sources (the
      judge's checks; none in others, and in entries from before the signals).
    - `label`: the label the model gave for the value and whether the value stands by it
      (`labels.check_label`); for fields the model read a value for. A value apart from its
      label is only suggested (`.knowledge/architecture/label-check.md`); the other outcomes change
      nothing. None for other checks and entries from before it.
    - `unseen_by`: for the space, the users the document names (with medium or hard evidence)
      who would not see it where the check leads (ids only); none for other checks.
    """

    field: str
    outcome: Outcome
    confidence: float
    reasons: tuple[Reason, ...] = ()
    proposed: JsonValue = None
    evidence: str | None = None
    value: JsonValue = None
    suggestion: JsonValue = None
    new_name: str | None = None
    quote_shows_value: bool | None = None
    locations: tuple[Location, ...] = ()
    candidates: tuple[Candidate, ...] = ()
    label: LabelCheck | None = None
    unseen_by: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.outcome is Outcome.FAILED:
            raise ValidationError("a field is either OK or uncertain")
        if self.outcome is Outcome.UNCERTAIN and not self.reasons:
            raise ValidationError(f"uncertain field {self.field} needs a reason")
        if not 0 <= self.confidence <= 1:
            raise ValidationError(f"confidence must be between 0 and 1, got {self.confidence}")

    def suggested(self, reasons: tuple[Reason, ...]) -> FieldCheck:
        """This check with its value only suggested for `reasons`: uncertain, confidence 0.
        A check that did not pass keeps its suggestion."""
        return replace(
            self,
            outcome=Outcome.UNCERTAIN,
            confidence=0,
            reasons=reasons,
            suggestion=self.value if self.ok else self.suggestion,
            value=None,
        )

    @property
    def ok(self) -> bool:
        return self.outcome is Outcome.OK

    @property
    def reason(self) -> str | None:
        """The reasons in English (`Reason.text`), joined by "; "."""
        return text_of(self.reasons)

    def to_json(self) -> JsonObject:
        data: JsonObject = {
            "field": self.field,
            "outcome": self.outcome.value,
            "confidence": round(self.confidence, 4),
            "reason": self.reason,
            "reasons": reasons_to_json(self.reasons),
            "proposed": self.proposed,
            "evidence": self.evidence,
            "value": self.value,
            "suggestion": self.suggestion,
            "new_name": self.new_name,
            "quote_shows_value": self.quote_shows_value,
            "locations": locations_to_json(self.locations),
            "candidates": [candidate.to_json() for candidate in self.candidates],
            "label": None if self.label is None else self.label.to_json(),
        }
        if self.unseen_by:
            data[UNSEEN_BY] = list(self.unseen_by)
        return data

    @classmethod
    def from_json(cls, data: JsonValue) -> Self:
        if not isinstance(data, dict):
            raise ValidationError(f"invalid field check {data!r}")
        try:
            confidence = as_number(data["confidence"])
            if confidence is None:
                raise ValidationError(f"invalid confidence {data['confidence']!r}")
            return cls(
                field=str(data["field"]),
                outcome=Outcome(str(data["outcome"])),
                confidence=float(confidence),
                reasons=reasons_from_json(data.get("reasons"), as_text(data.get("reason"))),
                proposed=data.get("proposed"),
                evidence=as_text(data.get("evidence")),
                value=data.get("value"),
                suggestion=data.get("suggestion"),
                new_name=as_text(data.get("new_name")),
                quote_shows_value=as_bool(data.get("quote_shows_value")),
                locations=locations_from_json(data.get("locations")),
                candidates=_candidates(data.get("candidates")),
                label=LabelCheck.from_json(data.get("label")),
                unseen_by=tuple(str(item) for item in as_list(data.get(UNSEEN_BY))),
            )
        except (KeyError, ValueError) as error:
            raise ValidationError(f"invalid field check: {error}") from None


def node_reasons(checks: Iterable[FieldCheck]) -> tuple[Reason, ...]:
    """The reasons of `checks` as their node gives them: each about its built-in field
    (`Reason.field`); a custom field's name it already (`Reason.subject`)."""
    return tuple(
        reason if field_id_of(check.field) is not None else reason.for_field(check.field)
        for check in checks
        for reason in check.reasons
    )


def checks_to_json(checks: list[FieldCheck]) -> list[JsonValue]:
    return [check.to_json() for check in checks]


def checks_from_json(data: JsonValue) -> list[FieldCheck]:
    """The checks of a log entry's output (`fields`); none if there are none."""
    if not isinstance(data, list):
        return []
    return [FieldCheck.from_json(item) for item in data]


def checks_of(result: NodeResult) -> list[FieldCheck]:
    """The field checks of a node's result (`CHECKS`); none where it has none or they cannot be
    read."""
    try:
        return checks_from_json(result.output.get(CHECKS))
    except ValidationError:
        return []


def open_checks(result: NodeResult) -> list[FieldCheck]:
    """The checks of a result that are not OK, in their order: what it leaves to a person."""
    return [check for check in checks_of(result) if not check.ok]


def nothing_recognised(result: NodeResult) -> bool:
    """Whether the judge failed because no signal recognised anything (red,
    `NOTHING_RECOGNISED`; `.knowledge/architecture/judge.md`): a person classifies the document,
    deciding its open checks as those of an uncertain one."""
    return result.outcome is Outcome.FAILED and any(
        reason.code is ReasonCode.NOTHING_RECOGNISED for reason in result.reasons
    )


def open_fields(result: NodeResult) -> tuple[str, ...]:
    """The fields an uncertain result leaves to a person: its open checks by name, each once,
    in their order (`NodeState.open_fields`, the inbox's questions); none for any other
    result."""
    if result.outcome is not Outcome.UNCERTAIN:
        return ()
    return tuple(dict.fromkeys(check.field for check in open_checks(result)))


def _candidates(value: JsonValue) -> tuple[Candidate, ...]:
    return tuple(Candidate.from_json(item) for item in as_list(value))
