import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import research_evidence as ev, run_test, trials, runs


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "lab").mkdir()
        for filename in ("backtest.py", "universe.py", "data.py"):
            (self.root / "lab" / filename).write_text("# fixture")
        for obj in (runs, run_test, trials):
            self.enter(patch.object(obj, "ROOT", self.root))
        self.enter(patch.object(trials, "FILE", self.root / "Trials.csv"))
        (self.root / "prices").write_text("1")
        (self.root / "strategy.py").write_text(FIXTURE)
        plan = {k: "fixture" for k in ev.PLAN_FIELDS}
        plan["inputs"] = [dict(path="prices", source="fixture", retrieved="2026-01-01",
                               coverage="one observation", omissions="none")]
        self.plan = ev.record_plan(self.root, "Synthetic", plan)
        self.enter(patch.object(runs, "summary", return_value={"years": 1, "gross_sharpe": 1, "net_sharpe": 1}))

    def enter(self, cm):
        cm.start()
        self.addCleanup(cm.stop)

    def approved(self):
        folder, _ = ev.planned_run(self.root, "strategy.py", "validation", "base", self.plan, {},
                                    "validation", False)
        run_test.approve("strategy.py", "base", folder)
        return folder.parent

    def test_single_use_recovery_and_ledger(self):
        import csv
        base = self.approved()
        with patch.object(run_test, "finish", side_effect=RuntimeError("interrupted")), self.assertRaises(RuntimeError):
            run_test.open_one("strategy.py", "base")
        with self.assertRaises(ValueError):
            run_test.open_one("strategy.py", "base")
        run_test.recover("strategy.py", "base")
        trials.sync(None)
        with trials.FILE.open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["purpose"] for r in rows], ["validation", "final-test"])
        self.assertTrue((base / "TEST_DONE").is_file())

    def test_input_mismatch_before_open(self):
        base = self.approved()
        (self.root / "prices").write_text("2")
        with self.assertRaisesRegex(ValueError, "configuration mismatch"):
            run_test.open_one("strategy.py", "base")
        self.assertFalse((base / "TEST_STARTED").exists())

    def test_legacy_exact_and_luck(self):
        with self.assertRaisesRegex(ValueError, "Missing"):
            ev.exact_test({"run": "missing", "variant": "base"}, [], "Synthetic")
        self.assertEqual(trials.luck_line(1.1, 3), 0.0)


FIXTURE = """
import pandas as pd
from types import SimpleNamespace
from lab.runs import save_run
NAME = "Synthetic"
def run(period, variant, open_test=False):
    frame = pd.DataFrame({"x": [1.]})
    result = SimpleNamespace(**{k: frame for k in ("daily", "positions", "trades", "liquidations", "by_name")}, notes={})
    return save_run(NAME, period, variant, result, code_file=__file__)
"""
