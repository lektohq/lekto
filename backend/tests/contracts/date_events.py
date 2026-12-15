"""Contract suite for the marks of `document.date_reached` in the unit of work
(`DateEventMarkRepository`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from datetime import date, timedelta

import pytest

from lekto.core.domain.errors import ConflictError
from lekto.core.domain.ids import DocumentId, FieldId, new_id
from lekto.core.ports.repository import DateColumn, DateEventMark, DateSource
from lekto.core.ports.unit_of_work import UnitOfWorkFactory
from tests import builders
from tests.contracts.unit_of_work import owner_with_space

DAY = date(2027, 3, 17)
NEXT = DAY + timedelta(days=1)


async def two_documents(uow_factory: UnitOfWorkFactory) -> tuple[DocumentId, DocumentId]:
    owner, space = await owner_with_space(uow_factory)
    one, two = (builders.document(owner, space, content=str(n)) for n in range(2))
    async with uow_factory() as uow:
        await uow.documents.add(one)
        await uow.documents.add(two)
        await uow.commit()
    return one.id, two.id


class DateEventMarkRepositoryContract:
    async def test_the_marks_are_kept_by_document_date_and_day(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """The document date, a date or the start of a period, the end of a period: each its
        own; one kept twice stays one; `within` takes both of its days."""
        one, two = await two_documents(uow_factory)
        field = FieldId(new_id())
        marks = [
            DateEventMark(one, DateSource(), DAY),
            DateEventMark(one, DateSource(field), DAY),
            DateEventMark(one, DateSource(field, end=True), DAY),
            DateEventMark(one, DateSource(field), NEXT),
            DateEventMark(two, DateSource(field), DAY),
            DateEventMark(two, DateSource(), DAY - timedelta(days=1)),
        ]
        async with uow_factory() as uow:
            await uow.date_event_marks.add(marks[:4])
            await uow.date_event_marks.add([])
            await uow.commit()
        async with uow_factory() as uow:
            await uow.date_event_marks.add(marks[2:])  # two of them again
            assert await uow.date_event_marks.within(DAY, NEXT) == set(marks[:5])
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.date_event_marks.within(DAY, NEXT) == set(marks[:5])
            assert await uow.date_event_marks.within(NEXT, NEXT) == {marks[3]}
            assert await uow.date_event_marks.within(date.min, date.max) == set(marks)
            assert await uow.date_event_marks.within(NEXT + timedelta(days=1), date.max) == set()

    async def test_the_marks_keep_the_own_date_they_were_made_for(
        self, uow_factory: UnitOfWorkFactory
    ) -> None:
        """The resubmission and the retention date are sources of their own, apart from the
        document date."""
        one, _ = await two_documents(uow_factory)
        marks = [DateEventMark(one, DateSource(column=column), DAY) for column in DateColumn]
        async with uow_factory() as uow:
            await uow.date_event_marks.add(marks)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.date_event_marks.within(DAY, DAY) == set(marks)
            assert {mark.source.column for mark in marks} == set(DateColumn)

    async def test_the_marks_before_a_day_go(self, uow_factory: UnitOfWorkFactory) -> None:
        one, two = await two_documents(uow_factory)
        marks = [
            DateEventMark(one, DateSource(), DAY - timedelta(days=1)),
            DateEventMark(two, DateSource(), DAY - timedelta(days=1)),
            DateEventMark(one, DateSource(), DAY),
        ]
        async with uow_factory() as uow:
            await uow.date_event_marks.add(marks)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.date_event_marks.purge(before=DAY) == 2
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.date_event_marks.within(date.min, date.max) == {marks[2]}
            assert await uow.date_event_marks.purge(before=DAY) == 0

    async def test_a_mark_goes_with_its_document(self, uow_factory: UnitOfWorkFactory) -> None:
        one, two = await two_documents(uow_factory)
        async with uow_factory() as uow:
            await uow.date_event_marks.add(
                [DateEventMark(one, DateSource(), DAY), DateEventMark(two, DateSource(), DAY)]
            )
            await uow.commit()
        async with uow_factory() as uow:
            await uow.documents.remove(one)
            await uow.commit()
        async with uow_factory() as uow:
            assert await uow.date_event_marks.within(DAY, DAY) == {
                DateEventMark(two, DateSource(), DAY)
            }

    async def test_a_mark_needs_its_document(self, uow_factory: UnitOfWorkFactory) -> None:
        with pytest.raises(ConflictError):
            async with uow_factory() as uow:
                await uow.date_event_marks.add(
                    [DateEventMark(DocumentId(new_id()), DateSource(), DAY)]
                )
                await uow.commit()
