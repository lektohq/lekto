"""The Markdown report of `lekto calibrate`: numbers only, no names of contacts, types or
documents, so it can leave the instance (`.knowledge/plans/calibration.md`)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import floor

from lekto.core.services.calibration import ENOUGH, TARGET, Calibration, Curve, Step, Target

_TITLES = {
    Target.CONTACT: "Contact",
    Target.DOCUMENT_TYPE: "Type",
    Target.TOPIC: "Topic",
    Target.SPACE: "Space",
}
NONE = "\N{EN DASH}"  # a cell without a value
_DECIDING = (Target.CONTACT, Target.DOCUMENT_TYPE)  # the targets one threshold must serve


@dataclass(frozen=True)
class CalibrationInfo:
    """What the report names besides the measurement: when, and the settings now."""

    at: datetime
    method: str  # the classifier's
    classifier_threshold: float
    neighbours: int  # `LEKTO_NEIGHBOURS`; 0: off


def suggested_threshold(curves: Sequence[Curve]) -> float | None:
    """One threshold for the classifier (the judge has one): the highest of the lowest
    calibrated ones of contact and type; None if either has none."""
    found = [curve.suggested for curve in curves if curve.target in _DECIDING]
    if not found or any(value is None for value in found):
        return None
    return max(value for value in found if value is not None)


def render_calibration(calibration: Calibration, info: CalibrationInfo) -> str:
    lines = [
        "# Calibration of the thresholds",
        "",
        f"{info.at:%Y-%m-%d %H:%M} UTC · {calibration.examples} confirmed documents, "
        f"{calibration.held} held out (every fifth) · classifier {info.method}",
        "",
        f"A threshold is calibrated where at least {TARGET:.0%} of the values a signal names "
        f"from it on are right, counted where a step names at least {ENOUGH}. Each cell: how "
        "many held-out documents the signal names a value for (share of those tested), and "
        "how many of those rightly; shares are rounded down. A document without a contact or "
        "type counts too: what a signal names for it is wrong.",
        "",
        "The measure leans to the optimistic side: the model and the similar documents know "
        "documents confirmed after the held-out one, near-duplicates among them; topic and "
        "space count the best class of all, where the judge picks among the contact's topics "
        "and the uploader's spaces.",
        "",
        "## Classifier",
        "",
    ]
    threshold = suggested_threshold(calibration.classifier)
    lines += [
        f"`LEKTO_CLASSIFIER_THRESHOLD` now {info.classifier_threshold:.2f}, suggested "
        + (
            f"**{threshold:.2f}** (the higher of contact's and type's)."
            if threshold is not None
            else f"none: contact or type does not reach {TARGET:.0%}."
        ),
        "",
        *_table("From", calibration.classifier, _from),
        "",
        "## Similar documents",
        "",
    ]
    if not calibration.neighbours:
        lines.append(
            "Not measured: `LEKTO_NEIGHBOURS` is 0, or the search index has no embeddings."
        )
        return "\n".join(lines) + "\n"
    least = suggested_threshold(calibration.neighbours)
    abstained = ", ".join(f"{code} {count}" for code, count in calibration.abstained)
    lines += [
        f"`LEKTO_NEIGHBOURS` {info.neighbours}; looked for at {calibration.searched} held-out "
        f"documents: {calibration.unavailable} failed (index, embeddings), the signal "
        f"abstained at {sum(count for _, count in calibration.abstained)}"
        + (f" ({abstained})" if abstained else "")
        + ". A majority of those at least as similar names a value: two at least, more than "
        "half, for a contact no other carried by two.",
        "",
        "Least similarity suggested: "
        + (
            "none needed."
            if least == 0.0
            else f"**{least:.2f}**."
            if least is not None
            else f"none reaches {TARGET:.0%} for both contact and type."
        ),
        "",
        *_table("Least similarity", calibration.neighbours, _least),
        "",
        "### One similar document by its similarity",
        "",
        "How many similar documents fall in each step, and how many of them carry the held-out "
        "document's contact or type.",
        "",
        *_votes(calibration.votes),
    ]
    return "\n".join(lines) + "\n"


def _from(threshold: float) -> str:
    return f"{threshold:.2f}"


def _least(threshold: float) -> str:
    return "none" if threshold == 0.0 else f"{threshold:.2f}"


def _table(head: str, curves: Sequence[Curve], label: Callable[[float], str]) -> list[str]:
    titles = [_TITLES[curve.target] for curve in curves]
    rows = [
        f"| {head} | " + " | ".join(titles) + " |",
        "| --- | " + " | ".join("---" for _ in curves) + " |",
    ]
    for index, step in enumerate(curves[0].steps):
        cells = [_cell(curve.steps[index], curve.tested) for curve in curves]
        rows.append(f"| {label(step.threshold)} | " + " | ".join(cells) + " |")
    rows.append(
        f"| Lowest at {TARGET:.0%} | "
        + " | ".join(
            NONE if curve.suggested is None else label(curve.suggested) for curve in curves
        )
        + " |"
    )
    rows.append("| Tested | " + " | ".join(str(curve.tested) for curve in curves) + " |")
    return rows


def _cell(step: Step, tested: int) -> str:
    if not step.named:
        return NONE
    covered = step.named / tested if tested else 0.0
    return f"{step.named} ({_down(covered, 0)}) · {step.right} ({_down(step.share or 0.0, 1)})"


def _down(share: float, digits: int) -> str:
    """A share as a percentage rounded down: 97.98 % is not 98.0 %."""
    scale = 10**digits
    return f"{floor(share * 100 * scale + 1e-9) / scale:.{digits}f}%"


def _votes(curves: Sequence[Curve]) -> list[str]:
    steps = sorted({step.threshold for curve in curves for step in curve.steps})
    rows = [
        "| Similarity | " + " | ".join(_TITLES[curve.target] for curve in curves) + " |",
        "| --- | " + " | ".join("---" for _ in curves) + " |",
    ]
    for threshold in steps:
        cells = []
        for curve in curves:
            step = next((item for item in curve.steps if item.threshold == threshold), None)
            cells.append(
                NONE
                if step is None or not step.named
                else f"{step.named} · {step.right} ({_down(step.share or 0.0, 0)})"
            )
        label = "below 0.50" if threshold == 0.0 else f"{threshold:.2f} to {threshold + 0.05:.2f}"
        rows.append(f"| {label} | " + " | ".join(cells) + " |")
    return rows
