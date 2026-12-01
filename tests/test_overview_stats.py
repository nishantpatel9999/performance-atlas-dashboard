import json

import pytest

from lab.performance.inputs import load_config, validate_bundle


def series(**extra):
    return dict(id="s", name="Source", kind="strategy", frequency="daily", periodsPerYear=252,
                currency="INDEX", times=[0, 1], equity=[1, 1.2], **extra)


def test_trade_csv_and_currency_pair_round_trip(tmp_path):
    (tmp_path / "trades.csv").write_text("time,pnl,capitalBase,netReturnFraction\n0,20,200,\n1,0,,0\n")
    diagnostics = [dict(name=n, unit="USD", times=[0, 1], values=v)
                   for n, v in [("Required margin", [10, None]), ("Account equity", [100, 110])]]
    spec = dict(marginDiagnostic="Required margin", equityDiagnostic="Account equity",
                basis="broker_requirement", sampling="Broker close")
    s = series(tradesCsv="trades.csv", tradeReturnBasis="Verified capital at trade entry",
               marginUtilization=spec, diagnostics=diagnostics)
    config = tmp_path / "manifest.json"
    config.write_text(json.dumps({"series": [s]}))
    result = load_config(config)
    row = result["series"][0]
    assert row["trades"] == [{"time": 0, "pnl": 20, "capitalBase": 200},
                             {"time": 1, "pnl": 0, "netReturnFraction": 0}]
    assert row["currency"] == "INDEX"
    assert row["diagnostics"] == diagnostics
    assert validate_bundle(result) == result
    for change in (dict(equityDiagnostic="Missing"), dict(marginDiagnostic="Account equity"),
                   dict(basis="unknown"), dict(equityDiagnostic="Required margin")):
        row["marginUtilization"] = dict(spec, **change)
        with pytest.raises(ValueError, match="marginUtilization"):
            validate_bundle(result)
    row["marginUtilization"] = {k: v for k, v in spec.items() if k != "equityDiagnostic"}
    with pytest.raises(ValueError, match="same three-letter"):
        validate_bundle(result)


@pytest.mark.parametrize("trade,basis", [({"capitalBase": 0}, "entry"), ({"capitalBase": -1}, "entry"),
    ({"capitalBase": 12}, ""), ({"netReturnFraction": -0.1}, "entry"),
    ({"netReturnFraction": 1, "capitalBase": 2}, "entry"), ({"netReturnFraction": 1}, None)])
def test_invalid_denominators(trade, basis):
    row = series(trades=[dict(time=0, pnl=10, **trade)])
    if basis is not None:
        row["tradeReturnBasis"] = basis
    with pytest.raises(ValueError):
        validate_bundle({"version": 1, "title": "Report", "series": [row]})


def test_trade_entry_time_and_cash_equity_csv(tmp_path):
    (tmp_path / "trades.csv").write_text("time,pnl,entryTime\n3,20,1\n")
    s = series(tradesCsv="trades.csv", tradeAccountEquityDiagnostic="Cash",
               diagnostics=[dict(name="Cash", unit="USD", times=[0, 3], values=[100, 120])],
               tradeSummary={"currency": "USD", "closedTrades": 1})
    s.update(times=[0, 3])
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"series": [s]}))
    row = load_config(cfg)["series"][0]
    assert row["trades"][0]["entryTime"] == 1
    row["trades"][0]["entryTime"] = 4
    with pytest.raises(ValueError, match="entryTime"):
        validate_bundle({"version": 1, "title": "Report", "series": [row]})


def test_mapped_trade_csv_preserves_exits_zero_and_explicit_percent_units(tmp_path):
    config = tmp_path / "config.json"
    csv = tmp_path / "closes.csv"
    csv.write_text("open,close,after_fees,return_pct\n0,1,2,2\n0,0,0,0\n")
    mapping = dict(entryTime="open", time="close", pnl="after_fees", netReturnPercent="return_pct")
    row = series(tradesCsv=csv.name, tradeColumns=mapping, tradeReturnBasis="Entry capital")
    config.write_text(json.dumps({"series": [row]}))
    assert load_config(config)["series"][0]["trades"] == [
        dict(time=0, entryTime=0, pnl=0, netReturnFraction=0),
        dict(time=1, entryTime=0, pnl=2, netReturnFraction=.02)]
    for bad in ({"time": "missing"}, {"time": "close", "pnl": "close"}, {"gross": "after_fees"}):
        config.write_text(json.dumps({"series": [dict(row, tradeColumns=bad)]}))
        with pytest.raises(ValueError):
            load_config(config)
