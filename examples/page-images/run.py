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
(README). `--again` checks the documents already there anew, after a change of the checks:
nothing is uploaded, no model asked. Standard library only. Never point it at an instance with
real documents.
"""

import argparse
import calendar
import json
import re
import sys
import time
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mcp-eval"))

from manifest import EXAMPLES, documents
from seed import DAY, Api, DuplicateError, all_documents, master_data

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
DATES = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})"  # 2025-05-17
    r"|(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})"  # 17.05.2025
    r"|(\d{1,2})\.?\s+([^\W\d_]+)\.?\s+(\d{4})"  # 17. Mai 2025, 17 May 2025
    r"|([^\W\d_]+)\.?\s+(\d{1,2}),?\s+(\d{4})"  # May 17, 2025
)
"""A day as the model may give it: as YYYY-MM-DD or as the documents write it (`_iso`)."""
GERMAN_MONTHS = ("jan", "feb", "mär", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "dez")
MONTHS = {name: number for number, name in enumerate(GERMAN_MONTHS, start=1)} | {
    "mar": 3,
    "may": 5,
    "oct": 10,
    "dec": 12,
}
"""A month by the first three letters of its German or English name."""
MONTH = re.compile(r"^(\d{4})-(\d{2})$")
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
    parser.add_argument(
        "--again",
        action="store_true",
        help="check the documents already in the instance anew (results/<label>.json stays)",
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
    chosen = [by_key[key] for key in keys]
    target = RESULTS / f"{arguments.label}.json"
    if arguments.again:
        if not target.exists():
            raise SystemExit(f"{target} is missing: --again checks a run measured before")
        report = json.loads(target.read_text())
        report["documents"] = check_again(api, chosen)
    else:
        report = measure(api, manifest, chosen, arguments.wait)
    report["label"] = arguments.label
    RESULTS.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"written: {target}", file=sys.stderr)


def measure(
    api: Api, manifest: list[dict[str, Any]], chosen: list[dict[str, Any]], wait: int
) -> dict[str, Any]:
    _, _, fields, _ = master_data(api, [_without_pictured_contact(doc) for doc in manifest])
    names = _field_names(fields.values())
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
    results = [_check(api, doc, finished[doc["key"]], names) for doc in chosen]
    return {"pipeline": api.call("GET", "/pipeline"), "seconds": elapsed, "documents": results}


def check_again(api: Api, chosen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checks of the chosen documents the instance holds, without uploading them."""
    names = _field_names(api.call("GET", "/fields"))
    held = {item["original_filename"]: item for item in all_documents(api)}
    results = []
    for doc in chosen:
        if doc["file"] not in held:
            raise SystemExit(f"{doc['file']} is not in this instance")
        details = api.call("GET", f"/documents/{held[doc['file']]['id']}")
        results.append(_check(api, doc, details, names))
    return results


def _field_names(fields: Iterable[dict[str, Any]]) -> dict[str, str]:
    return {item["id"]: item["name"] for item in fields}


def _check(
    api: Api, doc: dict[str, Any], details: dict[str, Any], names: dict[str, str]
) -> dict[str, Any]:
    log = api.call("GET", f"/documents/{details['id']}/log")
    review = api.call("GET", f"/documents/{details['id']}/review")
    return evaluate(doc, details, log, review, names)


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
    doc: dict[str, Any],
    details: dict[str, Any],
    log: list[dict[str, Any]],
    review: dict[str, Any],
    names: dict[str, str],
) -> dict[str, Any]:
    """What the model proposed for `doc` (the last run of `signal_llm`), the fields as the
    checks read its proposal (`GET /documents/{id}/review`: set, or suggested where unsure),
    the facts it read, and the hits against the manifest."""
    signal = _last(log, "signal_llm")
    fields_run = _last(log, "fields")
    answer = (signal or {}).get("output", {}).get("answer") or {}
    proposed = {
        "contact": _value(answer.get("sender")),
        "document_type": answer.get("document_type") or answer.get("new_document_type"),
        "document_date": _value(answer.get("document_date")),
        "title": answer.get("title"),
    }
    ended = _proposed_fields(review, names)
    expected = {key: doc.get(key) for key in ("contact", "document_type", "document_date", "title")}
    wanted = doc.get("fields") or {}
    field_hits = sum(_same_field(wanted[name], ended.get(name)) for name in wanted)
    facts = (signal or {}).get("output", {}).get("facts") or []
    read = {_fact(fact) for fact in facts if isinstance(fact, dict)}
    shown = {_fact(fact) for fact in doc.get("facts") or []}
    hits: dict[str, Any] = {
        "contact": _same_contact(expected["contact"], proposed["contact"]),
        "document_type": _same_text(expected["document_type"], proposed["document_type"]),
        "document_date": _same_date(expected["document_date"], proposed["document_date"]),
        "fields": [field_hits, len(wanted)],
        "facts": [len(shown & read), len(shown)],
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
        "proposed": proposed | {"fields": ended, "facts": facts},
        "hits": hits,
        "images": (signal or {}).get("input", {}).get("images"),
        "images_refused": (signal or {}).get("output", {}).get("images_refused"),
        "tokens": _tokens(runs),
        "model_ms": sum(run["duration_ms"] for run in runs),
    }


