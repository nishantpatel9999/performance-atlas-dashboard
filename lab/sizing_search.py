"""Search declared whole-contract books on a fixed, matched settlement calibration window."""
import argparse
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
import json
from math import prod, sqrt
from pathlib import Path

from .capital import FIRM_MAX_UTILIZATION_BPS, Missing, day, field, firm_policy, fixed_pool_policy, integer, label
from .equal_target import measure_book, prepare_ledger


MEAN = "maximize_mean_utilization"
EQUITY = "maximize_assigned_equity"
EQUALITY = ("equal_capital", "capital_step", "equal_equity", "standalone_sigma", "standalone_drawdown",
            "portfolio_volatility_contribution", "portfolio_drawdown_contribution")
RISKS = ("sum_standalone_sigma", "portfolio_daily_sigma")
MARGINS = ("dated_gross_schedule", "candidate_account")
LIMITS = ("maxRiskBps", "maxDrawdownBps", "maxWeightDriftBps", "utilizationCapBps", "maxGrossDepositsCents")


def only_keys(record, names):
    if not isinstance(record, dict):
        raise ValueError("Expected a JSON object")
    extra = record.keys() - set(names)
    if extra:
        raise Missing(f"Unsupported fields: {', '.join(sorted(extra))}")


def choice(record, key, values):
    value = label(record, key)
    if value not in values:
        raise Missing(f"Unsupported {key}: {value}")
    return value


def domain(member, proof, allowance, assigned_unit, step_date):
    lot, limit = proof["contractsPerOrder"], proof["maxOrders"]
    explicit = "allowedContracts" in member
    if explicit:
        counts = field(member, "allowedContracts")
        if (not isinstance(counts, list) or not counts or
                any(type(q) is not int or q < 1 or q % lot or limit is not None and q > limit * lot
                    for q in counts) or len(set(counts)) != len(counts)):
            raise ValueError("allowedContracts must contain distinct legal positive whole order multiples")
        choices = tuple(sorted(counts))
    else:
        if allowance is None or member.get("scalableUnit") is not True:
            raise Missing("Deriving allowedContracts requires a funded sleeve and documented scalableUnit=true")
        orders = allowance // (assigned_unit * lot)
        if limit is not None:
            orders = min(orders, limit)
        choices = range(lot, (orders + 1) * lot, lot)
    source = as_of = None
    if not explicit or len(choices) == 1 or member.keys() & {"contractSetSource", "contractSetAsOf"}:
        source = label(member, "contractSetSource")
        as_of = day(member, "contractSetAsOf")
        if as_of > step_date:
            raise Missing("Late contract-set eligibility evidence")
    if "scalableUnit" in member:
        if type(member["scalableUnit"]) is not bool:
            raise ValueError("scalableUnit must be boolean")
        if member["scalableUnit"] is False and any(q != lot for q in choices):
            raise Missing("Declared non-scalable member permits only its documented source order")
    return choices, {"origin": "explicit" if explicit else "funded_sleeve", "count": len(choices),
                     "minimum": choices[0] if choices else None, "maximum": choices[-1] if choices else None,
                     "contractsPerOrder": lot, "maxOrders": limit, "source": source, "asOf": as_of}


