"""Validate browser payloads and read portable JSON/CSV manifests (standard library).

Daily series can supply sessionDates: sorted, unique exchange dates (YYYY-MM-DD).
The calendar can extend beyond the record. No calendar is inferred from observed marks.

An optional diagnostics array contains named histories with unit, times, values and an
optional description. Each clock is independent. A percent unit (%) uses fractions;
all other units are literal. Null denotes a missing observation. A diagnostic may
specify a relative csv with dateColumn and valueColumn (defaults: date and value).

Portfolios may supply broker-close activity inline or with a relative activityFile.
The activity module reads authoritative snapshots and optional historical position,
margin-rule and FX ledgers.
"""

import csv
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path


DEFAULT_TITLE = "Performance Atlas Dashboard"
FREQUENCIES = ("daily", "weekly", "monthly", "annual")
REQUIRED = {"id", "name", "kind", "currency", "periodsPerYear", "frequency", "times", "equity"}
TEXT = {"assetClass", "family", "accounting", "costModel", "source", "status", "benchmarkId"}
OBJECTS = {"costs", "tradeSummary", "sourceMetrics", "evidence"}
OPTIONAL = TEXT | OBJECTS | {"tradeReturnBasis", "tradeAccountEquityDiagnostic", "tradeAccountEquityBasis", "marginUtilization", "trades", "holdings", "notes", "sessionDates", "diagnostics", "activity", "allocation"}
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MILLISECOND = timedelta(milliseconds=1)


def _fields(obj, required, allowed, where):
    if not isinstance(obj, dict) or not all(isinstance(k, str) for k in obj):
        raise ValueError(f"{where} must be an object with string keys")
    missing = required - obj.keys()
    if missing:
        raise ValueError(f"{where} requires {', '.join(sorted(missing))}")
    extra = obj.keys() - allowed
    if extra:
        raise ValueError(f"{where} has unknown fields: {', '.join(sorted(extra))}")


def _array(value, where):
    if not isinstance(value, list):
        raise ValueError(f"{where} must be an array")
    return value


def _text(value, where, *, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f"{where} must be {'a string' if allow_empty else 'a nonempty string'}")
    return value


def _number(value, where):
    if type(value) in (int, float):
        try:
            if math.isfinite(value):
                return value
        except OverflowError:
            pass
    raise ValueError(f"{where} must be a finite number")


def _timestamp(value, where):
    # ECMAScript Date's TimeClip range is inside the integer precision of a double.
    n = _number(value, where)
    if abs(n) > 8_640_000_000_000_000 or int(n) != n:
        raise ValueError(f"{where} must be whole UTC epoch milliseconds in the browser date range")
    return int(n)


def parse_time(value):
    """An ISO date/time (naive means UTC) or integer epoch milliseconds."""
    if not isinstance(value, str):
        return _timestamp(value, "time")
    value = value.strip()
    if re.fullmatch(r"[+-]?\d+", value):
        return _timestamp(int(value), "time")
    # fromisoformat discards digits beyond microseconds; refuse a lossy conversion.
    for fraction in re.findall(r"[.,]([0-9]+)", value):
        if fraction[3:].strip("0"):
            raise ValueError(f"time {value!r} must have whole-millisecond precision")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = dt - EPOCH
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"invalid ISO date/time {value!r}") from exc
    if delta % MILLISECOND:
        raise ValueError(f"time {value!r} must have whole-millisecond precision")
    return delta // MILLISECOND


def _json_value(value, where):
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        for key, item in value.items():
            _json_value(item, f"{where}.{key}")
    elif isinstance(value, list):
        for item in value:
            _json_value(item, where)
    else:
        _number(value, where)


