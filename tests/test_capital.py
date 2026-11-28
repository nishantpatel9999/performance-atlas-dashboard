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


class CapitalPolicyTests(unittest.TestCase):
    def test_gross_deposits_use_opening_and_each_external_credit_including_after_a_gap(self):
        s = fixture(3)
        s["openingReserve"] = 29_999_000
        s["sessions"][0]["transfers"] = {"a": 50}
        s["sessions"][1]["flows"] = {"reserve": -500, "a": 1}
        b = replay(s)
        self.assertEqual(b["status"], "complete")
        p = b["policy"]
        self.assertEqual(p["status"], "breached")
        self.assertEqual(p["grossExternalDeposits"], 30_000_001)
        self.assertEqual(p["blockReasons"], ["gross_deposits"])
        self.assertEqual(p["breaches"]["gross_deposits"]["date"], s["sessionDates"][1])
        self.assertEqual(len(b["rows"]), 3)
        del s["sessions"][0]["observations"]["a"]["sigma"]
        partial = replay(s)
        self.assertEqual(partial["status"], "incomplete")
        self.assertEqual(partial["policy"]["status"], "breached")
        self.assertEqual(partial["policy"]["grossExternalDeposits"], 30_000_001)
        self.assertEqual(partial["policy"]["checkedCloses"], 0)

    def test_boundary_deposits_tighter_limits_and_opening_only_breach(self):
        s = fixture()
        s.update(openingReserve=29_999_000, maxDrawdownBps=5000, utilizationCapBps=9900)
        s["sessions"][1]["observations"]["a"]["longPnl"] = 1000
        p = replay(s)["policy"]
        self.assertEqual(p["status"], "within_observed_limits")
        self.assertEqual(p["grossExternalDeposits"], 30_000_000)
        self.assertEqual(p["limits"]["maxDrawdownBps"], 2000)
        self.assertEqual(p["limits"]["utilizationCapBps"], 7500)
        s["maxGrossDepositsCents"] = 999
        b = replay(s)
        self.assertEqual(b["policy"]["breaches"]["gross_deposits"]["stage"], "opening")
        s["maxGrossDepositsCents"] = True
        with self.assertRaises(ValueError):
            replay(s)

    def test_time_weighted_drawdown_respects_pnl_before_funding_and_cost_after_funding(self):
        s = fixture(2)
        s["sessions"][1].update(flows={"a": 1000})
        s["sessions"][1]["observations"]["a"].update(longPnl=-200, direction=0, costPerSide=18)
        b = replay(s)
        # Existing position lost 20% before the deposit. Exit cost then
        # consumed 18/1800 of the funded account. Linked return = .8*.99.
        self.assertEqual(b["rows"][-1]["equity"], 1782)
        self.assertAlmostEqual(b["policy"]["maxDrawdownFraction"], .208)
        self.assertEqual(b["policy"]["blockReasons"], ["drawdown"])
        s["sessions"][1]["observations"]["a"]["costPerSide"] = 0
        p = replay(s)["policy"]
        self.assertEqual(p["maxDrawdownFraction"], .2)
        self.assertEqual(p["status"], "within_observed_limits")
        s["maxDrawdownBps"] = 1999
        self.assertEqual(replay(s)["policy"]["status"], "breached")

    def test_matched_broker_margin_boundary_one_cent_and_stale_mark(self):
        s = fixture(1)
        s["sessions"][0]["brokerClose"] = {"source":"Synthetic broker", "time":"2020-01-01T16:00:00-05:00",
            "quantities":{"a":1}, "margin":750, "adjustments":{"house":650}}
        self.assertEqual(replay(s)["policy"]["peakUtilization"], .75)
        self.assertEqual(replay(s)["policy"]["status"], "within_observed_limits")
        mark = s["sessions"][0]["brokerClose"]
        mark.update(margin=751, adjustments={"house":651})
        p = replay(s)["policy"]
        self.assertEqual(p["breaches"]["utilization"]["marginBasis"], "broker_requirement")
        self.assertEqual(p["blockReasons"], ["utilization"])
        mark["time"] = "2020-01-02T16:00:00-05:00"
        p = replay(s)["policy"]
        self.assertEqual(p["status"], "unverified")
        self.assertIsNone(p["peakUtilization"])
        self.assertTrue(p["gaps"])

    def test_partial_replay_retains_confirmed_prefix_breach_and_distinguishes_gaps(self):
        s = fixture()
        del s["sessions"][1]
        p = replay(s)["policy"]
        self.assertEqual(p["status"], "unverified")
        self.assertFalse(p["depositCoverageComplete"])
        s["utilizationCapBps"] = 999
        b = replay(s)
        self.assertEqual(len(b["rows"]), 1)
        self.assertEqual(b["policy"]["status"], "breached")
        self.assertEqual(b["policy"]["blockReasons"], ["utilization"])
        self.assertEqual(b["policy"]["gaps"][0]["date"], s["sessionDates"][1])

    def test_cli_breach_keeps_bundle_and_activity_rows(self):
        s = fixture(1)
        s["maxGrossDepositsCents"] = 999
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "policy.json")
            path.write_text(json.dumps(s))
            for flags in ([], ["--activity"]):
                cmd = [sys.executable, "-m", "lab.capital", str(path), *flags]
                run = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(len(json.loads(run.stdout)["rows"]), 1)

    def test_linked_drawdown_uses_prior_wealth_peak_across_withdrawal_and_deposit(self):
        s = fixture(4)
        for row in s["sessions"][1:]:
            row["observations"]["a"]["canFill"] = False
        s["sessions"][1]["observations"]["a"]["longPnl"] = 1000
        s["sessions"][1]["flows"] = {"a": -1000}
        s["sessions"][2]["observations"]["a"]["longPnl"] = -100
        s["sessions"][2]["flows"] = {"a": 2000}
        s["sessions"][3]["observations"]["a"]["longPnl"] = -290
        s["maxDrawdownBps"] = 1900
        good = replay(s)
        self.assertEqual([r["equity"] for r in good["rows"]], [1000, 1000, 2900, 2610])
        self.assertEqual(good["policy"]["grossExternalDeposits"], 3000)
        self.assertEqual(good["policy"]["maxDrawdownFraction"], .19)
        self.assertEqual(good["policy"]["status"], "within_observed_limits")
        s["maxDrawdownBps"] = 1899
        bad = replay(s)
        self.assertEqual(bad["rows"], good["rows"])
        self.assertEqual(bad["summary"], good["summary"])
        self.assertEqual(bad["policy"]["blockReasons"], ["drawdown"])

    def test_withdrawal_to_zero_and_trading_exhaustion_have_different_policy_results(self):
        s = fixture(2)
        last = s["sessions"][-1]
        last["observations"]["a"]["direction"] = 0
        last["flows"] = {"a": -1000}
        p = replay(s)["policy"]
        self.assertEqual(p["status"], "unverified")
        self.assertEqual(p["maxDrawdownFraction"], 0)
        self.assertEqual(p["blockReasons"], [])
        self.assertEqual(p["gaps"][0]["check"], "utilization")
        last["flows"] = {"a": 1000}
        last["observations"]["a"]["longPnl"] = -1000
        p = replay(s)["policy"]
        self.assertEqual(p["status"], "breached")
        self.assertEqual(p["maxDrawdownFraction"], 1)
        self.assertEqual(p["blockReasons"], ["drawdown"])
