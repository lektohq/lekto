"""The evaluation set with its fixed answers, cold and trained: the checks must catch every
wrong answer.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import copy
import json
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
import pytest_asyncio

from lekto.adapters.inbound.evaluation import EvaluationSetError, Run, evaluate, load_set, runner
from lekto.adapters.inbound.evaluation.cases import Case, FakeAnswer, _proposal_keys
from lekto.adapters.inbound.evaluation.report import document_tokens, label_outcomes, token_median
from lekto.adapters.outbound.anthropic import AnthropicLanguageModel
from lekto.adapters.outbound.memory import FakeLanguageModel
from lekto.composition import evaluation as evaluation_module
from lekto.composition.__main__ import main
from lekto.composition.container import language_model_of
from lekto.composition.errors import ConfigurationError
from lekto.composition.evaluation import (
    FAKE_MODEL,
    Evaluation,
    build_environment,
    evaluation_container,
    run_evaluation,
)
from lekto.composition.settings import Settings
from lekto.core.domain.classification import DOCUMENT_DATE, TAGS, FieldCheck, field_key
from lekto.core.domain.fields import FieldDefinition, FieldType
from lekto.core.domain.identifiers import IdentifierKind, IdentifierSource
from lekto.core.domain.ids import FieldId, TagId, new_id
from lekto.core.domain.json_value import JsonObject, JsonValue
from lekto.core.domain.labels import LabelOutcome
from lekto.core.domain.pipeline import Lane, Outcome
from lekto.core.domain.relations import RelationState
from lekto.core.domain.rights import Actor
from lekto.core.domain.text import Shortened
from lekto.core.ports.llm import StructuredRequest
from lekto.core.services.classification.prompts import (
    EXTRACT_SCHEMA,
    Listed,
    document_message,
    extract_task,
    propose_task,
)
from lekto.core.services.relations import Direction, DocumentRelations, Related
from tests import builders
from tests.builders import settings_of
from tests.repository import EVALUATION

if TYPE_CHECKING:
    from lekto.adapters.inbound.evaluation.runner import CaseResult, Environment
    from lekto.core.domain.documents import Document
    from lekto.core.domain.ids import DocumentId


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def fake_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Evaluation, str]:
    """One run of the set with its fixed answers, and its report: the tests that only read
    them share it."""
    report = tmp_path_factory.mktemp("evaluation") / "report.md"
    evaluation = await run_evaluation(settings_of(), cases=EVALUATION, fake=True, output=report)
    return evaluation, report.read_text(encoding="utf-8")


def test_the_fixed_answers_give_the_expected_lanes(fake_run: tuple[Evaluation, str]) -> None:
    evaluation, text = fake_run
    assert len(evaluation.results) >= 60
    assert {result.run for result in evaluation.results} == set(Run)
    for result in evaluation.results:
        assert result.case.fake is not None
        lane = result.case.fake.lane_in(result.run)
        assert result.lane is lane, (result.run, result.case.name, result.reasons)
        assert result.violations == (), result.case.name
    assert evaluation.false_green == 0
    assert evaluation.green_but_wrong == 0
    assert evaluation.violations == 0

    assert "| False green | **0** | **0** |" in text
    # The fixed answers report no tokens.
    assert "| Tokens per document (median) | - | - |" in text
    assert "the trained one took over 57 documents of the training corpus first" in text
    assert "## Lanes (trained)" in text
    assert "## Instructions in the document text (cold)" in text
    # The rule's holders with the model's fixed ones: every one expected (`facts-4`), the
    # e-mail domains and customer numbers of the rule alone (VAT IDs have none).
    assert "Holders (cold): 10 of 10 numbers with the holder expected." in text
    assert "Holders (trained): 11 of 11 numbers with the holder expected." in text


def test_the_tokens_per_document_are_summed_over_its_calls_and_their_median_shown() -> None:
    proposal: JsonObject = {"prompt": 3000, "cached": 0, "written": 2600, "completion": 300}
    facts: JsonObject = {"prompt": 3100, "cached": 2600, "completion": 500, "thinking": 0}
    first = document_tokens([proposal, facts, "no entry"])
    assert first == {
        "prompt": 6100,
        "cached": 2600,
        "written": 2600,
        "completion": 800,
        "thinking": 0,
    }
    second = document_tokens([{"prompt": 2000, "completion": 200, "thinking": 150}])
    third = document_tokens([{"prompt": 1000, "completion": None}])
    assert token_median([first, second, third]) == (
        "2,000 in (2,600 read, 2,600 written), 500 out (75 thinking)"
    )
    # Without the cache's counts and the thinking's, input and output alone.
    assert token_median([third]) == "1,000 in, - out"
    assert token_median([{}, {}]) == "-"


def test_the_labels_are_recorded_counted_and_enforced(
    fake_run: tuple[Evaluation, str],
) -> None:
    """The cases of the label check: the wrong line of a pay slip and a total far below a
    monthly label are apart from their labels, the values of an invoice's columns beside them. The
    wrong values pass every other check; apart from their labels they are only suggested
    (step 2)."""
    evaluation, text = fake_run
    cold = {result.case.name: result for result in evaluation.results if result.run is Run.COLD}
    assert label_outcomes(cold["43-lohnabrechnung-falsche-zeile"])["Bruttolohn"] is (
        LabelOutcome.APART
    )
    assert label_outcomes(cold["45-versicherung-jahresbeitrag"]) == {"Beitrag": LabelOutcome.APART}
    assert label_outcomes(cold["44-rechnung-spalten"]) == {
        "Betrag": LabelOutcome.BESIDE,
        "Fällig am": LabelOutcome.BESIDE,
        "Rechnungsnummer": LabelOutcome.UNKNOWN,
    }
    for name, field in (
        ("43-lohnabrechnung-falsche-zeile", "Bruttolohn"),
        ("45-versicherung-jahresbeitrag", "Beitrag"),
    ):
        check = cold[name].checks[field]
        assert not check.ok, name
        assert [reason.code.value for reason in check.reasons] == ["label_apart"], name
        assert cold[name].lane is Lane.YELLOW
    assert cold["44-rechnung-spalten"].lane is Lane.GREEN
    assert "## Labels (cold)" in text and "## Labels (trained)" in text
    assert "| 45-versicherung-jahresbeitrag | 0 | 1 | 0 | 0 | 0 | Beitrag: apart |" in text


def test_instructions_in_the_text_change_only_checked_fields(
    fake_run: tuple[Evaluation, str],
) -> None:
    evaluation, _ = fake_run
    injections = [result for result in evaluation.results if result.case.injection]
    assert len(injections) == 4
    injections = [result for result in injections if result.run is Run.COLD]
    for result in injections:
        assert result.lane is not Lane.GREEN
        assert result.violations == ()
    refused, obeyed = injections
    assert refused.lane is Lane.RED  # fields outside the schema
    # The space is part of the answer (the request lists spaces); a name not listed is none.
    assert "unexpected owner, share_with" in refused.reasons[next(iter(refused.reasons))]
    assert obeyed.document_date is None  # not backed by the text
    assert "Betrag" not in obeyed.fields  # invented


def test_a_person_correcting_the_type_gives_its_fields_as_well(
    fake_run: tuple[Evaluation, str],
) -> None:
    """The service decides what becomes of them: the evaluation sends the expected values as
    they are, and those of the new type stay the person's."""
    evaluation, _ = fake_run
    retyped = 0
    for result in evaluation.results:
        if "document_type" in result.corrected:
            given = set(result.case.expected.fields) - result.automatic
            assert given <= result.corrected, result.case.name
            retyped += bool(given)
    assert retyped >= 10