class Problem:
    """Validate shared inputs once before searching or replaying a vector."""

    def __init__(self, spec):
        only_keys(spec, (*LIMITS, "currency", "unit", "funding", "cashFlows", "stepDate", "asOf",
                         "sessionDates", "sessions", "members", "ledgerSource", "marginSource",
                         "openingPool", "objective", "equalityBasis", "riskBasis", "marginBasis",
                         "marginScenarios", "regulatorySource", "maxEvaluations", "accountMargins",
                         "evidenceKind", "baselineContracts", "openingDate", "commonCashReserve"))
        spec, self.requested_limits = fixed_pool_policy(spec)
        if "equalityBasis" not in spec or spec["equalityBasis"] == "equal_weight":
            spec["equalityBasis"] = "equal_capital"
        self.spec = spec
        choice(spec, "currency", ("USD",))
        choice(spec, "unit", ("cent",))
        choice(spec, "funding", ("pooled",))
        choice(spec, "cashFlows", ("opening_only",))
        if spec["equalityBasis"] == "equal_capital":
            spec.setdefault("objective", EQUITY)
        self.objective = choice(spec, "objective", (MEAN, EQUITY))
        choice(spec, "evidenceKind", ("synthetic", "historical"))
        self.basis = choice(spec, "equalityBasis", EQUALITY)
        funded = self.basis == "equal_capital"
        if funded and "riskBasis" not in spec:
            spec["riskBasis"] = "portfolio_daily_sigma"
        choice(spec, "riskBasis", RISKS)
        self.margin_basis = choice(spec, "marginBasis", MARGINS)
        label(spec, "regulatorySource")
        self.requested_limits.update({k: spec.get(k) for k in ("maxRiskBps", "maxWeightDriftBps")})
        if funded and "maxRiskBps" not in spec:
            spec["maxRiskBps"] = None
        else:
            integer(spec, "maxRiskBps", 0)
        self.limit = integer(spec, "maxEvaluations", 1)
        if not isinstance(field(spec, "sessions"), list):
            raise ValueError("sessions must be a list")
        for session in spec["sessions"]:
            only_keys(session, ("date", "members"))
        self.proofs, self.marks = prepare_ledger(spec)
        self.ids = tuple(self.proofs)
        self.dates = spec["sessionDates"]
        if spec["stepDate"] >= self.dates[0]:
            raise Missing("Set stepDate before first calibration settlement")
        if "openingDate" in spec:
            self.opening_date = day(spec, "openingDate")
        else:
            first = date.fromisoformat(self.dates[0])
            if first == date.min:
                raise ValueError("First session needs an earlier opening date")
            self.opening_date = (first - timedelta(days=1)).isoformat()
        if self.opening_date >= self.dates[0]:
            raise ValueError("openingDate must precede the first settlement")
        self.reserve = integer(spec, "commonCashReserve", 0) if "commonCashReserve" in spec else 0
        if self.reserve > spec["openingPool"]:
            raise ValueError("commonCashReserve exceeds openingPool")
        self.allowances = {}
        if self.basis == "equal_capital":
            cents, extra = divmod(spec["openingPool"] - self.reserve, len(self.ids))
            self.allowances = {k: cents + int(index < extra) for index, k in enumerate(self.ids)}
        if funded and "maxWeightDriftBps" not in spec:
            total = sum(self.allowances.values())
            target = Fraction(1, len(self.ids))
            self.drift_limit = max((abs(Fraction(a, total) - target) * 10000
                                    for a in self.allowances.values()), default=0) if total else 0
            spec["maxWeightDriftBps"] = float(self.drift_limit)
        else:
            self.drift_limit = integer(spec, "maxWeightDriftBps", 0)
            if self.drift_limit > 10000:
                raise ValueError("maxWeightDriftBps exceeds 10000 basis points")
        self.domains = {}
        self.domain_info = {}
        self.unit_basis = []
        self.assigned = {}
        self.sigma = []
        for key, proof in self.proofs.items():
            m = spec["members"][key]
            only_keys(m, (*proof["inputs"], "riskSource", "marginSource", "historicalPeakMargin",
                          "contractsPerOrder", "maxOrders", "stepIncrement", "allowedContracts",
                          "equityPerContract", "equityAsOf", "equitySource", "scalableUnit",
                          "contractSetSource", "contractSetAsOf"))
            requires_equity = self.basis in ("equal_capital", "equal_equity") or self.objective == EQUITY or self.reserve > 0
            if requires_equity or m.keys() & {"equityPerContract", "equityAsOf", "equitySource"}:
                if day(m, "equityAsOf") > spec["stepDate"]:
                    raise Missing(f"Late assigned equity for {key}")
                label(m, "equitySource")
                self.assigned[key] = integer(m, "equityPerContract", 1)
            self.domains[key], self.domain_info[key] = domain(
                m, proof, self.allowances.get(key), self.assigned.get(key), spec["stepDate"])
            self.sigma.append(m["sigma"])
            amount = {"capital_step": proof["appliedStep"], "equal_equity": self.assigned.get(key),
                      "standalone_sigma": m["sigma"], "standalone_drawdown": m["drawdown"]}.get(self.basis)
            if amount == 0:
                raise Missing(f"Zero {self.basis} per contract for {key}")
            if amount is not None:
                self.unit_basis.append(amount)
        if self.assigned and self.assigned.keys() != self.domains.keys():
            raise Missing("Assigned cash requires a documented amount for every member")
        self.total = prod(map(len, self.domains.values()))
        self._apply_regulatory_floor()
        self.accounts = self._accounts()
        self.scenarios = self._scenarios()

    def _apply_regulatory_floor(self):
        for (_, lines), session in zip(self.marks, self.spec["sessions"]):
            for i, key in enumerate(self.ids):
                obs = session["members"][key]
                only_keys(obs, ("position", "marginPerContract", "marginFrom", "marginTo",
                                "netPnl", "regulatoryMarginPerContract"))
                reg = abs(obs["position"]) * integer(obs, "regulatoryMarginPerContract", 0)
                pnl, broker = lines[i]
                lines[i] = (pnl, reg if self.margin_basis == "candidate_account" else max(reg, broker))

    def vector(self, contracts):
        if not isinstance(contracts, dict) or contracts.keys() != self.domains.keys():
            raise ValueError("contracts must specify every member exactly once")
        vector = tuple(contracts[k] for k in self.ids)
        if any(type(q) is not int or q not in self.domains[k] for k, q in zip(self.ids, vector)):
            raise ValueError("contracts vector outside declared whole-contract domain")
        return vector

    def _accounts(self):
        if self.margin_basis == "dated_gross_schedule":
            if "accountMargins" in self.spec:
                raise Missing("Select candidate_account to apply accountMargins")
            return {}
        rows = field(self.spec, "accountMargins")
        if not isinstance(rows, list):
            raise ValueError("accountMargins must be an array")
        accounts = {}
        for row in rows:
            only_keys(row, ("contracts", "source", "marks"))
            vector = self.vector(field(row, "contracts"))
            if vector in accounts:
                raise ValueError("Duplicate accountMargins vector")
            source = label(row, "source")
            marks = field(row, "marks")
            if not isinstance(marks, list):
                raise ValueError("account marks must be an array")
            for mark in marks:
                only_keys(mark, ("date", "margin"))
            if [day(mark, "date") for mark in marks] != self.dates:
                raise Missing(f"Incomplete matched account margins for {vector}")
            accounts[vector] = (source, tuple(integer(mark, "margin", 0) for mark in marks))
        return accounts

    def _scenarios(self):
        rows = field(self.spec, "marginScenarios")
        if not isinstance(rows, list):
            raise ValueError("marginScenarios must be an array")
        scenarios = {}
        for row in rows:
            only_keys(row, ("id", "multiplierBps", "capBps"))
            key = label(row, "id")
            factor, cap = integer(row, "multiplierBps", 1), integer(row, "capBps", 0)
            if key in scenarios or cap > 10000:
                raise ValueError("Duplicate scenario id or cap above 10000 bps")
            scenarios[key] = (factor, min(cap, FIRM_MAX_UTILIZATION_BPS))
        return scenarios

    def basis_shares(self, q, interval):
        if self.allowances:
            amounts = list(self.allowances.values())
        elif self.unit_basis:
            amounts = [v * unit for v, unit in zip(q, self.unit_basis)]
        elif self.basis == "portfolio_drawdown_contribution":
            if interval is None:
                return None
            peak, trough = interval
            amounts = [0] * len(q)
            for _, lines in self.marks[peak + 1:trough + 1]:
                for i, (pnl, _) in enumerate(lines):
                    amounts[i] -= q[i] * pnl
        else:
            # Centered cross-products; all members share the same calendar.
            sums = [0] * len(q)
            cross = [0] * len(q)
            book_sum = 0
            for _, lines in self.marks:
                legs = [size * line[0] for size, line in zip(q, lines)]
                book = sum(legs)
                book_sum += book
                for i, leg in enumerate(legs):
                    sums[i] += leg
                    cross[i] += leg * book
            amounts = [len(self.marks) * c - s * book_sum for c, s in zip(cross, sums)]
        total = sum(amounts)
        return [Fraction(a, total) for a in amounts] if total else None

    def score(self, q, history=None):
        spec = self.spec
        source = None
        account = None
        if self.margin_basis == "candidate_account":
            if q not in self.accounts:
                raise Missing(f"Missing exact account requirement for {dict(zip(self.ids, q))}")
            source, account = self.accounts[q]
        metrics, reasons, peak, mean, variance, interval = measure_book(
            spec, self.proofs, self.marks, q, account=account, sustained=True, history=history)
        shares = self.basis_shares(q, interval)
        drift = None
        if shares is None:
            reasons.append("undefined_basis")
        else:
            drift = max(abs(share - Fraction(1, len(q))) for share in shares)
            if drift * 10000 > self.drift_limit:
                reasons.append("weight_drift")
        if spec["riskBasis"] == "sum_standalone_sigma":
            risk = sum(size * sigma for size, sigma in zip(q, self.sigma))
            risk_squared = risk ** 2
        else:
            risk_squared = variance
            risk = sqrt(variance)
        if spec["maxRiskBps"] is not None and risk_squared * 10000 ** 2 > (spec["maxRiskBps"] * spec["openingPool"]) ** 2:
            reasons.append("total_risk")
        scenario_peaks = {}
        for key, (factor, cap) in self.scenarios.items():
            scenario_peaks[key] = float(peak * factor / 10000) if mean is not None else None
            if peak * factor > cap:
                reasons.append("scenario:" + key)
        allocations = {k: size * self.assigned[k] for k, size in zip(self.ids, q)} if self.assigned else {}
        attributed = sum(allocations.values()) if allocations else None
        residual = spec["openingPool"] - attributed if attributed is not None else None
        if residual is not None and residual < self.reserve:
            reasons.append("assigned_equity")
        idle = {k: allowance - allocations[k] for k, allowance in self.allowances.items()}
        if any(cents < 0 for cents in idle.values()):
            reasons.append("sleeve_allowance")
        equity_use = Fraction(attributed, spec["openingPool"]) if attributed is not None else None
        start, end = None, None
        if interval:
            high, low = interval
            start = self.dates[high] if high >= 0 else self.opening_date
            end = self.dates[low]
        row = dict(metrics, status="blocked" if reasons else "feasible", reasons=reasons,
                   contracts=dict(zip(self.ids, q)), meanUtilization=float(mean) if mean is not None else None,
                   objective=self.objective, equityUtilization=float(equity_use) if equity_use is not None else None,
                   risk=risk, maxWeightDrift=float(drift) if drift is not None else None,
                   basisShares=dict(zip(self.ids, map(float, shares))) if shares is not None else None,
                   assignedEquity=attributed, assignedEquityByMember=allocations or None,
                   commonCashReserve=self.reserve, allowanceByMember=self.allowances or None,
                   totalAllowance=sum(self.allowances.values()) if self.allowances else None,
                   idleEquityByMember=idle or None, deployedEquityByMember=allocations or None,
                   deployedEquityShares={k: v / attributed for k, v in allocations.items()} if allocations else None,
                   residualEquity=residual, scenarioPeakUtilization=scenario_peaks, accountMarginSource=source,
                   drawdownPeakDate=start, drawdownTroughDate=end, maxDollarDrawdownDate=end)
        score = equity_use if self.objective == EQUITY else mean
        return row, None if reasons else (score, drift, peak, q)

    def vectors(self, baseline):
        """Score baseline first, then sample evenly from the remaining mixed-radix indices."""
        domains = tuple(self.domains.values())
        excluded = None
        if baseline is not None:
            yield baseline
            excluded = 0
            for choices, size in zip(domains, baseline):
                excluded = excluded * len(choices) + choices.index(size)
        remaining = self.total - int(baseline is not None)
        count = min(self.limit, self.total) - int(baseline is not None)
        for sample in range(count):
            index = sample * (remaining - 1) // (count - 1) if count > 1 else 0
            if excluded is not None and index >= excluded:
                index += 1
            q = []
            for choices in reversed(domains):
                index, digit = divmod(index, len(choices))
                q.append(choices[digit])
            yield tuple(reversed(q))


