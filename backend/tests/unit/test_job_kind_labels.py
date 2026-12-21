"""Every kind of job the worker runs, under the full configuration, has a name in the web UI
(`web/src/lib/jobs.ts`).

Why it is built so: `.knowledge/architecture/lekto-reasons-tests.md`."""

import re
from dataclasses import fields
from pathlib import Path

import pytest

from lekto.composition.container import build_services
from tests.builders import released_container

LABELS = Path(__file__).resolve().parents[3] / "web" / "src" / "lib" / "jobs.ts"


def test_every_job_kind_has_a_name_in_the_web_ui(monkeypatch: pytest.MonkeyPatch) -> None:
    services = build_services(released_container(monkeypatch))
    kinds = {
        kind
        for field in fields(services)
        for kind in getattr(getattr(services, field.name), "job_kinds", ())
    }
    assert {"mail.fetch", "webhooks.deliver", "updates.check"} <= kinds  # the services are found
    named = set(re.findall(r"^\t'([a-z_]+\.[a-z_]+)':", LABELS.read_text(encoding="utf-8"), re.M))
    assert sorted(kinds - named) == []
