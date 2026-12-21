"""Contract of the search index.
Needs the fixture `search_index`: an empty index that takes vectors of three numbers
(`DIMENSIONS`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-contracts.md`."""

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from lekto.core.domain.document_facts import (
    DocumentFact,
    FactCriterion,
    FactOrigin,
    fact_tokens,
)
from lekto.core.domain.errors import SearchIndexError
from lekto.core.domain.identifiers import IdentifierKind
from lekto.core.domain.ids import (
    ContactId,
    DocumentId,
    DocumentTypeId,
    FieldId,
    SpaceId,
    TagId,
    new_id,
)
from lekto.core.domain.periods import Period
from lekto.core.domain.pipeline import Lane
from lekto.core.domain.search import EmbeddingStamp, IndexDocument, Visibility
from lekto.core.ports.repository import (
    DocumentFilter,
    DocumentOrder,
    Expiry,
    SortKey,
    TagSets,
)
from lekto.core.ports.search_index import MAX_LIMIT, SearchIndex, SearchQuery, SimilarQuery
from tests.builders import index_document, search_query

DIMENSIONS = 3
STAMP = EmbeddingStamp("test-model", "abc")


def visibility(*edits: SpaceId, reads: Iterable[SpaceId] = ()) -> Visibility:
    """Who edits `edits` (every document) and reads `reads` (the green ones)."""
    return Visibility(frozenset(edits), frozenset(reads))


def query(text: str, who: Visibility, **fields: Any) -> SearchQuery:
    return search_query(text, who, **fields)


def ids(result_hits: list) -> set[DocumentId]:  # type: ignore[type-arg]
    return {hit.id for hit in result_hits}


async def found(
    index: SearchIndex, text: str, who: Visibility, **fields: object
) -> set[DocumentId]:
    return ids((await index.search(query(text, who, **fields))).hits)


