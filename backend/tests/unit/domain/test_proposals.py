"""A proposal is one per kind and name; who proposes it again joins it, a rejected one opens
again, and only an open one is rejected (`domain.proposals`)."""

from datetime import timedelta

import pytest

from lekto.core.domain.errors import ConflictError, ValidationError
from lekto.core.domain.ids import DocumentId, UserId, new_id
from lekto.core.domain.proposals import (
    MAX_NOTE,
    MAX_PROPOSAL_DOCUMENTS,
    PROPOSAL_KIND,
    Proposal,
    ProposalKind,
    ProposalStatus,
    proposal_right,
)
from lekto.core.domain.reasons import ReasonCode
from lekto.core.domain.rights import TokenRight
from tests.builders import NOW

LATER = NOW + timedelta(hours=1)


def _document() -> DocumentId:
    return DocumentId(new_id())


def _user() -> UserId:
    return UserId(new_id())


def _proposal(name: str = "  Muster Verkehrsbetriebe ") -> Proposal:
    return Proposal.create(
        kind=ProposalKind.CONTACT, name=name, document=_document(), user=_user(), now=NOW
    )


def test_a_proposal_is_its_name_on_one_line_regardless_of_case() -> None:
    proposal = _proposal()
    assert proposal.name == "Muster Verkehrsbetriebe"
    assert proposal.key == _proposal("muster verkehrsbetriebe").key
    assert proposal.status is ProposalStatus.OPEN
    with pytest.raises(ValidationError):
        _proposal("   ")


def test_who_proposes_it_again_joins_it_once_per_document() -> None:
    proposal = _proposal()
    first = proposal.documents[0]
    other, by = _document(), _user()
    assert proposal.propose(other, by, LATER) is False  # open already: nobody hears again
    assert proposal.propose(first.document_id, by, LATER) is False
    assert [item.document_id for item in proposal.documents] == [first.document_id, other]
    assert proposal.at(first.document_id) == first  # who proposed it there first stays
    assert proposal.proposers == {first.user_id, by}


def test_a_rejected_one_keeps_its_note_until_it_is_proposed_again() -> None:
    proposal = _proposal()
    decider = _user()
    proposal.reject(decider, "  We have it as “Example Utilities Ltd”. ", LATER)
    assert proposal.status is ProposalStatus.REJECTED
    assert proposal.note == "We have it as “Example Utilities Ltd”."
    assert (proposal.decided_by, proposal.decided_at) == (decider, LATER)
    with pytest.raises(ConflictError) as refused:
        proposal.reject(decider, "", LATER)
    assert refused.value.reason is not None
    assert refused.value.reason.code is ReasonCode.PROPOSAL_DECIDED

    first = proposal.documents[0]
    again = _document()
    assert proposal.propose(again, _user(), LATER) is True
    assert (proposal.status, proposal.note) == (ProposalStatus.OPEN, "")
    assert (proposal.decided_by, proposal.decided_at) == (None, None)
    # Its documents wait still: they keep it.
    assert [item.document_id for item in proposal.documents] == [first.document_id, again]


def test_creating_the_name_settles_it_once_also_after_a_rejection() -> None:
    proposal = _proposal()
    proposal.reject(_user(), "No", NOW)
    made, decider = new_id(), _user()
    proposal.settle(made, decider, LATER)
    assert proposal.status is ProposalStatus.DONE
    assert (proposal.made_id, proposal.decided_by, proposal.note) == (made, decider, "")
    with pytest.raises(ConflictError):
        proposal.settle(new_id(), decider, LATER)
    with pytest.raises(ConflictError):
        proposal.reject(decider, "", LATER)
    # Its name went since (renamed or deleted): proposed again, it begins anew, with the new
    # document alone (the name was set in the others).
    again, by = _document(), _user()
    assert proposal.propose(again, by, LATER) is True
    assert proposal.made_id is None
    assert [(item.document_id, item.user_id) for item in proposal.documents] == [(again, by)]


def test_the_note_and_the_documents_have_a_limit() -> None:
    proposal = _proposal()
    with pytest.raises(ValidationError) as refused:
        proposal.reject(_user(), "x" * (MAX_NOTE + 1), NOW)
    assert refused.value.reason is not None
    assert refused.value.reason.code is ReasonCode.INPUT_TOO_LONG
    assert proposal.status is ProposalStatus.OPEN
    for _ in range(MAX_PROPOSAL_DOCUMENTS - 1):
        proposal.propose(_document(), _user(), NOW)
    with pytest.raises(ValidationError):
        proposal.propose(_document(), _user(), NOW)
    assert len(proposal.documents) == MAX_PROPOSAL_DOCUMENTS


def test_who_may_create_the_kind_decides_it() -> None:
    assert ProposalKind.CONTACT.right is TokenRight.MANAGE_CONTACTS_CREATE
    assert ProposalKind.DOCUMENT_TYPE.right is TokenRight.MANAGE_DOCUMENT_TYPES_CREATE
    assert ProposalKind.TAG.right is TokenRight.MANAGE_TAGS_CREATE
    assert proposal_right({PROPOSAL_KIND: "tag"}) is TokenRight.MANAGE_TAGS_CREATE
    assert proposal_right({PROPOSAL_KIND: "space"}) is TokenRight.ADMIN_MANAGE
    assert proposal_right({}) is TokenRight.ADMIN_MANAGE