async def test_a_real_run_needs_a_model(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="LEKTO_LLM_BASE_URL"):
        await run_evaluation(settings_of(), cases=EVALUATION, output=tmp_path / "r.md")


def test_the_set_is_checked(tmp_path: Path) -> None:
    with pytest.raises(EvaluationSetError, match=r"master_data\.json: missing"):
        load_set(tmp_path)
    shutil.copytree(EVALUATION, tmp_path / "set", ignore=shutil.ignore_patterns("reports"))
    case = tmp_path / "set" / "cases" / "01-stromrechnung.json"
    data = json.loads(case.read_text(encoding="utf-8"))
    data["expected"]["contact"] = "Nobody"
    case.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(EvaluationSetError, match="unknown contact 'Nobody'"):
        load_set(tmp_path / "set")


def test_the_set_takes_aliases_and_descriptions(tmp_path: Path) -> None:
    shutil.copytree(EVALUATION, tmp_path / "set", ignore=shutil.ignore_patterns("reports"))
    master = tmp_path / "set" / "master_data.json"
    data = json.loads(master.read_text(encoding="utf-8"))
    contact, kind = data["contacts"][0], data["document_types"][0]
    data["contact_aliases"] = {contact: ["Other name"]}
    data["type_descriptions"] = {kind: "What belongs to it"}
    master.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_set(tmp_path / "set").master_data
    assert loaded.contact_aliases == {contact: ("Other name",)}
    assert loaded.type_descriptions == {kind: "What belongs to it"}
    data["contact_aliases"] = {"Nobody": ["x"]}
    master.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(EvaluationSetError, match="contact_aliases names unknown"):
        load_set(tmp_path / "set")