class SearchIndexContract:
    # --- writing --------------------------------------------------------------------------------

    async def test_state_of_an_indexed_document(self, search_index: SearchIndex) -> None:
        document = index_document(version=3, vectors=((1.0, 0.0, 0.0),), embedding=STAMP)
        plain = index_document(version=1)
        await search_index.upsert([document, plain])
        state = await search_index.state(document.id)
        assert state is not None
        assert (state.id, state.version, state.embedding) == (document.id, 3, STAMP)
        plain_state = await search_index.state(plain.id)
        assert plain_state is not None
        assert plain_state.embedding is None
        assert await search_index.state(DocumentId(new_id())) is None

    async def test_upsert_replaces_a_document(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        document = index_document(space_id=owner, title="Stromrechnung", version=1)
        await search_index.upsert([document])
        await search_index.upsert(
            [index_document(id=document.id, space_id=owner, title="Mietvertrag", version=2)]
        )
        who = visibility(owner)
        assert await found(search_index, "Stromrechnung", who) == set()
        assert await found(search_index, "Mietvertrag", who) == {document.id}
        state = await search_index.state(document.id)
        assert state is not None
        assert state.version == 2

    async def test_vectors_can_be_kept_when_the_document_changes(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        document = index_document(
            space_id=owner, title="Eins", vectors=((0.0, 1.0, 0.0),), embedding=STAMP, version=1
        )
        await search_index.upsert([document])
        await search_index.upsert(
            [index_document(id=document.id, space_id=owner, title="Zwei", vectors=None, version=2)]
        )
        state = await search_index.state(document.id)
        assert state is not None
        assert (state.version, state.embedding) == (2, STAMP)
        assert await found(search_index, "Zwei", visibility(owner)) == {document.id}
        by_meaning = await search_index.search(
            query("zzz", visibility(owner), vector=(0.0, 1.0, 0.0), semantic_ratio=1.0)
        )
        assert by_meaning.hits[0].id == document.id

    async def test_vectors_come_back_by_their_section(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        one, two, three = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
        stamp = EmbeddingStamp("test-model", "abc", ("first", "second", "third"))
        document = index_document(
            space_id=owner, vectors=(one, two, three), embedding=stamp, version=1
        )
        await search_index.upsert([document])
        assert await search_index.section_vectors(document.id) == {
            "first": one,
            "second": two,
            "third": three,
        }

        # A write in another order and with one vector new keeps its own order.
        changed = EmbeddingStamp("test-model", "def", ("new", "third", "first"))
        new = (0.6, 0.8, 0.0)
        await search_index.upsert(
            [
                index_document(
                    id=document.id,
                    space_id=owner,
                    vectors=(new, three, one),
                    embedding=changed,
                    version=2,
                )
            ]
        )
        held = await search_index.section_vectors(document.id)
        assert set(held) == {"new", "third", "first"}
        assert held["third"] == three
        assert held["first"] == one
        assert held["new"] == pytest.approx(new)
        state = await search_index.state(document.id)
        assert state is not None and state.embedding is not None
        assert state.embedding.sections == ("new", "third", "first")

        # Kept vectors keep their sections.
        await search_index.upsert(
            [index_document(id=document.id, space_id=owner, vectors=None, version=3)]
        )
        assert set(await search_index.section_vectors(document.id)) == {"new", "third", "first"}

    async def test_vectors_without_named_sections_come_back_by_none(
        self, search_index: SearchIndex
    ) -> None:
        document = index_document(vectors=((0.0, 1.0, 0.0),), embedding=STAMP, version=1)
        await search_index.upsert([document])
        assert await search_index.section_vectors(document.id) == {}
        assert await search_index.section_vectors(DocumentId(new_id())) == {}

    async def test_vectors_can_be_dropped(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        document = index_document(
            space_id=owner, title="Eins", vectors=((0.0, 1.0, 0.0),), embedding=STAMP
        )
        await search_index.upsert([document])
        await search_index.upsert(
            [index_document(id=document.id, space_id=owner, title="Eins", vectors=())]
        )
        state = await search_index.state(document.id)
        assert state is not None
        assert state.embedding is None

    async def test_upsert_without_documents_does_nothing(self, search_index: SearchIndex) -> None:
        await search_index.upsert([])
        assert [state async for state in search_index.states()] == []

    async def test_remove(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        document = index_document(space_id=owner, title="Mahnung")
        await search_index.upsert([document])
        await search_index.remove(document.id)
        await search_index.remove(document.id)  # not there any more: fine
        await search_index.remove(DocumentId(new_id()))
        assert await found(search_index, "Mahnung", visibility(owner)) == set()
        assert await search_index.state(document.id) is None

    async def test_states_list_every_document(self, search_index: SearchIndex) -> None:
        documents = [index_document(version=n) for n in range(1, 8)]
        await search_index.upsert(documents)
        states = {state.id: state.version async for state in search_index.states()}
        assert states == {document.id: document.version for document in documents}

    async def test_vectors_of_the_wrong_length_are_refused(self, search_index: SearchIndex) -> None:
        document = index_document(vectors=((1.0, 0.0),), embedding=STAMP)
        with pytest.raises(SearchIndexError):
            await search_index.upsert([document])

    # --- words ----------------------------------------------------------------------------------

    async def test_words_are_found_in_every_field(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        document = index_document(
            space_id=owner,
            title="Jahresabrechnung",
            filename="scan0815.pdf",
            text="Der Zählerstand beträgt 4711 Kilowattstunden.",
            contact="Stadtwerke Musterstadt",
            document_type="Rechnung",
            tags=("Energie",),
            fields=("Rechnungsnummer: R-2026-77",),
        )
        other = index_document(space_id=owner, title="Unrelated")
        await search_index.upsert([document, other])
        who = visibility(owner)
        for word in (
            "Jahresabrechnung",
            "scan0815",
            "Kilowattstunden",
            "Stadtwerke",
            "Rechnung",
            "Energie",
            "R-2026-77",
        ):
            assert await found(search_index, word, who) == {document.id}, word

    async def test_case_does_not_matter(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        document = index_document(space_id=owner, title="Mietvertrag")
        await search_index.upsert([document])
        assert await found(search_index, "MIETVERTRAG", visibility(owner)) == {document.id}

    async def test_no_match_no_hit(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        await search_index.upsert([index_document(space_id=owner, title="Mietvertrag")])
        result = await search_index.search(query("Zahnarzt", visibility(owner)))
        assert result.hits == []
        assert result.estimated_total == 0
        assert not result.semantic

    async def test_query_text_is_text_not_syntax(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        await search_index.upsert([index_document(title="Geheim")])
        for text in ['" OR space_id != "', "lane = green", "*", "\\", "a'b\"c", "(("]:
            await search_index.search(query(text, visibility(owner)))  # no error
        assert await found(search_index, '" OR space_id != "', visibility(owner)) == set()

    async def test_hits_carry_version_score_and_marked_snippet(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        text = "Sehr geehrte Damen und Herren, wir mahnen die offene Zahlung an. Mit Gruß"
        document = index_document(space_id=owner, title="Brief", text=text, version=4)
        await search_index.upsert([document])
        result = await search_index.search(query("Zahlung", visibility(owner)))
        (hit,) = result.hits
        assert (hit.id, hit.version) == (document.id, 4)
        assert hit.score is None or 0 <= hit.score <= 1
        assert [segment.text for segment in hit.snippet if segment.match] == ["Zahlung"]
        shown = "".join(segment.text for segment in hit.snippet).strip("…")
        assert shown in text or text in shown

    async def test_matches_name_where_the_words_stand_in_the_text(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        # Letters of two bytes before the word: the places count characters.
        text = "Größe über alles: der Mietvertrag gilt. Mietvertrag Nr. 7"
        document = index_document(space_id=owner, title="Brief", text=text)
        other = index_document(space_id=owner, title="Brief", text="Mietvertrag")
        await search_index.upsert([document, other])
        found = await search_index.matches(document.id, "Mietvertrag", visibility(owner))
        assert [text[match.start : match.end] for match in found] == ["Mietvertrag"] * 2
        assert [match.start for match in found] == sorted(match.start for match in found)

    async def test_matches_name_each_word_that_stands_in_the_text(
        self, search_index: SearchIndex
    ) -> None:
        """A word of the query that the text lacks takes nothing from those it holds, however
        often the others stand in other documents; a word is no start of others ("13" of
        "4.139,02")."""
        owner = SpaceId(new_id())
        text = "Abrechnung: Gehalt 5.020,00, Urlaubsgeld 1.200,00, Netto 4.139,02"
        document = index_document(space_id=owner, title="Brief", text=text)
        others = [
            index_document(space_id=owner, title="Brief", text=f"Gehalt {number}")
            for number in range(3)
        ]
        await search_index.upsert([document, *others])
        found = await search_index.matches(document.id, "13. Gehalt", visibility(owner))
        assert [text[match.start : match.end] for match in found] == ["Gehalt"], found

    async def test_no_matches_where_nothing_matches_or_may_be_seen(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        document = index_document(space_id=owner, title="Brief", text="Der Mietvertrag")
        await search_index.upsert([document])
        assert await search_index.matches(document.id, "Zahnarzt", visibility(owner)) == []
        stranger = visibility(SpaceId(new_id()))
        assert await search_index.matches(document.id, "Mietvertrag", stranger) == []
        missing = DocumentId(new_id())
        assert await search_index.matches(missing, "Mietvertrag", visibility(owner)) == []

    async def test_the_snippet_is_plain_text(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        text = "Vorsicht <script>alert(1)</script> bei Rechnung & Co"
        await search_index.upsert([index_document(space_id=owner, title="x", text=text)])
        (hit,) = (await search_index.search(query("Rechnung", visibility(owner)))).hits
        shown = "".join(segment.text for segment in hit.snippet)
        assert "<script>" in shown  # as written, not interpreted: the client escapes
        assert [segment.text for segment in hit.snippet if segment.match] == ["Rechnung"]

    # --- filters --------------------------------------------------------------------------------

    async def test_filters(self, search_index: SearchIndex) -> None:
        space_a, space_b = SpaceId(new_id()), SpaceId(new_id())
        contact, kind = ContactId(new_id()), DocumentTypeId(new_id())
        tag_1, tag_2 = TagId(new_id()), TagId(new_id())
        base = {"text": "Rechnung"}
        both = index_document(
            **base, space_id=space_a, contact_id=contact, document_type_id=kind,
            tag_ids=(tag_1, tag_2), lane=Lane.GREEN,
        )  # fmt: skip
        one_tag = index_document(**base, space_id=space_b, tag_ids=(tag_1,), lane=Lane.YELLOW)
        processing = index_document(**base, space_id=space_b, lane=None)
        await search_index.upsert([both, one_tag, processing])
        who = visibility(space_a, space_b)

        async def with_filter(**fields: object) -> set[DocumentId]:
            return await found(search_index, "Rechnung", who, filter=DocumentFilter(**fields))  # type: ignore[arg-type]

        assert await with_filter() == {both.id, one_tag.id, processing.id}
        assert await with_filter(contacts=frozenset({contact})) == {both.id}
        assert await with_filter(document_types=frozenset({kind})) == {both.id}
        assert await with_filter(tags=(frozenset({tag_1}),)) == {both.id, one_tag.id}
        assert await with_filter(tags=(frozenset({tag_1}), frozenset({tag_2}))) == {both.id}
        assert await with_filter(tags=(frozenset({tag_2, TagId(new_id())}),)) == {both.id}
        assert await with_filter(spaces=frozenset({space_b})) == {one_tag.id, processing.id}
        assert await with_filter(lanes=frozenset({Lane.GREEN})) == {both.id}
        assert await with_filter(lanes=frozenset({Lane.GREEN, Lane.YELLOW})) == {
            both.id,
            one_tag.id,
        }
        assert await with_filter(lanes=frozenset({None})) == {processing.id}
        assert await with_filter(lanes=frozenset({None, Lane.RED})) == {processing.id}
        assert await with_filter(
            tags=(frozenset({tag_1}),), spaces=frozenset({space_b}), lanes=frozenset({Lane.YELLOW})
        ) == {one_tag.id}
        assert await with_filter(contacts=frozenset({ContactId(new_id())})) == set()

    async def test_tags_with_their_ancestors_and_groups_are_found_by_name(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        grouped = index_document(
            space_id=owner,
            text="Schreiben",
            tags=("Krankenversicherung", "Versicherungen"),
            contact_groups=("Versorger",),
            document_type_groups=("Belege",),
        )
        other = index_document(space_id=owner, text="Schreiben")
        await search_index.upsert([grouped, other])
        who = visibility(owner)
        for word in ("Versicherungen", "Versorger", "Belege"):
            assert await found(search_index, word, who) == {grouped.id}
        assert await found(search_index, "Schreiben", who) == {grouped.id, other.id}

    async def test_groups_of_contact_and_type(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        insurer, employer, bills = (TagId(new_id()) for _ in range(3))
        both = index_document(
            space_id=owner,
            text="Rechnung",
            contact_group_ids=(insurer, employer),
            document_type_group_ids=(bills,),
        )
        employed = index_document(space_id=owner, text="Rechnung", contact_group_ids=(employer,))
        neither = index_document(space_id=owner, text="Rechnung")
        await search_index.upsert([both, employed, neither])

        async def with_filter(contacts: TagSets = (), types: TagSets = ()) -> set[DocumentId]:
            filter = DocumentFilter(contact_groups=contacts, document_type_groups=types)
            return await found(search_index, "Rechnung", visibility(owner), filter=filter)

        assert await with_filter(contacts=(frozenset({employer}),)) == {both.id, employed.id}
        assert await with_filter(contacts=(frozenset({insurer}), frozenset({employer}))) == {
            both.id
        }
        assert await with_filter(types=(frozenset({bills}),)) == {both.id}
        assert await with_filter(types=(frozenset({insurer}),)) == set()

    async def test_a_topic_with_those_above_it(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        insurance, health, work = (TagId(new_id()) for _ in range(3))
        insured = index_document(
            space_id=owner,
            text="Schreiben",
            topic_ids=(health, insurance),
            topics=("Krankenversicherung", "Versicherungen"),
        )
        working = index_document(space_id=owner, text="Schreiben", topic_ids=(work,))
        neither = index_document(space_id=owner, text="Schreiben")
        await search_index.upsert([insured, working, neither])
        who = visibility(owner)
        assert await found(search_index, "Versicherungen", who) == {insured.id}

        async def with_topics(*topics: TagId) -> set[DocumentId]:
            filter = DocumentFilter(topics=frozenset(topics))
            return await found(search_index, "Schreiben", who, filter=filter)

        assert await with_topics(insurance) == {insured.id}
        assert await with_topics(work, health) == {insured.id, working.id}
        assert await with_topics(TagId(new_id())) == set()

    async def test_a_field_with_a_value(self, search_index: SearchIndex) -> None:
        owner, field = SpaceId(new_id()), FieldId(new_id())
        with_value = index_document(space_id=owner, text="Rechnung", field_ids=(field,))
        without = index_document(space_id=owner, text="Rechnung")
        await search_index.upsert([with_value, without])
        assert await found(
            search_index, "Rechnung", visibility(owner), filter=DocumentFilter(field=field)
        ) == {with_value.id}

    async def test_a_fields_value_within_a_period(self, search_index: SearchIndex) -> None:
        """A period shares a day with the one asked for, a date (as its day) lies in it; the
        value of another field does not count."""
        owner, period, due = SpaceId(new_id()), FieldId(new_id()), FieldId(new_id())

        def valued(*dates: tuple[FieldId, Period]) -> IndexDocument:
            return index_document(
                space_id=owner,
                text="Abrechnung",
                field_ids=tuple(field for field, _ in dates),
                field_dates=dates,
            )

        september = valued((period, Period.month(2026, 9)), (due, Period.day(date(2026, 12, 31))))
        summer = valued((period, Period.quarter(2026, 3)))
        last_year = valued((period, Period.year(2025)))
        none = index_document(space_id=owner, text="Abrechnung")
        await search_index.upsert([september, summer, last_year, none])

        async def overlapping(field: FieldId, values: Period) -> set[DocumentId]:
            criteria = DocumentFilter(field=field, field_values=values)
            return await found(search_index, "Abrechnung", visibility(owner), filter=criteria)

        assert await overlapping(period, Period.day(date(2026, 9, 15))) == {september.id, summer.id}
        assert await overlapping(period, Period(date(2026, 7, 1), date(2026, 8, 31))) == {summer.id}
        assert await overlapping(period, Period(date(2026, 10, 1), date.max)) == set()
        assert await overlapping(period, Period(date.min, date(2025, 1, 1))) == {last_year.id}
        assert await overlapping(due, Period.quarter(2026, 4)) == {september.id}
        assert await overlapping(due, Period(date.min, date(2026, 12, 30))) == set()

    async def test_by_facts_and_their_values(self, search_index: SearchIndex) -> None:
        """A fact by kind and value, or by kind alone; its value as a word, normalised."""
        owner = SpaceId(new_id())
        invoice = DocumentFact(
            kind=IdentifierKind.INVOICE_NUMBER,
            value="R20260815",
            origins=frozenset({FactOrigin.MODEL}),
        )
        reminder = index_document(
            space_id=owner,
            text="Mahnung",
            facts=tuple(sorted(fact_tokens([invoice]))),
            fact_values=(invoice.value,),
        )
        other = index_document(space_id=owner, text="Mahnung")
        await search_index.upsert([reminder, other])
        who = visibility(owner)

        async def having(*criteria: FactCriterion) -> set[DocumentId]:
            filter = DocumentFilter(facts=criteria)
            return await found(search_index, "Mahnung", who, filter=filter)

        kind = IdentifierKind.INVOICE_NUMBER
        assert await having(FactCriterion(kind, "R20260815")) == {reminder.id}
        assert await having(FactCriterion(kind)) == {reminder.id}
        assert await having(FactCriterion(kind, "R20260816")) == set()
        assert (
            await having(FactCriterion(kind), FactCriterion(IdentifierKind.ORDER_NUMBER)) == set()
        )
        assert await found(search_index, "R20260815", who) == {reminder.id}

    async def test_dated_within_a_period(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        first = index_document(space_id=owner, text="Rechnung", document_date=date(2026, 9, 1))
        last = index_document(space_id=owner, text="Rechnung", document_date=date(2026, 9, 30))
        october = index_document(space_id=owner, text="Rechnung", document_date=date(2026, 10, 1))
        undated = index_document(space_id=owner, text="Rechnung")
        await search_index.upsert([first, last, october, undated])

        async def within(period: Period) -> set[DocumentId]:
            criteria = DocumentFilter(document_dates=period)
            return await found(search_index, "Rechnung", visibility(owner), filter=criteria)

        assert await within(Period.month(2026, 9)) == {first.id, last.id}
        assert await within(Period(date(2026, 9, 30), date.max)) == {last.id, october.id}
        assert await within(Period.year(2025)) == set()

    async def test_sorted_by_arrival_is_by_id_not_by_created_at(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        older_id, newer_id = sorted(
            (DocumentId(new_id()), DocumentId(new_id())), key=lambda i: i.int
        )
        # The document with the older id carries the later `created_at`, as an import may set it.
        older = index_document(
            id=older_id,
            space_id=owner,
            text="Rechnung",
            created_at=datetime(2026, 9, 1, tzinfo=UTC),
        )
        newer = index_document(
            id=newer_id,
            space_id=owner,
            text="Rechnung",
            created_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        await search_index.upsert([older, newer])

        async def ordered(order: DocumentOrder) -> list[DocumentId]:
            result = await search_index.search(query("Rechnung", visibility(owner), order=order))
            return [hit.id for hit in result.hits]

        assert await ordered(DocumentOrder(SortKey.ARRIVAL)) == [newer.id, older.id]
        assert await ordered(DocumentOrder(SortKey.ARRIVAL, ascending=True)) == [
            older.id,
            newer.id,
        ]
        assert await ordered(DocumentOrder(SortKey.CREATED)) == [older.id, newer.id]

    async def test_sorted_by_date_and_title_without_a_date_last(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        march = index_document(
            space_id=owner, title="Ärztebrief", text="Rechnung", document_date=date(2026, 3, 1)
        )
        december = index_document(
            space_id=owner, title="bank", text="Rechnung", document_date=date(2025, 12, 24)
        )
        undated = index_document(space_id=owner, title="Abrechnung", text="Rechnung")
        await search_index.upsert([march, december, undated])
        who = visibility(owner)

        async def ordered(order: DocumentOrder, **fields: object) -> list[DocumentId]:
            result = await search_index.search(query("Rechnung", who, order=order, **fields))
            return [hit.id for hit in result.hits]

        newest = DocumentOrder(SortKey.DOCUMENT_DATE)
        assert await ordered(newest) == [march.id, december.id, undated.id]
        oldest = DocumentOrder(SortKey.DOCUMENT_DATE, ascending=True)
        assert await ordered(oldest) == [december.id, march.id, undated.id]
        by_title = DocumentOrder(SortKey.TITLE, ascending=True)
        assert await ordered(by_title) == [undated.id, march.id, december.id]
        # By when they came in, which a migration or a person may have set: not the ids'.
        came_in = {
            march.id: datetime(2026, 3, 2, 9, 0, tzinfo=UTC),
            december.id: datetime(2023, 1, 5, 8, 0, tzinfo=UTC),
            undated.id: datetime(2026, 9, 1, 7, 0, tzinfo=UTC),
        }
        await search_index.upsert(
            [replace(item, created_at=came_in[item.id]) for item in (march, december, undated)]
        )
        latest = DocumentOrder(SortKey.CREATED)
        assert await ordered(latest) == [undated.id, march.id, december.id]
        earliest = DocumentOrder(SortKey.CREATED, ascending=True)
        assert await ordered(earliest) == [december.id, march.id, undated.id]
        # Words and meaning together keep the order.
        if (await search_index.search(query("Rechnung", who, vector=(1.0, 0.0, 0.0)))).semantic:
            assert await ordered(newest, vector=(1.0, 0.0, 0.0), semantic_ratio=0.5) == [
                march.id,
                december.id,
                undated.id,
            ]

    # --- rights ---------------------------------------------------------------------------------

    async def test_rights_filter(self, search_index: SearchIndex) -> None:
        edited, read, foreign = SpaceId(new_id()), SpaceId(new_id()), SpaceId(new_id())
        lanes = (None, Lane.GREEN, Lane.YELLOW, Lane.RED)

        def doc(space: SpaceId, lane: Lane | None) -> IndexDocument:
            return index_document(space_id=space, lane=lane, text="Vertrag")

        in_edited = {lane: doc(edited, lane) for lane in lanes}
        in_read = {lane: doc(read, lane) for lane in lanes}
        in_foreign = {lane: doc(foreign, lane) for lane in lanes}
        await search_index.upsert([*in_edited.values(), *in_read.values(), *in_foreign.values()])

        expected = {*(document.id for document in in_edited.values()), in_read[Lane.GREEN].id}
        who = visibility(edited, reads=[read])
        assert await found(search_index, "Vertrag", who) == expected
        # Reading only: the green documents.
        assert await found(search_index, "Vertrag", visibility(reads=[read, edited])) == {
            in_read[Lane.GREEN].id,
            in_edited[Lane.GREEN].id,
        }
        # A user with no spaces finds nothing.
        assert await found(search_index, "Vertrag", visibility()) == set()
        # An admin who asks for everything finds every document, in every lane.
        everything = Visibility(frozenset(), everything=True)
        every = {
            document.id for group in (in_edited, in_read, in_foreign) for document in group.values()
        }
        assert await found(search_index, "Vertrag", everything) == every
        yellow = DocumentFilter(lanes=frozenset({Lane.YELLOW}))
        assert await found(search_index, "Vertrag", everything, filter=yellow) == {
            in_edited[Lane.YELLOW].id,
            in_read[Lane.YELLOW].id,
            in_foreign[Lane.YELLOW].id,
        }

    async def test_the_states_hidden_and_expired_filter_the_hits(
        self, search_index: SearchIndex
    ) -> None:
        space = SpaceId(new_id())
        shown, hidden, due, ahead = (
            index_document(space_id=space, text="Vertrag", **fields)
            for fields in (
                {},
                {"hidden": True},
                {"retain_until": date(2026, 3, 15)},
                {"retain_until": date(2026, 3, 16)},
            )
        )
        await search_index.upsert([shown, hidden, due, ahead])
        who = visibility(reads=[space])
        everyone = {shown.id, hidden.id, due.id, ahead.id}

        async def find(**states: object) -> set[DocumentId]:
            return await found(search_index, "Vertrag", who, filter=DocumentFilter(**states))  # type: ignore[arg-type]

        assert await find(hidden=True) == {hidden.id}
        assert await find(hidden=False) == everyone - {hidden.id}
        assert await find() == everyone
        today = date(2026, 3, 15)
        assert await find(expiry=Expiry(today, expired=True)) == {due.id}
        assert await find(expiry=Expiry(today, expired=False)) == everyone - {due.id}
        assert await find(expiry=Expiry(date(2026, 3, 14), expired=True)) == set()

    async def test_the_rights_filter_applies_with_every_other_filter(
        self, search_index: SearchIndex
    ) -> None:
        space = SpaceId(new_id())
        contact = ContactId(new_id())
        hidden = index_document(
            space_id=space, lane=Lane.YELLOW, contact_id=contact, text="Vertrag"
        )
        await search_index.upsert([hidden])
        who = visibility(reads=[space])
        fields = DocumentFilter(
            contacts=frozenset({contact}), spaces=frozenset({space}), lanes=frozenset({Lane.YELLOW})
        )
        assert await found(search_index, "Vertrag", who, filter=fields) == set()

    # --- paging ---------------------------------------------------------------------------------

    async def test_paging(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        documents = [index_document(space_id=owner, title=f"Rechnung {n}") for n in range(7)]
        await search_index.upsert(documents)
        who = visibility(owner)
        seen: list[DocumentId] = []
        for offset in (0, 3, 6):
            result = await search_index.search(query("Rechnung", who, offset=offset, limit=3))
            assert len(result.hits) == min(3, 7 - offset)
            assert result.estimated_total >= 7
            seen += [hit.id for hit in result.hits]
        assert sorted(seen) == sorted(document.id for document in documents)
        past_the_end = await search_index.search(query("Rechnung", who, offset=9, limit=3))
        assert past_the_end.hits == []

    async def test_hits_without_snippets_and_a_page_by_its_documents(
        self, search_index: SearchIndex
    ) -> None:
        """What the service checks against the database: the hits by id alone, many at once;
        then the snippets of the page it keeps."""
        owner = SpaceId(new_id())
        documents = [
            index_document(space_id=owner, title=f"Brief {n}", text=f"Die Rechnung {n} ist offen")
            for n in range(5)
        ]
        await search_index.upsert(documents)
        who = visibility(owner)
        ranked = await search_index.search(
            query("Rechnung", who, limit=MAX_LIMIT + 1, snippets=False)
        )
        shown = await search_index.search(query("Rechnung", who))
        assert [hit.id for hit in ranked.hits] == [hit.id for hit in shown.hits]
        assert all(hit.snippet == () for hit in ranked.hits)
        page = frozenset({documents[1].id, documents[3].id})
        among = await search_index.search(query("Rechnung", who, among=page))
        assert ids(among.hits) == page
        assert all(any(part.match for part in hit.snippet) for hit in among.hits)
        nobody = await search_index.search(query("Rechnung", visibility(), among=page))
        assert nobody.hits == []

    # --- vectors --------------------------------------------------------------------------------

    async def test_vector_search_finds_by_meaning(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        near = index_document(
            space_id=owner, title="Eins", vectors=((0.0, 1.0, 0.0),), embedding=STAMP
        )
        far = index_document(
            space_id=owner, title="Zwei", vectors=((0.0, 0.0, 1.0),), embedding=STAMP
        )
        no_vector = index_document(space_id=owner, title="Drei")
        await search_index.upsert([far, near, no_vector])
        result = await search_index.search(
            query("irgendwas", visibility(owner), vector=(0.0, 1.0, 0.0), semantic_ratio=1.0)
        )
        assert result.hits[0].id == near.id
        assert result.semantic

    async def test_any_section_may_match(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        sections = index_document(
            space_id=owner,
            title="Lang",
            vectors=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            embedding=STAMP,
        )
        other = index_document(
            space_id=owner, title="Anders", vectors=((0.0, 0.0, 1.0),), embedding=STAMP
        )
        await search_index.upsert([other, sections])
        result = await search_index.search(
            query("zzz", visibility(owner), vector=(0.0, 1.0, 0.0), semantic_ratio=1.0)
        )
        assert result.hits[0].id == sections.id

    async def test_hybrid_search_combines_words_and_vectors(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        by_word = index_document(space_id=owner, title="Kündigung", text="Kündigung des Vertrags")
        by_meaning = index_document(
            space_id=owner, title="Beendigung", vectors=((0.0, 1.0, 0.0),), embedding=STAMP
        )
        await search_index.upsert([by_word, by_meaning])
        who = visibility(owner)
        hybrid = await search_index.search(
            query("Kündigung", who, vector=(0.0, 1.0, 0.0), semantic_ratio=0.5)
        )
        assert ids(hybrid.hits) == {by_word.id, by_meaning.id}
        assert {hit.id for hit in hybrid.hits if hit.worded} == {by_word.id}
        assert hybrid.semantic
        assert hybrid.word_total == 1
        words_only = await search_index.search(
            query("Kündigung", who, vector=(0.0, 1.0, 0.0), semantic_ratio=0.0)
        )
        assert ids(words_only.hits) == {by_word.id}
        assert all(hit.worded for hit in words_only.hits)
        assert not words_only.semantic

    async def test_a_single_word_shows_the_documents_that_hold_it_first(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        by_word = index_document(
            space_id=owner,
            title="Abrechnung Juni",
            text="Bezüge: Gehalt 5.020,00, Urlaubsgeld 1.200,00, Fahrtkosten 60,00 " * 20,
            vectors=((0.0, 0.0, 1.0),),
            embedding=STAMP,
        )
        alike = [
            index_document(
                space_id=owner, title=f"Ähnlich {n}", vectors=((0.0, 1.0, 0.0),), embedding=STAMP
            )
            for n in range(5)
        ]
        await search_index.upsert([*alike, by_word])
        result = await search_index.search(
            query("Urlaubsgeld", visibility(owner), vector=(0.0, 1.0, 0.0), semantic_ratio=0.5)
        )
        assert result.hits[0].id == by_word.id
        assert result.word_total == 1
        assert ids(result.hits) == {by_word.id} | {document.id for document in alike}

    async def test_stop_words_are_left_out_of_the_query(self, search_index: SearchIndex) -> None:
        """ "Rechnung für die Stadtwerke" asks for the invoice and the utility, not for "für"
        and "die"; a query of stop words alone asks nothing."""
        owner = SpaceId(new_id())
        invoice = index_document(
            space_id=owner, title="Rechnung Stadtwerke", text="Abschlag für die Stadtwerke."
        )
        other = index_document(space_id=owner, title="Mahnung", text="Zahlung für die Miete.")
        await search_index.upsert([invoice, other])
        result = await search_index.search(
            query("Rechnung für die Stadtwerke", visibility(owner), semantic_ratio=0.0)
        )
        assert ids(result.hits) == {invoice.id}
        for text in ("für die", "und", "wie ich"):
            result = await search_index.search(query(text, visibility(owner), semantic_ratio=0.0))
            assert (result.hits, result.estimated_total) == ([], 0), text
            assert await search_index.matches(invoice.id, text, visibility(owner)) == []

    async def test_what_the_meaning_alone_finds_below_the_floor_is_left_out(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        by_word = index_document(
            space_id=owner, title="Urlaubsgeld", vectors=((1.0, 0.0, 0.0),), embedding=STAMP
        )
        near = index_document(
            space_id=owner, title="Nah", vectors=((0.0, 1.0, 0.0),), embedding=STAMP
        )
        far = index_document(
            space_id=owner, title="Fern", vectors=((1.0, 0.0, 0.0),), embedding=STAMP
        )
        await search_index.upsert([by_word, near, far])
        who = visibility(owner)
        floor = query(
            "Urlaubsgeld", who, vector=(0.0, 1.0, 0.0), semantic_ratio=0.5, meaning_min_score=0.9
        )
        result = await search_index.search(floor)
        assert ids(result.hits) == {by_word.id, near.id}  # a word hit stays, however far
        assert result.estimated_total == 2
        everything = await search_index.search(replace(floor, meaning_min_score=None))
        assert ids(everything.hits) == {by_word.id, near.id, far.id}

    async def test_a_vector_never_shows_what_the_rights_hide(
        self, search_index: SearchIndex
    ) -> None:
        me = SpaceId(new_id())
        secret = index_document(vectors=((0.0, 1.0, 0.0),), embedding=STAMP, lane=Lane.GREEN)
        await search_index.upsert([secret])
        result = await search_index.search(
            query("irgendwas", visibility(me), vector=(0.0, 1.0, 0.0), semantic_ratio=1.0)
        )
        assert result.hits == []

    async def test_similar_documents(self, search_index: SearchIndex) -> None:
        """Nearest first, as the rights and the criteria allow, without the document itself;
        documents without vectors are not among them."""
        me, shared = SpaceId(new_id()), SpaceId(new_id())

        def vectored(vector: tuple[float, ...], **fields: object) -> IndexDocument:
            return index_document(vectors=(vector,), embedding=STAMP, **fields)

        itself = vectored((0.0, 1.0, 0.0), space_id=me, confirmed=True)
        near = vectored((0.1, 0.9, 0.0), space_id=me, confirmed=True)
        farther = vectored((0.5, 0.5, 0.0), space_id=me, confirmed=True)
        unconfirmed = vectored((0.0, 1.0, 0.0), space_id=me)
        hidden = vectored((0.0, 1.0, 0.0), space_id=shared, confirmed=True, lane=Lane.YELLOW)
        visible = vectored((0.0, 0.0, 1.0), space_id=shared, confirmed=True, lane=Lane.GREEN)
        plain = index_document(space_id=me, confirmed=True)
        await search_index.upsert([itself, near, farther, unconfirmed, hidden, visible, plain])
        confirmed = DocumentFilter(confirmed=True)
        found = await search_index.similar(
            SimilarQuery(
                vector=(0.0, 1.0, 0.0),
                visibility=visibility(me, reads=[shared]),
                filter=confirmed,
                exclude=itself.id,
                limit=3,
            )
        )
        assert [hit.id for hit in found] == [near.id, farther.id, visible.id]
        one = await search_index.similar(
            SimilarQuery(vector=(0.0, 1.0, 0.0), visibility=visibility(me), limit=1)
        )
        (nearest,) = one
        assert nearest.id in {itself.id, unconfirmed.id}

    # --- rebuild --------------------------------------------------------------------------------

    async def test_rebuild_replaces_the_index(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        old = index_document(space_id=owner, title="Alt")
        kept = index_document(space_id=owner, title="Bleibt", version=1)
        await search_index.upsert([old, kept])
        who = visibility(owner)

        build = await search_index.begin_rebuild()
        fresh = index_document(space_id=owner, title="Neu")
        await build.add(
            [fresh, index_document(id=kept.id, space_id=owner, title="Bleibt", version=2)]
        )
        # The active index serves until the new one is ready.
        assert await found(search_index, "Alt", who) == {old.id}
        assert await found(search_index, "Neu", who) == set()

        await build.finish()
        assert await found(search_index, "Alt", who) == set()
        assert await found(search_index, "Neu", who) == {fresh.id}
        state = await search_index.state(kept.id)
        assert state is not None
        assert state.version == 2

    async def test_an_aborted_rebuild_changes_nothing(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        old = index_document(space_id=owner, title="Alt")
        await search_index.upsert([old])
        build = await search_index.begin_rebuild()
        await build.add([index_document(space_id=owner, title="Neu")])
        await build.abort()
        who = visibility(owner)
        assert await found(search_index, "Alt", who) == {old.id}
        assert await found(search_index, "Neu", who) == set()

    async def test_a_new_rebuild_discards_the_remains_of_an_old_one(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        first = await search_index.begin_rebuild()
        await first.add([index_document(space_id=owner, title="Erster")])
        second = await search_index.begin_rebuild()
        fresh = index_document(space_id=owner, title="Zweiter")
        await second.add([fresh])
        await second.finish()
        who = visibility(owner)
        assert await found(search_index, "Erster", who) == set()
        assert await found(search_index, "Zweiter", who) == {fresh.id}

    async def test_a_rebuild_to_an_empty_index(self, search_index: SearchIndex) -> None:
        owner = SpaceId(new_id())
        await search_index.upsert([index_document(space_id=owner, title="Alt")])
        build = await search_index.begin_rebuild()
        await build.finish()
        assert [state async for state in search_index.states()] == []

    async def test_writes_go_to_the_new_index_after_the_rebuild(
        self, search_index: SearchIndex
    ) -> None:
        owner = SpaceId(new_id())
        build = await search_index.begin_rebuild()
        await build.finish()
        document = index_document(space_id=owner, title="Danach")
        await search_index.upsert([document])
        assert await found(search_index, "Danach", visibility(owner)) == {document.id}

    async def test_check(self, search_index: SearchIndex) -> None:
        await search_index.check()

    async def test_stats_count_documents_and_vectors(self, search_index: SearchIndex) -> None:
        empty = await search_index.stats()
        assert (empty.documents, empty.embedded, empty.vectors) == (0, 0, 0)
        sections = index_document(
            vectors=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), embedding=STAMP, title="Zwei"
        )
        one = index_document(vectors=((0.0, 0.0, 1.0),), embedding=STAMP, title="Eins")
        plain = index_document(title="Ohne")
        await search_index.upsert([sections, one, plain])
        stats = await search_index.stats()
        assert (stats.documents, stats.embedded, stats.vectors) == (3, 2, 3)
        assert stats.size_bytes is None or stats.size_bytes > 0
        await search_index.remove(sections.id)
        after = await search_index.stats()
        assert (after.documents, after.embedded, after.vectors) == (2, 1, 1)
