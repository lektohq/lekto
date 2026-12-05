"""Put the variants `run.py` measured side by side, as Markdown.

    python report.py                      # every results/*.json
    python report.py images-0 images-2    # these labels, in this order

First per variant the hits (contact, document type, date, fields, facts, what only a picture
shows), the refusals of the images, the tokens and the time of the model's nodes; then per
document which variant got what right and its prompt tokens.
"""

import argparse
import json
from pathlib import Path
from typing import Any

RESULTS = Path(__file__).resolve().parent / "results"
MARKS = (("contact", "C"), ("document_type", "T"), ("document_date", "D"))


def load(labels: list[str]) -> list[dict[str, Any]]:
    paths = [RESULTS / f"{label}.json" for label in labels] or sorted(RESULTS.glob("*.json"))
    if missing := [str(path) for path in paths if not path.exists()]:
        raise SystemExit(f"not measured yet: {', '.join(missing)}")
    return [json.loads(path.read_text()) for path in paths]


def summary(variant: dict[str, Any]) -> list[str]:
    docs = variant["documents"]

    def count(name: str) -> str:
        return f"{sum(bool(doc['hits'].get(name)) for doc in docs)}/{len(docs)}"

    pictured = [doc for doc in docs if "pictured" in doc["hits"]]
    fields = [sum(doc["hits"]["fields"][index] for doc in docs) for index in (0, 1)]
    facts = [sum(doc["hits"]["facts"][index] for doc in docs) for index in (0, 1)]
    tokens = {
        name: sum(doc["tokens"][name] for doc in docs)
        for name in ("calls", "prompt", "completion", "cached")
    }
    model_s = sum(doc["model_ms"] for doc in docs) / 1000
    return [
        variant["label"],
        count("contact"),
        count("document_type"),
        count("document_date"),
        f"{fields[0]}/{fields[1]}",
        f"{facts[0]}/{facts[1]}",
        f"{sum(bool(doc['hits']['pictured']) for doc in pictured)}/{len(pictured)}",
        str(sum(bool(doc["images_refused"]) for doc in docs)),
        str(tokens["calls"]),
        f"{tokens['prompt']:,}",
        f"{tokens['completion']:,}",
        f"{tokens['cached']:,}",
        f"{model_s:.0f}",
        f"{model_s / len(docs):.1f}" if docs else "",
        f"{variant['seconds']:.0f}",
    ]


def per_document(variants: list[dict[str, Any]]) -> list[list[str]]:
    keys = list(dict.fromkeys(doc["key"] for variant in variants for doc in variant["documents"]))
    rows = []
    for key in keys:
        row = [key]
        for variant in variants:
            doc = next((doc for doc in variant["documents"] if doc["key"] == key), None)
            if doc is None:
                row += ["", ""]
                continue
            hits = doc["hits"]
            marks = "".join(mark if hits[name] else "·" for name, mark in MARKS)
            got, wanted = hits["fields"]
            marks += f" F{got}/{wanted}"
            got, wanted = hits["facts"]
            marks += f" I{got}/{wanted}"
            if "pictured" in hits:
                marks += " P" if hits["pictured"] else " ·"
            if doc["images_refused"]:
                marks += " (refused)"
            row += [marks, f"{doc['tokens']['prompt']:,}"]
        rows.append(row)
    return rows


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("labels", nargs="*", help="the variants, as run.py's --label")
    variants = load(parser.parse_args().labels)
    if not variants:
        raise SystemExit(f"no results in {RESULTS}")
    head = [
        "variant",
        "contact",
        "type",
        "date",
        "fields",
        "facts",
        "pictured",
        "refused",
        "calls",
        "prompt tokens",
        "completion",
        "cached",
        "model s",
        "s/doc",
        "wall s",
    ]
    print(table(head, [summary(variant) for variant in variants]))
    print()
    print(
        "C contact, T type, D date, F fields, I facts (identifiers), P what only a picture "
        "shows; · missed. The wall time counts in steps of 5 s (the polling)."
    )
    print()
    head = ["document"]
    for variant in variants:
        head += [variant["label"], "prompt"]
    print(table(head, per_document(variants)))


if __name__ == "__main__":
    main()
