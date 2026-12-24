"""The search evaluation: queries on the evaluation set, run with fake embeddings.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import json
import shutil
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lekto.adapters.inbound.evaluation import EvaluationSetError, load_queries, load_set
from lekto.adapters.inbound.evaluation.search import (
    QueryOutcome,
    RatioResult,
    SearchCase,
    SearchServices,
)
from lekto.adapters.outbound.memory.search_index import MemorySearchIndex
from lekto.composition import search_evaluation as search_evaluation_module
from lekto.composition.__main__ import main
from lekto.composition.errors import ConfigurationError
from lekto.composition.search_evaluation import parse_ratios, run_search_evaluation
from lekto.composition.settings import Settings
from tests.builders import service_settings, settings_of
from tests.repository import EVALUATION, ROOT

EXAMPLES = ROOT / "examples" / "documents"


def write_queries(path: Path, *queries: Mapping[str, object]) -> Path:
    path.write_text(json.dumps({"queries": list(queries)}), encoding="utf-8")
    return path


async def test_the_fake_run_finds_by_words_and_writes_a_report(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    result = await run_search_evaluation(settings_of(), cases=EVALUATION, fake=True, output=report)
    (model,) = result.models
    assert [ratio.ratio for ratio in model.ratios] == [0.0, 0.5, 1.0]
    assert model.dimensions == 256
    assert model.sections >= result.run.documents

    # Words in the documents are found by the words alone. This also catches a typo in the
    # expected case names of the queries.
    words = model.ratios[0]
    for kind in ("exact", "number", "late"):
        assert words.rate(3, kind) == 1.0, kind
    assert all(not outcome.semantic for outcome in words.outcomes)
    assert all(outcome.semantic for outcome in model.ratios[1].outcomes)

    text = report.read_text(encoding="utf-8")
    for heading in (
        "## Results",
        "## Hit@3 by kind of query",
        "## R-precision by kind of query",
        "## The floor of the meaning",
        "## Cost of indexing",
        "## Misses",
    ):
        assert heading in text
    assert "Fake run" in text


async def test_a_document_is_not_found_by_the_name_of_its_case(tmp_path: Path) -> None:
    queries = write_queries(
        tmp_path / "queries.json",
        {"query": "01-stromrechnung", "kind": "exact", "expected": ["01-stromrechnung"]},
        {"query": "scan_0001", "kind": "exact", "expected": ["01-stromrechnung"]},
    )
    result = await run_search_evaluation(
        settings_of(),
        cases=EVALUATION,
        queries=queries,
        fake=True,
        ratios=[0.0],
        output=tmp_path / "r.md",
    )
    by_name, by_number = result.models[0].ratios[0].outcomes
    assert by_name.rank is None  # the name of the case is not in the index
    assert by_number.rank == 1  # the title is a number instead


async def test_words_only_runs_without_embeddings(tmp_path: Path) -> None:
    result = await run_search_evaluation(
        settings_of(), cases=EVALUATION, fake=True, words_only=True, output=tmp_path / "r.md"
    )
    (model,) = result.models
    assert model.name == "words"
    assert model.dimensions is None
    assert [ratio.ratio for ratio in model.ratios] == [0.0]
    assert model.ratios[0].rate(3, "exact") == 1.0


def test_the_queries_of_the_example_documents_name_documents_of_the_manifest() -> None:
    manifest = json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8"))
    known = frozenset(item["key"] for item in manifest["documents"])
    assert load_queries(EXAMPLES / "search" / "queries.json", known).cases


def test_a_query_on_a_contact_s_name_expects_every_document_of_the_contact() -> None:
    # A new example document of a contact belongs to the query on its name.
    manifest = json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8"))
    queries = json.loads((EXAMPLES / "search" / "queries.json").read_text(encoding="utf-8"))
    missing: dict[str, list[str]] = {}
    for query in queries["queries"]:
        if query["kind"] != "field":
            continue
        name = query["query"].casefold()
        of_contact = {
            item["key"]
            for item in manifest["documents"]
            if name in (item["contact"] or "").casefold()
        }
        if not of_contact <= set(query["expected"]):
            missing[query["query"]] = sorted(of_contact - set(query["expected"]))
    assert missing == {}


def test_the_queries_are_checked(tmp_path: Path) -> None:
    known = frozenset(case.name for case in load_set(EVALUATION).cases)
    assert load_queries(EVALUATION / "search" / "queries.json", known).cases
    good = {"query": "Strom", "kind": "exact", "expected": ["01-stromrechnung"]}
    with pytest.raises(EvaluationSetError, match="cannot read"):
        load_queries(tmp_path / "missing.json", known)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(EvaluationSetError, match="not valid JSON"):
        load_queries(broken, known)
    with pytest.raises(EvaluationSetError, match="no queries"):
        load_queries(write_queries(tmp_path / "empty.json"), known)
    for bad, message in (
        ({**good, "query": " "}, "no query text"),
        ({**good, "kind": ""}, "no kind"),
        ({**good, "expected": []}, "expects no case"),
        ({**good, "expected": ["99-nothing"]}, "unknown cases: 99-nothing"),
    ):
        with pytest.raises(EvaluationSetError, match=message):
            load_queries(write_queries(tmp_path / "bad.json", good, bad), known)


def test_the_measures() -> None:
    def outcome(rank: int | None, seconds: float, kind: str = "exact") -> QueryOutcome:
        case = SearchCase("q", kind, frozenset({"a"}))
        return QueryOutcome(case, rank, (), seconds, True)

    result = RatioResult(
        0.5, [outcome(1, 0.1), outcome(2, 0.2), outcome(5, 0.3, "typo"), outcome(None, 0.4)]
    )
    assert (result.found(1), result.found(3), result.found(5)) == (1, 2, 3)
    assert result.rate(3) == 0.5
    assert result.rate(3, "typo") == 0.0
    assert result.count("typo") == 1
    assert result.mrr == pytest.approx((1 + 1 / 2 + 1 / 5) / 4)
    assert result.mean_ms == pytest.approx(250)
    assert result.p95_ms == pytest.approx(400)
    assert RatioResult(0.0).mrr == 0.0
    assert RatioResult(0.0).p95_ms == 0.0


def test_r_precision_and_ties() -> None:
    def outcome(got: str, scores: tuple[float | None, ...] = ()) -> QueryOutcome:
        case = SearchCase("q", "exact", frozenset({"a", "b"}))
        return QueryOutcome(case, None, tuple(got), 0.1, False, scores)

    # Of the first two (as many as expected), the share expected.
    assert outcome("ab").precision == 1.0
    assert outcome("axb").precision == 0.5
    assert outcome("xy").precision == 0.0
    assert (
        QueryOutcome(SearchCase("q", "exact", frozenset("a")), 1, ("a",), 0.1, False).precision
        == 1.0
    )
    # Tied when an expected and another hit share the first score.
    assert outcome("ax", (0.9, 0.9)).tied
    assert outcome("xa", (0.9, 0.9)).tied
    assert not outcome("ab", (0.9, 0.9)).tied  # either answers
    assert not outcome("ax", (0.9, 0.8)).tied
    assert not outcome("xy", (0.9, 0.9)).tied  # chance does not decide: neither answers
    assert not outcome("ax", (None, None)).tied
    assert not outcome("ax").tied
    result = RatioResult(0.0, [outcome("ab"), outcome("ax", (0.5, 0.5))])
    assert result.floor(0.5) == (0.0, 0.0)  # nothing found, no nonsense asked
    assert result.precision() == pytest.approx(0.75)
    assert result.ties() == 1
    assert result.precision("typo") == 0.0


def test_ratios() -> None:
    assert parse_ratios("0, 0.5,1,0.5") == (0.0, 0.5, 1.0)
    for bad in ("", "a", "0,2", "-0.1"):
        with pytest.raises(ConfigurationError, match="--ratios"):
            parse_ratios(bad)


async def test_a_real_run_needs_meilisearch_embeddings_and_a_model(tmp_path: Path) -> None:
    run = partial(run_search_evaluation, cases=EVALUATION, output=tmp_path / "r.md")
    with pytest.raises(ConfigurationError, match="LEKTO_MEILISEARCH_URL"):
        await run(settings_of())
    settings = settings_of(meilisearch_url="http://meilisearch:7700")
    with pytest.raises(ConfigurationError, match="LEKTO_EMBEDDING_BASE_URL"):
        await run(settings)
    settings = settings_of(
        meilisearch_url="http://meilisearch:7700", embedding_base_url="http://ollama:11434/v1"
    )
    with pytest.raises(ConfigurationError, match="no model"):
        await run(settings)
    with pytest.raises(ConfigurationError, match="does not go with --fake"):
        await run(settings, fake=True, models=["x"])
    with pytest.raises(ConfigurationError, match="does not go with --words-only"):
        await run(settings, words_only=True, models=["x"])
    # Words alone need Meilisearch, no embeddings.
    with pytest.raises(ConfigurationError, match="LEKTO_MEILISEARCH_URL"):
        await run(settings_of(), words_only=True)


async def test_a_query_for_an_unknown_case_stops_the_run(tmp_path: Path) -> None:
    shutil.copytree(EVALUATION, tmp_path / "set", ignore=shutil.ignore_patterns("reports"))
    write_queries(
        tmp_path / "set" / "search" / "queries.json",
        {"query": "Strom", "kind": "exact", "expected": ["99-nothing"]},
    )
    with pytest.raises(EvaluationSetError, match="unknown cases"):
        await run_search_evaluation(
            settings_of(), cases=tmp_path / "set", fake=True, output=tmp_path / "r.md"
        )


def test_the_command(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    arguments = ["evaluate-search", "--fake", "--cases", str(EVALUATION), "--output", str(report)]
    assert main([*arguments, "--ratios", "0,1"]) == 0
    assert report.exists()
    assert "queries at ratio 1" in capsys.readouterr().out
    assert main([*arguments, "--words-only"]) == 0
    assert "words: 103 queries at ratio 0" in capsys.readouterr().out
    assert main([*arguments, "--ratios", "2"]) == 1
    assert main([*arguments, "--models", "x"]) == 1
    assert main(["evaluate-search", "--cases", str(tmp_path)]) == 1
    for other in ("check", "evaluate"):
        with pytest.raises(SystemExit):
            main([other, "--ratios", "0"])
        with pytest.raises(SystemExit):
            main([other, "--models", "x"])
        with pytest.raises(SystemExit):
            main([other, "--queries", "q.json"])
    with pytest.raises(SystemExit):
        main(["check", "--fake"])


def test_the_floor_keeps_what_a_word_or_the_meaning_finds() -> None:
    def outcome(scores: tuple[float, ...], marked: tuple[bool, ...]) -> QueryOutcome:
        case = SearchCase("q", "exact", frozenset({"a"}))
        return QueryOutcome(case, 2, ("x", "a"), 0.1, True, scores, marked)

    by_word = outcome((0.9, 0.3), (False, True))  # a word shows: stays whatever its score
    by_meaning = outcome((0.9, 0.75), (False, False))
    result = RatioResult(0.5, [by_word, by_meaning], nonsense=[0.66, 0.71])
    assert by_word.kept(0.8) and by_meaning.kept(0.74) and not by_meaning.kept(0.76)
    assert result.floor(0.70) == (1.0, 0.5)
    assert result.floor(0.76) == (0.5, 1.0)


class Closing:
    """A model client that says whether it was closed."""

    model = endpoint = "stand-in"

    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


async def broken(*args: object, **kwargs: object) -> None:
    raise RuntimeError("the run failed")


async def test_the_embedding_clients_are_closed_however_the_run_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """One client per model, each released, also after a failed run."""
    clients: list[Closing] = []

    def embeddings(settings: Settings) -> Closing:
        clients.append(Closing())
        return clients[-1]

    monkeypatch.setattr(search_evaluation_module, "openai_embeddings", embeddings)
    monkeypatch.setattr(search_evaluation_module, "evaluate_search", broken)
    settings = settings_of(
        meilisearch_url="http://meilisearch:7700", embedding_base_url="http://ollama:11434/v1"
    )
    with pytest.raises(RuntimeError):
        await run_search_evaluation(
            settings, cases=EVALUATION, output=tmp_path / "r.md", models=["a", "b"]
        )
    assert [client.closed for client in clients] == [True, True]


async def test_the_run_counts_days_in_the_zone_of_tz(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    built: list[SearchServices] = []

    async def noting(*args: object, **kwargs: object) -> None:
        built.extend(one for one in args if isinstance(one, SearchServices))
        raise RuntimeError("noted")

    monkeypatch.setattr(search_evaluation_module, "evaluate_search", noting)
    settings = service_settings(zone=ZoneInfo("Asia/Tokyo"))
    with pytest.raises(RuntimeError, match="noted"):
        await run_search_evaluation(settings, cases=EVALUATION, fake=True, output=tmp_path / "r.md")
    (services,) = built
    assert services.search(MemorySearchIndex(), None)._zone.key == "Asia/Tokyo"