def _closed_trades(value, first, last, terminal, where):
    kept = []
    for i, row in enumerate(_array(value, where)):
        field = f"{where}[{i}]"
        _fields(row, {"time", "pnl"}, {"time", "pnl", "side", "holdingHours", "netReturnFraction", "capitalBase", "entryTime"}, field)
        t = _timestamp(row["time"], f"{field}.time")
        _number(row["pnl"], f"{field}.pnl")
        if "netReturnFraction" in row:
            fraction = _number(row["netReturnFraction"], f"{field}.netReturnFraction")
            if "capitalBase" in row:
                raise ValueError(f"{field} must supply only one trade return method")
            if (fraction > 0) != (row["pnl"] > 0) or (fraction < 0) != (row["pnl"] < 0):
                raise ValueError(f"{field}.netReturnFraction must have the sign of net pnl")
        if "capitalBase" in row and _number(row["capitalBase"], f"{field}.capitalBase") <= 0:
            raise ValueError(f"{field}.capitalBase must be positive")
        if "entryTime" in row and _timestamp(row["entryTime"], f"{field}.entryTime") > t:
            raise ValueError(f"{field}.entryTime cannot occur after the exit")
        if not first <= t <= last:
            raise ValueError(f"{field}.time is outside the source equity history")
        if "side" in row:
            _text(row["side"], f"{field}.side")
        if "holdingHours" in row and _number(row["holdingHours"], f"{field}.holdingHours") < 0:
            raise ValueError(f"{field}.holdingHours must be nonnegative")
        if t <= terminal:
            kept.append(row)
    return sorted(kept, key=lambda trade: trade["time"])


def _session_dates(item, where):
    if item["frequency"] != "daily":
        raise ValueError(f"{where} is available only for daily series")
    previous = ""
    for day in _array(item["sessionDates"], where):
        if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            raise ValueError(f"{where} requires ISO YYYY-MM-DD dates")
        try:
            date.fromisoformat(day)
        except ValueError as exc:
            raise ValueError(f"{where} has an invalid calendar date {day!r}") from exc
        if day <= previous:
            raise ValueError(f"{where} must be strictly increasing and unique")
        previous = day


def _diagnostics(value, first, last, terminal, where):
    histories, names = [], set()
    required = {"name", "unit", "times", "values"}
    for i, row in enumerate(_array(value, where)):
        field = f"{where}[{i}]"
        _fields(row, required, required | {"description"}, field)
        name = _text(row["name"], f"{field}.name")
        if name in names:
            raise ValueError(f"{field} has duplicate diagnostic name {name!r}")
        names.add(name)
        _text(row["unit"], f"{field}.unit")
        if "description" in row:
            _text(row["description"], f"{field}.description", allow_empty=True)
        times, values = _array(row["times"], f"{field}.times"), _array(row["values"], f"{field}.values")
        if len(times) != len(values):
            raise ValueError(f"{field}.times and values must have equal lengths")
        stop = 0
        previous = None
        for t, v in zip(times, values):
            t = _timestamp(t, f"{field}.times")
            if previous is not None and t <= previous:
                raise ValueError(f"{field}.times must be strictly increasing")
            if not first <= t <= last:
                raise ValueError(f"{field}.times must lie within the source equity history")
            previous = t
            if v is not None:
                _number(v, f"{field}.values")
            if t <= terminal:
                stop += 1
        histories.append(row if stop == len(times) else dict(row, times=times[:stop], values=values[:stop]))
    return histories



def _allocation_day(value):
    day = date.fromisoformat(_text(value, "allocation date"))
    if day.isoformat() != value:
        raise ValueError("allocation date must use YYYY-MM-DD")
    return value


def _allocation_amount(value, name, *, count=False, signed=False):
    if value is None:
        return
    n = _number(value, name)
    if (not signed and n < 0) or (count and (int(n) != n or n > 2**53 - 1)):
        raise ValueError(f"invalid {name}: {n}")


def _validate_equal_target(plan):
    required = {"asOf", "mode", "currency", "targetPerMember", "policy", "members"}
    _fields(plan, required, required | {"reservePolicy"}, "equalTarget")
    _allocation_day(plan["asOf"])
    if plan["mode"] not in ("whole_contract", "fractional_benchmark"):
        raise ValueError("equalTarget requires whole_contract or fractional_benchmark mode")
    for key in {"policy", "reservePolicy", "currency"} & plan.keys():
        _text(plan[key], "equalTarget." + key)
    if _number(plan["targetPerMember"], "targetPerMember") <= 0:
        raise ValueError("targetPerMember must be positive")
    members = _array(plan["members"], "equalTarget.members")
    if not members:
        raise ValueError("equalTarget requires at least one member")
    seen = set()
    for member in members:
        fields = {"id", "quantity", "budget"}
        _fields(member, fields, fields, "equalTarget member")
        ident = _text(member["id"], "equalTarget member id")
        if ident in seen:
            raise ValueError("equalTarget contains duplicate member ids")
        seen.add(ident)
        for key in ("quantity", "budget"):
            value = _number(member[key], "equalTarget member " + key)
            _allocation_amount(value, key, count=key == "quantity" and plan["mode"] == "whole_contract")


