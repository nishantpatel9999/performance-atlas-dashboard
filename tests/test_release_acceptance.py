"""Recorded desk outcomes and portable synthetic report integration."""
import csv
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lab.performance.evidence import read_payload

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/performance"


class ReleaseAcceptance(unittest.TestCase):
    def test_documented_desk_outcomes(self):
        vault = ROOT / "vault"
        with (vault / "3 Research Log/_desk/Trials.csv").open() as source:
            rows = list(csv.DictReader(source))
        cases = {
            "Bond Trend Demeaned": None,
            "Crypto Low-MAX Long Leg": None,
            "ETF TSMOM 12-Month": "passed, zone confirms",
            "Crypto Thin Losers": "keep on paper only",
            "SPY Volatility Managed": "keep, paper only",
        }
        book = (vault / "4 Book/Book.md").read_text()
        for name, verdict in cases.items():
            with self.subTest(strategy=name):
                history = [row for row in rows if row["strategy"] == name]
                self.assertTrue(history)
                tests = [Path(row["run"]).name for row in history if row["period"] == "test"]
                stage = "Passed" if verdict else "Killed"
                folder = vault / "2 Strategies" / stage / name
                if verdict:
                    record = (folder / "Test.md").read_text()
                    self.assertIn(verdict, record)
                    self.assertEqual(len(tests), 1)
                    self.assertIn(tests[0], record)
                else:
                    self.assertIn("**FAIL**", (folder / "Build.md").read_text())
                    self.assertEqual({row["period"] for row in history}, {"train"})
                member = re.search(r"^\| " + re.escape(name) + r" \|(.+)$", book, re.M)
                if name in {"Crypto Thin Losers", "SPY Volatility Managed"}:
                    self.assertIsNotNone(member)
                    fields = [field.strip() for field in member[1].split("|")]
                    self.assertEqual(fields[1:4], ["paper", "0% (no money)", "50%"])
                else:
                    self.assertIsNone(member)
        self.assertIn("ETF TSMOM 12-Month stays out", book)

    def test_source_marks_to_offline_report_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "synthetic.html"
            def run(module, *args):
                subprocess.run([sys.executable, "-m", module, *args], cwd=ROOT, check=True)
            run("lab.performance", "--config", EXAMPLE / "report.json", "--output", html)
            payload, _ = read_payload(html.read_text())
            with (EXAMPLE / "monthly-marks.csv").open() as source:
                rows = list(csv.DictReader(source))
            columns = {"two-sleeve-book": "portfolio", "trend": "trend", "carry": "carry"}
            self.assertEqual(set(columns), {series["id"] for series in payload["series"]})
            for row in rows:
                self.assertEqual(float(row["portfolio"]), float(row["trend"]) + float(row["carry"]))
            for series in payload["series"]:
                sid = series["id"]
                self.assertEqual(series["equity"], [float(row[columns[sid]]) for row in rows])
                manifest = Path(tmp) / (sid + ".json")
                run("lab.performance.evidence", "--html", html, "--series", sid, "--out", manifest)
                run("lab.performance.evidence", "--html", html, "--series", sid, "--check", manifest)
                self.assertEqual(json.loads(manifest.read_text())["identity"]["series_id"], sid)

    def test_funded_replay_to_report(self):
        from lab import capital, portfolio_decisions, research_evidence
        from lab.performance.inputs import load_config
        from lab.performance.build import render_bundle

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dates = ["2020-01-02", "2020-01-03"]
            observation = dict(direction=1, longPnl=0, canFill=True, costPerSide=0, margin=100,
                               marginSource="Synthetic", marginFrom=dates[0], marginTo=dates[-1],
                               drawdown=100, sigma=1, riskSource="Synthetic", riskAsOf="2019-12-31")
            spec = dict(funding="pooled", openingReserve=0, designReserve=200,
                        policyAsOf="2019-12-31", sessionDates=dates, sessions=[
                            dict(date=dates[0], observations={"a": observation}),
                            dict(date=dates[1], observations={"a": dict(observation, longPnl=25)})])
            source = root / "observations.json"
            source.write_text(json.dumps(spec))
            inventory = [dict(path=source.name, source="Synthetic", retrieved=dates[-1],
                              coverage="Two futures settlements", omissions="None")]
            proof = research_evidence.inputs_at(root, inventory)[0]
            plan = dict.fromkeys(research_evidence.PLAN_FIELDS, "Synthetic integration case")
            plan["inputs"] = inventory
            plan_id = research_evidence.record_plan(root, "a", plan)
            self.assertEqual(proof["sha256"], research_evidence.digest(source))
            decision = dict(identity="funded", effectiveDate="2019-12-31", approvedBy="Fixture owner",
                            riskWeights={"a": 1}, capitalCents={"a": 1000})
            weights, approved = portfolio_decisions.select_record(
                {"rows": [{"name": "a"}], "decisions": [decision]}, "funded", dates[0])
            spec = json.loads(source.read_text())
            spec["members"] = {name: dict(symbol="F1", sector="Index", assetClass="futures",
                                          admission=approved["effectiveDate"], admissionReason=plan_id)
                               for name in weights.index if weights[name] > 0}
            spec["sessions"][0]["flows"] = approved["capitalCents"]
            result = capital.replay(spec)
            self.assertEqual(result["status"], "complete")
            self.assertEqual([r["netPnl"] for r in result["rows"]], [0, 25])
            (root / "activity.json").write_text(json.dumps(capital.activity(result)))
            with (root / "settlements.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["date", "equity"])
                writer.writerows((r["date"], r["equity"] / 100) for r in result["rows"])
            config = root / "report.json"
            config.write_text(json.dumps(dict(version=1, title="Synthetic funded book", series=[
                dict(id=approved["identity"], name="Funded", kind="portfolio", currency="USD",
                     frequency="daily", periodsPerYear=252, csv="settlements.csv",
                     activityFile="activity.json")])))
            report = root / "index.html"
            render_bundle(load_config(config, output=report), report)
            payload, _ = read_payload(report.read_text())
            series, = payload["series"]
            self.assertEqual(series["id"], "funded")
            self.assertEqual(series["equity"], [10, 10.25])
            self.assertEqual([r["marginUsd"] for r in series["activity"]["rows"]],
                             [r["margin"] / 100 for r in result["rows"]])