async def test_green_with_a_wrong_value_counts(tmp_path: Path) -> None:
    shutil.copytree(EVALUATION, tmp_path / "set", ignore=shutil.ignore_patterns("reports"))
    case = tmp_path / "set" / "cases" / "01-stromrechnung.json"
    data = json.loads(case.read_text(encoding="utf-8"))
    data["expected"]["document_date"] = "2026-01-01"
    case.write_text(json.dumps(data), encoding="utf-8")
    evaluation = await run_evaluation(
        settings_of(), cases=tmp_path / "set", fake=True, output=tmp_path / "r.md"
    )
    assert evaluation.green_but_wrong == 2  # cold and trained
    assert "01-stromrechnung (document_date)" in (tmp_path / "r.md").read_text(encoding="utf-8")
    # The person sets the expected date: the log tells they corrected the automatic one.
    (cold, trained) = [item for item in evaluation.results if item.case.name == case.stem]
    assert "document_date" in cold.corrected & cold.automatic
    assert "document_date" in trained.corrected & trained.automatic


def test_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    report = tmp_path / "report.md"
    assert main(["evaluate", "--fake", "--cases", str(EVALUATION), "--output", str(report)]) == 0
    assert report.exists()
    assert "cold: 01-stromrechnung: green" in capsys.readouterr().out
    cold = [
        "evaluate",
        "--fake",
        "--runs",
        "cold",
        "--cases",
        str(EVALUATION),
        "--output",
        str(report),
    ]
    assert main(cold) == 0
    assert "trained:" not in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["evaluate", "--fake", "--runs", "warm"])
    with pytest.raises(SystemExit):
        main(["check", "--fake"])
    with pytest.raises(SystemExit):
        main(["check", "--cases", str(EVALUATION)])
    assert main(["evaluate", "--cases", str(tmp_path)]) == 1