def _validate_allocation(data):
    _fields(data, {"version", "currency", "cashModel"},
            {"version", "currency", "cashModel", "startingFunding", "fundingDate",
             "snapshots", "observations", "observationBasis"}, "allocation")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("unsupported allocation version")
    _text(data["currency"], "allocation currency")
    if data["cashModel"] not in ("pooled", "separate", "unknown"):
        raise ValueError("invalid allocation cashModel")
    _allocation_amount(data.get("startingFunding"), "startingFunding")
    if data.get("startingFunding") is not None or "fundingDate" in data:
        _allocation_day(data.get("fundingDate"))
    basis = data.get("observationBasis", "unknown")
    if basis not in ("broker", "modeled", "unknown"):
        raise ValueError("invalid allocation observationBasis")
    previous = ""
    for snap in _array(data.get("snapshots", []), "snapshots"):
        _fields(snap, {"date"}, {"date", "members", "cumulativeDeposits", "accountEquity"}, "snapshot")
        day = _allocation_day(snap["date"])
        if day <= previous:
            raise ValueError("allocation snapshots must have strictly increasing dates")
        previous = day
        _allocation_amount(snap.get("cumulativeDeposits"), "cumulativeDeposits")
        _allocation_amount(snap.get("accountEquity"), "accountEquity", signed=True)
        seen = set()
        if snap.get("members") is None:
            continue
        for m in _array(snap["members"], "snapshot members"):
            _fields(m, {"strategyId"}, {"strategyId", "configuredContracts", "sizingBudget"}, "member")
            ident = _text(m["strategyId"], "allocation strategyId")
            if ident in seen:
                raise ValueError(f"duplicate allocation member {ident!r}")
            seen.add(ident)
            _allocation_amount(m.get("configuredContracts"), "configuredContracts", count=True)
            _allocation_amount(m.get("sizingBudget"), "sizingBudget")
    observations = []
    previous_time = None
    for obs in _array(data.get("observations", []), "observations"):
        _fields(obs, {"time", "date"}, {"time", "date", "grossContracts", "byStrategy"}, "observation")
        _allocation_day(obs["date"])
        time = parse_time(obs["time"])
        if previous_time is not None and time <= previous_time:
            raise ValueError("allocation observations must have strictly increasing times")
        previous_time = time
        _allocation_amount(obs.get("grossContracts"), "grossContracts", count=True)
        quantities = obs.get("byStrategy", {})
        if not isinstance(quantities, dict):
            raise ValueError("byStrategy must be an object")
        for ident, quantity in quantities.items():
            _text(ident, "strategy ID")
            _allocation_amount(quantity, "observed contract count", count=True)
        if obs.get("grossContracts") is not None and sum(n or 0 for n in quantities.values()) > obs["grossContracts"]:
            raise ValueError("strategy contract counts exceed the observed total")
        observations.append(obs if time == obs["time"] else dict(obs, time=time))
    return dict(data, snapshots=data.get("snapshots", []), observations=observations, observationBasis=basis)


def _utc_day(value):
    return (EPOCH + parse_time(value) * MILLISECOND).date().isoformat()


def _sizing_csv(path, selectors, mapping):
    columns = ("portfolio", "strategy_id", "capital_budget_usd", "new_contracts", "admitted_timestamp_utc")
    events = []
    for line, fields in _csv_rows(path, columns):
        if fields["portfolio"] not in selectors:
            continue
        ident = _text(fields["strategy_id"], f"{path}:{line} strategy_id")
        events.append((_utc_day(fields["admitted_timestamp_utc"]), {
            "strategyId": mapping.get(ident, ident),
            "sizingBudget": _csv_number(fields["capital_budget_usd"], "capital_budget_usd")
                           if fields["capital_budget_usd"].strip() else None,
            "configuredContracts": _csv_number(fields["new_contracts"], "new_contracts")
                                   if fields["new_contracts"].strip() else None}))
    return events


