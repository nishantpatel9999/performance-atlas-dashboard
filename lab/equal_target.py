"""Reconcile fixed whole-contract equal-target proposals on a common settlement ledger."""
import argparse
import json
import sys
from fractions import Fraction
from math import fsum
from pathlib import Path

from .capital import Missing, ceildiv, day, field, firm_policy, fixed_pool_policy, floor_evidence, integer, label


def prepare_ledger(spec):
    if field(spec, "currency") != "USD" or field(spec, "unit") != "cent":
        raise ValueError("Supply integer US cents")
    if field(spec, "funding") != "pooled" or field(spec, "cashFlows") != "opening_only":
        raise ValueError("This fixed-size replay requires pooled funding and opening cash only")
    for key in ("maxDrawdownBps", "utilizationCapBps"):
        minimum = 1 if key == "utilizationCapBps" else 0
        if integer(spec, key, minimum) > 10000:
            raise ValueError(f"{key} exceeds 10000 basis points")
    integer(spec, "openingPool", 1)
    members = field(spec, "members")
    if not isinstance(members, dict) or not members:
        raise ValueError("Declare the full included member universe")
    start = day(spec, "stepDate")
    proofs = {}
    for key in sorted(members):
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Empty strategy ID")
        member = members[key]
        proof = floor_evidence(member, start)
        increment = integer(member, "stepIncrement", 1) if "stepIncrement" in member else 1
        proof.update(appliedStep=ceildiv(proof["step"], increment) * increment,
                     contractsPerOrder=integer(member, "contractsPerOrder", 1),
                     maxOrders=integer(member, "maxOrders", 1) if "maxOrders" in member else None)
        proofs[key] = proof
    dates = field(spec, "sessionDates")
    if (not isinstance(dates, list) or not dates or
            any(day({"date": d}, "date") != d for d in dates) or dates != sorted(set(dates))):
        raise ValueError("Declare unique increasing expected session dates")
    if start > dates[0] or day(spec, "asOf") < dates[-1]:
        raise ValueError("Fix unit steps before replay and date selection after all search inputs")
    label(spec, "ledgerSource")
    label(spec, "marginSource")
    sessions = field(spec, "sessions")
    if not isinstance(sessions, list):
        raise ValueError("sessions must be an array")
    actual = [day(s, "date") for s in sessions]
    if actual != sorted(set(actual)) or set(actual) - set(dates):
        raise ValueError("Unexpected, duplicate or unordered sessions")
    if actual != dates:
        raise Missing(f"missing expected settlement {min(set(dates) - set(actual))}")
    marks = []
    for s in sessions:
        if set(s) - {"date", "members"}:
            raise ValueError("Only dated per-member settlement records are supported")
        observations = field(s, "members")
        if not isinstance(observations, dict) or observations.keys() != proofs.keys():
            raise Missing(f"member set differs at {s['date']}")
        lines = []
        for key in proofs:
            obs = observations[key]
            position = integer(obs, "position")
            if abs(position) > 1:
                raise ValueError("One unit supports one signed contract at settlement")
            margin = integer(obs, "marginPerContract", 1)
            if not day(obs, "marginFrom") <= s["date"] <= day(obs, "marginTo"):
                raise Missing(f"margin for {key} at {s['date']}")
            lines.append((integer(obs, "netPnl"), abs(position) * margin))
        marks.append((s["date"], lines))
    return proofs, marks


def prepare(spec):
    if integer(spec, "maxWeightDriftBps", 0) > 10000:
        raise ValueError("maxWeightDriftBps exceeds 10000 basis points")
    if field(spec, "objective") not in ("fixed_policy", "maximize_peak_utilization", "minimize_weight_drift"):
        raise ValueError("Unsupported objective")
    budgets = field(spec, "candidateSizingBudgets")
    if (not isinstance(budgets, list) or not budgets or
            any(type(b) is not int or b <= 0 for b in budgets) or len(set(budgets)) != len(budgets)):
        raise ValueError("Declare distinct positive candidate sizing budgets in cents")
    if spec["objective"] == "fixed_policy" and len(budgets) != 1:
        raise ValueError("fixed_policy takes exactly one budget")
    if field(spec, "admissionPolicy") not in ("strict", "include_one_order"):
        raise ValueError("Declare strict or include_one_order admission")
    return prepare_ledger(spec)