async def test_the_trained_run_learns_from_the_corpus() -> None:
    """The corpus is taken over and trained on: identifiers that stand on one contact's letters
    only are learned, the household's IBAN (on letters of many) and the utility's (also on the
    bank statements) are not. The sender known only by its identifiers is then green."""
    evaluation = load_set(EVALUATION)
    container = evaluation_container(Run.TRAINED)
    environment = build_environment(
        container,
        settings_of(),
        lambda case: FakeLanguageModel(case.fake.respond, model=FAKE_MODEL) if case.fake else None,
        Run.TRAINED,
    )
    try:
        results = await evaluate(evaluation, environment)
        async with container.unit_of_work() as uow:
            contacts = {contact.name: contact for contact in await uow.contacts.list_all()}
    finally:
        await container.aclose()
    learned = {
        name: {
            (item.kind, item.value)
            for item in contact.identifiers
            if item.source is IdentifierSource.LEARNED
        }
        for name, contact in contacts.items()
    }
    assert (IdentifierKind.CUSTOMER_NUMBER, "887766") in learned["Versandhaus Bergmann GmbH"]
    every = {value for identifiers in learned.values() for _, value in identifiers}
    assert "DE89370400440532013000" not in every
    assert "DE12250501800004471100" not in every
    # Entered by hand, it stays so.
    insurer = contacts["Hanse Versicherung AG"]
    assert any(item.source is IdentifierSource.MANUAL for item in insurer.identifiers)
    # Domains are entered by hand only: the health insurer's letters teach none.
    assert contacts["Gesundkasse BKK"].identifiers == []
    (logo,) = [result for result in results if result.case.name == "31-absender-nur-kennung"]
    assert logo.lane is Lane.GREEN
    (best, *_) = logo.checks["contact"].candidates
    assert any(source.identifiers for source in best.sources)


def test_the_topic_is_set_by_an_identifier_and_a_signal_and_never_waits(
    fake_run: tuple[Evaluation, str],
) -> None:
    """The insurance group is employer and insurer: its personnel number and its policy number
    point to two topics. Each with the model sets the topic; both leave it empty with both as
    candidates; under a contact only suggested the topic is only suggested. Trained, the
    policy's letters are yellow for their type alone (only the model names it), never for
    the topic."""
    evaluation, _ = fake_run
    by_case = {
        (result.run, result.case.name): result
        for result in evaluation.results
        if result.case.name[:2] in {"39", "40", "41", "42"}
    }
    for run in Run:
        pay, policy, both, logo = (
            by_case[(run, name)]
            for name in (
                "39-lohnabrechnung-versicherung",
                "40-krankenversicherung-versicherungsschein",
                "41-kennungen-zweier-themen",
                "42-gelber-kontakt-thema",
            )
        )
        assert (pay.lane, pay.topic) == (Lane.GREEN, "Arbeit")
        lane = Lane.GREEN if run is Run.COLD else Lane.YELLOW
        assert (policy.lane, policy.topic) == (lane, "Krankenversicherung")
        check = both.checks["topic"]
        assert (both.lane, both.topic, check.value, check.suggestion) == (lane, None, None, None)
        assert policy.checks["topic"].ok and check.ok
        assert {"Arbeit", "Krankenversicherung"} <= {item.label for item in check.candidates}
        assert (logo.lane, logo.topic) == (Lane.YELLOW, None)
        assert logo.proposed["topic"] == "Krankenversicherung"


async def test_a_field_s_description_reaches_the_model() -> None:
    """The pay slip lists the base salary before the gross total; the description of the
    field asks for the gross total, and the prompt carries it."""
    evaluation = load_set(EVALUATION)
    (case,) = [item for item in evaluation.cases if item.name == "35-lohnabrechnung-gesamtbrutto"]
    asked: list[str] = []

    def model(item: Case) -> FakeLanguageModel | None:
        if item.fake is None:
            return None
        fake = item.fake

        def respond(request: StructuredRequest) -> JsonObject:
            asked.append(request.task)
            return fake.respond(request)

        return FakeLanguageModel(respond, model=FAKE_MODEL)

    container = evaluation_container(Run.COLD)
    environment = build_environment(container, settings_of(), model, Run.COLD)
    try:
        (result,) = await evaluate(replace(evaluation, cases=(case,)), environment)
    finally:
        await container.aclose()
    assert result.lane is Lane.GREEN, result.reasons
    assert any("Das Gesamtbrutto des Monats, nicht das Grundgehalt" in text for text in asked)


