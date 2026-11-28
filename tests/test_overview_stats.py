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
