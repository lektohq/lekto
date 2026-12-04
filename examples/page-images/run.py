"""Measure what the page images bring (`LEKTO_LLM_PAGE_IMAGES`): upload example documents into
a Lekto instance of their own, as a person uploads them, and check what the model proposed
against the manifest.

    python run.py --url http://localhost:8020 --token lekto_... --label images-2

The token is an admin's (scope read_write). Creates the contacts, document types and fields the
manifest names, except the contacts only a logo names: the model is to read those from the
picture, not to pick them from the list. Then uploads the chosen documents without metadata,
waits until their processing ends and writes `results/<label>.json`: per document what the
model answered, what the manifest expects, the hits, the images sent, the tokens and the time
of the model's nodes. `report.py` puts the labels side by side. One fresh instance per variant
(README). Standard library only. Never point it at an instance with real documents.
"""

import argparse
import json
import re
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mcp-eval"))

from manifest import EXAMPLES, documents
from seed import Api, DuplicateError, field_value, master_data

RESULTS = Path(__file__).resolve().parent / "results"
KEYS = (
    # The hint only a picture shows (`pictured`).
    "gaertnerei-rechnung",
    "fahrrad-rechnung",
    "tsv-ruhen",
    "gesundkasse-familie",
    # Born digital, scanned, photographed, faxed, a screenshot, a receipt: what the images
    # cost and whether they change what the text alone gets right.
    "strom-2025",
    "strom-2024",
    "maler-rechnung",
    "werkstatt-2026",
    "hotel-bristol",
    "zahnarzt-hkp",
    "kuendigung-birkenweg",
    "konto-2024-01",
    "fernnetz-2025-08",
    "bon-grocery-00",
    "hu-2026",
)
MOST = 15
"""No more documents per run (`.knowledge/process/model-test-runs.md`)."""
LEGAL_FORMS = re.compile(
    r"\b(gmbh|mbh|ag|kg|e\.?\s?v|e\.?\s?k|co|ohg|ug|haftungsbeschränkt|bkk|ltd|inc|plc)\b\.?"
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--url", required=True, help="the Lekto instance, e.g. http://localhost:8020"
    )
    parser.add_argument("--token", required=True, help="an admin's API token (read_write)")
    parser.add_argument("--label", required=True, help="the variant, e.g. images-0 or images-2")
    parser.add_argument(
        "--keys", default=",".join(KEYS), help=f"manifest keys, comma-separated (at most {MOST})"
    )
    parser.add_argument(
        "--wait", type=int, default=900, help="seconds to wait for processing (default 900)"
    )
    arguments = parser.parse_args()
    keys = [key.strip() for key in arguments.keys.split(",") if key.strip()]
    if len(keys) > MOST:
        raise SystemExit(f"{len(keys)} documents: at most {MOST} per run")
    manifest = documents()
    by_key = {doc.get("key"): doc for doc in manifest}
    if missing := [key for key in keys if key not in by_key]:
        raise SystemExit(f"not in the manifest: {', '.join(missing)}")
    api = Api(arguments.url, arguments.token)
    report = measure(api, manifest, [by_key[key] for key in keys], arguments.wait)
    report["label"] = arguments.label
    RESULTS.mkdir(exist_ok=True)
    target = RESULTS / f"{arguments.label}.json"
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"written: {target}", file=sys.stderr)


def measure(
    api: Api, manifest: list[dict[str, Any]], chosen: list[dict[str, Any]], wait: int
) -> dict[str, Any]:
    master_data(api, [_without_pictured_contact(doc) for doc in manifest])
    names = {item["id"]: item["name"] for item in api.call("GET", "/fields")}
    started = time.monotonic()
    uploaded: dict[str, dict[str, Any]] = {}
    for doc in chosen:
        try:
            uploaded[doc["key"]] = api.upload(EXAMPLES / "files" / doc["file"], None)
        except DuplicateError:
            raise SystemExit(
                f"{doc['file']} lies in this instance already: one fresh instance per variant"
            ) from None
        print(f"uploaded {doc['key']}", file=sys.stderr)
    finished = _wait(api, {key: item["id"] for key, item in uploaded.items()}, wait)
    elapsed = time.monotonic() - started
    results = []
    for doc in chosen:
        details = finished[doc["key"]]
        log = api.call("GET", f"/documents/{details['id']}/log")
        results.append(evaluate(doc, details, log, names))
    return {"pipeline": api.call("GET", "/pipeline"), "seconds": elapsed, "documents": results}


def _without_pictured_contact(doc: dict[str, Any]) -> dict[str, Any]:
    return {**doc, "contact": None} if "contact" in (doc.get("pictured") or {}) else doc


