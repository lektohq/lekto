"""What the tests of both evaluations share: a client that is closed, a run that fails, and
the set with few cases.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-speed.md`."""

import json
import shutil
from pathlib import Path

from tests.repository import EVALUATION

ONE_CASE = "01-stromrechnung"


def small_set(directory: Path, *cases: str) -> Path:
    """A copy of the evaluation set in `directory` with the cases named alone (`ONE_CASE`
    without one) and the search queries that expect only these; the master data and the
    training corpus are whole."""
    kept = frozenset(cases or (ONE_CASE,))
    copied = directory / "set"
    shutil.copytree(EVALUATION, copied, ignore=shutil.ignore_patterns("reports"))
    for file in (copied / "cases").iterdir():
        if file.stem not in kept:
            file.unlink()
    queries = copied / "search" / "queries.json"
    data = json.loads(queries.read_text(encoding="utf-8"))
    data["queries"] = [query for query in data["queries"] if kept.issuperset(query["expected"])]
    queries.write_text(json.dumps(data), encoding="utf-8")
    return copied


class Closing:
    """A model client that says whether it was closed."""

    model = endpoint = "stand-in"

    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


async def broken(*args: object, **kwargs: object) -> None:
    raise RuntimeError("the run failed")
