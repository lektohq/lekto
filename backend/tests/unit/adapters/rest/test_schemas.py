"""JSON forms of field values; enums of the API.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-rest.md`."""

import pkgutil
from collections import defaultdict
from collections.abc import Hashable
from dataclasses import fields
from datetime import date
from decimal import Decimal
from enum import StrEnum
from importlib import import_module
from typing import get_args

import pytest
from pydantic import BaseModel

from lekto.adapters.inbound import schemas as shared
from lekto.adapters.inbound.rest import schemas
from lekto.adapters.inbound.rest.params import DocumentListSort, DocumentSort, order_of
from lekto.adapters.inbound.rest.schemas.automation import LanesOut, VerdictsOut
from lekto.adapters.inbound.rest.schemas.documents import ReprocessNode
from lekto.adapters.inbound.rest.schemas.inbox import ResumeNode, Signal
from lekto.adapters.inbound.rest.schemas.jobs import KindSummaryOut
from lekto.adapters.inbound.rest.schemas.lenses import LensFilterBody, LensFilterOut
from lekto.adapters.inbound.rest.schemas.push import Locale, NoticeKind, PushPreferencesOut
from lekto.adapters.inbound.schemas import MoneyValue, PeriodValue, field_json
from lekto.core.domain.documents import REPROCESSABLE_NODES, RESUMABLE_NODES
from lekto.core.domain.fields import Money, Url
from lekto.core.domain.first_runs import Verdict
from lekto.core.domain.ids import UserId, new_id
from lekto.core.domain.jobs import JobState
from lekto.core.domain.lenses import JSON_NAMES, LensFilter, LensSort
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import SIGNALS, Lane, Node
from lekto.core.domain.push import DEFAULT_KINDS, LOCALES, PushPreferences
from lekto.core.services.push import PushChoice


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("5.335E+7"), "53350000"),
        (Decimal("1E+2"), "100"),
        (Decimal("12.50"), "12.50"),
        (Decimal("-0.001"), "-0.001"),
        (Decimal("7"), "7"),
    ],
)
def test_numbers_are_written_in_plain_notation(value: Decimal, expected: str) -> None:
    assert field_json(value) == expected


def test_amounts_are_written_in_plain_notation() -> None:
    assert field_json(Money(Decimal("5.335E+7"), "EUR")) == MoneyValue(
        amount="53350000", currency="EUR"
    )
    assert field_json(Money(Decimal("84.20"), "EUR")) == MoneyValue(amount="84.20", currency="EUR")


def test_other_types_keep_their_form() -> None:
    assert field_json("text") == "text"
    assert field_json(True) is True
    assert field_json(Url("https://example.org/x")) == "https://example.org/x"
    assert field_json(date(2026, 3, 31)) == "2026-03-31"


def test_periods_are_their_start_and_end() -> None:
    assert field_json(Period.month(2026, 9)) == PeriodValue(
        start=date(2026, 9, 1), end=date(2026, 9, 30)
    )


def test_the_enums_of_the_api_are_built_from_the_core() -> None:
    """A value the core adds reaches the API, not a 500."""
    assert [signal.value for signal in Signal] == [node.value for node in Node if node in SIGNALS]
    assert [node.value for node in ReprocessNode] == [node.value for node in REPROCESSABLE_NODES]
    assert [node.value for node in ResumeNode] == [node.value for node in RESUMABLE_NODES]
    assert set(get_args(NoticeKind)) == {kind.value for kind in DEFAULT_KINDS}
    assert get_args(Locale) == LOCALES
    choice = PushChoice(PushPreferences(id=UserId(new_id())), DEFAULT_KINDS)
    every = PushPreferencesOut.of(choice)
    assert set(every.kinds) == set(every.offered) == {kind.value for kind in DEFAULT_KINDS}


@pytest.mark.parametrize(
    ("model", "beside", "counted"),
    [
        (LanesOut, set(), set(Lane)),
        (VerdictsOut, set(), set(Verdict) - {Verdict.EARLY}),  # counted apart
        (KindSummaryOut, {"kind"}, set(JobState)),
    ],
)
def test_counts_in_fields_of_their_own_name_every_value(
    model: type[BaseModel], beside: set[str], counted: set[StrEnum]
) -> None:
    """Counts by an enumeration whose values need a text each are fields: one for each value."""
    assert set(model.model_fields) - beside == {value.value for value in counted}


EQUAL = {
    # Each says why it asks for the password.
    ("OidcLinkBegin", "TotpBegin"),
    # A person's identifier, of a few kinds only.
    ("PersonIdentifierIn", "RefIn"),
    # What webhooks send: a rule beside the things of a document.
    ("Named", "SentRule"),
}
"""Models with the same fields that stay apart."""


def test_no_two_models_have_the_same_fields() -> None:
    """Each is a type of its own in a generated client; one model serves both."""
    modules = [
        shared,
        *(
            import_module(f"{schemas.__name__}.{m.name}")
            for m in pkgutil.iter_modules(schemas.__path__)
        ),
    ]
    found: dict[Hashable, set[str]] = defaultdict(set)
    for module in modules:
        for name, model in vars(module).items():
            if (
                isinstance(model, type)
                and issubclass(model, BaseModel)
                and model.__module__ == module.__name__
                and "[" not in model.__name__  # a generic one with its types, the base of another
                and model.model_fields
            ):
                shape = [
                    (key, str(field.annotation), field.is_required(), str(field.metadata))
                    for key, field in model.model_fields.items()
                ]
                strict = model.model_config.get("extra")
                found[(strict, *sorted(shape))].add(name)
    assert len(found) > 100
    assert {tuple(sorted(names)) for names in found.values() if len(names) > 1} == EQUAL


def test_the_sorts_of_list_and_search_are_a_lens_s() -> None:
    """Built from `LensSort`: a key the lenses gain reaches the list and the search."""
    lens = [sort.value for sort in LensSort if sort is not LensSort.RELEVANCE]
    assert [sort.value for sort in DocumentListSort] == lens
    assert [sort.value for sort in DocumentSort] == [key for key in lens if "field" not in key]
    assert order_of("-title").ascending is False


def test_the_api_names_the_filters_of_a_lens_as_a_preset_does() -> None:
    """`JSON_NAMES` says where the API's name is another; no filter of a lens is missing in it."""
    names = {JSON_NAMES.get(item.name, item.name) for item in fields(LensFilter)}
    assert set(LensFilterBody.model_fields) == names
    assert set(LensFilterOut.model_fields) == {*names, "conditions_ref"}