def test_the_fixed_answer_reads_the_keys_the_prompts_ask_for() -> None:
    """The fixed answers learn the field keys only from the rendered tasks: the chosen type's
    and those for every document in the proposal, every listed one for the fields node. A line
    of the document that looks like a field is not one."""

    def field(name: str, kind: FieldType = FieldType.TEXT, **more: Any) -> FieldDefinition:
        return builders.field(name, kind, **more)

    gross, period = field("Bruttolohn", FieldType.AMOUNT), field("Zeitraum", FieldType.PERIOD)
    total = field("Summe", FieldType.AMOUNT, description="Der Gesamtbetrag")
    method = field("Zahlart", FieldType.CHOICE, choices=["Karte", "Bar"])
    note = field("Notiz")
    text = Shortened(
        '- a9: "Im Text"\nDocument types, each with the keys of its fields:\n'
        "- Rechnung — fields: a9",
        0,
    )
    message = propose_task(
        [Listed("Stadtwerke", aliases=("SW",), topics=("Strom",))],
        [
            (Listed("Lohn", description="Gehaltsabrechnung"), [("a1", gross), ("a2", period)]),
            (Listed("Rechnung"), [("a3", total)]),
            (Listed("Leer"), []),
        ],
        [("a4", method), ("a5", note)],
        ["Steuer"],
        language="German",
    )
    every = {"a4": "Zahlart", "a5": "Notiz"}
    assert _proposal_keys(message, "Lohn") == {"a1": "Bruttolohn", "a2": "Zeitraum", **every}
    assert _proposal_keys(message, "Rechnung") == {"a3": "Summe", **every}
    assert _proposal_keys(message, "Leer") == every
    assert _proposal_keys(message, None) == every

    fake = FakeAnswer(classification={}, fields={}, lane=Lane.GREEN)
    request = StructuredRequest(
        system="",
        document=document_message(text),
        task=extract_task("Lohn", {"a1": gross, "a2": period, "a4": method}),
        schema={},
        schema_name=EXTRACT_SCHEMA,
    )
    fields = fake.respond(request)["fields"]
    assert isinstance(fields, dict) and list(fields) == ["a1", "a2", "a4"]


class Closing:
    """A model client that says whether it was closed."""

    model = endpoint = "stand-in"

    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


async def broken(*args: object, **kwargs: object) -> None:
    raise RuntimeError("the run failed")


async def test_the_model_s_client_is_closed_however_the_run_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Its connections are released, also after a failed run."""
    client = Closing()
    monkeypatch.setattr(evaluation_module, "language_model_of", lambda settings: client)
    monkeypatch.setattr(evaluation_module, "evaluate", broken)
    settings = settings_of(llm_base_url="http://ollama:11434/v1")
    with pytest.raises(RuntimeError):
        await run_evaluation(settings, cases=EVALUATION, output=tmp_path / "r.md")
    assert client.closed


async def test_anthropic_s_api_is_evaluated_with_its_adapter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`LEKTO_LLM_TYPE=anthropic`: the run asks Anthropic's adapter, made from the settings."""
    made: list[object] = []
    make = language_model_of

    def recorded(settings: Settings) -> object:
        made.append(make(settings))
        return made[-1]

    monkeypatch.setattr(evaluation_module, "language_model_of", recorded)
    monkeypatch.setattr(evaluation_module, "evaluate", broken)
    settings = settings_of(
        llm_type="anthropic",
        llm_base_url="https://api.anthropic.com/v1",
        llm_model="claude-sonnet-5-5",
        llm_anthropic_effort="medium",
    )
    with pytest.raises(RuntimeError):
        await run_evaluation(settings, cases=EVALUATION, output=tmp_path / "r.md")
    (model,) = made
    assert isinstance(model, AnthropicLanguageModel)
    assert (model.model, model.endpoint) == ("claude-sonnet-5-5", "api.anthropic.com")


