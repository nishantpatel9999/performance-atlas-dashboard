"""Print a synthetic portfolio selection input. All amounts and records are invented."""
from datetime import date, timedelta
import json
from math import sin


def example():
    first = date(2021, 1, 1)
    last = date(2023, 12, 31)
    dates = [d.isoformat() for i in range((last - first).days + 1)
             if (d := first + timedelta(days=i)).weekday() < 5]
    keys = ["index_breakout", "index_carry", "rates", "metals"]
    groups = ["equity_indices", "equity_indices", "rates", "metals"]
    cost = 80
    members = {k: {"family": family, "equityPerContract": cents,
                   "allowedContracts": [1, 2], "asOf": "2020-12-31",
                   "source": "Synthetic per-contract ledger"}
               for k, family, cents in zip(keys, groups, [950000, 1100000, 1250000, 1400000])}
    sessions = []
    for i, d in enumerate(dates):
        common = sin(i * 0.26)
        moves = [common, 0.85 * common + 0.15 * sin(i * 0.9), sin(i * 0.55), sin(i * 0.17)]
        observations = {k: {"netPnl": int(550 + 2300 * move) - cost, "cost": cost,
                            "margin": 110000, "regulatoryMargin": 90000}
                        for k, move in zip(keys, moves)}
        sessions.append({"date": d, "members": observations})
    steps = ("hypothesis", "data_check", "backtest", "analyst_review", "red_team", "rule_freeze",
             "test_authorization", "test_result", "disposition")
    funnel = {"mandate": {"asOf": "2020-12-31", "source": "Synthetic research plan"},
              "holdoutStart": "2024-01-01",
              "strategies": [
                  {"strategyId": k, "decision": "eligible", "reason": "Synthetic desk example",
                   "steps": [{"stage": stage, "asOf": f"2020-11-{i:02}",
                              "source": f"Synthetic {k} {stage}"}
                             for i, stage in enumerate(steps, 1)]} for k in keys]}
    return {"evidenceKind": "synthetic", "asOf": dates[-1], "holdoutStart": funnel["holdoutStart"],
            "openingDate": "2020-12-31", "yearEndDates": [d for d in dates if d in {"2021-12-31", "2022-12-30", "2023-12-29"}],
            "ledgerSource": "Synthetic daily settlements", "costSource": "Synthetic unit costs",
            "membershipSource": "Synthetic four-strategy universe",
            "marginBasis": "dated_gross_schedule", "marginSource": "Synthetic broker schedule",
            "regulatorySource": "Synthetic regulatory floor", "openingPool": 10000000,
            "members": members, "sessions": sessions, "replayDates": dates,
            "fitDates": [d for d in dates if d >= "2022-01-01"], "controlMembers": keys,
            "mandate": {"maxFamilyShareBps": 6500, "maxMemberShareBps": 5500,
                        "maxMembersPerFamily": 1, "commonCashReserve": 1000000},
            "search": {"maxEvaluations": 80}, "funnel": funnel}


if __name__ == "__main__":
    print(json.dumps(example(), allow_nan=False))