class UtilizationMean:
    """Compare same-calendar means with integer bounds, resolving close scores exactly."""

    scale = 10**18

    def __init__(self):
        self.lower = self.inexact = 0
        self.ratios = []
        self.exact_sum = None

    def add(self, margin, equity):
        units, remainder = divmod(margin * self.scale, equity)
        self.lower += units
        self.inexact += bool(remainder)
        self.ratios.append((margin, equity))

    def __float__(self):
        return fsum(m / e for m, e in self.ratios) / len(self.ratios)

    def exact(self):
        if self.exact_sum is None:
            # Combine repeated equities first. Pairwise reduction avoids repeatedly
            # adding small fractions to one enormous common denominator.
            numerators = {}
            for m, e in self.ratios:
                numerators[e] = numerators.get(e, 0) + m
            terms = [Fraction(m, e) for e, m in numerators.items()]
            while len(terms) > 1:
                terms = [terms[i] + terms[i + 1] for i in range(0, len(terms) - 1, 2)] + (
                    terms[-1:] if len(terms) % 2 else [])
            self.exact_sum = terms[0]
        return self.exact_sum

    def compare(self, other):
        # Same sample count for every feasible vector. Integer bounds on
        # the sums suffice; displayed floating point means never select a book.
        if self.lower > other.lower + other.inexact:
            return 1
        if other.lower > self.lower + self.inexact:
            return -1
        if self.lower == other.lower and self.inexact == other.inexact == 0:
            return 0
        if self.ratios == other.ratios:
            return 0
        left, right = self.exact(), other.exact()
        return (left > right) - (left < right)


