"""`python -m lekto.composition evaluate`: run the evaluation set against the configured
language model (or the set's fixed answers) and write a Markdown report.

Why it is built so: `.knowledge/architecture/lekto-reasons-composition.md`.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from lekto.adapters.inbound.evaluation import (
    Case,
    CaseResult,
    Environment,
    EvaluationSet,
    Run,
    RunInfo,
    evaluate,
    load_set,
    render,
    summarise,
)
from lekto.adapters.outbound.anthropic import AnthropicLanguageModel
from lekto.adapters.outbound.memory import (
    BagOfWordsEmbeddings,
    FakeLanguageModel,
    MemorySearchIndex,
)
from lekto.adapters.outbound.openai_compat import OpenAiCompatLanguageModel
from lekto.adapters.outbound.sklearn import SklearnClassifier
from lekto.composition.container import (
    Container,
    build_memory_container,
    build_services,
    classification_nodes,
    language_model_of,
    retry_policy_of,
)
from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import Settings, named, reported
from lekto.core.domain.documents import Document
from lekto.core.domain.pipeline import NODES, Node, NodeResult, Outcome
from lekto.core.ports.llm import LanguageModel
from lekto.core.services._executors import NodeExecutor
from lekto.core.services.classification.prompts import EXTRACT_PROMPT, PROPOSE_PROMPT
from lekto.core.services.classification.signals import FactsSignal
from lekto.core.services.pipeline import PipelineService
from lekto.core.services.relating import RelateNode

FAKE_MODEL = "fixed answers"
PIPELINE_VERSION = "evaluation"

# The settings the report names; those the chosen API does not use (`Settings.applies`) not.
REPORTED = (
    "llm_type",
    "llm_anthropic_effort",
    "llm_max_text",
    "llm_max_tags",
    "llm_temperature",
    "llm_response_format",
    "master_data_contact_match_threshold",
    "master_data_contact_suggest_threshold",
    "locale_currency",
    "classifier_contact_threshold",
    "classifier_document_type_threshold",
    "classifier_topic_threshold",
    "classifier_space_threshold",
    "classifier_tag_threshold",
    "neighbours_count",
    "neighbours_min_similarity",
)


@dataclass(frozen=True)
class Evaluation:
    report: Path
    results: list[CaseResult]
    false_green: int
    green_but_wrong: int
    violations: int


EMBEDDING_DIMENSIONS = BagOfWordsEmbeddings.DIMENSIONS
"""Length of the bag-of-words vectors the trained run indexes with."""


def evaluation_container(run: Run) -> Container:
    """The adapters of a run, all in memory: for the trained one a search index with
    bag-of-words vectors and the scikit-learn classifier."""
    settings = Settings.model_construct()
    container = build_memory_container(settings=settings)
    if run is Run.COLD:
        return container
    return replace(
        container,
        search_index=MemorySearchIndex(
            dimensions=EMBEDDING_DIMENSIONS, locales=settings.items_of("search_locales")
        ),
        embeddings=BagOfWordsEmbeddings(dimensions=EMBEDDING_DIMENSIONS),
        classifier=SklearnClassifier(),
    )


class _Passes:
    """A node the evaluation leaves out: it passes without doing anything."""

    async def run(self, document: Document) -> NodeResult:
        return NodeResult(outcome=Outcome.OK)


def build_environment(
    container: Container,
    settings: Settings,
    model_for: Callable[[Case], LanguageModel | None],
    run: Run = Run.COLD,
) -> Environment:
    """The evaluation's services on the container's adapters. The pipeline of a case runs the
    signals, the judge and the fields node with `model_for(case)`, the other nodes pass through,
    and there are no automatic retries: a model that cannot be reached ends the case red at
    once. Taken-over documents (the training corpus) pass the signals, the judge and the
    fields node as in the container. In the cold run the classifier and the similar documents
    abstain."""
    if run is Run.TRAINED:
        settings = settings.model_copy(
            update={
                "embedding_dimensions": EMBEDDING_DIMENSIONS,
                "embedding_document_prefix": None,
                "embedding_query_prefix": None,
            }
        )
    services = build_services(container, settings)
    uow, clock, store = container.unit_of_work, container.clock, container.object_store
    trained = run is Run.TRAINED
    classifier = services.classifier if trained else None
    index = container.search_index if trained else None
    embeddings = container.embeddings if trained else None

    def pipeline_for(case: Case | None) -> PipelineService:
        model = None if case is None else model_for(case)
        # The text is stored: the nodes before the signals pass, and the codes of pages and
        # the places of quotes are not read.
        executors: dict[Node, NodeExecutor] = {
            node: _Passes() for node in NODES if node is not Node.RECEIVE
        }
        executors |= classification_nodes(
            container,
            settings,
            model=model,
            classifier=classifier,
            index=index,
            embeddings=embeddings,
            facts=FactsSignal(uow, store),
            locator=None,
        )
        executors[Node.RELATE] = RelateNode(zone=settings.zone)
        return PipelineService(
            uow,
            clock,
            store,
            executors,
            pipeline_version=PIPELINE_VERSION,
            suggest_contact=settings.master_data_contact_suggest_threshold,
            retry=replace(retry_policy_of(settings), max_attempts=1),
            poor_reading=settings.ocr_poor_reading_threshold,
            zone=settings.zone,
        )

    return Environment(
        store=store,
        users=services.users,
        master_data=services.master_data,
        documents=services.documents,
        pipeline_for=pipeline_for,
        run=run,
        indexing=services.indexing if trained else None,
        classifier=classifier,
        profiles=services.profiles,
        relations=services.relations,
    )


async def run_evaluation(
    settings: Settings,
    *,
    cases: Path,
    fake: bool = False,
    output: Path | None = None,
    progress: bool = False,
    runs: Sequence[Run] = tuple(Run),
) -> Evaluation:
    """Run the set in `cases`, cold and trained (or the `runs` given); write the report to
    `output` (default: `<cases>/reports/<date>-<model>.md`). Without `fake`,
    LEKTO_LLM_BASE_URL is required."""
    evaluation = load_set(cases)
    model: OpenAiCompatLanguageModel | AnthropicLanguageModel | None = None
    if not fake:
        if settings.llm_base_url is None:
            raise ConfigurationError(
                f"{named('llm_base_url')} is not set; configure a model or use --fake"
            )
        model = language_model_of(settings)
    try:
        return await _run(evaluation, settings, model, cases, fake, output, progress, runs)
    finally:
        if model is not None:
            await model.aclose()  # its connections


async def _run(
    evaluation: EvaluationSet,
    settings: Settings,
    model: OpenAiCompatLanguageModel | AnthropicLanguageModel | None,
    cases: Path,
    fake: bool,
    output: Path | None,
    progress: bool,
    runs: Sequence[Run],
) -> Evaluation:

    def model_for(case: Case) -> LanguageModel | None:
        return model if not fake else fake_model_for(case)

    def report_progress(result: CaseResult) -> None:
        print(
            f"{result.run}: {result.case.name}: {result.lane_name} ({result.seconds:.1f} s)",
            flush=True,
        )

    started = datetime.now(UTC)
    results: dict[Run, list[CaseResult]] = {}
    for run in runs:
        container = evaluation_container(run)
        environment = build_environment(container, settings, model_for, run)
        try:
            results[run] = await evaluate(
                evaluation, environment, progress=report_progress if progress else None
            )
        finally:
            await container.aclose()
    info = RunInfo(
        model=FAKE_MODEL if model is None else model.model,
        endpoint="memory" if model is None else model.endpoint,
        started=started,
        prompts=f"{PROPOSE_PROMPT}, {EXTRACT_PROMPT}",
        settings=reported(settings, *(name for name in REPORTED if settings.applies(name))),
        fake=fake,
        training=len(evaluation.training),
    )
    path = output or cases / "reports" / f"{started:%Y-%m-%d}-{slug(info.model)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    summaries = {run: summarise(items, fake=fake) for run, items in results.items()}
    path.write_text(render(results, summaries, info), encoding="utf-8")
    return Evaluation(
        path,
        [result for items in results.values() for result in items],
        sum(len(summary.false_green) for summary in summaries.values()),
        sum(len(summary.green_but_wrong) for summary in summaries.values()),
        sum(len(summary.violations) for summary in summaries.values()),
    )


def fake_model_for(case: Case) -> FakeLanguageModel:
    """The model that gives the case's fixed answers (`--fake`)."""
    if case.fake is None:
        raise ConfigurationError(f"case {case.name} has no fixed answer for --fake")
    return FakeLanguageModel(case.fake.respond, model=FAKE_MODEL)


def slug(name: str) -> str:
    """A model's name as a report's file name has it."""
    return re.sub(r"[^a-z0-9.]+", "-", name.casefold()).strip("-") or "model"