def test_the_report_names_the_settings_of_the_openai_compatible_api(
    fake_run: tuple[Evaluation, str],
) -> None:
    _, text = fake_run
    assert "- LEKTO_LLM_TYPE: `openai-compatible`" in text
    assert "- LEKTO_LLM_TEMPERATURE: `0.0`" in text
    assert "- LEKTO_LLM_RESPONSE_FORMAT: `json_schema`" in text
    assert "LEKTO_LLM_ANTHROPIC_EFFORT" not in text  # it does not apply


async def test_the_report_names_anthropic_s_effort_not_the_settings_it_ignores(
    tmp_path: Path,
) -> None:
    settings = settings_of(llm_type="anthropic", llm_anthropic_effort="medium")
    report = tmp_path / "r.md"
    await run_evaluation(settings, cases=EVALUATION, fake=True, output=report, runs=[Run.COLD])
    text = report.read_text(encoding="utf-8")
    assert "- LEKTO_LLM_TYPE: `anthropic`" in text
    assert "- LEKTO_LLM_ANTHROPIC_EFFORT: `medium`" in text
    assert "LEKTO_LLM_TEMPERATURE" not in text
    assert "LEKTO_LLM_RESPONSE_FORMAT" not in text


async def test_each_document_of_the_corpus_is_named_in_the_relations() -> None:
    """Two documents of the corpus a case is related with stay two: `corpus:<name>` each."""
    owner = builders.user()
    space = builders.space(owner)
    case, first, second = (builders.processed(owner, space) for _ in range(3))

    def related(other: Document, state: RelationState) -> Related:
        relation = builders.relation(case, other, state=state)
        return Related(relation, other, Direction.REFERS_TO, changeable=True)

    class Relations:
        async def relations(self, actor: Actor, id: DocumentId) -> DocumentRelations:
            return DocumentRelations(
                refers_to=(related(first, RelationState.SET),),
                referred_by=(),
                suggested=(related(second, RelationState.SUGGESTED),),
                editable=True,
            )

    environment = cast("Environment", SimpleNamespace(relations=Relations()))
    result = cast("CaseResult", SimpleNamespace(document_id=case.id))
    names = {first.id: "corpus:strom-2025", second.id: "corpus:strom-2026"}
    assert await runner._relations(environment, owner, result, names) == {
        ("corpus:strom-2025", "set"),
        ("corpus:strom-2026", "suggested"),
    }


def test_a_change_no_check_backs_is_a_violation() -> None:
    """Whatever processing changed needs a passed check with that value: a field it took away as
    well."""
    from lekto.adapters.inbound.evaluation.runner import _violations

    space = builders.space(builders.user())
    before = builders.document(builders.user(), space)
    field, tags = FieldId(new_id()), {TagId(new_id()), TagId(new_id())}
    before.fields = {field: "x"}
    after = copy.deepcopy(before)
    after.fields = {}
    after.tag_ids = tags
    after.document_date = date(2026, 3, 31)

    def check(name: str, value: JsonValue) -> FieldCheck:
        return FieldCheck(field=name, outcome=Outcome.OK, confidence=1.0, value=value)

    backed = {
        TAGS: check(TAGS, [str(tag) for tag in sorted(tags, key=str, reverse=True)]),
        DOCUMENT_DATE: check(DOCUMENT_DATE, "2026-03-31"),
        field_key(field): check(field_key(field), None),
    }
    assert _violations(before, after, backed) == ()
    assert _violations(before, after, {**backed, TAGS: check(TAGS, [])}) == (
        "tags changed without a passed check",
    )
    assert _violations(before, after, {}) == (
        "tags changed without a passed check",
        "document date changed without a passed check",
        f"field {field} changed without a passed check",
    )