def _wait(api: Api, ids: dict[str, str], wait: int) -> dict[str, dict[str, Any]]:
    """The documents' details once none of them is processing any more."""
    deadline = time.monotonic() + wait
    done: dict[str, dict[str, Any]] = {}
    while len(done) < len(ids):
        for key, id in ids.items():
            if key in done:
                continue
            details = api.call("GET", f"/documents/{id}")
            if details["processing"]["status"] != "processing":
                done[key] = details
                print(f"{details['processing']['status']}: {key}", file=sys.stderr)
        if len(done) < len(ids):
            if time.monotonic() > deadline:
                left = ", ".join(sorted(set(ids) - set(done)))
                raise SystemExit(f"still processing after {wait} s: {left}")
            time.sleep(5)
    return done


def evaluate(
    doc: dict[str, Any], details: dict[str, Any], log: list[dict[str, Any]], names: dict[str, str]
) -> dict[str, Any]:
    """What the model proposed for `doc` (the last run of `signal_llm`), the fields the
    document ended with, and the hits against the manifest."""
    signal = _last(log, "signal_llm")
    fields_run = _last(log, "fields")
    answer = (signal or {}).get("output", {}).get("answer") or {}
    proposed = {
        "contact": _value(answer.get("sender")),
        "document_type": answer.get("document_type") or answer.get("new_document_type"),
        "document_date": _value(answer.get("document_date")),
        "title": answer.get("title"),
    }
    ended = {names.get(id, id): value for id, value in (details.get("fields") or {}).items()}
    expected = {key: doc.get(key) for key in ("contact", "document_type", "document_date", "title")}
    wanted = doc.get("fields") or {}
    field_hits = sum(_same_field(wanted[name], ended.get(name)) for name in wanted)
    hits: dict[str, Any] = {
        "contact": _same_contact(expected["contact"], proposed["contact"]),
        "document_type": _same_text(expected["document_type"], proposed["document_type"]),
        "document_date": _same_date(expected["document_date"], proposed["document_date"]),
        "fields": [field_hits, len(wanted)],
    }
    pictured = doc.get("pictured") or {}
    if "contact" in pictured:
        hits["pictured"] = hits["contact"]
    elif "ticked" in pictured:
        word = pictured["ticked"].casefold()
        said = f"{proposed['title'] or ''} {proposed['document_type'] or ''}".casefold()
        hits["pictured"] = word in said
    runs = [run for run in (signal, fields_run) if run]
    return {
        "key": doc["key"],
        "file": doc["file"],
        "quality": doc.get("quality"),
        "pictured": pictured or None,
        "status": details["processing"]["status"],
        "expected": expected | {"fields": wanted},
        "proposed": proposed | {"fields": ended},
        "hits": hits,
        "images": (signal or {}).get("input", {}).get("images"),
        "images_refused": (signal or {}).get("output", {}).get("images_refused"),
        "tokens": _tokens(runs),
        "model_ms": sum(run["duration_ms"] for run in runs),
    }


def _last(log: list[dict[str, Any]], node: str) -> dict[str, Any] | None:
    found = [entry for entry in log if entry["node"] == node]
    return found[-1] if found else None


def _value(proposal: Any) -> Any:
    return proposal.get("value") if isinstance(proposal, dict) else proposal


def _tokens(runs: list[dict[str, Any]]) -> dict[str, int]:
    total = {"calls": 0, "prompt": 0, "completion": 0, "cached": 0}
    for run in runs:
        for entry in run.get("output", {}).get("tokens") or []:
            total["calls"] += 1
            for name in ("prompt", "completion", "cached"):
                total[name] += entry.get(name) or 0
    return total


def _plain(name: str) -> str:
    return " ".join(LEGAL_FORMS.sub(" ", name.casefold().replace("&", " ")).split())


def _same_contact(expected: str | None, said: Any) -> bool:
    """The same contact, without legal forms and case; the one name within the other counts."""
    if not expected or not isinstance(said, str) or not said.strip():
        return False
    want, got = _plain(expected), _plain(said)
    return bool(want and got) and (want in got or got in want)


def _same_text(expected: str | None, said: Any) -> bool:
    if not expected:
        return said is None
    return isinstance(said, str) and said.strip().casefold() == expected.casefold()


def _same_date(expected: str | None, said: Any) -> bool:
    if not expected or not isinstance(said, str):
        return False
    if said.strip() == expected:
        return True
    german = re.fullmatch(r"\s*(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\s*", said)
    if german:
        day, month, year = german.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}" == expected
    return False


def _same_field(expected: Any, got: Any) -> bool:
    if got is None:
        return False
    if isinstance(expected, dict):  # an amount
        return (
            isinstance(got, dict)
            and _decimal(got.get("amount")) == _decimal(expected["amount"])
            and got.get("currency") == expected["currency"]
        )
    if isinstance(expected, str) and "/" in expected and re.match(r"^\d{4}-", expected):
        return got == field_value("period", expected)
    return isinstance(got, str) and " ".join(got.split()) == " ".join(str(expected).split())


def _decimal(text: Any) -> Decimal | None:
    try:
        return Decimal(str(text))
    except InvalidOperation:
        return None


if __name__ == "__main__":
    main()
