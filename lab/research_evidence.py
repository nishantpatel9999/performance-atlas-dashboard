"""File receipts and immutable research decisions. All paths resolve under the project."""
import argparse
import contextvars
import hashlib
import importlib.util
import inspect
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

active = contextvars.ContextVar("research_run", default=None)
PURPOSES = {"attempt", "evaluation", "validation", "comparison", "stress", "final-test"}
PLAN_FIELDS = {"hypothesis", "mechanism", "comparison", "frequency", "costs", "turnover_estimate",
               "turnover_basis", "rejection_rules", "split", "universe", "execution", "leverage", "liquidation"}


def component(value):
    if not isinstance(value, str) or not value or value.startswith(".") or Path(value).name != value or chr(92) in value:
        raise ValueError(f"Invalid path component: {value!r}")
    return value


def check_purpose(purpose, counts):
    if purpose not in PURPOSES or type(counts) is not bool:
        raise ValueError("Supply a recognized run purpose and a boolean attempt flag")


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + chr(10)).encode()


def atomic(path, data, once=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temporary = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            temporary.unlink()
            raise
    try:
        if once:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, value, once=False):
    atomic(path, encoded(value), once)


@contextmanager
def guard(path):
    import fcntl
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def local(root, name):
    p = (root / name).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():
        raise ValueError(f"Missing or non-project evidence file: {name}")
    return p


def inputs_at(root, entries):
    rows = []
    for item in entries:
        if not all(isinstance(item.get(k), str) and item[k].strip()
                   for k in ("path", "source", "retrieved", "coverage", "omissions")):
            raise ValueError("Each input requires path, source, retrieved, coverage and omissions")
        p = local(root, item["path"])
        rows.append({**item, "path": str(p.relative_to(root)), "sha256": digest(p)})
    return rows


def engine_at(root):
    return {name: digest(root / "lab" / name) for name in ("data.py", "universe.py", "backtest.py")}


def receipt(root, code, inputs, context, purpose, counts, summary):
    observed = inputs_at(root, inputs) if inputs is not None else context.get("inputs", [])
    return {"schema": 1, "utc": now(), "strategy": summary["strategy"], "period": summary["period"],
            "variant": summary["variant"], "purpose": purpose, "counts": counts,
            "strategy_sha256": digest(code) if code.is_file() else None, "engine": engine_at(root),
            "inputs": observed, "input_status": "declared" if observed else "unspecified",
            "parameters": summary["params"], "engine_settings": summary["engine"],
            "coverage": [summary.get("start"), summary.get("end")],
            **{k: context[k] for k in ("plan_id", "kwargs", "reservation", "approval_sha256") if k in context}}


def exact_test(lock, runs, strategy):
    selected = next((r for r in runs if r["id"] == lock.get("run")), None)
    if not selected:
        raise ValueError("Missing approved test run")
    s = selected["s"]
    if (not lock.get("variant") or s.get("period") != "test" or s.get("strategy") != strategy
            or s.get("variant") != lock["variant"] or s.get("run_id") != selected["id"]
            or any(lock.get(k) and lock[k] != s.get(k) for k in ("lab_sha", "code_sha", "receipt_sha256"))):
        raise ValueError("Approved test identity mismatch")
    return selected


def module_at(root, file):
    p = local(root, file)
    spec = importlib.util.spec_from_file_location("atlas_strategy", p)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, p


def directory(root, name):
    return root / "results" / component(name.lower().replace(" ", "_"))


def record_plan(root, strategy, plan, reason=None, counts=None):
    if any(k not in plan or plan[k] in (None, "") for k in PLAN_FIELDS) or not plan.get("inputs"):
        raise ValueError("Incomplete research plan or input inventory")
    inputs_at(root, plan["inputs"])
    base = directory(root, strategy) / "plans"
    with guard(base / ".lock"):
        revisions = sorted(base.glob("[0-9]*.json"))
        if revisions and (not reason or type(counts) is not bool):
            raise ValueError("An amendment requires a reason and an explicit attempt-count decision")
        key = f"{len(revisions)+1:06d}"
        entry = {"strategy": strategy, "utc": now(), "plan": plan, "reason": reason, "counts": counts,
                 "previous_sha256": digest(revisions[-1]) if revisions else None}
        write_json(base / (key + ".json"), entry, once=True)
        return key


def planned_run(root, file, period, variant, plan_id, kwargs, purpose, counts):
    if period not in ("train", "validation", "train+validation") or purpose == "final-test":
        raise ValueError("Use the sealed runner for final tests")
    check_purpose(purpose, counts)
    if set(kwargs) & {"open_test", "period", "variant"}:
        raise ValueError("Reserved strategy argument")
    m, path = module_at(root, file)
    plan_path = directory(root, m.NAME) / "plans" / (component(plan_id) + ".json")
    entry = json.loads(plan_path.read_text())
    spec = {"plan_id": plan_id, "kwargs": kwargs, "inputs": inputs_at(root, entry["plan"]["inputs"]),
            "purpose": purpose, "counts": counts}
    token = active.set(spec)
    try:
        return m.run(period, variant, **kwargs)
    finally:
        active.reset(token)


def main():
    parser = argparse.ArgumentParser(__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("strategy")
    p.add_argument("file", type=Path)
    p.add_argument("--reason")
    p.add_argument("--counts", choices=["yes", "no"])
    r = sub.add_parser("run")
    for arg in ("file", "period", "variant", "plan_id", "purpose"):
        r.add_argument(arg)
    r.add_argument("--counts", choices=["yes", "no"], required=True)
    r.add_argument("--kwargs", default="{}")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.cmd == "plan":
        print(record_plan(root, args.strategy, json.loads(args.file.read_text()), args.reason,
                          None if args.counts is None else args.counts == "yes"))
    else:
        print(planned_run(root, args.file, args.period, args.variant, args.plan_id,
                          json.loads(args.kwargs), args.purpose, args.counts == "yes")[0])


if __name__ == "__main__":
    # The strategy saver imports this module by its package name. Share its run context.
    from lab.research_evidence import main as run_cli
    run_cli()
