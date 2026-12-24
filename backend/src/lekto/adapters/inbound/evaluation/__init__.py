"""The evaluation set: synthetic documents with expected metadata and a training corpus, run
through the signals, the judge and the fields node to compare models, cold and trained
(`python -m lekto.composition evaluate`)."""

from lekto.adapters.inbound.evaluation.cases import (
    Case,
    EvaluationSet,
    EvaluationSetError,
    Run,
    load_set,
)
from lekto.adapters.inbound.evaluation.report import RunInfo, render, summarise
from lekto.adapters.inbound.evaluation.runner import CaseResult, Environment, evaluate
from lekto.adapters.inbound.evaluation.search import (
    Backend,
    ModelResult,
    SearchRun,
    SearchRunInfo,
    SearchServices,
    evaluate_search,
    load_queries,
)
from lekto.adapters.inbound.evaluation.search_report import render_search

__all__ = [
    "Backend",
    "Case",
    "CaseResult",
    "Environment",
    "EvaluationSet",
    "EvaluationSetError",
    "ModelResult",
    "Run",
    "RunInfo",
    "SearchRun",
    "SearchRunInfo",
    "SearchServices",
    "evaluate",
    "evaluate_search",
    "load_queries",
    "load_set",
    "render",
    "render_search",
    "summarise",
]
