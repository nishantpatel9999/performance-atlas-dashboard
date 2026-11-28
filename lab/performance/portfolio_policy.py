"""Historical portfolio limits. Only original observations can establish a breach."""
from datetime import date
from fractions import Fraction

from lab.capital import firm_policy


DAY = 86_400_000
BROKER = {"broker_requirement", "required_equity"}


def exact(value):
    return Fraction(str(value))


def number(value):
    if value is None:
        return None
    if value.denominator == 1:
        return value.numerator
    try:
        return float(value)
    except OverflowError:
        return str(value)


def result(value, limit, stamp, complete, reason, *, reliable=True):
    status = "unverified"
    if reliable and value is not None:
        if value > limit:
            status = "failed"
        elif complete:
            status = "verified"
    return dict(status=status, value=number(value), limit=number(limit), time=stamp, reason=reason)


def deposit_history(s, history, limit, historical):
    allocation = s.get("allocation", {})
    last = s["times"][-1]
    def day_number(day):
        return (date.fromisoformat(day) - date(1970, 1, 1)).days
    snapshots = []
    start = None
    if allocation.get("currency") == "USD":
        if allocation.get("startingFunding") is not None and day_number(allocation["fundingDate"]) <= last // DAY:
            start = exact(allocation["startingFunding"])
            snapshots.append((start, allocation["fundingDate"]))
        snapshots.extend((exact(row["cumulativeDeposits"]), row["date"])
                         for row in allocation.get("snapshots", [])
                         if row.get("cumulativeDeposits") is not None and day_number(row["date"]) <= last // DAY)
    events = history.get("fundingEvents", [])
    complete = (history.get("fundingCoverage") == "all_external_events_from_inception"
                and history.get("through") == last and bool(history.get("source")))
    gross = 0
    opening = None
    latest = None
    prior = None
    later_flows = False
    for row in events:
        kind, stamp = row.get("kind"), row.get("time")
        if type(stamp) is not int or (prior is not None and stamp < prior):
            raise ValueError("policyHistory funding events require ordered timestamps through the last mark")
        prior = stamp
        if stamp > last:
            continue
        if kind == "internal_transfer":
            continue
        if kind == "opening" and (opening is not None or gross or later_flows):
            raise ValueError("policyHistory permits one opening event before later funding events")
        cents = row.get("cents")
        if (kind not in ("opening", "deposit", "withdrawal") or row.get("currency") != "USD"
                or type(cents) is not int or cents < 0):
            complete = False
            later_flows = True
            continue
        if kind == "opening":
            opening = Fraction(cents, 100)
            complete &= stamp <= s["times"][0]
        elif cents:
            later_flows = True
        if kind != "withdrawal":
            gross += cents
            latest = stamp
    initial = opening if opening is not None else start
    if opening is not None and start is not None and start != opening:
        complete = False
    total = Fraction(gross, 100)
    if opening is None and start is not None:
        total += start
    if latest is not None or initial is not None:
        snapshots.append((total, latest if latest is not None else allocation["fundingDate"]))
    value, stamp = max(snapshots, key=lambda x: x[0], default=(None, None))
    if opening is None and start is not None:
        complete &= day_number(allocation["fundingDate"]) <= s["times"][0] // DAY
    complete &= initial is not None and total == value
    row = result(value, limit, stamp, complete and historical,
                 "Gross USD deposits including opening. Withdrawals and gains do not change headroom."
                 if complete else "Observed USD funding only. Full inception-to-end gross deposit ledger unconfirmed.")
    return row, complete and not later_flows, later_flows or (start is not None and value is not None and value > start)


def drawdown(s, known_basis, full, limit, reason):
    high = best = None
    peak = trough = best_peak = None
    low = None
    for stamp, raw in zip(s["times"], s["equity"]):
        if high is None or raw > high:
            high, peak, low = raw, stamp, None
        if high > 0 and (low is None or raw < low):
            low = raw
            # Rank observations by the exact ratio on the winning decimal input marks.
            depth = (exact(high) - exact(raw)) / exact(high)
            if best is None or depth > best:
                best, best_peak, trough = depth, peak, stamp
    row = result(best, limit, trough, full and len(s["times"]) > 1, reason, reliable=known_basis)
    return dict(row, peakTime=best_peak)


def margin_history(s, history, full, limit, fx):
    spec = s.get("marginUtilization", {})
    diagnostic = {d["name"]: d for d in s.get("diagnostics", [])}
    marked = diagnostic.get(spec.get("equityDiagnostic"))
    # The series may be a unitized performance index even while both diagnostics are USD.
    raw_usd = (s["currency"] == "USD" and not fx and history.get("equityBasis") != "flow_adjusted"
               and s.get("evidence", {}).get("markMode", "equity") == "equity")
    dollars = dict(zip(s["times"], s["equity"])) if raw_usd else {}
    account = dict(zip(marked["times"], marked["values"])) if marked and marked["unit"] == "USD" else dollars
    paired = set()
    best = stamp = estimate = estimate_stamp = None

    def observe(time, required, basis, balances):
        nonlocal best, stamp, estimate, estimate_stamp
        equity = balances.get(time)
        if required is None or required < 0 or equity is None or equity <= 0:
            return
        ratio = exact(required) / exact(equity)
        if basis in BROKER:
            paired.add(time)
            if best is None or ratio > best:
                best, stamp = ratio, time
        elif basis in ("schedule_estimate", "schedule_scenario") and (estimate is None or ratio > estimate):
            estimate, estimate_stamp = ratio, time

    required = diagnostic.get(spec.get("marginDiagnostic"))
    if required and required["unit"] == "USD" and (not marked or marked["unit"] == "USD"):
        for t, value in zip(required["times"], required["values"]):
            observe(t, value, spec["basis"], account)
    for row in s.get("activity", {}).get("rows", []):
        for point in row.get("intradayMargin", []):
            observe(point["time"], point.get("marginUsd"), point.get("marginBasis"), account)
        observe(row.get("closeTime"), row.get("marginUsd"), row.get("marginBasis"), account)
    if best is None and estimate is not None:
        return result(estimate, limit, estimate_stamp, False, "Schedule baseline. Broker requirement unverified.", reliable=False)
    closing_sample = any(word in spec.get("sampling", "").lower() for word in ("clos", "settlement", "end of day", "end-of-day"))
    complete = full and not closing_sample and paired == set(history.get("riskTimes", []))
    return result(best, limit, stamp, complete, "Broker requirement divided by same-time marked USD equity."
                  if complete else "Only matched broker requirements count. Intraday coverage unconfirmed.")


def assess(s):
    """Recompute from the full normalized series, ignoring supplied verdicts and the UI date filter."""
    evidence = s.get("evidence", {})
    h = evidence.get("policyHistory", {})
    if not isinstance(h, dict) or not isinstance(h.get("fundingEvents", []), list) or any(
            not isinstance(row, dict) for row in h.get("fundingEvents", [])):
        raise ValueError("policyHistory requires an object with a funding event array")
    caps = firm_policy()
    limits = dict(caps)
    for key, value in h.get("limits", {}).items():
        if key not in caps or key == "id" or type(value) is not int or value < 0:
            raise ValueError("policyHistory limits require recognized nonnegative integer limits")
        limits[key] = min(value, caps[key])
    attribution = evidence.get("attribution")
    native_paper = isinstance(attribution, dict) and attribution.get("basis") == "paper_additive"
    selected_replay = bool((evidence.get("portfolioSelection") or {}).get("selected"))
    model = (selected_replay or evidence.get("type") in ("synthetic", "retrospective") or "sizingSearch" in evidence
             or native_paper)
    fx = bool(evidence.get("markFxConverted"))
    deposits, opening_only, flows = deposit_history(
        s, h, Fraction(limits["maxGrossDepositsCents"], 100),
        evidence.get("type") != "synthetic" and not native_paper)
    times = s["times"]
    risk_times = h.get("riskTimes", [])
    calendar = evidence.get("calendar")
    missing_sessions = isinstance(calendar, dict) and calendar.get("missingExpectedSessions")
    full = (not model and not missing_sessions and h.get("riskCoverage") == "all_intraday_events_from_inception"
            and bool(h.get("source")) and h.get("through") == times[-1] and risk_times == times
            and any(a // DAY == b // DAY for a, b in zip(times, times[1:])))
    if full and s.get("sessionDates"):
        observed_days = {stamp // DAY for stamp in times}
        epoch = date(1970, 1, 1)
        for label in s["sessionDates"]:
            day = (date.fromisoformat(label) - epoch).days
            if times[0] // DAY <= day <= times[-1] // DAY and day not in observed_days:
                full = False
                break
    basis = h.get("equityBasis")
    adjusted = (basis == "flow_adjusted" or ((opening_only or basis == "opening_only") and not flows)
                or native_paper or evidence.get("markMode") in ("returns", "contributions") or "sizingSearch" in evidence)
    adjusted &= s["currency"] in ("USD", "INDEX") and not fx
    dd = drawdown(s, adjusted, full and adjusted, Fraction(limits["maxDrawdownBps"], 10000),
                  ("Flow-adjusted portfolio marks." if full else "Observed portfolio marks. Intraday coverage unconfirmed.")
                  if adjusted else "Raw equity baseline. Cash-flow-adjusted drawdown unverified.")
    margin = margin_history(s, h, full, Fraction(limits["utilizationCapBps"], 10000), fx)
    rows = dict(drawdown=dd, margin=margin, deposits=deposits)
    statuses = {r["status"] for r in rows.values()}
    status = "failed" if "failed" in statuses else "verified" if statuses == {"verified"} else "unverified"
    return dict(policyId=caps["id"], status=status, baseline=model, **rows)
