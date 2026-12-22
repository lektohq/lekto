"""The references of the in-memory rows (`REFERENCES`) and the cases of `CascadeContract`."""

from lekto.adapters.outbound.memory.references import REFERENCES, OnDelete
from lekto.core.ports.repository import UserRepository
from tests.contracts.cascades import NOT_RUN, SCENES, cascades, cases


def test_every_cascade_has_a_case_or_a_reason() -> None:
    read = [item for item in REFERENCES if item.on_delete is OnDelete.CASCADE]
    without = [name for name in cascades() if name not in cases()]
    assert len(read) == len(cascades()) == len(cases()) + len(without)
    assert sorted(SCENES) == sorted(cases())
    # Each reason holds for a cascade, and each cascade without a case has one.
    assert {cascades()[name].target.name for name in without} == set(NOT_RUN)


def test_no_port_removes_a_user() -> None:
    assert not hasattr(UserRepository, "remove")
