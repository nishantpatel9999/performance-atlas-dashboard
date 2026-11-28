"""
Open the test period of one or several strategies, once each. The desk calls it at the end of a run, in one batch;
Claude Code asks the user before it runs (rule "ask" in .claude/settings.json): that click is the human gate.

    poetry run python lab/run_test.py --batch strategies/etf_tsmom_12m.py:base strategies/crypto_thin_losers.py:twin
    poetry run python lab/run_test.py strategies/crypto_funding_carry.py --variant base      # one strategy

Each strategy runs its own run("test", variant, open_test=True): the same function as every train and validation
run, so the test runs the frozen configuration (costs, leverage, band, options) and nothing rebuilt here. A strategy
file without run() is refused. Then it writes results/<strategy>/TEST_DONE (the run, the variant, the code and lab
hashes): a second opening is refused. After this, the strategy file and Pass 1 do not change: the Analyst reads the
test with the three-zone rule. Nothing else in the repository opens a test (hook .claude/hooks/test_guard.py).
"""
import argparse, hashlib, importlib.util, json, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lab.runs import lab_sha, slug                                     # noqa: E402


from lab import research_evidence as ev
from lab import trials
from uuid import uuid4
import inspect


def read(path):
    return json.loads(path.read_text())


def approve(file, variant, validation):
    m, path = ev.module_at(ROOT, file)
    base = ev.directory(ROOT, m.NAME)
    folder = ev.local(ROOT, str(Path(validation) / "receipt.json")).parent
    if folder.parent != base:
        raise ValueError("Validation belongs to another strategy")
    receipt = read(folder / "receipt.json")
    summary = read(folder / "summary.json")
    if (summary.get("receipt_sha256") != ev.digest(folder / "receipt.json")
            or receipt["period"] not in ("validation", "train+validation")
            or receipt["strategy"] != m.NAME or receipt["variant"] != variant
            or not receipt.get("inputs") or not receipt.get("plan_id")
            or receipt["purpose"] not in ("validation", "evaluation")):
        raise ValueError("A matching planned validation receipt is required")
    # Bind the same invocation before reserving the holdout, including costs, delays and margin options.
    inspect.signature(m.run).bind("test", variant, open_test=True, **receipt["kwargs"])
    plan = base / "plans" / (ev.component(receipt["plan_id"]) + ".json")
    approved = {"strategy": m.NAME, "variant": variant, "file": str(path.relative_to(ROOT)),
                "utc": ev.now(), "validation": folder.name, "validation_sha256": ev.digest(folder / "receipt.json"),
                "plan_sha256": ev.digest(plan), "plan_id": receipt["plan_id"], "kwargs": receipt["kwargs"],
                "inputs": receipt["inputs"], "engine": receipt["engine"], "strategy_sha256": receipt["strategy_sha256"]}
    verify(approved, base, path)
    with ev.guard(base / ".seal.lock"):
        if (base / "TEST_DONE").exists() or (base / "TEST_STARTED").exists():
            raise ValueError("Test already used")
        ev.write_json(base / "TEST_APPROVED", approved, once=True)
    return "Frozen " + str(base / "TEST_APPROVED")


def verify(a, base, path):
    plan = base / "plans" / (ev.component(a["plan_id"]) + ".json")
    validation = base / ev.component(a["validation"]) / "receipt.json"
    if (ev.digest(path) != a["strategy_sha256"] or ev.engine_at(ROOT) != a["engine"]
            or ev.inputs_at(ROOT, a["inputs"]) != a["inputs"] or ev.digest(plan) != a["plan_sha256"]
            or ev.digest(validation) != a["validation_sha256"]):
        raise ValueError("Test configuration mismatch with frozen validation evidence")


def finish(base, name, variant):
    started = read(base / "TEST_STARTED")
    completed = read(base / "TEST_COMPLETED")
    if completed["reservation"] != started["reservation"] or completed["variant"] != variant:
        raise ValueError("Completed test identity mismatch")
    folder = base / ev.component(completed["run"])
    s = read(folder / "summary.json")
    receipt = read(folder / "receipt.json")
    ev.exact_test(completed, [{"id": folder.name, "s": s}], name)
    if (receipt.get("reservation") != started["reservation"] or not (folder / "daily.parquet").is_file()
            or ev.digest(folder / "receipt.json") != s["receipt_sha256"]):
        raise ValueError("Incomplete reserved test")
    trials.register(folder)
    ev.write_json(base / "TEST_DONE", completed, once=True)
    return {"strategy": name, "run": str(folder.relative_to(ROOT)), "start": s.get("start"), "end": s.get("end"),
            "net_sharpe": s.get("net_sharpe"), "gross_sharpe": s.get("gross_sharpe"),
            "max_dd_pct": s.get("max_drawdown_pct"), "turnover": s.get("turnover_per_year")}