def _allocation_from_admissions(events):
    admissions = {}
    for day, member in events:
        admissions.setdefault(day, []).append(member)
    members = {}
    snapshots = []
    for day, admitted in sorted(admissions.items()):
        for member in admitted:
            ident = member["strategyId"]
            if ident in members:
                raise ValueError(f"duplicate allocation admission for {ident!r}; use dated snapshots for changes")
            members[ident] = member
        snapshots.append({"date": day, "members": list(members.values())})
    return {"version": 1, "currency": "USD", "cashModel": "unknown", "snapshots": snapshots}


def _load_allocation(row, base, output):
    sources = {"allocationFile", "allocationCsv", "allocation"} & row.keys()
    if len(sources) > 1:
        raise ValueError("supply one allocation source")
    if "allocationFile" in sources:
        row["allocation"] = _read_json(_csv_path(base, row.pop("allocationFile"), output))
        return
    if "allocationCsv" not in sources:
        return
    filename = row.pop("allocationCsv")
    selector = row.pop("allocationPortfolio", None)
    selectors = [_text(selector, "allocationPortfolio")] if selector is not None else [row.get("id"), row.get("name")]
    mapping = row.pop("allocationStrategyIds", {})
    if not isinstance(mapping, dict):
        raise ValueError("allocationStrategyIds must map source IDs to report IDs")
    events = _sizing_csv(_csv_path(base, filename, output), selectors, mapping)
    if not events:
        raise ValueError("allocationCsv contains no matching portfolio")
    row["allocation"] = _allocation_from_admissions(events)


