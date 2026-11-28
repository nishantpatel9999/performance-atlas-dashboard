"""Check the dated research trail before comparing account-level alternatives."""
from datetime import date


DESK_STEPS = ("hypothesis", "data_check", "backtest", "analyst_review", "red_team", "rule_freeze",
              "test_authorization", "test_result", "disposition")
IMPORT_STEPS = ("import_record", "disposition")


def _text(record, key):
    value = record.get(key) if isinstance(record, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"funnel requires a nonempty {key}")
    return value.strip()


def _day(value):
    if not isinstance(value, str):
        raise ValueError("funnel dates must use YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("funnel dates must use YYYY-MM-DD")
    return parsed


def check_funnel(funnel, strategy_ids, selection_cutoff):
    """Return a traceable receipt. Source references identify records for human review."""
    if not isinstance(funnel, dict):
        raise ValueError("a portfolio selection requires a dated research funnel")
    cutoff = _day(selection_cutoff)
    mandate = funnel.get("mandate")
    mandate_source = _text(mandate, "source")
    mandate_date = _day(_text(mandate, "asOf"))
    holdout = _day(_text(funnel, "holdoutStart"))
    if mandate_date > cutoff or holdout <= cutoff:
        raise ValueError("mandate must be available by selection and holdout must start after selection")
    rows = funnel.get("strategies")
    if not isinstance(rows, list) or not rows:
        raise ValueError("record the full strategy review universe in funnel.strategies")
    selected = set(strategy_ids)
    seen = set()
    paper = []
    trace = []
    omitted = {}
    for row in rows:
        key = _text(row, "strategyId")
        if key in seen:
            raise ValueError(f"duplicate funnel strategy {key}")
        seen.add(key)
        decision = _text(row, "decision")
        if decision not in {"eligible", "excluded", "paper_only"}:
            raise ValueError(f"unknown funnel decision for {key}")
        reason = _text(row, "reason")
        steps = row.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"missing dated research steps for {key}")
        stages = tuple(_text(entry, "stage") for entry in steps)
        if decision == "eligible" and stages != DESK_STEPS:
            raise ValueError(f"{key} needs all desk stages in order before selection")
        if decision == "paper_only" and stages != IMPORT_STEPS:
            raise ValueError(f"{key} needs an import record and a paper disposition")
        if decision == "excluded":
            template = IMPORT_STEPS if stages[0] == "import_record" else DESK_STEPS
            # A rejected strategy can leave early, with its last completed step and the reason.
            if stages[:-1] != template[:len(stages) - 1] or stages[-1] != "disposition":
                raise ValueError(f"{key} has an invalid exclusion trail")
            if key in selected:
                raise ValueError(f"excluded strategy {key} appears in a portfolio candidate")
        dates = [_day(_text(entry, "asOf")) for entry in steps]
        if dates != sorted(dates) or dates[-1] > cutoff:
            raise ValueError(f"out-of-order or post-selection research evidence for {key}")
        records = [dict(stage=stage, asOf=d.isoformat(), source=_text(entry, "source"))
                   for stage, d, entry in zip(stages, dates, steps)]
        if decision in {"eligible", "paper_only"} and key not in selected:
            # An agent may narrow a mandate, but the omission must survive the handoff.
            omitted[key] = _text(row, "omissionReason")
        if decision == "paper_only" and key in selected:
            paper.append(key)
        disposition = dict(strategyId=key, decision=decision, reason=reason, steps=records)
        if key in omitted:
            disposition["omissionReason"] = omitted[key]
        trace.append(disposition)
    if selected - seen:
        raise ValueError("portfolio candidate lacks a research disposition: " + ", ".join(sorted(selected - seen)))
    return {"mandate": {"asOf": mandate_date.isoformat(), "source": mandate_source},
            "selectionCutoff": cutoff.isoformat(), "holdoutStart": holdout.isoformat(),
            "strategies": trace, "omittedFromSelection": omitted, "importedPaperOnly": sorted(paper)}