def recover(file, variant):
    m, _ = ev.module_at(ROOT, file)
    base = ev.directory(ROOT, m.NAME)
    with ev.guard(base / ".seal.lock"):
        if (base / "TEST_DONE").exists():
            raise ValueError("Test already recorded")
        if not (base / "TEST_COMPLETED").is_file():
            raise ValueError("No completed strategy return to recover. Preserve the reservation and partial evidence.")
        return finish(base, m.NAME, variant)


def open_one(file, variant):
    m, path = ev.module_at(ROOT, file)
    base = ev.directory(ROOT, m.NAME)
    with ev.guard(base / ".seal.lock"):
        if (base / "TEST_DONE").exists() or (base / "TEST_STARTED").exists():
            raise ValueError("Test already used. Recover completed evidence without rerunning.")
        a = read(base / "TEST_APPROVED")
        if a["file"] != str(path.relative_to(ROOT)) or a["strategy"] != m.NAME or a["variant"] != variant:
            raise ValueError("Requested test differs from the approved specification")
        verify(a, base, path)
        inspect.signature(m.run).bind("test", variant, open_test=True, **a["kwargs"])
        started = {"reservation": uuid4().hex, "opened": ev.now(), "approval_sha256": ev.digest(base / "TEST_APPROVED")}
        ev.write_json(base / "TEST_STARTED", started, once=True)
        context = {**a, **started, "purpose": "final-test", "counts": False}
        token = ev.active.set(context)
        try:
            folder, s, *_ = m.run("test", variant, open_test=True, **a["kwargs"])
        finally:
            ev.active.reset(token)
        finished = {**started, "run": folder.name, "variant": variant,
                    **{k: s[k] for k in ("code_sha", "lab_sha", "receipt_sha256")}}
        ev.write_json(base / "TEST_COMPLETED", finished, once=True)
        return finish(base, m.NAME, variant)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("strategy", nargs="?", help="path of one strategy file, from the repository root")
    ap.add_argument("--variant", default="base", help="the version frozen for the test, as Pass 2 names it")
    ap.add_argument("--batch", nargs="+", metavar="FILE:VARIANT", help="several strategies in one call, each FILE:VARIANT")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--approve", metavar="VALIDATION_RUN", help="freeze a recorded validation receipt")
    group.add_argument("--recover", action="store_true", help="finish recording an already completed test")
    a = ap.parse_args()
    if a.approve or a.recover:
        if not a.strategy or a.batch:
            ap.error("--approve and --recover take exactly one strategy")
        action = approve if a.approve else recover
        print(action(a.strategy, a.variant, a.approve) if a.approve else action(a.strategy, a.variant))
        return
    jobs = [(b.rsplit(":", 1)[0], b.rsplit(":", 1)[1] if ":" in b else "base") for b in (a.batch or [])]
    if a.strategy:
        jobs.append((a.strategy, a.variant))
    if not jobs:
        ap.error("give a strategy file or --batch FILE:VARIANT ...")
    results = []
    for file, variant in jobs:
        try:
            results.append(open_one(file, variant))
        except Exception as e:                                         # one failure does not stop the batch
            results.append({"strategy": file, "error": f"{type(e).__name__}: {e}"})
    print("\n| Strategy | Test | Net Sharpe | Gross Sharpe | Max DD % | Turnover / yr | Run |\n| --- | --- | --- | --- | --- | --- | --- |")
    for r in results:
        if "error" in r:
            print(f"| {r['strategy']} | check reservation: {r['error']} | | | | | |")
        else:
            print(f"| {r['strategy']} | {r['start']} to {r['end']} | {r['net_sharpe']} | {r['gross_sharpe']} | {r['max_dd_pct']} | {r['turnover']} | {r['run']} |")
    print("\nOpened tests are final. Next: the Analyst reads each one with the three-zone rule.")
    sys.exit(1 if any("error" in r for r in results) else 0)


if __name__ == "__main__":
    main()
