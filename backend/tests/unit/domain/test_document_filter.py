"""The filter of a query of documents (`ports.repository.DocumentFilter`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-domain.md`."""

from datetime import date

import pytest

from lekto.core.domain.ids import FieldId, new_id
from lekto.core.domain.periods import Period
from lekto.core.ports.repository import DocumentFilter


def test_the_ids_are_id_references() -> None:
    """As `id_reference` makes them: SQL asks `LIKE '%…'`, the memory adapter `endswith`."""
    assert DocumentFilter(ids=frozenset({"a1b2c3d4", "0" * 32})).ids
    for wrong in ("%", "a1b2_3d4", "A1B2C3D4", "a1b2-c3d4", "a1b2", "x" * 32):
        with pytest.raises(ValueError, match="id"):
            DocumentFilter(ids=frozenset({wrong}))


def test_a_period_of_field_values_names_its_field() -> None:
    period = Period.between(date(2026, 1, 1), None)
    field = FieldId(new_id())
    assert DocumentFilter(field=field, field_values=period).field_values == period
    with pytest.raises(ValueError, match="a period of field values in a filter names its field"):
        DocumentFilter(field_values=period)
