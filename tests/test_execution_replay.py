"""Execution replay regressions on synthetic bars only."""
import unittest

import numpy as np
import pandas as pd

from lab.backtest import backtest
from lab.checks import execution_stress


class TestExecution(unittest.TestCase):
    def setUp(self):
        self.days = pd.date_range("2020-01-01", periods=5)
        self.bars = pd.DataFrame({"date": self.days, "symbol": "A", "close": 100.,
                                  "high": 100., "low": 100., "volume_usd": 10000.})

    def weights(self, values):
        return pd.DataFrame({"A": values}, index=self.days[:len(values)])

    def test_closed_signal_timing(self):
        self.bars["close"] = [100, 120, 132, 132, 132]
        w = self.weights([1])
        a = backtest(w, self.bars, cost_bp=0, execution="next_close")
        b = backtest(w, self.bars, cost_bp=0, execution="legacy")
        self.assertAlmostEqual(a.daily.price.sum(), .1)
        self.assertAlmostEqual(b.daily.price.sum(), .32)
        self.assertEqual(a.trades.index[0], self.days[1])
        partial = backtest(w, self.bars.iloc[:1], cost_bp=0, execution="next_close")
        self.assertEqual(partial.daily.traded.sum(), 0)

    def test_no_gap_fill_and_no_terminal_foresight(self):
        self.bars["close"] = [100, np.nan, 70, np.nan, np.nan]
        w = self.weights([1, 0])
        a = backtest(w, self.bars, cost_bp=0, execution="preclose")
        b = backtest(w, self.bars, cost_bp=0)
        self.assertAlmostEqual(a.daily.price.sum(), -.3)
        self.assertAlmostEqual(b.daily.price.sum(), 0)
        self.assertEqual(a.notes["missed_unquoted_orders"], 1)
        self.assertAlmostEqual(a.positions.iloc[-1, 0], .7)
        prefix = backtest(w, self.bars.iloc[:2], cost_bp=0, execution="preclose")
        pd.testing.assert_frame_equal(prefix.daily, a.daily.iloc[:2])

    def test_liquidation_funding_order(self):
        self.bars.loc[1, "low"] = 40
        day = self.days[1]
        times = [day + pd.Timedelta(hours=i) for i in (1, 3, 4)]
        prints = pd.DataFrame({"symbol": "A", "time": times, "rate": [.01, -.03, .05]})
        kw = dict(leverage=2, funding=prints, cost_bp=0)
        w = self.weights([1])
        known = backtest(w, self.bars, execution="preclose",
                         liquidation_times={(day, "A"): times[1]}, **kw)
        self.assertAlmostEqual(known.daily.loc[day, "funding"], -.01)
        unknown = backtest(w, self.bars, execution="preclose", **kw)
        self.assertAlmostEqual(unknown.daily.loc[day, "funding"], -.03)
        self.assertEqual(unknown.notes["ambiguous_liquidation_funding_bars"], 1)
        self.assertEqual(known.positions.iloc[2, 0], 0)

    def test_missing_funding_coverage(self):
        w = self.weights([1])
        coverage = pd.DataFrame({"A": True}, index=self.days)
        coverage.loc[self.days[1], "A"] = False
        with self.assertRaisesRegex(ValueError, "Incomplete funding"):
            backtest(w, self.bars, execution="preclose", funding_coverage=coverage)

    def test_capacity_cost_and_size(self):
        rows = dict(execution_stress(self.weights([1]), self.bars, capital_usd=1000,
                                     participation=.05, cost_bp=10))
        self.assertAlmostEqual(rows["next_close"].daily.traded.sum(), .5)
        self.assertAlmostEqual(rows["ten_times_capital"].daily.traded.sum(), .05)
        self.assertAlmostEqual(rows["double_cost"].daily.cost.sum(), -.001)

    def test_weekend_signal_and_price_gap(self):
        bars = self.bars.iloc[[2, 4]].copy()
        bars.loc[4, "date"] += pd.Timedelta(days=1)
        w = pd.DataFrame({"A": [1.]}, index=[bars.date.iloc[0]])
        r = backtest(w, bars, execution="next_close")
        self.assertEqual(r.trades.index[0].dayofweek, 0)
