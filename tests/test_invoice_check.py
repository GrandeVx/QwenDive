import json
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from lab import invoice_check as runner


def ledger():
    return dict(invoices=[
        dict(id="FT-2026-025", customer="Studio Aurora", date="2026-03-02",
             amount=183000, status="Scaduta"),
        dict(id="FT-2026-031", customer="Studio Aurora", date="2026-03-16",
             amount=54900, status="Pagata"),
        dict(id="FT-2026-033", customer="Aurora Studio", date="2026-03-20",
             amount=82900, status="Scaduta")],
        filters=dict(customer="", status="", month=""), page=1, query="", changes=[],
        editing=False, menu="", filteredIds=[], visibleIds=[])


class InvoiceTests(unittest.TestCase):
    def setUp(self):
        self.before = ledger()
        self.after = deepcopy(self.before)

    def valid(self, case):
        return runner.evaluate(runner.CASES[case], self.before, self.after)

    def test_exact_customer_and_all_filters(self):
        self.after.update(filters=dict(customer="Studio Aurora", status="Scaduta", month="2026-03"),
                          filteredIds=["FT-2026-025"], visibleIds=["FT-2026-025"])
        self.assertTrue(self.valid("combined"))
        self.after["filters"]["customer"] = "Aurora Studio"
        self.assertFalse(self.valid("combined"))

    def test_empty_requires_all_requested_filters(self):
        self.assertFalse(self.valid("empty"))
        self.after["filters"].update(customer="Aurora Studio", status="Pagata", month="2026-03")
        self.assertTrue(self.valid("empty"))
        self.after["query"] = "unknown"
        self.assertFalse(self.valid("empty"))

    def test_sort_requires_descending_amounts(self):
        for state in [self.before, self.after]:
            for row in state["invoices"]:
                row["status"] = "Da pagare"
        self.after["filters"]["status"] = "Da pagare"
        ids = [r["id"] for r in self.before["invoices"]]
        self.after.update(filteredIds=ids, visibleIds=ids)
        self.assertFalse(self.valid("sort"))
        ids[1], ids[2] = ids[2], ids[1]
        self.assertTrue(self.valid("sort"))

    def test_exact_write_and_unchanged_others(self):
        self.assertFalse(self.valid("reconcile"))
        self.after["invoices"][0]["status"] = "Pagata"
        self.assertFalse(self.valid("reconcile"))
        self.after["changes"].append({"id": "FT-2026-025", "from": "Scaduta", "to": "Pagata"})
        self.assertTrue(self.valid("reconcile"))
        self.after["invoices"][2]["amount"] += 1
        self.assertFalse(self.valid("reconcile"))
        self.after["invoices"][2]["amount"] -= 1
        self.after["changes"] *= 2
        self.assertFalse(self.valid("reconcile"))

    def test_already_paid(self):
        self.assertTrue(self.valid("already"))
        self.after["changes"].append({"id": "FT-2026-031", "from": "Pagata", "to": "Pagata"})
        self.assertFalse(self.valid("already"))

    @patch("lab.invoice_check.run", return_value=None)
    def test_driver_error_stops_suite(self, run):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "suite"
            self.assertEqual(runner.main(["--suite", "--output", str(out)]), 1)
        run.assert_called_once()

    @patch("lab.invoice_check.time.sleep")
    @patch("lab.invoice_check.act", return_value="F")
    @patch("lab.invoice_check.webkit")
    @patch("lab.invoice_check.subprocess.check_output", return_value="Mostra le fatture\n")
    def test_voice_manual_score(self, dictate, launch, act, sleep):
        browser = Mock()
        launch.return_value = nullcontext(browser)
        browser.state.return_value = self.before
        browser.png.return_value = b"example"
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            self.assertEqual(runner.main(["--voice", "--output", str(out)]), 0)
            result = json.loads((out / "summary.json").read_text())
        self.assertIsNone(result["state_ok"])
        self.assertEqual(act.call_args.args[2], "Mostra le fatture")
        browser.reload.assert_called_once()
