"""The table of `tests/contracts/document_queries.py` leaves out no criterion of `DocumentFilter`
and no `SortKey`, and exempts the search index only from what it does not hold.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import fields

from lekto.adapters.outbound.meilisearch.index import SORTED_BY, filter_expression
from lekto.core.domain.search import Visibility
from lekto.core.ports.repository import DocumentFilter, SortKey
from tests.contracts.document_queries import (
    DATABASE,
    EVERY,
    LIBRARY,
    NO_SEARCH,
    NO_VALUES,
    ROWS,
    TIES,
    UNPREPARED,
    Otherwise,
    Row,
)

NONE = DocumentFilter()


def criteria(filter: DocumentFilter) -> dict[str, object]:
    """The criteria `filter` asks, by their names."""
    return {
        item.name: value
        for item in fields(DocumentFilter)
        if (value := getattr(filter, item.name)) != getattr(NONE, item.name)
    }


def asked(rows: Iterable[Row]) -> set[str]:
    return {name for row in rows for name in criteria(row.filter)}


def sorted_by(rows: Iterable[Row]) -> set[SortKey]:
    return {row.order.key for row in rows if row.order is not None}


def test_every_criterion_and_every_order_has_a_row() -> None:
    declared = {item.name for item in fields(DocumentFilter)}
    assert len(declared) >= 31
    assert declared - asked(ROWS) == set()
    assert {(row.order.key, row.order.ascending) for row in ROWS if row.order is not None} == {
        (key, ascending) for key in SortKey for ascending in (False, True)
    }


def test_the_search_index_is_asked_every_criterion_and_order_it_holds() -> None:
    """What only rows the index is not asked name, its adapter does not translate either."""
    played = [row for row in ROWS if row.index is None or row.index.finds is not None]
    everything = Visibility(frozenset(), everything=True)
    exempt = [
        {name: value}
        for row in ROWS
        for name, value in criteria(row.filter).items()
        if name not in asked(played)
    ]
    assert exempt
    for criterion in exempt:
        alone = DocumentFilter(**criterion)  # type: ignore[arg-type]
        assert filter_expression(everything, alone) is None, criterion
    assert sorted_by(played) == set(SORTED_BY)


def test_the_rows_are_told_apart_and_name_documents_of_the_library() -> None:
    assert [name for name, count in Counter(row.name for row in ROWS).items() if count > 1] == []
    for row in ROWS:
        for finds in (row.finds, None if row.index is None else row.index.finds):
            assert finds is None or (set(finds) <= set(EVERY) and len(set(finds)) == len(finds))


def test_each_reason_the_index_is_not_asked_a_row_holds() -> None:
    exempt = [row for row in ROWS if row.index is not None and row.index.finds is None]
    held: Counter[Otherwise] = Counter()
    for row in exempt:
        assert row.index is not None
        held[row.index] += 1
        traits = [LIBRARY[name] for name in row.finds or ()]
        key = None if row.order is None else row.order.key
        if row.index is DATABASE:
            assert row.filter.beyond_index, row.name
        elif row.index is NO_SEARCH:
            assert criteria(row.filter).keys() & {"labelled", "dated", "ids"}, row.name
        elif row.index is UNPREPARED:
            assert row.finds is None, row.name
        elif row.index is NO_VALUES:
            assert key is SortKey.FIELD, row.name
        elif row.index is TIES:
            values = [item.came_in if key is SortKey.CREATED else item.dated for item in traits]
            assert len(set(values)) < len(values), row.name
        else:
            raise AssertionError(f"{row.name}: an unknown reason")
    assert set(held) == {DATABASE, NO_SEARCH, UNPREPARED, NO_VALUES, TIES}