def _validate_series(item, where, evaluated):
    _fields(item, REQUIRED, REQUIRED | OPTIONAL, where)
    for key in ("id", "name", "currency"):
        _text(item[key], f"{where}.{key}")
    for key in TEXT & item.keys():
        _text(item[key], f"{where}.{key}", allow_empty=(key != "benchmarkId"))
    if item["kind"] not in ("portfolio", "strategy", "benchmark"):
        raise ValueError(f"{where}.kind must be portfolio, strategy or benchmark")
    if item["frequency"] not in FREQUENCIES:
        raise ValueError(f"{where}.frequency must be one of {', '.join(FREQUENCIES)}")
    if _number(item["periodsPerYear"], f"{where}.periodsPerYear") <= 0:
        raise ValueError(f"{where}.periodsPerYear must be positive")
    times = _array(item["times"], f"{where}.times")
    equity = _array(item["equity"], f"{where}.equity")
    if not times or len(times) != len(equity):
        raise ValueError(f"{where}.times and equity must have equal lengths and an opening mark")
    stop = len(times)
    prev = None
    for i, (t, e) in enumerate(zip(times, equity)):
        t = _timestamp(t, f"{where}.times[{i}]")
        if prev is not None and prev >= t:
            raise ValueError(f"{where}.times must be strictly increasing at mark {i}")
        prev = t
        if _number(e, f"{where}.equity[{i}]") <= 0:
            if i == 0:
                raise ValueError(f"{where}.equity must start with a positive opening mark")
            stop = min(stop, i + 1)
    result = dict(item)
    if stop < len(times):
        result.update(times=times[:stop], equity=equity[:stop])
    if "trades" in item:
        result["trades"] = _closed_trades(item["trades"], times[0], times[-1], times[stop - 1], f"{where}.trades")
    if "tradeReturnBasis" in item:
        _text(item["tradeReturnBasis"], f"{where}.tradeReturnBasis")
    elif any("capitalBase" in t or "netReturnFraction" in t for t in item.get("trades", [])):
        raise ValueError(f"{where}.tradeReturnBasis must document the per-trade denominator")
    if "sessionDates" in item:
        _session_dates(item, f"{where}.sessionDates")
    if "diagnostics" in item:
        result["diagnostics"] = _diagnostics(item["diagnostics"], times[0], times[-1], times[stop - 1],
                                             f"{where}.diagnostics")
    cash_source = item.get("tradeAccountEquityDiagnostic")
    cash_basis = item.get("tradeAccountEquityBasis")
    trade_summary = item.get("tradeSummary", {})
    trade_currency = trade_summary.get("currency", item["currency"]) if isinstance(trade_summary, dict) else item["currency"]
    if "tradeAccountEquityDiagnostic" in item:
        _text(cash_source, f"{where}.tradeAccountEquityDiagnostic")
        diagnostic = next((d for d in result.get("diagnostics", []) if d["name"] == cash_source), None)
        if not diagnostic or not re.fullmatch(r"[A-Z]{3}", diagnostic["unit"]) or diagnostic["unit"] != trade_currency:
            raise ValueError(f"{where}.tradeAccountEquityDiagnostic requires marked account equity in the trade P&L currency")
    if "tradeAccountEquityBasis" in item:
        if (cash_basis != "marked_account" or cash_source or not re.fullmatch(r"[A-Z]{3}", item["currency"])
                or item["currency"] != trade_currency):
            raise ValueError(f"{where}.tradeAccountEquityBasis requires a native marked account equity series in the trade P&L currency")
    if "marginUtilization" in item:
        spec = item["marginUtilization"]
        field = f"{where}.marginUtilization"
        required = {"basis", "sampling", "marginDiagnostic"}
        _fields(spec, required, required | {"equityDiagnostic"}, field)
        for key, value in spec.items():
            _text(value, f"{field}.{key}")
        from .activity import BASES
        if spec["basis"] not in BASES or spec["basis"] == "unknown":
            raise ValueError(f"{field}.basis requires a known margin basis")
        units = {d["name"]: d["unit"] for d in result.get("diagnostics", [])}
        margin_unit = units.get(spec["marginDiagnostic"])
        equity_unit = units.get(spec["equityDiagnostic"]) if "equityDiagnostic" in spec else item["currency"]
        if spec.get("equityDiagnostic") == spec["marginDiagnostic"]:
            raise ValueError(f"{field} requires distinct margin and equity histories")
        if not margin_unit or not re.fullmatch(r"[A-Z]{3}", margin_unit) or margin_unit != equity_unit:
            raise ValueError(f"{field} requires named histories in the same three-letter currency unit")
    if "allocation" in item:
        if item["kind"] != "portfolio":
            raise ValueError("allocation requires a portfolio")
        result["allocation"] = _validate_allocation(item["allocation"])
    if "activity" in item:
        from .activity import validate_activity
        if item["kind"] != "portfolio":
            raise ValueError(f"{where}.activity requires a portfolio")
        result["activity"] = validate_activity(item["activity"], times[0], times[-1], times[stop - 1],
                                               exhausted=equity[stop - 1] <= 0)
    if "notes" in item:
        for note in _array(item["notes"], f"{where}.notes"):
            _text(note, f"{where}.notes", allow_empty=True)
    if "holdings" in item:
        seen = set()
        for row in _array(item["holdings"], f"{where}.holdings"):
            _fields(row, {"id", "weight"}, {"id", "weight"}, f"{where}.holdings")
            ident = _text(row["id"], f"{where}.holdings.id")
            if ident in seen:
                raise ValueError(f"{where}.holdings has duplicate id {ident!r}")
            seen.add(ident)
            _number(row["weight"], f"{where}.holdings.weight")
    for key in OBJECTS & item.keys():
        if not isinstance(item[key], dict):
            raise ValueError(f"{where}.{key} must be an object")
        _json_value(item[key], f"{where}.{key}")
    if "quarterlyRebalance" in item.get("evidence", {}):
        from .quarterly_report import check_series
        check_series(result, evaluated)
    if "portfolioSelection" in item.get("evidence", {}):
        from .selection_report import check_selection_series
        check_selection_series(result, evaluated)
    if "sizingSearch" in item.get("evidence", {}):
        from .sizing_report import check_sizing_receipt
        check_sizing_receipt(item)
    if "equalTarget" in item.get("evidence", {}):
        if item["kind"] != "portfolio":
            raise ValueError("equalTarget requires portfolio scope")
        _validate_equal_target(item["evidence"]["equalTarget"])
    return result


