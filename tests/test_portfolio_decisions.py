import unittest

import numpy as np
import pandas as pd

from lab import portfolio_decisions as d


class PortfolioDecisionsTests(unittest.TestCase):
    def test_peak_and_opening_drawdown(self):
        p, amount = d.drawdowns(pd.Series([-.10, .0, .02]))
        self.assertAlmostEqual(p.min(), -.1)
        p, amount = d.drawdowns(pd.Series([.5, -.3]))
        self.assertAlmostEqual(p.min(), -.2)
        self.assertAlmostEqual(amount.min(), -.3)

    def test_raw_weights_and_tail_invariance(self):
        idx = pd.date_range("2020", periods=150)
        data = pd.DataFrame(np.random.default_rng(10).normal(size=(150, 2)), index=idx, columns=["a","b"])
        w = d.admit(pd.Series({"a":.4}), "b", .125)
        self.assertAlmostEqual(w.a,.35)
        parts, _, _ = d.replay(data, w)
        early, _, _ = d.replay(data.iloc[:120], w)
        pd.testing.assert_frame_equal(parts.iloc[:120], early)

    def test_forward_and_ownership(self):
        rows = [dict(name="a", paper=.5, funded=0), dict(name="b", paper=.5, funded=0)]
        book = {"rows": rows}
        self.assertEqual(d.select_record(book, "funded")[0].sum(),0)
        self.assertEqual(d.select_record(book, "paper")[0].sum(),1)
        record = {"identity":"funded","effectiveDate":"2020-01-02","riskWeights":{"a":.25},"approvedBy":"owner"}
        book["decisions"] = [record]
        with self.assertRaises(ValueError):
            d.select_record(book,"funded","2020-01-01")
        self.assertEqual(d.select_record(book,"funded","2020-01-03")[0].a,.25)
        s = pd.Series([.1,.2,.3], index=pd.date_range("2020-01-01",periods=3))
        self.assertEqual(d.forward_evidence(s.index,s,record)["netPnlFractionOfOpeningCapital"],.3)