def measure_book(spec, proofs, marks, quantities, *, account=None, history=None, sustained=False):
    """Replay fixed sizes. Each mark contains unit net P&L and open collateral."""
    pool = spec["openingPool"]
    equity = high = pool
    peak_margin = max_loss = 0
    peak_date = marks[0][0]
    max_dd = peak_use = Fraction(0)
    use_date = peak_date
    use_equity, use_margin = None, None
    peak_legs = {}
    high_index = -1
    drawdown_interval = None
    mean_use = UtilizationMean() if sustained else None
    pnl_sum = pnl_squares = observations = 0
    dd_date = peak_date
    cap = spec["utilizationCapBps"]
    min_for_cap = 0
    insolvent = False
    for index, (stamp, lines) in enumerate(marks):
        pnl = sum(q * line[0] for q, line in zip(quantities, lines))
        equity += pnl
        margin = sum(q * line[1] for q, line in zip(quantities, lines))
        # In account mode lines carry the regulatory floor. The account
        # total belongs only to this vector; it has no inferred leg split.
        account_binds = account is not None and account[index] > margin
        if account_binds:
            margin = account[index]
        if history is not None:
            history.append({"date": stamp, "equity": equity, "margin": margin})
        if sustained:
            observations += 1
            pnl_sum += pnl
            pnl_squares += pnl * pnl
            if equity > 0:
                mean_use.add(margin, equity)
        if equity > high:
            high, high_index = equity, index
        if high - equity > max_loss:
            max_loss, dd_date = high - equity, stamp
            drawdown_interval = (high_index, index)
        max_dd = max(max_dd, Fraction(high - equity, high))
        if margin > peak_margin or index == 0:
            peak_margin, peak_date = margin, stamp
            peak_legs = None if account_binds else {k: q * line[1] for k, q, line in zip(proofs, quantities, lines)}
        if equity <= 0:
            insolvent = True
        elif use_margin is None or Fraction(margin, equity) > peak_use:
            peak_use, use_date = Fraction(margin, equity), stamp
            use_equity, use_margin = equity, margin
        # Required initial cash given the P&L earned through this same mark.
        min_for_cap = max(min_for_cap, ceildiv(10000 * margin, cap) - (equity - pool))

    stress_floor = ceildiv(100 * (2 * peak_margin + 2 * max_loss), 95)
    # Also keep the guide's cap on peak margin relative to starting pool.
    required = max(stress_floor, ceildiv(10000 * peak_margin, cap), min_for_cap)
    reasons = []
    if pool > spec["maxGrossDepositsCents"]:
        reasons.append("gross_deposits")
    if insolvent:
        reasons.append("nonpositive_equity")
    if max_dd * 10000 > spec["maxDrawdownBps"]:
        reasons.append("drawdown")
    if peak_use * 10000 > cap:
        reasons.append("utilization")
    if pool < stress_floor:
        reasons.append("pool_reserve")
    if peak_margin * 10000 > pool * cap:
        reasons.append("opening_pool_utilization")

    metrics = {
        "peakMargin": peak_margin, "peakMarginDate": peak_date,
        "peakMarginContributors": peak_legs, "maxDollarDrawdownDate": dd_date,
        "equityAtPeakUtilization": None if insolvent else use_equity,
        "marginAtPeakUtilization": None if insolvent else use_margin,
        "peakUtilization": None if insolvent else float(peak_use),
        "peakUtilizationDate": None if insolvent else use_date,
        "endingEquity": equity, "maxDrawdown": max_loss, "maxDrawdownFraction": float(max_dd),
        "stressPoolFloor": stress_floor, "poolRequired": required}
    if insolvent:
        mean_use = None
    variance = (Fraction(observations * pnl_squares - pnl_sum ** 2, observations ** 2)
                if sustained else None)
    return metrics, reasons, peak_use, mean_use, variance, drawdown_interval


def candidate(spec, proofs, marks, budget):
    count = len(proofs)
    quantities = []
    for proof in proofs.values():
        lot = proof["contractsPerOrder"]
        orders = budget // (count * proof["appliedStep"] * lot)
        if spec["admissionPolicy"] == "include_one_order":
            orders = max(1, orders)
        if proof["maxOrders"] is not None:
            orders = min(orders, proof["maxOrders"])
        quantities.append(orders * lot)
    deployed = [q * p["appliedStep"] for q, p in zip(quantities, proofs.values())]
    total = sum(deployed)
    target = Fraction(1, count)
    shares = [Fraction(d, total) for d in deployed] if total else []
    drift = max((abs(s - target) for s in shares), default=None)
    members = []
    for i, key in enumerate(proofs):
        share = shares[i] if shares else None
        members.append({"id": key, "step": proofs[key]["appliedStep"], "configuredContracts": quantities[i],
                        "targetWeight": float(target), "achievedWeight": float(share) if total else None,
                        "driftPercentagePoints": float(100 * (share - target)) if total else None,
                        "aboveTarget": deployed[i] * count > budget, "deployedBudget": deployed[i], "unusedMemberBudget": budget / count - deployed[i]})

    reasons = []
    if 0 in quantities:
        reasons.append("zero_contract_member")
    if drift is not None and drift * 10000 > spec["maxWeightDriftBps"]:
        reasons.append("weight_drift")
    metrics, violations, peak_use, _, _, _ = measure_book(spec, proofs, marks, quantities)
    reasons.extend(violations)
    result = {"status": "blocked" if reasons else "feasible", "reasons": reasons,
              "sizingBudget": budget, "targetPerMember": budget / count, "members": members,
              "deployedBudget": total, "roundingResidual": budget - total,
              **metrics}
    if spec["objective"] == "maximize_peak_utilization":
        rank = (-peak_use, drift, budget)
    else:
        rank = (drift, -peak_use, budget)
    return result, rank