def validate_bundle(bundle):
    """Return a validated v1 bundle. Retain the first nonpositive mark and stop there."""
    return _validate_bundle(bundle, {})


def _validate_bundle(bundle, evaluated):
    _fields(bundle, {"version", "title", "series"}, {"version", "title", "description", "series", "glossary"}, "report")
    if type(bundle["version"]) is not int or bundle["version"] != 1:
        raise ValueError("version must be 1")
    _text(bundle["title"], "title")
    if "description" in bundle:
        _text(bundle["description"], "description", allow_empty=True)
    if "glossary" in bundle:
        glossary = bundle["glossary"]
        if not isinstance(glossary, dict):
            raise ValueError("report.glossary must map terms to definitions")
        for term, definition in glossary.items():
            _text(term, "report.glossary term")
            _text(definition, f"report.glossary[{term!r}]")
    rows = _array(bundle["series"], "series")
    if not rows:
        raise ValueError("series must contain at least one history")
    series = [_validate_series(row, f"series[{i}]", evaluated) for i, row in enumerate(rows)]
    kinds = {row["id"]: row["kind"] for row in series}
    if len(kinds) != len(series):
        raise ValueError("series ids must be unique")
    for row in series:
        ref = row.get("benchmarkId")
        if ref is not None and (ref == row["id"] or kinds.get(ref) != "benchmark"):
            raise ValueError(f"{row['id']}.benchmarkId must refer to another benchmark series")
    return dict(bundle, series=series)


def equity_from_returns(values, opening, mode):
    """The input is a fraction of current equity or a contribution per unit of initial capital."""
    if _number(opening, "openingCapital") <= 0:
        raise ValueError("openingCapital must be positive")
    if mode not in ("returns", "contributions"):
        raise ValueError("mode must be returns or contributions")
    equity = [opening]
    # Fixed contributions are decimal fractions of the initial capital. Keep their
    # sum exact so the size of the account never changes its failure date.
    fixed_capital = Fraction(str(opening)) if mode == "contributions" else None
    funded_units = Fraction(1)
    for value in values:
        _number(value, "return")
        previous = equity[-1]
        if previous <= 0:
            # Preserve the source horizon until all related records have been validated.
            equity.append(previous)
            continue
        if fixed_capital is None:
            factor = 1 + value
            mark = previous * factor
            is_zero = factor == 0
        else:
            funded_units += Fraction(str(value))
            try:
                mark = float(fixed_capital * funded_units)
            except OverflowError as exc:
                raise ValueError("resulting equity exceeds the supported numeric range") from exc
            is_zero = funded_units == 0
        if mark == 0 and not is_zero:
            raise ValueError("resulting equity is too small to represent")
        equity.append(_number(mark, "resulting equity"))
    return equity


def _csv_path(base, value, output_path):
    path = Path(_text(value, "CSV path"))
    if path.is_absolute() or "://" in value:
        raise ValueError(f"expected a local CSV path relative to the manifest: {value!r}")
    source = base / path
    if output_path is not None and source.resolve() == output_path:
        raise ValueError(f"output would replace input CSV {value!r}")
    return source


