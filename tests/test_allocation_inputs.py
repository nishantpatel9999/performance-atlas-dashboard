"""Synthetic acceptance tests for capital and contracts manifest inputs."""
import json
import tempfile
import unittest
from pathlib import Path

from lab.performance.inputs import load_config, parse_time, validate_bundle


class AllocationInputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.row = dict(id="p", name="Book", kind="portfolio", currency="INDEX", periodsPerYear=252,
                        frequency="daily", times=[parse_time(d) for d in ("2024-01-01", "2024-01-05")],
                        equity=[100, 110])

    def build(self):
        path = self.base / "config.json"
        path.write_text(json.dumps({"series": [self.row]}))
        return load_config(path)["series"][0]

    def test_csv_filters_portfolio_honors_zero_and_preserves_missing(self):
        (self.base / "weights-and-contracts.csv").write_text(
            "portfolio,strategy_id,admitted_timestamp_utc,capital_budget_usd,new_contracts,old_contracts\n"
            "Book,s1,2024-01-01,5000,0,12\n"
            "other,s1,2024-01-01,888,3,0\n"
            "Book,s2,2024-01-03,,2,18\n")
        self.row["allocationCsv"] = "weights-and-contracts.csv"
        alloc = self.build()["allocation"]
        self.assertEqual(alloc["currency"], "USD")
        self.assertEqual(alloc["snapshots"][-1]["members"], [
            {"strategyId": "s1", "sizingBudget": 5000, "configuredContracts": 0},
            {"strategyId": "s2", "sizingBudget": None, "configuredContracts": 2}])
        self.assertNotIn("cumulativeDeposits", alloc["snapshots"][-1])
        self.assertEqual(alloc["observations"], [])

    def test_legacy_index_and_cash_evidence(self):
        self.row["evidence"] = {"stagedFunding": {"initialCapital": 20, "committedCapital": 25, "finalEquity": 26},
                                "sourceEquityCurrency": "USD", "instrument": "Futures portfolio",
                                "membership": [{"strategyId": "s", "joined": "2024-01-01", "capital": 50, "lots": 3}],
                                "capitalSizing": {"funding": "One shared cash pool."}}
        self.row["diagnostics"] = [{"name": "Capital committed", "unit": "USD",
                                    "times": self.row["times"], "values": [20, 30]}]
        self.assertNotIn("allocation", self.build())

    def test_equal_target_snapshot_units(self):
        plan = dict(asOf="2024-01-04", mode="whole_contract", currency="USD",
                    targetPerMember=100, policy="Floor to whole contracts.",
                    members=[dict(id="a", quantity=2, budget=80)])
        self.row["evidence"] = {"equalTarget": plan}
        self.assertEqual(self.build()["evidence"]["equalTarget"], plan)
        plan["members"][0]["quantity"] = 0.25
        with self.assertRaisesRegex(ValueError, "quantity"):
            self.build()
        plan["mode"] = "fractional_benchmark"
        self.assertEqual(self.build()["evidence"]["equalTarget"], plan)
        plan["members"].append(plan["members"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.build()

    def test_requires_explicit_csv(self):
        (self.base / "weights-and-contracts.csv").write_text("unrelated header")
        self.assertNotIn("allocation", self.build())

    def test_basis_and_unknown_members(self):
        self.row["allocation"] = {"version": 1, "currency": "USD", "cashModel": "pooled"}
        data = self.build()["allocation"]
        self.assertEqual((data["observationBasis"], data["snapshots"], data["observations"]), ("unknown", [], []))
        self.row["allocation"].update(snapshots=[{"date": "2024-01-01"}, {"date": "2024-01-02", "members": []},
                                                 {"date": "2024-01-03", "members": None}])
        for basis in ("broker", "modeled"):
            self.row["allocation"]["observationBasis"] = basis
            data = self.build()["allocation"]
            self.assertEqual(data["observationBasis"], basis)
            self.assertNotIn("members", data["snapshots"][0])
            self.assertEqual(data["snapshots"][1]["members"], [])
            self.assertIsNone(data["snapshots"][2]["members"])
        self.row["allocation"]["observationBasis"] = "approximate"
        with self.assertRaisesRegex(ValueError, "observationBasis"):
            self.build()

    def test_canonical_sidecar_with_distinct_session_date(self):
        self.row["allocationFile"] = "capital.json"
        base = {"version": 1, "currency": "USD", "cashModel": "unknown"}
        point = {"time": "2024-01-02T00:05:00Z", "date": "2024-01-01", "grossContracts": 2, "byStrategy": {"a": 2}}
        path = self.base / "capital.json"
        path.write_text(json.dumps(dict(base, observations=[point])))
        result = self.build()["allocation"]["observations"][0]
        self.assertEqual(result["time"], parse_time(point["time"]))
        self.assertEqual(result["date"], point["date"])
        for bad in [dict(point, grossContracts=1), dict(point, grossContracts=1.5), dict(point, date="x")]:
            with self.subTest(bad=bad):
                path.write_text(json.dumps(dict(base, observations=[bad])))
                with self.assertRaises(ValueError):
                    self.build()

    def test_demo_allocation_reconciles_to_funded_sleeves(self):
        from lab.performance.demo import demo_bundle
        book = demo_bundle()["series"][0]
        allocation = book["allocation"]
        self.assertEqual(allocation["observations"], [])
        self.assertEqual(allocation["observationBasis"], "modeled")
        self.assertEqual(allocation["startingFunding"], book["equity"][0])
        self.assertEqual([s["accountEquity"] for s in allocation["snapshots"]], book["equity"])
        for snapshot in allocation["snapshots"]:
            self.assertEqual(sum(m["sizingBudget"] for m in snapshot["members"]), allocation["startingFunding"])
            self.assertTrue(all("configuredContracts" not in m for m in snapshot["members"]))

    def test_ordinary_report_without_inputs(self):
        self.assertNotIn("allocation", self.build())