def evaluate(spec):
    """Search only the declared aggregate sizing budgets. Keep every tested result."""
    result = {"schema": "atlas-equal-target-v2", "firmPolicy": firm_policy(), "equalityBasis": "capital_step", "status": "incomplete", "selected": None,
              "candidates": [], "equalTarget": None}
    try:
        spec, requested = fixed_pool_policy(spec)
        proofs, marks = prepare(spec)
    except Missing as exc:
        return {**result, "reason": str(exc)}
    result.update(currency="USD", unit="cent", openingPool=spec["openingPool"], asOf=spec["asOf"],
                  stepDate=spec["stepDate"], window=[marks[0][0], marks[-1][0]],
                  ledgerSource=spec["ledgerSource"], marginSource=spec["marginSource"],
                  objective=spec["objective"], admissionPolicy=spec["admissionPolicy"], unitEvidence=proofs,
                  requestedLimits=requested, grossExternalDeposits=spec["openingPool"],
                  constraints={k: spec[k] for k in ("maxDrawdownBps", "maxWeightDriftBps", "utilizationCapBps", "maxGrossDepositsCents")})
    best = None
    for budget in sorted(spec["candidateSizingBudgets"]):
        row, rank = candidate(spec, proofs, marks, budget)
        result["candidates"].append(row)
        if row["status"] == "feasible" and (best is None or rank < best):
            best = rank
            result["selected"] = row
    if best is None:
        result["status"] = "blocked"
        return result
    selected = result["selected"]
    result["status"] = "feasible"
    result["equalTarget"] = {
        "asOf": spec["asOf"], "mode": "whole_contract", "currency": "USD",
        "targetPerMember": selected["targetPerMember"] / 100,
        "members": [{"id": r["id"], "quantity": r["configuredContracts"], "budget": r["deployedBudget"] / 100}
                    for r in selected["members"]],
        "policy": ("Use the capital-step sizing proxy. Round equal starting sizing budgets down to each member's allowed order size and limit. "
                   + ("Retain one order when its requirement exceeds target. "
                      if spec["admissionPolicy"] == "include_one_order"
                      else "Block the full book when any member cannot fund one order. ")
                   + "Hold configured sizes fixed through the replay."),
        "reservePolicy": "Pooled cash covers twice peak closing margin plus twice maximum dollar drawdown "
                         f"with a 5% buffer. Closing utilization ceiling {spec['utilizationCapBps'] / 100:g}%.",
    }
    return result


def check_evidence(result, evidence):
    """Check a saved equalTarget object, including the complete member identity set."""
    expected = result["equalTarget"]
    if expected is None:
        raise ValueError("Cannot reconcile an unselected construction")
    for key in ("asOf", "mode", "currency", "targetPerMember"):
        if field(evidence, key) != expected[key]:
            raise ValueError(f"equalTarget.{key} differs from the selected construction")
    label(evidence, "policy")
    members = field(evidence, "members")
    if not isinstance(members, list):
        raise ValueError("equalTarget.members must be a list")
    actual = {}
    for row in members:
        key = label(row, "id")
        budget = field(row, "budget")
        if type(budget) not in (int, float) or key in actual:
            raise ValueError("Duplicate member or invalid achieved budget")
        actual[key] = (integer(row, "quantity", 0), budget)
    wanted = {r["id"]: (r["quantity"], r["budget"]) for r in expected["members"]}
    if actual != wanted:
        raise ValueError("Member IDs, achieved budgets or contract quantities differ")
    return {"scope": "construction_only", "detail": "Quantities and sizing budgets match. "
            "Firm limits were evaluated on the supplied replay input."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--check-evidence", type=Path, help="saved evidence.equalTarget JSON object")
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.input.read_text()))
        if args.check_evidence:
            result["checkedEvidence"] = check_evidence(result, json.loads(args.check_evidence.read_text()))
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["status"] == "feasible" else 1


if __name__ == "__main__":
    sys.exit(main())