def _csv_rows(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        names = reader.fieldnames or []
        if not set(columns) <= set(names) or len(names) != len(set(names)) or "" in names:
            raise ValueError(f"{path}: expected unique headers including {', '.join(columns)}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}:{reader.line_num}: wrong number of fields")
            yield reader.line_num, row


def _csv_number(raw, column):
    try:
        return _number(float(raw), column)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{column} requires a finite decimal number, got {raw!r}") from exc


def _trade_csv(path, mapping):
    # Mappings are explicit so a gross P&L, price return or opening date
    # cannot silently stand in for a net outcome at the exit.
    canonical = ("time", "pnl", "entryTime", "side", "holdingHours", "netReturnFraction", "capitalBase")
    _fields(mapping, set(), set(canonical) | {"netReturnPercent"}, "tradeColumns")
    columns = {key: key for key in canonical}
    columns.update({key: _text(value, f"tradeColumns.{key}") for key, value in mapping.items()})
    if len(set(columns.values())) != len(columns):
        raise ValueError("tradeColumns must use distinct source columns")
    required = [columns[key] for key in dict.fromkeys(["time", "pnl", *mapping])]
    trades = []
    for line, fields in _csv_rows(path, required):
        try:
            row = {key: fields.get(name, "").strip() for key, name in columns.items()}
            trade = {"time": parse_time(row["time"]), "pnl": _csv_number(row["pnl"], "pnl")}
            if row["entryTime"]:
                trade["entryTime"] = parse_time(row["entryTime"])
            if row["side"]:
                trade["side"] = row["side"]
            for key in ("netReturnFraction", "capitalBase", "holdingHours"):
                if row[key]:
                    trade[key] = _csv_number(row[key], key)
            if row.get("netReturnPercent"):
                if "netReturnFraction" in trade:
                    raise ValueError("supply one return unit per trade")
                trade["netReturnFraction"] = _csv_number(row["netReturnPercent"], "netReturnPercent") / 100
        except ValueError as exc:
            raise ValueError(f"{path}:{line}: {exc}") from exc
        trades.append(trade)
    return trades


def _diagnostic_csv(row, path):
    if "times" in row or "values" in row:
        raise ValueError(f"{path}: supply either a diagnostic CSV or inline times and values")
    date_col = _text(row.pop("dateColumn", "date"), "diagnostic dateColumn")
    value_col = _text(row.pop("valueColumn", "value"), "diagnostic valueColumn")
    times, values = [], []
    for line, fields in _csv_rows(path, [date_col, value_col]):
        try:
            t = parse_time(fields[date_col])
            if times and t <= times[-1]:
                raise ValueError("diagnostic dates must be strictly increasing")
            times.append(t)
            raw = fields[value_col].strip()
            values.append(_csv_number(raw, value_col) if raw else None)
        except ValueError as exc:
            raise ValueError(f"{path}:{line}: {exc}") from exc
    row.update(times=times, values=values)


def _load_marks(series, path):
    mode = series.pop("mode", "equity")
    if mode not in ("equity", "returns", "contributions"):
        raise ValueError(f"{path}: mode must be equity, returns or contributions")
    if "times" in series or "equity" in series:
        raise ValueError(f"{path}: supply either CSV marks or inline marks")
    date_col = _text(series.pop("dateColumn", "date"), "dateColumn")
    val_col = _text(series.pop("valueColumn", "equity" if mode == "equity" else "net"), "valueColumn")
    cols = [date_col, val_col]
    convert = "fxColumn" in series or "sourceCurrency" in series
    rates = []
    if convert:
        fx_col = _text(series.pop("fxColumn", None), "fxColumn")
        source_ccy = _text(series.pop("sourceCurrency", None), "sourceCurrency")
        if source_ccy == series.get("currency"):
            raise ValueError(f"{path}: sourceCurrency must differ from the output currency when using FX")
        cols.append(fx_col)
    times, values = [], []
    if mode != "equity":
        opening = _number(series.pop("openingCapital", None), "openingCapital")
        if "openingDate" not in series:
            raise ValueError(f"{path}: return streams require openingDate")
        times.append(parse_time(series.pop("openingDate")))
        if convert:
            rates.append(_number(series.pop("openingFxRate", None), "openingFxRate"))
    for line, row in _csv_rows(path, cols):
        try:
            t = parse_time(row[date_col])
            if times and t <= times[-1]:
                raise ValueError("dates must be strictly increasing after the opening mark")
            times.append(t)
            values.append(_csv_number(row[val_col], val_col))
            if convert:
                rates.append(_csv_number(row[fx_col], fx_col))
        except ValueError as exc:
            raise ValueError(f"{path}:{line}: {exc}") from exc
    if not values:
        raise ValueError(f"{path}: the CSV has no observations")
    equity = values if mode == "equity" else equity_from_returns(values, opening, mode)
    if convert:
        if any(rate <= 0 for rate in rates):
            raise ValueError(f"{path}: FX rates must be positive units of output currency per source unit")
        equity = [v * rate for v, rate in zip(equity, rates)]
    series.update(times=times, equity=equity)
    labels = {"equity": "Supplied net equity marks", "returns": "Compounded net returns",
              "contributions": "Net contributions on fixed initial capital"}
    series.setdefault("accounting", labels[mode])
    series.setdefault("source", path.name)
    series.setdefault("evidence", {"type": "imported", "method": labels[mode]})
    if series.get("kind") == "portfolio":
        series["evidence"] = {**series["evidence"], "markMode": mode, "markFxConverted": convert}
    if convert:
        note = f"Equity uses {fx_col} units of {series.get('currency')} per {source_ccy} at each mark."
        series["notes"] = [*_array(series.get("notes", []), "notes"), note]


def _unique_keys(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"duplicate JSON key {k!r}")
        result[k] = v
    return result


def _load_json(stream):
    """Read source JSON without rounding nonzero amounts to zero."""
    def finite_float(raw):
        value = _number(float(raw), "JSON number")
        if value == 0 and re.search("[1-9]", raw.lower().partition("e")[0]):
            raise ValueError("a nonzero JSON number is too small to represent")
        return value

    return json.load(stream, object_pairs_hook=_unique_keys, parse_float=finite_float)


def _read_json(path):
    with path.open(encoding="utf-8-sig") as stream:
        return _load_json(stream)


def load_config(path, *, output=None):
    """Load canonical JSON or a portable manifest. All trade P&L is in the output currency."""
    path = Path(path)
    output_path = Path(output).resolve() if output is not None else None
    if path.resolve() == output_path:
        raise ValueError("--output must differ from --config")
    config = _read_json(path)
    if not isinstance(config, dict):
        raise ValueError("the manifest must be a JSON object")
    config.setdefault("title", DEFAULT_TITLE)
    config.setdefault("version", 1)
    # Receipts evaluated in this load still need to reconcile to their own series.
    evaluated = {}
    for row in _array(config.get("series"), "series"):
        if not isinstance(row, dict):
            raise ValueError("each series must be a JSON object")
        if "quarterlyRebalanceFile" in row:
            from .quarterly_report import make_series
            source = _read_json(_csv_path(path.parent, row.pop("quarterlyRebalanceFile"), output_path))
            generated = make_series(row, source)
            record = generated["evidence"]["quarterlyRebalance"]
            evaluated[id(record)] = record
            row.clear()
            row.update(generated)
            continue
        if "portfolioSelectionFile" in row:
            from .selection_report import attach_selection
            source = _read_json(_csv_path(path.parent, row.pop("portfolioSelectionFile"), output_path))
            receipt = attach_selection(row, source)
            evaluated[id(receipt)] = receipt
        if "sizingSearchFile" in row:
            from .sizing_report import searched_series
            spec = _read_json(_csv_path(path.parent, row.pop("sizingSearchFile"), output_path))
            holdout = None
            if "sizingHoldoutFile" in row:
                holdout = _read_json(_csv_path(path.parent, row.pop("sizingHoldoutFile"), output_path))
            generated = searched_series(row, spec, holdout)
            row.clear()
            row.update(generated)
            continue
        if "csv" in row:
            _load_marks(row, _csv_path(path.parent, row.pop("csv"), output_path))
        if "tradesCsv" in row:
            if "trades" in row:
                raise ValueError("supply either trades or tradesCsv")
            row["trades"] = _trade_csv(_csv_path(path.parent, row.pop("tradesCsv"), output_path),
                                       row.pop("tradeColumns", {}))
        if "activityFile" in row:
            from .activity import load_activity_file
            if "activity" in row:
                raise ValueError("supply either activity or activityFile")
            source = _csv_path(path.parent, row.pop("activityFile"), output_path)
            row["activity"] = load_activity_file(source, output=output_path)
        elif "activity" in row:
            from .activity import build_activity
            row["activity"] = build_activity(row["activity"], base_dir=path.parent, output=output_path)
        for diagnostic in _array(row.get("diagnostics", []), "diagnostics"):
            if isinstance(diagnostic, dict) and "csv" in diagnostic:
                _diagnostic_csv(diagnostic, _csv_path(path.parent, diagnostic.pop("csv"), output_path))
        _load_allocation(row, path.parent, output_path)
    return _validate_bundle(config, evaluated)