def replay(spec, contracts):
    """Check a single permitted vector, independently of search and baseline."""
    try:
        problem = Problem(spec)
        return problem.score(problem.vector(contracts))[0]
    except Missing as exc:
        return {"status": "unsupported", "contracts": contracts, "reasons": [str(exc)]}


def replay_history(spec, contracts):
    """Return matched settlement marks in cents, excluding the opening balance."""
    problem = Problem(spec)
    history = []
    problem.score(problem.vector(contracts), history=history)
    return history


def ranks_ahead(rank, best, objective):
    if best is None:
        return True
    if objective == EQUITY:
        if rank[0] != best[0]:
            return rank[0] > best[0]
        return rank[1:] < best[1:]
    order = rank[0].compare(best[0])
    return order > 0 or order == 0 and rank[1:] < best[1:]


def evaluate(spec):
    """Select the best feasible book under the declared collateral or assigned-cash objective."""
    stats = dict(total=None, evaluated=0, feasible=0, exhaustive=False)
    result = dict(schema="atlas-sizing-search-v2", firmPolicy=firm_policy(), status="unsupported", selected=None,
                  baseline=None, search=stats, trials=[])
    try:
        problem = Problem(spec)
        spec = problem.spec
        stats.update(total=problem.total, fixedOnly=problem.total == 1, domains=problem.domain_info, maxEvaluations=problem.limit,
                     enumeration="evenly_spaced_mixed_radix", memberOrder=list(problem.ids))
        result.update({k: spec[k] for k in ("asOf", "stepDate", "openingPool", "evidenceKind",
                      "marginBasis", "riskBasis", "equalityBasis", "objective", "ledgerSource",
                      "marginSource", "regulatorySource", "unit", "currency")})
        result.update(openingDate=problem.opening_date, window=[problem.dates[0], problem.dates[-1]],
                      commonCashReserve=problem.reserve, requestedLimits=problem.requested_limits,
                      grossExternalDeposits=spec["openingPool"], limits={k: spec[k] for k in LIMITS},
                      marginScenarios=[dict(row, requestedCapBps=row["capBps"], capBps=problem.scenarios[row["id"]][1])
                                       for row in spec["marginScenarios"]],
                      interpretation="Retrospective settlement calibration; apply only after asOf.")
        baseline = problem.vector(field(spec, "baselineContracts")) if "baselineContracts" in spec else None
        stats["baselineIncluded"] = baseline is not None
        best = winner = None
        rejection_counts = Counter()
        for q in problem.vectors(baseline):
            row, rank = problem.score(q)
            if q == baseline:
                result["baseline"] = row
            stats["evaluated"] += 1
            result["trials"].append({"contracts": row["contracts"], "status": row["status"],
                                     "meanUtilization": row["meanUtilization"],
                                     "equityUtilization": row["equityUtilization"], "reasons": row["reasons"]})
            rejection_counts.update(row["reasons"])
            if rank is not None:
                stats["feasible"] += 1
                if ranks_ahead(rank, best, problem.objective):
                    best, winner = rank, row
        stats.update(exhaustive=stats["evaluated"] == problem.total, rejectionCounts=dict(rejection_counts))
        if stats["exhaustive"]:
            result["status"] = "optimal" if winner else "no_feasible"
        else:
            result["status"] = "bounded_feasible" if winner else "bounded_no_feasible"
        result["selected"] = winner
    except Missing as exc:
        result["reason"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.input.read_text(encoding="utf-8")))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    return 0 if result["selected"] is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
