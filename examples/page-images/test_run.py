"""The checks of `run.py` on made-up answers: no instance, no model.

python -m unittest discover -s examples/page-images
"""

import contextlib
import io
import sys
import unittest
from typing import Any
from unittest import mock

import report
import run

NAMES = {"f1": "Betrag"}


def evaluated(doc: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    """`doc` of the manifest against what the model answered in `signal_llm`."""
    log = [{"node": "signal_llm", "duration_ms": 0, "output": {"answer": answer}}]
    details = {"processing": {"status": "completed"}}
    return run.evaluate({"key": "k", "file": "k.pdf", **doc}, details, log, {}, NAMES)


BLANK: dict[str, Any] = {"contact": None, "document_type": None, "document_date": None}
"""A document the manifest names no contact, type or date for (a blank page)."""


class Nothing(unittest.TestCase):
    def test_naming_none_is_the_hit(self) -> None:
        said = {"sender": None, "document_type": None, "document_date": None}
        hits = evaluated(BLANK, said)["hits"]
        self.assertEqual(
            (hits["contact"], hits["document_type"], hits["document_date"]), (True, True, True)
        )

    def test_naming_one_is_a_miss(self) -> None:
        said = {
            "sender": {"value": "Muster Versicherung"},
            "document_type": "Rechnung",
            "document_date": {"value": "2025-05-17"},
        }
        hits = evaluated(BLANK, said)["hits"]
        self.assertEqual(
            (hits["contact"], hits["document_type"], hits["document_date"]), (False, False, False)
        )

    def test_the_report_counts_it(self) -> None:
        said = {"sender": None, "document_type": None, "document_date": None}
        variant = {
            "label": "v",
            "seconds": 0,
            "documents": [evaluated(BLANK, said) | {"images_refused": None}],
        }
        self.assertEqual(report.summary(variant)[1:4], ["1/1", "1/1", "1/1"])

    def test_a_named_contact_is_missed_by_naming_none(self) -> None:
        doc = {"contact": "Muster Versicherung AG", "document_date": "2025-05-17"}
        hits = evaluated(doc, {"sender": None, "document_date": None})["hits"]
        self.assertEqual((hits["contact"], hits["document_date"]), (False, False))


class Dates(unittest.TestCase):
    def test_a_day_as_a_document_writes_it(self) -> None:
        for said in (
            "2025-05-17",
            "17.05.2025",
            "17. 5. 2025",
            "17. Mai 2025",
            "17 May 2025",
            "May 17, 2025",
            " 17. Mai 2025 ",
        ):
            with self.subTest(said=said):
                self.assertTrue(run._same_date("2025-05-17", said))

    def test_another_day_or_no_day(self) -> None:
        for said in ("2025-05-18", "18. Mai 2025", "17. Mui 2025", "Mai 2025", "17.13.2025", 17):
            with self.subTest(said=said):
                self.assertFalse(run._same_date("2025-05-17", said))

    def test_a_period_by_its_days_however_written(self) -> None:
        wanted = {"start": "2025-03-01", "end": "2025-03-31"}
        for got in ("2025-03", "01.03.2025 - 31.03.2025", "1. März 2025 bis 31. März 2025", wanted):
            with self.subTest(got=got):
                self.assertTrue(run._same_field("2025-03-01/2025-03-31", got))
        self.assertFalse(run._same_field("2025-03-01/2025-03-31", "1. März 2025 bis 30. März 2025"))


class Again(unittest.TestCase):
    def test_without_a_run_before_it_says_so(self) -> None:
        argv = ["run.py", "--url", "http://127.128.129.23:9", "--token", "t", "--again"]
        with (
            mock.patch.object(sys, "argv", [*argv, "--label", "no-such-run"]),
            self.assertRaises(SystemExit) as stopped,
        ):
            run.main()
        self.assertIn("no-such-run.json", str(stopped.exception))

    def test_a_report_of_a_run_that_is_not_there_says_so(self) -> None:
        with (
            mock.patch.object(sys, "argv", ["report.py", "no-such-run"]),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as stopped,
        ):
            report.main()
        self.assertIn("no-such-run.json", str(stopped.exception))


if __name__ == "__main__":
    unittest.main()