def _proposed_fields(review: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """The fields of the last check of the fields node: the value it set, or its suggestion
    where it was unsure; by field name."""
    runs = [node for node in review.get("nodes") or [] if node.get("node") == "fields"]
    found: dict[str, Any] = {}
    for check in runs[-1].get("fields") or [] if runs else []:
        field = check.get("field") or ""
        value = check.get("value") if check.get("value") is not None else check.get("suggestion")
        if field.startswith("field:") and value is not None:
            id = field.removeprefix("field:")
            found[names.get(id, id)] = value
    return found


def _fact(fact: dict[str, Any]) -> tuple[str, str]:
    """A fact by its kind and value, without case and spaces (the facts call's answer, the
    manifest's entry); its role does not count."""
    return str(fact.get("kind")), "".join(str(fact.get("value")).casefold().split())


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
    """The same contact, without legal forms and case; the one name within the other counts.
    Where the manifest names none, naming none is the hit (as `_same_text`, `_same_date`)."""
    named = said.strip() if isinstance(said, str) else ""
    if not expected:
        return not named
    want, got = _plain(expected), _plain(named)
    return bool(want and got) and (want in got or got in want)


def _same_text(expected: str | None, said: Any) -> bool:
    if not expected:
        return said is None
    return isinstance(said, str) and said.strip().casefold() == expected.casefold()


def _same_date(expected: str | None, said: Any) -> bool:
    """The same day, given as YYYY-MM-DD or as the document writes it (`DATES`: the prompt
    allows both)."""
    if not expected:
        return not said
    found = DATES.fullmatch(said.strip()) if isinstance(said, str) else None
    return found is not None and _iso(found) == expected


def _same_field(expected: Any, got: Any) -> bool:
    """The manifest's value and the one proposed: an amount by number and currency, a period
    by its first and last day (the manifest writes a month as `2025-08`; a field of text holds
    it as written), a day as `_same_date`, text without case and runs of spaces."""
    if got is None:
        return False
    if isinstance(expected, dict):  # an amount
        return (
            isinstance(got, dict)
            and _decimal(got.get("amount")) == _decimal(expected["amount"])
            and got.get("currency") == expected["currency"]
        )
    if (period := _period(expected)) is not None:
        return _period(got) == period
    if isinstance(got, str) and DAY.match(str(expected)):
        return _same_date(str(expected), got)
    return isinstance(got, str) and _words(got) == _words(str(expected))


def _period(value: Any) -> tuple[str, str] | None:
    if isinstance(value, dict) and "start" in value and "end" in value:
        return str(value["start"]), str(value["end"])
    if not isinstance(value, str):
        return None
    if month := MONTH.match(value.strip()):
        year, number = int(month[1]), int(month[2])
        last = calendar.monthrange(year, number)[1]
        return f"{year}-{number:02d}-01", f"{year}-{number:02d}-{last:02d}"
    days = [day for found in DATES.finditer(value) if (day := _iso(found)) is not None]
    return (days[0], days[1]) if len(days) == 2 else None


def _iso(found: re.Match[str]) -> str | None:
    """The day a match of `DATES` names, as YYYY-MM-DD; None where it names no month."""
    if found[1]:
        return f"{found[1]}-{found[2]}-{found[3]}"
    if found[4]:
        day, month, year = found[4], int(found[5]), found[6]
    else:
        day, name, year = found.group(7, 8, 9) if found[7] else found.group(11, 10, 12)
        month = MONTHS.get(name.casefold()[:3], 0)
    return f"{year}-{month:02d}-{int(day):02d}" if 1 <= month <= 12 else None


def _words(text: str) -> str:
    return " ".join(text.casefold().split())


def _decimal(text: Any) -> Decimal | None:
    try:
        return Decimal(str(text))
    except InvalidOperation:
        return None


if __name__ == "__main__":
    main()
