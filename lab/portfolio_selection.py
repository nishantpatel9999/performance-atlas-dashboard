"""Compare fixed whole-contract books using pre-holdout USD settlement evidence.

Run python -m lab.portfolio_selection INPUT.json [--output OUT.json].
The fit window ranks preferences. Both windows independently start with the
same cash pool and must pass every hard limit. Supply a gross broker schedule
and a regulatory floor for each leg, at its actual position per strategy unit.
Net P&L includes one application of the recorded nonnegative trading costs.
All cash amounts are integer cents. No deposits after opening are modeled.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import date
from fractions import Fraction
from itertools import combinations
import json
from math import expm1, fsum, log
from pathlib import Path
import re
from unicodedata import normalize
from statistics import correlation, pstdev, StatisticsError

from .capital import FIRM_MAX_UTILIZATION_BPS, Missing, ceildiv, day, field, firm_policy, fixed_pool_policy, integer, label
from .equal_target import measure_book
from .portfolio_alternatives import candidate_set, equal_capital_allowances
from .selection_funnel import check_funnel
from .sizing_search import only_keys


PREFERENCES = ("growth", "drawdown", "smoothness", "correlation", "familyConcentration")
CONTROL = "equal_capital_control"
SELECTION_PROFILE = {"maxDrawdownBps": 1500, "maxOpeningMarginBps": 4000}
SOURCES = ("ledgerSource", "marginSource", "regulatorySource", "costSource", "membershipSource")
LIMITS = ("maxDrawdownBps", "utilizationCapBps", "maxGrossDepositsCents", "maxFamilyShareBps",
          "maxOpeningMarginBps", "maxMemberShareBps", "maxMembersPerFamily", "maxFamilyMarginShareBps", "commonCashReserve")


def calendar(spec, key):
    values = field(spec, key)
    if not isinstance(values, list) or not values:
        raise ValueError(f"{key} requires an ordered settlement calendar")
    for stamp in values:
        day({"date": stamp}, "date")
    if sorted(set(values)) != values:
        raise ValueError(f"{key} must contain distinct increasing dates")
    return values


def identifiers(values, name):
    if not values or any(not isinstance(k, str) or not k.strip() for k in values):
        raise ValueError(f"{name} requires nonempty member identifiers")


def family_id(member):
    """Canonical ASCII family key. Normalize case, spacing, underscores and hyphens."""
    raw = normalize("NFKC", label(member, "family")).strip().casefold()
    key = re.sub(r"[-_\s]+", "_", raw)
    if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", key):
        raise ValueError("Supply an economic family ID of letters, digits and word separators")
    return key


def gate(value, limit, passed, operator="<="):
    return dict(value=value, limit=limit, operator=operator, passed=bool(passed))


def share_gate(share, cap):
    return gate(float(share), cap / 10000, share * 10000 <= cap)


def validate(spec):
    only_keys(spec, (*SOURCES, "asOf", "holdoutStart", "funnel", "evidenceKind", "openingPool",
                     "openingDate", "yearEndDates", "fitDates", "replayDates", "members", "sessions", "marginBasis", "candidates",
                     "search", "controlMembers", "mandate", "unit", "currency", "cashFlows", "funding"))
    for key, expected in dict(unit="cent", currency="USD", cashFlows="opening_only", funding="pooled").items():
        if spec.get(key, expected) != expected:
            raise ValueError(f"{key} must be {expected}")
    if label(spec, "evidenceKind") not in ("synthetic", "historical"):
        raise ValueError("Declare synthetic or historical evidence")
    if label(spec, "marginBasis") != "dated_gross_schedule":
        raise ValueError("Only dated gross broker schedules with matched regulatory floors are supported")
    for key in SOURCES:
        label(spec, key)
    dates, fit = calendar(spec, "replayDates"), calendar(spec, "fitDates")
    if len(fit) < 2 or len(fit) >= len(dates) or fit != [d for d in dates if fit[0] <= d <= fit[-1]]:
        raise ValueError("fitDates must be a contiguous slice with at least two settlements in a longer replay")
    if "openingDate" in spec and day(spec, "openingDate") >= dates[0]:
        raise ValueError("openingDate must precede the first replay settlement")
    if spec.get("yearEndDates", []) != []:
        closes = calendar(spec, "yearEndDates")
        known = set(dates) | {spec.get("openingDate")}
        years = [d[:4] for d in closes]
        if any(d not in known or d[5:7] != "12" for d in closes) or len(set(years)) != len(years):
            raise ValueError("yearEndDates must identify one observed December closing valuation per year")
        if any(d in closes and e[:4] == d[:4] for d, e in zip([spec.get("openingDate"), *dates], dates)):
            raise ValueError("Declared year end is followed by another settlement in that year")
    if not dates[-1] <= day(spec, "asOf") < day(spec, "holdoutStart"):
        raise ValueError("Require final settlement <= asOf < holdoutStart")
    if day(field(spec, "funnel"), "holdoutStart") != spec["holdoutStart"]:
        raise ValueError("Funnel and selection holdoutStart must match")
    pool = integer(spec, "openingPool", 1)
    mandate = field(spec, "mandate")
    only_keys(mandate, (*LIMITS, "weights", "growthMetric"))
    limits, _ = fixed_pool_policy({**SELECTION_PROFILE, **mandate})
    limits["maxDrawdownBps"] = min(limits["maxDrawdownBps"], SELECTION_PROFILE["maxDrawdownBps"])
    limits["maxOpeningMarginBps"] = min(integer(limits, "maxOpeningMarginBps", 1),
                                        SELECTION_PROFILE["maxOpeningMarginBps"], FIRM_MAX_UTILIZATION_BPS)
    growth = limits.pop("growthMetric", "cagr")
    if growth not in ("cagr", "meanCalendarYearReturn"):
        raise ValueError("growthMetric must be cagr or meanCalendarYearReturn")
    for key in ("maxFamilyShareBps", "maxMemberShareBps", "maxFamilyMarginShareBps"):
        if key == "maxFamilyMarginShareBps" and key not in limits:
            continue
        if integer(limits, key, 0) > 10000:
            raise ValueError(f"{key} exceeds 10000")
    if "maxMembersPerFamily" in limits:
        integer(limits, "maxMembersPerFamily", 1)
    if integer(limits, "commonCashReserve", 0) > pool:
        raise ValueError("commonCashReserve exceeds openingPool")
    weights = limits.pop("weights", dict.fromkeys(PREFERENCES, 1))
    only_keys(weights, PREFERENCES)
    if not sum(integer(weights, k, 0) for k in PREFERENCES):
        raise ValueError("At least one preference needs positive weight")
    members = field(spec, "members")
    if not isinstance(members, dict):
        raise ValueError("members must be an object")
    identifiers(members, "members")
    for k, member in members.items():
        only_keys(member, ("asOf", "source", "family", "equityPerContract", "allowedContracts"))
        if day(member, "asOf") > dates[0]:
            raise ValueError(f"Member evidence postdates replay start for {k}")
        family_id(member)
        label(member, "source")
        integer(member, "equityPerContract", 1)
        lots = field(member, "allowedContracts")
        if (not isinstance(lots, list) or not lots or any(type(q) is not int or q < 1 for q in lots)
                or len(set(lots)) != len(lots)):
            raise ValueError(f"{k} needs distinct positive whole contract choices")
    control = field(spec, "controlMembers")
    if not isinstance(control, list):
        raise ValueError("controlMembers must be a list")
    identifiers(control, "controlMembers")
    if len(control) != len(set(control)) or set(control) - members.keys():
        raise ValueError("controlMembers must be distinct known members")
    return limits, weights


def observations(spec):
    dates = spec["replayDates"]
    sessions = field(spec, "sessions")
    if not isinstance(sessions, list) or [day(s, "date") for s in sessions] != dates:
        raise ValueError("sessions must match replayDates exactly")
    marks = {}
    for session in sessions:
        only_keys(session, ("date", "members"))
        stamp = session["date"]
        obs = field(session, "members")
        if not isinstance(obs, dict) or obs.keys() - spec["members"].keys():
            raise ValueError(f"Unexpected settlement members on {stamp}")
        marks[stamp] = {}
        for k, line in obs.items():
            only_keys(line, ("netPnl", "cost", "margin", "regulatoryMargin"))
            try:
                marks[stamp][k] = (integer(line, "netPnl"), integer(line, "cost", 0),
                                   max(integer(line, "margin", 0), integer(line, "regulatoryMargin", 0)))
            except Missing as exc:
                # Keep unavailable evidence local to portfolios which use the leg.
                marks[stamp][k] = f"{k} on {stamp} lacks {exc}"
    return marks


def concentration(members, contracts, pool, limits):
    counts, family_capital = Counter(), Counter()
    capital = {k: members[k]["equityPerContract"] * q for k, q in contracts.items()}
    for k, value in capital.items():
        family = family_id(members[k])
        counts[family] += 1
        family_capital[family] += value
    total = sum(capital.values())
    shares = {k: Fraction(v, total) for k, v in family_capital.items()}
    gates = dict(
        family_capital_share=share_gate(max(shares.values()), limits["maxFamilyShareBps"]),
        member_capital_share=share_gate(Fraction(max(capital.values()), total), limits["maxMemberShareBps"]),
        assigned_equity=gate(total, pool - limits["commonCashReserve"], total <= pool - limits["commonCashReserve"]))
    if "maxMembersPerFamily" in limits:
        cap = limits["maxMembersPerFamily"]
        gates["family_member_count"] = gate(max(counts.values()), cap, max(counts.values()) <= cap)
    return dict(familyMemberCounts=dict(counts), deployedEquityByFamily=dict(family_capital),
                deployedEquityByMember=capital, deployedEquity=total,
                residualEquity=pool - total, familyCapitalShares={k: float(v) for k, v in shares.items()},
                familyConcentration=float(sum(v*v for v in shares.values()))), gates


def fit_correlation(keys, marks, dates, capital, cache):
    """Pair-weighted signed Pearson correlation on daily net unit P&L."""
    pairs = []
    denominator = 0
    for a, b in combinations(keys, 2):
        if (a, b) not in cache:
            try:
                cache[a, b] = correlation([marks[d][a][0] for d in dates], [marks[d][b][0] for d in dates])
            except StatisticsError:
                cache[a, b] = None
        pair_weight = capital[a] * capital[b]
        denominator += pair_weight
        pairs.append(dict(left=a, right=b, correlation=cache[a, b], weight=pair_weight))
    for pair in pairs:
        pair["weight"] /= denominator
    if not pairs or any(p["correlation"] is None for p in pairs):
        return None, pairs
    return fsum(p["weight"] * p["correlation"] for p in pairs), pairs


def growth_measures(spec, dates, history):
    """Annualize between known closes. A full year requires two consecutive year-end closes."""
    calendar_dates = spec["replayDates"]
    first = calendar_dates.index(dates[0])
    opening = calendar_dates[first - 1] if first else spec.get("openingDate")
    prior, initial = (opening, spec["openingPool"]) if opening else (dates[0], history[0]["equity"])
    elapsed = (date.fromisoformat(dates[-1]) - date.fromisoformat(prior)).days
    final = history[-1]["equity"]
    rate = cagr = None
    if initial > 0 and final > 0 and all(r["equity"] > 0 for r in history):
        rate = log(final / initial) * (365.2425 / elapsed)
        try:
            cagr = expm1(rate)
        except OverflowError:
            pass  # Annualized log growth preserves ordering beyond binary64 CAGR range.
    year_ends = set(spec.get("yearEndDates", []))
    observed_dates = ([spec["openingDate"]] if "openingDate" in spec else []) + calendar_dates
    year_ends.update(d for d in observed_dates if d.endswith("-12-31"))

    years, full = [], []
    start_date, start_value = opening, spec["openingPool"]
    for i, row in enumerate(history):
        end = row["date"]
        year = int(end[:4])
        if i + 1 < len(history) and int(history[i+1]["date"][:4]) == year:
            continue
        complete = bool(start_date in year_ends and end in year_ends and int(start_date[:4]) == year - 1)
        value = row["equity"] / start_value - 1 if start_value > 0 else None
        years.append(dict(year=year, openingDate=start_date, closingDate=end, complete=complete,
                          returnFraction=value))
        if complete and value is not None:
            full.append(value)
        start_date, start_value = end, row["equity"]
    return dict(cagr=cagr, meanCalendarYearReturn=fsum(full)/len(full) if full else None, calendarYears=years,
                annualizedLogGrowth=rate, annualization=dict(openingDate=prior, closingDate=dates[-1],
                days=elapsed, yearDays=365.2425, shortWindow=elapsed < 365,
                basis="dated_opening_equity" if opening else "first_dated_close"))


def required_pool(history, metrics, limits, pool):
    """Starting cash required by the reserve, opening-margin and matched-equity limits."""
    opening_floor = ceildiv(10000 * metrics["peakMargin"], limits["maxOpeningMarginBps"])
    matched_floor = max(ceildiv(10000 * mark["margin"], limits["utilizationCapBps"]) - (mark["equity"] - pool)
                        for mark in history)
    return max(metrics["stressPoolFloor"], opening_floor, matched_floor)


def window(dates, marks, contracts, spec, limits):
    keys = tuple(contracts)
    quantities = tuple(contracts.values())
    families = [family_id(spec["members"][k]) for k in keys]
    peaks = {f: (Fraction(0), None) for f in families}
    worst_family = Fraction(0)
    margin_days = extra_cost = 0
    book_marks = []
    for d in dates:
        legs, by_family = [], Counter()
        for k, q, family in zip(keys, quantities, families):
            if k not in marks[d]:
                raise Missing(f"{k} missing on {d}")
            obs = marks[d][k]
            if isinstance(obs, str):
                raise Missing(obs)
            net, cost, margin = obs
            legs.append((net, margin))
            extra_cost += q * cost
            by_family[family] += q * margin
        book_marks.append((d, legs))
        total = sum(by_family.values())
        if total:
            margin_days += 1
            for family, margin in by_family.items():
                if peaks[family][1] is None or margin * peaks[family][0].denominator > peaks[family][0].numerator * total:
                    share = Fraction(margin, total)
                    peaks[family] = (share, d)
                    worst_family = max(worst_family, share)
    pool = spec["openingPool"]
    history = []
    metrics, reasons, _, _, _, _ = measure_book(dict(limits, openingPool=pool), keys, book_marks, quantities,
                                                history=history)
    prev = high = pool
    high_date = None
    dd = Fraction(0)
    dd_dates = [None, None]
    returns = []
    for row in history:
        equity = row["equity"]
        row["netPnl"] = equity - prev
        if prev > 0:
            returns.append(row["netPnl"] / prev)
        prev = equity
        if equity >= high:
            high, high_date = equity, row["date"]
        if (high - equity) * dd.denominator > dd.numerator * high:
            dd, dd_dates = Fraction(high - equity, high), [high_date, row["date"]]
    net = metrics["endingEquity"] - pool
    stressed = net - extra_cost
    cap = limits["utilizationCapBps"] / 10000
    family_peaks = {k: dict(share=float(v) if stamp is not None else None, date=stamp)
                    for k, (v, stamp) in peaks.items()}
    opening_cap = limits["maxOpeningMarginBps"]
    metrics["poolRequired"] = required_pool(history, metrics, limits, pool)
    metrics.update(growth_measures(spec, dates, history))
    metrics.update(netPnl=net, recordedCosts=extra_cost, doubledCostPnl=stressed,
                   drawdownPeakDate=dd_dates[0], drawdownTroughDate=dd_dates[1],
                   familyMarginSessions=margin_days, peakFamilyMarginShare=family_peaks,
                   returnStdDev=pstdev(returns) if "nonpositive_equity" not in reasons else None)
    gates = dict(drawdown=gate(metrics["maxDrawdownFraction"], limits["maxDrawdownBps"]/10000,
                               "drawdown" not in reasons),
                 positive_equity=gate(min(r["equity"] for r in history), 0, "nonpositive_equity" not in reasons, ">"),
                 utilization=gate(metrics["peakUtilization"], cap,
                                  metrics["peakUtilization"] is not None and "utilization" not in reasons),
                 opening_pool_utilization=share_gate(Fraction(metrics["peakMargin"], pool), opening_cap),
                 pool_reserve=gate(metrics["stressPoolFloor"], pool, "pool_reserve" not in reasons),
                 gross_deposits=gate(pool, limits["maxGrossDepositsCents"], "gross_deposits" not in reasons),
                 doubled_cost_pnl=gate(stressed, 0, stressed > 0, ">"))
    if "maxFamilyMarginShareBps" in limits:
        cap = limits["maxFamilyMarginShareBps"]
        # A flat, fully observed window has no concurrent collateral concentration.
        gates["family_margin_share"] = share_gate(worst_family, cap)
        gates["family_margin_share"]["positiveMarginSessions"] = margin_days
    return dict(dates=[dates[0], dates[-1]], sessions=len(dates), metrics=metrics, gates=gates), history


def audit(candidate, spec, marks, limits, cache):
    key = label(candidate, "id")
    contracts = candidate["contracts"]
    conc, gates = concentration(spec["members"], contracts, spec["openingPool"], limits)
    row = dict(id=key, contracts=contracts, concentration=conc, gates=gates, fit=None, replay=None,
               preferences=None, preferenceRanks=None, preferenceScore=None, preferenceIssues=[], reasons=[], status="feasible")
    reasons = row["reasons"]
    reasons.extend(k for k, g in gates.items() if not g["passed"])
    history = []
    for name in ("fit", "replay"):
        try:
            report, history = window(spec[name+"Dates"], marks, contracts, spec, limits)
        except Missing as exc:
            row["status"] = "unsupported"
            reasons.append(f"{name}: {exc}")
            continue
        row[name] = report
        reasons.extend(f"{name}.{k}" for k, g in report["gates"].items() if not g["passed"])
    if reasons and row["status"] == "feasible":
        row["status"] = "blocked"
    row["feasibilityStatus"] = row["status"]
    if row["fit"]:
        metrics = row["fit"]["metrics"]
        corr, pairs = fit_correlation(contracts, marks, spec["fitDates"], conc["deployedEquityByMember"], cache)
        row["fit"]["pairCorrelations"] = pairs
        row["preferences"] = dict(growth=metrics[spec["mandate"].get("growthMetric", "cagr")], drawdown=metrics["maxDrawdownFraction"],
                                  smoothness=metrics["returnStdDev"], correlation=corr,
                                  familyConcentration=conc["familyConcentration"])
        weights = spec["mandate"].get("weights", dict.fromkeys(PREFERENCES, 1))
        growth = spec["mandate"].get("growthMetric", "cagr")
        growth_order = metrics["annualizedLogGrowth"] if growth == "cagr" else metrics[growth]
        if weights["growth"] and growth_order is None:
            row["preferenceIssues"].append(f"fit.growth: missing {growth}")
        if weights["correlation"] and len(contracts) > 1 and corr is None:
            row["preferenceIssues"].append("fit.correlation: undefined net P&L correlation for a member pair")
        if row["status"] == "feasible" and row["preferenceIssues"]:
            row["reasons"].extend(row["preferenceIssues"])
            row["status"] = "unsupported"
    return row, history


def ordered_candidates(rows, members):
    ids, vectors = {CONTROL}, set()
    for candidate in rows:
        only_keys(candidate, ("id", "contracts"))
        key = label(candidate, "id")
        contracts = field(candidate, "contracts")
        if not isinstance(contracts, dict) or not contracts or contracts.keys() - members.keys():
            raise ValueError("Each candidate needs a nonempty vector of declared members")
        for k, q in contracts.items():
            if type(q) is not int or q not in members[k]["allowedContracts"]:
                raise ValueError(f"Undocumented contract quantity for {k}")
        vector = tuple(sorted(contracts.items()))
        if key in ids or vector in vectors:
            raise ValueError("Duplicate/reserved candidate identity or repeated contract vector")
        ids.add(key)
        vectors.add(vector)
        yield dict(id=key, contracts=dict(vector))


def rank(rows, weights, growth):
    feasible = [r for r in rows if r["status"] == "feasible"]
    scores = Counter()
    for k in PREFERENCES:
        # Competition ranks are one-based. Ties share the best available rank.
        values = [row["fit"]["metrics"]["annualizedLogGrowth"] if k == "growth" and growth == "cagr"
                  else row["preferences"][k] for row in feasible]
        counts = Counter(v for v in values if v is not None)
        ranks = {}
        place = 1
        for value in sorted(counts, reverse=k == "growth"):
            ranks[value] = place
            place += counts[value]
        ranks[None] = place
        for row, value in zip(feasible, values):
            if row["preferenceRanks"] is None:
                row["preferenceRanks"] = {}
            pos = ranks[value]
            row["preferenceRanks"][k] = pos
            scores[row["id"]] += weights[k] * pos
    for row in feasible:
        row["preferenceScore"] = scores[row["id"]] / sum(weights.values())
    return sorted(feasible, key=lambda row: (scores[row["id"]], row["id"]))


def equal_capital(spec, marks, limits, cache):
    names = sorted(spec["controlMembers"])
    allowances, contracts = equal_capital_allowances(spec)
    if len(contracts) != len(names):
        row = dict(id=CONTROL, status="blocked", contracts=contracts, fit=None, replay=None,
                   concentration=None, preferences=None, gates={}, preferenceScore=None, preferenceRanks=None,
                   feasibilityStatus="blocked", preferenceIssues=[],
                   reasons=[f"unfunded_equal_sleeve:{k}" for k in names if k not in contracts])
    else:
        row, _ = audit(dict(id=CONTROL, contracts=contracts), spec, marks, limits, cache)
    row.update(allowanceByMember=allowances, controlMembers=names,
               requestedFamilyMemberCounts=dict(Counter(family_id(spec["members"][k]) for k in names)))
    return row


def compare(winner, control):
    out = dict(selectedId=winner["id"] if winner else None, controlId=CONTROL, controlStatus=control["status"])
    for name in ("fit", "replay"):
        out[name] = None
        if winner and control[name]:
            left, right = winner[name]["metrics"], control[name]["metrics"]
            out[name] = {k: left[k] - right[k] if left[k] is not None and right[k] is not None else None
                         for k in ("netPnl", "doubledCostPnl", "maxDrawdownFraction", "returnStdDev",
                                   "peakMargin", "peakUtilization", "cagr", "meanCalendarYearReturn")}
    if winner and control["preferences"]:
        out["preferences"] = {k: winner["preferences"][k] - control["preferences"][k]
                              if None not in (winner["preferences"][k], control["preferences"][k]) else None
                              for k in PREFERENCES}
    return out


def evaluate(spec):
    """Compare only the supplied/generated domain; an outcome is a research comparison."""
    limits, weights = validate(spec)
    members = spec["members"]
    funnel = check_funnel(spec["funnel"], set(members), selection_cutoff=spec["asOf"])
    candidates, coverage = candidate_set(spec)
    marks = observations(spec)
    rows, cache = [], {}
    for candidate in ordered_candidates(candidates, members):
        row, _ = audit(candidate, spec, marks, limits, cache)
        rows.append(row)
    growth = spec["mandate"].get("growthMetric", "cagr")
    ranking = rank(rows, weights, growth)
    winner = ranking[0] if ranking else None
    history = []
    if winner:
        _, history = window(spec["replayDates"], marks, winner["contracts"], spec, limits)
    control = equal_capital(spec, marks, limits, cache)
    status = "incomplete" if any(r["status"] == "unsupported" for r in rows) else "no_feasible"
    preference_failures = {r["id"]: r["preferenceIssues"] for r in rows
                           if r["status"] == "unsupported" and r["preferenceIssues"]}
    if not winner and preference_failures:
        status = "unsupported"
    return dict(preferenceFailures=preference_failures, schema="atlas-portfolio-selection-v1", status="selected" if winner else status, decision="research_only",
                unit="cent", currency="USD", funding="pooled", cashFlows="opening_only", funnel=funnel,
                sourceInput=deepcopy(spec), openingDate=spec.get("openingDate"), growthMetric=growth, yearEndDates=spec.get("yearEndDates", []),
                growthMethod="CAGR uses 365.2425 days per year. Short windows can produce extreme annualized values. "
                             "Calendar-year mean includes only returns between consecutive year-end valuations.",
                correlationMethod="Mean signed Pearson correlation on matched net P&L, weighted by the product of "
                                  "each pair's deployed cash. Single members and any constant leg give null.",
                preferenceScope="Zero weight removes a measure from the preference score. Growth-only still applies "
                                "every hard gate, including the economic family limits.",
                firmPolicy=firm_policy(), selectionProfile=SELECTION_PROFILE.copy(), requestedMandate=deepcopy(spec["mandate"]), limits=limits, weights=weights,
                preferenceMethod="Weighted mean of fit-window competition ranks among feasible candidates; lower wins. "
                                 "Single members have no pairwise diversification evidence and rank behind measured correlations. "
                                 "Missing positively weighted multi-member correlation or growth disqualifies a book. "
                                 "Break ties by candidate ID.",
                concentrationBasis="Deployed equity by economic family; familyConcentration is the sum of squared shares.",
                coverage=coverage, selected=winner["id"] if winner else None, selectedHistory=history,
                candidates=rows, ranking=[r["id"] for r in ranking], control=control, comparison=compare(winner, control),
                members=deepcopy(members), **{k: deepcopy(spec[k]) for k in (*SOURCES, "openingPool", "fitDates", "replayDates",
                                                        "marginBasis", "asOf", "holdoutStart", "evidenceKind")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="selection problem in JSON")
    parser.add_argument("--output", type=Path, help="write JSON receipt here (default: stdout)")
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.input.read_text(encoding="utf-8")))
        data = json.dumps(result, indent=2, allow_nan=False)
        if args.output:
            args.output.write_text(data + "\n", encoding="utf-8")
        else:
            print(data)
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    return 0 if result["selected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
