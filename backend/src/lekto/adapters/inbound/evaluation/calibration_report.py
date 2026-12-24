"""The Markdown report of `lekto calibrate`: numbers only, no names of contacts, types or
documents (`.knowledge/plans/calibration.md`,
`.knowledge/architecture/lekto-reasons-inbound.md`)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import floor

from lekto.core.domain.classifier import Target
from lekto.core.domain.verdict import ClassifierThresholds
from lekto.core.services.calibration import ENOUGH, TARGET, Calibration, Curve, Step

_TITLES = {
    Target.CONTACT: "Contact",
    Target.DOCUMENT_TYPE: "Type",
    Target.TOPIC: "Topic",
    Target.SPACE: "Space",
    Target.TAGS: "Tags",
}
_VARIABLES = {
    Target.CONTACT: "LEKTO_CLASSIFIER_CONTACT_THRESHOLD",
    Target.DOCUMENT_TYPE: "LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD",
    Target.TOPIC: "LEKTO_CLASSIFIER_TOPIC_THRESHOLD",
    Target.SPACE: "LEKTO_CLASSIFIER_SPACE_THRESHOLD",
    Target.TAGS: "LEKTO_CLASSIFIER_TAG_THRESHOLD",
}
NONE = "\N{EN DASH}"  # a cell without a value
_VOTED = (Target.CONTACT, Target.TOPIC, Target.TAGS)
"""What the similar documents name, all with one least similarity (no type:
`.knowledge/decisions/2026-12-05-calibrated-thresholds.md`)."""


@dataclass(frozen=True)
class CalibrationInfo:
    """What the report names besides the measurement: when, and the settings now."""

    at: datetime
    method: str  # the classifier's
    classifier: ClassifierThresholds
    neighbours: int  # `LEKTO_NEIGHBOURS_COUNT`; 0: off
    min_similarity: float  # `LEKTO_NEIGHBOURS_MIN_SIMILARITY`


def suggested_similarity(curves: Sequence[Curve]) -> float | None:
    """One least similarity for the similar documents (the judge has one): the highest of the
    lowest calibrated ones of what they name (where they name enough to tell); None if one of
    them has none, or none names enough."""
    found = [curve.suggested for curve in curves if curve.target in _VOTED and curve.measured]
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
        "Tags count one by one: tested are the tags the held-out documents carry, named each "
        "tag a signal names; so the share of those tested can pass 100%.",
        "",
        "## Classifier",
        "",
        "Each field has its threshold; suggested is the lowest calibrated one.",
        "",
        *(
            f"- `{_VARIABLES[curve.target]}` now "
            f"{getattr(info.classifier, curve.target.value):.2f}, suggested "
            + (
                f"**{curve.suggested:.2f}**."
                if curve.suggested is not None
                else f"none: it does not reach {TARGET:.0%}."
                if curve.measured
                else "none: too few named to tell."
            )
            for curve in calibration.classifier
        ),
        "",
        *_table("From", calibration.classifier, _from),
        "",
        "## Similar documents",
        "",
    ]
    if not calibration.neighbours:
        lines.append(
            "Not measured: `LEKTO_NEIGHBOURS_COUNT` is 0, or the search index has no embeddings."
        )
        return "\n".join(lines) + "\n"
    least = suggested_similarity(calibration.neighbours)
    abstained = ", ".join(f"{code} {count}" for code, count in calibration.abstained)
    lines += [
        f"`LEKTO_NEIGHBOURS_COUNT` {info.neighbours}; looked for at {calibration.searched} "
        f"held-out documents: {calibration.unavailable} failed (index, embeddings), the signal "
        f"abstained at {sum(count for _, count in calibration.abstained)}"
        + (f" ({abstained})" if abstained else "")
        + ". A majority of those at least as similar names a value: two at least, more than "
        "half, for a contact no other carried by two. They name no type: its column only shows "
        "how often they would.",
        "",
        f"`LEKTO_NEIGHBOURS_MIN_SIMILARITY` now {info.min_similarity:.2f}, suggested "
        + (
            "**0** (all vote)."
            if least == 0.0
            else f"**{least:.2f}** (the highest of contact's, topic's and tags')."
            if least is not None
            else f"none: contact, topic or tags do not reach {TARGET:.0%}, or too few are named."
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
