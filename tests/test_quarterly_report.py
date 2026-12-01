from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path

import pytest

from lab.performance.inputs import load_config, validate_bundle


def example():
    return run_path(str(Path(__file__).with_name("test_quarterly_rebalance.py")))["problem"]()


def test_quarterly_report_uses_realized_equity_and_dated_weights(tmp_path):
    spec = example()
    (tmp_path / "quarters.json").write_text(json.dumps(spec))
    manifest = {"title": "Quarterly account", "series": [{"id": "book", "name": "Quarterly account",
                "periodsPerYear": 252, "quarterlyRebalanceFile": "quarters.json"}]}
    config = tmp_path / "config.json"
    config.write_text(json.dumps(manifest))
    bundle = load_config(config)
    assert validate_bundle(bundle) == bundle
    series = bundle["series"][0]
    events = series["evidence"]["quarterlyRebalance"]["schedule"]
    assert len(events) == 2
    assert events[0]["effective"] < events[1]["effective"]
    assert all(event["asOf"] < event["effective"] for event in events)
    assert events[0]["contracts"] != events[1]["contracts"]
    assert series["allocation"]["snapshots"][-1]["cumulativeDeposits"] == series["equity"][0]
    for key in ("equity", "allocation", "evidence"):
        bad = deepcopy(bundle)
        row = bad["series"][0]
        if key == "equity":
            row["equity"][-1] += 1
        elif key == "allocation":
            row["allocation"]["snapshots"][-1]["members"][0]["configuredContracts"] += 1
        else:
            row["evidence"]["quarterlyRebalance"]["schedule"][-1]["contracts"]["a"] += 1
        with pytest.raises(ValueError):
            validate_bundle(bad)
