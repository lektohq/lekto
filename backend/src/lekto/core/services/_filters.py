"""Checks of a document filter that need the repository."""

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.fields import FieldType
from lekto.core.domain.reasons import ReasonCode, because
from lekto.core.domain.users import User
from lekto.core.ports.repository import DocumentFilter
from lekto.core.ports.unit_of_work import UnitOfWork
from lekto.core.services._access import check_fact_filter

DATED_TYPES = frozenset({FieldType.DATE, FieldType.PERIOD})
"""The types of the fields whose values a filter compares with a period."""


async def check_filter(uow: UnitOfWork, user: User, filter: DocumentFilter) -> None:
    """Whether `user` may find documents by `filter`, and it fits the fields, before it lists,
    searches, counts or streams them: only admins find documents by a person's facts
    (`_access.check_fact_filter`, PermissionDeniedError), and a period of field values compares
    a field with dates or periods (`_check_field_values`, ValidationError)."""
    check_fact_filter(user, filter)
    await _check_field_values(uow, filter)


async def _check_field_values(uow: UnitOfWork, filter: DocumentFilter) -> None:
    """ValidationError if `filter` compares the values of a field that is missing or holds no
    dates or periods (`DocumentFilter.field_values`)."""
    if filter.field is None or filter.field_values is None:
        return
    definition = await uow.fields.find(filter.field)
    if definition is None or definition.data_type not in DATED_TYPES:
        raise ValidationError(because(ReasonCode.FIELD_FILTER_NOT_DATED))
