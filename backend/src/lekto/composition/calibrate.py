"""`python -m lekto.composition calibrate`: measure the classifier's threshold and the least
similarity of the neighbours on the confirmed documents of this instance and write a Markdown
report with numbers only (`core.services.calibration`). It only reads: the classifier learns in
memory, nothing is stored; each held-out document's start is embedded once.

Why it is built so: `.knowledge/architecture/lekto-reasons-composition.md`.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from lekto.adapters.inbound.evaluation.calibration_report import (
    CalibrationInfo,
    render_calibration,
)
from lekto.composition.container import (
    build_container,
    build_services,
    classifier_policy_of,
    neighbours_policy_of,
)
from lekto.composition.errors import ConfigurationError
from lekto.composition.settings import Settings, named
from lekto.core.services.calibration import Calibration, CalibrationService
from lekto.core.services.classification.signals import NeighboursSignal
from lekto.core.services.classifier import HOLDOUT_FROM

DEFAULT_OUTPUT = Path("calibration.md")


@dataclass(frozen=True)
class CalibrationRun:
    report: Path
    calibration: Calibration


async def run_calibration(
    settings: Settings, *, output: Path | None = None, progress: bool = False
) -> CalibrationRun:
    if settings.classifier_type == "none":
        raise ConfigurationError(
            f"{named('classifier_type')} is none: there is no classifier to calibrate"
        )
    report = (output or DEFAULT_OUTPUT).resolve()
    # Before measuring: where the report goes must take it.
    if not report.parent.is_dir() or not os.access(report.parent, os.W_OK):
        raise ConfigurationError(f"cannot write the report to {report}: give --output")
    container = build_container(settings)
    try:
        services = build_services(container, settings)
        assert services.classifier is not None
        neighbours = (
            NeighboursSignal(
                container.unit_of_work,
                container.object_store,
                container.search_index,
                container.embeddings,
                neighbours_policy_of(settings),
            )
            if settings.neighbours_count
            and container.search_index is not None
            and container.embeddings is not None
            else None
        )
        say: Callable[[int, int], None] | None = _progress if progress else None
        calibration = await CalibrationService(services.classifier, neighbours).measure(say)
        method = services.classifier.name
    finally:
        await container.aclose()
    if calibration is None:
        raise ConfigurationError(
            f"fewer than {HOLDOUT_FROM} confirmed documents: too few to hold some out"
        )
    info = CalibrationInfo(
        at=datetime.now(UTC),
        method=method,
        classifier=classifier_policy_of(settings).thresholds,
        neighbours=settings.neighbours_count,
        min_similarity=settings.neighbours_min_similarity,
    )
    text = render_calibration(calibration, info)
    try:
        report.write_text(text, encoding="utf-8")
    except OSError:
        print(text, flush=True)  # the report on stdout when it cannot be written
        raise
    return CalibrationRun(report, calibration)


def _progress(done: int, of: int) -> None:
    if done == of or done % 25 == 0:
        print(f"similar documents: {done} of {of}", flush=True)
