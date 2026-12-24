"""The relation between two documents: which one refers to the other."""

from datetime import UTC, date, datetime
from typing import get_args
from zoneinfo import ZoneInfo

import pytest

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import DocumentId, FieldId, new_id
from lekto.core.domain.json_value import JsonObject
from lekto.core.domain.relations import (
    Evidence,
    EvidenceKind,
    FactEvidence,
    LetterDateEvidence,
    MailEvidence,
    PeriodEvidence,
    Relation,
    RelationOrigin,
    RelationState,
    TargetEvidence,
    evidence_from_json,
    evidence_to_json,
    ordered,
)
from tests.builders import NOW


def test_the_newer_refers_to_the_older() -> None:
    a, b = DocumentId(new_id()), DocumentId(new_id())
    early, late = datetime(2026, 1, 1, tzinfo=NOW.tzinfo), datetime(2026, 6, 1, tzinfo=NOW.tzinfo)
    # By the document date first, else when they came in.
    assert ordered((a, date(2026, 6, 20), early), (b, date(2026, 1, 31), late), UTC) == (a, b)
    assert ordered((a, None, early), (b, None, late), UTC) == (b, a)
    # The day it came in counts in the zone: half past midnight in Berlin is the day before in UTC.
    berlin = ZoneInfo("Europe/Berlin")
    night = (a, None, datetime(2026, 10, 14, 22, 30, tzinfo=UTC))
    letter = (b, date(2026, 10, 14), datetime(2026, 10, 16, 8, tzinfo=UTC))
    assert ordered(night, letter, berlin) == (a, b)
    assert ordered(night, letter, UTC) == (b, a)


def test_a_document_does_not_refer_to_itself() -> None:
    document = DocumentId(new_id())
    with pytest.raises(ValidationError, match="refer to itself"):
        Relation(
            newer=document,
            older=document,
            origin=RelationOrigin.PERSON,
            state=RelationState.SET,
            created_at=NOW,
        )


@pytest.mark.parametrize(
    ("evidence", "stored"),
    [
        (MailEvidence("<1@example.org>", "Rechnung"), {"message_id": "<1@example.org>"}),
        (FactEvidence(IdentifierKind.INVOICE_NUMBER, "4711"), {"fact_kind": "invoice_number"}),
        (
            TargetEvidence(FactEvidence(IdentifierKind.CONTRACT_NUMBER, "V-1")),
            {"kind": "target", "fact_kind": "contract_number", "value": "V-1"},
        ),
        (TargetEvidence(since=date(2026, 1, 1)), {"kind": "target", "date": "2026-01-01"}),
        (TargetEvidence(), {"kind": "target"}),
        (PeriodEvidence(FieldId(new_id()), "2026-09"), {"period": "2026-09"}),
        (LetterDateEvidence(date(2026, 6, 18)), {"date": "2026-06-18"}),
    ],
    ids=lambda value: value.kind if hasattr(value, "kind") else "",
)
def test_evidence_is_read_back_as_it_was_stored(evidence: Evidence, stored: JsonObject) -> None:
    kept = evidence_to_json(evidence)
    assert kept.items() >= {"kind": evidence.kind.value, **stored}.items()
    assert evidence_from_json(kept) == evidence


@pytest.mark.parametrize(
    "stored",
    [
        {},
        {"kind": "thread"},
        {"kind": "fact", "value": "4711"},
        {"kind": "fact", "fact_kind": "gone", "value": "4711"},
        {"kind": "period", "field_id": "x", "period": "2026-09"},
        {"kind": "letter_date", "date": "soon"},
    ],
)
def test_evidence_nobody_can_read_is_none(stored: JsonObject) -> None:
    assert evidence_from_json(stored) is None


def test_every_kind_of_evidence_is_read() -> None:
    assert {kind.value for kind in EvidenceKind} == {
        evidence.kind.value for evidence in get_args(Evidence.__value__)
    }
    assert evidence_to_json(None) == {}
