"""Checks of a document filter that need the repository."""

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldType
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork

DATED_TYPES = frozenset({FieldType.DATE, FieldType.PERIOD})
"""The types of the fields whose values a filter compares with a period."""


async def check_field_values(uow: UnitOfWork, filter: DocumentFilter) -> None:
    """ValidationError if `filter` compares the values of a field that is missing or holds no
    dates or periods (`DocumentFilter.field_values`)."""
    if filter.field is None or filter.field_values is None:
        return
    definition = await uow.fields.find(filter.field)
    if definition is None or definition.data_type not in DATED_TYPES:
        raise ValidationError(because(ReasonCode.FIELD_FILTER_NOT_DATED))
