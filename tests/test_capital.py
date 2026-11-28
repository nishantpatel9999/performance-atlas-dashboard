import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lab.capital import activity, floor_evidence, replay, sized


def fixture(n=3, funding="pooled"):
    dates = [f"2020-01-{i:02d}" for i in range(1, n+1)]
    member = {"symbol":"F1", "assetClass":"futures", "sector":"Index", "admission":dates[0],
              "admissionReason":"Approved synthetic forward history"}
    observation = {"direction":1, "longPnl":0, "canFill":True, "costPerSide":0, "margin":100,
                   "marginSource":"Synthetic", "marginFrom":dates[0], "marginTo":dates[-1],
                   "drawdown":100, "sigma":1, "riskSource":"Synthetic", "riskAsOf":"2019-12-31"}
    sessions = [{"date":d, "observations":{"a":dict(observation)}} for d in dates]
    sessions[0]["flows"] = {"a":1000}
    return {"funding":funding, "sessionDates":dates, "members":{"a":member}, "sessions":sessions,
            "openingReserve":0, "policyAsOf":"2019-12-31", "designReserve":200}


class CapitalTests(unittest.TestCase):
    def test_floors_and_band(self):
        o = fixture()["sessions"][0]["observations"]["a"]
        def step():
            return floor_evidence(o, "2020-01-01")
        self.assertEqual(step()["binding"], ["combinedStress"])
        o["drawdown"] = 0
        self.assertEqual(step()["binding"], ["collateral"])
        o["sigma"] = 5
        self.assertEqual(step()["step"], 320)
        o["historicalPeakMargin"] = 450
        self.assertEqual(step()["step"], 450)
        self.assertEqual([sized(v,100,2) for v in (179,180,299,300)], [1,2,2,3])

    def test_deposits_turnover_and_missed_exit(self):
        s = fixture()
        s["sessions"][0]["observations"]["a"]["costPerSide"] = 2
        s["sessions"][1]["flows"] = {"a":300}
        s["sessions"][1]["observations"]["a"].update(longPnl=-10, direction=-1, costPerSide=2)
        s["sessions"][2]["observations"]["a"].update(canFill=False, direction=0, longPnl=10)
        b = replay(s)
        self.assertEqual([r["equity"] for r in b["rows"]], [998,1280,1250])
        self.assertEqual([r["netPnl"] for r in b["rows"]], [-2,-18,-30])
        self.assertEqual(b["summary"]["maxDrawdown"], 50)
        self.assertEqual(b["rows"][-1]["members"]["a"]["closeQty"], -3)
        self.assertEqual(activity(b)["rows"][-1]["marginUsd"], 3)

    def test_gap_stops_path(self):
        for key in ("sigma", "costPerSide", "longPnl", "margin"):
            s = fixture()
            del s["sessions"][1]["observations"]["a"][key]
            b = replay(s)
            self.assertEqual(len(b["rows"]), 1)
            self.assertIsNone(b["summary"])
            self.assertIn(key, b["gap"]["reason"])
        s = fixture()
        del s["sessions"][1]
        self.assertEqual(replay(s)["gap"]["date"], s["sessionDates"][1])
        s = fixture()
        s["sessions"][1]["observations"]["a"]["riskAsOf"] = "2021-01-01"
        self.assertEqual(replay(s)["status"], "incomplete")

    def test_admission_and_attribution(self):
        s = fixture()
        s["members"]["b"] = dict(s["members"]["a"], admission=s["sessionDates"][1])
        for r in s["sessions"][1:]:
            r["observations"]["b"] = dict(r["observations"]["a"])
        s["openingReserve"] = 1500
        s["sessions"][1]["transfers"] = {"b":500}
        b = replay(s)
        self.assertEqual(b["rows"][1]["equity"], 2500)
        self.assertEqual(b["rows"][1]["fundingFlow"], 0)
        self.assertEqual(b["rows"][1]["instrumentOverlap"], {"F1":["a","b"]})
        self.assertEqual(b["rows"][1]["concentratedClusters"], ["Index"])
        self.assertEqual(b["rows"][1]["reserveCash"], 1000)
        self.assertEqual(sum(b["summary"]["peakContributors"].values()), b["summary"]["peakClosingMargin"])
        s["sessions"][0]["flows"]["a"] = 399
        self.assertEqual(replay(s)["rows"][0]["members"]["a"]["closeQty"], 0)

    def test_stress_and_recovery(self):
        s = fixture(6)
        s["sessions"][0]["flows"]["a"] = 4000
        s["sessions"][2]["observations"]["a"]["longPnl"] = -20
        s["sessions"][3]["observations"]["a"]["longPnl"] = 50
        rows = replay(s)["rows"]
        self.assertEqual([r["members"]["a"]["closeQty"] for r in rows[:5]], [1,10,5,6,7])
        self.assertEqual(rows[2]["drawdownLevel"], 1)
        self.assertTrue(rows[3]["recovering"])

    def test_margin_breach_and_silo(self):
        s = fixture(8)
        for r in s["sessions"][1:7]:
            r["observations"]["a"].update(canFill=False, margin=600)
        s["sessions"][7]["observations"]["a"]["margin"] = 600
        rows = replay(s)["rows"]
        self.assertEqual(rows[5]["marginBreachSessions"], 5)
        self.assertTrue(rows[6]["marginReduction"])
        self.assertEqual(rows[6]["margin"], 600)
        self.assertEqual(rows[7]["margin"], 0)
        s = fixture(2, "siloed")
        s["openingReserve"] = 9000
        s["sessions"][1]["observations"]["a"].update(canFill=False, margin=2000)
        row = replay(s)["rows"][1]
        self.assertEqual(row["members"]["a"]["siloShortfall"], 1000)
        self.assertGreater(row["freeCollateral"], 0)

    def test_broker_requirement_and_offsets(self):
        s = fixture()
        evidence = {"source":"Synthetic clearing report", "time":"2020-01-03T16:00:00-05:00",
                    "quantities":{"a":2}, "margin":150, "adjustments":{"spread credit":-50}}
        s["sessions"][-1]["brokerClose"] = evidence
        b = replay(s)
        self.assertEqual(b["rows"][-1]["margin"], 150)
        self.assertEqual(activity(b)["rows"][-1]["marginBasis"], "broker_requirement")
        evidence["margin"] = 500
        self.assertEqual(replay(s)["status"], "incomplete")
        evidence["quantities"]["a"] = 3
        self.assertIn("quantities", replay(s)["gap"]["reason"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "input.json")
            path.write_text(json.dumps(fixture()))
            cmd = [sys.executable, "-m", "lab.capital", str(path)]
            self.assertEqual(json.loads(subprocess.check_output(cmd))["status"], "complete")
            sidecar = json.loads(subprocess.check_output(cmd + ["--activity"]))
            self.assertEqual(sidecar["rows"][0]["overnight"], 1)
